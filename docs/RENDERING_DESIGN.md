# Rendering design

## What "hybrid" means in Play-Kit, honestly

Play-Kit has two complete renderers that consume the same draw list:

- **GPU renderer** (`rendering/gpu.py`): OpenGL 3.3 core. Pixels are produced by
  the graphics hardware. Selected when the driver reports a hardware rasterizer.
- **CPU renderer** (`rendering/cpu.py`): SDL software surfaces in system memory.
  Pixels are produced by the CPU. Used when no hardware GPU path works, when
  requested (`backend="cpu"` or `PLAY_KIT_BACKEND=cpu`), and by default in
  headless tests, where it needs no display or driver.

The work is already split between processors on the GPU path: Python on the CPU
runs the simulation, traverses the scene and packs the draw list; the GPU
rasterizes and blends. Benchmarks report both halves separately.

What v0.1 does **not** do: mix renderers within one frame, or move work between
CPU and GPU dynamically. Images are decoded on the CPU, then cached as GPU
textures or CPU surfaces and drawn by the active renderer. Text is rasterized
on the CPU into a glyph atlas and drawn as image quads. Further per-workload
routing will be added only where a benchmark shows a win.

## The draw list (the contract)

Every frame is a `DrawList`: a clear color and N records of 16 float32.
Circles and rectangles use this layout. Image records reuse the same stride
with a different kind and source rectangle; see the draw-list module. Shape
records:

| floats | meaning |
|---|---|
| 0-1 | center x, y (pixels; origin top-left, y down) |
| 2-3 | half width, half height |
| 4 | kind: 0 circle, 1 rectangle |
| 5 | rotation, radians, clockwise on screen |
| 6 | outline width, pixels, inside the edge (0 = none) |
| 7 | reserved |
| 8-11 | fill RGBA, 0..1, straight alpha (object opacity already applied) |
| 12-15 | outline RGBA, 0..1, straight alpha |

Positions and sizes are logical pixels. The draw list also takes the viewport
size and, before a shape is stored, drops shapes that are empty or not finite and
culls or fits shapes too large or too far away for float32 to place exactly (see
ADR-008), so a renderer never sees a record it cannot draw correctly.

Records are in painter's order. Fully transparent shapes are dropped when the
record is written, once, for every renderer. Records are packed with
`struct.pack_into` into a reusable `bytearray`, so steady-state frames allocate
nothing for the list itself.

**Images.** An image record keeps the same 16-float stride. Consecutive records
that share an image can be drawn together. The shape layout above is unchanged.
Objects never see any of this.

**Glow.** Any kind plus 8 means that the color is added to the picture instead of covering it. With
premultiplied colors that is the same blending with an opacity of 0, so the GPU needs no second
blend mode and no extra draw call.

**Scenes behind scenes.** Each scene of a stack is a *level*. Records are sorted by level first, and
then by layer. The color of `fade_to` is a rectangle on a level above all.

**Effects.** `DrawList.effects` lists where the `Effect` of image records changes, and
`DrawList.effect` is the one for the whole picture. They hold GLSL and values, which the CPU renderer
ignores.

## GPU renderer

- One unit quad, instanced once per record. The per-instance attributes are the
  record's four vec4s, read directly from the uploaded bytes.
- The vertex shader expands the quad by the half size plus a one-pixel margin,
  rotates it, and maps pixels to clip space.
- The fragment shader evaluates a signed distance (circle or box) per pixel.
  Coverage `clamp(0.5 - d, 0, 1)` gives antialiasing; a second distance offset by
  the outline width splits fill from outline. Output is premultiplied alpha,
  blended with `ONE, ONE_MINUS_SRC_ALPHA`.
- A whole frame of shapes is one buffer upload and **one draw call**,
  regardless of the mix of circles, rectangles, rotations and transparency.
- One draw call reads up to 16 images, the number of texture units that OpenGL 3.3
  guarantees. Frames that mix images upload one more byte per record, which names the
  texture. A 17th image, a polygon or curve, or a change of the clipping starts another draw call. Runs with a single image
  use a simpler program without that choice.
- Round corners are part of the box distance. Polygons and curves have their own program,
  which measures the distance to the nearest edge, so its cost per pixel grows with the
  number of edges. Ellipses and arcs are polygons with enough corners to look round.
- Clipping is OpenGL's scissor test, on whole physical pixels.
- Every `Effect` of a sprite is a program of its own, and starts a draw call of its own. Programs with
  the same code are shared. An effect for the whole picture first draws into a texture, and then that
  texture through the effect.
