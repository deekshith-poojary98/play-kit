"""The creatures, weapons, and items, as models."""

from __future__ import annotations

import math

import numpy as np
from sculpt import Model, turn
from walls import skull_model

Frames = list[tuple[str, Model]]
WALK = (0.0, 0.25, 0.5, 0.75)


def add(target: Model, part: Model, size: float, at: tuple, tilt: np.ndarray | None = None) -> None:
    """Put a scaled copy of one model into another."""
    m = part.moved(tilt if tilt is not None else np.eye(3))
    shift = np.array(at, float)
    for kind, a, b, c, mat in m.parts:
        a = a * size + shift
        if kind == "limb":
            target.parts.append((kind, a, b * size + shift, (c[0] * size, c[1] * size), mat))
        elif kind == "pipe":
            target.parts.append((kind, a, b * size + shift, c * size, mat))
        elif kind == "ball":
            target.parts.append((kind, a, b * size, c, mat))
        else:
            target.parts.append((kind, a, b * size, (c[0], c[1] * size), mat))


def legs(m: Model, step: float, hip: float, wide: float, thick: float, mat: str, boot: str) -> None:
    for s in (-1, 1):
        swing = math.sin((step + (0.5 if s > 0 else 0)) * math.tau)
        lift = max(0.0, math.cos((step + (0.5 if s > 0 else 0)) * math.tau)) * 0.06
        foot = (s * wide * 1.15, 0.03 + lift, swing * 0.13)
        knee = (s * wide * 1.3, hip * 0.52 + lift * 0.6, swing * 0.09 + 0.06)
        m.limb((s * wide, hip, 0), knee, thick * 1.25, thick * 0.9, mat)
        m.limb(knee, foot, thick * 0.9, thick * 0.7, mat)
        m.limb(foot, (foot[0], foot[1] - 0.005, foot[2] + 0.08), thick * 0.95, thick * 0.75, boot)


def stand_height(m: Model) -> float:
    return max(max(p[1][1], p[2][1] if p[0] in ("limb", "pipe") else 0.0) for p in m.parts)


def fallen(stand: Model, part: float) -> Model:
    """Tips a figure over onto its side, from 0 to 1."""
    return stand.moved(
        turn(yaw=0.5 * part, roll=-1.5 * part), (-0.45 * part * stand_height(stand), 0.09 * part, 0)
    )


def husk(step: float = 0.0, attack: float = 0.0, pain: float = 0.0) -> Model:
    """A thin dead thing with a bare skull and embers in its ribs."""
    m = Model()
    legs(m, step, 0.38, 0.07, 0.042, "flesh", "flesh")
    lean = 0.05 + attack * 0.08 - pain * 0.1
    chest = (pain * 0.04, 0.58, lean)
    m.limb((0, 0.38, 0), (chest[0], 0.52, lean * 0.7), 0.07, 0.06, "flesh")
    m.ball((0, 0.385, 0), (0.1, 0.045, 0.075), "bone")
    for i in range(5):  # rags hang from the hips
        x = -0.08 + i * 0.04
        m.limb((x, 0.38, 0.06), (x * 1.2, 0.2 + 0.05 * (i % 2), 0.08), 0.026, 0.012, "robe")
    m.ball(chest, (0.125, 0.12, 0.085), "flesh")
    m.ball((chest[0], 0.56, lean + 0.055), (0.055, 0.065, 0.04), "ember")
    for s in (-1, 1):
        for i in range(3):
            y = 0.62 - i * 0.045
            m.limb(
                (chest[0], y + 0.012, lean + 0.092),
                (chest[0] + s * 0.1, y, lean + 0.05),
                0.012,
                0.014,
                "bone",
            )
        swing = math.sin((step + (0 if s > 0 else 0.5)) * math.tau) * 0.1
        shoulder = (chest[0] + s * 0.15, 0.66, lean)
        elbow = (s * 0.22, 0.5 + attack * 0.18, swing * 0.6 + attack * 0.12 + 0.03)
        hand = (s * (0.2 - attack * 0.08), 0.35 + attack * 0.4, swing + 0.08 + attack * 0.24)
        m.ball(shoulder, 0.052, "flesh")
        m.limb(shoulder, elbow, 0.04, 0.03, "flesh")
        m.limb(elbow, hand, 0.03, 0.026, "flesh")
        for i in (-1, 0, 1):
            tip = (hand[0] + i * 0.03, hand[1] - 0.05 + attack * 0.05, hand[2] + 0.05)
            m.limb(hand, tip, 0.014, 0.006, "bone")
    m.limb((chest[0], 0.66, lean), (chest[0], 0.75, lean + 0.02), 0.035, 0.03, "flesh")
    add(
        m,
        skull_model(jaw=0.05 * attack + 0.03 * pain),
        0.33,
        (chest[0] - pain * 0.05, 0.815, lean + 0.05),
        turn(pitch=-0.35 * pain + 0.1, roll=0.25 * pain),
    )
    return m


