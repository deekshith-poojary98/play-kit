"""Animated sprites: pictures shown one after another."""

from __future__ import annotations

import os
from collections.abc import Iterable
from typing import TYPE_CHECKING

from .images import Image, _as_image
from .objects import _flag, _number, _shown

if TYPE_CHECKING:
    from .timeline import Timeline


class Animation:
    """Pictures shown one after another, ``fps`` of them a second. Play it on a sprite::

        frames = pk.load_image("hero.png").grid(8, 2)  # 8 pictures wide, 2 high
        run = pk.Animation(frames[:8], fps=12)
        attack = pk.Animation(frames[8:], fps=20, repeat=False)
        hero.play(run)

    Several sprites can play the same animation, each at its own moment.
    """

    __slots__ = ("_fps", "_images", "_repeat")

    def __init__(
        self,
        images: Iterable[Image | str | os.PathLike[str]],
        *,
        fps: float = 12.0,
        repeat: bool = True,
    ) -> None:
        if isinstance(images, (str, Image)):
            raise TypeError(f"An animation needs a list of images, got {_shown(images)}.")
        self._images = tuple(_as_image(image) for image in images)
        if not self._images:
            raise ValueError("An animation needs at least one image.")
        self._fps = _number("fps", fps)
        if self._fps <= 0:
            raise ValueError(f"fps must be more than 0, got {fps!r}.")
        self._repeat = _flag("repeat", repeat)

    @property
    def images(self) -> tuple[Image, ...]:
        return self._images

    @property
    def fps(self) -> float:
        """Pictures per second."""
        return self._fps

    @property
    def repeat(self) -> bool:
        """Whether it starts again at the end. Otherwise it stops at the last picture."""
        return self._repeat

    @property
    def seconds(self) -> float:
        """How long it takes to show every picture once."""
        return len(self._images) / self._fps

    def image_at(self, seconds: float) -> Image:
        """The picture that shows this long after the start."""
        number = max(int(seconds * self._fps + 1e-6), 0)
        count = len(self._images)
        return self._images[number % count if self._repeat else min(number, count - 1)]

    def __repr__(self) -> str:
        return f"<Animation of {len(self._images)} images, fps={self._fps:g}>"


class _Playing:
    """An animation on one sprite, and how much of it was shown."""

    __slots__ = ("animation", "clock", "played", "seen", "then")

    def __init__(self, animation: Animation, then: Animation | None) -> None:
        self.animation = animation
        self.then = then
        self.played = 0.0
        self.clock: Timeline | None = None
        self.seen = 0.0

    def advance(self, clock: Timeline | None) -> Image:
        """The picture to show now. Time is that of the scene that the sprite is in."""
        if clock is not None:
            if clock is self.clock:
                self.played += clock.now - self.seen
            self.clock, self.seen = clock, clock.now
        if self.then is not None and self.finished:
            self.played -= self.animation.seconds
            self.animation, self.then = self.then, None
        return self.animation.image_at(self.played)

    @property
    def finished(self) -> bool:
        return not self.animation._repeat and self.played >= self.animation.seconds - 1e-6
