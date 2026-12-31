"""Sprite-rendering benchmark: GPU vs CPU, one atlas, offscreen 800x600.

Run: python benchmarks/bench_sprites.py [--frames 120]

Measures the section 6.3 sprite gates and, separately, animated scaling, where a
changing size misses the CPU transform cache and resamples every frame. The
animated-scale numbers are measurements, not a resolved performance claim.
"""

from __future__ import annotations

import argparse
import platform
import statistics
import sys
import time

import play_kit as pk
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.selection import open_offscreen

WIDTH, HEIGHT = 800, 600
BACKGROUND = pk.Color.parse("#101820")


def atlas() -> pk.Image:
    pixels = bytes((40, 160, 255, 255)) * (32 * 32)
    return pk.Image.from_bytes(pixels, 32, 32, premultiplied=True)


def sprites(count: int, image: pk.Image) -> list[pk.Sprite]:
    cols = 50
    return [
        pk.Sprite(image, 12 + (i % cols) * 15, 12 + (i // cols) * 14, width=12, height=12)
        for i in range(count)
    ]


def measure(
    backend: str, objects: list[pk.Visual], frames: int, scale_each_frame: bool
) -> dict[str, float]:
    renderer, info = open_offscreen(WIDTH, HEIGHT, backend)
    finish = getattr(renderer, "finish", lambda: None)
    scene = pk.Scene(*objects)
    draw_list = DrawList(viewport=(WIDTH, HEIGHT))
    draws = {"n": 0}
    original = getattr(renderer, "_draw_run", None)
    vao = getattr(renderer, "_vao", None)
    if original is not None:

        def counted(name: str, first: int, end: int) -> None:
            draws["n"] += 1
            original(name, first, end)

        renderer._draw_run = counted  # type: ignore[method-assign]
    if vao is not None:
        render = vao.render

        def counted_vao(*args: object, **kwargs: object) -> object:
            draws["n"] += 1
            return render(*args, **kwargs)

        vao.render = counted_vao

    def frame(step: int) -> float:
        if scale_each_frame:
            scale = 1.0 + (step % 5) * 0.25
            for obj in objects:
                if isinstance(obj, pk.Sprite):
                    obj.scale = scale
        start = time.perf_counter()
        draw_list.reset(BACKGROUND)
        scene._emit(draw_list)
        renderer.render(draw_list)
        finish()
        return time.perf_counter() - start

    for step in range(10):
        frame(step)
    draws["n"] = 0
    samples = [frame(step) for step in range(frames)]
    per_frame_draws = draws["n"] / frames if frames else 0
    renderer.close()
    p50 = statistics.median(samples) * 1000
    return {"device": info.device, "p50": p50, "draws": per_frame_draws}  # type: ignore[dict-item]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=60)
    args = parser.parse_args()
    image = atlas()
    print(f"Python {sys.version.split()[0]} on {platform.platform()}; {WIDTH}x{HEIGHT} offscreen\n")
    print("| case | renderer | sprites | frame p50 ms | draw calls |")
    print("|---|---|--:|--:|--:|")
    rows = [
        ("10k static atlas", "gpu", sprites(10_000, image), False),
        ("2k static atlas", "cpu", sprites(2_000, image), False),
        ("2k animated scale", "cpu", sprites(2_000, image), True),
        ("10k animated scale", "gpu", sprites(10_000, image), True),
    ]
    several = [atlas() for _ in range(8)]
    swapped = sprites(10_000, image)
    for i, sprite in enumerate(swapped):
        assert isinstance(sprite, pk.Sprite)
        sprite.image = several[i % len(several)]
    rows.append(("10k from 8 images", "gpu", swapped, False))
    mixed: list[pk.Visual] = []
    for sprite in sprites(5_000, image):
        mixed.append(sprite)
        mixed.append(pk.Circle(sprite.x, sprite.y, 3, fill="white"))
    rows.append(("10k alternating", "gpu", mixed, False))
    for name, backend, objects, animated in rows:
        result = measure(backend, objects, args.frames, animated)
        print(
            f"| {name} | {backend} | {len(objects):,} | {result['p50']:.2f} | "
            f"{result['draws']:.1f} |"
        )
        print(f"{backend}: {result['device']}")


if __name__ == "__main__":
    main()
