"""CPU renderer: rasterizes draw lists into SDL software surfaces (system memory).

All pixel work happens on the CPU through SDL's C drawing routines. Opaque
shapes are drawn straight onto the target. Translucent shapes, and shapes with a
see-through fill, are drawn onto a scratch surface in premultiplied-alpha colors
(drawing there *replaces* pixels, so an outline never shows through its own
fill, and antialiased edges blend toward transparent correctly) and then
composited onto the target with one premultiplied blit. That reproduces the GPU
renderer's compositing.

Known differences from the GPU renderer: rotated rectangles have aliased edges,
and antialiasing of curved edges differs by up to a pixel.
"""

from __future__ import annotations

import math
import os
import struct

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from .backend import BackendKind
from .drawlist import KIND_CIRCLE, SHAPE_STRIDE, DrawList

_RECORD = struct.Struct(f"{SHAPE_STRIDE}f")
_CLEAR = (0, 0, 0, 0)

Rgba = tuple[int, int, int, int]


class SoftwareBackend:
    """Renders draw lists on the CPU into a window surface or an offscreen image."""

    kind: BackendKind = "cpu"
    name = "software"
    device = "CPU (SDL software surfaces)"
    hardware_accelerated = False

    def __init__(self, surface: pygame.Surface) -> None:
        self._surface = surface
        self._bounds = surface.get_rect()
        self._scratch: pygame.Surface | None = None

    @classmethod
    def offscreen(cls, width: int, height: int) -> SoftwareBackend:
        return cls(pygame.Surface((width, height)))

    def render(self, draw_list: DrawList) -> None:
        r, g, b, _ = draw_list.clear_color._unit
        self._surface.fill((_byte(r), _byte(g), _byte(b)))
        for record in _RECORD.iter_unpack(draw_list.data):
            self._draw_shape(record)

    def read_pixels(self) -> bytes:
        return pygame.image.tobytes(self._surface, "RGBA")

    def close(self) -> None:
        self._scratch = None

    def _draw_shape(self, record: tuple[float, ...]) -> None:
        x, y, hw, hh, kind, rotation, outline_width = record[:7]
        fill_alpha, outline_alpha = record[11], record[15]
        opaque = fill_alpha >= 1.0 and (outline_width == 0 or outline_alpha >= 1.0)

        if opaque:
            target = self._surface
            fill = _rgba(record[8], record[9], record[10], 1.0)
            outline = _rgba(record[12], record[13], record[14], 1.0)
        else:
            area = self._shape_bounds(x, y, hw, hh, rotation)
            if not area.w or not area.h:
                return
            target = self._scratch_for(area)
            fill = _premultiplied(record[8], record[9], record[10], fill_alpha)
            outline = _premultiplied(record[12], record[13], record[14], outline_alpha)

        if kind == KIND_CIRCLE:
            _draw_circle(target, x, y, hw, fill, outline, outline_width)
        elif rotation == 0.0:
            _draw_box(target, x, y, hw, hh, fill, outline, outline_width)
        else:
            _draw_rotated_box(target, x, y, hw, hh, rotation, fill, outline, outline_width)

        if not opaque:
            self._surface.blit(target, area.topleft, area, pygame.BLEND_PREMULTIPLIED)

    def _shape_bounds(
        self, x: float, y: float, hw: float, hh: float, rotation: float
    ) -> pygame.Rect:
        c, s = abs(math.cos(rotation)), abs(math.sin(rotation))
        ex, ey = hw * c + hh * s, hw * s + hh * c
        left, top = math.floor(x - ex) - 1, math.floor(y - ey) - 1
        right, bottom = math.ceil(x + ex) + 1, math.ceil(y + ey) + 1
        return pygame.Rect(left, top, right - left, bottom - top).clip(self._bounds)

    def _scratch_for(self, area: pygame.Rect) -> pygame.Surface:
        if self._scratch is None:
            self._scratch = pygame.Surface(self._bounds.size, pygame.SRCALPHA)
        self._scratch.fill(_CLEAR, area)
        return self._scratch


def _byte(unit: float) -> int:
    return int(unit * 255.0 + 0.5)


def _rgba(r: float, g: float, b: float, a: float) -> Rgba:
    return (_byte(r), _byte(g), _byte(b), _byte(a))


def _premultiplied(r: float, g: float, b: float, a: float) -> Rgba:
    return (_byte(r * a), _byte(g * a), _byte(b * a), _byte(a))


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
    left, top = round(x - hw), round(y - hh)
    return pygame.Rect(left, top, round(x + hw) - left, round(y + hh) - top)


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


def _corners(
    x: float, y: float, hw: float, hh: float, rotation: float
) -> list[tuple[float, float]]:
    c, s = math.cos(rotation), math.sin(rotation)
    return [
        (x + lx * c - ly * s - 0.5, y + lx * s + ly * c - 0.5)
        for lx, ly in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    ]


def _draw_rotated_box(
    target: pygame.Surface,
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
        pygame.draw.polygon(target, outline, _corners(x, y, hw, hh, rotation))
        hw, hh = hw - outline_width, hh - outline_width
        if hw <= 0 or hh <= 0:
            return
    pygame.draw.polygon(target, fill, _corners(x, y, hw, hh, rotation))
