"""Things that happen later, or little by little: timers and glides.

The application has a `Timeline`, and so does every scene. That of a scene stands still while
another scene is on screen, so a pause menu pauses everything that the game's scene planned.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .color import Color
from .errors import did_you_mean
from .objects import _flag, _number, _shown, _size

Ease = Callable[[float], float]


def _bounce(t: float) -> float:
    for start, height in ((1 / 2.75, 0.0), (2 / 2.75, 0.75), (2.5 / 2.75, 0.9375)):
        if t < start:
            middle = {0.0: 0.0, 0.75: 1.5 / 2.75, 0.9375: 2.25 / 2.75}[height]
            return 7.5625 * (t - middle) ** 2 + height
    return 7.5625 * (t - 2.625 / 2.75) ** 2 + 0.984375


EASES: dict[str, Ease] = {
    "smooth": lambda t: t * t * (3 - 2 * t),
    "steady": lambda t: t,
    "speed_up": lambda t: t * t,
    "slow_down": lambda t: 1 - (1 - t) * (1 - t),
    "overshoot": lambda t: 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
    "bounce": _bounce,
}


class Timer:
    """A function that will run later. ``app.after`` and ``app.every`` return it."""

    __slots__ = ("_due", "_every", "_function", "_number", "_timeline")

    def __init__(
        self, timeline: Timeline, due: float, every: float | None, function: Callable[[], object]
    ) -> None:
        self._timeline = timeline
        self._due, self._every, self._function = due, every, function
        self._number = timeline._count()

    @property
    def active(self) -> bool:
        """Whether it will still run."""
        return self in self._timeline._timers

    @property
    def remaining(self) -> float:
        """Seconds until it runs, or 0 if it won't."""
        return max(self._due - self._timeline.now, 0.0) if self.active else 0.0

    def cancel(self) -> None:
        """Don't run it anymore."""
        self._timeline._timers.pop(self, None)


class Glide:
    """Values that change little by little. ``app.glide`` returns it."""

    __slots__ = (
        "_back", "_ease", "_names", "_object", "_repeat", "_seconds", "_start", "_then",
        "_timeline", "_values",
    )  # fmt: skip

    def __init__(
        self,
        timeline: Timeline,
        obj: object,
        seconds: float,
        targets: dict[str, Any],
        ease: str | Ease,
        delay: float,
        repeat: bool,
        back: bool,
        then: Callable[[], object] | None,
    ) -> None:
        self._timeline = timeline
        self._object = obj
        self._seconds = _size("seconds", seconds)
        self._start = timeline.now + _size("delay", delay)
        self._ease = _ease(ease)
        self._repeat, self._back = _flag("repeat", repeat), _flag("back", back)
        if self._repeat and not self._seconds:
            raise ValueError("A glide that repeats needs more than 0 seconds.")
        if then is not None and not callable(then):
            raise TypeError(f"then must be a function, got {_shown(then)}.")
        self._then = then
        if not targets:
            raise TypeError("Name what to change, for example app.glide(ball, 1, x=500).")
        self._values: dict[str, tuple[Any, Any]] | None = None
        self._names = {name: _target(obj, name, value) for name, value in targets.items()}

    @property
    def active(self) -> bool:
        """Whether it is still going on, or waiting to begin."""
        return self in self._timeline._glides

    def cancel(self) -> None:
        """Stop where it is now. ``then`` does not run."""
        self._timeline._glides.pop(self, None)

    def finish(self) -> None:
        """Jump to the end. ``then`` does not run."""
        if self.active:
            self._set(0.0 if self._back else 1.0)
            self.cancel()

    def _set(self, part: float) -> None:
        if self._values is None:  # from where things are when it begins
            self._values = {
                name: (_current(self._object, name), target) for name, target in self._names.items()
            }
        for name, (first, last) in self._values.items():
            if part in (0.0, 1.0):
                setattr(self._object, name, first if part == 0.0 else last)
                continue
            try:
                setattr(self._object, name, _between(first, last, part))
            except ValueError:  # an ease such as "overshoot" went beyond what is possible
                part_inside = min(max(part, 0.0), 1.0)
                setattr(self._object, name, _between(first, last, part_inside))

    def _advance(self) -> bool:
        """Take the values of this moment. False when it is over."""
        time = self._timeline.now - self._start
        if time < 0:
            return True
        length = self._seconds * (2 if self._back else 1)
        over = not self._repeat and time >= length
        if over:
            self._set(0.0 if self._back else 1.0)
            return False
        time = time % length
        part = time / self._seconds
        if part > 1:
            part = 2 - part
        self._set(self._ease(part) if 0 < part < 1 else part)
        return True


