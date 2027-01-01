"""GPU renderer: OpenGL 3.3 core through moderngl.

Every shape in a draw list is one instance of a unit quad; the fragment shader
evaluates a signed distance function per pixel, which gives antialiased edges,
outlines and rotation for free. A whole frame of shapes is one upload and one
instanced draw call, so the cost is dominated by Python producing the draw list,
not by the GPU.

Frames with images or polygons are drawn as runs of the same uploaded records:
each run re-points the instance attributes at its first record (nothing is
written between draws). Shapes and images share one program, and OpenGL 3.3 lets it
read 16 textures at once: a run only ends where a 17th image is needed or a polygon
starts. Runs with several images carry one more byte per record, which names the
texture to read. Polygons have their own program;
their vertices are uploaded once per frame and each batch of 2,048 is bound as a
16 KiB uniform block, OpenGL 3.3's guaranteed minimum.
"""

from __future__ import annotations

import contextlib
import re
import sys
import weakref
from array import array
from bisect import bisect_right
from operator import itemgetter
from typing import TYPE_CHECKING, Any

import moderngl

from ..errors import BackendError, EffectError, LifecycleError
from .backend import BackendKind
from .drawlist import BATCH_VERTICES, SHAPE_BYTES, UNIFORM_BLOCK_BYTES, ClipRect, DrawList
from .layout import Layout
from .resources import MAX_IMAGE_SIZE, ImageData, drain, register_renderer, unregister_renderer

if TYPE_CHECKING:
    from ..effects import Effect

RUN_IMAGES = 16
"""How many images one draw call can read: OpenGL 3.3's guaranteed minimum."""

_VERTEX_SHADER = """
#version 330 core
in vec2 in_corner;
in vec4 in_geom;     // x, y, half_width, half_height
in vec4 in_params;   // kind, rotation, outline_width, corner radius (images: see drawlist.py)
in vec4 in_fill;
in vec4 in_outline;

uniform vec2 u_target_size;  // logical pixels: shapes are positioned in these

out vec2 v_local;
flat out vec2 v_half;
flat out vec3 v_kind_outline;
flat out vec4 v_fill;
flat out vec4 v_outline;

flat out float v_solid;  // 0 for a color that is added like light, otherwise 1

void main() {
    float kind = in_params.x;
    v_solid = kind > 7.5 ? 0.0 : 1.0;
    if (kind > 7.5) kind -= 8.0;
    // One pixel of margin so the antialiased edge is never clipped by the quad.
    // Clamp the quad along the shape's own axes to the viewport's projection: shapes
    // inside the screen are untouched, thin rotated bars stay thin, and off-center
    // shapes never send far-away vertices into a software rasterizer's clipper.
    vec2 ext = in_geom.zw + 1.0;
    float c = kind < 0.5 ? 1.0 : cos(in_params.y);
    float s = kind < 0.5 ? 0.0 : sin(in_params.y);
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
    v_kind_outline = vec3(kind, in_params.zw);
    v_fill = in_fill;
    v_outline = in_outline;
}
"""

_FRAGMENT_SHADER = """
#version 330 core
in vec2 v_local;
flat in vec2 v_half;
flat in vec3 v_kind_outline;  // kind, outline width, corner radius
flat in vec4 v_fill;
flat in float v_solid;
flat in vec4 v_outline;

uniform float u_scale;  // physical pixels per logical pixel: edges are one physical pixel wide

out vec4 frag_color;

float box_distance(vec2 p, vec2 half_size) {
    vec2 d = abs(p) - half_size;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

void main() {
    float d = v_kind_outline.x < 0.5
        ? length(v_local) - v_half.x
        : box_distance(v_local, v_half - v_kind_outline.z) - v_kind_outline.z;
    float shape = clamp(0.5 - d * u_scale, 0.0, 1.0);
    float inner = clamp(0.5 - (d + v_kind_outline.y) * u_scale, 0.0, 1.0);
    vec4 fill = vec4(v_fill.rgb * v_fill.a, v_fill.a);
    vec4 line = vec4(v_outline.rgb * v_outline.a, v_outline.a);
    frag_color = fill * inner + line * (shape - inner);  // premultiplied alpha
    frag_color.a *= v_solid;
}
"""

