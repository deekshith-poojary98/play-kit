"""CPU renderer: rasterizes draw lists into SDL software surfaces (system memory).

All pixel work happens on the CPU through SDL's C drawing routines. Opaque
shapes are drawn straight onto the target. Translucent shapes, and shapes with a
see-through fill, are drawn onto a scratch surface in premultiplied-alpha colors
(drawing there *replaces* pixels, so an outline never shows through its own
fill, and antialiased edges blend toward transparent correctly) and then
composited onto the target with one premultiplied blit. That reproduces the GPU
renderer's compositing.

Shapes thinner than about two pixels (tiny circles, hairlines, thin outlines)
get exactly the GPU renderer's per-pixel coverage, so they neither vanish nor
fatten; the GPU formula is evaluated once per run of identical pixels, or once
per pixel for tiny and rotated shapes, whose results are cached. Circles larger
than `POLYGON_RADIUS` are drawn as their visible part, clipped to the target,
because SDL's circle routines cost time proportional to the radius.

Images are kept as one premultiplied surface per image (a copy of its pixels),
cropped, flipped, scaled, rotated and tinted, and composited premultiplied.
Smooth magnification samples like the GPU's bilinear filter (`_magnify`); the
other transforms are SDL's. Polygons are drawn from coverage masks rasterized at 4x
(2x for masks above 256x256 pixels) and averaged down, which matches the GPU
renderer's antialiased edges; masks are cached by geometry.

Known differences from the GPU renderer: edges of rotated rectangles and of
circles above `POLYGON_RADIUS` are aliased, and other edges are snapped to whole
pixels or antialiased slightly differently (by up to a pixel).
"""

from __future__ import annotations

import math
import struct
import warnings
import weakref
from collections.abc import Callable

from .._pygame import pygame
from ..errors import BackendError, EffectsUnavailableWarning, LifecycleError
from .backend import BackendKind
from .drawlist import (
    BATCH_VERTICES,
    GLOW,
    KIND_CIRCLE,
    KIND_CURVE,
    KIND_IMAGE,
    KIND_POLYGON,
    SHAPE_STRIDE,
    DrawList,
    _fit_image,
    rounded_corners,
)
from .layout import Layout
from .resources import ImageData, drain, register_renderer, unregister_renderer

_RECORD = struct.Struct(f"{SHAPE_STRIDE}f")
_CLEAR = (0, 0, 0, 0)

THIN = 1.0
"""Rectangles thinner than ``2 * THIN`` pixels, or with a thinner outline, get exact coverage."""
TINY_RADIUS = 2.0
"""Circles below this radius get exact per-pixel coverage."""
POLYGON_RADIUS = 2048.0
"""Circles above this radius are drawn as clipped polygons (measured; see PERFORMANCE_BASELINE)."""
_ARC_TOLERANCE = 0.1  # max distance, in pixels, between a polygon edge and the true circle
_STAMP_PIXELS = 4096  # larger thin rotated shapes fall back to polygons
_STAMP_CACHE = 4096
_SUBPIXEL = 32  # stamp positions are quantized to 1/32 pixel
_POLYGON_SUBPIXEL = 4  # polygon masks are rasterized at 4x, so positions snap to 1/4 pixel
_POLYGON_FINE_PIXELS = 256 * 256  # larger polygon masks are rasterized at 2x instead of 4x
_POLYGON_CACHE = 512
_POLYGON_CACHE_PIXELS = 16 * 1024 * 1024  # of all masks together: large ones are few
_TEXEL_ERROR = 1e-4
_TRANSFORM_CACHE = 256

Rgba = tuple[int, int, int, int]
Rgb = tuple[int, int, int]
Premultiplied = tuple[float, float, float, float]
Point = tuple[float, float]
Point3 = tuple[float, float, float]
_Mask = tuple[pygame.Surface, "pygame.Surface | None", int, int]  # fill, outline band, offset


