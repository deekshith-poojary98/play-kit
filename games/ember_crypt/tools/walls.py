"""Paints walls, doors, floors, and ceilings with numpy."""

from __future__ import annotations

import numpy as np
from sculpt import INK, RAMPS, Model, noise, render

N = 128


def paint(level: np.ndarray, name: str) -> np.ndarray:
    """Levels 0 to 1 as the colors of a ramp."""
    return RAMPS[name][np.clip((level * 7).astype(int), 0, 6)]


def blotches(seed: int, h: int = N, w: int = N) -> np.ndarray:
    """Hard-edged patches, stretched sideways like brush strokes."""
    rough = noise(h, w, 4, seed) * 0.35 + noise(h, w, 16, seed + 1) * 0.65
    wide = noise(h, w, 8, seed + 2)
    wide = np.repeat(wide[:, ::4], 4, axis=1)[:, :w]
    return np.round((rough * 0.7 + wide * 0.3) * 9) / 9 - 0.5


def masonry(
    out: np.ndarray,
    rows: list[int],
    wide: tuple[int, int],
    name: str,
    seed: int,
    *,
    base: float = 0.5,
    spread: float = 0.2,
    top: int = 0,
    line: int = 1,
    bevel: float = 0.16,
) -> None:
    """Courses of stones with black joints, a light upper edge, and a dark lower one."""
    rng = np.random.default_rng(seed)
    marks = blotches(seed + 50)
    y = top
    for high in rows:
        x = -int(rng.integers(0, wide[0])) if wide[0] < N else 0
        first = x
        while x < N + first:
            long = int(rng.integers(wide[0], wide[1] + 1))
            if N + first - x - long < wide[0] * 0.7:
                long = N + first - x
            level = base + rng.uniform(-spread, spread) * 0.5
            yy, xx = np.mgrid[y + line : y + high, x + line : x + long]
            tone = level + marks[yy % N, xx % N] * spread * 2.2
            tone[0] += bevel
            tone[:, 0] += bevel * 0.7
            tone[-1] -= bevel
            tone[:, -1] -= bevel * 0.7
            chip = rng.random()
            if chip < 0.3 and min(tone.shape) > 6:
                tone[: int(rng.integers(2, 4)), : int(rng.integers(3, 8))] -= 0.4
            out[yy % N, xx % N] = paint(tone, name)
            x += long
        y += high


def blank() -> np.ndarray:
    out = np.empty((N, N, 3), np.uint8)
    out[:] = INK
    return out


def brick(seed: int = 1, base: float = 0.56) -> np.ndarray:
    out = blank()
    masonry(out, [8] * 16, (16, 26), "brick", seed, base=base, spread=0.34)
    return out


def brick_broken() -> np.ndarray:
    """Plaster hangs over the bricks in the upper part."""
    out = brick(21)
    edge = 38 + (noise(N, N, 16, 5)[0] * 40).astype(int) // 5 * 5
    marks = blotches(31)
    for x in range(N):
        e = edge[x]
        out[:e, x] = paint(0.55 + marks[:e, x] * 0.7, "mauve")
        out[e : e + 2, x] = INK
        out[max(0, e - 2) : e, x] = RAMPS["mauve"][6]
        if x and edge[x - 1] != e:
            out[min(e, edge[x - 1]) : max(e, edge[x - 1]) + 2, x] = INK
    out[:5] = paint(0.72 + marks[:5] * 0.5, "mauve")
    out[5:7] = INK
    return out


def block() -> np.ndarray:
    """Blue-gray blocks on chipped plaster and an orange foot, as in an old crypt."""
    out = blank()
    masonry(out, [28, 28, 28], (40, 56), "stone", 8, base=0.44, spread=0.22, bevel=0.14)
    out[84:128] = brick(33, 0.5)[84:128]
    marks = blotches(41)
    foot = 98 + (noise(N, N, 12, 8)[3] * 30).astype(int) // 4 * 4
    for x in range(N):
        f = foot[x]
        out[86:f, x] = paint(0.62 + marks[86:f, x] * 0.7, "mauve")
        out[f : f + 2, x] = INK
        if x and foot[x - 1] != f:
            out[min(f, foot[x - 1]) : max(f, foot[x - 1]) + 2, x] = INK
    out[84:86] = INK
    out[86:88] = RAMPS["mauve"][6]
    return out


def slabs() -> np.ndarray:
    out = blank()
    masonry(out, [44, 40, 44], (52, 70), "mauve", 14, base=0.56, spread=0.26, line=2)
    return out


