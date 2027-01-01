"""The backend-neutral command buffer every renderer consumes.

A frame is described entirely by a `DrawList`: a clear color, a flat array of
records, and the images and polygon vertices those records refer to. Objects and
the immediate-mode canvas *write* draw lists; render backends *read* them.
Nothing else crosses the boundary, which is what lets a renderer be replaced
without touching user code.

Each record is ``SHAPE_STRIDE`` 32-bit floats. Circles and rectangles::

    0  x            center, pixels from the left edge
    1  y            center, pixels from the top edge
    2  half_width
    3  half_height
    4  kind         KIND_CIRCLE or KIND_RECTANGLE
    5  rotation     radians, clockwise on screen
    6  outline_width  pixels, drawn inside the shape's edge (0 = no outline)
    7  corner radius  of a rectangle with round corners, otherwise 0
    8-11   fill rgba     0..1, straight (not premultiplied) alpha
    12-15  outline rgba  0..1, straight alpha

Images (``KIND_IMAGE``) use slot 6 for ``smooth + 2 * flash``: smooth is 1 for linear
filtering and 0 for the nearest texel, and flash is a whole number from 0 to 255, how
far the image is blended toward the flash color, which slot 7 holds as ``0xRRGGBB``.
Slots 8-11 are the tint (straight alpha, opacity applied) with its color already
multiplied by the brightness, so it may exceed 1; the result is limited to white. The
remaining slots, 12-15, are the source rectangle in texels of the image: left, top, right,
bottom, with right < left or bottom < top for a flipped image. The image itself
is the entry of `DrawList.images` in effect at that record.

Polygons (``KIND_POLYGON``) are records like rectangles whose half sizes bound
their vertices; slot 7 holds ``first + count * BATCH_VERTICES``: where the
polygon's ``count`` vertices start within its batch of `DrawList.vertex_data`,
and how many there are. Vertices are relative to the record's center and not
rotated. They are stored in batches of ``UNIFORM_BLOCK_BYTES`` (two vertices per
16 bytes, each polygon starting on a 16-byte boundary), so a renderer can hand
one batch at a time to a uniform block of OpenGL 3.3's guaranteed minimum size.
Curves (``KIND_CURVE``) are stored like polygons, but their vertices are the points of an
open line. Slot 6 is its thickness, and slots 8-11 its color. Its ends and corners are round.

A polygon never spans two batches. `DrawList.polygon_runs` lists the consecutive
polygon records sharing a batch.

The layout is deliberately GPU-friendly (four vec4s, uploaded without repacking),
but it is plain data: the CPU renderer reads the very same records.

Records are always safe to render: rotation lies within one turn either way,
empty and non-finite shapes are dropped, and shapes with coordinates or sizes
beyond ``FAST_LIMIT`` pixels are either dropped (when they cannot reach the
viewport) or replaced by an equivalent shape near it (see `_fit`). Every
renderer therefore receives the same, float32-representable geometry,
whatever values the application used.

Objects and the canvas add records in their own coordinates. `DrawList.transform`, set by
the camera and by groups, places them on screen before they are packed, in 64-bit floats,
so renderers know nothing of cameras. Records may also be added out of order: `set_layer`
names the layer of what follows, and `arrange` sorts by it before the frame is rendered.

Any kind may have `GLOW` added to it: the color is then added to what is there, like light.

`DrawList.clips` lists where the area that may be drawn on changes, in logical pixels.

`DrawList.effects` lists where the `Effect` of sprites changes, and `DrawList.effect` is the
one for the whole picture. Renderers that cannot run them draw the same records without.

A frame with no image, polygon or clipping has empty `images`, `polygon_runs` and `clips`;
renderers then draw every record in one go, exactly as before any of them existed.
"""

from __future__ import annotations

import itertools
import math
import struct
from bisect import bisect_right
from collections.abc import Callable, Sequence
from fractions import Fraction
from functools import lru_cache
from operator import itemgetter
from typing import TYPE_CHECKING, Any

from ..color import Color

if TYPE_CHECKING:
    from ..click import ClickArea
    from ..effects import Effect
    from ..timeline import Timeline
    from .resources import ImageData

SHAPE_STRIDE = 16
SHAPE_BYTES = SHAPE_STRIDE * 4
KIND_CIRCLE = 0.0
KIND_RECTANGLE = 1.0
KIND_IMAGE = 2.0
KIND_POLYGON = 3.0
KIND_CURVE = 4.0
GLOW = 8.0
"""Added to the kind of a record whose color is added to the picture instead of covering it."""