class SoftwareBackend:
    """Renders draw lists on the CPU into a window surface or an offscreen image.

    ``scale`` is the number of surface pixels per logical pixel (2.0 on a
    typical HiDPI display); draw lists are always in logical pixels.
    """

    kind: BackendKind = "cpu"
    name = "software"
    device = "CPU (SDL software surfaces)"
    hardware_accelerated = False

    def __init__(
        self,
        surface: pygame.Surface,
        *,
        scale: float = 1.0,
        window: Callable[[], pygame.Surface] | None = None,
    ) -> None:
        self._target = surface
        """All of the window or image. ``_surface`` is the part with the picture."""
        self._window = window  # a window has another surface after a change of its size
        self._bars = False
        self._surface = surface
        self._bounds = surface.get_rect()
        self._scale = scale
        self._scratch: pygame.Surface | None = None
        self._masks: dict[tuple[float, ...], _Mask] = {}
        self._stamps: dict[tuple[object, ...], tuple[pygame.Surface, int, int]] = {}
        self._images: dict[int, pygame.Surface] = {}
        self._opaque: set[int] = set()  # images without transparent pixels
        self._versions: dict[int, int] = {}  # which pixels each surface holds
        self._transformed: dict[tuple[object, ...], pygame.Surface] = {}
        self._polygon_masks: dict[tuple[object, ...], _Mask] = {}
        self._polygon_pixels = 0
        self._warned = False  # about effects
        self._blend = pygame.BLEND_PREMULTIPLIED  # or added like light, for `GLOW`
        self._closed = False
        self._release_token, self._release_queue = register_renderer()
        weakref.finalize(self, unregister_renderer, self._release_token)

    @classmethod
    def offscreen(cls, width: int, height: int, *, scale: float = 1.0) -> SoftwareBackend:
        try:
            surface = pygame.Surface((round(width * scale), round(height * scale)))
        except pygame.error as exc:
            raise BackendError(f"The CPU renderer could not create its image: {exc}") from exc
        return cls(surface, scale=scale)

    @property
    def pixel_size(self) -> tuple[int, int]:
        """Size of the rendered image in physical pixels."""
        return self._bounds.size

    def resize(self, layout: Layout) -> None:
        if self._closed:
            raise LifecycleError("This renderer has been closed and can't be resized anymore.")
        if self._window is not None:
            self._target = self._window()
        elif self._target.get_size() != layout.pixels:
            self._target = pygame.Surface(layout.pixels)
        area = pygame.Rect(layout.left, layout.top, layout.width, layout.height)
        area = area.clip(self._target.get_rect())
        self._bars = area.size != self._target.get_size()
        self._surface = self._target.subsurface(area) if self._bars else self._target
        self._bounds = self._surface.get_rect()
        self._scale = layout.scale
        self._scratch = None

    def render(self, draw_list: DrawList) -> None:
        if self._closed:
            raise LifecycleError("This renderer has been closed and can't draw anymore.")
        if not self._release_queue.empty():
            self._release_images(drain(self._release_queue))
        if (draw_list.effect is not None or draw_list.effects) and not self._warned:
            self._warned = True
            warnings.warn(
                "The CPU renderer draws without effects. They need the GPU renderer.",
                EffectsUnavailableWarning,
                stacklevel=2,
            )
        r, g, b, _ = draw_list.clear_color._unit
        if self._bars:
            self._target.fill((0, 0, 0))
        self._surface.fill((_byte(r), _byte(g), _byte(b)))
        self.render_onto(draw_list)

    def render_onto(self, draw_list: DrawList) -> None:
        """Draw over what is there, without clearing it."""
        try:
            if draw_list.images or draw_list.polygon_runs or draw_list.clips:
                self._render_mixed(draw_list)
            else:
                for record in _RECORD.iter_unpack(draw_list.data):
                    if record[4] >= GLOW:
                        self._draw_glow(record)
                    else:
                        self._draw_shape(record)
        except pygame.error as exc:
            raise BackendError(f"The CPU renderer failed while drawing: {exc}") from exc

    def read_pixels(self) -> bytes:
        if self._closed:
            raise LifecycleError("This renderer has been closed; its image is gone.")
        return pygame.image.tobytes(self._surface, "RGBA")

    def close(self) -> None:
        self._closed = True
        unregister_renderer(self._release_token)
        self._scratch = None
        self._masks.clear()
        self._stamps.clear()
        self._images.clear()
        self._versions.clear()
        self._transformed.clear()
        self._polygon_masks.clear()

    def _render_mixed(self, draw_list: DrawList) -> None:
        try:
            self._render_records(draw_list)
        finally:
            self._surface.set_clip(None)
            self._blend = pygame.BLEND_PREMULTIPLIED

    def _render_records(self, draw_list: DrawList) -> None:
        images, runs, clips = draw_list.images, draw_list.polygon_runs, draw_list.clips
        current = run = clip = 0
        layout = Layout((1, 1), (1, 1), 1.0, self._scale, 0, 0, *self._bounds.size)
        for index, record in enumerate(_RECORD.iter_unpack(draw_list.data)):
            kind = record[4]
            if kind >= GLOW:
                self._blend = pygame.BLEND_RGB_ADD
                kind -= GLOW
                record = (*record[:4], kind, *record[5:])
            else:
                self._blend = pygame.BLEND_PREMULTIPLIED
            while clip < len(clips) and clips[clip][0] <= index:
                area = clips[clip][1]
                self._surface.set_clip(None if area is None else layout.physical(area))
                clip += 1
            if kind == KIND_IMAGE:
                while current + 1 < len(images) and images[current + 1][0] <= index:
                    current += 1
                self._draw_image(record, images[current][1])
            elif kind >= KIND_POLYGON:  # or a curve
                while runs[run][1] <= index:
                    run += 1
                ref = int(record[7])
                count, first = divmod(ref, BATCH_VERTICES)
                points = draw_list.polygon_vertices(runs[run][2], first, count)
                self._draw_polygon(record, points)
            else:
                self._draw_shape(record)

    def _draw_glow(self, record: tuple[float, ...]) -> None:
        self._blend = pygame.BLEND_RGB_ADD
        try:
            self._draw_shape((*record[:4], record[4] - GLOW, *record[5:]))
        finally:
            self._blend = pygame.BLEND_PREMULTIPLIED

    def _release_images(self, image_ids: list[int]) -> None:
        released = set(image_ids)
        for image_id in released:
            self._images.pop(image_id, None)
            self._opaque.discard(image_id)
            self._versions.pop(image_id, None)
        for key in [key for key in self._transformed if key[0] in released]:
            del self._transformed[key]

    # Images ---------------------------------------------------------------------------

    def _draw_image(self, record: tuple[float, ...], image: ImageData) -> None:
        x, y, hw, hh, _, rotation, sampling = record[:7]
        flash, smooth = divmod(int(sampling), 2)
        source = (record[12], record[13], record[14], record[15])
        s = self._scale
        x, y, hw, hh = x * s, y * s, hw * s, hh * s
        width, height = self._bounds.size
        if hw > width or hh > height:  # only transform the part that can be seen
            fitted = _fit_image(x, y, hw, hh, math.degrees(rotation), source, (width, height))
            if fitted is None:
                return
            x, y, hw, hh, source = fitted
        left, top, right, bottom = source
        x0, x1 = sorted((left, right))
        y0, y1 = sorted((top, bottom))
        if not (x1 > x0 and y1 > y0):
            return
        # Whole texels covering the source, scaled by the same factor, and shifted so the
        # source rectangle itself lands on the destination.
        # Rounding errors must not add a texel: that would stretch a narrow image a lot.
        crop = (
            math.floor(x0 + _TEXEL_ERROR), math.floor(y0 + _TEXEL_ERROR),
            math.ceil(x1 - _TEXEL_ERROR), math.ceil(y1 - _TEXEL_ERROR),
        )  # fmt: skip
        if crop[2] <= crop[0] or crop[3] <= crop[1]:
            crop = (math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1))
        per_x, per_y = 2.0 * hw / (x1 - x0), 2.0 * hh / (y1 - y0)
        size = (round((crop[2] - crop[0]) * per_x), round((crop[3] - crop[1]) * per_y))
        du = ((crop[0] + crop[2]) - (x0 + x1)) / 2.0 * per_x * (-1.0 if right < left else 1.0)
        dv = ((crop[1] + crop[3]) - (y0 + y1)) / 2.0 * per_y * (-1.0 if bottom < top else 1.0)
        if max(size) > 4 * max(width, height):  # extreme magnification: approximate
            size, du, dv = (round(2.0 * hw), round(2.0 * hh)), 0.0, 0.0
        if size[0] < 1 or size[1] < 1:
            return
        c, sn = math.cos(rotation), math.sin(rotation)
        cx, cy = x + du * c - dv * sn, y + du * sn + dv * c
        red, green, blue, alpha = record[8:12]
        tint: Rgba | None = None
        if red <= 1.0 >= green and blue <= 1.0 and not flash:
            tint = _premultiplied(red, green, blue, alpha)
        flips = (right < left, bottom < top)
        if self._versions.get(image.id, image.version) != image.version:
            self._release_images([image.id])
        look = tint or (red, green, blue, alpha, flash, record[7])
        key = (image.id, crop, flips, size, rotation, smooth, look)
        surface = self._transformed.get(key)
        if surface is None:
            surface = self._transform_image(
                image, crop, flips, size, rotation, bool(smooth), tint or (255, 255, 255, 255)
            )
            if surface is None:
                return
            if tint is None:
                color = int(record[7])
                target = (color >> 16, color >> 8 & 255, color & 255)
                surface = _brighten(surface, (red, green, blue), alpha, flash / 255.0, target)
            if rotation:
                # Turning leaves empty corners in the color of a texel. Light adds that color to
                # the picture, and so does SDL's blending on processors with AVX2.
                surface.blit(_white(surface), (0, 0), special_flags=pygame.BLEND_RGB_MIN)
            if image.id in self._opaque and alpha >= 1.0 and not rotation:
                surface = surface.convert(self._target)  # copying is faster than blending
            if len(self._transformed) >= _TRANSFORM_CACHE:
                self._transformed.clear()
            self._transformed[key] = surface
        w, h = surface.get_size()
        position = (math.floor(cx - w / 2 + 0.5), math.floor(cy - h / 2 + 0.5))
        blend = self._blend
        if blend == pygame.BLEND_PREMULTIPLIED and not surface.get_flags() & pygame.SRCALPHA:
            blend = 0
        self._surface.blit(surface, position, special_flags=blend)

    def _transform_image(
        self,
        image: ImageData,
        crop: tuple[int, int, int, int],
        flips: tuple[bool, bool],
        size: tuple[int, int],
        rotation: float,
        smooth: bool,
        tint: Rgba,
    ) -> pygame.Surface | None:
        """Crop, flip, scale, rotate and tint an image, keeping it premultiplied."""
        source = self._images.get(image.id)
        if source is None:
            # frombytes copies: the surface never aliases the image's pixels.
            source = pygame.image.frombytes(image.pixels, image.size, "RGBA")
            # SDL blends about ten times faster when the channels have the order of the target.
            source = _native(source)
            self._images[image.id] = source
            if image.pixels[3::4].count(255) == image.width * image.height:
                self._opaque.add(image.id)
            self._versions[image.id] = image.version
        area = pygame.Rect(crop[0], crop[1], crop[2] - crop[0], crop[3] - crop[1])
        area = area.clip(source.get_rect())
        if not area.w or not area.h:
            return None
        surface = source.subsurface(area)
        if flips[0] or flips[1]:
            surface = pygame.transform.flip(surface, *flips)
        if surface.get_size() != size and smooth:
            surface = _smooth_scale(surface, size)
        elif surface.get_size() != size:
            surface = pygame.transform.scale(surface, size)
        if rotation:
            degrees = -math.degrees(rotation)  # pygame turns counterclockwise
            if smooth:
                surface = pygame.transform.rotozoom(surface, degrees, 1.0)
            else:
                surface = pygame.transform.rotate(surface, degrees)
        if tint != (255, 255, 255, 255):
            if surface.get_parent() is source:
                surface = surface.copy()
            surface.fill(tint, special_flags=pygame.BLEND_RGBA_MULT)
        return surface

    # Polygons -------------------------------------------------------------------------

    def _draw_polygon(self, record: tuple[float, ...], points: tuple[float, ...]) -> None:
        x, y, _, _, kind, rotation, outline_width = record[:7]
        is_open = kind == KIND_CURVE
        s = self._scale
        x, y, outline_width = x * s, y * s, outline_width * s
        ix, iy = math.floor(x), math.floor(y)
        qx = round((x - ix) * _POLYGON_SUBPIXEL)
        qy = round((y - iy) * _POLYGON_SUBPIXEL)
        bounds = self._bounds
        margin = math.ceil(outline_width) + 4
        clip = (
            bounds.left - ix - margin,
            bounds.top - iy - margin,
            bounds.right - ix + margin,
            bounds.bottom - iy + margin,
        )
        c, sn = math.cos(rotation), math.sin(rotation)
        ox, oy = qx / _POLYGON_SUBPIXEL, qy / _POLYGON_SUBPIXEL
        vertices = [
            (ox + (lx * c - ly * sn) * s, oy + (lx * sn + ly * c) * s)
            for lx, ly in zip(points[0::2], points[1::2], strict=True)
        ]
        xs = [px for px, _ in vertices]
        ys = [py for _, py in vertices]
        # A curve reaches past its points by half its thickness, which margin includes.
        if max(xs) < clip[0] or min(xs) > clip[2] or max(ys) < clip[1] or min(ys) > clip[3]:
            return
        inside = min(xs) >= clip[0] and max(xs) <= clip[2]
        inside = inside and min(ys) >= clip[1] and max(ys) <= clip[3]
        key = (is_open, points, rotation, outline_width, qx, qy, s, None if inside else clip)
        mask = self._polygon_masks.get(key)
        if mask is None:
            make = _curve_mask if is_open else _polygon_mask
            mask = make(vertices, outline_width, None if inside else clip)
            size = mask[0].get_width() * mask[0].get_height() * (2 if mask[1] else 1)
            if (
                len(self._polygon_masks) >= _POLYGON_CACHE
                or self._polygon_pixels + size > _POLYGON_CACHE_PIXELS
            ):
                self._polygon_masks.clear()
                self._polygon_pixels = 0
            self._polygon_pixels += size
            self._polygon_masks[key] = mask
        fill = _rgba(record[8], record[9], record[10], record[11])
        line = _rgba(record[12], record[13], record[14], record[15]) if mask[1] else None
        surface, left, top = _color_mask(mask, fill, line)
        self._surface.blit(surface, (ix + left, iy + top), special_flags=self._blend)

    def _draw_shape(self, record: tuple[float, ...]) -> None:
        x, y, hw, hh, kind, rotation, outline_width = record[:7]
        if record[7] > 0.0:  # round corners: only the masks of polygons have smooth ones
            steps = min(max(math.ceil(math.sqrt(record[7] * self._scale) * 2), 2), 24)
            corners = rounded_corners(hw, hh, record[7], steps)
            self._draw_polygon(record, tuple(value for corner in corners for value in corner))
            return
        if self._scale != 1.0:
            s = self._scale
            x, y, hw, hh, outline_width = x * s, y * s, hw * s, hh * s, outline_width * s
        fill_alpha, outline_alpha = record[11], record[15]

        if kind == KIND_CIRCLE:
            if hw < TINY_RADIUS:
                self._draw_stamp(record, x, y, hw, hh, outline_width)
                return
        elif min(hw, hh) < THIN or 0.0 < outline_width < THIN:
            if rotation == 0.0:
                self._draw_thin_box(record, x, y, hw, hh, outline_width)
                return
            c, s = abs(math.cos(rotation)), abs(math.sin(rotation))
            if (hw * c + hh * s + 2) * (hw * s + hh * c + 2) * 4 <= _STAMP_PIXELS:
                self._draw_stamp(record, x, y, hw, hh, outline_width)
                return

        opaque = fill_alpha >= 1.0 and (outline_width == 0 or outline_alpha >= 1.0)
        opaque = opaque and self._blend == pygame.BLEND_PREMULTIPLIED
        if opaque:
            target = self._surface
            area = self._bounds
            fill = _rgba(record[8], record[9], record[10], 1.0)
            outline = _rgba(record[12], record[13], record[14], 1.0) if outline_width else fill
        else:
            area = self._shape_bounds(x, y, hw, hh, rotation)
            if not area.w or not area.h:
                return
            target = self._scratch_for(area)
            fill = _premultiplied(record[8], record[9], record[10], fill_alpha)
            outline = _premultiplied(record[12], record[13], record[14], outline_alpha)

        if kind == KIND_CIRCLE:
            if hw > POLYGON_RADIUS:
                _draw_big_circle(target, area, x, y, hw, fill, outline, outline_width)
            else:
                _draw_circle(target, x, y, hw, fill, outline, outline_width)
        elif rotation == 0.0:
            _draw_box(target, x, y, hw, hh, fill, outline, outline_width)
        else:
            _draw_rotated_box(target, area, x, y, hw, hh, rotation, fill, outline, outline_width)

        if not opaque:
            self._surface.blit(target, area.topleft, area, self._blend)

    def _shape_bounds(
        self, x: float, y: float, hw: float, hh: float, rotation: float
    ) -> pygame.Rect:
        if rotation == 0.0:
            ex, ey = hw, hh
        else:
            c, s = abs(math.cos(rotation)), abs(math.sin(rotation))
            ex, ey = hw * c + hh * s, hw * s + hh * c
        bounds = self._bounds
        left = max(math.floor(x - ex) - 1, bounds.left)
        top = max(math.floor(y - ey) - 1, bounds.top)
        right = min(math.ceil(x + ex) + 1, bounds.right)
        bottom = min(math.ceil(y + ey) + 1, bounds.bottom)
        return pygame.Rect(left, top, max(right - left, 0), max(bottom - top, 0))

    def _scratch_for(self, area: pygame.Rect) -> pygame.Surface:
        if self._scratch is None:
            self._scratch = pygame.Surface(self._bounds.size, pygame.SRCALPHA)
        self._scratch.fill(_CLEAR, area)
        return self._scratch

    # Exact (GPU-equivalent) coverage for thin shapes ---------------------------------

    def _draw_thin_box(
        self, record: tuple[float, ...], x: float, y: float, hw: float, hh: float, ow: float
    ) -> None:
        """An axis-aligned rectangle, as runs of pixels sharing one coverage value.

        Away from its edges, a rectangle's coverage only changes in the one
        pixel column (or row) each edge crosses, so a handful of fills on the
        scratch surface reproduce the GPU result exactly, whatever the length.
        """
        area = self._shape_bounds(x, y, hw, hh, 0.0)
        if not area.w or not area.h:
            return
        scratch = self._scratch_for(area)
        fill, line = _colors(record)
        inner_x, inner_y = hw - ow, hh - ow
        xs = (x - hw, x + hw, x - inner_x, x + inner_x) if ow > 0 else (x - hw, x + hw)
        ys = (y - hh, y + hh, y - inner_y, y + inner_y) if ow > 0 else (y - hh, y + hh)
        for left, right in _runs(xs, area.left, area.right):
            dx = abs(left + 0.5 - x) - hw
            for top, bottom in _runs(ys, area.top, area.bottom):
                dy = abs(top + 0.5 - y) - hh
                d = math.hypot(dx, dy) if dx > 0 and dy > 0 else max(dx, dy)
                color = _coverage(d, ow, fill, line)
                if color[3]:
                    scratch.fill(color, (left, top, right - left, bottom - top))
        self._surface.blit(scratch, area.topleft, area, self._blend)

    def _draw_stamp(
        self, record: tuple[float, ...], x: float, y: float, hw: float, hh: float, ow: float
    ) -> None:
        """A small shape, evaluated pixel by pixel like the GPU's fragment shader.

        Coverage masks depend only on geometry (with the position quantized to
        1/`_SUBPIXEL` pixel), so moving or recolored shapes reuse them; coloring
        a mask is two C-level operations.
        """
        ix, iy = math.floor(x), math.floor(y)
        qx, qy = round((x - ix) * _SUBPIXEL), round((y - iy) * _SUBPIXEL)
        geometry = (record[4], qx, qy, hw, hh, record[5], ow)
        fill = _rgba(record[8], record[9], record[10], record[11])
        line = _rgba(record[12], record[13], record[14], record[15]) if ow > 0 else None
        key = (geometry, fill, line)
        stamp = self._stamps.get(key)
        if stamp is None:
            mask = self._masks.get(geometry)
            if mask is None:
                if len(self._masks) >= _STAMP_CACHE:
                    self._masks.clear()
                kind, _, _, _, _, rotation, _ = geometry
                mask = _make_mask(kind, qx / _SUBPIXEL, qy / _SUBPIXEL, hw, hh, rotation, ow)
                self._masks[geometry] = mask
            if len(self._stamps) >= _STAMP_CACHE:
                self._stamps.clear()
            stamp = self._stamps[key] = _color_mask(mask, fill, line)
        surface, ox, oy = stamp
        self._surface.blit(surface, (ix + ox, iy + oy), special_flags=self._blend)


