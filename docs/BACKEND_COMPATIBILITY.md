# Backend compatibility (Phase 2.5)

This document records where Play-Kit's two renderers and its window layer are
known, expected, or unlikely to work. Every row says which of these it is.

- **Verified**: run on real hardware during this audit.
- **Expected**: follows from documented driver/library behavior, not run.
- **Unknown**: no reliable information; must be tested before any claim.

The CI workflows (`.github/workflows/ci.yml`, `hardware-validation.yml`) have
**never been executed**; no row is marked verified on the strength of them.

**Phase 2.6 update.** The current verified/not-verified status per platform is
kept in [PLATFORMS.md](PLATFORMS.md), which supersedes the "Status" column below
where they differ. Python 3.10, 3.11, 3.12 and 3.13 now pass the full suite on
macOS (Apple Silicon), as do the lowest declared pygame-ce (2.5.2) and moderngl
(5.10.0) on 3.10. Findings H-1 (the pygame conflict) and M-2 (the
leaked `pygame.error`) in sections 1 and 3 are resolved or mitigated; see
AUDIT_REPORT.md.

## 1. Current backend stack

| Layer | Implementation | Third-party code | Imported by |
|---|---|---|---|
| Window, events | `platform/sdl.py` (`SDLWindow`) | pygame-ce 2.5.x -> SDL 2.32 | `rendering/selection.py`, only when a window opens |
| GPU renderer | `rendering/gpu.py` (`OpenGLBackend`) | moderngl 5.x -> OpenGL 3.3 core | `rendering/selection.py`, only when the GPU is tried |
| CPU renderer | `rendering/cpu.py` (`SoftwareBackend`) | pygame-ce surfaces (SDL software blitters) | `rendering/selection.py`, only when the CPU is used |

Isolation, verified:

- `pygame` and `moderngl` are imported in exactly three modules (above);
  `import play_kit` loads neither (17 ms import).
- No public name comes from either library; `app.backend` (`BackendInfo`) is
  plain strings and booleans; `run_headless` returns raw RGBA `bytes`.
- One leak found: `pygame.error` escapes to the user when two applications run
  concurrently (AUDIT_REPORT M-2). Backend start-up failures are wrapped in
  `BackendError` or turned into a fallback with a reason.

## 2. Compatibility matrix

GPU column = the GPU renderer starts and `backend="auto"` selects it.
CPU column = the CPU renderer works (it needs only SDL software surfaces).

| Platform / configuration | Window (SDL) | GPU renderer | CPU renderer | `auto` picks | Status |
|---|---|---|---|---|---|
| macOS 26, Apple Silicon (M4) | yes | yes, GL 4.1 core (`Apple M4`) | yes | GPU | **Verified** (Python 3.10, 3.13) |
| macOS, Intel Mac | yes | yes, GL 4.1 core | yes | GPU | Expected |
| macOS GitHub runner (virtual machine) | yes | unknown (paravirtual GPU) | yes | unknown | Unknown |
| Windows 10/11, NVIDIA / AMD / Intel driver installed | yes | yes, GL 4.6 | yes | GPU | Expected |
| Windows without a vendor driver, VM or Remote Desktop | yes | no (`GDI Generic`, GL 1.1: no 3.3 context) | yes | CPU + warning | Expected |
| Windows on ARM (Snapdragon) | unknown (wheel availability) | GL through Microsoft's D3D12 mapping layer, if installed | unknown | unknown | Unknown |
| Linux desktop, Mesa (Intel / AMD), X11 or XWayland | yes | yes, GL 4.6 core | yes | GPU | Expected |
| Linux desktop, NVIDIA proprietary driver | yes | yes | yes | GPU | Expected |
| Linux, Mesa software only (llvmpipe) | yes | starts, but software | yes | CPU + warning (by design) | Expected |
| Linux headless (CI, servers), no display | no | windowless context needs EGL; since Phase 2.6 Play-Kit tries moderngl's default (X11/GLX) backend, then EGL (`standalone_context`), not yet run on Linux | yes (offscreen) | CPU + warning without EGL | Expected; see risk R-1 |
| WSL2 with WSLg | yes | GL via Mesa `d3d12` driver | yes | GPU if reported as hardware | Unknown |
| Raspberry Pi 4 / 5 (Mesa V3D) | yes | no: Mesa reports desktop GL 3.1, not 3.3 core | yes | CPU + warning | Expected |
| Browser (Pyodide / WebAssembly) | no | no | no | - | Not supported |

Python versions: 3.10 and 3.13 verified locally (full test suite);
3.11 and 3.12 expected (wheels exist for both dependencies). Python 3.14 and
free-threaded builds: unknown.

## 3. The pygame / pygame-ce conflict (verified, AUDIT_REPORT H-1)

`pygame` and `pygame-ce` are different distributions that install the **same**
import package, `pygame`. pip does not know they conflict.

Reproduced in a clean virtual environment:

1. `pip install play-kit-2d` (pulls in pygame-ce 2.5.9). Works.
2. `pip install pygame` (2.6.1). pip reports success; both are listed.
   `import pygame` now returns upstream pygame 2.6.1, which lacks
   `pygame.draw.aacircle`. The CPU renderer crashes with `AttributeError`
   inside rendering, with nothing pointing at the cause.
3. `pip uninstall pygame`. pip removes the files they share, leaving pygame-ce
   broken (`module 'pygame' has no attribute 'version'`). Only
   `pip install --force-reinstall pygame-ce` repairs it.

This matters disproportionately for Play-Kit's audience: beginners follow
tutorials that say `pip install pygame`.

Mitigations, in order of cost:

1. **Detect it** (recommended for Phase 3): in `platform/sdl.py` and
   `rendering/cpu.py`, check `getattr(pygame, "IS_CE", False)` right after
   import (pygame-ce sets `pygame.IS_CE`; verified `IS_CE == 1` on 2.5.9) and
   raise a `BackendError` that names both packages and gives the
   `pip uninstall pygame && pip install --force-reinstall pygame-ce` fix.
2. **Document it** in the README's install section and troubleshooting.
3. **Longer term, only if justified:** replace pygame-ce in the platform layer
   with a binding that has no namespace conflict (for example PySDL2 with
   bundled SDL binaries). This is a large change. pygame-ce works well, so it
   is not recommended now. The architecture already confines it to two files.

## 4. OpenGL availability

- Play-Kit requires **OpenGL 3.3 core** (`require=330`). This covers every
  desktop GPU since about 2010 and macOS since 10.9.
- **macOS:** OpenGL is deprecated (frozen at 4.1 since 2018) but still shipped
  and, on Apple Silicon, implemented on top of Metal. Removal is a long-term
  risk with no announced date. The draw-list boundary means a Metal-capable
  renderer can be added without changing applications (section 6).
- **Software drivers** are detected by renderer string (`llvmpipe`,
  `softpipe`, `swrast`, `software`, `swiftshader`, `lavapipe`, `gdi generic`,
  `basic render`) and refused by `auto`. A new software rasterizer with an
  unknown name would be treated as hardware: the user gets a slow GPU path and
  `app.backend.hardware_accelerated` would be wrong. This is an accepted,
  documented heuristic.
- **OpenGL ES-only devices** (Raspberry Pi, some ARM laptops, Android) cannot
  use the GPU renderer. A GLSL ES 3.0 shader variant is a small, contained
  addition if this audience matters; not recommended for Phase 3.

## 5. CPU fallback

Verified with real windows (`benchmarks/audit_window_checks.py`): with the GPU
renderer forced to fail, `backend="auto"` closes the OpenGL window, opens a
software window, emits one `BackendFallbackWarning`, and records:

```text
cpu renderer (software) on CPU (SDL software surfaces), not hardware accelerated:
fell back to the CPU renderer because the GPU renderer could not start
(simulated: no OpenGL 3.3 driver)
```

The selection logic itself is unit-tested with fakes
(`tests/test_backend_selection.py`). The real path above is **not** in the
automated suite (it opens windows).

## 6. Future backends (Metal, Vulkan, Direct3D)

The `RenderBackend` protocol and the `DrawList` record format are already
renderer-neutral: records are plain little-endian float32 `vec4`s that any
modern API can consume as an instance or storage buffer. What a new GPU
backend needs, and what is missing:

| Requirement | Today | Gap |
|---|---|---|
| Consume draw lists | Yes (flat float32 records) | None for shapes; resources need handles (RESOURCE_MANAGEMENT.md) |
| A native window handle to create a surface | SDL creates the window with an OpenGL context baked in | `Window` protocol needs a way to request "no GL context" and expose a native handle (pygame-ce: `pygame.display.get_wm_info()`) |
| Presentation owned by the renderer | `window.present()` calls `pygame.display.flip()` | Modern APIs present through their own swap chain; `present` must move behind the renderer for those backends |
| Shader source per API | One GLSL 330 program | Per-backend shaders (WGSL or SPIR-V / MSL) |

The most plausible single "modern" backend is **wgpu** (via `wgpu-py`), which
targets Metal, Vulkan and Direct3D 12 from one code path. It is a large,
fast-moving dependency and is **not** recommended before the resource model
and the second drawable type (images) exist. Nothing in the current public API
would have to change to add it.

## 7. Known platform behaviors that differ between renderers (verified)

| Behavior | GPU renderer | CPU renderer |
|---|---|---|
| `present()` waits for display refresh | No | Yes, whenever a frame finishes early |
| Uncapped (`fps=None`) frame rate, small scene | about 4,000 fps, one core busy | about 120 fps (display refresh) |
| Sub-pixel circles (radius < 1) | Drawn with partial coverage | Not drawn (AUDIT_REPORT M-7) |
| NaN / infinite coordinates | Shape silently not drawn | Exception inside `render` (AUDIT_REPORT H-2) |
| HiDPI (Retina) | Renders at 1x, upscaled by the OS | Same |

## 8. Risks to verify before claiming portability

| ID | Risk | Severity | How to verify |
|---|---|---|---|
| R-1 | GPU tests skip on every GitHub runner, so the GPU path is never tested in CI. Linux runners have no display, and moderngl's default windowless backend there needs X11; Windows runners expose only GL 1.1; macOS runners are VMs. The CI comment "often Mesa llvmpipe on Linux runners" is unverified. | High | Run CI once; then make GPU skips fail CI on Linux (install Mesa EGL and request moderngl's `egl` backend there, or run under `xvfb-run`) |
| R-2 | Windows + Python 3.10: `time.sleep` resolution of about 15.6 ms (Python 3.11+ uses high-resolution timers) would make 60 fps pacing irregular | Medium | Run `audit_window_checks.py` on Windows with 3.10 and 3.11 |
| R-3 | Driver-specific shader compile or blending differences (Intel on Windows historically) | Medium | Run the parity test on Windows/Linux GPUs |
| R-4 | Wayland-only sessions without XWayland | Low | SDL 2 can use Wayland (`SDL_VIDEODRIVER=wayland`); test once |
| R-5 | pygame-ce moving to SDL 3 (pygame-ce 3.x) may change OpenGL attribute and HiDPI behavior | Low | Pin `pygame-ce<3` until tested |
| R-6 | GPU device loss (Windows driver reset, eGPU unplug) is not handled | Low | See RESOURCE_MANAGEMENT.md, context loss |
