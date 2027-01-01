"""Clickable areas: which part of the screen the pointer is on, and what is on top."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .events import Event, FocusLost, MouseDown, MouseUp
from .hooks import Callback, adapt_callback
from .input import Mouse, _Device, _resolve_button
from .objects import Visual, _size

if TYPE_CHECKING:
    from .rendering.drawlist import DrawList, PlacedArea


class ClickArea(Visual):
    """An invisible rectangle that knows when the mouse is over it or clicks it.

    Put it on screen like any other object, together with whatever it stands for::

        button = pk.Rectangle(400, 300, 200, 60, fill="#2a4d8f")
        area = pk.ClickArea(400, 300, 200, 60)
        app.add(button, area)

        @app.on_update
        def update(frame):
            button.fill = "#3f6fc4" if area.hovered else "#2a4d8f"
            if area.was_clicked():
                start_game()

    Only the area on top gets the mouse: a click on a menu never reaches an area behind
    it. Layers, groups, and the camera count as for everything else on screen. An area
    that is not on screen, or not ``visible``, does not get the mouse and hides nothing.
    """

    __slots__ = ("_functions", "_height", "_hovered", "_presses", "_width")

    def __init__(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        rotation: float = 0.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        super().__init__(x, y, rotation=rotation, visible=visible, layer=layer)
        self.width = width
        self.height = height
        self._hovered = False
        self._presses = _Presses()
        self._functions: list[Callable[[Any], object]] = []

    def on_click(self, function: Callback) -> Callback:
        """Run ``function()`` for every click with the left button.

        It runs at once, before the ``@app.on_mouse_release`` functions.
        """
        self._functions.append(adapt_callback("@area.on_click", function, None))
        return function

    def _click(self) -> None:
        for function in list(self._functions):
            function(None)

    @property
    def width(self) -> float:
        return self._width

    @width.setter
    def width(self, value: float) -> None:
        self._width = _size("width", value)

    @property
    def height(self) -> float:
        return self._height

    @height.setter
    def height(self, value: float) -> None:
        self._height = _size("height", value)

    @property
    def hovered(self) -> bool:
        """Whether the pointer is over this area, with no other area in between."""
        return self._hovered

    def was_pressed(self, button: str = "left") -> bool:
        """True during the one frame in which the button went down on this area."""
        return _resolve_button(button) in self._presses._pressed

    def is_down(self, button: str = "left") -> bool:
        """True while a button that went down on this area is held.

        It stays True when the pointer leaves the area, as needed for dragging.
        """
        return _resolve_button(button) in self._presses._down

    def was_clicked(self, button: str = "left") -> bool:
        """True during the one frame in which a click was completed: the button went down on
        this area and came up on it. Leaving the area first takes the click back."""
        return _resolve_button(button) in self._presses._released

    def contains(self, x: float, y: float) -> bool:
        dx, dy = self._local_point(x, y)
        return abs(dx) <= self._width / 2 and abs(dy) <= self._height / 2

    def _emit(self, draw_list: DrawList) -> None:
        draw_list.add_area(self)

    def __repr__(self) -> str:
        return (
            f"ClickArea(x={self._x:g}, y={self._y:g}, "
            f"width={self._width:g}, height={self._height:g})"
        )


class _Presses(_Device):
    """The buttons of one area. ``_released`` holds only completed clicks."""

    __slots__ = ()

    def _let_go(self, button: str, *, clicked: bool) -> None:
        if clicked:
            self._release(button)
        else:
            self._down.discard(button)

    @property
    def _idle(self) -> bool:
        return not (
            self._down
            or self._pressed
            or self._released
            or self._step_pressed
            or self._step_released
        )


class _Pointer:
    """Tells the areas on screen about the mouse. Every application has one.

    Areas are looked up in the picture of the last frame, because that is what the
    player saw when moving and clicking.
    """

    __slots__ = ("_active", "_areas", "_hovered")

    def __init__(self) -> None:
        self._areas: list[PlacedArea] = []
        self._hovered: ClickArea | None = None
        self._active: dict[ClickArea, None] = {}  # those with buttons to remember

    def see(self, draw_list: DrawList) -> None:
        """Remember which areas are on screen and where, the one on top first."""
        self._areas = draw_list.placed_areas()
        if self._active:
            shown = {placed[4] for placed in self._areas}
            for area in self._active:
                if area not in shown:
                    area._presses._down.clear()

    def begin_frame(self) -> None:
        for area in list(self._active):
            area._presses._begin_frame()
            if area._presses._idle:
                del self._active[area]

    def handle(self, event: Event, mouse: Mouse) -> list[ClickArea]:
        """Take in an event. Returns the areas that were clicked with the left button."""
        clicked = []
        if isinstance(event, MouseDown):
            area = None if mouse.locked else self._at(event.x, event.y)
            if area is not None:
                self._active[area] = None
                area._presses._press(event.button)
        elif isinstance(event, MouseUp):
            holding = [area for area in self._active if event.button in area._presses._down]
            if holding:
                area = None if mouse.locked else self._at(event.x, event.y)
                for held in holding:
                    held._presses._let_go(event.button, clicked=held is area)
                    if held is area and event.button == "left":
                        clicked.append(held)
        elif isinstance(event, FocusLost):
            for area in self._active:
                area._presses._down.clear()
        return clicked

    def held(self, mouse: Mouse) -> list[tuple[ClickArea, float, float]]:
        """The areas that are held with the left button, and where the pointer is in them."""
        found = []
        if any("left" in area._presses._down for area in self._active):
            for a, b, tx, ty, area, _ in self._areas:
                if area in self._active and "left" in area._presses._down:
                    dx, dy, size = mouse.x - tx, mouse.y - ty, a * a + b * b
                    found.append((area, (dx * a + dy * b) / size, (dy * a - dx * b) / size))
        return found

    def shown(self) -> list[ClickArea]:
        """The areas on screen, in the order in which they were drawn."""
        return list(dict.fromkeys(placed[4] for placed in reversed(self._areas)))

    def point(self, mouse: Mouse) -> None:
        """Work out which area the pointer is over."""
        area = self._at(mouse.x, mouse.y) if mouse._placed and not mouse.locked else None
        if area is not self._hovered:
            if self._hovered is not None:
                self._hovered._hovered = False
            if area is not None:
                area._hovered = True
            self._hovered = area

    def swap_step(self) -> None:
        for area in self._active:
            area._presses._swap_step()

    def end_step(self) -> None:
        for area in self._active:
            area._presses._end_step()

    def forget(self) -> None:
        """Let go of everything when the application stops."""
        for area in self._active:
            area._presses = _Presses()
        if self._hovered is not None:
            self._hovered._hovered = False
        self._active.clear()
        self._areas = []
        self._hovered = None

    def _at(self, x: float, y: float) -> ClickArea | None:
        for a, b, tx, ty, area, clip in self._areas:
            if clip is not None and not (clip[0] <= x < clip[2] and clip[1] <= y < clip[3]):
                continue
            # Back from the window to where the area thinks it is: see drawlist.Transform.
            dx, dy, size = x - tx, y - ty, a * a + b * b
            if area.contains((dx * a + dy * b) / size, (dy * a - dx * b) / size):
                return area
        return None
