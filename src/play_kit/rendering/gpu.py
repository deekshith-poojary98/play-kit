"""GPU renderer: OpenGL 3.3 core through moderngl.

Every shape in a draw list is one instance of a unit quad; the fragment shader
evaluates a signed distance function per pixel, which gives antialiased edges,
outlines and rotation for free. A whole frame of shapes is one upload and one
instanced draw call, so the cost is dominated by Python producing the draw list,
not by the GPU.

Frames with images or polygons are drawn as runs of the same uploaded records:
each run re-points the instance attributes at its first record (nothing is
written between draws). Shapes and images share one program, so a run only ends
where the image changes or a polygon starts. Polygons have their own program;
their vertices are uploaded once per frame and each batch of 2,048 is bound as a
16 KiB uniform block, OpenGL 3.3's guaranteed minimum.
"""

from __future__ import annotations

import contextlib
import sys
import weakref
from array import array
from typing import Any

import moderngl

from ..errors import BackendError, LifecycleError
from .backend import BackendKind
from .drawlist import BATCH_VERTICES, SHAPE_BYTES, UNIFORM_BLOCK_BYTES, DrawList
from .resources import MAX_IMAGE_SIZE, ImageData, drain, register_renderer, unregister_renderer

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

# Shapes exactly as above, plus images (kind 2), which read the one bound texture.
_UNIFIED_FRAGMENT_SHADER = """
#version 330 core
in vec2 v_local;
flat in vec2 v_half;
flat in vec2 v_kind_outline;  // images: kind, smooth
flat in vec4 v_fill;          // images: tint
flat in vec4 v_outline;       // images: source rectangle in texels (left, top, right, bottom)

uniform float u_scale;
uniform sampler2D u_texture;  // premultiplied RGBA

out vec4 frag_color;

float box_distance(vec2 p, vec2 half_size) {
    vec2 d = abs(p) - half_size;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

void main() {
    if (v_kind_outline.x > 1.5) {
        float coverage = clamp(0.5 - box_distance(v_local, v_half) * u_scale, 0.0, 1.0);
        vec2 texel = mix(v_outline.xy, v_outline.zw, v_local / (2.0 * v_half) + 0.5);
        vec2 lo = min(v_outline.xy, v_outline.zw);
        vec2 hi = max(v_outline.xy, v_outline.zw);
        if (v_kind_outline.y > 0.5) {
            // Linear filtering never reaches within half a texel of the source's edge,
            // so neighbouring images in an atlas cannot bleed in.
            vec2 mid = 0.5 * (lo + hi);
            texel = clamp(texel, min(lo + 0.5, mid), max(hi - 0.5, mid));
        } else {
            vec2 first = floor(lo);
            texel = clamp(floor(texel), first, max(ceil(hi) - 1.0, first)) + 0.5;  // its center
        }
        vec4 color = texture(u_texture, texel / vec2(textureSize(u_texture, 0)));
        frag_color = color * vec4(v_fill.rgb * v_fill.a, v_fill.a) * coverage;
        return;
    }
    float d = v_kind_outline.x < 0.5 ? length(v_local) - v_half.x
                                     : box_distance(v_local, v_half);
    float shape = clamp(0.5 - d * u_scale, 0.0, 1.0);
    float inner = clamp(0.5 - (d + v_kind_outline.y) * u_scale, 0.0, 1.0);
    vec4 fill = vec4(v_fill.rgb * v_fill.a, v_fill.a);
    vec4 line = vec4(v_outline.rgb * v_outline.a, v_outline.a);
    frag_color = fill * inner + line * (shape - inner);
}
"""

_POLYGON_VERTEX_SHADER = f"""
#version 330 core
in vec2 in_corner;
in vec4 in_geom;     // x, y, half_width, half_height
in vec4 in_params;   // kind, rotation, outline_width, first + count * {BATCH_VERTICES}
in vec4 in_fill;
in vec4 in_outline;

uniform vec2 u_target_size;

out vec2 v_local;
flat out float v_outline_width;
flat out int v_first;
flat out int v_count;
flat out vec4 v_fill;
flat out vec4 v_outline;

void main() {{
    // The same quad as for rectangles, clamped to the viewport the same way.
    vec2 ext = in_geom.zw + 1.0;
    float c = cos(in_params.y);
    float s = sin(in_params.y);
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
    v_outline_width = in_params.z;
    int vertices = int(in_params.w + 0.5);
    v_first = vertices & {BATCH_VERTICES - 1};
    v_count = vertices / {BATCH_VERTICES};
    v_fill = in_fill;
    v_outline = in_outline;
}}
"""

