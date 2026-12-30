"""Turns small 3D models into inked pixel art.

A model is a list of simple solids. Every pixel walks along a ray until it touches one (sphere
tracing), then gets one of a few colors from the material's ramp. Edges become black lines.
"""

from __future__ import annotations

import math

import numpy as np

INK = (14, 6, 12)


def rgb(code: str) -> tuple[int, int, int]:
    return int(code[1:3], 16), int(code[3:5], 16), int(code[5:7], 16)


def ramp(codes: str) -> np.ndarray:
    return np.array([rgb("#" + c) for c in codes.split()], dtype=np.uint8)


RAMPS = {
    "brick": ramp("230805 411a0f 602310 7d3115 904c1f aa6729 c8903a"),
    "stone": ramp("0c0a0c 191514 24242a 322f34 463f42 5e5650 80746a"),
    "mauve": ramp("120707 362321 583a30 7c4a3f 875f58 99746d b8a098"),
    "bone": ramp("29100e 61372c 8d6559 a88470 c7aa8b e6d2ac faf0d5"),
    "gold": ramp("26140d 523018 8a5418 b98028 cfa13c ead16c fbeeb0"),
    "flesh": ramp("0d070e 23140f 3a1c12 5a2814 7a3c22 8a604c b08468"),
    "iron": ramp("08080a 1a1a1e 2c2c32 46464e 686870 9494a0 d0d0d8"),
    "moss": ramp("0c1208 1c2812 2a3a1a 3e5222 566e2c 789038 a8b858"),
    "leather": ramp("140a08 2c1810 4a2818 6c3c20 8c5428 b07838 d0a058"),
    "blood": ramp("1c0404 380806 5a0e08 7c1a0a 9c2a10 b83c18 d86030"),
    "robe": ramp("0a0610 1a1024 2a1a38 40284e 5a3a68 7c5488 a880a8"),
    "ember": ramp("c03808 e86010 ff8820 ffa830 ffc850 ffe880 fffbd8"),
    "soul": ramp("104858 18788a 28a8b8 50d0d0 90f0e0 c8fff0 ffffff"),
    "dark": ramp("050204 050204 080406 0c0608 100a0c 141014 1c1618"),
}
GLOWS = {"ember", "soul"}
NAMES = list(RAMPS)

Vec = tuple[float, float, float]


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def turn(yaw: float = 0.0, pitch: float = 0.0, roll: float = 0.0) -> np.ndarray:
    cy, sy, cp, sp, cr, sr = (f(a) for a in (yaw, pitch, roll) for f in (math.cos, math.sin))
    y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    x = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    z = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    return y @ x @ z


class Model:
    """Solids in one space: x to the right, y up, z toward the viewer."""

    def __init__(self) -> None:
        self.parts: list[tuple] = []

    def ball(self, at: Vec, size: float | Vec, mat: str, tilt: np.ndarray | None = None) -> None:
        r = np.array([size] * 3 if isinstance(size, (int, float)) else size, float)
        self.parts.append(("ball", np.array(at, float), r, tilt, NAMES.index(mat)))

    def limb(self, a: Vec, b: Vec, ra: float, rb: float, mat: str) -> None:
        self.parts.append(
            ("limb", np.array(a, float), np.array(b, float), (ra, rb), NAMES.index(mat))
        )

    def pipe(self, a: Vec, b: Vec, r: float, mat: str) -> None:
        """A cylinder with flat ends."""
        self.parts.append(("pipe", np.array(a, float), np.array(b, float), r, NAMES.index(mat)))

    def box(
        self, at: Vec, half: Vec, mat: str, tilt: np.ndarray | None = None, soft: float = 0.01
    ) -> None:
        self.parts.append(
            ("box", np.array(at, float), np.array(half, float), (tilt, soft), NAMES.index(mat))
        )

    def moved(self, matrix: np.ndarray, shift: Vec = (0, 0, 0)) -> Model:
        out, s = Model(), np.array(shift, float)
        for kind, a, b, c, m in self.parts:
            a2 = matrix @ a + s
            if kind in ("limb", "pipe"):
                out.parts.append((kind, a2, matrix @ b + s, c, m))
            elif kind == "ball":
                out.parts.append((kind, a2, b, matrix @ c if c is not None else matrix, m))
            else:
                tilt = matrix @ c[0] if c[0] is not None else matrix
                out.parts.append((kind, a2, b, (tilt, c[1]), m))
        return out

    def distances(self, p: np.ndarray) -> np.ndarray:
        rows = []
        for kind, a, b, c, _ in self.parts:
            if kind == "ball":
                q = p - a if c is None else (p - a) @ c
                rows.append((np.linalg.norm(q / b, axis=-1) - 1.0) * b.min())
            elif kind == "limb":
                ba = b - a
                t = np.clip((p - a) @ ba / max(ba @ ba, 1e-9), 0, 1)
                near = np.linalg.norm(p - a - t[..., None] * ba, axis=-1)
                rows.append(near - (c[0] + (c[1] - c[0]) * t))
            elif kind == "pipe":
                ba = b - a
                long = np.linalg.norm(ba)
                along = (p - a) @ (ba / long)
                off = np.linalg.norm(p - a - along[..., None] * (ba / long), axis=-1) - c
                end = np.abs(along - long / 2) - long / 2
                rows.append(
                    np.minimum(np.maximum(off, end), 0)
                    + np.hypot(np.maximum(off, 0), np.maximum(end, 0))
                )
            else:
                q = p - a if c[0] is None else (p - a) @ c[0]
                q = np.abs(q) - (b - c[1])
                rows.append(
                    np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0) - c[1]
                )
        return np.stack(rows)


