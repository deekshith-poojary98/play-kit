"""Immediate drawing: shapes that appear for exactly one frame."""

from __future__ import annotations

import math
import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from .color import Color, ColorLike
from .errors import LifecycleError, did_you_mean
from .group import _clip, _scroll
from .images import Image, Sprite
from .objects import (
    DEFAULT_FILL,
    DEFAULT_OUTLINE_WIDTH,
    DEFAULT_THICKNESS,
    Circle,
    Line,
    Rectangle,
    Visual,
    _layer,
)
from .rendering.drawlist import GLOW, DrawList
from .shapes import Arc, Curve, Ellipse, Point, Polygon
from .text import DEFAULT_SIZE, Font, Text

_ANCHORS = {
    "top_left": (-1, -1), "top": (0, -1), "top_right": (1, -1),
    "left": (-1, 0), "center": (0, 0), "right": (1, 0),
    "bottom_left": (-1, 1), "bottom": (0, 1), "bottom_right": (1, 1),
}  # fmt: skip


def _anchored(shape: Visual, anchor: str) -> None:
    """Move a shape so that its named point lies where its center is now."""
    try:
        across, down = _ANCHORS[anchor]
    except (KeyError, TypeError):
        hint = did_you_mean(str(anchor).replace("-", "_").replace(" ", "_"), _ANCHORS)
        raise ValueError(
            f"Unknown anchor {anchor!r}.{hint} Use 'center', 'top_left', 'top', 'top_right', "
            "'left', 'right', 'bottom_left', 'bottom' or 'bottom_right'."
        ) from None
    shape.move(-across * shape.width / 2, -down * shape.height / 2)