UNIFORM_BLOCK_BYTES = 16384
"""Bytes of polygon vertices per batch: OpenGL 3.3's minimum GL_MAX_UNIFORM_BLOCK_SIZE."""
BATCH_VERTICES = UNIFORM_BLOCK_BYTES // 8
"""Vertices per batch (2,048): two float32 (x, y) pairs per 16-byte vec4."""
MAX_POLYGON_VERTICES = 256
"""Most vertices one polygon may have. Every pixel looks at every edge."""
_MAX_RECORD_VERTICES = BATCH_VERTICES - 1
"""Most vertices of one record: clipping a huge polygon can add some."""
_BATCH_SLOTS = UNIFORM_BLOCK_BYTES // 16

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
Transform = tuple[float, float, float, float, float, float, float]
"""``(a, b, tx, ty, scale, degrees, opacity)``: a point (x, y) goes to
``(a * x - b * y + tx, b * x + a * y + ty)``, where a and b are the scale times the cosine
and the sine of the rotation."""
ClipRect = tuple[float, float, float, float]
"""``(left, top, right, bottom)`` on the canvas, in logical pixels."""
PlacedArea = tuple[float, float, float, float, "ClickArea", "ClipRect | None"]
"""The start of the `Transform` of a clickable area, the area, and where it is cut off."""
GroupState = tuple["Transform | None", "Transform | None", float]
MAX_TEXT_DETAIL = 8
_Num = Callable[[float], Any]  # float, or Fraction for exact arithmetic


@lru_cache(maxsize=512)
def _vertex_struct(count: int) -> struct.Struct:
    return struct.Struct(f"{2 * count}f")