_POLYGON_FRAGMENT_SHADER = f"""
#version 330 core
in vec2 v_local;
flat in float v_outline_width;
flat in int v_first;
flat in int v_count;
flat in vec4 v_fill;
flat in vec4 v_outline;

uniform float u_scale;
// Exactly OpenGL 3.3's minimum GL_MAX_UNIFORM_BLOCK_SIZE: two vertices per vec4.
layout(std140) uniform PolygonVertices {{ vec4 u_pairs[{UNIFORM_BLOCK_BYTES // 16}]; }};

out vec4 frag_color;

vec2 vertex_at(int i) {{
    vec4 pair = u_pairs[i >> 1];
    return (i & 1) == 0 ? pair.xy : pair.zw;
}}

void main() {{
    // Distance to the nearest edge, signed by the even-odd rule (negative inside).
    float d2 = 1e30;
    float inside = 1.0;
    vec2 vj = vertex_at(v_first + v_count - 1);
    for (int i = 0; i < v_count; ++i) {{
        vec2 vi = vertex_at(v_first + i);
        vec2 e = vj - vi;
        vec2 w = v_local - vi;
        float length2 = dot(e, e);
        float t = length2 > 0.0 ? clamp(dot(w, e) / length2, 0.0, 1.0) : 0.0;
        vec2 b = w - e * t;
        d2 = min(d2, dot(b, b));
        bool c1 = v_local.y >= vi.y;
        bool c2 = v_local.y < vj.y;
        bool c3 = e.x * w.y > e.y * w.x;
        if ((c1 && c2 && c3) || (!c1 && !c2 && !c3)) inside = -inside;
        vj = vi;
    }}
    float d = inside * sqrt(d2);
    float shape = clamp(0.5 - d * u_scale, 0.0, 1.0);
    if (shape <= 0.0) discard;
    float inner = clamp(0.5 - (d + v_outline_width) * u_scale, 0.0, 1.0);
    vec4 fill = vec4(v_fill.rgb * v_fill.a, v_fill.a);
    vec4 line = vec4(v_outline.rgb * v_outline.a, v_outline.a);
    frag_color = fill * inner + line * (shape - inner);
}}
"""

_INSTANCE_ATTRIBUTES = ("in_geom", "in_params", "in_fill", "in_outline")

