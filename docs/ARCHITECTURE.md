# Architecture

Play-Kit is a Python framework for 2D graphics, animation, and games with its own
API, object model, lifecycle, renderer abstraction, and input system. Third-party
libraries are implementation details behind two internal boundaries; none of
their types or vocabulary reach user code.

## The three protections

These were set as non-negotiable from the start. Each is enforced by code
structure *and* by tests, so it can't erode silently.

| Protection | How it is built | What enforces it |
|---|---|---|
| **Backend independence**: the renderer can be replaced without rewriting user apps. | User code produces a backend-neutral `DrawList` (plain packed floats). Renderers only consume draw lists. Platform events are translated into Play-Kit's own event types. | `tests/test_rendering_parity.py` runs the same app on two unrelated renderers and compares pixels. `tests/test_public_api.py` fails if `import play_kit` loads pygame/moderngl or if any public signature mentions them. |
| **No fake GPU acceleration**: both paths are real and measurable. | The GPU renderer is OpenGL 3.3 core (instanced SDF shapes, one draw call per frame). The CPU renderer rasterizes in system memory with SDL. The driver's own renderer string decides whether "GPU" is hardware; software GL drivers (llvmpipe, SwiftShader…) are rejected by `auto`. | `tests/test_backend_selection.py`; `app.backend` diagnostics; `benchmarks/bench_shapes.py` measures the GPU rendering 5,000-10,000 shapes 14-17x faster than the CPU (see [PERFORMANCE.md](PERFORMANCE.md)). |
| **API consistency**: drawing, animating and playing with a circle use one object model. | `canvas.circle(...)` constructs and draws a `pk.Circle`, the same class you `app.add()`, move in `on_update`, and hit-test with `contains()`. There is one code path from object to draw list. | `tests/test_examples.py`, `tests/test_rendering.py` (canvas and scene objects render identically). |

## Layers

```text
 user code ─────────────────────────────────────────────────────────────────
   import play_kit as pk
   pk.create_app · pk.Circle · pk.Rectangle · pk.Scene · canvas · app.keyboard
 ───────────────────────────────────────────────────────────── public API ──
   app.py         Application: config, lifecycle hooks, the frame loop
   scene.py       Scene: ordered set of persistent objects, layer ordering
   objects.py     Visual / Shape / Circle / Rectangle: the object model
   group.py       Group: objects that move as one
   camera.py      Camera: which part of the world is on screen
   timeline.py    Timer, Glide, and the clock of an application or a scene
   hooks.py       The @on_... decorators of applications, windows, and scenes
   animation.py, particles.py, tilemap.py, interface.py    objects made of simpler ones
   effects.py     Effect: GLSL and its values (only the GPU renderer compiles it)
   physics.py     Physics, Body, Joint: moves objects, draws nothing
   overlap.py     Which shapes touch, and the search tree for many of them
   network.py     Host, Connection, GameSearch: sockets, and no threads in user code
   side_window.py One more window of an application
   level.py       Level files; editor.py is a program that writes them,
                  and _editor_look.py has its colors, icons, and first tiles
   sound.py       Sound, Playback, Music, and the mixer that owns the voices
   canvas.py      Canvas: immediate drawing (builds the same objects)
   input.py       Keyboard / Mouse state, key-name vocabulary
   timing.py      Frame, FrameClock (pacing), FixedClock (tests)
   color.py       Color and the ColorLike parsing rules
 ──────────────────────────────────────────────── boundary 1: DrawList ──
   rendering/drawlist.py    the only thing renderers see
   rendering/backend.py     RenderBackend protocol, BackendInfo diagnostics
   rendering/selection.py   auto/gpu/cpu policy, fallback warnings
   rendering/gpu.py         OpenGL 3.3 renderer        (imports moderngl)
   rendering/cpu.py         SDL software renderer      (imports pygame)
 ──────────────────────────────────────────── boundary 2: events.Event ──
   events.py                platform-neutral input events
   platform/__init__.py     Window protocol
   platform/sdl.py          SDL2 window + event translation (imports pygame)
   platform/audio.py        AudioOutput protocol, and an output that is silent
   platform/sdl_audio.py    SDL2 sound and decoding          (imports pygame)
```

**Dependency rules** (no cycles; each module only imports downward):

- Nothing above boundary 1 imports pygame or moderngl. Backend modules are
  imported lazily by `selection.py` when a window or offscreen renderer is
  actually created, so `import play_kit` is fast and works without a display.
- Renderers depend only on `DrawList` and `Color`. They know nothing about
  objects, scenes, or the app.
- The app loop depends on the `Window`, `RenderBackend` and `Clock` protocols,
  never on concrete implementations. `play_kit.testing.run_headless` drives the
  *same* loop with a scripted window, a fixed clock, and an offscreen renderer.

## Frame lifecycle