def _byte(unit: float) -> int:
    return int(unit * 255.0 + 0.5)


def _rgba(r: float, g: float, b: float, a: float) -> Rgba:
    return (int(r * 255.0 + 0.5), int(g * 255.0 + 0.5), int(b * 255.0 + 0.5), int(a * 255.0 + 0.5))


def _white(surface: pygame.Surface) -> pygame.Surface:
    """The same picture in white, premultiplied: no color can be more than that."""
    white = surface.copy()
    white.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_ADD)
    return white.premul_alpha()


def _brighten(
    surface: pygame.Surface, tint: Point3, alpha: float, flash: float, flash_color: Rgb
) -> pygame.Surface:
    """A premultiplied surface with a tint that may exceed 1, and blended toward a color.

    Surfaces can only be multiplied by up to 1, so a tint of 2.5 is the sum of the
    surface twice and half of it. A premultiplied color may not exceed its alpha, which
    is what white looks like: `white` holds that limit.
    """
    white = _white(surface)
    result: pygame.Surface | None = None
    for whole in range(max(1, math.ceil(max(tint)))):
        part = surface.copy()
        r, g, b = (_byte(min(1.0, max(0.0, channel - whole))) for channel in tint)
        part.fill((r, g, b, 255), special_flags=pygame.BLEND_RGBA_MULT)
        if result is None:
            result = part
        else:
            result.blit(part, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    assert result is not None
    result.blit(white, (0, 0), special_flags=pygame.BLEND_RGB_MIN)
    if flash:
        keep = _byte(1.0 - flash)
        result.fill((keep, keep, keep, 255), special_flags=pygame.BLEND_RGBA_MULT)
        r, g, b = (_byte(channel / 255.0 * flash) for channel in flash_color)
        white.fill((r, g, b, 255), special_flags=pygame.BLEND_RGBA_MULT)
        result.blit(white, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    if alpha < 1.0:
        k = _byte(alpha)
        result.fill((k, k, k, k), special_flags=pygame.BLEND_RGBA_MULT)
    return result


def _premultiplied(r: float, g: float, b: float, a: float) -> Rgba:
    k = a * 255.0
    return (int(r * k + 0.5), int(g * k + 0.5), int(b * k + 0.5), int(k + 0.5))


def _colors(record: tuple[float, ...]) -> tuple[Premultiplied, Premultiplied]:
    fa, oa = record[11], record[15]
    fill = (record[8] * fa, record[9] * fa, record[10] * fa, fa)
    line = (record[12] * oa, record[13] * oa, record[14] * oa, oa)
    return fill, line


def _coverage(d: float, ow: float, fill: Premultiplied, line: Premultiplied) -> Rgba:
    """The GPU fragment shader's color for a pixel whose center is ``d`` from the edge."""
    shape = min(max(0.5 - d, 0.0), 1.0)
    inner = min(max(0.5 - d - ow, 0.0), 1.0)
    edge = shape - inner
    return (
        _byte(fill[0] * inner + line[0] * edge),
        _byte(fill[1] * inner + line[1] * edge),
        _byte(fill[2] * inner + line[2] * edge),
        _byte(fill[3] * inner + line[3] * edge),
    )


def _runs(edges: tuple[float, ...], start: int, stop: int) -> list[tuple[int, int]]:
    """Split pixels ``start..stop-1`` into runs whose coverage is the same along this axis:
    single pixels next to each edge, and the stretches between them."""
    special = sorted({p for e in edges for p in (math.floor(e) - 1, math.floor(e))})
    runs = []
    position = start
    for p in special:
        if p < position or p >= stop:
            continue
        if p > position:
            runs.append((position, p))
        runs.append((p, p + 1))
        position = p + 1
    if position < stop:
        runs.append((position, stop))
    return runs


def _make_mask(
    kind: float, cx: float, cy: float, hw: float, hh: float, rotation: float, ow: float
) -> _Mask:
    """White, premultiplied coverage of a shape centered at ``(cx, cy)``: the fill
    area and (when outlined) the outline band, as separate surfaces."""
    c, s = math.cos(rotation), math.sin(rotation)
    ex = hw * abs(c) + hh * abs(s) + 1.0
    ey = hw * abs(s) + hh * abs(c) + 1.0
    left, top = math.floor(cx - ex), math.floor(cy - ey)
    right, bottom = math.ceil(cx + ex), math.ceil(cy + ey)
    inner_bytes = bytearray()
    band_bytes = bytearray()
    circle = kind == KIND_CIRCLE
    for row in range(top, bottom):
        dy = row + 0.5 - cy
        for column in range(left, right):
            dx = column + 0.5 - cx
            if circle:
                d = math.hypot(dx, dy) - hw
            else:
                u = abs(dx * c + dy * s) - hw
                v = abs(dy * c - dx * s) - hh
                d = math.hypot(u, v) if u > 0 and v > 0 else max(u, v)
            shape = min(max(0.5 - d, 0.0), 1.0)
            inner = min(max(0.5 - d - ow, 0.0), 1.0)
            inner_bytes += bytes((_byte(inner),)) * 4
            band_bytes += bytes((_byte(shape - inner),)) * 4
    size = (right - left, bottom - top)
    fill = pygame.image.frombytes(bytes(inner_bytes), size, "RGBA")
    band = pygame.image.frombytes(bytes(band_bytes), size, "RGBA") if ow > 0 else None
    return fill, band, left, top


def _color_mask(mask: _Mask, fill: Rgba, line: Rgba | None) -> tuple[pygame.Surface, int, int]:
    """Premultiplied ``fill * fill_coverage + line * band_coverage``."""
    fill_mask, band_mask, left, top = mask
    surface = fill_mask.copy()
    surface.fill(_premultiplied_bytes(fill), special_flags=pygame.BLEND_RGBA_MULT)
    if band_mask is not None and line is not None:
        band = band_mask.copy()
        band.fill(_premultiplied_bytes(line), special_flags=pygame.BLEND_RGBA_MULT)
        surface.blit(band, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
    return surface, left, top


def _polygon_mask(
    vertices: list[Point], outline_width: float, clip: tuple[int, int, int, int] | None
) -> _Mask:
    """Coverage of a polygon (pixel coordinates relative to its mask's origin), and of the
    band within ``outline_width`` of its edge, in `_make_mask`'s format.

    Rasterized at 4x (2x for large masks) and averaged down. ``clip`` limits the mask to
    the part of the target that can be seen, plus a margin wider than the outline.
    """
    xs = [px for px, _ in vertices]
    ys = [py for _, py in vertices]
    left, top = math.floor(min(xs)) - 2, math.floor(min(ys)) - 2
    right, bottom = math.ceil(max(xs)) + 2, math.ceil(max(ys)) + 2
    if clip is not None:
        left, top = max(left, clip[0]), max(top, clip[1])
        right, bottom = min(right, clip[2]), min(bottom, clip[3])
    size = (right - left, bottom - top)
    ss = 4 if size[0] * size[1] <= _POLYGON_FINE_PIXELS else 2
    fine = [((px - left) * ss, (py - top) * ss) for px, py in vertices]
    edge = (-ss, -ss, (size[0] + 1) * ss, (size[1] + 1) * ss)  # just outside the mask
    shape = pygame.Surface((size[0] * ss, size[1] * ss), pygame.SRCALPHA)
    # Clipping first keeps SDL's cost proportional to the mask, not to the polygon. The
    # edges clipping adds run outside the mask, so the even-odd fill inside is unchanged.
    outline = _clip(fine, *edge) if clip is not None else fine
    if len(outline) >= 3:
        pygame.draw.polygon(shape, (255, 255, 255, 255), outline)
    if outline_width <= 0:
        return pygame.transform.smoothscale(shape, size), None, left, top
    # The fill shows where the shape is farther than outline_width from every edge:
    # erase a band of that radius around each edge (rectangles plus round joins).
    inner = shape.copy()
    _draw_pen(inner, _CLEAR, fine, outline_width * ss, closed=True)
    shape.blit(inner, (0, 0), special_flags=pygame.BLEND_RGBA_SUB)  # shape - inner = band
    fill = pygame.transform.smoothscale(inner, size)
    return fill, pygame.transform.smoothscale(shape, size), left, top


def _curve_mask(
    points: list[Point], thickness: float, clip: tuple[int, int, int, int] | None
) -> _Mask:
    """Coverage of a line of round pens through ``points``, like `_polygon_mask`."""
    reach = thickness / 2 + 2
    xs = [px for px, _ in points]
    ys = [py for _, py in points]
    left, top = math.floor(min(xs) - reach), math.floor(min(ys) - reach)
    right, bottom = math.ceil(max(xs) + reach), math.ceil(max(ys) + reach)
    if clip is not None:
        left, top = max(left, clip[0]), max(top, clip[1])
        right, bottom = min(right, clip[2]), min(bottom, clip[3])
    size = (max(right - left, 1), max(bottom - top, 1))
    ss = 4 if size[0] * size[1] <= _POLYGON_FINE_PIXELS else 2
    shape = pygame.Surface((size[0] * ss, size[1] * ss), pygame.SRCALPHA)
    fine = [((px - left) * ss, (py - top) * ss) for px, py in points]
    _draw_pen(shape, (255, 255, 255, 255), fine, thickness / 2 * ss, closed=False)
    return pygame.transform.smoothscale(shape, size), None, left, top


def _draw_pen(
    surface: pygame.Surface, color: Rgba, points: list[Point], radius: float, *, closed: bool
) -> None:
    """Move a round pen from point to point: a rectangle for each edge, a circle for each
    point. Only what can reach the surface is drawn."""
    width, height = surface.get_size()
    edge = (-4.0, -4.0, width + 4.0, height + 4.0)
    reach = (edge[0] - radius, edge[1] - radius, edge[2] + radius, edge[3] + radius)
    for x1, y1 in points:
        if reach[0] <= x1 <= reach[2] and reach[1] <= y1 <= reach[3]:
            pygame.draw.circle(surface, color, (round(x1), round(y1)), max(1, round(radius)))
    ends = points[1:] + points[:1] if closed else points[1:]
    for (x1, y1), (x2, y2) in zip(points, ends, strict=False):
        length = math.hypot(x2 - x1, y2 - y1)
        if length > 0:
            nx, ny = -(y2 - y1) / length * radius, (x2 - x1) / length * radius
            band = [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)]
            band = _clip(band, *edge)
            if len(band) >= 3:
                pygame.draw.polygon(surface, color, band)


def _smooth_scale(surface: pygame.Surface, size: tuple[int, int]) -> pygame.Surface:
    """Magnified axes as the GPU renderer samples them; minified axes with SDL's area filter."""
    width, height = surface.get_size()
    if size[0] > width:
        surface = _magnify(surface, size[0], vertical=False)
    if size[1] > height:
        surface = _magnify(surface, size[1], vertical=True)
    if surface.get_size() != size:
        surface = pygame.transform.smoothscale(surface, size)
    return surface


def _magnify(surface: pygame.Surface, length: int, *, vertical: bool) -> pygame.Surface:
    """Stretch one axis to ``length`` pixels, interpolating linearly between texel centers.

    Pixel ``x`` samples texel ``u = (x + 0.5) * texels / length - 0.5``, clamped to the edge
    texels, as OpenGL's linear filter does. SDL's smoothscale samples ``x * (texels - 1) /
    length`` instead, which shrinks the image and shifts it toward its first texel.
    """
    width, height = surface.get_size()
    texels = height if vertical else width
    size = (width, length) if vertical else (length, height)
    add = pygame.BLEND_RGBA_ADD  # onto transparent pixels: an exact copy
    # Blits between different pixel formats take SDL's slow path: work in one format.
    surface = _native(surface)
    near = pygame.Surface(size, pygame.SRCALPHA)
    far = pygame.Surface(size, pygame.SRCALPHA)
    weights = bytearray()
    step = texels / length
    for x in range(length):
        u = min(max((x + 0.5) * step - 0.5, 0.0), texels - 1.0)
        i = int(u)
        j = min(i + 1, texels - 1)
        if vertical:
            near.blit(surface, (0, x), (0, i, width, 1), special_flags=add)
            far.blit(surface, (0, x), (0, j, width, 1), special_flags=add)
        else:
            near.blit(surface, (x, 0), (i, 0, 1, height), special_flags=add)
            far.blit(surface, (x, 0), (j, 0, 1, height), special_flags=add)
        weights.append(round((u - i) * 255))
    strip = (1, length) if vertical else (length, 1)
    for target, values in ((near, bytes(255 - w for w in weights)), (far, bytes(weights))):
        gray = bytes(v for v in values for _ in range(4))
        weight = _native(pygame.image.frombytes(gray, strip, "RGBA"))
        target.blit(
            pygame.transform.scale(weight, size), (0, 0), special_flags=pygame.BLEND_RGBA_MULT
        )
    near.blit(far, (0, 0), special_flags=add)
    return near


def _native(surface: pygame.Surface) -> pygame.Surface:
    """``surface`` in the pixel format of ``pygame.Surface(size, pygame.SRCALPHA)``."""
    native = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    if native.get_masks() == surface.get_masks():
        return surface
    native.blit(surface, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
    return native


def _premultiplied_bytes(color: Rgba) -> Rgba:
    r, g, b, a = color
    return ((r * a + 127) // 255, (g * a + 127) // 255, (b * a + 127) // 255, a)


# Whole-pixel shapes -----------------------------------------------------------------


def _draw_circle(
    target: pygame.Surface,
    x: float,
    y: float,
    radius: float,
    fill: Rgba,
    outline: Rgba,
    outline_width: float,
) -> None:
    # SDL circles are whole pixels: aacircle((cx, cy), r) covers pixel centers cx-r..cx+r,
    # i.e. a disk centered on (cx + 0.5, cy + 0.5) with radius r + 0.5. Flooring keeps
    # the center and radius within half a pixel of the GPU renderer's exact geometry.
    center = (math.floor(x), math.floor(y))
    if outline_width > 0:
        pygame.draw.aacircle(target, outline, center, math.floor(radius))
        inner = radius - outline_width
        if inner > 0:
            pygame.draw.aacircle(target, fill, center, math.floor(inner))
    else:
        pygame.draw.aacircle(target, fill, center, math.floor(radius))


def _box(x: float, y: float, hw: float, hh: float) -> pygame.Rect:
    # A pixel is covered when its center lies in [left, right): the same rule on
    # every edge, so touching rectangles neither overlap nor leave a gap.
    left, top = math.ceil(x - hw - 0.5), math.ceil(y - hh - 0.5)
    return pygame.Rect(left, top, math.ceil(x + hw - 0.5) - left, math.ceil(y + hh - 0.5) - top)


def _draw_box(
    target: pygame.Surface,
    x: float,
    y: float,
    hw: float,
    hh: float,
    fill: Rgba,
    outline: Rgba,
    outline_width: float,
) -> None:
    if outline_width > 0:
        pygame.draw.rect(target, outline, _box(x, y, hw, hh))
        hw, hh = hw - outline_width, hh - outline_width
        if hw <= 0 or hh <= 0:
            return
    pygame.draw.rect(target, fill, _box(x, y, hw, hh))


_INSET = 0.1
"""SDL fills a polygon's boundary pixels, which makes it look about 5% too large.
Drawing it this much smaller, with no offset, minimized the difference to the GPU
renderer over random rotated rectangles and big circles (sweeps of 0 to 0.5)."""


def _corners(x: float, y: float, hw: float, hh: float, rotation: float) -> list[Point]:
    c, s = math.cos(rotation), math.sin(rotation)
    hw, hh = hw - _INSET, hh - _INSET
    return [
        (x + lx * c - ly * s, y + lx * s + ly * c)
        for lx, ly in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    ]


def _draw_polygon(
    target: pygame.Surface, area: pygame.Rect, color: Rgba, points: list[Point]
) -> None:
    """Fill a convex polygon given in pixel coordinates, clipped to ``area`` first:
    SDL's cost grows with the polygon's unclipped height."""
    points = _clip(points, area.left - 2, area.top - 2, area.right + 2, area.bottom + 2)
    if len(points) >= 3:
        pygame.draw.polygon(target, color, points)


def _draw_rotated_box(
    target: pygame.Surface,
    area: pygame.Rect,
    x: float,
    y: float,
    hw: float,
    hh: float,
    rotation: float,
    fill: Rgba,
    outline: Rgba,
    outline_width: float,
) -> None:
    if outline_width > 0:
        _draw_polygon(target, area, outline, _corners(x, y, hw, hh, rotation))
        hw, hh = hw - outline_width, hh - outline_width
        if hw <= 0 or hh <= 0:
            return
    _draw_polygon(target, area, fill, _corners(x, y, hw, hh, rotation))


def _draw_big_circle(
    target: pygame.Surface,
    area: pygame.Rect,
    x: float,
    y: float,
    radius: float,
    fill: Rgba,
    outline: Rgba,
    outline_width: float,
) -> None:
    if outline_width > 0:
        _draw_polygon(target, area, outline, _disk(x, y, radius - _INSET, area))
        radius -= outline_width
        if radius <= _INSET:
            return
    _draw_polygon(target, area, fill, _disk(x, y, radius - _INSET, area))


def _disk(x: float, y: float, radius: float, area: pygame.Rect) -> list[Point]:
    """A polygon matching a disk within ``area`` (to within `_ARC_TOLERANCE`).

    Only the arc that can reach ``area`` is sampled, closed through the center;
    clipping then cuts it down to the visible part.
    """
    left, top, right, bottom = area.left - 2, area.top - 2, area.right + 2, area.bottom + 2
    corners = [(left, top), (right, top), (right, bottom), (left, bottom)]
    if all(math.hypot(px - x, py - y) <= radius for px, py in corners):
        return [(float(px), float(py)) for px, py in corners]
    step = 2.0 * math.acos(max(1.0 - _ARC_TOLERANCE / radius, -1.0))
    if left <= x <= right and top <= y <= bottom:
        start, span, center = 0.0, 2.0 * math.pi, []
    else:
        # Seen from an outside center, the area spans less than half a turn.
        toward = math.atan2((top + bottom) / 2 - y, (left + right) / 2 - x)
        offsets = [
            (math.atan2(py - y, px - x) - toward + math.pi) % (2.0 * math.pi) - math.pi
            for px, py in corners
        ]
        start, span, center = toward + min(offsets), max(offsets) - min(offsets), [(x, y)]
    count = max(math.ceil(span / step), 3)
    arc = [
        (
            x + radius * math.cos(start + span * i / count),
            y + radius * math.sin(start + span * i / count),
        )
        for i in range(count + 1)
    ]
    return arc + center


def _clip(points: list[Point], left: float, top: float, right: float, bottom: float) -> list[Point]:
    """Sutherland-Hodgman clipping of a convex polygon to a rectangle."""
    if all(left <= px <= right and top <= py <= bottom for px, py in points):
        return points
    for axis, limit, keep_below in (
        (0, left, False),
        (0, right, True),
        (1, top, False),
        (1, bottom, True),
    ):
        if not points:
            break
        clipped: list[Point] = []
        previous = points[-1]
        previous_in = (previous[axis] <= limit) if keep_below else (previous[axis] >= limit)
        for point in points:
            point_in = (point[axis] <= limit) if keep_below else (point[axis] >= limit)
            if point_in != previous_in:
                t = (limit - previous[axis]) / (point[axis] - previous[axis])
                crossing = (
                    previous[0] + (point[0] - previous[0]) * t,
                    previous[1] + (point[1] - previous[1]) * t,
                )
                clipped.append((limit, crossing[1]) if axis == 0 else (crossing[0], limit))
            if point_in:
                clipped.append(point)
            previous, previous_in = point, point_in
        points = clipped
    return points
