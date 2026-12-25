# Phase 2.6 report: runtime hardening and platform readiness

## Outcome

Every verified high-severity finding from the Phase 2.5 audit is resolved or mitigated, each with
regression tests, and the suite grew from 155 to 1,099 tests, all passing on macOS (Apple
Silicon) under Python 3.10, 3.11, 3.12 and 3.13, and with the lowest declared dependencies, with
the GPU, hardware-GPU and real-window tests *required*, not skipped. **Only macOS on Apple
Silicon is verified.** Windows and Linux are not, and the docs and package metadata now say so.
CI now passes on Linux, Windows and macOS, but on machines without GPU hardware; its first runs
found two real bugs, both fixed (see "First CI runs"). See [PLATFORMS.md](PLATFORMS.md).

One new finding came out of verification and is documented, not fixed: a vsynced GPU window
blocks while the display is asleep (see "Unresolved issues").

## Platform and window requirements

| Requirement | Result |
|---|---|
| Platforms are advertised only after testing | Package classifiers list macOS only; README and PLATFORMS.md carry a status table |
| Detect a second window; PlayKit-specific error | `LifecycleError` with instructions, raised before any SDL or OpenGL call (`ensure_available`) |
| Never expose raw backend exceptions | `pygame.error` becomes `BackendError`; moderngl errors become `BackendError`; closed renderers raise `LifecycleError` |
| Closing cleans up resources | Partial GPU initialization releases what it created; window, context, framebuffer released on every exit path; verified in real windows for normal stop, exceptions, the quit event and the close button; `Ctrl+C` is tested with a scripted window only |
| Extensible to multiple windows | The `Window` protocol has no single-window assumptions; the guard is the only global (ADR-006) |
| VSync on by default, `vsync=False` works, optional frame cap | `pk.create_app(vsync=...)`; `fps` is the cap; `app.display` reports what actually happened |
| Document actual backend limits | CPU renderer cannot guarantee vsync; swap waits for the display; see PLATFORMS.md |

## Issues resolved, with regression tests

| Finding | Fix | Regression tests |
|---|---|---|
| H-1 pygame / pygame-ce conflict | Single import point `_pygame.py` checks `IS_CE` and `pygame.Window`; raises `BackendError` with exact `pip uninstall` / `pip install` commands for upstream pygame, a broken install, an import failure, and a too-old pygame-ce. Detected, not preventable | `tests/test_pygame_check.py` (9, including subprocesses with a fake `pygame` package) |
| H-2 NaN and infinity | Rejected at every public number; the draw list additionally drops or fits non-finite and out-of-range records, so no renderer can crash or silently draw nothing | `tests/test_validation.py` (96), `tests/test_drawlist_fitting.py` (645) |
| H-3 no real-window tests | Real windows, SDL event translation, input state, selection and fallback, lifecycle | `tests/window/test_real_window.py` (46), `tests/test_platform_translate.py` (14), `tests/test_platform_native.py` (18) |
| M-1 unvalidated properties | Validated on assignment and construction, with names in errors | `tests/test_validation.py` |
| M-2 second app crashes the first | Process-wide guard | window tests |
| M-3 pacing and presentation | vsync configuration, swap interval confirmed by the driver, `FrameClock` locks to the display, sleeps precisely, falls back if vsync does not block | `tests/test_timing.py` (16), window vsync tests (including vsync reported off when the driver does not confirm it), pacing cases in `tests/test_renderer_lifecycle.py` |
| M-5 no HiDPI | Both renderers draw at physical resolution, coordinates stay logical | `tests/test_hidpi.py` (38: parity at 1x, 1.5x, 2x, 3x) |
| M-6 huge circles | Clipped polygons above 2048 px radius: 62.7 to 0.13 ms at radius 1e6 | `tests/test_thin_shapes.py` |
| M-7 invisible small circles | CPU evaluates the GPU coverage formula for tiny and thin shapes | `tests/test_thin_shapes.py` |
| R-1 GPU tests never run in CI | Capabilities are markers; `--require` makes skips failures; reports of skipped versus passed; CI summaries and warning annotations | `tests/test_test_infrastructure.py` (12), `tests/test_ci_summary.py` (8) |

M-4 (immediate-mode cost) was reduced from 26.2 to 16.4 ms per 10,000 canvas shapes in
`bench_micro` (27.1 to 19.2 ms per GPU frame in `bench_shapes`) but not removed: canvas drawing is
still about 4x the cost of a retained object. The audit's 14 `xfail` tests were removed when the
issues were fixed (`tests/test_audit_findings.py` no longer exists); run without their markers,
all 14 pass against the current code.

## Test results (macOS 26, Apple M4, 2x display)

| Python | pygame-ce | moderngl | Result |
|---|---|---|---|
| 3.10.20 | 2.5.8 | 5.13.0 | 1,099 passed |
| 3.10.20 | 2.5.2 (lowest declared) | 5.10.0 (lowest declared) | 1,099 passed |
| 3.11.15 | 2.5.9 | 5.13.0 | 1,099 passed |
| 3.12.13 | 2.5.9 | 5.13.0 | 1,099 passed |
| 3.13.16 | 2.5.9 | 5.13.0 | 1,099 passed |