def warden(step: float = 0.0, attack: float = 0.0, pain: float = 0.0) -> Model:
    """A crypt guard with an iron helmet, a long coat, and a gun."""
    m = Model()
    legs(m, step, 0.36, 0.075, 0.05, "leather", "iron")
    m.limb((0, 0.3, 0), (0, 0.52, 0), 0.13, 0.1, "robe")
    m.ball((0, 0.57, 0), (0.15, 0.13, 0.1), "robe")
    m.box((0, 0.575, 0.075), (0.085, 0.075, 0.03), "iron", soft=0.02)
    m.box((0, 0.42, 0.0), (0.125, 0.022, 0.115), "leather")
    m.box((0, 0.42, 0.115), (0.028, 0.026, 0.012), "gold")
    for s in (-1, 1):
        m.ball((s * 0.16, 0.655, 0), (0.07, 0.055, 0.07), "iron")
        m.ball((s * 0.16, 0.7, 0), 0.018, "gold")
    high = 0.47 + attack * 0.12 - pain * 0.05
    m.limb((0.17, 0.63, 0), (0.2, 0.5, 0.06), 0.045, 0.036, "robe")
    m.limb((0.2, 0.5, 0.06), (0.09, high, 0.18), 0.036, 0.03, "robe")
    m.limb((-0.17, 0.63, 0), (-0.15, 0.49, 0.12), 0.045, 0.036, "robe")
    m.limb((-0.15, 0.49, 0.12), (0.03, high, 0.26), 0.036, 0.03, "robe")
    m.ball((0.09, high, 0.19), 0.034, "leather")
    m.ball((0.03, high, 0.27), 0.034, "leather")
    aim = attack * 0.02
    m.box((0.075, high + 0.01, 0.15), (0.03, 0.04, 0.12), "leather", soft=0.01)
    m.pipe((0.06, high + 0.03, 0.2), (0.03 - aim, high + 0.03, 0.44), 0.024, "iron")
    m.pipe((0.03 - aim, high + 0.03, 0.42), (0.03 - aim, high + 0.03, 0.46), 0.034, "gold")
    if attack > 0.9:
        m.ball((0.03, high + 0.03, 0.5), (0.1, 0.08, 0.06), "ember")
    m.ball((0, 0.79, 0.01), (0.095, 0.105, 0.1), "iron")
    m.box((0, 0.775, 0.095), (0.062, 0.016, 0.02), "dark")
    for s in (-1, 1):
        m.ball((s * 0.03, 0.775, 0.112), 0.011, "ember")
        m.limb((s * 0.09, 0.83, 0), (s * 0.15, 0.93, -0.01), 0.024, 0.008, "bone")
    m.box((0, 0.73, 0.085), (0.012, 0.045, 0.022), "gold")
    return m.moved(turn(roll=0.15 * pain, pitch=-0.2 * pain))


