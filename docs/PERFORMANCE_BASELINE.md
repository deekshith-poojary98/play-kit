# Performance baseline (Phase 2.5)

Every number below was measured on **one machine** and is reproducible with the
scripts named. Nothing here has been measured on Windows, Linux, Intel Macs or
discrete GPUs; no claim is made about them.

| | |
|---|---|
| Machine | Apple M4 (10-core GPU), built-in display at 2x pixel density, 60 Hz as reported by SDL, macOS 26.7.3 |
| Software | Python 3.13.16, pygame-ce 2.5.9 (SDL 2.32.10), moderngl 5.13 |
| GPU driver | `Apple M4`, OpenGL 4.1 core (Apple's GL-on-Metal layer) |
| Scripts | `benchmarks/bench_frame_phases.py` (phases), `benchmarks/bench_shapes.py` (retained vs immediate), `benchmarks/audit_window_checks.py` (pacing, lifecycle) |
| Raw output | `benchmarks/results/phases_offscreen.md`, `phases_window.md`, `window_checks.txt` (gitignored; regenerate locally) |

## 1. What is measured, and how

`bench_frame_phases.py` times each phase of every frame separately, 200 timed
frames after 20 warm-up frames, 800x600, at 0 / 100 / 1,000 / 5,000 / 10,000
shapes. Workload: half circles, half rectangles, a quarter of rectangles
rotated, a quarter of all shapes translucent, every shape moved every frame.

| Phase | Meaning |
|---|---|
| update | Python moving every object (stand-in for `on_update`) |
| build | draw-list generation: `DrawList.reset` + `Scene._emit` |
| submit | wall time of `renderer.render(draw_list)`. GPU: upload + command issue only. CPU: the whole rasterization |
| execute | GPU: `GL_TIME_ELAPSED` timer query (offscreen only, **unreliable on Apple**, see 4.1). CPU: equals submit |
| sync | offscreen GPU only: time blocked in `glFinish` after submit |
| present | windowed only: `window.present()` (buffer swap / framebuffer copy) |
| frame | complete frame, start to start (offscreen: update + build + submit + sync; windowed: also event polling and present) |

Integrity checks built into the benchmark:

- **Workload equivalence.** Every frame's draw list is hashed (SHA-256); both
  renderers received byte-identical draw lists for every frame (`True` in both
  runs).
- **Draw calls** are counted by wrapping the GPU renderer's vertex array.
- **Allocations** are measured with `tracemalloc` per phase on one
  steady-state frame.

## 2. Results: offscreen (rendering cost without display refresh)

Cells are median / p95 / p99 in milliseconds.

| renderer | shapes | update | build | submit | execute | sync | frame | draw calls |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| gpu | 0 | 0.000 / 0.000 / 0.000 | 0.000 / 0.000 / 0.001 | 0.001 / 0.002 / 0.004 | - | 0.309 / 0.553 / 1.366 | 0.323 / 0.589 / 1.415 | 0 |
| gpu | 100 | 0.003 / 0.004 / 0.004 | 0.030 / 0.034 / 0.036 | 0.059 / 0.066 / 0.075 | 0.152 / 0.196 / 0.220 | 0.331 / 0.468 / 1.271 | 0.438 / 0.563 / 1.433 | 1 |
| gpu | 1,000 | 0.027 / 0.028 / 0.030 | 0.286 / 0.291 / 0.300 | 0.060 / 0.064 / 0.075 | 0.155 / 0.166 / 0.324 | 0.302 / 0.408 / 0.780 | 0.710 / 0.812 / 1.200 | 1 |
| gpu | 5,000 | 0.135 / 0.138 / 0.140 | 1.456 / 1.516 / 1.536 | 0.075 / 0.097 / 0.104 | 0.146 / 0.715 / 0.841 | 0.694 / 1.144 / 1.288 | 2.487 / 3.002 / 3.089 | 1 |
| gpu | 10,000 | 0.269 / 0.274 / 0.277 | 3.025 / 3.141 / 3.161 | 0.083 / 0.110 / 0.114 | 1.031 / 1.203 / 1.368 | 1.517 / 1.690 / 1.835 | 5.094 / 5.397 / 5.550 | 1 |
| cpu | 0 | 0.000 / 0.000 / 0.000 | 0.000 / 0.000 / 0.000 | 0.104 / 0.106 / 0.109 | = submit | - | 0.105 / 0.106 / 0.109 | n/a |
| cpu | 100 | 0.003 / 0.003 / 0.003 | 0.032 / 0.032 / 0.035 | 0.332 / 0.340 / 0.343 | = submit | - | 0.370 / 0.377 / 0.381 | n/a |
| cpu | 1,000 | 0.029 / 0.030 / 0.031 | 0.317 / 0.321 / 0.326 | 2.338 / 2.351 / 2.359 | = submit | - | 2.706 / 2.721 / 2.728 | n/a |
| cpu | 5,000 | 0.147 / 0.152 / 0.203 | 1.582 / 1.599 / 1.614 | 11.182 / 11.231 / 11.500 | = submit | - | 13.013 / 13.077 / 13.418 | n/a |
| cpu | 10,000 | 0.298 / 0.346 / 0.453 | 3.154 / 3.193 / 3.339 | 22.229 / 22.354 / 22.681 | = submit | - | 25.890 / 26.171 / 26.690 | n/a |

Peak new Python memory in one steady-state frame: update 0.1 KiB; build
1.0 / 15.7 / 78.2 / 156.3 KiB at 100 / 1k / 5k / 10k shapes (the scene's
`sorted()` list, 16 bytes per object); submit 0.5 KiB (GPU) and 1.4 KiB (CPU),
independent of shape count.

## 3. Results: real window, uncapped (`--window`)

| renderer | shapes | update | build | submit | present | frame | process CPU |
|---|--:|--:|--:|--:|--:|--:|--:|
| gpu | 0 | 0.003 / 0.008 / 0.011 | 0.000 / 0.000 / 0.001 | 0.002 / 0.003 / 0.006 | 0.238 / 0.363 / 1.269 | 0.249 / 0.372 / 1.275 | 57% |
| gpu | 100 | 0.006 / 0.011 / 0.016 | 0.031 / 0.042 / 0.047 | 0.012 / 0.017 / 0.030 | 0.171 / 0.351 / 1.273 | 0.225 / 0.407 / 1.322 | 72% |
| gpu | 1,000 | 0.039 / 0.045 / 0.048 | 0.339 / 0.352 / 0.362 | 0.013 / 0.018 / 0.022 | 0.131 / 0.172 / 0.182 | 0.549 / 0.594 / 0.618 | 101% |
| gpu | 5,000 | 0.159 / 0.166 / 0.176 | 1.598 / 1.618 / 1.625 | 0.017 / 0.019 / 0.022 | 0.176 / 0.206 / 0.226 | 2.062 / 2.100 / 2.127 | 99% |
| gpu | 10,000 | 0.313 / 0.326 / 0.335 | 3.162 / 3.191 / 3.209 | 0.021 / 0.027 / 0.030 | 0.199 / 0.227 / 0.239 | 3.910 / 3.955 / 3.965 | 99% |
| cpu | 0 | 0.058 / 0.079 / 0.225 | 0.010 / 0.013 / 0.016 | 0.501 / 0.559 / 0.605 | 7.470 / 8.979 / 9.049 | 8.072 / 9.578 / 9.688 | 32% |
| cpu | 100 | 0.088 / 0.172 / 0.350 | 0.234 / 0.296 / 0.332 | 1.986 / 2.144 / 2.180 | 5.923 / 7.320 / 7.430 | 8.306 / 9.370 / 9.692 | 51% |
| cpu | 1,000 | 0.063 / 0.068 / 0.090 | 0.563 / 0.635 / 0.644 | 4.127 / 4.632 / 4.780 | 3.399 / 4.899 / 4.989 | 8.176 / 9.403 / 9.677 | 67% |
| cpu | 5,000 | 0.153 / 0.178 / 0.272 | 1.595 / 1.622 / 1.659 | 11.190 / 11.281 / 11.693 | 0.207 / 0.252 / 0.295 | 13.263 / 13.430 / 13.865 | 101% |
| cpu | 10,000 | 0.328 / 0.380 / 0.499 | 3.161 / 3.209 / 3.336 | 22.326 / 22.477 / 22.945 | 0.223 / 0.259 / 0.292 | 26.266 / 26.491 / 27.088 | 101% |

The GPU renderer's `present` never waits for the display (10,000 shapes run at
about 256 frames per second with one core fully busy). The CPU renderer's
`present` blocks until the next display refresh whenever a frame finishes early
(frames settle at about 8.1 ms, half of the 60 Hz refresh interval; the cause
was not investigated), and stops blocking
once rendering alone exceeds the refresh interval. See AUDIT_REPORT M-3.

