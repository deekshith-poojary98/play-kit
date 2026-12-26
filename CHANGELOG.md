# Changelog

## Unreleased (M4 text)

### Added

- `pk.Text` and `canvas.text`. Labels use a default font, can change every
  frame, and draw on both renderers. `examples/08_text_and_hud.py` shows a
  title, score, and health label.

## Unreleased (M3.1 images and sprites, M3.5 documentation)

### Added

- `pk.load_image`, `pk.Image`, `pk.Sprite`, `pk.ResourceError`, and
  `canvas.image`. Images can be drawn, scaled, rotated, flipped, tinted, and
  cut into regions. `unload()` drops renderer copies and leaves the image
  usable.
- User guides for images and sprites, an API reference, and troubleshooting.
- Examples `05_images.py`, `06_sprites.py`, and `07_catch_the_star.py`.

## Unreleased (Phase 2.6: runtime hardening and platform readiness)

### Added

- `vsync` option: `pk.create_app(width=800, height=600, vsync=False)`. On by
  default. The GPU renderer asks the driver and reports what it confirmed; the
  CPU renderer never claims vsync.
- `app.display`, a `pk.DisplayInfo` with the window's logical size, physical
  pixel size, pixel scale, whether vsync is in effect, and the refresh rate.
  `None` until the application starts.
- HiDPI: windows are created high-DPI aware and both renderers draw at the
  physical resolution. Coordinates, sizes and input stay in logical pixels.
  `run_headless(..., pixel_scale=2.0)` renders a scene at another scale.
- Frame pacing by the display: with vsync the display paces the loop, a lower
  `fps` sleeps and wakes half a refresh early, and sleeping is precise to
  about 1.5 ms. If vsync turns out not to block, pacing falls back to timing.
- One window per process, enforced: a second window raises `pk.LifecycleError`
  with instructions instead of a raw `pygame.error`.
- Detection of a conflicting or outdated pygame installation, with exact repair
  commands (`pk.BackendError`).
- Test infrastructure: `gpu`, `hardware_gpu` and `window` markers;
  `pytest --require=gpu,window,hardware_gpu` turns skips into failures; the run
  prints and optionally writes (JSON) how many tests of each kind passed,
  skipped and failed.
- CI separated into quality, headless and CPU, GPU on a software rasterizer,
  lowest-declared-dependencies, and real-window jobs, plus a manual
  hardware-validation workflow. Every job has a timeout, and a kind of test
  that was skipped entirely raises a warning annotation. The type check runs
  for Linux, macOS and Windows.
- `docs/PLATFORMS.md`: what is verified and what is not.

### Changed

- `x`, `y`, `rotation`, `opacity`, `layer`, `visible`, sizes and positions are
  validated when assigned. `nan`, infinities and wrong types raise `ValueError`
  or `TypeError` at the line that caused them.
- Shapes are fitted to safe geometry in the draw list, so both renderers see
  the same shape however large or far away: huge circles and rectangles, and
  anything farther than float32 can place, no longer depend on the backend.
- Closed renderers raise `pk.LifecycleError`; backend exceptions are wrapped in
  `pk.BackendError`.
- Only macOS is listed in the package classifiers until Windows and Linux are
  verified on real graphics hardware; their CI passes. Python 3.10 to 3.13 are
  listed; each has passed the full suite on macOS, as have the lowest declared
  pygame-ce (2.5.2) and moderngl (5.10).

### Fixed

- Circles under 2 px radius, and rectangles under 1 px, are no longer invisible
  on the CPU renderer; they use the GPU's coverage formula.
- CPU circles with a huge radius are no longer slow (radius 1e6: 62.7 ms to
  0.13 ms in `bench_micro`).
- Rotation of `nan` or infinity no longer poisons a draw list.
- A failed GPU initialization releases what it had created.
- On a machine without OpenGL 3.3 (found on Windows CI), opening a GPU window
  crashed the process inside moderngl. The context's version is now checked
  first, so `backend="auto"` falls back to the CPU renderer and
  `backend="gpu"` raises `BackendError`.
- Shapes extending far outside the window could disappear on Apple's software
  OpenGL renderer (found on macOS CI). The GPU renderer clamps each shape's
  quad to the visible area; output elsewhere is unchanged.
- Closing the window by its close button, as well as quitting, stops the app.
- The "120 Hz display" figures in earlier docs were wrong; SDL reports 60 Hz.

### Performance

Retained-mode property assignment and draw-list building cost more because they
now validate and fit. Everything else measured is the same or faster. See
`docs/PHASE_2_6_REPORT.md` for before and after numbers.
