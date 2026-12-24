"""Immediate drawing: shapes that appear for exactly one frame."""

from __future__ import annotations

from .color import Color, ColorLike
from .errors import LifecycleError
from .objects import DEFAULT_FILL, DEFAULT_OUTLINE_WIDTH, Circle, Rectangle, Visual
from .rendering.drawlist import DrawList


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