class DrawList:
    """One frame's worth of drawing, in submission (painter's) order.

    Records are packed into one reusable buffer, so steady-state frames allocate
    nothing here (measured 2x faster than growing an array each frame; see
    docs/PERFORMANCE.md).
    """

    __slots__ = (
        "_areas",
        "_batch_slots",
        "_buffer",
        "_camera",
        "_clip",
        "_last_image",
        "_layers",
        "_level",
        "_local",
        "_scroll",
        "_vertices",
        "clear_color",
        "clickable",
        "clips",
        "count",
        "effect",
        "effects",
        "glow",
        "images",
        "pixel_scale",
        "polygon_runs",
        "time",
        "timeline",
        "transform",
        "vertex_batches",
        "viewport",
    )

    def __init__(self, capacity: int = 256, *, viewport: tuple[float, float] | None = None) -> None:
        self.clear_color: Color = Color(0, 0, 0)
        self._buffer = bytearray(capacity * SHAPE_BYTES)
        self.count = 0
        self.viewport = viewport
        """Logical size of the target. Without it, oversized shapes can only be dropped."""
        self.pixel_scale = 1.0
        """Physical pixels per logical pixel. Text uses it to rasterize sharp glyphs."""
        self.images: list[tuple[int, ImageData]] = []
        """``(first record, image)`` wherever the image used by image records changes.
        Holding them keeps every image of the frame alive until the next `reset`."""
        self.polygon_runs: list[list[int]] = []
        """``[first record, end record, batch]`` for each run of polygons sharing a batch."""
        self.clips: list[tuple[int, ClipRect | None]] = []
        """``(first record, area)`` wherever the area that is drawn on changes. None: all."""
        self._clip: ClipRect | None = None
        self.effects: list[tuple[int, Effect | None]] = []
        """``(first record, effect)`` wherever the effect of the records changes."""
        self.effect: Effect | None = None
        """What the whole picture goes through at the end."""
        self.time = 0.0
        """Seconds, for effects."""
        self.vertex_batches = 0
        self._vertices = bytearray()
        self._batch_slots = _BATCH_SLOTS  # the first polygon starts a batch
        self._last_image: ImageData | None = None
        self.transform: Transform | None = None
        """Where added records go, or None to leave them where they are."""
        self._camera: tuple[float, float, float] | None = None
        self._local: Transform | None = None
        self._scroll = 1.0
        self._layers: list[tuple[tuple[int, float], int]] = []
        self._areas: list[tuple[tuple[int, float], PlacedArea]] = []
        self._level = 0
        self.glow = 0.0
        """Added to the kind of the records that follow: `GLOW` to brighten what is below."""
        self.timeline: Timeline | None = None
        """The clock of the scene whose objects follow, for animated sprites and particles."""
        self.clickable = True

    @property
    def data(self) -> memoryview[float]:
        """The packed records of this frame, as a flat view of 32-bit floats."""
        return memoryview(self._buffer)[: self.count * SHAPE_BYTES].cast("f")

    @property
    def vertex_data(self) -> memoryview:
        """Polygon vertices: `vertex_batches` blocks of exactly ``UNIFORM_BLOCK_BYTES``."""
        return memoryview(self._vertices)[: self.vertex_batches * UNIFORM_BLOCK_BYTES]

    def polygon_vertices(self, batch: int, first: int, count: int) -> tuple[float, ...]:
        """One polygon's vertices as ``(x0, y0, x1, y1, ...)``, relative to its center."""
        offset = batch * UNIFORM_BLOCK_BYTES + first * 8
        return _vertex_struct(count).unpack_from(self._vertices, offset)

    def reset(self, clear_color: Color) -> None:
        """Empty the list for a new frame, keeping its allocated memory."""
        self.clear_color = clear_color
        self.count = 0
        if self.images:
            self.images.clear()
            self._last_image = None
        if self.vertex_batches:
            self.polygon_runs.clear()
            self.vertex_batches = 0
            self._batch_slots = _BATCH_SLOTS
        self.transform = self._camera = self._local = None
        self._scroll = 1.0
        self._level = 0
        self.glow = 0.0
        self.timeline = None
        self.clickable = True
        self.clips.clear()
        self._clip = None
        self.effects.clear()
        self.effect = None
        self._layers.clear()
        self._areas.clear()

    # Camera and groups -----------------------------------------------------------

    def look_at(self, x: float, y: float, zoom: float) -> None:
        """Show ``(x, y)`` in the middle of the viewport, for the records that follow."""
        self._camera = (x, y, zoom)
        self._place()

    @property
    def scroll(self) -> float:
        """How much the camera moves the records that follow."""
        return self._scroll

    @scroll.setter
    def scroll(self, value: float) -> None:
        self._scroll = value
        self._place()

    def enter_group(
        self, x: float, y: float, scale: float, degrees: float, opacity: float, scroll: float
    ) -> GroupState:
        """Add records relative to a group, until `leave_group` with the returned state."""
        state = (self.transform, self._local, self._scroll)
        angle = _radians(degrees) or 0.0
        a, b = scale * math.cos(angle), scale * math.sin(angle)
        local = (a, b, x, y, scale, degrees, opacity)
        self._local = local if self._local is None else _combine(self._local, local)
        self._scroll *= scroll
        self._place()
        return state

    def leave_group(self, state: GroupState) -> None:
        self.transform, self._local, self._scroll = state

    def enter_clip(self, x: float, y: float, width: float, height: float) -> ClipRect | None:
        """Draw what follows only inside a rectangle around ``(x, y)``, and inside those
        entered before. Returns the area to give to `leave_clip` afterwards."""
        before = self._clip
        if self.transform is not None:
            a, b, tx, ty = self.transform[:4]
            if abs(a) > 1e-9 * abs(b) and abs(b) > 1e-9 * abs(a):
                raise ValueError(
                    "Clipping needs straight edges, but this is inside a group that is turned. "
                    "Use quarter turns, or turn the objects inside instead."
                )
            x, y = a * x - b * y + tx, b * x + a * y + ty
            if abs(b) > abs(a):
                width, height = height, width
            size = abs(a) + abs(b)
            width, height = width * size, height * size
        area = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
        if before is not None:
            left, top = max(area[0], before[0]), max(area[1], before[1])
            area = (left, top, max(min(area[2], before[2]), left),
                    max(min(area[3], before[3]), top))  # fmt: skip
        self._set_clip(area)
        return before

    def leave_clip(self, before: ClipRect | None) -> None:
        self._set_clip(before)

    def _set_clip(self, area: ClipRect | None) -> None:
        self._clip = area
        if self.clips and self.clips[-1][0] == self.count:
            self.clips.pop()  # nothing was drawn in it
        if area != (self.clips[-1][1] if self.clips else None):
            self.clips.append((self.count, area))

    def set_effect(self, effect: Effect | None) -> None:
        """Name the effect of the images that follow."""
        if self.effects and self.effects[-1][0] == self.count:
            self.effects.pop()
        if effect is not (self.effects[-1][1] if self.effects else None):
            self.effects.append((self.count, effect))

    @property
    def text_detail(self) -> int:
        """How many times larger than usual glyphs are needed, to look sharp when zoomed in.

        Always a power of two: every other size would need its own glyph atlas."""
        size = 1.0 if self.transform is None else self.transform[4]
        detail = 1
        while detail < size and detail < MAX_TEXT_DETAIL:
            detail *= 2
        return detail

    def _place(self) -> None:
        view, local = self._view(), self._local
        if view is None or local is None:
            self.transform = view if local is None else local
        else:
            self.transform = _combine(view, local)

    def _view(self) -> Transform | None:
        if self._camera is None or self.viewport is None:
            return None
        x, y, zoom = self._camera
        middle_x, middle_y = self.viewport[0] / 2, self.viewport[1] / 2
        scroll = self._scroll
        size = zoom**scroll
        # Whole physical pixels: neighboring tiles then never blend at their common edge.
        fine = self.pixel_scale
        tx = middle_x - (middle_x + (x - middle_x) * scroll) * size
        ty = middle_y - (middle_y + (y - middle_y) * scroll) * size
        if abs(tx) < _EXACT_ABOVE and abs(ty) < _EXACT_ABOVE:
            tx, ty = math.floor(tx * fine + 0.5) / fine, math.floor(ty * fine + 0.5) / fine
        if size == 1.0 and tx == 0.0 and ty == 0.0:
            return None
        return (size, 0.0, tx, ty, size, 0.0, 1.0)

    def _hidden(self, x: float, y: float, reach: float) -> bool:
        """Whether something with this reach is surely outside the viewport."""
        if self.viewport is None:
            return False
        width, height = self.viewport
        reach += 1.0  # for smooth edges
        if self._clip is not None:
            left, top, right, bottom = self._clip
            if x + reach < left or y + reach < top or x - reach > right or y - reach > bottom:
                return True
        return x + reach < 0.0 or y + reach < 0.0 or x - reach > width or y - reach > height

    # Layers ----------------------------------------------------------------------

    def set_layer(self, layer: float) -> None:
        """Name the layer of the records that follow."""
        self._layers.append(((self._level, layer), self.count))

    def begin_level(self, level: int, timeline: Timeline, *, clickable: bool = False) -> None:
        """What follows is part of another scene, above all layers of the lower levels."""
        self._level, self.timeline, self.clickable = level, timeline, clickable

    def cover(self, color: Color, opacity: float) -> None:
        """Lay a color over everything that was drawn so far."""
        if self.viewport is None:
            return
        width, height = self.viewport
        self._level += 1
        self.set_layer(math.inf)
        transform, self.transform = self.transform, None
        self.add_shape(
            KIND_RECTANGLE, width / 2, height / 2, width / 2 + 2, height / 2 + 2, 0.0,
            color, None, 0.0, opacity,
        )  # fmt: skip
        self.transform = transform

    def arrange(self) -> None:
        """Sort the records by layer. Equal layers keep the order in which they were added."""
        starts = self._layers
        ends = [start for _, start in starts[1:]] + [self.count]
        pieces = [
            (layer, start, end)
            for (layer, start), end in zip(starts, ends, strict=True)
            if start < end
        ]
        ordered = sorted(pieces, key=lambda piece: piece[0])
        if ordered == pieces:
            return
        old = memoryview(self._buffer)
        buffer = bytearray(len(old))
        image_starts = [start for start, _ in self.images]
        images: list[tuple[int, ImageData]] = []
        runs: list[list[int]] = []
        clips: list[tuple[int, ClipRect | None]] = []
        effects: list[tuple[int, Effect | None]] = []
        position = 0
        for _, start, end in ordered:
            size = end - start
            buffer[position * SHAPE_BYTES : (position + size) * SHAPE_BYTES] = old[
                start * SHAPE_BYTES : end * SHAPE_BYTES
            ]
            shift = position - start
            for first, image in self.images[max(0, bisect_right(image_starts, start) - 1) :]:
                if first >= end:
                    break
                if not images or images[-1][1] is not image:
                    images.append((max(first, start) + shift, image))
            if self.clips:
                _move_entries(self.clips, clips, start, end, shift)
            if self.effects:
                _move_entries(self.effects, effects, start, end, shift)
            for first, last, batch in self.polygon_runs:
                if first < end and last > start:
                    runs.append([max(first, start) + shift, min(last, end) + shift, batch])
            position += size
        self._buffer = buffer
        self.images[:] = images
        self.polygon_runs[:] = runs
        self.clips[:] = clips
        self.effects[:] = effects

    # Clickable areas ---------------------------------------------------------------

    def add_area(self, area: ClickArea) -> None:
        """Note where an area is. It leaves no record: renderers never see areas."""
        a, b, tx, ty = (1.0, 0.0, 0.0, 0.0) if self.transform is None else self.transform[:4]
        if (a or b) and self.clickable:
            layer = self._layers[-1][0] if self._layers else (0, 0.0)
            self._areas.append((layer, (a, b, tx, ty, area, self._clip)))

    def has_glow(self) -> bool:
        return any(kind >= GLOW for kind in self.data[4::SHAPE_STRIDE])

    def placed_areas(self) -> list[PlacedArea]:
        """Every clickable area of the frame, the one on top first."""
        areas = sorted(self._areas, key=lambda entry: entry[0])
        return [placed for _, placed in reversed(areas)]

    # Records ---------------------------------------------------------------------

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
        corner_radius: float = 0.0,
    ) -> None:
        """Append one shape. Fully invisible shapes are dropped here, once, for every backend."""
        fr, fg, fb, fa = fill._unit if fill is not None else _NO_COLOR
        if outline is None or outline_width <= 0:
            orr, og, ob, oa = _NO_COLOR
            outline_width = 0.0
        else:
            orr, og, ob, oa = outline._unit
        transform = self.transform
        if transform is not None:
            opacity *= transform[6]
        fa *= opacity
        oa *= opacity
        if fa <= 0.0 and oa <= 0.0:
            return
        if transform is not None:
            a, b, tx, ty, size, turn, _ = transform
            x, y = a * x - b * y + tx, b * x + a * y + ty
            half_width *= size
            half_height *= size
            outline_width *= size
            corner_radius *= size
            rotation_degrees += turn
            if self._hidden(x, y, half_width + half_height):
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
            if fitted[2] != half_width or fitted[3] != half_height:
                corner_radius = 0.0  # its corners are far outside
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
            kind + self.glow, rotation, outline_width, corner_radius,
            fr, fg, fb, fa,
            orr, og, ob, oa,
        )  # fmt: skip
        self.count = count + 1

    def add_image(
        self,
        image: ImageData,
        x: float,
        y: float,
        half_width: float,
        half_height: float,
        rotation_degrees: float,
        source: tuple[float, float, float, float],
        tint: Color,
        opacity: float,
        smooth: bool,
        brightness: float = 1.0,
        flash: float = 0.0,
        flash_color: Color | None = None,
        crisp: bool = False,
    ) -> None:
        """Append part of an image, ``source`` (texels: left, top, right, bottom), stretched
        over a rectangle. Invisible, empty and unreachable images are dropped.

        ``crisp`` puts the edges on whole physical pixels, for glyphs, unless the image is
        turned or its pixels do not match them anyway."""
        tr, tg, tb, ta = tint._unit
        transform = self.transform
        if transform is not None:
            opacity *= transform[6]
        ta *= opacity
        if ta <= 0.0:
            return
        if brightness != 1.0:
            tr, tg, tb = tr * brightness, tg * brightness, tb * brightness
        sampling, packed = 1.0 if smooth else 0.0, 0.0
        if flash > 0.0 and flash_color is not None:
            sampling += 2.0 * round(flash * 255.0)
            packed = float(flash_color.r << 16 | flash_color.g << 8 | flash_color.b)
        if transform is not None:
            a, b, tx, ty, size, turn, _ = transform
            x, y = a * x - b * y + tx, b * x + a * y + ty
            half_width *= size
            half_height *= size
            if self._hidden(x, y, half_width + half_height):
                return
            rotation_degrees += turn
            crisp = crisp and size == self.text_detail
        if crisp and rotation_degrees == 0.0:
            x = _snap(x, half_width, self.pixel_scale)
            y = _snap(y, half_height, self.pixel_scale)
        if not (
            abs(x) + abs(y) + half_width + half_height < FAST_LIMIT
            and half_width > 0.0 < half_height
        ):
            fitted = _fit_image(
                x, y, half_width, half_height, rotation_degrees, source, self.viewport
            )
            if fitted is None:
                return
            x, y, half_width, half_height, source = fitted
        rotation = _radians(rotation_degrees)
        if rotation is None:
            return
        if image is not self._last_image:
            self.images.append((self.count, image))
            self._last_image = image
        left, top, right, bottom = source
        _pack_shape(
            self._next_record(), self.count * SHAPE_BYTES,
            x, y, half_width, half_height,
            KIND_IMAGE + self.glow, rotation, sampling, packed,
            tr, tg, tb, ta,
            left, top, right, bottom,
        )  # fmt: skip
        self.count += 1

    def add_polygon(
        self,
        x: float,
        y: float,
        points: Sequence[float],
        rotation_degrees: float,
        fill: Color | None,
        outline: Color | None,
        outline_width: float,
        opacity: float,
    ) -> None:
        """Append a polygon: ``points`` is ``(x0, y0, x1, y1, ...)`` relative to ``(x, y)``,
        before rotation. Invisible, empty and unreachable polygons are dropped.
        """
        if outline is None or outline_width <= 0:
            outline, outline_width = None, 0.0
        self._add_path(
            KIND_POLYGON, x, y, points, rotation_degrees, fill, outline, outline_width, opacity
        )

    def add_curve(
        self,
        x: float,
        y: float,
        points: Sequence[float],
        rotation_degrees: float,
        thickness: float,
        color: Color,
        opacity: float,
    ) -> None:
        """Append a line through ``points``, given as for `add_polygon`, with round corners."""
        if thickness > 0:
            self._add_path(
                KIND_CURVE, x, y, points, rotation_degrees, color, None, thickness, opacity
            )

    def _add_path(
        self,
        kind: float,
        x: float,
        y: float,
        points: Sequence[float],
        rotation_degrees: float,
        fill: Color | None,
        outline: Color | None,
        thickness: float,
        opacity: float,
    ) -> None:
        fr, fg, fb, fa = fill._unit if fill is not None else _NO_COLOR
        orr, og, ob, oa = outline._unit if outline is not None else _NO_COLOR
        fewest = 3 if kind == KIND_POLYGON else 2
        n = len(points) // 2
        if len(points) % 2 or not fewest <= n <= MAX_POLYGON_VERTICES:
            raise ValueError(
                f"A polygon needs {fewest} to {MAX_POLYGON_VERTICES} vertices, "
                f"got {len(points) / 2:g}."
            )
        if not math.isfinite(sum(map(abs, points))):
            raise ValueError("A polygon's vertices must be finite.")
        transform = self.transform
        if transform is not None:
            a, b, tx, ty, size, turn, fade = transform
            x, y = a * x - b * y + tx, b * x + a * y + ty
            points = [value * size for value in points]
            thickness *= size
            rotation_degrees += turn
            opacity *= fade
        fa *= opacity
        oa *= opacity
        if fa <= 0.0 and oa <= 0.0:
            return
        rotation = _radians(rotation_degrees)
        if rotation is None:
            return
        half_width = max(map(abs, points[0::2]))
        half_height = max(map(abs, points[1::2]))
        edge = thickness / 2 if kind == KIND_CURVE else 0.0  # how far it goes past its points
        half_width, half_height = half_width + edge, half_height + edge
        if half_width <= 0.0 or half_height <= 0.0:
            return
        reach = math.hypot(half_width, half_height) + _MARGIN
        if self._hidden(x, y, reach):
            return
        colors = (fr, fg, fb, fa, orr, og, ob, oa)
        if not abs(x) + abs(y) + reach + thickness < FAST_LIMIT:
            if self.viewport is None:
                if not max(abs(x), abs(y)) + reach + thickness < _FLOAT32_MAX:
                    return
            else:
                for path in _fit_path(kind, x, y, points, rotation, thickness, self.viewport):
                    self._pack_path(kind, *path, 0.0, thickness, edge, colors)
                return
        self._pack_path(kind, x, y, points, rotation, thickness, edge, colors)

    def _pack_path(
        self,
        kind: float,
        x: float,
        y: float,
        points: Sequence[float],
        rotation: float,
        thickness: float,
        edge: float,
        colors: tuple[float, ...],
    ) -> None:
        """Store the vertices and the record of a polygon or curve that is safe to draw."""
        n = len(points) // 2
        half_width = max(map(abs, points[0::2])) + edge
        half_height = max(map(abs, points[1::2])) + edge
        slots = (n + 1) >> 1
        if self._batch_slots + slots > _BATCH_SLOTS:
            self.vertex_batches += 1
            self._batch_slots = 0
            needed = self.vertex_batches * UNIFORM_BLOCK_BYTES
            if len(self._vertices) < needed:
                vertices = bytearray(max(needed, 2 * len(self._vertices)))
                vertices[: len(self._vertices)] = self._vertices
                self._vertices = vertices
        batch = self.vertex_batches - 1
        first = self._batch_slots * 2
        _vertex_struct(n).pack_into(
            self._vertices, batch * UNIFORM_BLOCK_BYTES + first * 8, *points
        )
        self._batch_slots += slots

        count = self.count
        _pack_shape(
            self._next_record(), count * SHAPE_BYTES,
            x, y, half_width, half_height,
            kind + self.glow, rotation, thickness, float(first + n * BATCH_VERTICES),
            *colors,
        )  # fmt: skip
        runs = self.polygon_runs
        if runs and runs[-1][1] == count and runs[-1][2] == batch:
            runs[-1][1] = count + 1
        else:
            runs.append([count, count + 1, batch])
        self.count = count + 1

    def _next_record(self) -> bytearray:
        """The record buffer, grown if the next record does not fit."""
        offset = self.count * SHAPE_BYTES
        if offset >= len(self._buffer):
            buffer = bytearray(2 * len(self._buffer) or SHAPE_BYTES)
            buffer[:offset] = self._buffer[:offset]
            self._buffer = buffer
        return self._buffer


