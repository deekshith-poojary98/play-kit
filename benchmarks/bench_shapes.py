"""Shape-rendering benchmark: GPU vs CPU renderer, retained vs immediate drawing.

Run: python benchmarks/bench_shapes.py [--frames 120] [--counts 100,1000,5000,10000]

Renders offscreen at 800x600 so results measure rendering, not display vsync.
The workload: a mix of circles and rectangles (half of the rectangles rotated,
a quarter of all shapes translucent), every shape moving every frame.

Each frame is timed in three phases:
  update  Python code moving every object (what a game's on_update does)
  build   turning objects into the draw list (scene traversal or canvas calls)
  render  the renderer drawing the list; for the GPU this waits until the GPU
          has finished, so GPU time is included rather than hidden
"""

from __future__ import annotations

import argparse
import platform
import random
import statistics
import sys
import time
import tracemalloc

import play_kit as pk
from play_kit.canvas import Canvas
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.selection import open_offscreen

WIDTH, HEIGHT = 800, 600
BACKGROUND = pk.Color.parse("#101820")
PALETTE = ["#ff5733", "#00d4ff", "gold", "#7cfc00", "#ff69b4", "white"]


def make_objects(count: int) -> list[pk.Shape]:
    rng = random.Random(1234)
    objects: list[pk.Shape] = []
    for i in range(count):
        x, y = rng.uniform(0, WIDTH), rng.uniform(0, HEIGHT)
        alpha = 140 if i % 4 == 0 else 255
        fill = pk.Color.parse(rng.choice(PALETTE)).with_alpha(alpha)
        if i % 2:
            objects.append(pk.Circle(x, y, rng.uniform(3, 10), fill=fill))
        else:
            rotation = rng.uniform(0, 90) if i % 4 == 2 else 0.0
            objects.append(
                pk.Rectangle(
                    x, y, rng.uniform(5, 18), rng.uniform(5, 18), fill=fill, rotation=rotation
                )
            )
    return objects


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1)))]


def run(backend: str, count: int, mode: str, frames: int, warmup: int = 10) -> dict[str, float]:
    renderer, info = open_offscreen(WIDTH, HEIGHT, backend)
    finish = getattr(renderer, "finish", lambda: None)
    objects = make_objects(count)
    scene = pk.Scene(*objects)
    try:
        draw_list = DrawList(viewport=(WIDTH, HEIGHT))
    except TypeError:  # versions before the viewport existed
        draw_list = DrawList()
    canvas = Canvas(draw_list, WIDTH, HEIGHT)

    def frame() -> tuple[float, float, float]:
        t0 = time.perf_counter()
        for obj in objects:
            obj.x = (obj.x + 1.5) % WIDTH
        t1 = time.perf_counter()
        draw_list.reset(BACKGROUND)
        if mode == "retained":
            scene._emit(draw_list)
        else:
            canvas._active = True
            for obj in objects:
                if isinstance(obj, pk.Circle):
                    canvas.circle(obj.x, obj.y, obj.radius, fill=obj.fill)
                else:
                    canvas.rectangle(
                        obj.x, obj.y, obj.width, obj.height, fill=obj.fill, rotation=obj.rotation
                    )
            canvas._active = False
        t2 = time.perf_counter()
        renderer.render(draw_list)
        finish()
        t3 = time.perf_counter()
        return t1 - t0, t2 - t1, t3 - t2

    for _ in range(warmup):
        frame()
    updates, builds, renders, totals = [], [], [], []
    cpu_start, wall_start = time.process_time(), time.perf_counter()
    for _ in range(frames):
        u, b, r = frame()
        updates.append(u)
        builds.append(b)
        renders.append(r)
        totals.append(u + b + r)
    cpu_share = (time.process_time() - cpu_start) / (time.perf_counter() - wall_start)

    tracemalloc.start()
    baseline = tracemalloc.get_traced_memory()[0]
    frame()
    peak = tracemalloc.get_traced_memory()[1] - baseline
    tracemalloc.stop()
    renderer.close()

    ms = 1000.0
    return {
        "device": info.device,  # type: ignore[dict-item]
        "update": statistics.median(updates) * ms,
        "build": statistics.median(builds) * ms,
        "render": statistics.median(renders) * ms,
        "p50": statistics.median(totals) * ms,
        "p95": percentile(totals, 95) * ms,
        "p99": percentile(totals, 99) * ms,
        "cpu": cpu_share * 100,
        "frame_kib": peak / 1024,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--counts", default="100,1000,5000,10000")
    parser.add_argument("--backends", default="gpu,cpu")
    parser.add_argument("--modes", default="retained,immediate")
    args = parser.parse_args()
    counts = [int(c) for c in args.counts.split(",")]

    print(f"Python {sys.version.split()[0]} on {platform.platform()}; {WIDTH}x{HEIGHT} offscreen\n")
    print(
        "| renderer | mode | shapes | update ms | build ms | render ms "
        "| frame p50 | p95 | p99 | max fps (p50) | process CPU | per-frame alloc |"
    )
    print("|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|")
    devices = {}
    for backend in args.backends.split(","):
        for mode in args.modes.split(","):
            for count in counts:
                r = run(backend, count, mode, args.frames)
                devices[backend] = r["device"]
                print(
                    f"| {backend} | {mode} | {count:,} | {r['update']:.2f} | {r['build']:.2f} "
                    f"| {r['render']:.2f} | {r['p50']:.2f} | {r['p95']:.2f} | {r['p99']:.2f} "
                    f"| {1000 / r['p50']:.0f} | {r['cpu']:.0f}% | {r['frame_kib']:.0f} KiB |",
                    flush=True,
                )
    print()
    for backend, device in devices.items():
        print(f"{backend}: {device}")


if __name__ == "__main__":
    main()
