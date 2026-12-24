"""GPU renderer: OpenGL 3.3 core through moderngl.

Every shape in a draw list is one instance of a unit quad; the fragment shader
evaluates a signed distance function per pixel, which gives antialiased edges,
outlines and rotation for free. A whole frame of shapes is one upload and one
instanced draw call, so the cost is dominated by Python producing the draw list,
not by the GPU.
"""

from __future__ import annotations

from array import array
from typing import Any

import moderngl

from .backend import BackendKind
from .drawlist import SHAPE_BYTES, DrawList

_VERTEX_SHADER = """
#version 330 core
in vec2 in_corner;
in vec4 in_geom;     // x, y, half_width, half_height
in vec4 in_params;   // kind, rotation, outline_width, reserved
in vec4 in_fill;
in vec4 in_outline;

uniform vec2 u_target_size;

out vec2 v_local;
flat out vec2 v_half;
flat out vec2 v_kind_outline;
flat out vec4 v_fill;
flat out vec4 v_outline;

void main() {
    // One pixel of margin so the antialiased edge is never clipped by the quad.
    vec2 local = in_corner * (in_geom.zw + 1.0);
    float c = cos(in_params.y);
    float s = sin(in_params.y);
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

out vec4 frag_color;

float box_distance(vec2 p, vec2 half_size) {
    vec2 d = abs(p) - half_size;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

void main() {
    float d = v_kind_outline.x < 0.5 ? length(v_local) - v_half.x
                                     : box_distance(v_local, v_half);
    float shape = clamp(0.5 - d, 0.0, 1.0);
    float inner = clamp(0.5 - (d + v_kind_outline.y), 0.0, 1.0);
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


class OpenGLBackend:
    """Renders draw lists with OpenGL 3.3 core, to a window or an offscreen image."""

    kind: BackendKind = "gpu"
    name = "opengl"
    device: str
    hardware_accelerated: bool

    def __init__(self, ctx: Any, width: int, height: int, *, offscreen: bool) -> None:
        self._ctx = ctx
        self._owns_context = offscreen
        self._size = (width, height)
        self._closed = False
        if offscreen:
            self._target = ctx.simple_framebuffer((width, height), components=4)
        else:
            self._target = ctx.detect_framebuffer()

        info = ctx.info
        renderer = str(info["GL_RENDERER"])
        major, minor = divmod(ctx.version_code, 100)
        self.device = f"{renderer} (OpenGL {major}.{minor // 10})"
        self.hardware_accelerated = not is_software_renderer(renderer)

        self._program = ctx.program(vertex_shader=_VERTEX_SHADER, fragment_shader=_FRAGMENT_SHADER)
        self._program["u_target_size"].value = (float(width), float(height))
        self._quad = ctx.buffer(array("f", (-1.0, -1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0)))
        self._capacity = 0
        self._instances: Any = None
        self._vao: Any = None
        self._ensure_capacity(1024)

        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA

    @classmethod
    def for_window(cls, width: int, height: int) -> OpenGLBackend:
        """Attach to the OpenGL context of the window that was just created."""
        return cls(moderngl.create_context(require=330), width, height, offscreen=False)

    @classmethod
    def offscreen(cls, width: int, height: int) -> OpenGLBackend:
        """Render into an image with a private, windowless context."""
        return cls(moderngl.create_standalone_context(require=330), width, height, offscreen=True)

    def render(self, draw_list: DrawList) -> None:
        self._target.use()
        r, g, b, _ = draw_list.clear_color._unit
        self._target.clear(r, g, b, 1.0)
        count = draw_list.count
        if count:
            self._ensure_capacity(count)
            self._instances.write(draw_list.data)
            self._vao.render(moderngl.TRIANGLE_STRIP, vertices=4, instances=count)

    def read_pixels(self) -> bytes:
        width, height = self._size
        raw = self._target.read(viewport=(0, 0, width, height), components=4, alignment=1)
        row = width * 4
        return b"".join(raw[y * row : (y + 1) * row] for y in range(height - 1, -1, -1))

    def finish(self) -> None:
        """Block until the GPU has executed all submitted work (for benchmarks)."""
        self._ctx.finish()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for resource in (self._vao, self._instances, self._quad, self._program):
            resource.release()
        if self._owns_context:
            self._target.release()
            self._ctx.release()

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
