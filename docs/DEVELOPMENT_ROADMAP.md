# Development roadmap

The rule for every milestone: installable, runnable, tested, documented, and
nothing in the public API that only pretends to work.

## Version 0.1: a small framework done well

### ✅ Phase 1: Investigation and architecture
Capability probe on real hardware, backend evaluation, architecture and ADRs,
API contract, rendering design, risks. See [ARCHITECTURE.md](ARCHITECTURE.md),
[API_DESIGN.md](API_DESIGN.md), [RENDERING_DESIGN.md](RENDERING_DESIGN.md).

### ✅ Phase 2: Vertical slice
- pip-installable `play-kit-2d`, imported as `play_kit`
- Window, background, circles and rectangles (fill, outline, rotation, opacity)
- Persistent objects and immediate drawing on one object model
- Frame-rate-independent update loop with pacing
- Keyboard and mouse state, scene switching, layers
- Clean shutdown (window close, `app.stop()`, Ctrl+C, user exceptions)
- Real GPU renderer and real CPU renderer, observable automatic selection
- Headless runner for tests and CI; parity, lifecycle, input, API-leak tests
- Shapes benchmark comparing renderers

### Phase 3: Foundation (in this order)

Version 0.1.0 includes items 1 and 2, and version 0.2.0 items 3 to 9.

Each item ships with tests on both renderers, docs, and an example.

1. **Text**: done. `pk.Text` / `canvas.text`; default font; CPU-rasterized
   glyphs cached in an atlas and drawn as image quads.
2. **Images and sprites**: done. `pk.load_image(path)`, `pk.Image`, and
   `pk.Sprite`. A sprite is a `Visual` (position, rotation, opacity, contains).
   An image is pixels; draw it with `canvas.image` or a sprite.
3. **Lines and polygons**: done for 0.2.0, with ellipses, arcs, curves, and round corners.
4. **Event callbacks**: done for 0.2.0. `@app.on_key_press`, `@app.on_mouse_press`, etc.,
   alongside the existing polling API.
5. **Scenes with behaviour**: done for 0.2.0. Each scene has its own hooks and timers, `fade_to`
   changes between them, and one can show behind another.
6. **Window options**: done for 0.2.0. Resizable, fullscreen. (HiDPI with logical pixels and vsync were done in Phase 2.6 and are verified on macOS only.)
7. **Audio**: done for 0.2.0. Sound effects and music with volume control.
8. **Screenshots**: done for 0.2.0. `app.screenshot(path)` on both renderers.
9. **Tutorials**: done for 0.2.0. [The tutorial](tutorial.md) builds a complete small game.

### Phase 4: Benchmarking
Planned after 0.2.0.

Sprites at 100 / 1,000 / 5,000 / 10,000, particle counts, windowed
frame-time percentiles, CPU and memory over time, on macOS, Windows and Linux.
Optimise only where these show a problem.

### Also done for 0.2.0

Building four games in `games/` showed that these were needed first:
- Mouse lock, mouse movement, and hiding the pointer
- Fixed updates (`@app.on_fixed_update`)
- Custom fonts, from files and from pictures
- Brightness and flashes, images with changing pixels, and anchors
- A camera, groups, and canvas layers
- Sounds and music
- Clickable areas, faster drawing of many different images, and headless runs that do not draw

Comparing Play-Kit with pygame added these:
- The mouse wheel, typed text, and gamepads
- Clipping
- Overlap checks, between two objects and between many
- Animated sprites, particles, glow, timers, and smooth movement
- Tile maps, drawing into images, effects in GLSL
- Pointer shapes, the clipboard, dropped files, asking before closing, touch, unknown controllers,
  and several windows
- Buttons, checkboxes, sliders, text fields, and line breaks

The foundation then carried what was out of scope before:
- A physics engine
- Networking
- A level editor

Still to check: a run on real Windows and Linux machines, a real gamepad and touch
screen, and a game between two computers. See [PLATFORMS.md](PLATFORMS.md).

### Done for 0.3.0

- A new level editor, with layers, selecting, copying, tiles to begin with, and a list of pictures in
  any folder

## After 0.3 (direction, not commitment)
- A wgpu (Metal / Vulkan / Direct3D 12) renderer, motivated by macOS OpenGL
  deprecation
- Performance overlay (`app.diagnostics`)

- Freely placed objects in the editor, and tiles that choose their own edges
