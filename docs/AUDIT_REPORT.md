# Phase 2.5 audit report: architecture, performance and compatibility

Scope: the Play-Kit 0.1.0.dev0 vertical slice (shapes, scenes, canvas, input,
two renderers, headless testing). Auditor stance: assume nothing works until
shown; passing tests prove only what they test.

Companion documents: [PERFORMANCE_BASELINE.md](PERFORMANCE_BASELINE.md),
[BACKEND_COMPATIBILITY.md](BACKEND_COMPATIBILITY.md),
[RESOURCE_MANAGEMENT.md](RESOURCE_MANAGEMENT.md),
[PHASE_3_RECOMMENDATIONS.md](PHASE_3_RECOMMENDATIONS.md).

## How findings were established

- **Verified** means reproduced on real hardware during this audit
  (Apple M4, macOS 26.7.3, Python 3.13.16 and 3.10, pygame-ce 2.5.9,
  moderngl 5.13), with the script or test named in the finding.
- **Potential risk** means plausible from code, documentation or platform
  knowledge, but not reproduced. These are listed separately (section 3) and
  must not be quoted as facts.
- The CI workflow has **never run**. Nothing below relies on it.

Evidence produced by the audit:

| Artifact | Purpose |
|---|---|
| `benchmarks/bench_frame_phases.py` | per-phase frame timing (update, build, submit, execute, sync, present, frame), draw-call counting, workload hashing, allocations |
| `benchmarks/audit_window_checks.py` | real-window pacing, forced GPU failure, OS close event, exception cleanup, repeated start/stop, concurrent apps |
| `tests/test_audit_findings.py` | 14 `xfail(strict=True)` tests that encode the intended behavior for H-2, M-1 and M-7; they turn the suite red when the defect is fixed (removed in Phase 2.6 with the fixes; the behavior is covered by `tests/test_validation.py` and `tests/test_thin_shapes.py`) |
| branch coverage run (coverage.py, not added as a dependency) | 89% overall; per-module figures in section 6 |
| an isolated virtual environment | pygame / pygame-ce conflict (H-1) |

No library code was changed by the audit.

Severity scale: **Critical** (data loss, security, or the framework unusable
for most users), **High** (breaks a core principle or a common beginner path),
**Medium** (wrong or surprising behavior in realistic use, or a design limit
Phase 3 will hit), **Low** (minor, cosmetic or rare), **Informational** (no
defect; recorded for context or as a positive confirmation).

## 1. Summary

No Critical findings. The core claims of Phase 2 hold up under measurement: the
GPU path is real (one draw call per frame, about 17x less marginal rendering
time than the CPU at 10,000 shapes), both renderers consume byte-identical draw
lists, backend libraries do not leak into the public API, and the real
GPU-to-CPU fallback works with real windows.

The serious problems are at the edges the test suite does not reach:

