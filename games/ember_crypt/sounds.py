"""Every sound of the game, computed when it starts. There are no sound files.

A sound is a list of numbers from -1 to 1, 22,050 for each second. Most are noise and falling
tones that fade out. `Ears` plays them where the events of the rules happen.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from functools import cache

from sim import Event, Sim

import play_kit as pk

RATE = 22050
HEARING = 0.3  # how quickly sounds get quieter with distance
Samples = list[float]


def tone(
    seconds: float, start: float, end: float, *, fade: float = 3.0, harsh: float = 0.0
) -> Samples:
    """A tone that slides from one pitch to another. ``harsh`` makes it growl."""
    count, phase, out = round(seconds * RATE), 0.0, []
    for i in range(count):
        part = i / count
        phase += (start + (end - start) * part) / RATE
        wave = math.sin(phase * math.tau)
        if harsh:
            wave = max(-1.0, min(1.0, wave * (1 + harsh * 6)))
        out.append(wave * (1 - part) ** fade * min(1.0, i / 60))
    return out


def noise(seconds: float, start: float, end: float, *, fade: float = 3.0, seed: int = 1) -> Samples:
    """Noise that gets duller. ``start`` and ``end`` go from 0, a rumble, to 1, a hiss."""
    rng = random.Random(seed)
    count, level, out = round(seconds * RATE), 0.0, []
    for i in range(count):
        part = i / count
        sharp = start + (end - start) * part
        level += (rng.uniform(-1, 1) - level) * max(0.01, sharp)
        out.append(level * (1 - part) ** fade * min(1.0, i / 30))
    return out


def mix(*parts: tuple[float, float, Samples], peak: float = 0.8) -> Samples:
    """Lay samples over each other: ``(seconds to wait, loudness, samples)`` for each."""
    length = max(round(wait * RATE) + len(samples) for wait, _, samples in parts)
    out = [0.0] * length
    for wait, loud, samples in parts:
        # Every part first gets the same height, because dull noise is much weaker.
        loud /= max(map(abs, samples)) or 1.0
        begin = round(wait * RATE)
        for i, value in enumerate(samples):
            out[begin + i] += value * loud
    high = max(map(abs, out)) or 1.0
    return [value * peak / high for value in out]


RECIPES: dict[str, Callable[[], Samples]] = {
    "pistol": lambda: mix((0, 1, noise(0.18, 0.7, 0.1, fade=4)), (0, 0.8, tone(0.14, 220, 60))),
    "shotgun": lambda: mix(
        (0, 1, noise(0.45, 0.6, 0.03, fade=4)),
        (0, 0.9, tone(0.3, 130, 38)),
        (0.42, 0.25, noise(0.05, 0.9, 0.5)),
        (0.55, 0.3, noise(0.06, 0.9, 0.4, seed=2)),
    ),
    "repeater": lambda: mix((0, 1, noise(0.1, 0.8, 0.2)), (0, 0.6, tone(0.08, 300, 90))),
    "cannon": lambda: mix((0, 0.7, noise(0.5, 0.2, 0.03)), (0, 1, tone(0.45, 240, 45, harsh=0.4))),
    "empty": lambda: mix((0, 1, noise(0.03, 1, 0.8)), (0.05, 0.6, noise(0.03, 1, 0.8)), peak=0.3),
    "switch": lambda: mix(
        (0, 1, noise(0.05, 0.7, 0.4)), (0.09, 1, noise(0.05, 0.9, 0.5)), peak=0.3
    ),
    "door": lambda: mix((0, 1, noise(0.7, 0.05, 0.02, fade=1)), (0.6, 0.8, tone(0.2, 90, 50))),
    "crumble": lambda: mix(
        *((i * 0.09, 1 - i * 0.1, noise(0.4, 0.3, 0.02, seed=i)) for i in range(7))
    ),
    "blood": lambda: mix((0, 1, noise(0.12, 0.25, 0.05)), (0, 0.5, tone(0.1, 160, 70)), peak=0.5),
    "fall": lambda: mix(
        (0, 1, tone(0.5, 170, 45, harsh=0.6, fade=2)), (0.25, 0.7, noise(0.25, 0.15, 0.02))
    ),
    "blast": lambda: mix(
        (0, 1, noise(1.1, 0.4, 0.01, fade=3)), (0, 1, tone(0.8, 90, 25, fade=2)), peak=0.95
    ),
    "wake": lambda: mix(
        (0, 1, tone(0.35, 85, 130, harsh=0.8, fade=1)), (0.2, 0.7, tone(0.35, 120, 60, harsh=0.8))
    ),
    "shot": lambda: mix(
        (0, 1, tone(0.3, 700, 180, fade=2)), (0, 0.5, noise(0.25, 0.5, 0.1)), peak=0.5
    ),
    "fizzle": lambda: mix((0, 1, noise(0.2, 0.9, 0.3)), peak=0.3),
    "ouch": lambda: mix(
        (0, 1, tone(0.22, 210, 120, harsh=0.3, fade=1.5)), (0, 0.5, noise(0.1, 0.3, 0.1))
    ),
    "dead": lambda: mix(
        (0, 1, tone(1.4, 200, 40, harsh=0.4, fade=1.2)), (0.9, 0.8, noise(0.4, 0.1, 0.02))
    ),
    "take": lambda: mix((0, 1, tone(0.12, 520, 520)), (0.07, 1, tone(0.16, 780, 780)), peak=0.35),
    "prize": lambda: mix(
        *((i * 0.1, 1, tone(0.3, note, note)) for i, note in enumerate((392, 523, 659, 784))),
        peak=0.5,
    ),
    "won": lambda: mix(
        *(
            (i * 0.16, 1, tone(0.7, note, note, fade=2))
            for i, note in enumerate((262, 330, 392, 523))
        ),
        peak=0.5,
    ),
}


@cache
def sounds() -> dict[str, pk.Sound]:
    return {name: pk.Sound.from_samples(make(), rate=RATE) for name, make in RECIPES.items()}


def name_of(event: Event) -> str:
    """Which sound an event makes, or nothing."""
    if event.kind == "fire":
        return event.name
    if event.kind == "take" and event.name.startswith(("gun", "key")):
        return "prize"
    return event.kind if event.kind in RECIPES else ""


class Ears:
    """Plays the events of the rules as the player would hear them."""

    def __init__(self, app: pk.Application) -> None:
        self.app = app

    @property
    def deaf(self) -> bool:
        return self.app.sound_volume == 0

    @deaf.setter
    def deaf(self, value: bool) -> None:
        self.app.sound_volume = 0 if value else 1

    def hear(self, sim: Sim) -> None:
        """Play this step's events. Nine pellets that hit at once are one sound, the nearest."""
        loudest: dict[str, tuple[float, float]] = {}
        for event in sim.events:
            name = name_of(event)
            volume, pan = self._place(sim, event)
            if name and volume > loudest.get(name, (0.02, 0.0))[0]:
                loudest[name] = volume, pan
        for name, (volume, pan) in loudest.items():
            sounds()[name].play(volume=volume, pan=pan)

    def _place(self, sim: Sim, event: Event) -> tuple[float, float]:
        """How loud an event is, and from which side it comes."""
        p = sim.player
        dx, dy = event.x - p.x, event.y - p.y
        far = math.hypot(dx, dy)
        nowhere = event.x == event.y == 0.0
        if nowhere or far < 0.5 or event.kind in {"fire", "take", "ouch"}:
            return 1.0, 0.0
        side = math.sin(math.atan2(dy, dx) - p.angle)
        return 1 / (1 + (far * HEARING) ** 2), side * 0.8
