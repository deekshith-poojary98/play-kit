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

Known differences from the GPU renderer: edges of rotated rectangles and of
circles above `POLYGON_RADIUS` are aliased, and other edges are snapped to whole
pixels or antialiased slightly differently (by up to a pixel).
"""

from __future__ import annotations

import math
import struct

from .._pygame import pygame
from ..errors import BackendError, LifecycleError
from .backend import BackendKind
from .drawlist import KIND_CIRCLE, SHAPE_STRIDE, DrawList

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

Rgba = tuple[int, int, int, int]
Premultiplied = tuple[float, float, float, float]
Point = tuple[float, float]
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

    def __init__(self, surface: pygame.Surface, *, scale: float = 1.0) -> None:
        self._surface = surface
        self._bounds = surface.get_rect()
        self._scale = scale
        self._scratch: pygame.Surface | None = None
        self._masks: dict[tuple[float, ...], _Mask] = {}
        self._stamps: dict[tuple[object, ...], tuple[pygame.Surface, int, int]] = {}
        self._closed = False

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

    def render(self, draw_list: DrawList) -> None:
        if self._closed:
            raise LifecycleError("This renderer has been closed and can't draw anymore.")
        r, g, b, _ = draw_list.clear_color._unit
        try:
            self._surface.fill((_byte(r), _byte(g), _byte(b)))
            for record in _RECORD.iter_unpack(draw_list.data):
                self._draw_shape(record)
        except pygame.error as exc:
            raise BackendError(f"The CPU renderer failed while drawing: {exc}") from exc

    def read_pixels(self) -> bytes:
        if self._closed:
            raise LifecycleError("This renderer has been closed; its image is gone.")
        return pygame.image.tobytes(self._surface, "RGBA")

    def close(self) -> None:
        self._closed = True
        self._scratch = None
        self._masks.clear()
        self._stamps.clear()

    def _draw_shape(self, record: tuple[float, ...]) -> None:
        x, y, hw, hh, kind, rotation, outline_width = record[:7]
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
            self._surface.blit(target, area.topleft, area, pygame.BLEND_PREMULTIPLIED)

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
        self._surface.blit(scratch, area.topleft, area, pygame.BLEND_PREMULTIPLIED)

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
        self._surface.blit(surface, (ix + ox, iy + oy), special_flags=pygame.BLEND_PREMULTIPLIED)


def _byte(unit: float) -> int:
    return int(unit * 255.0 + 0.5)


def _rgba(r: float, g: float, b: float, a: float) -> Rgba:
    return (int(r * 255.0 + 0.5), int(g * 255.0 + 0.5), int(b * 255.0 + 0.5), int(a * 255.0 + 0.5))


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