def noise(h: int, w: int, step: int, seed: int) -> np.ndarray:
    """Smooth random waves that repeat at the edges, 0 to 1."""
    grid = np.random.default_rng(seed).random((max(1, h // step), max(1, w // step)))
    y, x = np.arange(h) / h * grid.shape[0], np.arange(w) / w * grid.shape[1]
    yi, xi = y.astype(int), x.astype(int)
    fy, fx = (y - yi)[:, None], (x - xi)[None]
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    y2, x2 = (yi + 1) % grid.shape[0], (xi + 1) % grid.shape[1]
    top = grid[yi][:, xi] * (1 - fx) + grid[yi][:, x2] * fx
    low = grid[y2][:, xi] * (1 - fx) + grid[y2][:, x2] * fx
    return top * (1 - fy) + low * fy


def render(
    model: Model,
    width: int,
    height: int,
    *,
    scale: float = 96.0,
    middle: tuple[float, float] = (0.0, 0.5),
    focal: float | None = None,
    key: Vec = (0.55, 0.65, 0.6),
    warm: float = 0.0,
    seed: int = 1,
    crease: float = 0.62,
    grime: float = 0.24,
) -> np.ndarray:
    """An RGBA picture. ``scale`` is pixels per unit. ``focal`` turns on perspective."""
    xs = np.arange(width) + 0.5 - width / 2
    ys = height / 2 - np.arange(height) - 0.5
    gx, gy = np.meshgrid(xs, ys)
    if focal:
        way = _unit(np.stack([gx, gy, np.full_like(gx, -focal)], -1)).reshape(-1, 3)
        start = np.zeros_like(way)
        far = 6.0
    else:
        start = np.stack(
            [gx / scale + middle[0], gy / scale + middle[1], np.full_like(gx, 3.0)], -1
        )
        start = start.reshape(-1, 3)
        way = np.tile([0.0, 0.0, -1.0], (len(start), 1))
        far = 6.0
    depth = np.zeros(len(start))
    alive = np.ones(len(start), bool)
    hit = np.zeros(len(start), bool)
    for _ in range(70):
        index = np.flatnonzero(alive)
        if not len(index):
            break
        near = model.distances(start[index] + way[index] * depth[index, None]).min(0)
        depth[index] += near * 0.9
        hit[index[near < 0.0015]] = True
        alive[index[(near < 0.0015) | (depth[index] > far)]] = False
    index = np.flatnonzero(hit)
    spots = start[index] + way[index] * depth[index, None]
    part = model.distances(spots).argmin(0)
    mats = np.array([p[-1] for p in model.parts])
    normal = np.zeros((len(start), 3))
    if len(index):
        step = 0.004
        gradient = np.stack(
            [
                model.distances(spots + np.eye(3)[i] * step).min(0)
                - model.distances(spots - np.eye(3)[i] * step).min(0)
                for i in range(3)
            ],
            -1,
        )
        normal[index] = _unit(gradient)
    lit = np.maximum(normal @ _unit(np.array(key, float)), 0)
    rim = np.maximum(normal @ _unit(np.array([-0.8, 0.25, 0.1])), 0)
    shade = 0.09 + 0.66 * lit + 0.22 * rim + 0.08 * normal[:, 1] + warm
    blotch = noise(height, width, 5, seed).ravel() - 0.5
    fine = np.random.default_rng(seed + 9).random(height * width) - 0.5
    level = np.clip(((shade + blotch * grime + fine * 0.07) * 7).astype(int), 0, 6)
    picture = np.zeros((height * width, 4), np.uint8)
    which = np.full(height * width, -1)
    which[index] = part
    material = np.full(height * width, -1)
    material[index] = mats[part]
    for m, name in enumerate(NAMES):
        chosen = material == m
        if name in GLOWS:
            facing = np.clip((-(normal * way).sum(-1) * 6.5 + blotch * 2).astype(int), 0, 6)
            picture[chosen, :3] = RAMPS[name][facing[chosen]]
        else:
            picture[chosen, :3] = RAMPS[name][level[chosen]]
    picture[index, 3] = 255
    # Ink: outlines, places where the depth jumps, and sharp folds.
    grid = lambda a: a.reshape(height, width, *a.shape[1:])  # noqa: E731
    solid, deep, norm, kind = grid(hit), grid(depth), grid(normal), grid(material)
    ink = np.zeros((height, width), bool)
    jump = 0.05 if focal is None else 0.035
    for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        s2, d2 = np.roll(solid, (dy, dx), (0, 1)), np.roll(deep, (dy, dx), (0, 1))
        if dy:
            s2[0 if dy > 0 else -1] = False
        else:
            s2[:, 0 if dx > 0 else -1] = False
        n2, k2 = np.roll(norm, (dy, dx), (0, 1)), np.roll(kind, (dy, dx), (0, 1))
        ink |= solid & s2 & (deep - d2 > jump)
        if (dy, dx) in ((0, 1), (1, 0)):
            ink |= solid & s2 & ((norm * n2).sum(-1) < crease) & (np.abs(deep - d2) < jump)
            ink |= solid & s2 & (kind != k2)
        ink |= ~solid & s2
    picture = grid(picture)
    picture[ink] = (*INK, 255)
    return picture
