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
"""

from __future__ import annotations

import math
import struct

from ..color import Color

SHAPE_STRIDE = 16
SHAPE_BYTES = SHAPE_STRIDE * 4
KIND_CIRCLE = 0.0
KIND_RECTANGLE = 1.0

_NO_COLOR = (0.0, 0.0, 0.0, 0.0)
_pack_shape = struct.Struct(f"{SHAPE_STRIDE}f").pack_into


class DrawList:
    """One frame's worth of drawing, in submission (painter's) order.

    Records are packed into one reusable buffer, so steady-state frames allocate
    nothing here (measured 2x faster than growing an array each frame; see
    docs/PERFORMANCE.md).
    """

    __slots__ = ("_buffer", "clear_color", "count")

    def __init__(self, capacity: int = 256) -> None:
        self.clear_color: Color = Color(0, 0, 0)
        self._buffer = bytearray(capacity * SHAPE_BYTES)
        self.count = 0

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
        offset = self.count * SHAPE_BYTES
        if offset + SHAPE_BYTES > len(self._buffer):
            # A new buffer rather than resizing: views handed to renderers stay valid.
            grown = bytearray(2 * len(self._buffer) or SHAPE_BYTES)
            grown[:offset] = self._buffer[:offset]
            self._buffer = grown
        _pack_shape(
            self._buffer, offset,
            x, y, half_width, half_height,
            kind, math.radians(rotation_degrees), outline_width, 0.0,
            fr, fg, fb, fa,
            orr, og, ob, oa,
        )  # fmt: skip
        self.count += 1