Run with `--require=gpu,window,hardware_gpu`: 1,001 headless, 73 GPU, 2 hardware-GPU and 49
window tests passed, none skipped (some tests carry two markers). Ruff, `ruff format --check` and
`mypy --strict` are clean. The built wheel installs into a clean environment and renders with
both renderers.

Mutation checks (deliberately breaking the code and confirming the suite fails), re-run in the
pre-push review: removing the GPU initialization cleanup, ignoring the window's close event, and
removing the one-window guard all fail the suite (the last by hanging until the window-test
watchdog ends the run and prints the stack of the hung test). Reporting vsync without the driver's
confirmation was *not* caught at first; `test_vsync_is_reported_only_when_the_driver_confirms_it`
was added and now catches it.

## CI

`.github/workflows/ci.yml` has five jobs (22 matrix entries); for their results see "First CI runs".

| Job | Verifies | Does not verify |
|---|---|---|
| quality | ruff, format, mypy | |
| headless | logic and the CPU renderer on 3 OSes x Python 3.10, 3.11, 3.12 and 3.13, with `SDL_VIDEODRIVER=dummy` | GPU, windows |
| gpu-software | the OpenGL path against Mesa llvmpipe, `--require=gpu`, Python 3.10 and 3.13 | real graphics hardware |
| minimum-deps | the whole suite on Linux (Xvfb, llvmpipe) with pygame-ce 2.5.2 and moderngl 5.10.0, `--require=gpu,window` | newer dependencies (the other jobs) |
| integration | real windows on Linux (Xvfb), macOS, Windows, `--require=window` (plus `gpu` on Linux), Python 3.10 and 3.13 | real GPUs; hosted macOS and Windows runners do not promise OpenGL 3.3, so the GPU is reported there, not required |

Every job writes a table of passed, skipped and failed tests per kind to its summary, even when
the tests fail, and a GitHub warning annotation for every kind of test that was skipped entirely,
so a skipped GPU shows on the run page and in pull request checks. Every step runs under
`bash -eo pipefail`, Windows included, and every job has a timeout (10 to 20 minutes) so a buffer
swap blocked on a display cannot hold a runner for six hours.
`.github/workflows/hardware-validation.yml` is a manual workflow for self-hosted GPU machines that
requires everything including `hardware_gpu` and uploads benchmarks (45-minute timeout). The
project must register those runners; hosted runners cannot do this job. Nothing here claims
headless CI verifies the GPU.

## First CI runs

