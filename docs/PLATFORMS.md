# Platform support

Play-Kit 0.1 targets desktop macOS, Windows 10/11 and Linux. A platform is
called **verified** only after the full test suite, including the real-window
and GPU tests, has run on it. Being "expected to work" does not count.

Raspberry Pi and the browser are out of scope for 0.x.

## Status

| Platform | Status | What the claim rests on |
|---|---|---|
| macOS, Apple Silicon | **Verified** | Apple M4, macOS 26, built-in display at 2x: all 1,084 tests pass with `--require=gpu,window,hardware_gpu` |
| macOS, Intel | Not verified | No Intel Mac was available. Nothing is claimed |
| Windows 10 / 11 | **Not verified** | The window layer has Windows-specific code (finding SDL's DLL through `psapi`) that has never been run. CI jobs exist but have not run yet |
| Linux desktop | **Not verified** | CI jobs exist (Xvfb and Mesa software rendering) but have not run yet. Even once they pass, that proves the OpenGL code path against a software rasterizer, not a real GPU |

The package metadata therefore lists only `Operating System :: MacOS`. Windows
and Linux are added once their CI jobs pass, and a machine with real graphics
hardware has run [hardware validation](#how-a-platform-becomes-verified).

### Python and dependencies

| Python | pygame-ce | moderngl | Result (macOS, Apple Silicon) |
|---|---|---|---|
| 3.10 | 2.5.8 | 5.13 | all 1,084 tests pass |
| 3.10 | 2.5.2 | 5.10.0 | all 1,084 tests pass (the lowest versions `pyproject.toml` allows) |
| 3.11 | 2.5.9 | 5.13 | all 1,084 tests pass |
| 3.12 | 2.5.9 | 5.13 | all 1,084 tests pass |
| 3.13 | 2.5.9 | 5.13 | all 1,084 tests pass |

The lowest versions have been tested with Python 3.10 only. CI repeats them on
Linux (the `minimum-deps` job).

## What has been verified on macOS (Apple Silicon)

| Behavior | How it is tested |
|---|---|
| Opening, closing and reopening windows; cleanup after errors and after the window's close button | `tests/window/test_real_window.py` |
| A second window in one process raises `LifecycleError` | same |
| Input events reach the frame loop (keyboard, mouse, close) | same, by posting events to SDL's queue |
| Vsync on the GPU renderer: confirmed by the driver and the frame interval equals the refresh interval | same, in a child process with a timeout |
| A lower `fps` cap is kept with vsync on | same |
| The CPU renderer never claims vsync | same |
| 2x HiDPI: logical and physical size, sharp edges, input in logical pixels | `tests/test_hidpi.py` (renderer parity at 1x, 1.5x, 2x, 3x) and the window tests |
| The CPU and GPU renderers draw the same picture | `tests/test_rendering_parity.py`, `tests/test_thin_shapes.py` |

**Not covered by any test:** whether the operating system delivers *physical* key
presses and mouse movement to the window. The tests post events into SDL's
queue; the OS-to-SDL step needs a person or an automation tool with
accessibility permission.

## Known platform behavior

- **A vsynced GPU window blocks while the display is asleep.** With vsync on,
  OpenGL's buffer swap waits for the display to refresh. If the display is
  asleep, locked or unplugged, nothing refreshes and the call does not return
  (seen on macOS: `present()` hung until the display was woken). The app
  continues when the display wakes. For unattended runs use `vsync=False`, or
  `play_kit.testing.run_headless`, which has no window. The test suite's vsync
  tests run in a child process with a timeout and fail with this explanation
  instead of hanging.
- **The CPU renderer cannot guarantee vsync.** Its frames are copied to the
  window by SDL; whether that waits for the display is up to the OS. On macOS it
  blocks for about 8 ms. `app.display.vsync` is `False` for the CPU renderer, and
  with `vsync=True` and `fps=None` Play-Kit caps the loop at the refresh rate by
  sleeping instead.
- **`time.sleep` overshoots.** On macOS about 3 ms at a 16 ms request. Frame
  pacing sleeps for most of the interval, then spins for the last 1.5 ms. Sleep
  granularity may be coarser on Windows; that has not been measured.
- **Refresh rate** comes from SDL's report for the window's display (macOS
  reports 60 Hz for the built-in display used here). Variable refresh rates are
  not understood.
- **Memory across open/close cycles.** Opening and closing a GPU window 150 times
  grew the process by 0.2 to 0.5 MiB per cycle. The old code showed 0.2 to 2 MiB
  per cycle depending on window size, and the same Python-level retention inside
  `moderngl.create_context` is present in both. It is driver or moderngl
  behavior, not newly introduced, and not fixed.

## How a platform becomes verified

1. The CI jobs in `.github/workflows/ci.yml` pass on it. They separate what they
   check: the *headless* job covers logic and the CPU renderer (3 operating
   systems, Python 3.10 to 3.13); *gpu-software* runs the OpenGL code against
   Mesa's software rasterizer; *minimum-deps* runs everything with the lowest
   declared pygame-ce and moderngl; *integration* opens real windows. The GPU and
   window jobs run Python 3.10 and 3.13. Each job passes `--require=...` for the
   capabilities it claims, so it fails when one is missing, writes a table of
   passed and skipped tests to its summary, and raises a warning annotation for
   every kind of test that was skipped entirely.
2. For GPU claims, the **Hardware validation** workflow
   (`.github/workflows/hardware-validation.yml`) runs everything with
   `--require=gpu,window,hardware_gpu` on machines with a real GPU and a display.
   GitHub-hosted runners have neither, so this needs self-hosted runners.
3. This table is updated with the machine, OS version and result.

Locally, `python benchmarks/probe_capabilities.py` says what a machine offers,
and `pytest --require=gpu,window,hardware_gpu` verifies it.