def iron() -> np.ndarray:
    out = blank()
    masonry(out, [64, 64], (64, 64), "iron", 17, base=0.4, spread=0.16, line=2)
    rust = noise(N, N, 8, 77) * 0.6 + noise(N, N, 32, 78) * 0.4
    out[rust > 0.62] = paint(0.45 + blotches(79)[rust > 0.62] * 0.8, "brick")
    for y in (6, 56, 70, 120):
        for x in (6, 56, 70, 120):
            out[y - 2 : y + 3, x - 2 : x + 3] = INK
            out[y - 1 : y + 2, x - 1 : x + 2] = RAMPS["iron"][5]
            out[y + 1, x - 1 : x + 2] = RAMPS["iron"][3]
    for y in range(0, N, 64):
        out[y + 30 : y + 32] = INK
        out[y + 32 : y + 33] = RAMPS["iron"][5]
    return out


def skull_model(mat: str = "bone", jaw: float = 0.0) -> Model:
    m = Model()
    m.ball((0, 0.1, 0), (0.3, 0.3, 0.26), mat)
    m.ball((0, -0.12, 0.05), (0.2, 0.16, 0.18), mat)
    for s in (-1, 1):
        m.ball((s * 0.12, 0.03, 0.19), (0.085, 0.075, 0.08), "dark")
        m.limb((s * 0.04, 0.13, 0.25), (s * 0.24, 0.17, 0.15), 0.03, 0.03, mat)
        m.ball((s * 0.2, -0.08, 0.12), (0.07, 0.05, 0.07), mat)
    m.ball((0, -0.09, 0.22), (0.03, 0.05, 0.05), "dark")
    m.box((0, -0.27 - jaw, 0.06), (0.14, 0.04, 0.12), mat, soft=0.03)
    for i in range(-3, 4):
        m.box((i * 0.036, -0.2, 0.2 - abs(i) * 0.012), (0.013, 0.035, 0.02), mat)
    return m


def door(kind: str) -> np.ndarray:
    """A pale stone arch with a skull in a ring. Locked doors carry colored fire."""
    m = Model()
    m.box((0, 0, -0.3), (0.5, 0.5, 0.05), "mauve")
    for s in (-1, 1):
        m.box((s * 0.42, -0.08, -0.2), (0.06, 0.44, 0.08), "bone", soft=0.03)
        m.box((s * 0.42, 0.12, -0.18), (0.08, 0.03, 0.1), "mauve")
        m.box((s * 0.42, -0.22, -0.18), (0.08, 0.03, 0.1), "mauve")
        for i, low in enumerate((0.08, 0.17, 0.26)):
            m.limb((s * low, -0.12 - i * 0.03, -0.2), (s * low, -0.6, -0.2), 0.03, 0.045, "bone")
    for i in range(13):
        a, b = np.pi * i / 12, np.pi * (i + 1) / 12
        if i < 12:
            m.limb(
                (np.cos(a) * 0.4, 0.14 + np.sin(a) * 0.3, -0.18),
                (np.cos(b) * 0.4, 0.14 + np.sin(b) * 0.3, -0.18),
                0.055,
                0.055,
                "bone",
            )
    for i in range(16):
        a, b = 2 * np.pi * i / 16, 2 * np.pi * (i + 1) / 16
        m.limb(
            (np.cos(a) * 0.25, 0.14 + np.sin(a) * 0.25, -0.17),
            (np.cos(b) * 0.25, 0.14 + np.sin(b) * 0.25, -0.17),
            0.028,
            0.028,
            "mauve",
        )
    m.ball((0, 0.14, -0.27), (0.23, 0.23, 0.06), "dark")
    skull = skull_model().moved(np.eye(3) * 1.0)
    for p in skull.parts:  # a smaller copy
        k, a, b, c, mat = p
        a = a * 0.62 + np.array([0, 0.15, -0.12])
        if k == "limb":
            m.parts.append(
                (k, a, b * 0.62 + np.array([0, 0.15, -0.12]), (c[0] * 0.62, c[1] * 0.62), mat)
            )
        elif k == "ball":
            m.parts.append((k, a, b * 0.62, None, mat))
        else:
            m.parts.append((k, a, b * 0.62, (None, c[1] * 0.62), mat))
    if kind != "plain":
        glow = {"ember": "ember", "bone": "soul", "exit": "soul"}[kind]
        for s in (-1, 1):
            m.ball((s * 0.075, 0.17, 0.0), (0.045, 0.04, 0.05), glow)
            m.ball((s * 0.42, 0.12, -0.08), 0.045, glow)
            m.ball((s * 0.42, -0.22, -0.08), 0.045, glow)
        m.box((0, -0.3, -0.13), (0.07, 0.09, 0.05), "gold" if kind == "ember" else "bone")
        m.ball((0, -0.27, -0.07), (0.022, 0.022, 0.03), "dark")
        m.box((0, -0.32, -0.08), (0.01, 0.035, 0.02), "dark")
    picture = render(m, N, N, scale=N, middle=(0, 0), key=(-0.3, 0.8, 0.6), seed=5)
    return picture[..., :3]


