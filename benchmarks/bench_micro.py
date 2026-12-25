"""Micro-benchmarks for the costs that Phase 2.6 hardening touches.

Run: python benchmarks/bench_micro.py [--repeat 15]

Each case reports the median of ``--repeat`` runs, in milliseconds:

  construct     creating 10,000 objects (validation cost)
  assign_x      10,000 ``obj.x = ...`` assignments (property validation cost)
  move          10,000 ``obj.move(1, 0)`` calls
  build         draw-list generation for 10,000 retained objects
  canvas        10,000 ``canvas.circle`` / ``canvas.rectangle`` calls (immediate drawing)
  cpu_tiny      CPU renderer, 10,000 circles of radius 0.5 (sub-pixel particles)
  cpu_small     CPU renderer, 10,000 circles of radius 3
  cpu_big_*     CPU renderer, one circle crossing the screen edge, by radius
"""

from __future__ import annotations

import argparse
import os
import platform
import statistics
import sys
import time
from collections.abc import Callable

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

sys.path.insert(0, os.path.dirname(__file__))
from bench_shapes import BACKGROUND, HEIGHT, WIDTH, make_objects

import play_kit as pk
from play_kit.canvas import Canvas
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.selection import open_offscreen

N = 10_000


def new_draw_list() -> DrawList:
    try:
        return DrawList(viewport=(WIDTH, HEIGHT))
    except TypeError:  # versions before the viewport existed
        return DrawList()


def timed(fn: Callable[[], object], repeat: int) -> float:
    fn()
    samples = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - t0)
    return statistics.median(samples) * 1000


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeat", type=int, default=15)
    args = parser.parse_args()
    repeat = args.repeat

    objects = make_objects(N)
    scene = pk.Scene(*objects)
    draw_list = new_draw_list()
    canvas = Canvas(draw_list, WIDTH, HEIGHT)
    cpu, _ = open_offscreen(WIDTH, HEIGHT, "cpu")

    def construct() -> None:
        for i in range(N):
            pk.Circle(i % WIDTH, 300, 5, fill="orange")

    def assign_x() -> None:
        for obj in objects:
            obj.x = 400.5

    def move() -> None:
        for obj in objects:
            obj.move(1, 0)

    def build() -> None:
        draw_list.reset(BACKGROUND)
        scene._emit(draw_list)

    def immediate() -> None:
        draw_list.reset(BACKGROUND)
        canvas._active = True
        for obj in objects:
            if isinstance(obj, pk.Circle):
                canvas.circle(obj.x, obj.y, obj.radius, fill=obj.fill)
            else:
                canvas.rectangle(
                    obj.x, obj.y, obj.width, obj.height, fill=obj.fill, rotation=obj.rotation
                )
        canvas._active = False

    def cpu_circles(radius: float) -> Callable[[], None]:
        dl = new_draw_list()
        dl.reset(BACKGROUND)
        for i in range(N):
            pk.Circle((i * 7.31) % WIDTH, (i * 3.17) % HEIGHT, radius, fill="white")._emit(dl)
        return lambda: cpu.render(dl)

    def cpu_big(radius: float) -> Callable[[], None]:
        dl = new_draw_list()
        dl.reset(BACKGROUND)
        pk.Circle(WIDTH / 2, HEIGHT / 2 + radius - 100, radius, fill="white")._emit(dl)
        return lambda: cpu.render(dl)

    cases: list[tuple[str, Callable[[], object]]] = [
        ("construct", construct),
        ("assign_x", assign_x),
        ("move", move),
        ("build", build),
        ("canvas", immediate),
        ("cpu_tiny", cpu_circles(0.5)),
        ("cpu_small", cpu_circles(3)),
    ]
    for radius in (1e3, 1e4, 1e5, 1e6):
        cases.append((f"cpu_big_{radius:.0e}", cpu_big(radius)))

    print(f"Python {sys.version.split()[0]} on {platform.platform()}; median of {repeat}\n")
    print("| case | ms |")
    print("|---|--:|")
    for name, fn in cases:
        print(f"| {name} | {timed(fn, repeat):.3f} |", flush=True)
    cpu.close()


if __name__ == "__main__":
    main()