class Canvas:
    """The drawing surface handed to ``@app.on_draw`` functions.

    Everything drawn here lasts one frame. It is painted on top of the scene's objects,
    unless `layer` puts it lower, and moves with the camera like they do.
    Each shape method builds the same object you could keep with ``app.add`` and
    returns it, so immediate and persistent drawing share one object model.
    """

    __slots__ = ("_active", "_draw_list", "_height", "_layer", "_width")

    def __init__(self, draw_list: DrawList, width: int, height: int) -> None:
        self._draw_list = draw_list
        self._width = width
        self._height = height
        self._active = False
        self._layer = math.inf

    @property
    def width(self) -> int:
        return self._width

    @property
    def height(self) -> int:
        return self._height

    def background(self, color: ColorLike) -> None:
        """Set this frame's background color. It sits behind everything, wherever you call it."""
        self._check_active()
        self._draw_list.clear_color = Color.parse(color)

    @contextmanager
    def layer(self, layer: int | None = None, *, scroll: float | None = None) -> Iterator[None]:
        """Choose where the drawings inside a ``with`` block go.

        ``with canvas.layer(-1):`` draws above the objects of layer -1 and below those of
        layer 0. Without a number, drawings stay on top of everything. ``scroll`` is how much
        the camera moves them: 1 is part of the world, and 0 stays on screen, like a score.
        """
        self._check_active()
        draw_list = self._draw_list
        before, scroll_before = self._layer, draw_list.scroll
        level = before if layer is None else _layer(layer)
        moved = scroll_before if scroll is None else _scroll(scroll)
        self._layer = level
        draw_list.set_layer(level)
        draw_list.scroll = moved
        try:
            yield
        finally:
            self._layer = before
            draw_list.set_layer(before)
            draw_list.scroll = scroll_before

    @contextmanager
    def clip(self, x: float, y: float, width: float, height: float) -> Iterator[None]:
        """Draw only inside a rectangle, in a ``with`` block. ``(x, y)`` is its center.

        Whatever reaches out of it is cut off there. Blocks can be nested: only what is
        inside all of them shows.
        """
        self._check_active()
        before = self._draw_list.enter_clip(*_clip((x, y, width, height)))
        try:
            yield
        finally:
            self._draw_list.leave_clip(before)

    @contextmanager
    def glow(self) -> Iterator[None]:
        """Add the colors drawn in a ``with`` block to the picture, like light, instead of
        covering it. Lights that overlap get brighter."""
        self._check_active()
        before = self._draw_list.glow
        self._draw_list.glow = GLOW
        try:
            yield
        finally:
            self._draw_list.glow = before

    def circle(
        self,
        x: float,
        y: float,
        radius: float = 20.0,
        *,
        fill: ColorLike | None = DEFAULT_FILL,
        outline: ColorLike | None = None,
        outline_width: float = DEFAULT_OUTLINE_WIDTH,
        opacity: float = 1.0,
    ) -> Circle:
        """Draw a circle centered on ``(x, y)`` for this frame."""
        self._check_active()
        shape = Circle(
            x, y, radius, fill=fill, outline=outline, outline_width=outline_width, opacity=opacity
        )
        shape._emit(self._draw_list)
        return shape

    def rectangle(
        self,
        x: float,
        y: float,
        width: float = 40.0,
        height: float = 40.0,
        *,
        fill: ColorLike | None = DEFAULT_FILL,
        outline: ColorLike | None = None,
        outline_width: float = DEFAULT_OUTLINE_WIDTH,
        corner_radius: float = 0.0,
        rotation: float = 0.0,
        opacity: float = 1.0,
        anchor: str = "center",
    ) -> Rectangle:
        """Draw a rectangle for this frame. ``(x, y)`` is its center, or its ``anchor``."""
        self._check_active()
        shape = Rectangle(
            x, y, width, height, fill=fill, outline=outline, outline_width=outline_width,
            corner_radius=corner_radius, rotation=rotation, opacity=opacity,
        )  # fmt: skip
        if anchor != "center":
            _anchored(shape, anchor)
        shape._emit(self._draw_list)
        return shape

    def ellipse(
        self,
        x: float,
        y: float,
        width: float = 60.0,
        height: float = 40.0,
        *,
        fill: ColorLike | None = DEFAULT_FILL,
        outline: ColorLike | None = None,
        outline_width: float = DEFAULT_OUTLINE_WIDTH,
        rotation: float = 0.0,
        opacity: float = 1.0,
        anchor: str = "center",
    ) -> Ellipse:
        """Draw an ellipse for this frame. ``(x, y)`` is its center, or its ``anchor``."""
        self._check_active()
        shape = Ellipse(
            x, y, width, height, fill=fill, outline=outline, outline_width=outline_width,
            rotation=rotation, opacity=opacity,
        )  # fmt: skip
        if anchor != "center":
            _anchored(shape, anchor)
        shape._emit(self._draw_list)
        return shape

    def polygon(
        self,
        points: Iterable[Point],
        *,
        fill: ColorLike | None = DEFAULT_FILL,
        outline: ColorLike | None = None,
        outline_width: float = DEFAULT_OUTLINE_WIDTH,
        rotation: float = 0.0,
        opacity: float = 1.0,
    ) -> Polygon:
        """Draw a shape with straight edges between ``points``, a list of ``(x, y)`` pairs."""
        self._check_active()
        shape = Polygon(
            points, fill=fill, outline=outline, outline_width=outline_width,
            rotation=rotation, opacity=opacity,
        )  # fmt: skip
        shape._emit(self._draw_list)
        return shape

    def arc(
        self,
        x: float,
        y: float,
        radius: float = 20.0,
        start: float = 0.0,
        end: float = 90.0,
        *,
        thickness: float | None = DEFAULT_THICKNESS,
        color: ColorLike = "white",
        opacity: float = 1.0,
    ) -> Arc:
        """Draw part of a ring around ``(x, y)``, clockwise from one angle to another.

        0 degrees points right and 90 down. ``thickness=None`` makes a slice of a disk.
        """
        self._check_active()
        arc = Arc(x, y, radius, start, end, thickness=thickness, color=color, opacity=opacity)
        arc._emit(self._draw_list)
        return arc

    def curve(
        self,
        points: Iterable[Point],
        *,
        smooth: bool = True,
        thickness: float = DEFAULT_THICKNESS,
        color: ColorLike = "white",
        opacity: float = 1.0,
    ) -> Curve:
        """Draw a line through all ``points``, bending smoothly, or straight between them."""
        self._check_active()
        curve = Curve(points, smooth=smooth, thickness=thickness, color=color, opacity=opacity)
        curve._emit(self._draw_list)
        return curve

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        thickness: float = DEFAULT_THICKNESS,
        color: ColorLike = "white",
        opacity: float = 1.0,
    ) -> Line:
        """Draw a straight line from ``(x1, y1)`` to ``(x2, y2)`` for this frame."""
        self._check_active()
        line = Line(x1, y1, x2, y2, thickness=thickness, color=color, opacity=opacity)
        line._emit(self._draw_list)
        return line

    def image(
        self,
        image: Image | str | os.PathLike[str],
        x: float = 0.0,
        y: float = 0.0,
        *,
        width: float | None = None,
        height: float | None = None,
        scale: float | None = None,
        tint: ColorLike = "white",
        brightness: float = 1.0,
        flash: float = 0.0,
        flash_color: ColorLike = "white",
        flip_x: bool = False,
        flip_y: bool = False,
        smooth: bool = True,
        rotation: float = 0.0,
        opacity: float = 1.0,
        anchor: str = "center",
    ) -> Sprite:
        """Draw an image for this frame. ``(x, y)`` is its center, or its ``anchor``."""
        self._check_active()
        sprite = Sprite(
            image, x, y, width=width, height=height, scale=scale, tint=tint,
            brightness=brightness, flash=flash, flash_color=flash_color,
            flip_x=flip_x, flip_y=flip_y, smooth=smooth, rotation=rotation, opacity=opacity,
        )  # fmt: skip
        if anchor != "center":
            _anchored(sprite, anchor)
        sprite._emit(self._draw_list)
        return sprite

    def text(
        self,
        text: str,
        x: float = 0.0,
        y: float = 0.0,
        *,
        size: float = DEFAULT_SIZE,
        font: Font | str | os.PathLike[str] | None = None,
        color: ColorLike = "white",
        align: str = "center",
        rotation: float = 0.0,
        opacity: float = 1.0,
        anchor: str = "center",
    ) -> Text:
        """Draw text for this frame. ``(x, y)`` is its center, or its ``anchor``."""
        self._check_active()
        label = Text(
            text, x, y, size=size, font=font, color=color, align=align, rotation=rotation,
            opacity=opacity,
        )  # fmt: skip
        label._ensure_layout(self._draw_list.pixel_scale * self._draw_list.text_detail)
        if anchor != "center":
            _anchored(label, anchor)
        label._emit(self._draw_list)
        return label

    def draw(self, *objects: Visual) -> None:
        """Draw existing objects for this frame, whether or not they belong to a scene."""
        self._check_active()
        for obj in objects:
            if not isinstance(obj, Visual):
                raise TypeError(
                    f"canvas.draw() needs Play-Kit objects such as pk.Circle, got {obj!r}."
                )
            if obj.visible:
                obj._show(self._draw_list)

    def _check_active(self) -> None:
        if not self._active:
            raise LifecycleError(
                "The canvas can only be drawn on inside an @app.on_draw function. "
                "To keep a shape on screen, create it once and use app.add(shape)."
            )
