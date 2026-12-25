"""The backend-neutral command buffer every renderer consumes.

A frame is described entirely by a `DrawList`: a clear color plus a flat array of
shape records. Objects and the immediate-mode canvas *write* draw lists; render
backends *read* them. Nothing else crosses the boundary, which is what lets a
renderer be replaced without touching user code.

Each shape record is ``SHAPE_STRIDE`` 32-bit floats, in this order::

    0  x            center, pixels from the left edge
    1  y            center, pixels from the top edge
    2  half_width
    3  half_height
    4  kind         KIND_CIRCLE or KIND_RECTANGLE
    5  rotation     radians, clockwise on screen
    6  outline_width  pixels, drawn inside the shape's edge (0 = no outline)
    7  (reserved)
    8-11   fill rgba     0..1, straight (not premultiplied) alpha
    12-15  outline rgba  0..1, straight alpha

The layout is deliberately GPU-friendly (four vec4s, uploaded without repacking),
but it is plain data: the CPU renderer reads the very same records.

Records are always safe to render: rotation lies within one turn either way,
empty and non-finite shapes are dropped, and shapes with coordinates or sizes
beyond ``FAST_LIMIT`` pixels are either dropped (when they cannot reach the
viewport) or replaced by an equivalent shape near it (see `_fit`). Every
renderer therefore receives the same, float32-representable geometry,
whatever values the application used.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Callable
from fractions import Fraction
from typing import Any

from ..color import Color

SHAPE_STRIDE = 16
SHAPE_BYTES = SHAPE_STRIDE * 4
KIND_CIRCLE = 0.0
KIND_RECTANGLE = 1.0

FAST_LIMIT = 2.0**21
"""Coordinates and sizes below this (in pixels) are packed unchanged."""
FIT_RADIUS = 2.0**20
"""Radius used for circles far larger than any viewport (see `_fit`)."""
_MARGIN = 2.0
_FLOAT32_MAX = 3.4028234663852886e38
_EXACT_ABOVE = 2.0**46
"""Beyond this, float64 rounding nears 1/64 px, so fitting switches to exact fractions."""

_NO_COLOR = (0.0, 0.0, 0.0, 0.0)
_pack_shape = struct.Struct(f"{SHAPE_STRIDE}f").pack_into
_Geometry = tuple[float, float, float, float, float]  # x, y, half_width, half_height, outline
_Num = Callable[[float], Any]  # float, or Fraction for exact arithmetic


class DrawList:
    """One frame's worth of drawing, in submission (painter's) order.

    Records are packed into one reusable buffer, so steady-state frames allocate
    nothing here (measured 2x faster than growing an array each frame; see
    docs/PERFORMANCE.md).
    """

    __slots__ = ("_buffer", "clear_color", "count", "viewport")

    def __init__(self, capacity: int = 256, *, viewport: tuple[float, float] | None = None) -> None:
        self.clear_color: Color = Color(0, 0, 0)
        self._buffer = bytearray(capacity * SHAPE_BYTES)
        self.count = 0
        self.viewport = viewport
        """Logical size of the target. Without it, oversized shapes can only be dropped."""

    @property
    def data(self) -> memoryview[float]:
        """The packed records of this frame, as a flat view of 32-bit floats."""
        return memoryview(self._buffer)[: self.count * SHAPE_BYTES].cast("f")

    def reset(self, clear_color: Color) -> None:
        """Empty the list for a new frame, keeping its allocated memory."""
        self.clear_color = clear_color
        self.count = 0

    def add_shape(
        self,
        kind: float,
        x: float,
        y: float,
        half_width: float,
        half_height: float,
        rotation_degrees: float,
        fill: Color | None,
        outline: Color | None,
        outline_width: float,
        opacity: float,
    ) -> None:
        """Append one shape. Fully invisible shapes are dropped here, once, for every backend."""
        fr, fg, fb, fa = fill._unit if fill is not None else _NO_COLOR
        if outline is None or outline_width <= 0:
            orr, og, ob, oa = _NO_COLOR
            outline_width = 0.0
        else:
            orr, og, ob, oa = outline._unit
        fa *= opacity
        oa *= opacity
        if fa <= 0.0 and oa <= 0.0:
            return
        # False for nan and inf too. The literal is FAST_LIMIT, spelled out to
        # avoid a global lookup on the per-shape hot path.
        if not (
            abs(x) + abs(y) + half_width + half_height + outline_width < 2097152.0
            and half_width > 0.0 < half_height
        ):
            fitted = _fit(kind, x, y, half_width, half_height, rotation_degrees, outline_width,
                          self.viewport)  # fmt: skip
            if fitted is None:
                return
            x, y, half_width, half_height, outline_width = fitted
        if not -360.0 <= rotation_degrees <= 360.0:
            rotation_degrees %= 360.0
            if rotation_degrees != rotation_degrees:  # nan or infinite rotation
                return
        rotation = rotation_degrees * 0.017453292519943295  # same result as math.radians
        count = self.count
        buffer = self._buffer
        offset = count * 64  # SHAPE_BYTES
        if offset >= len(buffer):
            # A new buffer rather than resizing: views handed to renderers stay valid.
            buffer = bytearray(2 * len(buffer) or SHAPE_BYTES)
            buffer[:offset] = self._buffer[:offset]
            self._buffer = buffer
        _pack_shape(
            buffer, offset,
            x, y, half_width, half_height,
            kind, rotation, outline_width, 0.0,
            fr, fg, fb, fa,
            orr, og, ob, oa,
        )  # fmt: skip
        self.count = count + 1


def _fit(
    kind: float,
    x: float,
    y: float,
    half_width: float,
    half_height: float,
    rotation_degrees: float,
    outline_width: float,
    viewport: tuple[float, float] | None,
) -> _Geometry | None:
    """An equivalent, float32-safe geometry for an unusual shape, or None to drop it.

    Called for shapes beyond `FAST_LIMIT`, empty shapes, and non-finite values.
    Only what lies within the viewport (plus a small margin) is preserved: edges
    outside it are moved closer without crossing into it, and the inner edge of
    an outline is kept wherever it is visible. Rectangles are clipped exactly.
    Circles whose radius exceeds `FIT_RADIUS` near the viewport are redrawn with
    that radius, which bends a visible edge by at most
    ``(viewport diagonal / 2)**2 / (2 * FIT_RADIUS)`` pixels (0.3 px for a
    1920x1080 viewport).
    """
    values = (x, y, half_width, half_height, outline_width, rotation_degrees)
    if not all(math.isfinite(v) for v in values) or half_width <= 0.0 or half_height <= 0.0:
        return None
    outline_width = min(outline_width, min(half_width, half_height) + 1.0)
    largest = max(abs(x), abs(y), half_width, half_height)
    if viewport is None:
        if largest >= _FLOAT32_MAX:
            return None
        return x, y, half_width, half_height, outline_width
    num: _Num = Fraction if largest > _EXACT_ABOVE else float
    width, height = viewport
    if kind == KIND_CIRCLE:
        return _fit_circle(num, x, y, half_width, outline_width, width, height)
    return _fit_rectangle(
        num, x, y, half_width, half_height, rotation_degrees % 360.0, outline_width, width, height
    )


def _gap(num: _Num, d: float, d2: Any, r: Any) -> float:
    """``d - r`` (with ``d2 == d * d``), without the cancellation of subtracting
    two huge, nearly equal numbers."""
    total = num(d) + r
    if total <= 0:
        return d - float(r)
    return float((d2 - r * r) / total)


def _fit_circle(
    num: _Num, x: float, y: float, radius: float, outline: float, width: float, height: float
) -> _Geometry | None:
    cx, cy = width / 2, height / 2
    reach = math.hypot(width, height) / 2 + _MARGIN  # the screen lies within this of (cx, cy)
    dx, dy = num(x) - num(cx), num(y) - num(cy)
    d2 = dx * dx + dy * dy
    d = math.hypot(float(dx), float(dy))
    r = num(radius)
    if not d < math.inf or _gap(num, d, d2, r) > reach:
        return None  # entirely outside
    inner = r - num(outline)
    if d < FIT_RADIUS / 2:
        # Center nearby: only radii enclosing the whole screen are huge; pull them in.
        limit = d + reach + 1.0
        r_out = min(float(r), limit)
        r_in = min(float(inner), limit)
        return x, y, r_out, r_out, (r_out - r_in if outline > 0 else 0.0)
    # Center far away: move it to FIT_RADIUS from the screen, keeping each edge's
    # distance to the screen. Edges beyond `limit` are past the whole screen
    # either way, so they are capped there.
    ux, uy = float(dx) / d, float(dy) / d
    limit = FIT_RADIUS + reach + 1.0
    r_out = min(FIT_RADIUS - _gap(num, d, d2, r), limit)
    new_outline = 0.0
    if outline > 0:
        r_in = min(FIT_RADIUS - _gap(num, d, d2, inner), limit) if inner > 0 else 0.0
        new_outline = r_out - r_in if r_in > 0 else r_out + 1.0
    return cx + ux * FIT_RADIUS, cy + uy * FIT_RADIUS, r_out, r_out, new_outline


_RIGHT_ANGLES = ((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0))  # cos, sin of 0/90/180/270


def _fit_rectangle(
    num: _Num,
    x: float,
    y: float,
    half_width: float,
    half_height: float,
    degrees: float,
    outline: float,
    width: float,
    height: float,
) -> _Geometry | None:
    if degrees % 90.0 == 0.0:
        c, s = _RIGHT_ANGLES[int(degrees // 90.0)]
    else:
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    # A frame centred on the viewport, along the rectangle's axes. The viewport
    # plus margin is [-eu, eu] x [-ev, ev] there; (cu, cv) is the rectangle's center.
    wx, wy = width / 2, height / 2
    dx, dy = num(x) - num(wx), num(y) - num(wy)
    cu = dx * num(c) + dy * num(s)
    cv = dy * num(c) - dx * num(s)
    eu = wx * abs(c) + wy * abs(s) + _MARGIN + 1.0
    ev = wx * abs(s) + wy * abs(c) + _MARGIN + 1.0
    hw, hh, ow = num(half_width), num(half_height), num(outline)
    if cu - hw > eu or cu + hw < -eu or cv - hh > ev or cv + hh < -ev:
        return None
    hollow = outline < min(half_width, half_height)  # some fill shows inside the outline
    band = min(outline, FIT_RADIUS)
    u0 = _clip_side(cu - hw, ow, outline, eu, band, hollow)
    u1 = -_clip_side(-(cu + hw), ow, outline, eu, band, hollow)
    v0 = _clip_side(cv - hh, ow, outline, ev, band, hollow)
    v1 = -_clip_side(-(cv + hh), ow, outline, ev, band, hollow)
    if not hollow:
        band = min(u1 - u0, v1 - v0) / 2 + 1.0
    uc, vc = (u0 + u1) / 2, (v0 + v1) / 2
    return wx + uc * c - vc * s, wy + uc * s + vc * c, (u1 - u0) / 2, (v1 - v0) / 2, band


def _clip_side(
    edge: Any, ow: Any, outline: float, reach: float, band: float, hollow: bool
) -> float:
    """Where to put a rectangle's low edge, in a frame where the viewport is [-reach, reach].

    The outline drawn inward from the result, ``band`` wide, must cover the same
    part of the viewport as the original one (``ow`` wide). The high edge uses
    this with every coordinate negated.
    """
    if edge >= -reach:
        return float(edge)  # visible: unchanged
    if not hollow:
        return float(max(edge, -reach - 1.0))  # all outline; any off-screen edge will do
    inner = edge + ow
    if inner <= -reach:
        return float(max(edge, -reach - band - 1.0))  # the outline is off-screen too
    if inner <= reach:
        return float(inner) - band  # the inner edge is visible: keep it there
    # The viewport lies within the outline band.
    return float(edge) if outline <= FIT_RADIUS else reach + 1.0 - band