def hound(step: float = 0.0, attack: float = 0.0, pain: float = 0.0) -> Model:
    """A skinless dog, all jaw."""
    m = Model()
    up = 0.27 + attack * 0.08
    m.limb((0, up, -0.22), (0, up + 0.05, 0.1), 0.08, 0.115, "blood")
    for i in range(4):
        z = 0.1 - i * 0.075
        for s in (-1, 1):
            m.limb(
                (0, up + 0.15 - i * 0.012, z), (s * 0.1, up + 0.02, z + 0.01), 0.014, 0.012, "bone"
            )
        m.limb((0, up + 0.14, z), (0, up + 0.2, z - 0.05), 0.02, 0.006, "bone")
    m.limb((0, up, -0.27), (0, up + 0.12, -0.45), 0.03, 0.008, "blood")
    for i, (x, z) in enumerate(((-0.08, 0.12), (0.08, 0.12), (-0.07, -0.2), (0.07, -0.2))):
        swing = math.sin((step + (0.5 if i in (1, 2) else 0)) * math.tau) * 0.11 + attack * (
            0.14 if i < 2 else -0.08
        )
        m.limb((x, up, z), (x * 1.35, up * 0.5, z + swing * 0.4), 0.045, 0.028, "blood")
        m.limb(
            (x * 1.35, up * 0.5, z + swing * 0.4), (x * 1.3, 0.03, z + swing), 0.028, 0.026, "blood"
        )
        m.ball((x * 1.3, 0.025, z + swing + 0.03), (0.032, 0.02, 0.045), "bone")
    head = (0, up + 0.13 + attack * 0.05, 0.27)
    m.limb((0, up + 0.06, 0.1), head, 0.075, 0.07, "blood")
    m.ball(head, (0.085, 0.075, 0.1), "bone")
    gape = 0.045 + attack * 0.07 + pain * 0.03
    m.limb((0, head[1] + 0.01, 0.31), (0, head[1] + 0.005, 0.44), 0.055, 0.035, "bone")
    m.limb((0, head[1] - gape, 0.29), (0, head[1] - gape - 0.03, 0.42), 0.042, 0.028, "bone")
    m.limb((0, head[1] - gape * 0.5, 0.3), (0, head[1] - gape * 0.55, 0.36), 0.03, 0.02, "ember")
    for s in (-1, 1):
        m.ball((s * 0.05, head[1] + 0.035, 0.345), 0.021, "ember")
        m.limb(
            (s * 0.06, head[1] + 0.05, 0.22), (s * 0.1, head[1] + 0.14, 0.17), 0.025, 0.008, "blood"
        )
        for z in (0.37, 0.41, 0.445):
            m.limb(
                (s * 0.03, head[1] - 0.02, z), (s * 0.03, head[1] - 0.055, z), 0.009, 0.003, "bone"
            )
    return m


def shade(step: float = 0.0, attack: float = 0.0, pain: float = 0.0) -> Model:
    """A robe with nobody in it. It floats and throws fire."""
    m = Model()
    bob = math.sin(step * math.tau) * 0.025
    base = 0.24 + bob
    m.limb((0, base + 0.1, -0.02), (0, base + 0.42, 0), 0.17, 0.1, "robe")
    for i in range(7):
        a = i / 7 * math.tau + 0.3
        long = 0.12 + 0.07 * math.sin(i * 2.3 + step * math.tau)
        m.limb(
            (math.cos(a) * 0.12, base + 0.08, math.sin(a) * 0.12),
            (math.cos(a) * 0.15, base - long, math.sin(a) * 0.13 - 0.05),
            0.05,
            0.012,
            "robe",
        )
    m.ball((0, base + 0.42, 0), (0.17, 0.09, 0.1), "robe")
    m.ball((0, base + 0.55, -0.005), (0.12, 0.14, 0.12), "robe")
    m.limb((0, base + 0.66, -0.03), (0, base + 0.72, -0.12), 0.06, 0.02, "robe")
    m.ball((0, base + 0.54, 0.06), (0.085, 0.1, 0.075), "dark")
    add(m, skull_model(jaw=0.08 * attack), 0.22, (0, base + 0.54, 0.09), turn(pitch=-0.3 * pain))
    for s in (-1, 1):
        m.ball((s * 0.027, base + 0.547, 0.145), 0.016, "ember")
        hand = (
            s * (0.27 - 0.13 * attack),
            base + 0.25 + attack * 0.24 - pain * 0.1,
            0.1 + attack * 0.13,
        )
        m.limb(
            (s * 0.15, base + 0.41, 0),
            (s * 0.24, base + 0.3 + attack * 0.06, 0.05),
            0.055,
            0.06,
            "robe",
        )
        m.limb((s * 0.24, base + 0.3 + attack * 0.06, 0.05), hand, 0.06, 0.045, "robe")
        for i in (-1, 0, 1):
            m.limb(
                hand, (hand[0] + i * 0.035, hand[1] + 0.045, hand[2] + 0.05), 0.014, 0.007, "bone"
            )
        if attack:
            m.ball((hand[0], hand[1] + 0.07, hand[2] + 0.06), 0.04 + 0.025 * attack, "ember")
    m.box((0, base + 0.36, 0.1), (0.03, 0.045, 0.012), "gold")
    return m


