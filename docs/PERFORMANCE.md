# Performance

Nothing here is a promise about your machine: every number is from
`benchmarks/bench_shapes.py`, run on one machine, and you can reproduce it.

> **Phase 2.5 correction.** The GPU "render ms" column below includes a fixed
> `glFinish` cost of about 0.31 ms, so for small scenes it measures
> synchronization rather than drawing; "small scenes are equal" is an artifact
> of that. The large-scene comparison and the 60 fps capacity figures were
> re-measured per phase, and in a real window, and still hold. See
> [PERFORMANCE_BASELINE.md](PERFORMANCE_BASELINE.md).

## Method

```bash
python benchmarks/bench_shapes.py            # all renderers, modes and sizes
python benchmarks/bench_shapes.py --counts 20000 --backends gpu
```

- 800x600, offscreen, so results measure rendering rather than display refresh.
- Workload: half circles, half rectangles; a quarter of rectangles rotated; a
  quarter of all shapes translucent; every shape moves every frame.
- 10 warm-up frames, then 120 timed frames. Each frame is split into:
  - **update**: Python moving every object (what your `on_update` does)
  - **build**: objects to draw list (scene traversal, or canvas calls)
  - **render**: the renderer drawing the list. For the GPU, the benchmark waits
    for the GPU to finish (`glFinish`), so GPU time is counted, not hidden.
- **process CPU**: CPU time / wall time during timed frames (100% = one core busy).
- **per-frame alloc**: peak new Python memory during one frame (tracemalloc).

## Results

Apple M4 (10-core GPU), macOS 26.7, Python 3.13.16, pygame-ce 2.5.9, moderngl 5.13.
GPU device reported by the driver: `Apple M4 (OpenGL 4.1)`.

**Retained objects** (`app.add`):

| renderer | shapes | update ms | build ms | render ms | frame p50 | p95 | p99 | max fps (p50) | process CPU | per-frame alloc |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| gpu | 100 | 0.00 | 0.03 | 0.28 | 0.31 | 0.77 | 0.83 | 3179 | 26% | 1 KiB |
| gpu | 1,000 | 0.03 | 0.29 | 0.29 | 0.61 | 0.64 | 0.64 | 1638 | 65% | 16 KiB |
| gpu | 5,000 | 0.14 | 1.54 | 0.81 | 2.49 | 2.62 | 2.87 | 401 | 72% | 78 KiB |
| gpu | 10,000 | 0.29 | 3.10 | 1.31 | 4.63 | 5.20 | 6.01 | 216 | 75% | 156 KiB |
| cpu | 100 | 0.00 | 0.03 | 0.34 | 0.37 | 0.38 | 0.38 | 2688 | 100% | 1 KiB |
| cpu | 1,000 | 0.03 | 0.31 | 2.33 | 2.67 | 2.70 | 2.71 | 374 | 100% | 16 KiB |
| cpu | 5,000 | 0.15 | 1.57 | 11.17 | 12.88 | 12.95 | 12.97 | 78 | 100% | 78 KiB |
| cpu | 10,000 | 0.30 | 3.14 | 22.25 | 25.70 | 25.90 | 46.75 | 39 | 99% | 156 KiB |

**Immediate drawing** (`canvas.circle` / `canvas.rectangle` every frame):

| renderer | shapes | build ms | render ms | frame p50 | p95 | max fps (p50) |
|---|--:|--:|--:|--:|--:|--:|
| gpu | 100 | 0.24 | 0.28 | 0.53 | 0.83 | 1897 |
| gpu | 1,000 | 2.55 | 0.68 | 3.26 | 3.41 | 306 |
| gpu | 5,000 | 12.84 | 1.23 | 14.24 | 14.42 | 70 |
| gpu | 10,000 | 25.91 | 1.65 | 27.87 | 28.48 | 36 |
| cpu | 1,000 | 2.58 | 2.33 | 4.95 | 5.00 | 202 |
| cpu | 10,000 | 25.80 | 22.29 | 48.38 | 48.82 | 21 |

## What the numbers say

- **The GPU path is real.** Rendering 10,000 shapes takes 1.3 ms on the GPU and
  22.3 ms on the CPU (17x); at 5,000 it is 0.8 vs 11.2 ms (14x). The CPU
  renderer's cost grows linearly with shape count; the GPU's barely moves.
- **On the GPU path, Python is the bottleneck**, not the GPU: at 10,000 shapes,
  building the draw list (3.1 ms) costs more than rendering it (1.3 ms).
- **At 60 FPS (16.7 ms per frame)** this machine sustains roughly 10,000+
  retained shapes with plenty of headroom on the GPU, about 5,000 on the CPU,
  and about 5,000 immediate-mode shapes on the GPU.
- **Small scenes are equal.** At 100 shapes both renderers take ~0.3 ms.

## Optimizations made, with evidence

| Change | Before | After |
|---|---|---|
| Draw list: `struct.pack_into` into a reusable buffer instead of extending an `array` | 10k-shape build 5.08 ms; 726 KiB allocated per frame | 3.10 ms; 156 KiB (remaining: the scene's sorted list) |
| GPU: all shapes in one instanced draw call (SDF shader) | (designed in) | 10k shapes render in 1.3 ms |
| GPU: one draw call reads up to 16 images (0.2.0; 1280x720 at 2x, rendering only) | 1,000 sprites from 8 images 3.4 ms; from 40 images 3.4 ms | 0.8 ms; 1.4 ms (from one image: 0.7 ms before and after). Filling the screen 8 times from 16 images costs 0.13 ms more |

| CPU: images in the channel order that SDL blends fastest, and opaque ones copied (0.2.0) | 300 moving 32 px sprites at 1600x1200: 9.2 ms a frame headless, 9.0 ms in a window | 1.3 ms; 2.6 ms |

Not done, deliberately: native extensions, NumPy, spatial culling, dirty-region
tracking. None is justified by a measured problem yet.

## Guidelines for Play-Kit users

- Keep objects that persist across frames with `app.add`; it is ~8x cheaper per
  shape than recreating them with `canvas` calls every frame.
- Move things with `speed * frame.dt` so motion is identical at any frame rate.
- Hide objects you'll reuse (`visible = False`) instead of removing and
  re-creating them.
- Put small pictures on one sheet and use `image.region`, or keep to 16 images or fewer
  that take turns. Bake backgrounds that never change into one image.
- Use one `pk.Particles` or `pk.TileMap` instead of hundreds of objects that you move yourself.
- An effect for the whole picture costs as much as the places it reads for each pixel. Keep blurs
  narrow.
- About 150 bodies that move at once are a rough limit for `pk.Physics`. Bodies at rest are almost
  free.
- On the CPU renderer, enlarging pictures smoothly is slow, above all when they turn or change size.
  Use `smooth=False`, or pictures that already have their final size.
- Check `app.backend` when performance surprises you; a CPU fallback is the
  usual cause on machines without a working GPU driver.

## Next measurements (Phase 4)

Sprites (100 to 10,000), particle counts, windowed frame-time percentiles with
vsync, memory over long runs, and the same suite on Windows and Linux GPUs.