| ID | Severity | Finding | Status after Phase 2.6 |
|---|---|---|---|
| H-1 | High | Installing `pygame` next to Play-Kit silently breaks it; uninstalling it breaks pygame-ce | Mitigated: detected at import with repair commands (cannot be prevented; pip allows the conflict) |
| H-2 | High | NaN / infinite numbers are accepted; the CPU renderer then crashes inside `render`, the GPU renderer silently draws nothing | Resolved: rejected at the API boundary; draw list also guards the renderers |
| H-3 | High | The real window, SDL event translation and the real backend-selection path have no automated tests | Resolved on macOS: 46 real-window tests. Not yet run on Windows or Linux |
| M-1 | Medium | `x`, `y`, `rotation`, `layer`, `visible` are not validated on assignment (and `layer` not even at construction); errors surface frames later inside the renderer | Resolved: validated on assignment, with regression tests |
| M-2 | Medium | Starting a second application while one runs crashes the first with a raw `pygame.error` | Resolved: second window raises `LifecycleError` |
| M-3 | Medium | Renderers pace and present differently: GPU `present` never waits for the display, CPU `present` does; sleep-based pacing gives p95 frame intervals 3 ms late | Resolved on macOS: vsync is configurable and reported; pacing locks to the display (re-measured) |
| M-4 | Medium | Immediate-mode drawing costs about 8x retained per shape (10,000 canvas shapes: 25.9 ms build), which rules out canvas-drawn particles at scale | Reduced, not eliminated: 26.2 to 16.4 ms for 10,000 canvas shapes (`bench_micro`); still about 4x retained |
| M-5 | Medium | No HiDPI support: on a 2x Retina display both renderers draw at 1x and are upscaled (blurry) | Resolved on macOS at 2x. Other scales covered by headless tests only |
| M-6 | Medium | CPU circle cost grows with radius even when almost all of it is off-screen (radius 1e6: 59 ms) | Resolved: huge circles cost the same at any radius (`bench_micro`: 62.7 ms to 0.13 ms at radius 1e6) |
| M-7 | Medium | Circles with radius under 1 px are invisible on the CPU renderer but visible on the GPU renderer | Resolved: small circles are drawn with the GPU's coverage formula |
| L-1 to L-8 | Low | see section 2.3 | See the Phase 2.6 report |
| R-1 | High (risk) | GPU tests probably skip on every CI runner, so the GPU path would never be tested in CI | CI restructured to separate and require capabilities; not yet run on GitHub |

## 2. Verified findings

### 2.1 High

#### H-1. pygame / pygame-ce namespace conflict breaks installations silently

- **Evidence:** clean virtual environment. After `pip install play-kit-2d`
  (pygame-ce 2.5.9), `pip install pygame` succeeds without warning; both are
  installed; `import pygame` now returns pygame 2.6.1, which has no
  `pygame.draw.aacircle`, so the CPU renderer fails with `AttributeError`
  inside `render`. `pip uninstall pygame` then leaves pygame-ce broken
  (`module 'pygame' has no attribute 'version'`).
- **Why High:** beginners are Play-Kit's audience and most pygame tutorials say
  `pip install pygame`. The failure points nowhere near the cause. It breaks
  the "errors explain themselves" principle.
- **Recommendation:** check `getattr(pygame, "IS_CE", False)` immediately
  after importing pygame in `platform/sdl.py` and `rendering/cpu.py`, and raise
  a `BackendError` with the exact repair commands. Document in the README.
  Detail and longer-term options: BACKEND_COMPATIBILITY.md section 3.

#### H-2. Non-finite numbers produce backend-dependent behavior

- **Evidence:** `canvas.circle(nan, 40, 10)` and `canvas.circle(inf, 40, 10)`
  raise `ValueError` / `OverflowError` from inside the CPU renderer (SDL integer
  conversion); on the GPU renderer the same frame renders without error and the
  shape is simply absent. `Rectangle(width=inf)` behaves the same. Constructors
  and setters accept NaN and infinity (`_number` only checks the type).
  Encoded in `tests/test_audit_findings.py` (8 xfail cases).
- **Why High:** it violates backend independence (the same program crashes on
  one renderer and not the other) and the errors-at-the-line rule. NaN arises
  naturally in games (normalizing a zero vector, dividing by `dt = 0`).
- **Recommendation:** reject non-finite values where numbers enter the object
  model (`_number`), with a message such as "x must be a finite number, got
  nan". This is a behavior change for invalid input only; document it in the
  changelog.

#### H-3. The real platform path is untested

- **Evidence:** branch coverage of `platform/sdl.py` is 33%;
  `selection.open_window` (lines 48 to 70) and `Application.start` (191 to 197)
  are never executed by the suite. SDL event translation (`_translate`,
  `KEY_MAP`) is untested: a wrong key mapping would pass CI. The audit's
  `audit_window_checks.py` exercised these paths manually (fallback, close
  event, exception cleanup all work) but it is not part of the suite.