def furnace(step: float = 0.0, attack: float = 0.0, pain: float = 0.0) -> Model:
    """The keeper of the crypt: an iron giant with a fire in its belly and a cannon for an arm."""
    m = Model()
    legs(m, step, 0.44, 0.15, 0.085, "iron", "iron")
    m.ball((0, 0.52, 0), (0.24, 0.13, 0.19), "iron")
    m.ball((0, 0.74, 0), (0.33, 0.25, 0.25), "iron")
    m.ball((0, 0.7, 0.13), (0.17, 0.15, 0.15), "ember")
    for i in range(-2, 3):
        m.limb((i * 0.062, 0.86, 0.235), (i * 0.066, 0.56, 0.235), 0.018, 0.018, "iron")
    for y in (0.875, 0.545):
        m.limb((-0.17, y, 0.21), (0.17, y, 0.21), 0.026, 0.026, "gold")
    for s in (-1, 1):
        m.ball((s * 0.36, 0.93, -0.01), (0.15, 0.125, 0.15), "iron")
        for i in range(3):
            a = 0.5 + i * 0.5
            m.limb(
                (s * (0.36 + math.cos(a) * 0.1), 0.93 + math.sin(a) * 0.1, 0),
                (s * (0.36 + math.cos(a) * 0.23), 0.93 + math.sin(a) * 0.22, 0),
                0.03,
                0.006,
                "bone",
            )
        m.limb((s * 0.16, 0.95, -0.16), (s * 0.19, 1.13, -0.2), 0.045, 0.05, "iron")
        m.ball((s * 0.19, 1.16, -0.2), 0.035 + 0.02 * attack, "ember")
    # One hand is a hook, and the other arm ends in a cannon.
    m.limb((-0.4, 0.88, 0), (-0.47, 0.66, 0.06), 0.085, 0.07, "leather")
    m.limb((-0.47, 0.66, 0.06), (-0.43, 0.47, 0.17), 0.075, 0.095, "iron")
    for i in (-1, 0, 1):
        m.limb((-0.43 + i * 0.05, 0.43, 0.2), (-0.42 + i * 0.045, 0.32, 0.27), 0.028, 0.01, "bone")
    high = 0.6 + attack * 0.1
    m.limb((0.4, 0.88, 0), (0.46, 0.68, 0.03), 0.085, 0.075, "leather")
    m.pipe((0.46, high + 0.03, -0.03), (0.4, high, 0.36), 0.105, "iron")
    m.pipe((0.41, high, 0.3), (0.4, high, 0.4), 0.125, "gold")
    m.ball((0.4, high, 0.39), (0.08, 0.08, 0.03 + 0.05 * attack), "ember" if attack else "dark")
    add(
        m,
        skull_model(jaw=0.1 * attack + 0.05 * pain),
        0.42,
        (0, 1.07, 0.1),
        turn(pitch=-0.25 * pain),
    )
    for s in (-1, 1):
        m.ball((s * 0.05, 1.083, 0.2), 0.022, "ember")
        m.limb((s * 0.1, 1.15, 0.06), (s * 0.24, 1.24, 0.04), 0.04, 0.03, "iron")
        m.limb((s * 0.24, 1.24, 0.04), (s * 0.27, 1.36, 0.1), 0.03, 0.006, "bone")
    return m


CREATURES = {"husk": husk, "warden": warden, "hound": hound, "shade": shade, "furnace": furnace}
CANVAS = {
    "husk": (84, 92),
    "warden": (84, 96),
    "hound": (112, 72),
    "shade": (84, 96),
    "furnace": (136, 146),
}