def _move_entries(
    old: list[tuple[int, Any]], new: list[tuple[int, Any]], start: int, end: int, shift: int
) -> None:
    """Repeat what is in effect for some records, where `DrawList.arrange` moves them."""
    at = bisect_right(old, start, key=itemgetter(0)) - 1
    entries = [(start, old[at][1] if at >= 0 else None)]
    for entry in old[at + 1 :]:
        if entry[0] >= end:
            break
        entries.append(entry)
    for first, value in entries:
        if value != (new[-1][1] if new else None):
            new.append((first + shift, value))


def _combine(outer: Transform, inner: Transform) -> Transform:
    """The transform that applies ``inner`` first and then ``outer``."""
    a, b, tx, ty, scale, degrees, opacity = outer
    c, d, x, y, inner_scale, inner_degrees, inner_opacity = inner
    return (
        a * c - b * d, b * c + a * d,
        a * x - b * y + tx, b * x + a * y + ty,
        scale * inner_scale, degrees + inner_degrees, opacity * inner_opacity,
    )  # fmt: skip


def _snap(center: float, half: float, pixel_scale: float) -> float:
    """Place an unrotated glyph on the same physical pixel grid the CPU renderer uses."""
    physical = 2.0 * half * pixel_scale
    left = math.floor(center * pixel_scale - physical / 2 + 0.5)
    return (left + physical / 2) / pixel_scale