The first runs on GitHub failed, and each failure was fixed before this report was updated. On
commit `f66362a` every job that ran passed: 1,001 headless tests on each of Linux, Windows and
macOS under Python 3.10 to 3.13; the GPU renderer on Mesa llvmpipe (72 passed, 1 macOS-only test
skipped); the lowest declared dependencies on Linux (1,096 passed, 3 skipped); and real windows on
Linux and Windows, and on macOS under Python 3.13. The macOS Python 3.10 real-window job did not
run on `f66362a`: it was cancelled twice, before any step, because no hosted runner picked it up.
It first ran on `20b6a5c`, which only adds the documentation-site workflow, in run
[51789097982](https://github.com/deekshith-poojary98/play-kit/actions/runs/51789097982): all 22
jobs passed, that one with 96 tests passed and 2 skipped.

| Failure | Cause | Fix |
|---|---|---|
| Windows: the test process crashed (access violation) | The runner has no OpenGL 3.3 driver. SDL returned a window with an OpenGL 1.1 context and `moderngl.create_context` crashed on it instead of raising, so `backend="auto"` could not fall back | **Runtime fix.** The context's version is read through SDL before moderngl touches it; below 3.3 the window is refused with `BackendError`, and `auto` falls back to the CPU renderer. Tests: a fake legacy driver for `gpu` and `auto`, and `auto` in a child process on the real driver |
| macOS CI: two huge-circle tests drew nothing | The runner's OpenGL is Apple Software Renderer, whose clipper drops quads that reach far outside the window, even a 74 px circle in a 64x48 window | **Runtime fix.** The vertex shader clamps each quad, along the shape's own axes, to the visible area. Output on the Apple M4 is identical for 10,000 shapes. Test: Apple Software Renderer is opened directly on macOS |
| mypy failed on Linux only | The EGL branch is skipped as unreachable on macOS, so its type error was invisible locally | Typed the call; CI checks Linux, macOS and Windows |
| A GPU test ran without the `gpu` marker | Missing marker | Marked |
| `test_pygame_check` failed on Windows | `PYTHONPATH` was joined with `:` | `os.pathsep` |
| The one-window test failed on Mesa llvmpipe | The first window's legitimate fallback warning was treated as an error | The test checks only the refused second start |
| Tests simulating a failure after a GPU window opened failed on Windows | No GPU window opens there | Marked `gpu` |
| `precise_sleep` lateness on macOS CI (1.0 to 2.2 ms median, limit 1 ms) | Shared machines pause the process; it never woke early | 5 ms limit when `CI` is set; 1 ms elsewhere |
| The capability probe ended the Windows job | Same OpenGL 1.1 crash, in the probe's own moderngl call | Each probe runs in a child process and reports `CRASHED` |

What the hosted runners cannot verify: the GPU renderer on a real graphics card (Windows has no
OpenGL 3.3, Linux and macOS use software rasterizers), vsync pacing, and HiDPI on Windows and
Linux. The two hardware-GPU tests are skipped on every runner, with a warning annotation.

## Benchmarks

Full before and after tables are in [PERFORMANCE_BASELINE.md](PERFORMANCE_BASELINE.md) section 8.

| Case | Before | After |
|---|--:|--:|
| CPU render, 10,000 mixed shapes (offscreen) | 22.2 ms | 22.7 ms |
| GPU frame, 10,000 shapes (offscreen) | 5.09 ms | 6.68 ms |
| Immediate mode, 10,000 shapes, GPU | 27.1 ms | 19.2 ms |
| CPU circle crossing the screen, radius 1e6 | 62.7 ms | 0.13 ms |
| Object construction, 10,000 | 16.7 ms | 10.4 ms |
| Property assignment, 10,000 | 0.09 ms | 0.49 ms |
| `fps=60` frame interval p95, GPU / CPU | 19.7 / 18.6 ms | 17.8 / 16.8 ms |

**Regressions, with justification.** Property assignment (5.4x), `move` (+75%) and draw-list build
(+21%) are slower. This is the cost of rejecting `nan`, infinities and wrong types and of fitting
extreme shapes, which this phase required; the checks are already the cheapest form found. About
0.04 ms per frame per coordinate and 0.07 ms for the build, per 1,000 objects. CPU rendering in a
2x window costs more (10,000 shapes: 26 to 43 ms) because it now fills four times as many pixels;
that is the price of sharp edges on that display and does not affect 1x displays.

## Unresolved issues and documented exceptions

1. **Windows and Linux are unverified.** CI passes on both, but without GPU hardware: the GPU
   renderer has never run on Windows, and on Linux only against a software rasterizer. The Windows
   module lookup in `platform/_sdl_native.py` (`EnumProcessModules`) has run in CI only
   indirectly, through the OpenGL version check. Exception: documented in PLATFORMS.md; no
   support is claimed.
2. **A vsynced GPU window does not advance while the display is asleep or locked.** Found when a
   test hung after a long idle period; `present()` returned immediately after waking the display
   and with `vsync=False`. This is how the driver's swap behaves, and the code cannot interrupt it.
   Mitigated: documented; the two vsync tests run in a child process with a 25 s timeout and fail
   with an explanation; a 60 s watchdog aborts any hung window test with stack traces. Not fixed.
3. **The CPU renderer cannot guarantee vsync**; it reports `False` and emulates a refresh-rate cap.
4. **Physical key and mouse delivery by the OS is untested**; tests post events into SDL.
5. **Dependency lower bounds are tested on macOS with Python 3.10 only** (`pygame-ce>=2.5.2`,
   `moderngl>=5.10`); versions between those and the newest tested (pygame-ce 2.5.8 and 2.5.9, moderngl 5.13) have
   not run. The
   `minimum-deps` CI job repeats the lower bounds on Linux, and passes.
6. **Memory grows 0.2 to 0.5 MiB per GPU window cycle**: the same Python-level retention inside
   `moderngl.create_context` exists before and after this phase; not fixed.
7. **Immediate drawing is still about 4x retained cost per shape.**
8. **Rotated rectangles and circles above 2048 px radius are not antialiased on the CPU renderer.**
9. **One window per process.** Multi-window needs only the guard replaced, but is not built.
10. **High-DPI is verified at 2x on one display**; other scales are covered by headless parity
    tests only.
11. **A mistaken earlier claim was corrected:** the display is 60 Hz (SDL), not 120 Hz; the
    CPU present's 8 ms stall is half a refresh interval, cause unknown (AUDIT_REPORT M-3,
    PERFORMANCE_BASELINE section 3).

## Recommended next steps

1. ~~Push, let the CI run, and fix whatever fails on Windows and Linux.~~ Done: see "First CI
   runs".
2. Register a self-hosted Windows and a Linux machine with a real GPU, run the hardware validation
   workflow, and promote platforms in PLATFORMS.md only with those results.
3. Investigate the per-cycle memory growth with a minimal moderngl reproduction and report upstream
   if confirmed.
4. Decide whether `present()` on a sleeping display should be guarded (a watchdog thread cannot
   interrupt a blocked swap; the alternative is not requesting vsync on a hidden window).
5. Then Phase 3 (text, images, lines and polygons), on the now-validated draw list and platform layer.