# Shapes exactly as above, plus images (kind 2). SAMPLING declares the textures and
# `vec4 image_color(vec2 texel)`, for one image or for several.
_UNIFIED_FRAGMENT_TEMPLATE = """
#version 330 core
in vec2 v_local;
flat in vec2 v_half;
flat in vec3 v_kind_outline;  // as above; images: kind, smooth + 2 * flash, flash color
flat in float v_solid;
flat in vec4 v_fill;          // images: tint times brightness
flat in vec4 v_outline;       // images: source rectangle in texels (left, top, right, bottom)

uniform float u_scale;
SAMPLING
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
        int sampling = int(v_kind_outline.y + 0.5);
        if ((sampling & 1) == 1) {
            // Linear filtering never reaches within half a texel of the source's edge,
            // so neighbouring images in an atlas cannot bleed in.
            vec2 mid = 0.5 * (lo + hi);
            texel = clamp(texel, min(lo + 0.5, mid), max(hi - 0.5, mid));
        } else {
            vec2 first = floor(lo);
            texel = clamp(floor(texel), first, max(ceil(hi) - 1.0, first)) + 0.5;  // its center
        }
        vec4 color = image_color(texel);  // premultiplied
        color.rgb = min(color.rgb * v_fill.rgb, color.a);  // premultiplied: alpha is white
        int packed = int(v_kind_outline.z);  // exact: adding 0.5 would round up near 2^24
        vec3 flash = vec3(packed >> 16, (packed >> 8) & 255, packed & 255) / 255.0;
        color.rgb = mix(color.rgb, flash * color.a, float(sampling >> 1) / 255.0);
        frag_color = color * v_fill.a * coverage;
        frag_color.a *= v_solid;
        return;
    }
    float d = v_kind_outline.x < 0.5
        ? length(v_local) - v_half.x
        : box_distance(v_local, v_half - v_kind_outline.z) - v_kind_outline.z;
    float shape = clamp(0.5 - d * u_scale, 0.0, 1.0);
    float inner = clamp(0.5 - (d + v_kind_outline.y) * u_scale, 0.0, 1.0);
    vec4 fill = vec4(v_fill.rgb * v_fill.a, v_fill.a);
    vec4 line = vec4(v_outline.rgb * v_outline.a, v_outline.a);
    frag_color = fill * inner + line * (shape - inner);
    frag_color.a *= v_solid;
}
"""

_ONE_IMAGE = """uniform sampler2D u_texture;  // premultiplied RGBA
vec4 image_color(vec2 texel) {
    return texture(u_texture, texel / vec2(textureSize(u_texture, 0)));
}
"""


def _several_images() -> str:
    """GLSL 330 can only pick a sampler by a constant, so every slot gets its own case.

    ``textureLod`` because implicit derivatives are undefined inside such branches.
    """
    cases = "".join(
        f"        case {k}: return textureLod(u_textures[{k}], "
        f"texel / vec2(textureSize(u_textures[{k}], 0)), 0.0);\n"
        for k in range(RUN_IMAGES)
    )
    return (
        f"flat in int v_slot;\nuniform sampler2D u_textures[{RUN_IMAGES}];\n"
        f"vec4 image_color(vec2 texel) {{\n    switch (v_slot) {{\n{cases}    }}\n"
        "    return vec4(0.0);\n}\n"
    )


_UNIFIED_FRAGMENT_SHADER = _UNIFIED_FRAGMENT_TEMPLATE.replace("SAMPLING", _ONE_IMAGE)
_MIXED_FRAGMENT_SHADER = _UNIFIED_FRAGMENT_TEMPLATE.replace("SAMPLING", _several_images())
_MIXED_VERTEX_SHADER = _VERTEX_SHADER.replace(
    "void main() {", "in int in_slot;  // which texture\nflat out int v_slot;\n\nvoid main() {"
).replace("    v_local = local;", "    v_slot = in_slot;\n    v_local = local;")

