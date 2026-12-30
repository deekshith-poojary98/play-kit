"""Builds every picture of the game and packs them into ``assets``.

    python games/ember_crypt/tools/build_art.py

Needs numpy and Pillow. The game itself does not: it only loads the finished files.
"""

from __future__ import annotations

import json
import math
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from figures import (
    CANVAS,
    GUN_CANVAS,
    GUN_FOCAL,
    ITEMS,
    face,
    fallen,
    held,
    item,
    poses,
)  # fmt: skip
from PIL import Image
from sculpt import INK, RAMPS, noise, render, turn
from walls import FLATS, WALLS

ASSETS = Path(__file__).parents[1] / "assets"
WIDTH = 2048
BOOST = 1.6  # as in light.py
ANGLES = (0, 45, 90, 135, 180)
WEAPONS = ("pistol", "shotgun", "repeater", "cannon")
MOODS = ("calm", "left", "right", "hurt", "grin", "dead")


def jobs() -> list[tuple]:
    found: list[tuple] = [("wall", name) for name in WALLS]
    for name in CANVAS:
        for pose in poses(name):
            found += [("creature", name, pose, angle) for angle in ANGLES]
        found += [("fall", name, i) for i in range(4)]
    found += [("item", name) for name in ITEMS]
    found += [("gun", name, lit) for name in WEAPONS for lit in (0, 1)]
    found += [("face", mood) for mood in MOODS]
    return found


def make(job: tuple) -> tuple[str, np.ndarray]:
    kind, name, *rest = job
    if kind == "wall":
        rgb = np.clip(WALLS[name]() * BOOST, 0, 255).astype(np.uint8)
        return f"wall_{name}", np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)])
    if kind == "creature":
        w, h = CANVAS[name]
        model = poses(name)[rest[0]].moved(turn(yaw=math.radians(rest[1])))
        grime = 0.5 if name == "husk" else 0.3
        picture = render(model, w, h, middle=(0, h / 192 - 0.02), grime=grime)
        return f"{name}_{rest[0]}_{rest[1]}", picture
    if kind == "fall":
        w, h = CANVAS[name]
        w = int(w * 1.15) + (h - 92 if h > 100 else 20)
        part = (0.3, 0.62, 0.9, 1.0)[rest[0]]
        model = fallen(poses(name)["pain"], part)
        return f"{name}_fall{rest[0]}", render(model, w, h, middle=(0, h / 192 - 0.02), grime=0.45)
    if kind == "item":
        w, h = ITEMS[name]
        flies = name in {"fireball", "bolt"}
        return f"item_{name}", render(item(name), w, h, middle=(0, 0 if flies else h / 192 - 0.015))
    if kind == "gun":
        lit = 0.3 * rest[0]
        w, h = GUN_CANVAS
        return f"gun_{name}{'_lit' if rest[0] else ''}", render(
            held(name), w, h, focal=GUN_FOCAL, warm=lit
        )
    return f"face_{name}", render(face(name), 40, 40, scale=48, middle=(0, 0.03))


# Flat effects -------------------------------------------------------------------------------


def ink_around(picture: np.ndarray) -> np.ndarray:
    solid = picture[..., 3] > 0
    padded = np.pad(solid, 1)
    near = padded[2:, 1:-1] | padded[:-2, 1:-1] | padded[1:-1, 2:] | padded[1:-1, :-2]
    picture[near & ~solid] = (*INK, 255)
    return picture