def poses(name: str) -> dict[str, Model]:
    make = CREATURES[name]
    found = {f"walk{i}": make(step) for i, step in enumerate(WALK)}
    found |= {"attack0": make(0.0, 0.55), "attack1": make(0.0, 1.0), "pain": make(0.0, 0.0, 1.0)}
    return found


# Weapons, seen from behind ------------------------------------------------------------------


def _hand(m: Model, at: tuple, reach: tuple, sleeve: str = "leather") -> None:
    x, y, z = at
    m.limb(
        (x + reach[0], y + reach[1], z + reach[2]), (x, y - 0.02, z + 0.05), 0.085, 0.055, sleeve
    )
    m.ball((x, y, z), (0.055, 0.05, 0.065), "flesh")
    for i in range(4):
        d = -0.045 + i * 0.03
        m.limb((x - 0.035, y - 0.02, z + d), (x + 0.03, y + 0.035, z + d), 0.017, 0.015, "flesh")


def gun(name: str) -> Model:
    """In its own space: the barrel points along -z, and y is up."""
    m = Model()
    if name == "pistol":
        m.box((0, 0.0, 0.0), (0.045, 0.05, 0.2), "iron", soft=0.012)
        m.pipe((0, 0.02, -0.15), (0, 0.02, -0.42), 0.034, "iron")
        m.pipe((0, 0.02, -0.4), (0, 0.02, -0.45), 0.043, "gold")
        m.pipe((0, 0.0, -0.12), (0, 0.0, 0.05), 0.068, "gold")
        for i in range(6):
            a = i / 6 * math.tau
            m.pipe(
                (math.cos(a) * 0.05, math.sin(a) * 0.05, -0.1),
                (math.cos(a) * 0.05, math.sin(a) * 0.05, 0.06),
                0.014,
                "dark",
            )
        m.box((0, 0.065, -0.4), (0.008, 0.02, 0.02), "gold")
        m.box((0, 0.07, 0.16), (0.022, 0.018, 0.015), "iron")
        m.limb((0, 0.05, 0.2), (0, 0.1, 0.25), 0.016, 0.02, "iron")
        m.limb((0, -0.04, 0.14), (0, -0.2, 0.24), 0.045, 0.05, "leather")
        _hand(m, (0.0, -0.12, 0.2), (0.16, -0.3, 0.35))
    elif name == "shotgun":
        m.box((0, 0, 0.0), (0.062, 0.065, 0.2), "gold", soft=0.018)
        m.box((0, 0.05, 0.0), (0.035, 0.03, 0.16), "moss", soft=0.01)
        for s in (-1, 1):
            m.pipe((s * 0.036, 0.035, -0.1), (s * 0.036, 0.035, -0.72), 0.036, "iron")
            m.pipe((s * 0.036, 0.035, -0.7), (s * 0.036, 0.035, -0.74), 0.044, "gold")
        m.box((0, 0.075, -0.4), (0.012, 0.012, 0.3), "gold")
        m.box((0, 0.105, -0.68), (0.012, 0.028, 0.02), "gold")
        for s in (-1, 1):
            m.box((s * 0.026, 0.1, 0.12), (0.012, 0.028, 0.018), "gold")
        m.box((0, -0.045, -0.38), (0.065, 0.045, 0.13), "leather", soft=0.02)
        for i in range(4):
            m.box((0, -0.045, -0.47 + i * 0.06), (0.07, 0.048, 0.008), "gold")
        m.limb((0, -0.03, 0.18), (0, -0.12, 0.5), 0.055, 0.07, "leather")
        m.box((0, -0.12, 0.5), (0.05, 0.09, 0.03), "gold", soft=0.02)
        _hand(m, (0.0, -0.1, 0.22), (0.2, -0.28, 0.35))
        _hand(m, (-0.03, -0.1, -0.36), (-0.3, -0.3, 0.45))
    elif name == "repeater":
        m.box((0, 0, 0.0), (0.075, 0.075, 0.2), "iron", soft=0.015)
        for i in range(6):
            a = i / 6 * math.tau + 0.26
            x, y = math.cos(a) * 0.052, math.sin(a) * 0.052
            m.pipe((x, y + 0.02, -0.15), (x, y + 0.02, -0.68), 0.021, "iron")
        for z in (-0.22, -0.44, -0.64):
            m.pipe((0, 0.02, z), (0, 0.02, z - 0.045), 0.083, "gold")
        m.box((0.13, -0.02, 0.0), (0.06, 0.09, 0.11), "moss", soft=0.012)
        for i in range(5):
            m.pipe(
                (0.05, 0.08 - i * 0.006, -0.08 + i * 0.045),
                (0.14, 0.075, -0.08 + i * 0.045),
                0.015,
                "gold",
            )
        m.box((0, 0.095, 0.05), (0.018, 0.025, 0.12), "gold", soft=0.01)
        m.limb((0, -0.04, 0.16), (0, -0.16, 0.3), 0.05, 0.05, "leather")
        _hand(m, (0.0, -0.13, 0.24), (0.2, -0.28, 0.35))
        _hand(m, (-0.09, -0.06, -0.1), (-0.32, -0.3, 0.4))
    else:  # the ember cannon
        m.pipe((0, 0, 0.22), (0, 0, -0.42), 0.085, "robe")
        for z in (0.2, 0.0, -0.2, -0.4):
            m.pipe((0, 0, z), (0, 0, z - 0.04), 0.103, "gold")
        for i in range(5):
            a = i / 5 * math.tau + 0.3
            c, s = math.cos(a), math.sin(a)
            m.limb((c * 0.1, s * 0.1, -0.42), (c * 0.15, s * 0.15, -0.58), 0.024, 0.02, "bone")
            m.limb((c * 0.15, s * 0.15, -0.58), (c * 0.08, s * 0.08, -0.74), 0.02, 0.005, "bone")
        m.ball((0, 0, -0.56), 0.085, "ember")
        m.ball((0, 0.09, -0.08), (0.04, 0.04, 0.075), "ember")
        add(m, skull_model(), 0.26, (0, 0.13, 0.13), turn(yaw=-0.2, pitch=-0.35))
        m.limb((0, -0.06, 0.12), (0, -0.2, 0.26), 0.05, 0.05, "leather")
        _hand(m, (0.0, -0.15, 0.2), (0.2, -0.28, 0.35))
        _hand(m, (-0.05, -0.1, -0.26), (-0.32, -0.3, 0.45))
    return m


