# Platform support

Play-Kit 0.1 targets desktop macOS, Windows 10/11 and Linux. A platform is
called **verified** only after the full test suite, including the real-window
and GPU tests, has run on it. Being "expected to work" does not count.

Raspberry Pi and the browser are out of scope for 0.x.

## Status

| Platform | Status | What the claim rests on |
|---|---|---|
| macOS, Apple Silicon | **Verified** | Apple M4, macOS 26, built-in display at 2x: the full suite passes locally with `--require=gpu,window,hardware_gpu`. The accepted M3.1 commit `c8a13d9` also passed CI. CI has no GPU hardware, see below |
| macOS, Intel | Not verified | No Intel Mac was available. Nothing is claimed |
| Windows 10 / 11 | **Not verified** | CI passes on GitHub's Windows runners, which have no OpenGL 3.3 driver: logic, the CPU renderer and real windows are tested, the GPU renderer has never run on Windows. No vsync or HiDPI result |
| Linux desktop | **Not verified** | CI passes: logic, real X11 windows under Xvfb, and the GPU renderer on Mesa llvmpipe, a *software* rasterizer. No real GPU, display, vsync or HiDPI result |

The package metadata therefore lists only `Operating System :: MacOS`. Windows
and Linux have passed their CI jobs; they are added once a machine with real
graphics hardware has run [hardware validation](#how-a-platform-becomes-verified).

## What CI has verified

GitHub-hosted runners, on every push to `main`. None of them has GPU hardware,
so CI never proves the GPU renderer on a real graphics card.

| | Linux (x86_64) | Windows (x86_64) | macOS (arm64) |
|---|---|---|---|
| Logic and CPU renderer, Python 3.10 to 3.13 | pass | pass | pass |
| Real windows (Python 3.10, 3.13) | pass, Xvfb | pass | pass |
| GPU renderer | pass on Mesa llvmpipe (software) | not run: no OpenGL 3.3 | pass on Apple Software Renderer |
| Lowest declared pygame-ce and moderngl | pass (Python 3.10) | not run | not run |
| Vsync pacing and the hardware-GPU tests | skipped: no hardware GPU | skipped | skipped |

Source for the current milestone: run
[51856115890](https://github.com/deekshith-poojary98/play-kit/actions/runs/51856115890)
on commit `c8a13d9`. All 22 jobs passed, including the Windows headless jobs.
Those Windows runners still have no OpenGL 3.3 driver, so the run does not
validate the GPU renderer on Windows hardware. An earlier run,
[51789097982](https://github.com/deekshith-poojary98/play-kit/actions/runs/51789097982)
on commit `20b6a5c`, was the first in which every Phase 2.6 job ran.

What the first CI runs found and what was fixed:

- **Windows without OpenGL 3.3 crashed.** SDL returned a window whose context
  was OpenGL 1.1, and moderngl crashed the process (an access violation) instead
  of raising, so `backend="auto"` could not fall back. Play-Kit now asks the
  context for its version before moderngl touches it and refuses anything below
  3.3, so `auto` falls back to the CPU renderer. That check uses the Windows
  lookup of SDL's DLL (`psapi`), so its passing is also the first evidence that
  the lookup works on Windows.
- **Apple Software Renderer dropped off-screen shapes.** Its clipper discarded
  shapes whose quad reached far outside the window (a 74 px circle in a 64x48
  window could vanish). The GPU renderer now clamps each quad to the visible
  area; output on the Apple M4 is unchanged.

### Python and dependencies

| Python | pygame-ce | moderngl | Result (macOS, Apple Silicon) |
|---|---|---|---|
| 3.10 to 3.13 | declared range in `pyproject.toml` | declared range | The Phase 2.6 report records 1,099 passing tests. The suite is larger now; the accepted M3.1 run is the CI source above |

The lowest versions have been tested with Python 3.10 only, on macOS and in CI
on Linux (the `minimum-deps` job).

## What has been verified on macOS (Apple Silicon)

| Behavior | How it is tested |
|---|---|
| Opening, closing and reopening windows; cleanup after errors and after the window's close button | `tests/window/test_real_window.py` |
| A second application in one process raises `LifecycleError` | same |
| Several windows of one application, on both renderers, each with its own events | same, and `tests/test_platform_windows.py` |
| Input events reach the frame loop (keyboard, mouse, close) | same, by posting events to SDL's queue |
| Vsync on the GPU renderer: confirmed by the driver and the frame interval equals the refresh interval | same, in a child process with a timeout |
| A lower `fps` cap is kept with vsync on | same |
| The CPU renderer never claims vsync | same |
| 2x HiDPI: logical and physical size, sharp edges, input in logical pixels | `tests/test_hidpi.py` (renderer parity at 1x, 1.5x, 2x, 3x) and the window tests |
| The CPU and GPU renderers draw the same picture | `tests/test_rendering_parity.py`, `tests/test_thin_shapes.py` |

**Only tested with events that a program made up,** never with the real thing: gamepads, joysticks,
rumble, touch screens, files dropped on the window, and input methods for other languages. The
clipboard is only tested with SDL's dummy display.

**Networking** is tested with several programs on one computer, including lost, late, and broken
messages. It has not been tested between computers, or over the internet.

**Several windows** have only been opened on macOS. Switching back to the GPU window after drawing
another one depends on the system, and is untested on Windows and Linux.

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
  granularity may be coarser on Windows; that has not been measured. On shared
  CI machines the process is paused for a millisecond or more at a time, so the
  timing test there only checks for gross errors.
- **No OpenGL 3.3** (for example a Windows machine with only Microsoft's
  built-in OpenGL driver): `backend="auto"` uses the CPU renderer with a
  `BackendFallbackWarning`; `backend="gpu"` raises `BackendError`.
- **Refresh rate** comes from SDL's report for the window's display (macOS
  reports 60 Hz for the built-in display used here). Variable refresh rates are
  not understood.
- **Memory across open/close cycles.** Opening and closing a GPU window 150 times
  grew the process by 0.2 to 0.5 MiB per cycle. The old code showed 0.2 to 2 MiB
  per cycle depending on window size, and the same Python-level retention inside
  `moderngl.create_context` is present in both. It is driver or moderngl
  behavior, not newly introduced, and not fixed.

- **Gamepads** were tested with one that SDL simulates, on macOS. No real gamepad, and no rumble,
  has been tried on any platform yet.
- **Fullscreen** was tested on macOS with both renderers.
- **Input methods** for languages such as Japanese were tested with simulated events only.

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