def _radians(degrees: float) -> float | None:
    """``degrees`` within one turn, in radians; None for nan and infinities."""
    if not -360.0 <= degrees <= 360.0:
        degrees %= 360.0
        if degrees != degrees:
            return None
    return degrees * 0.017453292519943295


def rounded_corners(
    half_width: float, half_height: float, radius: float, steps: int
) -> list[tuple[float, float]]:
    """The outline of a rectangle around (0, 0) with round corners, clockwise. Every corner
    is made of ``steps`` straight pieces."""
    across, down = half_width - radius, half_height - radius
    points = []
    for quarter, (cx, cy) in enumerate(
        ((across, down), (-across, down), (-across, -down), (across, -down))
    ):
        for step in range(steps + 1):
            angle = (quarter + step / steps) * math.pi / 2
            points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


_Path = tuple[float, float, list[float]]  # x, y, points relative to them


def _fit_path(
    kind: float,
    x: float,
    y: float,
    points: Sequence[float],
    rotation: float,
    thickness: float,
    viewport: tuple[float, float],
) -> list[_Path]:
    """The part near the viewport of a polygon or curve that is too large to store.

    New edges run outside the viewport, farther away than the outline is wide. What is
    returned is not rotated anymore.
    """
    c, s = math.cos(rotation), math.sin(rotation)
    corners = [
        (x + px * c - py * s, y + px * s + py * c)
        for px, py in zip(points[0::2], points[1::2], strict=True)
    ]
    if not all(math.isfinite(value) for corner in corners for value in corner):
        return []
    width, height = viewport
    margin = min(thickness, FIT_RADIUS) + 2 * _MARGIN
    low, high = (-margin, -margin), (width + margin, height + margin)
    if kind == KIND_POLYGON:
        for axis in (0, 1):
            corners = _cut(corners, axis, low[axis], 1.0)
            corners = _cut(corners, axis, high[axis], -1.0)
        pieces = [corners] if len(corners) >= 3 else []
    else:
        pieces = []
        for start, end in itertools.pairwise(corners):
            part = _cut_line(start, end, low, high)
            if part is None:
                continue
            if pieces and pieces[-1][-1] == part[0]:
                pieces[-1].append(part[1])
            else:
                pieces.append(list(part))
    middle_x, middle_y = width / 2, height / 2
    return [
        (middle_x, middle_y, [v for px, py in piece for v in (px - middle_x, py - middle_y)])
        for piece in pieces
        if len(piece) <= _MAX_RECORD_VERTICES
    ]


