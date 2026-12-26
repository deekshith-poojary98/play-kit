"""Immediate drawing: shapes that appear for exactly one frame."""

from __future__ import annotations

import os

from .color import Color, ColorLike
from .errors import LifecycleError
from .images import Image, Sprite
from .objects import DEFAULT_FILL, DEFAULT_OUTLINE_WIDTH, Circle, Rectangle, Visual
from .rendering.drawlist import DrawList
from .text import DEFAULT_SIZE, Text


class Canvas:
    """The drawing surface handed to ``@app.on_draw`` functions.

    Everything drawn here lasts one frame and is painted on top of the scene's
    objects. Each shape method builds the same object you could keep with
    ``app.add`` and returns it, so immediate and persistent drawing share one
    object model.
    """

    __slots__ = ("_active", "_draw_list", "_height", "_width")

    def __init__(self, draw_list: DrawList, width: int, height: int) -> None:
        self._draw_list = draw_list
        self._width = width
        self._height = height
        self._active = False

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
        rotation: float = 0.0,
        opacity: float = 1.0,
    ) -> Rectangle:
        """Draw a rectangle centered on ``(x, y)`` for this frame."""
        self._check_active()
        shape = Rectangle(
            x, y, width, height, fill=fill, outline=outline, outline_width=outline_width,
            rotation=rotation, opacity=opacity,
        )  # fmt: skip
        shape._emit(self._draw_list)
        return shape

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
        flip_x: bool = False,
        flip_y: bool = False,
        smooth: bool = True,
        rotation: float = 0.0,
        opacity: float = 1.0,
    ) -> Sprite:
        """Draw an image centered on ``(x, y)`` for this frame."""
        self._check_active()
        sprite = Sprite(
            image, x, y, width=width, height=height, scale=scale, tint=tint,
            flip_x=flip_x, flip_y=flip_y, smooth=smooth, rotation=rotation, opacity=opacity,
        )  # fmt: skip
        sprite._emit(self._draw_list)
        return sprite

    def text(
        self,
        text: str,
        x: float = 0.0,
        y: float = 0.0,
        *,
        size: float = DEFAULT_SIZE,
        color: ColorLike = "white",
        align: str = "center",
        rotation: float = 0.0,
        opacity: float = 1.0,
    ) -> Text:
        """Draw text centered on ``(x, y)`` for this frame."""
        self._check_active()
        label = Text(
            text, x, y, size=size, color=color, align=align, rotation=rotation, opacity=opacity
        )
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
                obj._emit(self._draw_list)

    def _check_active(self) -> None:
        if not self._active:
            raise LifecycleError(
                "The canvas can only be drawn on inside an @app.on_draw function. "
                "To keep a shape on screen, create it once and use app.add(shape)."
            )
