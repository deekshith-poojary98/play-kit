"""The numbers: towers, their upgrades, enemies, and waves. Change the balance here.

After a change, run ``bot.py`` to see how several ways of playing get on.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from typing import Any

START_GOLD = {"Sunken Court": 280, "The Crossing": 420, "Twin Gates": 320}
START_LIVES = 20
SELL_SHARE = 0.75
WAVES = 20  # win after this many, then play on for as long as you can
WAVE_REST = 22.0  # seconds from the last arrival of one wave to the start of the next


@dataclass(frozen=True)
class Stats:
    """What a tower can do at its level. Not every tower uses every number."""

    damage: float = 0.0
    reach: float = 0.0
    wait: float = 1.0  # seconds between shots
    splash: float = 0.0
    count: int = 1  # bolts, bomblets, targets, or saws
    pierce: int = 1
    slow: float = 0.0
    stun: float = 0.0
    poison: float = 0.0  # damage a second
    weaken: float = 0.0  # extra damage that enemies in reach take, as a share
    melt: float = 0.0  # armor removed by a hit
    spread: bool = False
    size: float = 1.0


@dataclass(frozen=True)
class Mastery:
    name: str
    about: str
    changes: dict[str, Any]


@dataclass(frozen=True)
class TowerKind:
    name: str
    about: str
    cost: int
    stats: Stats
    on_floor: bool = False  # enemies walk over it
    masteries: tuple[Mastery, ...] = ()
    aims: bool = True  # whether it picks a target

    def at(self, level: int, mastery: int | None = None) -> Stats:
        """Levels are 1 to 3. A mastery comes on top of level 3."""
        s = self.stats
        power, far = 1.6 ** (level - 1), 1.0 + 0.08 * (level - 1)
        s = replace(
            s,
            damage=s.damage * power,
            poison=s.poison * power,
            reach=s.reach * far,
            slow=min(0.75, s.slow * (1.0 + 0.2 * (level - 1))),
        )
        return replace(s, **self.masteries[mastery].changes) if mastery is not None else s

    def price(self, level: int) -> int:
        """What it costs to go up from this level."""
        return round(self.cost * {1: 0.9, 2: 1.6, 3: 2.8}[level] / 5) * 5


def _with(kind: TowerKind, *masteries: tuple[str, str, dict[str, Any]]) -> TowerKind:
    """Masteries written as multiples of level 3 for numbers under a ``*`` name."""
    top = kind.at(3)
    made = []
    for name, about, changes in masteries:
        exact = {
            key.rstrip("*"): getattr(top, key[:-1]) * value if key.endswith("*") else value
            for key, value in changes.items()
        }
        made.append(Mastery(name, about, exact))
    return replace(kind, masteries=tuple(made))


TOWERS = {
    "ballista": _with(
        TowerKind("Ballista", "Quick bolts at one enemy", 50, Stats(9, 104, 0.55)),
        ("Volley", "Three bolts at once", {"count": 3, "damage*": 0.75}),
        ("Siege bolts", "Pierce four enemies", {"pierce": 4, "damage*": 1.7}),
    ),
    "spikes": _with(
        TowerKind(
            "Spikes", "A floor trap. Hits all who cross", 40, Stats(11, 0, 1.0), True, aims=False
        ),
        ("Barbs", "Hits also hold the victim", {"stun": 0.35, "damage*": 1.4}),
        ("Piston", "Strikes twice as often", {"wait*": 0.45}),
    ),
    "venom": _with(
        TowerKind(
            "Venom vat", "Poison that ignores armor", 70, Stats(0, 70, 1.3, count=5, poison=7)
        ),
        ("Plague", "Poison jumps when a victim falls", {"spread": True, "count": 8}),
        ("Acid", "Also melts armor", {"melt": 2.0, "poison*": 1.5}),
    ),
    "barricade": TowerKind("Barricade", "Blocks the way", 15, Stats(), aims=False),
    "frost": _with(
        TowerKind("Frost coil", "Slows all in reach", 65, Stats(0, 72, 4.0, slow=0.32), aims=False),
        ("Deep freeze", "Freezes all every 4 seconds", {"stun": 0.9}),
        ("Brittle", "The cold take 35% more damage", {"weaken": 0.35}),
    ),
    "mortar": _with(
        TowerKind("Mortar", "Shells a crowd on the ground", 110, Stats(24, 160, 2.2, splash=32)),
        ("Cluster", "Each shell drops four more", {"count": 5, "damage*": 0.7}),
        ("Quake", "Larger blasts that stun", {"splash": 52.0, "stun": 0.5, "damage*": 1.3}),
    ),
    "arc": _with(
        TowerKind("Arc orb", "Lightning that jumps", 125, Stats(15, 92, 1.0, count=4)),
        ("Storm", "Jumps to ten enemies", {"count": 10, "damage*": 1.15}),
        ("Overload", "Every jump stuns", {"stun": 0.35, "damage*": 1.5}),
    ),
    "beam": _with(
        TowerKind("Ruby lens", "A steady ray. Ignores armor", 150, Stats(30, 118, 0.0, pierce=1)),
        ("Prism", "Burns all along the ray", {"pierce": 99, "damage*": 1.1}),
        ("Focus", "Far stronger on one enemy", {"damage*": 2.3}),
    ),
    "saw": _with(
        TowerKind("Saw thrower", "Blades that cut through crowds", 115, Stats(13, 100, 1.9)),
        ("Twin saws", "Two blades at once", {"count": 2}),
        ("Great saw", "A huge, heavy blade", {"size": 1.8, "damage*": 1.9}),
    ),
}
TARGETING = ("first", "last", "strong", "weak", "near")


@dataclass(frozen=True)
class EnemyKind:
    name: str
    health: float
    speed: float
    gold: int
    armor: float = 0.0
    lives: int = 1
    radius: float = 7.0
    flies: bool = False
    careful: bool = False  # goes around towers when a longer way is safer
    heals: float = 0.0
    splits: int = 0


ENEMIES = {
    "raider": EnemyKind("Raider", 21, 34, 3),
    "scout": EnemyKind("Scout", 15, 58, 3, radius=6, careful=True),
    "imp": EnemyKind("Imp", 7, 45, 1, radius=5),
    "knight": EnemyKind("Knight", 46, 27, 5, armor=4, radius=8),
    "shaman": EnemyKind("Shaman", 36, 30, 6, heals=4, careful=True),
    "bat": EnemyKind("Bat", 16, 43, 3, radius=6, flies=True),
    "slime": EnemyKind("Slime", 52, 25, 3, radius=9, splits=3),
    "brute": EnemyKind("Brute", 190, 20, 14, armor=3, lives=3, radius=11),
    "warlord": EnemyKind("Warlord", 1300, 15, 150, armor=5, lives=10, radius=16),
}
# How much of a wave's strength one enemy uses up.
_WEIGHT = {
    "raider": 5, "scout": 5.5, "imp": 1.9, "knight": 13, "shaman": 12, "bat": 7,
    "slime": 14, "brute": 45, "warlord": 420,
}  # fmt: skip
# What each wave is made of. After the last one the list repeats from wave 11, only stronger.
_THEMES = (
    "raider", "raider scout", "imp", "raider knight", "bat raider",
    "imp slime", "knight scout", "shaman raider", "bat imp", "warlord raider",
    "brute scout", "imp imp slime", "knight shaman", "bat bat scout", "brute knight shaman",
    "slime imp scout", "knight knight bat", "brute shaman imp", "bat slime knight",
    "warlord brute imp shaman",
)  # fmt: skip


@dataclass(frozen=True)
class Group:
    """Some enemies of one kind that arrive one after another."""

    kind: str
    count: int
    gap: float
    start: float
    gate: int


@dataclass(frozen=True)
class Wave:
    number: int
    groups: tuple[Group, ...]
    toughness: float  # multiplies health
    kinds: tuple[str, ...] = field(default=())

    @property
    def length(self) -> float:
        return max(g.start + g.gap * g.count for g in self.groups)

    @property
    def size(self) -> int:
        return sum(g.count for g in self.groups)


def make_wave(number: int, gates: int) -> Wave:
    """Waves count from 1, and are the same every time."""
    rng = random.Random(number * 7919)
    theme = _THEMES[number - 1 if number <= WAVES else 10 + (number - 1) % 10].split()
    strength = 44 + 22 * number + 3.6 * number**2
    toughness = 1.0 + 0.07 * (number - 1) + 0.008 * (number - 1) ** 2
    bosses = theme.count("warlord")
    share = max(strength * 0.35, strength - bosses * 420) / max(1, len(theme) - bosses)
    groups = []
    for i, kind in enumerate(theme):
        count = 1 + number // 30 if kind == "warlord" else max(1, round(share / _WEIGHT[kind]))
        # A crowd arrives faster in later waves, so its length stays about the same.
        gap = {"warlord": 6.0}.get(kind, min(0.8, 11.0 / count))
        ways = gates if count > 3 else 1
        for way in range(ways):
            part = count // ways + (way < count % ways)
            gate = (way + rng.randrange(gates)) % gates if ways == 1 else way
            groups.append(Group(kind, part, gap * ways, i * 3.5 + way * gap, gate))
    return Wave(number, tuple(groups), toughness, tuple(dict.fromkeys(theme)))
