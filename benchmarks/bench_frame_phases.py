"""Frame-phase benchmark: where does a frame's time actually go?

Run: python benchmarks/bench_frame_phases.py [--frames 200] [--window] [--counts ...]

Phases, timed separately for every frame:

  update   Python moving every object (stand-in for a game's on_update)
  build    draw-list generation: DrawList.reset + Scene._emit
  submit   wall time of renderer.render(draw_list). GPU: CPU-side upload and
           command issue only (OpenGL is asynchronous). CPU: the whole raster.
  execute  offscreen GPU: an OpenGL GL_TIME_ELAPSED timer query around
           render + glFinish. UNRELIABLE on Apple GPUs: the driver defers work
           to the flush, and results are noisy and not monotonic in workload
           (see docs/PERFORMANCE_BASELINE.md). Treat submit + sync as the
           CPU-observed upper bound instead, and the 0-shape row as the fixed
           synchronization overhead. Not measured in windowed runs, because
           reading the query would stall the pipeline every frame.
           CPU: identical to submit (rasterization is synchronous).
  sync     offscreen GPU only: time blocked in glFinish after submit.
  present  --window only: window.present() (buffer swap / framebuffer copy).
  frame    complete frame, wall clock, start of one frame to start of the next
           (includes event polling; offscreen: update+build+submit+sync).

Workload equivalence: both renderers receive byte-identical draw lists; the
benchmark hashes every frame's list and verifies this. Draw calls per frame
are counted on the GPU renderer.

Windowed runs are uncapped by default: no frame limiter and vsync off (--vsync turns
it on). Whether the driver waits inside present is reported, not assumed: look at
the present column.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import os
import platform
import statistics
import sys
import time
import tracemalloc
from collections.abc import Callable
from typing import Any

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

sys.path.insert(0, os.path.dirname(__file__))
from bench_shapes import BACKGROUND, HEIGHT, WIDTH, make_objects

import play_kit as pk
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.selection import open_offscreen, open_window

PHASES = ("update", "build", "submit", "execute", "sync", "present", "frame")


class DrawCallCounter:
    """Wraps the GPU renderer's vertex array to count draw calls."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls = 0

    def render(self, *args: Any, **kwargs: Any) -> None:
        self.calls += 1
        self._inner.render(*args, **kwargs)

    def release(self) -> None:
        self._inner.release()


def pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def run(
    backend: str, count: int, frames: int, windowed: bool, vsync: bool = False, warmup: int = 20
) -> dict[str, Any]:
    if windowed:
        window, renderer, info = open_window(
            WIDTH, HEIGHT, f"bench {backend} {count}", backend, vsync=vsync
        )
    else:
        window = None
        renderer, info = open_offscreen(WIDTH, HEIGHT, backend)

    gpu = info.kind == "gpu"
    query = None
    if gpu and window is None:
        query = renderer._ctx.query(time=True)  # type: ignore[attr-defined]
    counter = None
    if gpu:
        renderer._ensure_capacity(max(count, 1))  # type: ignore[attr-defined]  # no mid-run regrowth
        counter = DrawCallCounter(renderer._vao)  # type: ignore[attr-defined]
        renderer._vao = counter  # type: ignore[attr-defined]

    objects = make_objects(count)
    scene = pk.Scene(*objects)
    try:
        draw_list = DrawList(viewport=(WIDTH, HEIGHT))
    except TypeError:  # versions before the viewport existed
        draw_list = DrawList()
    digest = hashlib.sha256()
    samples: dict[str, list[float]] = {p: [] for p in PHASES}
    now = time.perf_counter

    def frame(record: bool) -> None:
        t0 = now()
        if window is not None:
            window.poll_events()
        for obj in objects:
            obj.x = (obj.x + 1.5) % WIDTH
        t1 = now()
        draw_list.reset(BACKGROUND)
        scene._emit(draw_list)
        t2 = now()
        sync = present = 0.0
        if query is not None:
            with query:
                renderer.render(draw_list)
                t3 = now()
                renderer.finish()  # type: ignore[attr-defined]
                sync = now() - t3
        else:
            renderer.render(draw_list)
            t3 = now()
        if window is not None:
            t4 = now()
            window.present()
            present = now() - t4
        execute = query.elapsed / 1e9 if query is not None else (0.0 if gpu else t3 - t2)
        if record:
            digest.update(draw_list.data)
            samples["update"].append(t1 - t0)
            samples["build"].append(t2 - t1)
            samples["submit"].append(t3 - t2)
            samples["execute"].append(execute)
            samples["sync"].append(sync)
            samples["present"].append(present)

    for _ in range(warmup):
        frame(False)
    if counter is not None:
        counter.calls = 0
    starts = []
    cpu0 = time.process_time()
    wall0 = now()
    for _ in range(frames):
        starts.append(now())
        frame(True)
    starts.append(now())
    cpu_share = (time.process_time() - cpu0) / (now() - wall0)
    samples["frame"] = [b - a for a, b in itertools.pairwise(starts)]

    allocations = measure_allocations(objects, scene, draw_list, renderer)
    renderer.close()
    if window is not None:
        window.close()
    return {
        "info": info,
        "samples": samples,
        "digest": digest.hexdigest()[:16],
        "draw_calls": counter.calls / frames if counter else None,
        "cpu_share": cpu_share,
        "alloc": allocations,
    }


