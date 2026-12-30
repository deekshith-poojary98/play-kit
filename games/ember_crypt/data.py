"""The numbers: weapons, enemies, and items. Change the balance here.

After a change, run ``bot.py`` to see whether the levels can still be finished.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Weapon:
    name: str
    ammo: str  # an empty string never runs out
    damage: float
    wait: float
    pellets: int = 1
    spread: float = 0.0
    kick: float = 1.0
    shoots: str = ""  # a missile, or nothing for an instant hit


WEAPONS = {
    "pistol": Weapon("Sidearm", "", 13, 0.34, spread=0.012, kick=0.6),
    "shotgun": Weapon("Scattergun", "shells", 9, 0.85, pellets=9, spread=0.085, kick=1.6),
    "repeater": Weapon("Repeater", "rounds", 11, 0.1, spread=0.035, kick=0.5),
    "cannon": Weapon("Ember cannon", "embers", 80, 0.8, kick=1.8, shoots="ember"),
}
MOST = {"shells": 40, "rounds": 200, "embers": 20}


@dataclass(frozen=True)
class EnemyKind:
    name: str
    health: float
    speed: float
    radius: float
    damage: float
    reach: float  # how far it attacks from
    windup: float  # from the start of an attack to the blow, a warning for the player
    wait: float  # between attacks
    shoots: str = ""
    flinch: float = 0.5  # how likely a hit interrupts it
    height: float = 0.9


ENEMIES = {
    "husk": EnemyKind("Husk", 45, 1.5, 0.26, 11, 0.95, 0.4, 0.7, flinch=0.6),
    "warden": EnemyKind("Warden", 60, 1.3, 0.27, 9, 11.0, 0.55, 1.5, "bolt", 0.45),
    "hound": EnemyKind("Hound", 32, 3.3, 0.27, 8, 1.05, 0.28, 0.6, flinch=0.5, height=0.6),
    "shade": EnemyKind("Shade", 85, 1.7, 0.27, 16, 10.0, 0.7, 2.0, "fire", 0.35),
    "furnace": EnemyKind("The Furnace", 1500, 1.15, 0.45, 18, 14.0, 0.7, 1.1, "fire", 0.02, 1.35),
}


@dataclass(frozen=True)
class Missile:
    speed: float
    size: float
    splash: float = 0.0


MISSILES = {
    "bolt": Missile(6.5, 0.08),
    "fire": Missile(5.0, 0.13),
    "ember": Missile(11.0, 0.12, 1.9),
}

# What an item gives: health, armor, or ammunition.
GIVES = {
    "health": ("health", 25),
    "armor": ("armor", 50),
    "shells": ("shells", 8),
    "rounds": ("rounds", 40),
    "embers": ("embers", 4),
    "gun_shotgun": ("shells", 8),
    "gun_repeater": ("rounds", 60),
    "gun_cannon": ("embers", 6),
}
LABELS = {
    "health": "A flask of blood", "armor": "Grave plate", "shells": "Shells", "rounds": "Rounds",
    "embers": "Embers", "gun_shotgun": "The scattergun!", "gun_repeater": "The repeater!",
    "gun_cannon": "The ember cannon!", "key_ember": "The ember key", "key_bone": "The bone key",
}  # fmt: skip