def star(size: int, points: int, seed: int) -> np.ndarray:
    """A muzzle flash: a ragged pale star."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size] + 0.5 - size / 2
    angle, away = np.arctan2(yy, xx), np.hypot(yy, xx) / (size / 2)
    turns = (angle / math.tau * points + 0.13 * seed) % points
    index = turns.astype(int)
    tips = rng.uniform(0.55, 0.97, points)[index]
    edge = 0.34 + (tips - 0.34) * np.abs((turns - index) * 2 - 1) ** 1.7
    out = np.zeros((size, size, 4), np.uint8)
    for share, color in ((1.0, 4), (0.86, 5), (0.68, 6)):
        out[away < edge * share] = (*RAMPS["gold"][color], 255)
    return ink_around(out)


def blast(frame: int, size: int = 96) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size] + 0.5 - size / 2
    away = np.hypot(yy, xx) / (size / 2)
    rough = noise(size, size, 8, 30 + frame) * 0.6 + noise(size, size, 16, 40 + frame) * 0.4
    reach = (0.45, 0.75, 0.92, 0.96, 0.98)[frame]
    heat = 1.25 - away / reach + (rough - 0.5) * 0.9
    out = np.zeros((size, size, 4), np.uint8)
    levels = np.clip((heat * 6).astype(int), 0, 6)
    fire = heat > 0.22
    ramp = RAMPS["ember"] if frame < 3 else RAMPS["blood"] if frame == 3 else RAMPS["stone"]
    out[fire, :3] = ramp[levels[fire]]
    out[fire, 3] = 255
    if frame > 1:
        out[(rough < 0.32 + 0.1 * (frame - 1)) | (away < (frame - 2) * 0.25)] = 0
    return ink_around(out)


def splat(seed: int, size: int = 56) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = np.zeros((size, size, 4), np.uint8)
    yy, xx = np.mgrid[0:size, 0:size] + 0.5
    for _ in range(95):
        angle, out_by = rng.uniform(0, math.tau), abs(rng.normal(0, size * 0.2))
        x, y = size / 2 + math.cos(angle) * out_by, size / 2 + math.sin(angle) * out_by * 0.9
        r = max(0.7, 4.6 - out_by * 0.2) * rng.uniform(0.5, 1.2)
        out[np.hypot(xx - x, yy - y) < r] = (*RAMPS["blood"][int(rng.integers(2, 5))], 235)
    for _ in range(6):  # runs down the wall
        x, top = int(rng.integers(size * 0.3, size * 0.7)), int(size * rng.uniform(0.45, 0.6))
        out[top : top + int(rng.integers(6, size * 0.36)), x : x + 2] = (*RAMPS["blood"][2], 235)
    return out


def hole() -> np.ndarray:
    out = np.zeros((9, 9, 4), np.uint8)
    yy, xx = np.mgrid[0:9, 0:9] - 4
    out[np.hypot(yy, xx) < 4] = (*RAMPS["stone"][5], 255)
    out[np.hypot(yy, xx) < 3] = (*INK, 255)
    return out


def casing(name: str) -> np.ndarray:
    out = np.zeros((9, 26, 4), np.uint8)
    out[1:8, 1:19] = (*RAMPS["blood" if name == "shell" else "gold"][4], 255)
    out[2:3, 1:19] = (*RAMPS["gold"][6], 255)
    out[5:8, 1:19] = (*RAMPS["blood" if name == "shell" else "gold"][2], 255)
    out[1:8, 1:5] = (*RAMPS["gold"][5], 255)
    if name != "shell":
        out[2:7, 19:25] = (*RAMPS["gold"][5], 255)
        out[5:7, 19:25] = (*RAMPS["gold"][3], 255)
    return ink_around(out)


def glow(size: int = 128) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size] + 0.5 - size / 2
    out = np.full((size, size, 4), 255, np.uint8)
    out[..., 3] = (np.clip(1 - np.hypot(yy, xx) / (size / 2), 0, 1) ** 2 * 255).astype(np.uint8)
    return out


def effects() -> dict[str, np.ndarray]:
    found = {f"star{i}": star(130, 7 + i, i + 3) for i in range(3)}
    found |= {f"blast{i}": blast(i) for i in range(5)}
    found |= {f"splat{i}": splat(i + 5) for i in range(4)}
    found |= {"hole": hole(), "shell": casing("shell"), "round": casing("round"), "glow": glow()}
    found["white"] = np.full((4, 4, 4), 255, np.uint8)
    return found


def pack(pictures: dict[str, np.ndarray]) -> None:
    """Trims empty edges and places every picture in rows. The trim is kept in the index."""
    index: dict[str, list[int]] = {}
    placed = []
    x = y = shelf = 0
    trimmed = {}
    for name, picture in pictures.items():
        solid = picture[..., 3] > 0
        rows, cols = np.flatnonzero(solid.any(1)), np.flatnonzero(solid.any(0))
        top, low, left, right = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
        trimmed[name] = picture[top:low, left:right], left, top, picture.shape
    for name, (part, left, top, whole) in sorted(trimmed.items(), key=lambda i: -i[1][0].shape[0]):
        h, w = part.shape[:2]
        if x + w > WIDTH:
            x, y, shelf = 0, y + shelf + 1, 0
        placed.append((part, x, y))
        index[name] = [int(v) for v in (x, y, w, h, left, top, whole[1], whole[0])]
        x += w + 1
        shelf = max(shelf, h)
    page = np.zeros((y + shelf, WIDTH, 4), np.uint8)
    for part, px, py in placed:
        page[py : py + part.shape[0], px : px + part.shape[1]] = part
    Image.fromarray(page).save(ASSETS / "atlas.png", optimize=True)
    (ASSETS / "atlas.json").write_text(json.dumps(index, separators=(",", ":")) + "\n")
    print(f"{len(index)} pictures on {page.shape[1]} by {page.shape[0]}")


def flats() -> None:
    """Floors and ceilings as color numbers with a palette, since the game mixes light into them."""
    colors: dict[tuple[int, ...], int] = {}
    pages = []
    for paint in FLATS.values():
        rgb = paint().reshape(-1, 3)
        pages.append(bytes(colors.setdefault(tuple(int(c) for c in p), len(colors)) for p in rgb))
    data = {"names": list(FLATS), "size": 128, "palette": [list(c) for c in colors]}
    (ASSETS / "flats.json").write_text(json.dumps(data, separators=(",", ":")) + "\n")
    (ASSETS / "flats.bin").write_bytes(zlib.compress(b"".join(pages), 9))
    print(f"{len(FLATS)} flats, {len(colors)} colors")


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    with ProcessPoolExecutor(6) as pool:
        pictures = dict(pool.map(make, jobs(), chunksize=4))
    pack(pictures | effects())
    flats()


if __name__ == "__main__":
    main()