def portal() -> np.ndarray:
    """The way out: a gate of cold fire."""
    out = door("exit")
    yy, xx = np.mgrid[0:N, 0:N]
    inside = (np.abs(xx - 64) < 40) & (yy > 30)
    inside |= (np.hypot((xx - 64) / 40, (yy - 40) / 34) < 1) & (yy <= 40)
    swirl = np.sin(np.hypot(xx - 64, yy - 70) * 0.28 + np.arctan2(yy - 70, xx - 64) * 3)
    level = 0.45 + swirl * 0.22 + blotches(66) * 0.7 - np.hypot(xx - 64, yy - 70) * 0.003
    out[inside] = paint(level, "soul")[inside]
    ring = inside & ~(
        np.roll(inside, 2, 0)
        & np.roll(inside, -2, 0)
        & np.roll(inside, 2, 1)
        & np.roll(inside, -2, 1)
    )
    out[ring] = INK
    return out


def bones() -> np.ndarray:
    """A wall of niches with skulls and stacked bones."""
    out = blank()
    masonry(out, [12, 52, 12, 52], (40, 60), "mauve", 91, base=0.5, spread=0.2)
    skull = render(skull_model(), 34, 36, scale=48, middle=(0, -0.03), seed=3)
    ends = np.random.default_rng(6)
    for top in (14, 78):
        for left in (3, 45, 87):
            out[top : top + 47, left : left + 38] = RAMPS["dark"][1]
            if ends.random() < 0.62:
                part = out[top + 9 : top + 45, left + 2 : left + 36]
                solid = skull[..., 3] > 0
                part[solid] = skull[..., :3][solid]
            else:
                for _ in range(26):
                    x, y = (
                        left + 4 + int(ends.integers(0, 28)),
                        top + 18 + int(ends.integers(0, 24)),
                    )
                    out[y - 1 : y + 5, x - 1 : x + 5] = INK
                    out[y : y + 4, x : x + 4] = RAMPS["bone"][int(ends.integers(2, 5))]
                    out[y + 1 : y + 3, x + 1 : x + 3] = RAMPS["bone"][1]
    return out


def floor_slabs(seed: int, name: str = "mauve") -> np.ndarray:
    out = blank()
    masonry(out, [32, 32, 32, 32], (36, 60), name, seed, base=0.5, spread=0.42, line=1, bevel=0.1)
    rng = np.random.default_rng(seed + 3)
    for _ in range(40):  # brown and gray stains, and small chips
        x, y, w, h = (int(v) for v in rng.integers((0, 0, 2, 1), (N - 14, N - 6, 13, 5)))
        out[y : y + h, x : x + w] = RAMPS[("brick", "stone", "mauve")[int(rng.integers(3))]][
            int(rng.integers(2, 5))
        ]
    grid = blank()
    masonry(grid, [32, 32, 32, 32], (36, 60), name, seed, base=0.5, spread=0.42, line=1, bevel=0.1)
    joints = (grid == INK).all(-1)
    out[joints] = INK
    return out


def ceiling() -> np.ndarray:
    """Coffers: rough plaster between wooden beams, one per cell."""
    out = blank()
    marks = noise(N, N, 2, 4) * 0.5 + noise(N, N, 8, 5) * 0.5
    out[:] = paint(0.44 + (np.round(marks * 8) / 8 - 0.5) * 1.1, "mauve")
    grain = noise(N, N, 2, 12)
    half = N // 2
    for start in (0, half):
        for flip in (False, True):
            view = out.transpose(1, 0, 2) if flip else out
            tone = 0.62 + (np.repeat(grain[:, ::16], 16, axis=1) - 0.5) * 0.5
            beam = paint(tone, "brick")
            view[start : start + 6] = beam[start : start + 6]
            view[start + 58 : start + 64] = beam[start + 58 : start + 64]
            view[start + 6 : start + 8] = INK
            view[start + 56 : start + 58] = INK
            view[start : start + 1] = RAMPS["brick"][1]
    return out


def grate() -> np.ndarray:
    out = blank()
    masonry(out, [64, 64], (64, 64), "iron", 44, base=0.42, spread=0.2, line=1)
    for y in range(8, 128, 16):
        for x in range(8, 128, 16):
            if x % 64 < 56 and y % 64 < 56:
                out[y : y + 8, x : x + 8] = RAMPS["dark"][0]
                out[y : y + 1, x : x + 8] = RAMPS["iron"][1]
    rust = noise(N, N, 8, 99) > 0.68
    solid = ~(out == RAMPS["dark"][0]).all(-1) & ~(out == INK).all(-1)
    out[rust & solid] = paint(0.4 + blotches(98), "brick")[rust & solid]
    return out


WALLS = {
    "brick": brick,
    "broken": brick_broken,
    "block": block,
    "slabs": slabs,
    "iron": iron,
    "bones": bones,
    "door": lambda: door("plain"),
    "door_ember": lambda: door("ember"),
    "door_bone": lambda: door("bone"),
    "portal": portal,
}
FLATS = {
    "stone": lambda: floor_slabs(3),
    "dark": lambda: floor_slabs(7, "stone"),
    "grate": grate,
    "coffer": ceiling,
}