def _cut(
    corners: list[tuple[float, float]], axis: int, limit: float, side: float
) -> list[tuple[float, float]]:
    """The part of a polygon on one side of a vertical or horizontal line."""
    result: list[tuple[float, float]] = []
    for i, corner in enumerate(corners):
        before = corners[i - 1]
        inside, was_inside = (
            (corner[axis] - limit) * side >= 0,
            (before[axis] - limit) * side >= 0,
        )
        if inside != was_inside:
            part = (limit - before[axis]) / (corner[axis] - before[axis])
            other = before[1 - axis] + (corner[1 - axis] - before[1 - axis]) * part
            result.append((limit, other) if axis == 0 else (other, limit))
        if inside:
            result.append(corner)
    return result


def _cut_line(
    start: tuple[float, float],
    end: tuple[float, float],
    low: tuple[float, float],
    high: tuple[float, float],
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """The part of a line inside a box, or None. An end inside the box stays exactly."""
    first, last = 0.0, 1.0
    for axis in (0, 1):
        way = end[axis] - start[axis]
        if way == 0.0:
            if not low[axis] <= start[axis] <= high[axis]:
                return None
            continue
        a, b = sorted(((low[axis] - start[axis]) / way, (high[axis] - start[axis]) / way))
        first, last = max(first, a), min(last, b)
    if first > last:
        return None

    def at(part: float) -> tuple[float, float]:
        if part == 1.0:
            return end
        return (start[0] + (end[0] - start[0]) * part, start[1] + (end[1] - start[1]) * part)

    return at(first) if first else start, at(last)


def _fit_image(
    x: float,
    y: float,
    half_width: float,
    half_height: float,
    rotation_degrees: float,
    source: tuple[float, float, float, float],
    viewport: tuple[float, float] | None,
) -> tuple[float, float, float, float, tuple[float, float, float, float]] | None:
    """`_fit` for an image: the visible part of the rectangle and of its source texels."""
    fitted = _fit(KIND_RECTANGLE, x, y, half_width, half_height, rotation_degrees, 0.0, viewport)
    if fitted is None:
        return None
    nx, ny, nhw, nhh, _ = fitted
    if (nx, ny, nhw, nhh) == (x, y, half_width, half_height):
        return x, y, half_width, half_height, source
    angle = math.radians(rotation_degrees % 360.0)
    c, s = math.cos(angle), math.sin(angle)
    du = (nx - x) * c + (ny - y) * s
    dv = (ny - y) * c - (nx - x) * s
    u0 = (du - nhw + half_width) / (2.0 * half_width)
    u1 = (du + nhw + half_width) / (2.0 * half_width)
    v0 = (dv - nhh + half_height) / (2.0 * half_height)
    v1 = (dv + nhh + half_height) / (2.0 * half_height)
    left, top, right, bottom = source
    visible = (
        left + (right - left) * u0,
        top + (bottom - top) * v0,
        left + (right - left) * u1,
        top + (bottom - top) * v1,
    )
    return nx, ny, nhw, nhh, visible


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