- **Why High:** every real user goes through exactly this code, and the
  "real GPU and CPU paths" principle depends on it.
- **Recommendation:** unit-test `_translate` with synthetic `pygame.event.Event`
  objects (no window needed); add an opt-in `@pytest.mark.window` test group
  that opens real windows (run locally and on a CI job with a display, for
  example `xvfb-run` on Linux) covering `start`, close event, fallback and
  cleanup.

### 2.2 Medium

#### M-1. Plain attributes skip validation

- **Evidence:** `ball.x = "5"`, `ball.rotation = None` or `ball.layer = "top"`
  are accepted; the next frame fails inside rendering with
  "required argument is not a float" or "'<' not supported between instances
  of 'str' and 'int'", with a traceback into Play-Kit internals. `layer="top"`
  is also accepted by constructors. Encoded in 5 xfail tests.
- **Why Medium:** contradicts the documented principle that mistakes fail at
  the line that makes them; `x`/`y` are the most-assigned attributes in any
  game.
- **Recommendation:** make `x`, `y`, `rotation`, `layer` and `visible` validated
  properties. This adds a per-assignment cost to the hottest attributes, so
  **measure before and after** with `bench_frame_phases.py` (update phase is
  0.27 to 0.31 ms per 10,000 objects today). A validated setter that only does
  a type check is expected to stay well inside the frame budget, but that is a
  prediction, not a measurement.

#### M-2. Two applications in one process crash each other

- **Evidence:** starting app B from inside app A's `on_update`: B runs, then
  B's shutdown calls `pygame.display.quit()`, and A fails with
  `pygame.error: video system not initialized` (a backend exception leaking
  into user code). The lifecycle guard (`_check_not_running`) is per instance;
  the SDL display is process-wide.
- **Recommendation:** a process-wide guard: starting a window while another
  Play-Kit window is open raises `LifecycleError` ("only one window per process
  in this version"). Headless runs are unaffected (they use no SDL display).

#### M-3. Inconsistent presentation and pacing between renderers

- **Evidence:** windowed, uncapped: the GPU renderer's `present` takes about
  0.2 ms regardless of load (10,000 shapes run at about 256 fps, one core at
  100%); the CPU renderer's `present` blocks until the display refresh (empty
  frames settle at 8.1 ms; the display reports 60 Hz, so this is half a refresh
  interval, not a 120 Hz refresh. An earlier draft of this report called the display
  120 Hz, which was wrong). At the default `fps=60`, both
  average 60.4 fps but frame intervals have p95 of 19.7 ms (GPU) and 18.6 ms
  (CPU) against a 16.7 ms target, max 20.8 ms, because pacing is
  `time.sleep`-based and not aligned to display refresh.
- **Impact:** `fps=None` means very different things per renderer; the GPU
  path burns a full core; smooth scrolling shows occasional judder.
- **Recommendation:** add an explicit `vsync` choice (default on) that the
  window layer requests from SDL for both renderers (swap interval for OpenGL,
  a vsync-capable presentation for software), and keep `fps` as a cap. Measure
  pacing again afterwards. Additive API; no break.

#### M-4. Immediate drawing is too expensive for particles

- **Evidence (`bench_shapes.py`):** at 10,000 shapes, canvas drawing spends
  25.9 ms building the draw list against 3.1 ms for retained objects; GPU
  frame rate drops to 36 fps. Each canvas call constructs and validates a full
  object.
- **Why Medium:** working as designed (one object model), but Phase 3
  particles drawn this way would cap at about 5,000.
- **Recommendation:** do not optimize `Canvas` blindly; design particles as a
  retained system object that writes its records in bulk (PHASE_3
  recommendations), and measure.

#### M-5. No HiDPI rendering

- **Evidence:** a 400x300 window on the M4's 2x display has a 400x300 OpenGL
  framebuffer; the OS upscales it. Both renderers are affected equally.