- The instance buffer grows by doubling and is reused across frames.
- `GL_RENDERER` is recorded as the device. Strings naming software rasterizers
  (llvmpipe, softpipe, swrast, SwiftShader, lavapipe, "Software", GDI Generic,
  Microsoft Basic Render) mark the renderer as not hardware accelerated.

## CPU renderer

- Opaque shapes are drawn directly onto the target with SDL (`aacircle` for
  circles, `rect` for axis-aligned rectangles, `polygon` for rotated ones).
  Outlines are drawn as the full shape in the outline color, then the inset
  shape in the fill color.
- Shapes with any transparency are drawn into a scratch surface, clipped to
  their bounds, using **premultiplied** colors. Drawing there replaces pixels,
  so an outline never shows through its own translucent fill, and antialiased
  edges blend towards transparent correctly. The region is then composited with
  one `BLEND_PREMULTIPLIED` blit, the same equation the GPU uses.
- The scratch surface is allocated once per renderer.
- Images are converted once to the channel order of SDL's own surfaces, for which SDL has fast
  blending. Images without transparent pixels are copied instead of blended.
- Glow is one `BLEND_RGB_ADD` blit.

**Thin and tiny shapes** (circles under 2 px radius, rectangles under 1 px in either
half-size, outlines under 1 px) are not drawn with SDL's routines. They use the GPU
fragment shader's coverage formula, evaluated per pixel: through cached coverage
masks at 1/32-pixel position quantization for small shapes, and through runs of
equal coverage for long thin rectangles. The result agrees with the GPU
within the parity tests' tolerance; before this, such shapes were invisible on the
CPU renderer.

**Polygons, curves, and round corners** are drawn four times as large (twice for large ones)
into a mask, averaged down, and kept for as long as their shape does not change.

**Windows of another size.** `rendering/layout.py` works out where the picture lies in the
window and how large a logical pixel is. `resize` hands that to a renderer, which draws the
bars itself. Draw lists stay in logical pixels and know nothing of it.

**HiDPI.** `SoftwareBackend(surface, scale=s)` and `OpenGLBackend` both draw at
`s` physical pixels per logical pixel. The GPU shader's antialiasing ramp stays
one *physical* pixel wide. On a 2x display a CPU frame has four times the pixels,
which costs more per frame (see `docs/PHASE_2_6_REPORT.md`).

### Known differences from the GPU renderer

| Difference | Size | Why |
|---|---|---|
| Circle centers and radii snap to whole pixels (radius ≥ 2 px, ≤ 2048 px) | ≤ 0.5 px | SDL circle routines take integer centers/radii. |
| Circles above 2048 px radius are clipped polygons, not antialiased | edge pixels only | Keeps the cost independent of radius. |
| Rotated rectangle edges are aliased | 1 px stair-steps | SDL has no antialiased polygon fill. |
| Antialiasing ramps differ | edge pixels only | Different coverage estimators. |
| Alpha rounding | ≤ 2 levels per channel | 8-bit premultiplication vs float blending. |

These are pinned by `tests/test_rendering_parity.py`: every pixel either matches
the other renderer within 3 levels or is a color the other renderer produced
within one pixel, except at most 0.1% of the image. A companion test proves the
check fails for a 3-pixel shift or a subtly wrong color, and a real past bug
(dark antialiasing fringes from straight-alpha scratch drawing) exceeded it.

## Renderer selection

| `backend=` | Behaviour |
|---|---|
| `"auto"` (default) | GPU if an OpenGL 3.3 core context can be created **and** the driver is hardware; otherwise CPU, with `pk.BackendFallbackWarning`. `PLAY_KIT_BACKEND` may override. |
| `"gpu"` | GPU or `pk.BackendError`. A software GL driver is allowed but reported as not hardware accelerated. |
| `"cpu"` | CPU renderer; never touches OpenGL. |

`app.backend` is a `pk.BackendInfo` with `kind`, `name`, `device`,
`hardware_accelerated`, `requested`, and `reason`, e.g.

```text
gpu renderer (opengl) on Apple M4 (OpenGL 4.1), hardware accelerated:
a hardware-accelerated OpenGL 3.3 driver is available
```

## Adding a renderer

1. Implement `RenderBackend` (`render(draw_list)`, `read_pixels()`, `close()`,
   plus `kind`, `name`, `device`, `hardware_accelerated`).
2. Teach `selection.py` when to choose it.
3. Add it to the `backend` fixture in `tests/conftest.py`: every test in
   `tests/test_rendering.py` then runs against it, and add it to the parity test.

No user code, object, scene or canvas code changes.