### Frame pacing at the default `fps=60` (200 shapes, 3 s, real window)

| renderer | measured fps | interval median | p95 | p99 | max | process CPU |
|---|--:|--:|--:|--:|--:|--:|
| gpu | 60.4 | 16.62 ms | 19.71 ms | 20.26 ms | 20.83 ms | 14% |
| cpu | 60.4 | 16.61 ms | 18.60 ms | 19.01 ms | 19.12 ms | 45% |

The average rate is exact, but 5% of frames arrive 2 to 3 ms late, because
pacing is done by `time.sleep` and is not aligned to the display's refresh. On a
60 Hz display a 19.7 ms interval is shown for 2 refreshes (33 ms) instead of 1, which
is visible as occasional judder in smooth motion.

## 4. Answers to the audit questions

### 4.1 Do GPU benchmarks measure real GPU execution?

Partly, and now honestly labelled.

- `glFinish` really blocks until the GPU is done, so **submit + sync is a true
  upper bound** on GPU execution as seen from the CPU. It includes a fixed
  synchronization cost: **0.31 ms with zero shapes**.
- `GL_TIME_ELAPSED` timer queries are **not trustworthy on this driver**. With
  the query ended before the flush, 34 of 60 results at 100 shapes were exactly
  zero (Apple's tile-based driver defers the work to the flush). With the flush
  inside the query, results are non-monotonic: 5,000 shapes once measured
  0.752 ms and 10,000 shapes 0.448 ms in the same run. The column is reported
  but must not be quoted as GPU time.
- Consequence for the earlier `docs/PERFORMANCE.md`: its small-scene GPU
  "render" values (about 0.28 ms at 100 to 1,000 shapes) are almost entirely
  `glFinish` overhead, not drawing. The statement "small scenes are equal" is a
  measurement artifact. The large-scene comparison still holds: at 10,000
  shapes the GPU's marginal cost over the empty frame is about
  1.6 - 0.31 = 1.3 ms against 22.2 ms on the CPU (about 17x).

### 4.2 Do GPU timings include synchronization and presentation?

- Offscreen: synchronization yes (sync column), presentation not applicable.
- Windowed: presentation yes (present column). No explicit sync is added,
  which is how a real application runs; GPU work overlaps with the next
  frame's Python work, and any back-pressure appears in `present` or `submit`.
  At 10,000 shapes both stay under 0.25 ms, so the GPU is not the limit on this
  machine.

### 4.3 Are CPU and GPU workloads equivalent?

Yes, verified: byte-identical draw lists for every frame, same resolution, same
object updates. Rasterization output differs within the documented parity
budget (`tests/test_rendering_parity.py`).

### 4.4 Is Python draw-list construction a bottleneck?

On the GPU path, yes: **build is 81% of the windowed GPU frame at 10,000
shapes** (3.16 of 3.91 ms). Breakdown of one 10,000-shape build (3.13 ms):

| part | ms |
|---|--:|
| `sorted(objects, key=layer)` | 0.125 |
| loop + `visible` check alone | 0.108 |
| `_emit` loop (no sort) | 2.858 |
| of which `struct.pack_into` alone with constant arguments | 1.329 |
| of which `math.radians` | 0.199 |

The cost is per-object Python dispatch (`Scene._emit` -> `Circle._emit` ->
`DrawList.add_shape` -> `pack_into`). Flattening the call chain could save at
most about 1.2 ms (the pack itself is a floor of about 1.3 ms with this design),
so the ceiling for local optimization is roughly 2x. Larger gains require a
structural change (persistent per-object records, see
PHASE_3_RECOMMENDATIONS.md). **No change was made**: at the documented target
(60 fps), 10,000 retained shapes already use under 4 ms of a 16.7 ms frame.

The **immediate-mode** path is a real bottleneck: drawing with
`canvas.circle` / `canvas.rectangle` costs 25.9 ms of build time at 10,000
shapes (about 8x retained, from `bench_shapes.py`), because every call builds
and validates a full object. This matters for particles (AUDIT_REPORT M-4).

### 4.5 Unnecessary allocations?

Steady-state frames allocate only the scene's sorted list (16 bytes per
object) and under 1.5 KiB in submit. Draw-list memory is reused. Not a measured
problem; no change made.