- **Recommendation:** request a high-DPI drawable (SDL `ALLOW_HIGHDPI`), render
  at drawable size while keeping the public coordinate system in logical
  pixels (a scale factor in the renderer's projection). Requires the target
  size to become variable (today `u_target_size` is fixed at start-up), which
  also prepares for window resizing.

#### M-6. CPU circles cost time proportional to their radius

- **Evidence:** a circle of radius 1e5 centered on screen costs 5.9 ms on the
  CPU renderer, 1e6 costs 59 ms, 4e6 costs 239 ms. The cost of
  `pygame.draw.aacircle` grows linearly with radius although nearly every
  pixel it visits is clipped (consistent with it walking the full
  circumference; non-antialiased `circle` is cheaper, 2.5 ms at 1e6, but still
  linear). The GPU
  renderer is unaffected.
- **Why Medium:** cameras (Phase 3) make huge on-screen radii realistic (zoom).
- **Recommendation:** when a circle's bounds exceed the target by a large
  margin, rasterize only the visible part (the visible arc is nearly straight;
  draw it as a clipped polygon or a filled rectangle if the screen is fully
  inside). Add a parity test for a huge circle before changing anything.

#### M-7. Sub-pixel circles differ between renderers

- **Evidence:** a white circle of radius 0.4 on black turns its center pixel
  `#e5e5e5` (90% coverage) on the GPU renderer and leaves it `#000000` on the
  CPU renderer
  (`math.floor(radius)` is 0). Encoded in 1 xfail test.
- **Why Medium:** small particles, sparks and stars are typical sub-pixel
  circles; this is a backend-independence violation, though a visual one.
- **Recommendation:** on the CPU renderer draw circles with radius under 1 as a
  single pixel whose alpha is scaled by coverage (pi r^2), matching the GPU
  result within the parity budget.

### 2.3 Low

| ID | Finding | Evidence | Recommendation |
|---|---|---|---|
| L-1 | Changing `app.fps` while running has no effect | `FrameClock` is created once in `start()` (`app.py` line 197) and never updated | Let the clock read the current period each tick, or document "takes effect on next start" |
| L-2 | Error taxonomy is inconsistent | Invalid object values raise plain `ValueError` / `TypeError` (not `PlayKitError`); an invalid `backend=` string raises `BackendError`, a `RuntimeError` | Add `PlayKitError` subclasses that also inherit the built-in (for example `class InvalidValueError(PlayKitError, ValueError)`, the pattern `ColorError` already uses), so `except ValueError` keeps working; make invalid-argument `BackendError` also a `ValueError` |
| L-3 | `app.mouse.position` is `(0, 0)` before the mouse first moves, indistinguishable from a real top-left position | `Mouse` initial state | Initialize from SDL's current mouse position when the window opens, or document |
| L-4 | Hooks registered while running run in the same frame | hook lists are iterated while being appended to | Document, or iterate a snapshot |
| L-5 | Each OpenGL window open/close cycle grows memory | 60 cycles: about 0.38 MiB per cycle after warm-up; raw SDL alone (no Play-Kit) 0.31 MiB per cycle; releasing the moderngl context makes no difference; CPU path flat | Platform behavior; only matters for tools that reopen windows often. Re-check on Windows/Linux |
| L-6 | Keys are layout-dependent keycodes, not physical positions | `KEY_MAP` maps SDL keycodes; "w" means the key labelled W | Fine for text and shortcuts; for movement keys add physical-key names later (scancodes), documented as such |
| L-7 | `docs/PERFORMANCE.md` small-scene GPU numbers were mostly `glFinish` overhead | Empty frame sync is 0.31 ms; see PERFORMANCE_BASELINE.md 4.1 | Corrected with a note in PERFORMANCE.md |
| L-8 | Small untested public surface | `canvas.draw`, `canvas.width`, `canvas.height` never executed (canvas.py 71% coverage) | Add tests |

### 2.4 Informational (confirmations and context)

| ID | Observation |
|---|---|
| I-1 | **Batching is real:** exactly one instanced draw call per frame for 100 to 10,000 mixed, rotated, translucent shapes; zero for an empty frame |
| I-2 | **Workloads are equivalent:** byte-identical draw lists reach both renderers, verified by hashing every frame |
| I-3 | **Buffer reuse is correct:** renderers read only `count` records; draw-list growth allocates a new buffer so live views stay valid; GPU buffer overwrite is protected by OpenGL's implicit synchronization and shows no measurable stall (submit p99 at most 0.11 ms) |
| I-4 | **The GPU frame is CPU-bound in Python:** build is 81% of a windowed 10,000-shape GPU frame; per-object dispatch, not packing, dominates; local optimization ceiling about 2x. No change made: not a problem at the documented target |
| I-5 | **GL timer queries are unreliable on Apple GPUs** (zeros and non-monotonic results); `glFinish`-bounded timing is used instead |
| I-6 | **Backend isolation holds:** pygame/moderngl are imported only in `platform/sdl.py`, `rendering/cpu.py`, `rendering/gpu.py`, lazily; no public name comes from them. Exception: M-2 leaks `pygame.error` |
| I-7 | **Real fallback works:** with GPU start-up forced to fail, `auto` opened a CPU window, warned once and recorded the reason |
| I-8 | **Cleanup works in real windows:** OS close event runs `on_stop` and shuts SDL down; an exception in `on_update` propagates and still shuts SDL down |
| I-9 | **Test suite is fast and stable:** 141 passed in 0.60 to 0.61 s on three consecutive runs; no window is opened; time is a fixed step |
| I-10 | **float32 positions:** precise to 1/16 px at 1,000,000 px from the origin, only 1 px at 8,388,608 (verified by bit inspection). Fine for screen space; a camera must subtract its position in float64 before packing |
| I-11 | **GPU state is set once at start-up** (blend function, target size). Correct with one pipeline; Phase 3 pipelines must set state per pass |
| I-12 | **`Visual` is public but not extensible:** subclasses must implement private `_emit`, so users cannot write custom drawables yet. Intentional for 0.1 |

## 3. Potential risks (not verified)

| ID | Severity if real | Risk | Basis | How to verify |
|---|---|---|---|---|
| R-1 | High | GPU tests skip on all GitHub runners, so CI never tests the GPU renderer | Linux runners have no display and moderngl's default windowless backend needs X11 unless `backend="egl"` is requested; Windows runners expose GL 1.1; macOS runners are VMs. The CI comment "often Mesa llvmpipe on Linux runners" has not been confirmed | Run CI; make the Linux job install Mesa EGL and fail if GPU tests are skipped |
| R-2 | Medium | Irregular 60 fps pacing on Windows with Python 3.10 | `time.sleep` resolution is about 15.6 ms there before 3.11 | `audit_window_checks.py` on Windows |
| R-3 | Medium | Driver differences in shader compilation, blending or SDF antialiasing on Windows/Linux GPUs | only Apple's driver tested | parity test on other GPUs |
| R-4 | Medium | macOS OpenGL removal in a future macOS | deprecated since 2018, frozen at 4.1 | none possible; keep the draw-list boundary clean for a Metal-capable backend |
| R-5 | Low | Raspberry Pi and GLES-only devices always fall back to the CPU | Mesa V3D reports desktop GL 3.1 | test on a Pi |
| R-6 | Low | GPU device loss (Windows driver reset) is unhandled | no detection code | see RESOURCE_MANAGEMENT.md section 9 |
| R-7 | Low | pygame-ce 3 (SDL 3) changes GL attributes, HiDPI and event behavior | upstream roadmap | pin `pygame-ce<3` until tested |
| R-8 | Low | Instance-buffer overwrite stalls on drivers with deeper pipelines | implicit sync; not measured off Apple | windowed benchmark on Windows/Linux |
| R-9 | Low | A software rasterizer with an unknown renderer string is treated as hardware | name-based heuristic | accepted; extend the marker list as reports arrive |
| R-10 | Low | No wheels for Python 3.14 / free-threaded builds | dependency release cadence | check before declaring support |

## 4. Rendering architecture audit: can the draw list carry Phase 3?

The draw list (16 float32 per record, painter's order, one clear color) is a
good foundation for **shapes**. It currently has no notion of resources, render
state or transforms. Assessment per feature:

| Feature | Supported today | What is missing | Fits the current record? |
|---|---|---|---|
| Transparency | Yes (straight alpha in records, premultiplied compositing in both renderers, parity-tested) | Per-draw blend modes (additive for particles and glows) | Needs run-level state |
| Multiple layers | Scene layers yes (sorted at build time); canvas drawing is always on top of the scene | A `layer` for canvas drawing, or layered canvases | Yes (resolved before the renderer) |
| Rotation | Yes for shapes | n/a | Yes |
| Images / sprites | No | resource references, a textured fragment path, a CPU blit path | Yes: `KIND_IMAGE`, resource slot in the reserved float 7, tint in fill, UV rectangle in the outline floats (RESOURCE_MANAGEMENT.md section 3) |
| Rotated images | No | as above | Yes (rotation field exists) |
| Texture atlases | No | UV rectangles, draw runs per texture | Yes (UVs), plus a run table |
| Text | No | glyph atlas per font and size, layout | Yes, as textured quads from an atlas |
| Clipping | No | clip rectangle state | Needs run-level state (GL scissor / SDL clip rect) |
| Camera transforms | No | a view transform applied by the renderer, so UI can stay untransformed | Needs run-level state (one uniform per run) |
| Particles | Only as individual shapes (per-object Python cost, M-4) | a bulk path that writes many records at once | Yes (records are already flat arrays) |
| Window resize, HiDPI | No (target size fixed at start-up) | variable target size, scale factor | Renderer change only |
| Render targets | No | offscreen images as draw targets | Resource model first |

**Main structural limitation:** state is global per frame (one blend mode, no
clip, no transform, no texture). The recommended extension is a small **run
table** alongside the records: `(first_record, count, texture_slot, clip_rect,
transform_id, blend_mode)`. Renderers draw run by run; consecutive records
sharing state stay one draw call. This is an extension, not a rewrite: shapes
keep their exact record format, and a frame with one run is today's behavior.

**Referencing GPU resources without exposing backend objects:** users hold
`pk.Image`; records hold a small integer slot into the frame's resource table;
each renderer maps `ResourceId -> backend object` in a private cache that can
always be rebuilt from the image's pixels. Full design: RESOURCE_MANAGEMENT.md.

## 5. API consistency review

What is consistent and should be protected:

- One object model: `canvas.circle(...)` returns the same `Circle` that
  `app.add` keeps and `canvas.draw` accepts.
- One coordinate convention: `x, y` is always the center; top-left origin, y
  down, degrees clockwise; edges (`left`, `top`...) are derived and settable.
- One callback style: `@app.on_start/update/draw/stop`, parameter optional,
  bad signatures rejected at registration.
- Constructors and validated properties fail at the line with clear messages
  and `did_you_mean` suggestions.

Inconsistencies and proposals (none applied):

| Area | Issue | Proposal | Breaking? |
|---|---|---|---|
| Validation | M-1, H-2 | validate all numeric/typed attributes and reject non-finite numbers | No for valid programs; invalid ones fail earlier (document) |
| Errors | L-2 | `PlayKitError` subclasses that also inherit `ValueError` / `TypeError` | No |
| Canvas | `canvas.circle` and `canvas.rectangle` take fewer options than the constructors (no `layer`, `visible`; `circle` has no `rotation`) | accept the same keyword set as the constructor, ignoring what has no meaning immediately | No |
| Input | `keyboard.is_down("a", "left")` accepts several names, `mouse.is_down("left")` only one | allow several buttons for symmetry | No |
| Input | mouse position before first motion (L-3), keycodes vs physical keys (L-6) | initialize position; add physical-key names later | No |
| Lifecycle | `app.fps` ignored while running (L-1); hooks added mid-frame run immediately (L-4); one window per process undocumented (M-2) | apply `fps` live; document hook timing; explicit `LifecycleError` for a second window | No |
| Presentation | `fps=None` means different things per renderer (M-3) | explicit `vsync` option | No (additive) |
| Testing API | `play_kit.testing` is provisional and documented as such | keep provisional until images exist | n/a |

Beginner-friendliness: strong on the main path (good errors, sensible
defaults, short examples). The three things most likely to defeat a beginner
today are H-1 (pygame install), H-2/M-1 (errors far from their cause) and M-3
(a fan-spinning GPU loop when they set `fps=None`).

## 6. Test quality audit

Locally verified: **141 tests pass** on Python 3.13.16 and 3.10 on macOS
(Apple M4), plus the 14 new strict-xfail audit tests. Stable across three
consecutive runs (0.60 to 0.61 s). Not verified anywhere: Windows, Linux, CI.

**What the tests do well**

- They test behavior through the public API: only 12 references to private
  names across 141 tests, nearly all `_emit` in the draw-list tests (the
  draw list *is* the internal contract being tested) and `_select` in backend
  selection (injection of fake openers, justified: real GPU failure cannot be
  produced on demand).
- Rendering tests run once per renderer through one fixture and assert on real
  pixels.
- The parity test compares the two renderers on one scene with a
  neighborhood-based metric, and a companion test proves the metric detects a
  3 px shift (203 unexplained pixels) and a recolor (2,999), far above its
  43-pixel budget.
- Examples and README / getting-started code blocks are executed, so the docs
  cannot rot silently.
- Lifecycle: order of hooks, stop semantics, exception propagation with
  cleanup, Ctrl+C, restart, re-entrancy guard.

**Gaps**

| Gap | Consequence | Suggested test |
|---|---|---|
| Real window path untested (H-3) | key mapping, event translation, `start()`, real fallback could break unnoticed | `_translate` unit tests; opt-in window tests |
| Parity covers one hand-built scene | sub-pixel (M-7), huge (M-6), non-finite (H-2), near-zero alpha, outline wider than shape, rotated outlines are not compared | a parity table of small focused scenes, and a seeded random-scene parity test |
| No resource-release tests | a leak in `OpenGLBackend.close` or double close would pass | close twice; render after close raises a clear error; GPU objects released |
| Lifecycle edges | `stop()` inside `on_start`, exception inside `on_start` / `on_stop`, scene switch mid-frame are untested | one test each |
| GPU tests may skip silently (R-1) | a green CI could contain zero GPU tests | fail CI on Linux when GPU tests are skipped |
| Performance has no regression guard | an accidental 2x slowdown passes | a coarse benchmark job that reports (not gates) per-phase medians |

Coverage (branch, local): 89% overall; `platform/sdl.py` 33%,
`canvas.py` 71%, `selection.py` 82%, `testing.py` 89%, all others 93 to 100%.

Headless CI reliability by design: tests never open a window, use a fixed time
step, and render offscreen. The CPU renderer needs no display. The GPU tests
depend on a windowless OpenGL context, which is where R-1 applies.

## 7. Restrictions honored

No architecture rewrite; no new dependencies (coverage.py was used temporarily
and not added); no text, image or audio implementation; no library code
changed, so no unmeasured optimization; no public API change; all 141 existing
tests still pass. The only repository changes are documents, two benchmark
scripts, the xfail test file, and a correction note in `docs/PERFORMANCE.md`.