def measure_allocations(
    objects: list[pk.Shape], scene: pk.Scene, draw_list: DrawList, renderer: Any
) -> dict[str, float]:
    """Peak new Python memory (KiB) during each phase of one steady-state frame."""

    def peak(fn: Callable[[], None]) -> float:
        tracemalloc.start()
        base = tracemalloc.get_traced_memory()[0]
        fn()
        result = (tracemalloc.get_traced_memory()[1] - base) / 1024
        tracemalloc.stop()
        return result

    def update() -> None:
        for obj in objects:
            obj.x = (obj.x + 1.5) % WIDTH

    def build() -> None:
        draw_list.reset(BACKGROUND)
        scene._emit(draw_list)

    return {
        "update": peak(update),
        "build": peak(build),
        "submit": peak(lambda: renderer.render(draw_list)),
    }


def ms(values: list[float]) -> str:
    if not any(values):
        return "-"
    return (
        f"{statistics.median(values) * 1000:.3f} / {pct(values, 95) * 1000:.3f} / "
        f"{pct(values, 99) * 1000:.3f}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=200)
    parser.add_argument("--counts", default="0,100,1000,5000,10000")
    parser.add_argument("--backends", default="gpu,cpu")
    parser.add_argument("--window", action="store_true", help="render into a real window")
    parser.add_argument("--vsync", action="store_true", help="with --window: present with vsync")
    args = parser.parse_args()
    counts = [int(c) for c in args.counts.split(",")]
    target = (
        ("real window, vsync on" if args.vsync else "real window, uncapped")
        if args.window
        else "offscreen"
    )

    print(f"Python {sys.version.split()[0]} on {platform.platform()}; {WIDTH}x{HEIGHT} {target}")
    print(f"{args.frames} timed frames after 20 warm-up frames; cells are median / p95 / p99 ms\n")
    shown = [p for p in PHASES if not (p == "sync" and args.window)]
    shown = [p for p in shown if not (p == "present" and not args.window)]
    print("| renderer | shapes | " + " | ".join(shown) + " | draw calls | CPU busy |")
    print("|---|--:|" + "--:|" * len(shown) + "--:|--:|")

    digests: dict[int, set[str]] = {}
    allocations = []
    devices = {}
    for backend in args.backends.split(","):
        for count in counts:
            r = run(backend, count, args.frames, args.window, args.vsync)
            devices[backend] = f"{r['info'].device} ({r['info'].reason})"
            digests.setdefault(count, set()).add(r["digest"])
            s = r["samples"]
            calls = f"{r['draw_calls']:.0f}" if r["draw_calls"] is not None else "n/a"
            cells = " | ".join(ms(s[p]) for p in shown)
            print(f"| {backend} | {count:,} | {cells} | {calls} | {r['cpu_share'] * 100:.0f}% |")
            allocations.append((backend, count, r["alloc"]))

    print("\nPeak new Python memory during one steady-state frame (KiB):\n")
    print("| renderer | shapes | update | build | submit |")
    print("|---|--:|--:|--:|--:|")
    for backend, count, a in allocations:
        cells = " | ".join(f"{a[phase]:.1f}" for phase in ("update", "build", "submit"))
        print(f"| {backend} | {count:,} | {cells} |")

    same = all(len(d) == 1 for d in digests.values())
    print(f"\nIdentical draw lists across renderers for every frame: {same}")
    for backend, device in devices.items():
        print(f"{backend}: {device}")


if __name__ == "__main__":
    main()