```text
app.start()
  └─ open_window(): choose renderer, open window      (selection.py)
  └─ on_start hooks
  └─ loop until stop requested or window closed:
       clock.tick()               → dt (paced to fps, capped at 0.25 s)
       keyboard/mouse begin frame → clear "pressed/released this frame"
       window.poll_events()       → Play-Kit events → input state
       clickable areas            → who is hovered or pressed, by the last picture
       timers and glides          → of the app, then of the scene on screen
       on_update(frame)           ← user changes the world: the app, then the scene
       draw_list.reset(background)
       camera follows and shakes  → how records are placed on screen
       scene._emit(draw_list)     ← persistent objects, by layer
       on_draw(canvas)            ← immediate drawing, on top
       draw_list.arrange()        ← only if canvas.layer put drawings lower
       renderer.render(draw_list)
       window.present()
       side windows               → the same steps for each, without waiting
  └─ on_stop hooks                (normal stop, window close, or Ctrl+C)
  └─ finally: release input, close renderer, close window   (always)
```

Clean shutdown guarantees: renderer and window are released even when user
code raises; `KeyboardInterrupt` is treated as a normal stop; an exception in
user code skips `on_stop` (the app didn't stop normally) and propagates with its
original traceback; an app can be started again after it stops.

## Architecture decision records

### ADR-001: SDL2 (via pygame-ce) for the platform and CPU renderer; OpenGL 3.3 (via moderngl) for the GPU renderer

**Context.** We need windows, input, a real CPU rasterizer, a real GPU path,
and later fonts, images and audio, on Windows, macOS and Linux, from pip,
without native code of our own.

**Investigation** (`benchmarks/probe_capabilities.py`, run on the development
machine, an Apple M4 running macOS 26 with Python 3.13):

- moderngl standalone context: OpenGL 4.1, `GL_RENDERER = Apple M4`, i.e. a
  hardware driver, usable offscreen for tests and benchmarks.
- SDL2 2.32 window with an OpenGL 3.3 core forward-compatible context, driven by
  moderngl: works, same hardware renderer.
- SDL render drivers available: metal, opengl, opengles2 (hardware) and software.
- The CPU path draws with SDL's C routines into system memory; antialiased
  circles exist (`aacircle`), antialiased polygons do not.

| Candidate | Provides | Why chosen / not chosen |
|---|---|---|
| **pygame-ce** (SDL2) | window, input, CPU raster, fonts, images, audio, wheels for all major platforms | **Chosen** as platform + CPU renderer. One maintained dependency covers every subsystem we need through 0.x. LGPL-2.1, dynamically linked. |
| **moderngl** (+glcontext) | thin, fast OpenGL 3.3+ bindings, standalone contexts | **Chosen** as GPU renderer. MIT. Lets us write our own shaders and batching instead of adopting another framework's renderer. |
| pyglet | window, input, OpenGL, text, audio, pure Python | Not chosen: no CPU rasterizer (a fallback would need a second stack), and its own sprite/shape layer would be bypassed anyway. Evaluated from documentation, not benchmarked. |
| glfw | window + input only | Not chosen: we'd still need fonts, images, audio and a CPU rasterizer elsewhere. |
| PySDL2 | ctypes SDL2 bindings, zlib license | Credible alternative platform layer (avoids pygame-ce's package-name clash, below). Higher per-call overhead; drawing needs SDL2_gfx. Kept as a fallback option; the `Window` protocol makes a swap local. |
| wgpu-py | Metal / Vulkan / D3D12 via WebGPU | The likely *future* GPU backend (see risk on macOS OpenGL). Too young and heavy for 0.1, and has no CPU path. The `DrawList` boundary is designed so it can be added as a third renderer. |

**Consequences.** Two required dependencies (pygame-ce, moderngl). We never use
pygame's sprite/scene/drawing *APIs* as our model; SDL is only a window, an
event source, and a pixel rasterizer behind our interfaces.

### ADR-002: A flat, backend-neutral draw list is the only rendering interface

Objects and the canvas write fixed-layout shape records (16 float32 each) into a
`DrawList`; renderers read them. The layout is GPU-friendly (uploaded with no
repacking) yet plain data (the CPU renderer reads the same bytes). Packing into
a reusable buffer was measured 2x faster than a growable array and removes
per-frame allocation. Images and text extend the list with image records.
The object API stays backend-neutral.

### ADR-003: `x, y` is always the center; pixels; top-left origin; y down; degrees clockwise

One rule for every object: rotating, scaling, collision and alignment never
depend on the shape type. Edges are available as `left/right/top/bottom` (also
settable). Mouse coordinates use the same space. Outlines are drawn *inside*
the edge, so a shape's size is exactly what you asked for.

### ADR-004: Immediate and retained drawing share the object model

`canvas.circle(...)` builds a real `pk.Circle` and draws it once; `app.add(circle)`
keeps one on screen. Persistent objects are drawn first (by layer), immediate
drawing on top, unless `canvas.layer` puts it lower. `canvas.background()` sets the frame's background color rather
than painting over the scene, so calling it never erases persistent objects.
Cost: immediate drawing pays object construction (~2.6 µs/shape, measured);
retained objects are ~8x cheaper per shape. Optimise later if needed.

### ADR-005: Renderer selection is automatic but never silent

`backend="auto"` (default) uses the GPU only when the driver reports a
hardware rasterizer; otherwise it falls back to the CPU renderer and emits a
`pk.BackendFallbackWarning`. `"gpu"` raises `pk.BackendError` instead of falling
back. `app.backend` reports kind, implementation, device string, hardware
acceleration, and the reason for the choice. `PLAY_KIT_BACKEND=cpu|gpu`
overrides `"auto"` without code changes.

### ADR-006: One application per process, behind a process-wide guard (Phase 2.6, changed for 0.2.0)

SDL's video system is process-wide, and two windows would also share one
OpenGL context path. 0.x enforces one window: `platform.sdl.ensure_available()`
runs before any window or renderer is created, so a second start raises
`LifecycleError` instead of corrupting the first window with a raw
`pygame.error`. The `Window` protocol (`poll_events`, `present`, `pixel_size`,
`pixel_scale`, `vsync`, `refresh_rate`) contains nothing that assumes a single
window, and the guard is the only global, so multi-window support later means
replacing that guard, not redesigning the layers.

*Changed for 0.2.0:* one application can have several windows, and there is still only one
application. `app.open_window()` returns a `SideWindow`, which is an `Application` without a loop:
the main one calls it once a frame. The main window collects the events of SDL and hands each to the
window that it belongs to. Side windows always use the CPU renderer, because sharing one OpenGL
context, or switching between several, differs between systems. After a side window was drawn, the
context of the main window is made current again.

### ADR-007: `pygame.Window` plus the already-loaded SDL library for vsync and display queries (Phase 2.6)

pygame-ce does not expose the swap interval or the display mode. `platform/_sdl_native.py`
finds the libSDL2 that pygame-ce already loaded (macOS: dyld images; Linux:
`/proc/self/maps`; Windows: `EnumProcessModules`, **untested**) and calls
`SDL_GL_SetSwapInterval`, `SDL_GetWindowDisplayIndex` and
`SDL_GetCurrentDisplayMode` through `ctypes`. It never loads a second copy of
SDL. If the library cannot be found, the hooks are absent, and the window
reports `vsync=False` and `refresh_rate=None` honestly instead of guessing.
Alternative rejected: replacing pygame-ce with PySDL2 or glfw for this alone.

### ADR-008: Public values are validated at the boundary, and the draw list fits what remains (Phase 2.6)

Two layers, each with one job. Objects reject what is not a finite number or the
wrong type when it is set (the error names the property). The draw list then
handles what is valid but extreme: shapes thousands of times larger than the
screen, or far outside float32's exact range, are culled or fitted to a
geometrically equivalent shape in the viewport, using exact arithmetic when the
values are large. Both renderers therefore receive only records they can draw
identically. The cost is measured (`docs/PHASE_2_6_REPORT.md`).

## Technical risks

| Risk | Impact | Mitigation |
|---|---|---|
| Apple deprecated OpenGL (frozen at 4.1, translated to Metal). | GPU path on macOS could degrade in future OS releases. | Draw-list boundary; wgpu/Metal renderer planned as a separate backend; CPU fallback always available. |
| `pygame-ce` and `pygame` install into the same `pygame` package name. | Installing Play-Kit into an environment that already has `pygame` replaces it. | Documented; recommend a virtual environment. PySDL2 is a drop-in alternative for the platform layer if this proves painful. |
| Python-side cost of building draw lists dominates large GPU scenes. | ~0.3 µs/retained shape; 10,000 shapes ≈ 3 ms. | Measured, documented. Bulk APIs or NumPy-backed object arrays are an option once a real workload needs them; native extensions only with evidence. |
| CPU renderer can't match the GPU's sub-pixel geometry. | ≤0.5 px circle snapping, aliased rotated rectangles. | Parity tests with an explicit, tested tolerance; documented in [RENDERING_DESIGN.md](RENDERING_DESIGN.md). |
| HiDPI is verified at 2x on one display. | Other scales are covered by headless parity tests, not real displays. | Hardware validation workflow; see [PLATFORMS.md](PLATFORMS.md). |
| Only macOS arm64 verified on real hardware so far. | Platform-specific breakage. | CI separated into headless, software-GPU and real-window jobs, each requiring what it claims. They pass, but hosted runners have no graphics hardware, and the GPU renderer has never run on Windows. See [PLATFORMS.md](PLATFORMS.md). |