_POLYGON_VERTEX_SHADER = f"""
#version 330 core
in vec2 in_corner;
in vec4 in_geom;     // x, y, half_width, half_height
in vec4 in_params;   // kind, rotation, outline_width, first + count * {BATCH_VERTICES}
in vec4 in_fill;
in vec4 in_outline;

uniform vec2 u_target_size;

out vec2 v_local;
flat out float v_solid;
flat out int v_open;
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
    v_solid = in_params.x > 7.5 ? 0.0 : 1.0;
    v_open = in_params.x - 8.0 * (1.0 - v_solid) > 3.5 ? 1 : 0;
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
flat in int v_open;  // a curve: no edge from the last vertex to the first, and no inside
flat in float v_outline_width;  // curves: thickness
flat in int v_first;
flat in int v_count;
flat in vec4 v_fill;
flat in float v_solid;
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
    vec2 vj = vertex_at(v_open == 1 ? v_first : v_first + v_count - 1);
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
    if (v_open == 1) {{
        float coverage = clamp(0.5 - (sqrt(d2) - 0.5 * v_outline_width) * u_scale, 0.0, 1.0);
        frag_color = vec4(v_fill.rgb * v_fill.a, v_fill.a) * coverage;
        frag_color.a *= v_solid;
        return;
    }}
    float d = inside * sqrt(d2);
    float shape = clamp(0.5 - d * u_scale, 0.0, 1.0);
    if (shape <= 0.0) discard;
    float inner = clamp(0.5 - (d + v_outline_width) * u_scale, 0.0, 1.0);
    vec4 fill = vec4(v_fill.rgb * v_fill.a, v_fill.a);
    vec4 line = vec4(v_outline.rgb * v_outline.a, v_outline.a);
    frag_color = fill * inner + line * (shape - inner);
    frag_color.a *= v_solid;
}}
"""

# An `Effect` of a sprite. Its result replaces the image's color; all else is as above.
_IMAGE_EFFECT_SHADER = """
#version 330 core
in vec2 v_local;
flat in vec2 v_half;
flat in vec3 v_kind_outline;
flat in float v_solid;
flat in vec4 v_fill;
flat in vec4 v_outline;

uniform float u_scale;
uniform float time;
uniform sampler2D u_texture;
out vec4 u_color;
vec2 size;

vec4 picture(vec2 at) {
    if (at.x < 0.0 || at.y < 0.0 || at.x > size.x || at.y > size.y) return vec4(0.0);
    vec2 texel = mix(v_outline.xy, v_outline.zw, at / size);
    vec2 lo = min(v_outline.xy, v_outline.zw);
    vec2 hi = max(v_outline.xy, v_outline.zw);
    if ((int(v_kind_outline.y + 0.5) & 1) == 1) {
        vec2 mid = 0.5 * (lo + hi);
        texel = clamp(texel, min(lo + 0.5, mid), max(hi - 0.5, mid));
    } else {
        vec2 first = floor(lo);
        texel = clamp(floor(texel), first, max(ceil(hi) - 1.0, first)) + 0.5;
    }
    vec4 color = textureLod(u_texture, texel / vec2(textureSize(u_texture, 0)), 0.0);
    return color.a > 0.0 ? vec4(color.rgb / color.a, color.a) : color;
}

VALUES
#line 1
CODE

void main() {
    size = abs(v_outline.zw - v_outline.xy);
    vec2 half_size = abs(v_local) - v_half;
    float d = length(max(half_size, 0.0)) + min(max(half_size.x, half_size.y), 0.0);
    float coverage = clamp(0.5 - d * u_scale, 0.0, 1.0);
    vec2 place = clamp(v_local / (2.0 * v_half) + 0.5, 0.0, 1.0) * size;
    vec4 color = clamp(effect(place), 0.0, 1.0);
    color.rgb = min(color.rgb * v_fill.rgb, 1.0);
    int packed = int(v_kind_outline.z);
    vec3 flash = vec3(packed >> 16, (packed >> 8) & 255, packed & 255) / 255.0;
    color.rgb = mix(color.rgb, flash, float(int(v_kind_outline.y + 0.5) >> 1) / 255.0);
    u_color = vec4(color.rgb * color.a, color.a) * v_fill.a * coverage;
    u_color.a *= v_solid;
}
"""