def held(name: str) -> Model:
    """The gun in the hands of the player, pointing a little toward the middle."""
    tilt = turn(yaw=0.27, pitch=0.13, roll=-0.1)
    at = {
        "pistol": (0.2, -0.29, -0.85),
        "shotgun": (0.27, -0.33, -0.83),
        "repeater": (0.25, -0.33, -0.86),
        "cannon": (0.26, -0.33, -0.86),
    }[name]
    return gun(name).moved(tilt, at)


GUN_CANVAS = (360, 250)
GUN_FOCAL = 330


# Items and furniture ------------------------------------------------------------------------


def item(name: str) -> Model:
    m = Model()
    if name == "health":  # a flask of red
        m.ball((0, 0.1, 0), (0.09, 0.09, 0.09), "blood")
        m.ball((0, 0.11, 0.05), (0.05, 0.05, 0.05), "ember")
        m.pipe((0, 0.17, 0), (0, 0.23, 0), 0.032, "bone")
        m.pipe((0, 0.23, 0), (0, 0.26, 0), 0.04, "leather")
        m.pipe((0, 0.0, 0), (0, 0.03, 0), 0.07, "gold")
    elif name == "armor":
        m.ball((0, 0.17, 0), (0.15, 0.15, 0.09), "iron")
        m.box((0, 0.17, 0.085), (0.014, 0.12, 0.012), "gold")
        m.box((0, 0.2, 0.085), (0.08, 0.014, 0.012), "gold")
        for s in (-1, 1):
            m.ball((s * 0.14, 0.27, 0), (0.07, 0.045, 0.07), "iron")
    elif name == "shells":
        m.box((0, 0.06, 0), (0.12, 0.06, 0.07), "leather", soft=0.01)
        for i in range(5):
            m.pipe(
                (-0.088 + i * 0.044, 0.1, 0.02), (-0.088 + i * 0.044, 0.18, 0.02), 0.019, "blood"
            )
            m.pipe((-0.088 + i * 0.044, 0.18, 0.02), (-0.088 + i * 0.044, 0.2, 0.02), 0.021, "gold")
    elif name == "rounds":
        m.box((0, 0.07, 0), (0.13, 0.07, 0.07), "moss", soft=0.01)
        m.box((0, 0.145, 0), (0.135, 0.012, 0.075), "iron")
        for i in range(4):
            m.pipe((-0.07 + i * 0.045, 0.07, 0.08), (-0.07 + i * 0.045, 0.12, 0.08), 0.014, "gold")
    elif name == "embers":
        m.pipe((0, 0.0, 0), (0, 0.04, 0), 0.08, "iron")
        m.pipe((0, 0.18, 0), (0, 0.21, 0), 0.07, "iron")
        m.ball((0, 0.11, 0), (0.06, 0.075, 0.06), "ember")
        for i in range(3):
            a = i / 3 * math.tau + 0.5
            m.limb(
                (math.cos(a) * 0.07, 0.03, math.sin(a) * 0.07),
                (math.cos(a) * 0.06, 0.18, math.sin(a) * 0.06),
                0.012,
                0.012,
                "gold",
            )
    elif name in {"key_ember", "key_bone"}:
        mat, gem = ("gold", "ember") if name == "key_ember" else ("bone", "soul")
        for i in range(10):
            a, b = i / 10 * math.tau, (i + 1) / 10 * math.tau
            m.limb(
                (math.cos(a) * 0.06, 0.3 + math.sin(a) * 0.06, 0),
                (math.cos(b) * 0.06, 0.3 + math.sin(b) * 0.06, 0),
                0.02,
                0.02,
                mat,
            )
        m.ball((0, 0.3, 0), 0.032, gem)
        m.limb((0, 0.24, 0), (0, 0.06, 0), 0.02, 0.02, mat)
        m.box((0.04, 0.08, 0), (0.04, 0.014, 0.014), mat)
        m.box((0.03, 0.12, 0), (0.03, 0.014, 0.014), mat)
    elif name == "barrel":
        m.pipe((0, 0.0, 0), (0, 0.4, 0), 0.15, "brick")
        for y in (0.03, 0.18, 0.34):
            m.pipe((0, y, 0), (0, y + 0.035, 0), 0.162, "iron")
        add(m, skull_model(), 0.17, (0, 0.27, 0.14))
        m.pipe((0, 0.4, 0), (0, 0.405, 0), 0.12, "ember")
    elif name in {"lamp0", "lamp1"}:
        m.pipe((0, 0.0, 0), (0, 0.03, 0), 0.09, "iron")
        m.limb((0, 0.03, 0), (0, 0.4, 0), 0.022, 0.022, "iron")
        for i in range(3):
            a = i / 3 * math.tau + 0.4
            m.limb(
                (0, 0.4, 0), (math.cos(a) * 0.12, 0.53, math.sin(a) * 0.12), 0.018, 0.012, "iron"
            )
        m.ball((0, 0.47, 0), (0.115, 0.055, 0.115), "gold")
        lean = 0.02 if name == "lamp0" else -0.025
        m.ball((0, 0.55, 0), (0.085, 0.08, 0.08), "ember")
        m.limb((lean * 0.5, 0.58, 0), (lean, 0.72, 0), 0.06, 0.008, "ember")
        m.limb((-0.05, 0.56, 0), (-0.07 + lean, 0.66, 0), 0.035, 0.006, "ember")
    elif name == "tomb":  # a stone coffin with a cracked lid
        m.box((0, 0.13, 0), (0.42, 0.13, 0.17), "mauve", soft=0.015)
        m.box((0, 0.285, 0), (0.46, 0.035, 0.2), "bone", turn(yaw=0.05), soft=0.012)
        for i in range(-2, 3):
            m.box((i * 0.17, 0.13, 0.17), (0.05, 0.08, 0.012), "stone")
        add(m, skull_model(), 0.17, (0, 0.14, 0.18))
    elif name == "column":
        m.box((0, 0.05, 0), (0.2, 0.05, 0.2), "mauve", soft=0.015)
        m.box((0, 0.95, 0), (0.2, 0.05, 0.2), "mauve", soft=0.015)
        m.pipe((0, 0.1, 0), (0, 0.9, 0), 0.13, "bone")
        for i in range(8):
            a = i / 8 * math.tau
            m.limb(
                (math.cos(a) * 0.125, 0.12, math.sin(a) * 0.125),
                (math.cos(a) * 0.125, 0.88, math.sin(a) * 0.125),
                0.027,
                0.027,
                "bone",
            )
        m.pipe((0, 0.48, 0), (0, 0.53, 0), 0.165, "gold")
    elif name in {"gun_shotgun", "gun_repeater", "gun_cannon"}:
        part = gun(name[4:])
        part.parts = [p for p in part.parts if p[-1] != _FLESH and not _is_arm(p)]
        add(m, part, 0.62, (0.03, 0.12, 0), turn(yaw=math.pi / 2 + 0.25, pitch=0.0))
    elif name == "fireball":
        m.ball((0, 0, 0), 0.13, "ember")
    elif name == "bolt":
        m.ball((0, 0, 0), (0.07, 0.07, 0.07), "soul")
    return m


