"""GPU renderer: OpenGL 3.3 core through moderngl.

Every shape in a draw list is one instance of a unit quad; the fragment shader
evaluates a signed distance function per pixel, which gives antialiased edges,
outlines and rotation for free. A whole frame of shapes is one upload and one
instanced draw call, so the cost is dominated by Python producing the draw list,
not by the GPU.
"""

from __future__ import annotations

import contextlib
import sys
from array import array
from typing import Any

import moderngl

from ..errors import BackendError, LifecycleError
from .backend import BackendKind
from .drawlist import SHAPE_BYTES, DrawList

_VERTEX_SHADER = """
#version 330 core
in vec2 in_corner;
in vec4 in_geom;     // x, y, half_width, half_height
in vec4 in_params;   // kind, rotation, outline_width, reserved
in vec4 in_fill;
in vec4 in_outline;

uniform vec2 u_target_size;  // logical pixels: shapes are positioned in these

out vec2 v_local;
flat out vec2 v_half;
flat out vec2 v_kind_outline;
flat out vec4 v_fill;
flat out vec4 v_outline;

void main() {
    // One pixel of margin so the antialiased edge is never clipped by the quad.
    // Clamp the quad along the shape's own axes to the viewport's projection: shapes
    // inside the screen are untouched, thin rotated bars stay thin, and off-center
    // shapes never send far-away vertices into a software rasterizer's clipper.
    vec2 ext = in_geom.zw + 1.0;
    float c = in_params.x < 0.5 ? 1.0 : cos(in_params.y);
    float s = in_params.x < 0.5 ? 0.0 : sin(in_params.y);
    vec2 rel_vp = 0.5 * u_target_size - in_geom.xy;
    vec2 vp_local = vec2(rel_vp.x * c + rel_vp.y * s, -rel_vp.x * s + rel_vp.y * c);
    vec2 vp_half = 0.5 * vec2(
        abs(c) * u_target_size.x + abs(s) * u_target_size.y,
        abs(s) * u_target_size.x + abs(c) * u_target_size.y
    ) + 1.0;
    vec2 lo = clamp(vp_local - vp_half, -ext, ext);
    vec2 hi = clamp(vp_local + vp_half, -ext, ext);
    vec2 local = mix(lo, hi, in_corner * 0.5 + 0.5);
    vec2 pixel = in_geom.xy + vec2(local.x * c - local.y * s, local.x * s + local.y * c);
    vec2 ndc = vec2(pixel.x / u_target_size.x * 2.0 - 1.0, 1.0 - pixel.y / u_target_size.y * 2.0);
    gl_Position = vec4(ndc, 0.0, 1.0);
    v_local = local;
    v_half = in_geom.zw;
    v_kind_outline = in_params.xz;
    v_fill = in_fill;
    v_outline = in_outline;
}
"""

_FRAGMENT_SHADER = """
#version 330 core
in vec2 v_local;
flat in vec2 v_half;
flat in vec2 v_kind_outline;
flat in vec4 v_fill;
flat in vec4 v_outline;

uniform float u_scale;  // physical pixels per logical pixel: edges are one physical pixel wide

out vec4 frag_color;

float box_distance(vec2 p, vec2 half_size) {
    vec2 d = abs(p) - half_size;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

void main() {
    float d = v_kind_outline.x < 0.5 ? length(v_local) - v_half.x
                                     : box_distance(v_local, v_half);
    float shape = clamp(0.5 - d * u_scale, 0.0, 1.0);
    float inner = clamp(0.5 - (d + v_kind_outline.y) * u_scale, 0.0, 1.0);
    vec4 fill = vec4(v_fill.rgb * v_fill.a, v_fill.a);
    vec4 line = vec4(v_outline.rgb * v_outline.a, v_outline.a);
    frag_color = fill * inner + line * (shape - inner);  // premultiplied alpha
}
"""

_SOFTWARE_RENDERER_MARKERS = (
    "llvmpipe",
    "softpipe",
    "swrast",
    "software",
    "swiftshader",
    "lavapipe",
    "gdi generic",
    "basic render",
)


def is_software_renderer(renderer: str) -> bool:
    """True when an OpenGL renderer string names a CPU rasterizer (e.g. Mesa llvmpipe)."""
    lowered = renderer.lower()
    return any(marker in lowered for marker in _SOFTWARE_RENDERER_MARKERS)


def standalone_context() -> Any:
    """A windowless OpenGL 3.3 context.

    On Linux without a display server the default (GLX) backend fails; EGL can
    still provide a context there, so it is tried second. The error of the
    first attempt is the one reported, because it is the more likely to be
    what the user can act on.
    """
    try:
        return moderngl.create_standalone_context(require=330)
    except Exception as first:
        if not sys.platform.startswith("linux"):
            raise
        egl: dict[str, Any] = {"backend": "egl"}  # a context setting, which moderngl's hints omit
        try:
            return moderngl.create_standalone_context(require=330, **egl)
        except Exception:
            raise first from None