# An `Effect` of the whole picture, which was drawn into a texture first.
_PICTURE_EFFECT_VERTEX_SHADER = """
#version 330 core
in vec2 in_corner;
out vec2 v_place;  // from 0 to 1, from the top left corner

void main() {
    v_place = vec2(in_corner.x + 1.0, 1.0 - in_corner.y) * 0.5;
    gl_Position = vec4(in_corner, 0.0, 1.0);
}
"""
_PICTURE_EFFECT_SHADER = """
#version 330 core
in vec2 v_place;
uniform vec2 size;
uniform float time;
uniform sampler2D u_texture;
out vec4 u_color;

vec4 picture(vec2 at) {
    return vec4(textureLod(u_texture, vec2(at.x / size.x, 1.0 - at.y / size.y), 0.0).rgb, 1.0);
}

VALUES
#line 1
CODE

void main() {
    vec4 color = clamp(effect(v_place * size), 0.0, 1.0);
    u_color = vec4(color.rgb * color.a, 1.0);  // black behind what is not opaque
}
"""
_EFFECT_SLOT = RUN_IMAGES
"""The texture unit for effects. Shaders can use 16 each, but there are 48 to put them in."""

_SLOT_BYTES = [bytes([slot]) for slot in range(RUN_IMAGES)]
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
        self._mixed: Any = None
        self._slots: Any = None
        self._blank: Any = None
        self._polygon: Any = None
        self._quad: Any = None
        self._capacity = 0
        self._instances: Any = None
        self._vao: Any = None
        self._run_vaos: dict[str, Any] = {}
        self._locations: dict[str, tuple[int, ...]] = {}
        self._vertices: Any = None
        self._effects: dict[str, Any] = {}  # programs, by their code
        self._effect_vaos: dict[str, Any] = {}
        self._canvas: Any = None  # where the picture goes before the effect for all of it
        self._surface: Any = None  # what is drawn on now, and where
        self._surface_area = (0, 0, 0, 0)
        self._textures: dict[int, Any] = {}
        self._versions: dict[int, int] = {}  # which pixels each texture holds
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
            self._layout: Layout | None = None  # None: the picture fills the target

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
            self._mixed = ctx.program(
                vertex_shader=_MIXED_VERTEX_SHADER, fragment_shader=_MIXED_FRAGMENT_SHADER
            )
            self._polygon = _polygon_program(ctx)
            self._set_scale(float(width), float(height))
            self._unified["u_texture"].value = 0
            self._mixed["u_textures"].value = tuple(range(RUN_IMAGES))
            self._quad = ctx.buffer(array("f", (-1.0, -1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0)))
            self._vertices = ctx.buffer(reserve=UNIFORM_BLOCK_BYTES, dynamic=True)
            self._blank = ctx.texture((1, 1), 4, data=bytes(4))
            self._ensure_capacity(1024)

            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        except Exception:
            self._release()
            raise

    def _set_scale(self, width: float, height: float) -> None:
        for program in (self._program, self._unified, self._mixed, self._polygon):
            program["u_target_size"].value = (width, height)
            program["u_scale"].value = self._scale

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

    def resize(self, layout: Layout) -> None:
        self._check_open("be resized")
        try:
            if self._owns_context and layout.pixels != self._size:
                target = self._ctx.simple_framebuffer(layout.pixels, components=4)
                self._target.release()
                self._target = target
            self._size = layout.pixels
            self._layout = layout
            self._scale = layout.scale
            # The picture is a whole number of pixels, so it may differ from the canvas by a
            # fraction of one. Saying so keeps every pixel exactly ``scale`` wide.
            self._set_scale(layout.width / layout.scale, layout.height / layout.scale)
        except moderngl.Error as exc:
            raise BackendError(f"The GPU renderer could not change its size: {exc}") from exc

    def _picture(self) -> tuple[int, int, int, int]:
        """``(left, bottom, width, height)`` of the picture in the target, for OpenGL."""
        layout = self._layout
        if layout is None:
            return (0, 0, *self._size)
        bottom = self._size[1] - layout.top - layout.height
        return (layout.left, bottom, layout.width, layout.height)

    def render(self, draw_list: DrawList) -> None:
        self._check_open("draw")
        try:
            if not self._release_queue.empty():
                self._release_textures(drain(self._release_queue))
            picture = self._picture()
            self._surface, self._surface_area = self._target, picture
            if draw_list.effect is not None:
                self._surface, self._surface_area = self._off_target(picture[2:])
            self._surface.use()
            r, g, b, _ = draw_list.clear_color._unit
            if self._layout is None or draw_list.effect is not None:
                self._surface.clear(r, g, b, 1.0)
            else:
                self._target.viewport = picture
                if not self._layout.full:
                    self._target.clear(0.0, 0.0, 0.0, 1.0)
                self._target.clear(r, g, b, 1.0, viewport=picture)
            count = draw_list.count
            if count:
                self._ensure_capacity(count)
                self._instances.write(draw_list.data)
                if draw_list.images or draw_list.polygon_runs or draw_list.clips:
                    self._render_runs(draw_list)
                else:
                    self._vao.render(moderngl.TRIANGLE_STRIP, vertices=4, instances=count)
            if draw_list.effect is not None:
                self._show_through(draw_list.effect, draw_list.time)
        except moderngl.Error as exc:
            raise BackendError(f"The GPU renderer failed while drawing: {exc}") from exc

    def read_pixels(self) -> bytes:
        self._check_open("read pixels")
        picture = self._picture()
        width, height = picture[2:]
        try:
            raw = self._target.read(viewport=picture, components=4, alignment=1)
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
            *self._effect_vaos.values(),
            *self._effects.values(),
            *((self._canvas, *self._canvas.color_attachments) if self._canvas else ()),
            *self._textures.values(),
            *self._run_vaos.values(),
            self._vao,
            self._instances,
            self._slots,
            self._blank,
            self._vertices,
            self._quad,
            self._polygon,
            self._mixed,
            self._unified,
            self._program,
        ]
        self._textures.clear()
        self._run_vaos.clear()
        self._effect_vaos.clear()
        self._effects.clear()
        self._canvas = None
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
            self._slots.release()
        for vao in (*self._run_vaos.values(), *self._effect_vaos.values()):
            vao.release()
        self._run_vaos.clear()
        self._effect_vaos.clear()
        self._instances = self._ctx.buffer(reserve=capacity * SHAPE_BYTES, dynamic=True)
        self._slots = self._ctx.buffer(reserve=capacity, dynamic=True)
        self._vao = self._vertex_array(self._program)
        self._capacity = capacity

    def _vertex_array(self, program: Any) -> Any:
        content = [
            (self._quad, "2f", "in_corner"),
            (self._instances, "4f 4f 4f 4f/i", *_INSTANCE_ATTRIBUTES),
        ]
        if program is self._mixed:
            content.append((self._slots, "1u1/i", "in_slot"))
        return self._ctx.vertex_array(program, content)

    # Frames with images or polygons ----------------------------------------------------

    def _render_runs(self, draw_list: DrawList) -> None:
        """Draw the records in order, one draw call per run that shares a program, a set
        of images and a polygon batch."""
        groups = self._group_images(draw_list) if draw_list.images else []
        if draw_list.polygon_runs:
            self._upload_vertices(draw_list)
        clips = draw_list.clips
        next_clip = 0
        effects, next_effect, effect = draw_list.effects, 0, None

        def reach(position: int, stop: int) -> int:
            """Apply the clipping of a record, and return where the next one differs."""
            nonlocal next_clip
            while next_clip < len(clips) and clips[next_clip][0] <= position:
                self._set_clip(clips[next_clip][1])
                next_clip += 1
            return min(stop, clips[next_clip][0]) if next_clip < len(clips) else stop

        quads = "shape"
        current = -1  # index into groups of the images in effect
        position = 0
        for start, end, batch in (*draw_list.polygon_runs, (draw_list.count, 0, -1)):
            while position < start:
                stop = reach(position, start)
                if groups:
                    wanted = max(current, 0)
                    while wanted + 1 < len(groups) and groups[wanted + 1][0] <= position:
                        wanted += 1
                    if wanted + 1 < len(groups):
                        stop = min(stop, groups[wanted + 1][0])
                    if wanted != current:
                        current = wanted
                        quads = self._use_images(groups[current][1])
                while next_effect < len(effects) and effects[next_effect][0] <= position:
                    effect = effects[next_effect][1]
                    next_effect += 1
                if next_effect < len(effects):
                    stop = min(stop, effects[next_effect][0])
                if effect is None:
                    self._draw_run(quads, position, stop)
                else:
                    stop = self._draw_with(effect, draw_list, position, stop)
                position = stop
            if batch >= 0:
                self._vertices.bind_to_uniform_block(
                    0, offset=batch * self._batch_stride, size=UNIFORM_BLOCK_BYTES
                )
                while position < end:
                    stop = reach(position, end)
                    self._draw_run("polygon", position, stop)
                    position = stop
        if clips:
            self._set_clip(None)

    def _set_clip(self, area: ClipRect | None) -> None:
        if area is None:
            self._surface.scissor = None
            return
        left, bottom, width, height = self._surface_area
        layout = self._layout or Layout(
            (width, height), self._size, 1.0, self._scale, 0, 0, width, height
        )
        x, y, w, h = layout.physical(area)
        self._surface.scissor = (left + x, bottom + height - y - h, w, h)

    def _group_images(self, draw_list: DrawList) -> list[tuple[int, list[ImageData]]]:
        """``(first record, images)`` for each stretch of records that needs at most
        `RUN_IMAGES` images. Uploads which of them every record reads."""
        images = draw_list.images
        slots: dict[int, int] = {}
        members: list[ImageData] = []
        groups = [(0, members)]
        parts: list[bytes] = []
        position = slot = 0
        for first, image in images:
            if first > position:
                parts.append(_SLOT_BYTES[slot] * (first - position))
                position = first
            known = slots.get(image.id)
            if known is None:
                if len(members) == RUN_IMAGES:
                    slots.clear()
                    members = []
                    groups.append((first, members))
                known = slots[image.id] = len(members)
                members.append(image)
            slot = known
        if len(groups) > 1 or len(members) > 1:
            parts.append(_SLOT_BYTES[slot] * (draw_list.count - position))
            self._slots.write(b"".join(parts))
        return groups

    def _use_images(self, images: list[ImageData]) -> str:
        """Bind the images and name the program that reads them."""
        # Creating or changing a texture disturbs what is bound, so that comes first.
        textures = [self._texture(image) for image in images]
        if len(textures) == 1:
            textures[0].use(0)
            return "unified"
        # macOS prints a warning when a slot holds no texture, even one that is never read.
        textures += [self._blank] * (RUN_IMAGES - len(textures))
        for slot, texture in enumerate(textures):
            texture.use(slot)
        return "mixed"

    def _draw_run(self, name: str, first: int, end: int) -> None:
        vao = self._run_vaos.get(name)
        if vao is None:
            program = {
                "shape": self._program,
                "unified": self._unified,
                "mixed": self._mixed,
                "polygon": self._polygon,
            }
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
        if name == "mixed":
            vao.bind(
                self._mixed["in_slot"].location, "i", self._slots, "1u1", offset=first, stride=1,
                divisor=1,
            )  # fmt: skip
        vao.render(moderngl.TRIANGLE_STRIP, vertices=4, instances=end - first)

    # Effects ---------------------------------------------------------------------------

    def _draw_with(self, effect: Effect, draw_list: DrawList, first: int, end: int) -> int:
        """Draw the images from ``first`` on that share an image. Returns where they end."""
        images = draw_list.images
        at = bisect_right(images, first, key=itemgetter(0))
        if at < len(images):
            end = min(end, images[at][0])
        program = self._effect_program(effect, _VERTEX_SHADER, _IMAGE_EFFECT_SHADER)
        _set(program, u_target_size=self._program["u_target_size"].value, u_scale=self._scale)
        _set(program, u_texture=_EFFECT_SLOT, time=draw_list.time, **dict(effect._uniforms()))
        self._texture(images[at - 1][1]).use(_EFFECT_SLOT)
        key = f"image {effect._declarations()} {effect.code}"
        vao = self._effect_vaos.get(key)
        # The compiler drops what an effect does not use.
        used = [name for name in _INSTANCE_ATTRIBUTES if name in program]
        if vao is None:
            layout = " ".join("4f" if name in used else "16x" for name in _INSTANCE_ATTRIBUTES)
            vao = self._effect_vaos[key] = self._ctx.vertex_array(
                program,
                [(self._quad, "2f", "in_corner"), (self._instances, layout + "/i", *used)],
            )
        for k, name in enumerate(_INSTANCE_ATTRIBUTES):
            if name in used:
                vao.bind(
                    program[name].location, "f", self._instances, "4f",
                    offset=first * SHAPE_BYTES + 16 * k, stride=SHAPE_BYTES, divisor=1,
                )  # fmt: skip
        vao.render(moderngl.TRIANGLE_STRIP, vertices=4, instances=end - first)
        return end

    def _off_target(self, size: tuple[int, int]) -> tuple[Any, tuple[int, int, int, int]]:
        """A picture of this size that an effect can read."""
        if self._canvas is None or self._canvas.size != size:
            if self._canvas is not None:
                for resource in (self._canvas, *self._canvas.color_attachments):
                    resource.release()
                self._canvas = None
            texture = self._ctx.texture(size, 4)
            texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
            texture.repeat_x = texture.repeat_y = False
            self._canvas = self._ctx.framebuffer([texture])
        return self._canvas, (0, 0, *size)

    def _show_through(self, effect: Effect, time: float) -> None:
        """Draw the picture on the target, through an effect."""
        program = self._effect_program(
            effect, _PICTURE_EFFECT_VERTEX_SHADER, _PICTURE_EFFECT_SHADER
        )
        size = self._program["u_target_size"].value
        _set(program, size=size, u_texture=_EFFECT_SLOT, time=time, **dict(effect._uniforms()))
        key = f"picture {effect._declarations()} {effect.code}"
        if key not in self._effect_vaos:
            self._effect_vaos[key] = self._ctx.vertex_array(
                program, [(self._quad, "2f", "in_corner")]
            )
        self._target.use()
        if self._layout is not None:
            self._target.viewport = self._picture()
            if not self._layout.full:
                self._target.clear(0.0, 0.0, 0.0, 1.0)
        self._canvas.color_attachments[0].use(_EFFECT_SLOT)
        self._effect_vaos[key].render(moderngl.TRIANGLE_STRIP, vertices=4)

    def _effect_program(self, effect: Effect, vertex: str, fragment: str) -> Any:
        """The program for an effect. Those with the same code share it."""
        values = effect._declarations()
        code = fragment.replace("VALUES\n", values).replace("CODE\n", effect.code + "\n")
        program = self._effects.get(code)
        if program is None:
            try:
                program = self._ctx.program(vertex_shader=vertex, fragment_shader=code)
            except moderngl.Error as exc:
                raise EffectError(_explain(str(exc))) from None
            self._effects[code] = program
        return program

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
            self._versions[image.id] = image.version
        elif self._versions[image.id] != image.version:
            texture.write(image.pixels)
            self._versions[image.id] = image.version
        return texture

    def _release_textures(self, image_ids: list[int]) -> None:
        for image_id in image_ids:
            texture = self._textures.pop(image_id, None)
            self._versions.pop(image_id, None)
            if texture is not None:
                texture.release()


def _set(program: Any, **values: Any) -> None:
    """Set the values that the program uses. The compiler drops the others."""
    for name, value in values.items():
        if name in program:
            program[name].value = value


def _explain(message: str) -> str:
    """What the driver says about the code of an effect, with line numbers in words."""
    found = []
    for line in message.splitlines():
        # "ERROR: 0:3: ..." on macOS and Windows, "0:3(12): error: ..." or "0(3) : ..." elsewhere
        match = re.match(r"(?:ERROR: )?0(?::(\d+)(?:\(\d+\))?|\((\d+)\))\s*:\s*(.+)", line.strip())
        if match:
            found.append(f"  line {match[1] or match[2]}: {match[3]}")
    details = "\n".join(found) if found else message.strip()
    return f"The graphics card does not understand the code of this effect.\n{details}"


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
