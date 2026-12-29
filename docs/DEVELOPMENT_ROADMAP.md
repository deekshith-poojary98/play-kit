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

Version 0.1.0 includes items 1 and 2. Items 3 to 9 are planned for later
releases and are not part of 0.1.0.

Each item ships with tests on both renderers, docs, and an example.

1. **Text**: done. `pk.Text` / `canvas.text`; default font; CPU-rasterized
   glyphs cached in an atlas and drawn as image quads.
2. **Images and sprites**: done. `pk.load_image(path)`, `pk.Image`, and
   `pk.Sprite`. A sprite is a `Visual` (position, rotation, opacity, contains).
   An image is pixels; draw it with `canvas.image` or a sprite.
3. **Lines and polygons**: `pk.Line`, `pk.Polygon` and canvas equivalents.
4. **Event callbacks**: `@app.on_key_press`, `@app.on_mouse_press`, etc.,
   alongside the existing polling API.
5. **Scenes with behaviour**: per-scene `on_update`/`on_draw`, transitions.
6. **Window options**: resizable, fullscreen. (HiDPI with logical pixels and vsync were done in Phase 2.6 and are verified on macOS only.)
7. **Audio**: sound effects and music with volume control.
8. **Screenshots**: `app.screenshot(path)` on both renderers.
9. **Tutorials**: game-development tutorial (a complete small game).

### Phase 4: Benchmarking
Planned after 0.1.0.

Sprites at 100 / 1,000 / 5,000 / 10,000, particle counts, windowed
frame-time percentiles, CPU and memory over time, on macOS, Windows and Linux.
Optimise only where these show a problem.

## After 0.1 (direction, not commitment)
- Collision helpers (`overlaps`, groups) with spatial partitioning when needed
- Camera transforms and clipping
- Particles
- A wgpu (Metal / Vulkan / Direct3D 12) renderer, motivated by macOS OpenGL
  deprecation
- Gamepad input
- Performance overlay (`app.diagnostics`)

Explicitly out of scope until the foundation is solid: physics engine,
networking, tilemaps, editor.
