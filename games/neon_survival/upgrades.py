"""What the player can become: stats that grow, and the upgrades that grow them."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

CHOICES = 3


@dataclass
class Stats:
    """Changes to the player during one run. Sizes and rates multiply the base values."""

    max_health: int = 100
    speed: float = 1.0
    dash_recharge: float = 1.0
    fire_rate: float = 1.0
    bolts: int = 1
    ring_size: float = 1.0
    ring_rate: float = 1.0
    slash_size: float = 1.0
    slash_damage: int = 1
    magnet: float = 1.0


@dataclass(frozen=True)
class Upgrade:
    name: str
    text: tuple[str, str]
    limit: int
    apply: Callable[[Stats], None]


def _grow(field: str, amount: float) -> Callable[[Stats], None]:
    def apply(stats: Stats) -> None:
        setattr(stats, field, getattr(stats, field) + amount)

    return apply


UPGRADES = (
    Upgrade("Wide ring", ("The thorned ring", "reaches further"), 4, _grow("ring_size", 0.22)),
    Upgrade("Hot ring", ("The thorned ring", "burns faster"), 4, _grow("ring_rate", 0.35)),
    Upgrade("Long blade", ("Slashes reach", "further"), 4, _grow("slash_size", 0.2)),
    Upgrade("Keen blade", ("Slashes deal", "1 more damage"), 3, _grow("slash_damage", 1)),
    Upgrade("Split bolt", ("Fire one more", "bolt each shot"), 3, _grow("bolts", 1)),
    Upgrade("Quick hands", ("Shoot and slash", "faster"), 4, _grow("fire_rate", 0.18)),
    Upgrade("Quick dash", ("Dash recharges", "faster"), 3, _grow("dash_recharge", 0.35)),
    Upgrade("Light feet", ("Move faster", ""), 3, _grow("speed", 0.1)),
    Upgrade("Big heart", ("25 more health", "and heal 25"), 4, _grow("max_health", 25)),
    Upgrade("Magnet", ("Pull in gems from", "further away"), 3, _grow("magnet", 0.6)),
)


def gems_for_level(level: int) -> int:
    """Gems needed to go from this level to the next."""
    return 6 + 5 * (level - 1)


class Growth:
    """Levels, gems, and the upgrades taken in one run."""

    def __init__(self) -> None:
        self.level = 1
        self.gems = 0
        self.taken: dict[str, int] = {}
        self.offer: list[Upgrade] = []

    def collect(self, value: int) -> None:
        self.gems += value

    @property
    def ready(self) -> bool:
        return self.gems >= gems_for_level(self.level)

    @property
    def progress(self) -> float:
        return min(1.0, self.gems / gems_for_level(self.level))

    def level_up(self, rng: random.Random) -> list[Upgrade]:
        """Spend the gems and offer upgrades that still have room to grow."""
        self.gems -= gems_for_level(self.level)
        self.level += 1
        open_ones = [up for up in UPGRADES if self.taken.get(up.name, 0) < up.limit]
        self.offer = rng.sample(open_ones, min(CHOICES, len(open_ones)))
        return self.offer

    def take(self, upgrade: Upgrade, stats: Stats) -> None:
        upgrade.apply(stats)
        self.taken[upgrade.name] = self.taken.get(upgrade.name, 0) + 1
        self.offer = []