from sculpt import NAMES  # noqa: E402

_FLESH = NAMES.index("flesh")
_LEATHER = NAMES.index("leather")


def _is_arm(part: tuple) -> bool:
    """The sleeves reach far to the side, and grips do not."""
    kind, _, _, c, mat = part
    return kind == "limb" and mat == _LEATHER and c[0] == 0.085


ITEMS = {
    "health": (28, 34), "armor": (48, 40), "shells": (34, 28), "rounds": (36, 24),
    "embers": (26, 30), "key_ember": (24, 46), "key_bone": (24, 46), "barrel": (42, 50),
    "lamp0": (36, 80), "lamp1": (36, 80), "tomb": (106, 52), "column": (50, 100),
    "gun_shotgun": (96, 40), "gun_repeater": (84, 40), "gun_cannon": (84, 44),
    "fireball": (32, 32), "bolt": (20, 20),
}  # fmt: skip


def face(mood: str) -> Model:
    """The hero's face in the status bar: a gravekeeper with a gray beard and one bright eye."""
    m = Model()
    m.ball((0, 0.02, 0), (0.33, 0.38, 0.26), "mauve")
    m.ball((0, -0.2, 0.06), (0.26, 0.24, 0.22), "stone")
    m.ball((0, 0.27, -0.05), (0.36, 0.2, 0.3), "robe")
    m.limb((-0.33, 0.2, 0.13), (0.33, 0.2, 0.13), 0.05, 0.05, "leather")
    m.box((0, 0.21, 0.2), (0.06, 0.05, 0.02), "gold")
    look = {"left": -0.03, "right": 0.03}.get(mood, 0.0)
    for s in (-1, 1):
        m.ball((s * 0.115, 0.03, 0.225), (0.07, 0.035 if mood != "hurt" else 0.018, 0.05), "bone")
        m.ball((s * 0.115 + look, 0.03, 0.262), (0.024, 0.026, 0.02), "ember" if s > 0 else "dark")
        inner, outer = (0.075, 0.1) if mood in {"hurt", "grin"} else (0.09, 0.085)
        m.limb((s * 0.05, inner, 0.27), (s * 0.2, outer, 0.2), 0.026, 0.02, "stone")
    m.ball((0, -0.05, 0.27), (0.045, 0.07, 0.06), "mauve")
    if mood == "hurt":
        m.ball((0, -0.17, 0.26), (0.085, 0.05, 0.04), "dark")
    elif mood == "grin":
        m.box((0, -0.16, 0.27), (0.1, 0.025, 0.02), "bone")
    else:
        m.limb((-0.08, -0.16, 0.265), (0.08, -0.16, 0.265), 0.016, 0.016, "dark")
    if mood == "dead":
        m.limb((-0.2, 0.16, 0.22), (-0.12, -0.2, 0.24), 0.03, 0.03, "blood")
    return m