class OpenGLBackend:
    """Renders draw lists with OpenGL 3.3 core, to a window or an offscreen image.

    Draw lists are in logical pixels. ``scale`` (offscreen) or the window's
    drawable size (window) says how many physical pixels each one covers; shape
    edges stay one physical pixel wide, so a 2x display shows crisp edges.
    """

    kind: BackendKind = "gpu"
    name = "opengl"
    device: str
    hardware_accelerated: bool

    def __init__(
        self, ctx: Any, width: int, height: int, *, offscreen: bool, scale: float = 1.0
    ) -> None:
        self._ctx = ctx
        self._owns_context = offscreen
        self._closed = False
        self._target: Any = None
        self._program: Any = None
        self._quad: Any = None
        self._capacity = 0
        self._instances: Any = None
        self._vao: Any = None
        try:
            if offscreen:
                self._target = ctx.simple_framebuffer(
                    (round(width * scale), round(height * scale)), components=4
                )
            else:
                self._target = ctx.detect_framebuffer()
            self._size: tuple[int, int] = tuple(self._target.size)
            self._scale = self._size[0] / width

            renderer = str(ctx.info["GL_RENDERER"])
            major, minor = divmod(ctx.version_code, 100)
            self.device = f"{renderer} (OpenGL {major}.{minor // 10})"
            self.hardware_accelerated = not is_software_renderer(renderer)

            self._program = ctx.program(
                vertex_shader=_VERTEX_SHADER, fragment_shader=_FRAGMENT_SHADER
            )
            self._program["u_target_size"].value = (float(width), float(height))
            self._program["u_scale"].value = self._scale
            self._quad = ctx.buffer(array("f", (-1.0, -1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0)))
            self._ensure_capacity(1024)

            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        except Exception:
            self._release()
            raise

    @classmethod
    def for_window(cls, width: int, height: int) -> OpenGLBackend:
        """Attach to the OpenGL context of the window that was just created."""
        return cls(moderngl.create_context(require=330), width, height, offscreen=False)

    @classmethod
    def offscreen(cls, width: int, height: int, *, scale: float = 1.0) -> OpenGLBackend:
        """Render into an image with a private, windowless context."""
        return cls(standalone_context(), width, height, offscreen=True, scale=scale)

    @property
    def pixel_size(self) -> tuple[int, int]:
        """Size of the rendered image in physical pixels."""
        return self._size

    def render(self, draw_list: DrawList) -> None:
        self._check_open("draw")
        try:
            self._target.use()
            r, g, b, _ = draw_list.clear_color._unit
            self._target.clear(r, g, b, 1.0)
            count = draw_list.count
            if count:
                self._ensure_capacity(count)
                self._instances.write(draw_list.data)
                self._vao.render(moderngl.TRIANGLE_STRIP, vertices=4, instances=count)
        except moderngl.Error as exc:
            raise BackendError(f"The GPU renderer failed while drawing: {exc}") from exc

    def read_pixels(self) -> bytes:
        self._check_open("read pixels")
        width, height = self._size
        try:
            raw = self._target.read(viewport=(0, 0, width, height), components=4, alignment=1)
        except moderngl.Error as exc:
            raise BackendError(f"The GPU renderer could not read its image: {exc}") from exc
        row = width * 4
        return b"".join(raw[y * row : (y + 1) * row] for y in range(height - 1, -1, -1))

    def finish(self) -> None:
        """Block until the GPU has executed all submitted work (for benchmarks)."""
        self._check_open("finish")
        self._ctx.finish()

    def close(self) -> None:
        if self._closed:
            return
        self._release()

    def _check_open(self, action: str) -> None:
        if self._closed:
            raise LifecycleError(f"This renderer has been closed and can't {action} anymore.")

    def _release(self) -> None:
        """Free whatever was created, even when initialization stopped halfway."""
        self._closed = True
        resources = [self._vao, self._instances, self._quad, self._program]
        if self._owns_context:
            resources += [self._target, self._ctx]
        for resource in resources:
            if resource is not None:
                with contextlib.suppress(Exception):  # never hide the error that got us here
                    resource.release()

    def _ensure_capacity(self, shapes: int) -> None:
        if shapes <= self._capacity:
            return
        capacity = max(shapes, self._capacity * 2)
        if self._vao is not None:
            self._vao.release()
            self._instances.release()
        self._instances = self._ctx.buffer(reserve=capacity * SHAPE_BYTES, dynamic=True)
        self._vao = self._ctx.vertex_array(
            self._program,
            [
                (self._quad, "2f", "in_corner"),
                (self._instances, "4f 4f 4f 4f/i", "in_geom", "in_params", "in_fill", "in_outline"),
            ],
        )
        self._capacity = capacity
