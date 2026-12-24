# Phase 3 recommendations

Based on [AUDIT_REPORT.md](AUDIT_REPORT.md). Principle: **harden what exists,
then extend the draw list, then add one new drawable type at a time.** Every
step has an exit criterion that can be checked, and every performance change
needs a before/after measurement with the existing benchmarks.

## Keep (decisions the audit confirmed)

- The `DrawList` boundary and its 16-float record. It carries shapes well and
  can carry images, text and particles without a stride change.
- pygame-ce for windows, events and the CPU renderer. It works; its only
  serious problem (H-1) is fixable with detection and documentation.
- OpenGL 3.3 core through moderngl for the GPU renderer. It runs on every
  current desktop target; replacing it (for example with wgpu) is not
  justified until images and the resource model exist.
- No NumPy or native-extension dependency. The measured bottleneck (per-object
  Python dispatch, about 0.3 microseconds per shape) is not yet a problem at
  the documented targets.
- One object model for immediate and retained drawing.

## Step 1: Hardening (before any new feature)

| # | Work | Findings | Exit criterion |
|---|---|---|---|
| 1.1 | Detect upstream `pygame` at import (`pygame.IS_CE`) and raise `BackendError` with repair commands; README install note | H-1 | Manual repro in a clean venv shows the new message |
| 1.2 | Reject non-finite numbers; validate `x`, `y`, `rotation`, `layer`, `visible` on assignment. Measure the update phase before/after (`bench_frame_phases.py`, today 0.27 to 0.31 ms per 10,000 objects) | H-2, M-1 | The 13 corresponding xfail tests pass and lose their markers; update-phase cost reported |
| 1.3 | Process-wide guard: a second window while one is open raises `LifecycleError` | M-2 | Test with two scripted SDL windows (or a fake `Window`) |
| 1.4 | CPU renderer: coverage-scaled single pixel for radius < 1; clipped rasterization for circles far larger than the target | M-7, M-6 | Sub-pixel xfail passes; a huge-circle parity case added; CPU time for radius 1e6 measured before/after |
| 1.5 | Tests: `_translate` / `KEY_MAP` unit tests with synthetic events; opt-in `window` marker for real-window tests (start, close event, fallback, cleanup); resource-release and lifecycle-edge tests; parity table of small focused scenes plus a seeded random scene | H-3, test gaps | `platform/sdl.py` coverage above 80%; window tests run locally |
| 1.6 | Run CI for the first time. On Linux, install Mesa EGL and request moderngl's `egl` backend for windowless contexts (or use `xvfb-run`); fail the Linux job if GPU tests are skipped | R-1 | A CI run where GPU tests actually executed on at least one OS, recorded in BACKEND_COMPATIBILITY.md |
| 1.7 | Small items: live `app.fps`; error classes that subclass both `PlayKitError` and the built-in; initial mouse position; document hook timing; test `canvas.draw` / size | L-1, L-2, L-3, L-4, L-8 | Tests for each |

All of step 1 is additive or rejects only invalid input. Each behavior change
goes in the changelog.

## Step 2: Rendering foundations (still shapes only)

| # | Work | Why now | Exit criterion |
|---|---|---|---|
| 2.1 | `vsync` option (default on) honored by both renderers; `fps` stays a cap | M-3: inconsistent presentation, full-core GPU loop | Windowed pacing p95 within 1 ms of the refresh interval on macOS; CPU usage of an idle GPU app reported |
| 2.2 | Variable target size: HiDPI drawable with logical-pixel coordinates; groundwork for resizable windows | M-5; also required by cameras and render targets | Retina output at 2x verified by screenshot; existing parity unchanged |
| 2.3 | Draw-list **run table** `(first, count, texture_slot, clip, transform, blend)`; renderers draw per run and set GL state per pass | Section 4 of the audit: clipping, cameras, blend modes and textures all need run-level state | One-run frames show no regression in `bench_frame_phases.py` (build, submit, draw calls = 1) |

## Step 3: Images and sprites

Implement [RESOURCE_MANAGEMENT.md](RESOURCE_MANAGEMENT.md): `pk.Image`,
`pk.load_image`, a `Sprite` visual (same `x`, `y`, `rotation`, `opacity`,
`layer` as shapes), `KIND_IMAGE` records, per-renderer texture caches,
lazy upload, weakref-based release.

Exit criteria:

- Image parity tests on both renderers (plain, rotated, translucent, tinted,
  atlas region).
- Lifetime tests: dropped image releases its texture; image survives renderer
  close and restart; loading the same file twice decodes once.
- New measurements: texture upload cost by size; sprites at 100 / 1,000 /
  5,000 / 10,000 with one atlas and with many textures (draw calls per frame
  reported).

## Step 4: Text, camera, particles (in this order)

- **Text** as textured quads from a per-font glyph atlas (depends on step 3).
- **Camera** as a run-level transform, so UI runs stay in screen space;
  positions converted camera-relative in float64 before packing (I-10).
- **Particles** as a retained system object that writes its records in one
  bulk operation, not as thousands of canvas calls (M-4). Measure first with a
  particle benchmark; consider an optional NumPy fast path only if Python
  packing is shown to be the limit.

Audio stays out of Phase 3.

## Performance work: only when triggered by a measurement

The build phase is the GPU frame's bottleneck (81% at 10,000 shapes), but the
frame is 3.9 ms against a 16.7 ms budget. Act only when a realistic Phase 3
benchmark (sprites or particles at their target counts) shows build above half
the frame budget. Options, cheapest first:

1. Flatten the emit path (each class packs its own record, no `add_shape`
   call). Measured ceiling: about 2x (packing alone is 1.3 of 3.1 ms).
2. Cache the layer-sorted order and re-sort only when objects or layers change
   (saves about 0.13 ms and the 156 KiB per-frame list at 10,000 objects).
3. Persistent per-object records repacked only when the object changes (helps
   mostly static scenes, not moving ones).
4. Bulk array systems for particles (step 4).

Benchmarks to add alongside: sprites, texture upload, particles, vsync-locked
pacing, and the full phase suite on Windows and Linux hardware.

## Not recommended for Phase 3

- Replacing pygame-ce or OpenGL (no measured or functional justification).
- A Metal/Vulkan backend (revisit after images, when the resource model is
  proven; wgpu is the most plausible route, see BACKEND_COMPATIBILITY.md).
- Optimizing `Canvas` immediate drawing in place (design particles instead).
- Public extensibility of `Visual._emit` before the run table and resource
  model settle.

## Open questions for the project owner

1. Which platforms must be supported at 0.1 release: macOS, Windows and
   Linux desktops only, or also Raspberry Pi (which would need a GLSL ES
   shader variant to use its GPU)?
2. Is "one window per process" acceptable for 0.x (the simplest fix for M-2)?
3. Should `vsync` default to on (smooth, low CPU) at the cost of `fps` above
   the display rate needing `vsync=False`?