### 4.6 Does batching actually reduce draw calls?

Yes, verified: exactly **one** instanced draw call per frame for any non-empty
scene up to 10,000 shapes, zero for an empty scene. Rotation, translucency and
mixed shape kinds do not break the batch. This will no longer hold once
textures exist (one batch per texture or atlas page); see RENDERING
recommendations.

### 4.7 Does buffer reuse cause stale-state or concurrency issues?

No issue found, by inspection and test:

- `DrawList.reset` sets `count = 0`; renderers only read `count` records
  (`data` is sliced to `count * 64` bytes), so stale records past the end are
  never consumed.
- When the draw list grows, a new `bytearray` is allocated instead of resizing
  in place, so memoryviews already handed out stay valid (resizing a bytearray
  with live exports raises `BufferError`).
- The GPU instance buffer is overwritten every frame while the previous frame
  may still be executing. OpenGL's implicit synchronization makes this correct;
  the theoretical cost is a stall inside `write`. Measured submit time stays
  under 0.11 ms (p99) offscreen and 0.03 ms windowed at 10,000 shapes, so no
  stall is observable on this driver. Buffer orphaning or a ring of buffers is
  the standard remedy if one appears elsewhere.
- The scratch surface of the CPU renderer is cleared per shape area before use.

Potential (unverified): a caller holding `draw_list.data` across `reset` sees
the next frame's records. Only internal code holds it today.

