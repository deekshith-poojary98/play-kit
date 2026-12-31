"""Particles: sparks, smoke, rain, and everything else made of many small things."""

from __future__ import annotations

import math
import os
import random
from collections.abc import Sequence
from typing import Any

from .color import Color, ColorLike
from .images import Image, _as_image
from .objects import Visual, _flag, _number, _shown, _size
from .rendering.drawlist import KIND_CIRCLE, DrawList
from .timeline import Timeline

Range = tuple[float, float]
_SHADES = 32


def _range(name: str, value: Any, *, negative: bool = False) -> Range:
    if isinstance(value, (tuple, list)):
        if len(value) != 2:
            raise TypeError(f"{name} must be a number or a pair of numbers, got {_shown(value)}.")
        first, second = value
    else:
        first = second = value
    check = _number if negative else _size
    return check(name, first), check(name, second)


class Particles(Visual):
    """Many small things that fly from one place, live for a moment, and disappear::

        sparks = app.add(pk.Particles(400, 300, colors=["white", "orange"], glow=True))
        sparks.burst(40)

        smoke = app.add(pk.Particles(400, 300, rate=20, direction=-90, spread=30,
                                     speed=40, size=(8, 30), colors=["gray"]))

    They move by themselves while their scene is on screen. Moving the source leaves those
    behind that are already flying. ``lifetime`` and ``speed`` can be a pair, for something
    between two numbers. ``size`` can be a pair, for the size at the beginning and the end.
    ``colors`` are what each one goes through during its life.
    """

    __slots__ = (
        "_alive", "_clock", "_colors", "_direction", "_fade", "_gravity", "_image", "_lifetime",
        "_most", "_now", "_random", "_rate", "_seen", "_shades", "_size", "_speed", "_spin",
        "_spread", "_waiting", "_was_at",
    )  # fmt: skip

    def __init__(
        self,
        x: float,
        y: float,
        *,
        rate: float = 0.0,
        lifetime: float | Range = (0.4, 0.8),
        speed: float | Range = (40.0, 160.0),
        direction: float = 0.0,
        spread: float = 360.0,
        gravity: float = 0.0,
        size: float | Range = (6.0, 0.0),
        colors: Sequence[ColorLike] = ("white",),
        image: Image | str | os.PathLike[str] | None = None,
        spin: float | Range = 0.0,
        fade: bool = True,
        most: int = 1000,
        seed: int | None = None,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        super().__init__(x, y, opacity=opacity, visible=visible, layer=layer, glow=glow)
        self.rate = rate
        self.lifetime = lifetime
        self.speed = speed
        self.direction = direction
        self.spread = spread
        self.gravity = gravity
        self.size = size
        self.colors = colors
        self.image = image
        self.spin = spin
        self.fade = fade
        if type(most) is not int or most < 1:
            raise ValueError(f"most must be a whole number of at least 1, got {most!r}.")
        self._most = most
        self._random = random.Random(seed)
        # (time of birth, lifetime, x, y, speed right, speed down, first angle, spin)
        self._alive: list[tuple[float, float, float, float, float, float, float, float]] = []
        self._now = self._waiting = 0.0
        self._clock: Timeline | None = None
        self._seen = 0.0
        self._was_at = (self._x, self._y)

    # What they are like ----------------------------------------------------------

    @property
    def rate(self) -> float:
        """How many appear every second. With 0, only `burst` makes some."""
        return self._rate

    @rate.setter
    def rate(self, value: float) -> None:
        self._rate = _size("rate", value)

    @property
    def lifetime(self) -> Range:
        """Seconds that they live, as the shortest and the longest."""
        return self._lifetime

    @lifetime.setter
    def lifetime(self, value: float | Range) -> None:
        self._lifetime = _range("lifetime", value)

    @property
    def speed(self) -> Range:
        """Pixels per second, as the slowest and the fastest."""
        return self._speed

    @speed.setter
    def speed(self, value: float | Range) -> None:
        self._speed = _range("speed", value)

    @property
    def direction(self) -> float:
        """Where they fly, in degrees: 0 is right, 90 down, and -90 up."""
        return self._direction

    @direction.setter
    def direction(self, value: float) -> None:
        self._direction = _number("direction", value)

    @property
    def spread(self) -> float:
        """How wide they fan out around the direction, in degrees. 360 is everywhere."""
        return self._spread

    @spread.setter
    def spread(self, value: float) -> None:
        self._spread = _size("spread", value)

    @property
    def gravity(self) -> float:
        """How much faster they fall every second, in pixels per second. Negative rises."""
        return self._gravity

    @gravity.setter
    def gravity(self, value: float) -> None:
        self._gravity = _number("gravity", value)

    @property
    def size(self) -> Range:
        """How wide they are at the beginning and at the end, in pixels."""
        return self._size

    @size.setter
    def size(self, value: float | Range) -> None:
        self._size = _range("size", value)

    @property
    def spin(self) -> Range:
        """How fast images turn, in degrees per second, from the slowest to the fastest."""
        return self._spin

    @spin.setter
    def spin(self, value: float | Range) -> None:
        self._spin = _range("spin", value, negative=True)

    @property
    def colors(self) -> tuple[Color, ...]:
        """The colors that each one goes through. They tint the image, if there is one."""
        return self._colors

    @colors.setter
    def colors(self, value: Sequence[ColorLike]) -> None:
        if isinstance(value, (str, Color)) or not value or not isinstance(value, (tuple, list)):
            raise TypeError(f"colors must be a list of colors, got {_shown(value)}.")
        self._colors = tuple(Color.parse(color) for color in value)
        self._shades = [self._shade(i / (_SHADES - 1)) for i in range(_SHADES)]

    def _shade(self, part: float) -> Color:
        at = part * (len(self._colors) - 1)
        index = min(int(at), len(self._colors) - 2)
        if index < 0:
            return self._colors[0]
        a, b, part = self._colors[index], self._colors[index + 1], at - index
        return Color(
            round(a.r + (b.r - a.r) * part), round(a.g + (b.g - a.g) * part),
            round(a.b + (b.b - a.b) * part), round(a.a + (b.a - a.a) * part),
        )  # fmt: skip

    @property
    def image(self) -> Image | None:
        """What each one looks like, or None for dots."""
        return self._image

    @image.setter
    def image(self, value: Image | str | os.PathLike[str] | None) -> None:
        self._image = None if value is None else _as_image(value)

    @property
    def fade(self) -> bool:
        """Whether they become transparent toward the end."""
        return self._fade

    @fade.setter
    def fade(self, value: bool) -> None:
        self._fade = _flag("fade", value)

    # What happens ----------------------------------------------------------------

    def burst(self, count: int) -> None:
        """Let this many fly at once. Beyond ``most``, the oldest ones disappear."""
        if type(count) is not int or count < 0:
            raise ValueError(f"count must be a whole number, got {count!r}.")
        for _ in range(min(count, self._most)):
            self._add(self._now, self._x, self._y)
        self._trim()

    def _add(self, born: float, x: float, y: float) -> None:
        pick = self._random.uniform
        half = min(self._spread, 360.0) / 2
        angle = math.radians(self._rotation + self._direction + pick(-half, half))
        speed = pick(*self._speed)
        turn = pick(0.0, 360.0) if self._spin != (0.0, 0.0) else 0.0
        self._alive.append((
            born, pick(*self._lifetime), x, y, math.cos(angle) * speed, math.sin(angle) * speed,
            turn, pick(*self._spin),
        ))  # fmt: skip

    def _trim(self) -> None:
        if len(self._alive) > self._most:
            del self._alive[: len(self._alive) - self._most]

    @property
    def count(self) -> int:
        """How many are alive."""
        return len(self._alive)

    def clear(self) -> None:
        """Let all of them disappear at once."""
        self._alive.clear()

    @property
    def width(self) -> float:
        """Always 0: the source is a point, and particles are only for looking at."""
        return 0.0

    @property
    def height(self) -> float:
        return 0.0

    def contains(self, x: float, y: float) -> bool:
        return False

    def _advance(self, clock: Timeline | None) -> None:
        if clock is None:
            return
        passed = clock.now - self._seen if clock is self._clock else 0.0
        self._clock, self._seen = clock, clock.now
        if self._rate and passed > 0:
            due = self._waiting + passed * self._rate
            count = int(due)
            self._waiting = due - count
            x, y = self._was_at
            for i in range(max(0, count - self._most), count):
                # Spread over the time and way since the last frame, not all in one place.
                part = (i + 1) / count
                self._add(
                    self._now + passed * part, x + (self._x - x) * part, y + (self._y - y) * part
                )
            self._trim()
        self._was_at = (self._x, self._y)
        if passed > 0:
            now = self._now = self._now + passed
            self._alive = [p for p in self._alive if now - p[0] < p[1]]

    def _emit(self, draw_list: DrawList) -> None:
        self._advance(draw_list.timeline)
        now, gravity, opacity, fade = self._now, self._gravity / 2, self._opacity, self._fade
        first, growth = self._size[0], self._size[1] - self._size[0]
        shades, image = self._shades, self._image
        if image is not None:
            source = image._source(False, False)
            shape = image.height / image.width
        for born, lifetime, x, y, vx, vy, angle, spin in self._alive:
            age = now - born
            part = age / lifetime if lifetime else 1.0
            part = 0.0 if part < 0.0 else 1.0 if part > 1.0 else part
            half = (first + growth * part) / 2
            shown = opacity * (1.0 - part) if fade else opacity
            color = shades[int(part * 31.999)]
            x, y = x + vx * age, y + (vy + gravity * age) * age
            if image is None:
                draw_list.add_shape(KIND_CIRCLE, x, y, half, half, 0.0, color, None, 0.0, shown)
            else:
                draw_list.add_image(
                    image._data, x, y, half, half * shape, angle + spin * age, source, color,
                    shown, True,
                )  # fmt: skip

    def __repr__(self) -> str:
        return f"<Particles at x={self._x:g}, y={self._y:g}, {len(self._alive)} alive>"
