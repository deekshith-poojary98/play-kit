# Changelog

## 0.3.1 - 2027-01-01

Programs and levels made for 0.3.0 work unchanged.

### Fixed

- Programs show the icon of Play-Kit in the Dock and the taskbar, and not that of pygame. `app.icon` still
  sets your own, and it now stays when the program opens a second window.
- The game Ember Crypt no longer stops with "width can't be negative" when something explodes right in
  front of the player.

## 0.3.0 - 2027-01-01

Programs and levels made for 0.2.0 work unchanged.

### Added

- The level editor can draw lines, use larger brushes, and select, move, copy, and paste. It shows what
  the next click will do.
- Levels have three layers: behind the player, with the player, and in front.
  `pk.load_level(path, "back")` and `pk.load_level(path, "front")` load the scenery.
- The level editor shows the pictures in any folder, and adds the one you click.
- A new level starts with ground, a player, and a set of tiles. Tiles can have names, and a level can
  have a background color in the editor.

### Changed

- The level editor has a new look, with a toolbar, a panel for tiles, and one for layers and properties.
  Keys now choose tools instead of tiles, and the numbers 1 to 9 choose tiles.

## 0.2.0 - 2027-01-01

Programs written for 0.1.0 run unchanged.

### Added

- `app.mouse.locked` hides the pointer and holds it in the window. `app.mouse.dx` and
  `app.mouse.dy` report movement since the last frame, and `app.mouse.visible` hides
  the pointer without locking it. `play_kit.testing.mouse_move_by` scripts a locked
  mouse.
- `@app.on_fixed_update` runs at a constant rate, set by `fixed_rate` (default 60),
  whatever the frame rate. A key press or mouse movement reaches exactly one call.
  `app.fixed_progress` helps to draw smoothly between calls.
- `pk.Line` and `canvas.line` draw straight lines between two points.
- `pk.load_font` loads TrueType and OpenType files, and `pk.Font.from_image` makes a font
  from a picture of letters. `pk.Text` and `canvas.text` accept them as `font`.
- `brightness` on sprites and `canvas.image` can make a picture brighter than it is.
  `flash` and `flash_color` blend it toward one color, for hits.
- `image.update` replaces an image's pixels.
- `anchor` on `canvas.image`, `canvas.rectangle`, and `canvas.text` places a drawing by a
  corner or an edge.
- `app.camera` shows a part of a world larger than the window. It has a position, `zoom`,
  and `bounds`, can `follow` an object and `shake`, and converts positions with
  `to_world` and `to_screen`. Objects out of view are skipped once the camera has moved.
- `pk.Group` moves, turns, scales, fades, and hides several objects as one. Its `scroll`
  keeps a score on screen or makes scenery look far away.
- `with canvas.layer(...)` puts canvas drawings between objects, or fixes them on screen.
- `pk.load_sound` and `pk.Sound.from_samples` make sounds that can play over each other,
  with volume, pan, loops, and fades. `play` returns a `pk.Playback` to control one of them.
- `app.music` streams one music file at a time. `app.sound_volume` and `app.music.volume`
  set how loud everything is.
- Without a sound device, programs warn once and run on in silence. Headless runs are silent
  and list what was played in `result.sounds`.
- `pk.ClickArea` is a rectangle that knows when the mouse is over it, holds it, or clicks
  it. Only the area on top gets the mouse. It works in groups and with the camera.
- `run_headless(..., draw=False)` runs a program without painting anything, for fast tests of
  what it does.
- `pk.Polygon`, `pk.Ellipse`, `pk.Arc`, and `pk.Curve`, with matching canvas methods, and
  `corner_radius` for rectangles.
- `with canvas.clip(...)` and `clip` on groups draw only inside a rectangle.
- `overlaps` and `overlapping` on every object, and `pk.find_overlaps` for many objects at
  once. The true shapes count, and with `pixels=True` the transparent parts of sprites do not.
- `app.mouse.wheel` and `app.mouse.wheel_x`.
- `app.keyboard.typed` is the text the player types, in any language. `was_typed` repeats while
  a key is held, `composing` shows unfinished text of an input method, and `font.supports`
  tells whether a font can show a text.