class Timeline:
    """The clock of the application or of one scene, and what is planned on it."""

    __slots__ = ("_glides", "_next", "_timers", "now")

    def __init__(self) -> None:
        self.now = 0.0
        self._timers: dict[Timer, None] = {}
        self._glides: dict[Glide, None] = {}
        self._next = 0

    def _count(self) -> int:
        self._next += 1
        return self._next

    def after(self, seconds: float, function: Callable[[], object]) -> Timer:
        seconds = _size("seconds", seconds)
        return self._plan(seconds, None, function)

    def every(self, seconds: float, function: Callable[[], object]) -> Timer:
        seconds = _number("seconds", seconds)
        if seconds < 0.001:
            raise ValueError(f"seconds must be at least 0.001, got {seconds!r}.")
        return self._plan(seconds, seconds, function)

    def _plan(self, wait: float, every: float | None, function: Callable[[], object]) -> Timer:
        if not callable(function):
            raise TypeError(f"Expected a function to run later, got {_shown(function)}.")
        timer = Timer(self, self.now + wait, every, function)
        self._timers[timer] = None
        return timer

    def glide(self, glide: Glide) -> Glide:
        for other in list(self._glides):  # the newest one decides about a value
            if other._object is glide._object:
                for name in glide._names:
                    other._names.pop(name, None)
                    if other._values is not None:
                        other._values.pop(name, None)
                if not other._names:
                    other.cancel()
        self._glides[glide] = None
        return glide

    def advance(self, dt: float, going_on: Callable[[], bool] = lambda: True) -> None:
        """Move on, and do what is due, in the order in which it is due.

        It stops when ``going_on`` says so, because the scene is not on screen anymore.
        """
        end = self.now + dt
        if not (self._timers or self._glides):
            self.now = end
            return
        new = self._next  # what is planned from now on waits for the next frame, if it is due
        while True:
            due = [t for t in self._timers if t._due <= end + 1e-9 and t._number <= new]
            if not due:
                break
            timer = min(due, key=lambda t: (t._due, t._number))
            self.now = min(max(self.now, timer._due), end)
            if timer._every is None:
                del self._timers[timer]
            else:
                timer._due += timer._every
            timer._function()
            if not going_on():
                return
        self.now = end
        for glide in list(self._glides):
            if glide in self._glides and not glide._advance():
                self._glides.pop(glide, None)
                if glide._then is not None:
                    glide._then()
                    if not going_on():
                        return


class Planner:
    """``after``, ``every``, and ``glide``, for the application and for scenes."""

    def __init__(self) -> None:
        self._timeline = Timeline()

    def after(self, seconds: float, function: Callable[[], object]) -> Timer:
        """Run ``function()`` once, this many seconds from now."""
        return self._timeline.after(seconds, function)

    def every(self, seconds: float, function: Callable[[], object]) -> Timer:
        """Run ``function()`` again and again, for the first time after ``seconds``."""
        return self._timeline.every(seconds, function)

    def glide(
        self,
        obj: object,
        seconds: float,
        *,
        ease: str | Ease = "smooth",
        delay: float = 0.0,
        repeat: bool = False,
        back: bool = False,
        then: Callable[[], object] | None = None,
        **targets: Any,
    ) -> Glide:
        """Change values of an object little by little, such as its place, size, or color::

            app.glide(door, 0.5, y=100)
            app.glide(title, 2, opacity=0, then=start_game)
            app.glide(coin, 0.8, y=coin.y - 10, back=True, repeat=True)

        ``ease`` is ``"smooth"``, ``"steady"``, ``"speed_up"``, ``"slow_down"``,
        ``"overshoot"``, ``"bounce"``, or a function from 0 to 1. ``back=True`` returns to the
        start, ``repeat=True`` never ends, and ``then`` runs at the end. A newer glide takes
        over the values it changes from an older one.
        """
        glide = Glide(self._timeline, obj, seconds, targets, ease, delay, repeat, back, then)
        return self._timeline.glide(glide)


def _ease(value: str | Ease) -> Ease:
    if callable(value):
        return value
    found = EASES.get(value) if isinstance(value, str) else None
    if found is None:
        raise ValueError(
            f"Unknown ease {value!r}.{did_you_mean(str(value), EASES)} Use one of "
            + ", ".join(repr(name) for name in EASES)
            + ", or a function."
        )
    return found


def _current(obj: object, name: str) -> Any:
    value = getattr(obj, name)
    if isinstance(value, Color):
        return value
    if isinstance(value, tuple):
        return tuple(_number(name, part) for part in value)
    return _number(name, value)


def _target(obj: object, name: str, value: Any) -> Any:
    """Check the target of a glide now, where the mistake is, and not in a later frame."""
    try:
        before = _current(obj, name)
    except AttributeError:
        names = [n for n in dir(obj) if not n.startswith("_")]
        raise AttributeError(
            f"{type(obj).__name__} has no {name!r}.{did_you_mean(name, names)}"
        ) from None
    except TypeError:
        raise TypeError(
            f"{name} can't change little by little: it is {_shown(getattr(obj, name))}."
        ) from None
    if isinstance(before, Color):
        target: Any = Color.parse(value)
    elif isinstance(before, tuple):
        if not isinstance(value, (tuple, list)) or len(value) != len(before):
            raise TypeError(f"{name} needs {len(before)} numbers, got {_shown(value)}.")
        target = tuple(_number(name, part) for part in value)
    else:
        target = _number(name, value)
    setattr(obj, name, target)  # the object knows best what it accepts
    setattr(obj, name, before)
    return target


def _between(first: Any, last: Any, part: float) -> Any:
    if isinstance(first, Color):
        return Color(*(
            min(max(round(a + (b - a) * part), 0), 255)
            for a, b in ((first.r, last.r), (first.g, last.g), (first.b, last.b), (first.a, last.a))
        ))  # fmt: skip
    if isinstance(first, tuple):
        return tuple(a + (b - a) * part for a, b in zip(first, last, strict=True))
    value = first + (last - first) * part
    return value if math.isfinite(value) else last