## 5. Other measured costs

| Measurement | Result |
|---|---|
| `import play_kit` | 17 ms; neither pygame nor moderngl is loaded until a renderer opens |
| Open + run 2 frames + close a real window | about 100 ms (both renderers) |
| GPU window open/close cycles | RSS grows about 0.38 MiB per cycle after warm-up; raw SDL alone grows 0.31 MiB per cycle (AUDIT_REPORT L-5) |
| CPU window open/close cycles | RSS flat after warm-up |
| CPU circle with huge radius (fully clipped work) | radius 1e5: 5.9 ms; 1e6: 59 ms; 4e6: 239 ms (`aacircle`, cost grows with radius, AUDIT_REPORT M-6) |
| Test suite | 141 passed, 0.60 to 0.61 s, three consecutive runs |

## 6. Capacity statement (this machine only)

At 60 fps (16.7 ms per frame), in a real window: about 10,000+ moving retained
shapes on the GPU renderer (3.9 ms per frame), about 5,000 on the CPU renderer
(13.3 ms per frame), and about 5,000 immediate-mode shapes on the GPU renderer.
These are the figures from `docs/PERFORMANCE.md`, now confirmed with windowed
measurements.

## 7. How to reproduce

```bash
python benchmarks/bench_frame_phases.py              # offscreen
python benchmarks/bench_frame_phases.py --window     # real window, uncapped
python benchmarks/bench_shapes.py                    # retained vs immediate
python benchmarks/audit_window_checks.py             # pacing, fallback, lifecycle
```

Not yet measured anywhere: Windows, Linux, Intel/AMD/NVIDIA GPUs, long-running
memory (hours), Python 3.10-3.12 performance.

## 8. Phase 2.6 comparison (same machine, same scripts)

"Before" is the code at the Phase 2.5 commit; "after" is Phase 2.6. Raw tables:
`benchmarks/results/before/` and `benchmarks/results/after/` (gitignored;
regenerate with the scripts in section 7 and `benchmarks/bench_micro.py`).
Medians; offscreen unless stated. The display is 60 Hz, 2x pixel density.

### 8.1 Costs of validation and fitting (retained mode)

| Case (10,000 objects) | Before | After | Change |
|---|--:|--:|--:|
| construct | 16.66 ms | 10.36 ms | 38% faster |
| assign `obj.x = v` | 0.090 ms | 0.488 ms | 5.4x slower |
| `obj.move(1, 0)` | 0.711 ms | 1.246 ms | 75% slower |
| draw-list build | 3.248 ms | 3.927 ms | 21% slower |
| immediate `canvas.circle` / `rectangle` | 26.20 ms | 16.35 ms | 38% faster |