- Hooks for every single event, in order: `on_key_press`, `on_key_release`, `on_text`,
  `on_mouse_press`, `on_mouse_release`, `on_mouse_move`, `on_mouse_wheel`, `on_gamepad_press`,
  and `on_gamepad_release`.
- `app.gamepad` and `app.gamepads`: buttons, sticks, triggers, and rumble.
- `app.fullscreen`, and windows that the player can resize with `resizable=True`. The picture is
  scaled to fit. With `scaling=False` the canvas gets the size of the window instead, and
  `@app.on_resize` functions run. Also `app.minimize`, `app.maximize`, and `app.icon`.
- `app.screenshot` and `image.save` write PNG, JPEG, and BMP files.
- Scenes have hooks of their own, and `on_enter` and `on_leave`. `behind` shows one scene under
  another, for a pause menu, and `app.fade_to` changes scenes through a color.
- `after`, `every`, and `glide`, on the app and on scenes: run functions later, and change values
  little by little.
- `pk.Animation` and `sprite.play`, and `image.grid` to cut up a sheet of pictures.
- `pk.Particles` for sparks, smoke, and snow.
- `glow` on every object, and `with canvas.glow()`: colors that are added, like light.
- `pk.Image.blank` and `with image.draw() as canvas` draw into an image.
- `pk.Effect` runs GLSL for the whole picture or for a sprite, on the GPU renderer.
- `pk.TileMap` draws levels made of tiles and moves objects through them.
- A level editor, `python -m play_kit.editor level.json`, and `pk.load_level`.
- `pk.Physics`: gravity, collisions, friction, bouncing, stacks, ropes, pins, and springs.
- `pk.Host`, `pk.Connection`, and `pk.GameSearch`: messages between programs on several computers.
- `pk.Button`, `pk.Checkbox`, `pk.Slider`, and `pk.TextField`, also for the keyboard, and
  `@area.on_click` on clickable areas.
- `wrap` on texts breaks long lines.
- `app.open_window` opens more windows for the same application.
- `app.mouse.pointer`, `app.clipboard`, `@app.on_file_drop`, and `@app.on_close`.
- `app.touches` and the touch hooks, and `app.joysticks` for controllers with an unknown layout.
- `play_kit.testing` can script the wheel, typed text, gamepads, joysticks, touches, dropped files,
  closing, several windows, and window sizes.
- A tutorial that builds a complete small game.
- Examples `09_fixed_update_and_mouse_lock.py`, `10_picture_effects.py`,
  `11_camera_and_groups.py`, `12_sounds.py`, `13_buttons_and_clicks.py`,
  `14_shapes_and_clipping.py`, `15_typing_and_events.py`, `16_gamepad_and_fullscreen.py`,
  `17_physics.py`, `18_network.py`, `19_scenes_and_time.py`, `20_tile_map.py`, `21_interface.py`,
  `22_effects.py`, and `23_meteors.py`.

### Changed

- The GPU renderer draws sprites with different images together. On an Apple M4, painting
  1,000 sprites that take turns between 8 images went from 3.4 ms to 0.8 ms.
- The CPU renderer draws images several times faster. On the same computer, a frame with 300 moving
  sprites in a window of 1600x1200 pixels went from 9.0 ms to 2.6 ms.
- Only one application can run at a time, as before, but it can have several windows.

### Fixed

- The CPU renderer drew narrow images too wide when they were turned and reached far outside the
  window.
- On a high-density display, text could come out at the wrong size. Size 30 was drawn
  twice as large if size 60 had been measured before the window opened.

## 0.1.0 - 2026-12-30

First public release.

### Added

- `pk.Text` and `canvas.text`. Labels use a default font, can change every
  frame, and draw on both renderers. `examples/08_text_and_hud.py` shows a
  title, score, and health label.
- `pk.load_image`, `pk.Image`, `pk.Sprite`, `pk.ResourceError`, and
  `canvas.image`. Images can be drawn, scaled, rotated, flipped, tinted, and
  cut into regions. `unload()` drops renderer copies and leaves the image
  usable.
- User guides for images and sprites, an API reference, and troubleshooting.
- Examples `05_images.py`, `06_sprites.py`, and `07_catch_the_star.py`.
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