# What the renderer needs beyond OpenGL 3.3's guarantees, if anything: (limit, minimum).
# 3.3 itself guarantees a 16,384-byte uniform block; MAX_IMAGE_SIZE needs larger textures
# than its 1,024 minimum.
_REQUIRED_LIMITS = (
    ("GL_MAX_UNIFORM_BLOCK_SIZE", UNIFORM_BLOCK_BYTES),
    ("GL_MAX_TEXTURE_SIZE", MAX_IMAGE_SIZE),
)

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
        self._unified: Any = None
        self._polygon: Any = None
        self._quad: Any = None
        self._capacity = 0
        self._instances: Any = None
        self._vao: Any = None
        self._run_vaos: dict[str, Any] = {}
        self._locations: dict[str, tuple[int, ...]] = {}
        self._vertices: Any = None
        self._textures: dict[int, Any] = {}
        self._release_token, self._release_queue = register_renderer()
        weakref.finalize(self, unregister_renderer, self._release_token)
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
            _check_limits(ctx.info)
            self._batch_stride = _batch_stride(ctx.info)

            self._program = ctx.program(
                vertex_shader=_VERTEX_SHADER, fragment_shader=_FRAGMENT_SHADER
            )
            self._unified = ctx.program(
                vertex_shader=_VERTEX_SHADER, fragment_shader=_UNIFIED_FRAGMENT_SHADER
            )
            self._polygon = _polygon_program(ctx)
            for program in (self._program, self._unified, self._polygon):
                program["u_target_size"].value = (float(width), float(height))
                program["u_scale"].value = self._scale
            self._unified["u_texture"].value = 0
            self._quad = ctx.buffer(array("f", (-1.0, -1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0)))
            self._vertices = ctx.buffer(reserve=UNIFORM_BLOCK_BYTES, dynamic=True)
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
            if not self._release_queue.empty():
                self._release_textures(drain(self._release_queue))
            self._target.use()
            r, g, b, _ = draw_list.clear_color._unit
            self._target.clear(r, g, b, 1.0)
            count = draw_list.count
            if count:
                self._ensure_capacity(count)
                self._instances.write(draw_list.data)
                if draw_list.images or draw_list.polygon_runs:
                    self._render_runs(draw_list)
                else:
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
        unregister_renderer(self._release_token)
        resources = [
            *self._textures.values(),
            *self._run_vaos.values(),
            self._vao,
            self._instances,
            self._vertices,
            self._quad,
            self._polygon,
            self._unified,
            self._program,
        ]
        self._textures.clear()
        self._run_vaos.clear()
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
        for vao in self._run_vaos.values():
            vao.release()
        self._run_vaos.clear()
        self._instances = self._ctx.buffer(reserve=capacity * SHAPE_BYTES, dynamic=True)
        self._vao = self._vertex_array(self._program)
        self._capacity = capacity

    def _vertex_array(self, program: Any) -> Any:
        return self._ctx.vertex_array(
            program,
            [
                (self._quad, "2f", "in_corner"),
                (self._instances, "4f 4f 4f 4f/i", *_INSTANCE_ATTRIBUTES),
            ],
        )

    # Frames with images or polygons ----------------------------------------------------

    def _render_runs(self, draw_list: DrawList) -> None:
        """Draw the records in order, one draw call per run that shares a program, image
        and polygon batch."""
        images = draw_list.images
        quads = "unified" if images else "shape"
        if draw_list.polygon_runs:
            self._upload_vertices(draw_list)
        current = 0  # index into images of the image in effect
        bound: ImageData | None = None
        position = 0
        for start, end, batch in (*draw_list.polygon_runs, (draw_list.count, 0, -1)):
            while position < start:
                stop = start
                if images:
                    while current + 1 < len(images) and images[current + 1][0] <= position:
                        current += 1
                    if current + 1 < len(images):
                        stop = min(stop, images[current + 1][0])
                    if images[current][1] is not bound:
                        bound = images[current][1]
                        self._texture(bound).use(0)
                self._draw_run(quads, position, stop)
                position = stop
            if batch >= 0:
                self._vertices.bind_to_uniform_block(
                    0, offset=batch * self._batch_stride, size=UNIFORM_BLOCK_BYTES
                )
                self._draw_run("polygon", start, end)
                position = end

    def _draw_run(self, name: str, first: int, end: int) -> None:
        vao = self._run_vaos.get(name)
        if vao is None:
            program = {"shape": self._program, "unified": self._unified, "polygon": self._polygon}
            vao = self._run_vaos[name] = self._vertex_array(program[name])
            self._locations[name] = tuple(
                program[name][attribute].location for attribute in _INSTANCE_ATTRIBUTES
            )
        base = first * SHAPE_BYTES
        for k, location in enumerate(self._locations[name]):
            vao.bind(
                location, "f", self._instances, "4f", offset=base + 16 * k, stride=SHAPE_BYTES,
                divisor=1,
            )  # fmt: skip
        vao.render(moderngl.TRIANGLE_STRIP, vertices=4, instances=end - first)

    def _upload_vertices(self, draw_list: DrawList) -> None:
        """Every polygon vertex of the frame in one write; batch k starts at k * stride."""
        data: Any = draw_list.vertex_data
        stride = self._batch_stride
        if stride != UNIFORM_BLOCK_BYTES:
            padded = bytearray(draw_list.vertex_batches * stride)
            for k in range(draw_list.vertex_batches):
                block = data[k * UNIFORM_BLOCK_BYTES : (k + 1) * UNIFORM_BLOCK_BYTES]
                padded[k * stride : k * stride + UNIFORM_BLOCK_BYTES] = block
            data = padded
        if self._vertices.size < len(data):
            self._vertices.orphan(len(data))
        self._vertices.write(data)

    def _texture(self, image: ImageData) -> Any:
        texture = self._textures.get(image.id)
        if texture is None:
            texture = self._ctx.texture(image.size, 4, data=image.pixels)
            texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
            texture.repeat_x = texture.repeat_y = False
            self._textures[image.id] = texture
        return texture

    def _release_textures(self, image_ids: list[int]) -> None:
        for image_id in image_ids:
            texture = self._textures.pop(image_id, None)
            if texture is not None:
                texture.release()


def _limit(info: Any, name: str) -> int | None:
    value = info.get(name)
    return None if value is None else int(value)


def _check_limits(info: Any) -> None:
    for name, minimum in _REQUIRED_LIMITS:
        value = _limit(info, name)
        if value is not None and value < minimum:
            raise BackendError(
                f"The OpenGL driver reports {name} = {value}; Play-Kit needs at least "
                f"{minimum}. It does not behave like a conforming OpenGL 3.3 driver."
            )


def _batch_stride(info: Any) -> int:
    """Bytes between polygon batches in the uniform buffer: each must start aligned."""
    alignment = _limit(info, "GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT") or 1
    return -(-UNIFORM_BLOCK_BYTES // alignment) * alignment


def _polygon_program(ctx: Any) -> Any:
    try:
        program = ctx.program(
            vertex_shader=_POLYGON_VERTEX_SHADER, fragment_shader=_POLYGON_FRAGMENT_SHADER
        )
    except moderngl.Error as exc:
        raise BackendError(
            f"The OpenGL driver could not build the polygon shader, which uses a "
            f"{UNIFORM_BLOCK_BYTES}-byte uniform block as OpenGL 3.3 allows: {exc}"
        ) from exc
    program["PolygonVertices"].binding = 0
    return program