**Justification of the slower rows.** A plain attribute write is about 9 ns. A
property that rejects `nan`, infinities and wrong types costs about 49 ns, which
is what Phase 2.6 requires (audit findings H-2 and M-1). The check is already
the cheapest form (two exact-type tests and one subtraction for a `float`).
Draw-list build pays about 0.07 microseconds per shape to detect values float32
cannot represent. For a game with 1,000 moving objects that is about 0.04 ms per
frame for each coordinate assigned, and 0.07 ms for the build. These are the only regressions; there is no
cheaper way to keep them without dropping the validation.

### 8.2 Frame phases, 800x600 offscreen (median ms)

| renderer | shapes | update | build | submit | frame |
|---|--:|--:|--:|--:|--:|
| gpu | 1,000 | 0.027 to 0.090 | 0.286 to 0.364 | 0.055 to 0.065 | 0.705 to 0.854 |
| gpu | 10,000 | 0.269 to 0.909 | 3.060 to 3.885 | 0.075 to 0.086 | 5.090 to 6.679 |
| cpu | 1,000 | 0.030 to 0.098 | 0.318 to 0.401 | 2.327 to 2.392 | 2.699 to 2.912 |
| cpu | 10,000 | 0.307 to 1.003 | 3.176 to 4.003 | 22.228 to 22.661 | 25.926 to 27.872 |

The CPU renderer's own cost is within 2% of before (`submit`), even though it now
draws thin and tiny shapes the old one skipped. It was 17% slower in the first
measurement and was brought back by profiling: unnecessary colour conversions,
bounds trigonometry for unrotated boxes, and clipping polygons that were already
inside the target. Pixels were verified identical before and after that
optimization.

### 8.3 Immediate mode (`bench_shapes.py --modes immediate`, frame p50)

| renderer | shapes | Before | After |
|---|--:|--:|--:|
| gpu | 10,000 | 27.07 ms | 19.21 ms |
| cpu | 10,000 | 47.57 ms | 40.19 ms |

Canvas drawing is about 4x the cost of retained objects per shape (was 8x).

### 8.4 Cases that were wrong or pathological before

| Case | Before | After |
|---|--:|--:|
| 10,000 circles of radius 0.5, CPU | 6.7 ms, **invisible** | 9.5 ms, drawn |
| one circle crossing the screen, radius 1e4 / 1e5 / 1e6, CPU | 0.79 / 6.4 / 62.7 ms | 0.13 / 0.13 / 0.13 ms |

### 8.5 Real window, uncapped (`--window`, vsync off)

| renderer | shapes | frame, before | frame, after |
|---|--:|--:|--:|
| gpu | 10,000 | 3.91 ms | 5.43 ms |
| cpu | 1,000 | 8.18 ms | 8.16 ms |
| cpu | 10,000 | 26.27 ms | 43.40 ms |

GPU: the validation costs above. CPU at 10,000 shapes: the window is now a 2x
HiDPI window, so the CPU renderer fills 1600x1200 physical pixels instead of
800x600 (four times the pixels) and the frame costs 1.65x; at 1,000 shapes it is
unchanged because the frame is dominated by the display present. This is the price
of sharp edges on a high-density display, not an inefficiency, and it is paid only
on such displays. The GPU renderer is barely affected.

### 8.6 Pacing at `fps=60` (200 shapes, 3 s, real window, vsync on)

| renderer | p95 before | p95 after | max before | max after |
|---|--:|--:|--:|--:|
| gpu | 19.71 ms | 17.76 ms | 20.83 ms | 19.48 ms |
| cpu | 18.60 ms | 16.75 ms | 19.12 ms | 18.02 ms |

With vsync on, the GPU renderer's frame interval median is 16.67 ms (60 fps) both
with `fps=60` and with `fps=None`; with `vsync=False` and `fps=None` it runs at
0.33 ms per frame. The CPU renderer with `vsync=False` and `fps=None` runs at
about 8.4 ms per frame, because the macOS software present blocks.

### 8.7 Memory across open/close cycles

GPU: 0.2 to 0.45 MiB per cycle after warm-up now, against 0.2 to 2.0 MiB before,
depending on window size; both are noisy. The Python-level retention inside
`moderngl.create_context` (about 1.5 MiB per 60 cycles) is identical before and
after. Not newly introduced, and not fixed (see AUDIT_REPORT L-5).
