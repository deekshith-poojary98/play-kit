# API reference

This page lists the public names exported by `play_kit`. It describes current
behavior. Design notes are in [API design](API_DESIGN.md).

Import the package as `play_kit`, usually `import play_kit as pk`.

## Application

`pk.create_app(width=800, height=600, title="Play-Kit", *, background="#111318", fps=60, backend="auto", vsync=True, fixed_rate=60, resizable=False, fullscreen=False, scaling=True)`

Returns an `Application`. `background` is any [color](#colors). `backend` is
`"auto"`, `"gpu"`, or `"cpu"`. `fps=None` means no frame-rate cap.
`fixed_rate` is how many times a second `on_fixed_update` functions run, from 1 to
1000. `resizable`, `fullscreen`, and `scaling` are explained in
[Input and the window](input-and-window.md#fullscreen-and-resizing).

| Member | Meaning |
|---|---|
| `app.start()` | Open the window and run until it closes or `app.stop()` |
| `app.stop()` | Ask the loop to finish the current frame and shut down |
| `app.add(obj)` | Keep a visual on screen and return it |
| `app.remove(obj)` | Stop drawing a visual |
| `app.camera` | Which part of the world is on screen. See [Camera](#camera-and-groups) |
| `app.music` | The [music](#sound-and-music) player |
| `app.sound_volume` | How loud all sounds are, from 0 to 1 |
| `app.scene` | The current `Scene`. Assign a new scene to switch |
| `app.width`, `app.height` | Canvas size in logical pixels. It follows the window with `scaling=False` |
| `app.fullscreen` | Whether the program fills the display. Set it at any time |
| `app.minimize()`, `app.maximize()` | Like the buttons of the window |
| `app.icon` | The picture for the program: an image or a path |
| `app.screenshot(path)` | Save the picture of this frame as `.png`, `.jpg`, or `.bmp` |
| `app.keyboard`, `app.mouse` | Current input |
| `app.gamepad`, `app.gamepads` | The first gamepad, and all of them. See [Gamepads](#gamepads) |
| `app.fixed_progress` | How far time has moved from the last fixed update toward the next, from 0 to 1 |
| `app.backend` | Which renderer is drawing, and why |
| `app.display` | Actual size, pixel scale, vsync, and refresh rate after start |

Hooks are decorators. The callback argument is optional:

| Hook | Called |
|---|---|
| `@app.on_start` | Once, after the window opens |
| `@app.on_fixed_update` | `fixed_rate` times a second, before `on_update`. Receives a `Frame` whose `dt` never changes |
| `@app.on_update` | Every frame, before drawing. Receives a `Frame` |
| `@app.on_draw` | Every frame. Receives a `Canvas` |
| `@app.on_key_press`, `@app.on_key_release` | For every key that goes down or comes up. Receives its name |
| `@app.on_text` | When text is typed. Receives the text |
| `@app.on_mouse_press`, `@app.on_mouse_release` | For every mouse button. Receives a `MouseEvent` |
| `@app.on_mouse_move`, `@app.on_mouse_wheel` | For every movement, and every turn of the wheel. Receives a `MouseEvent` |
| `@app.on_gamepad_press`, `@app.on_gamepad_release` | For every gamepad button. Receives a `GamepadEvent` |
| `@app.on_resize` | After `app.width` or `app.height` changed |
| `@app.on_stop` | Once, during shutdown |

A `MouseEvent` has `x`, `y`, `button`, `dx`, `dy`, `wheel`, and `wheel_x`. A `GamepadEvent` has
`gamepad` and `button`. Input functions run before the updates of the frame, in the order in
which things happened.

`Frame` has `dt` (seconds since the previous frame), `time` (seconds since
start), and `number` (frame count from 0).

One frame may run the fixed updates several times, or not at all. A key press, a
button press, or a mouse movement reaches exactly one of them. Below ten frames a
second, fixed updates run slower than real time.

One window per process. Starting a second window raises `pk.LifecycleError`.

## Canvas

The canvas is valid only inside `on_draw`. Each call draws for the current frame
and returns the object it drew.

| Method | Result |
|---|---|
| `canvas.background(color)` | Set this frame's background |
| `canvas.circle(x, y, radius=20, *, fill="white", outline=None, outline_width=2, opacity=1)` | Circle centered on `(x, y)` |
| `canvas.rectangle(x, y, width=40, height=40, *, fill="white", outline=None, outline_width=2, corner_radius=0, rotation=0, opacity=1, anchor="center")` | Rectangle at `(x, y)` |
| `canvas.line(x1, y1, x2, y2, *, thickness=2, color="white", opacity=1)` | Straight line between two points |
| `canvas.ellipse(x, y, width=60, height=40, *, fill="white", outline=None, outline_width=2, rotation=0, opacity=1, anchor="center")` | Ellipse at `(x, y)` |
| `canvas.polygon(points, *, fill="white", outline=None, outline_width=2, rotation=0, opacity=1)` | Shape with straight edges between the points |
| `canvas.arc(x, y, radius=20, start=0, end=90, *, thickness=2, color="white", opacity=1)` | Part of a ring, or a slice with `thickness=None` |
| `canvas.curve(points, *, smooth=True, thickness=2, color="white", opacity=1)` | Line through several points |
| `canvas.image(image, x=0, y=0, *, width=None, height=None, scale=None, tint="white", brightness=1, flash=0, flash_color="white", flip_x=False, flip_y=False, smooth=True, rotation=0, opacity=1, anchor="center")` | Image or path at `(x, y)` |
| `canvas.text(text, x=0, y=0, *, size=24, font=None, color="white", align="center", rotation=0, opacity=1, anchor="center")` | Text at `(x, y)` |
| `canvas.draw(*objects)` | Draw existing visuals once |
| `with canvas.layer(layer=None, *, scroll=None):` | Put the drawings in the block between objects, or keep them on screen with `scroll=0` |
| `with canvas.clip(x, y, width, height):` | Draw only inside a rectangle |

`x, y` is the center. Coordinates are pixels from the top-left, and `y` grows downward.
With `anchor`, it is another point of the drawing: `"top_left"`, `"top"`, `"top_right"`,
`"left"`, `"right"`, `"bottom_left"`, `"bottom"`, or `"bottom_right"`.

## Shapes, lines, and sprites

`pk.Circle(x, y, radius=20, *, fill="white", outline=None, outline_width=2, opacity=1, visible=True, layer=0)`

`pk.Rectangle(x, y, width=40, height=40, *, fill="white", outline=None, outline_width=2, corner_radius=0, rotation=0, opacity=1, visible=True, layer=0)`

`pk.Ellipse(x, y, width=60, height=40, *, fill="white", outline=None, outline_width=2, rotation=0, opacity=1, visible=True, layer=0)`

`pk.Polygon(points, *, fill="white", outline=None, outline_width=2, rotation=0, opacity=1, visible=True, layer=0)`

`pk.Arc(x, y, radius=20, start=0, end=90, *, thickness=2, color="white", rotation=0, opacity=1, visible=True, layer=0)`

`pk.Curve(points, *, smooth=True, thickness=2, color="white", rotation=0, opacity=1, visible=True, layer=0)`

`pk.Line(x1, y1, x2, y2, *, thickness=2, color="white", rotation=0, opacity=1, visible=True, layer=0)`

`pk.Sprite(image, x=0, y=0, *, width=None, height=None, scale=None, tint="white", brightness=1, flash=0, flash_color="white", flip_x=False, flip_y=False, smooth=True, rotation=0, opacity=1, visible=True, layer=0)`

Every visual has `x`, `y`, `position`, `move(dx, dy)`, `rotation` (degrees,
clockwise), `opacity`, `visible`, `layer`, and edges `left`, `right`, `top`,
`bottom`. Higher `layer` values are drawn later. `contains(x, y)` tests whether
a point is inside the object. Rectangles and sprites include rotation.

`fill=None` draws only the outline. Outlines are drawn inside the edge.

A line's `x` and `y` are its middle, so it moves like everything else. `start` and
`end` are its two points. Setting one leaves the other in place. `length` is the
distance between them. The ends are flat.

Polygons, arcs, and curves are described in [Shapes, clipping, and overlaps](shapes.md).

| Call | Meaning |
|---|---|
| `obj.overlaps(other, *, pixels=False)` | Whether two objects cover a common part. Touching is not enough |
| `obj.overlapping(objects, *, pixels=False)` | Those in a group, scene, or list that overlap `obj` |
| `pk.find_overlaps(first, second=None, *, pixels=False)` | All overlapping pairs between two collections, or within one |

Sprite sizing is described in [Images and sprites](images-and-sprites.md).

## Camera and groups

| Member of `app.camera` | Meaning |
|---|---|
| `x`, `y`, `position` | The world position in the middle of the window |
| `move(dx, dy)` | Shift the view |
| `zoom` | From 0.01 to 100. 2 is twice as large |
| `bounds` | `(left, top, right, bottom)` that the view stays inside, or `None` |
| `follow(target, *, smoothing=0)` | Keep an object in the middle. `None` stops |
| `shake(size=10, seconds=0.3)` | Shake the picture |
| `to_world(x, y)`, `to_screen(x, y)` | Convert between the window and the world |
| `left`, `right`, `top`, `bottom`, `width`, `height` | The visible part of the world. Read only |
| `reset()` | Back to the start |

`pk.Group(*objects, x=0, y=0, scale=1, scroll=1, clip=None, rotation=0, opacity=1, visible=True, layer=0)`

A group moves, turns, scales, fades, and hides its objects as one. Their positions are
relative to it. `scroll` is how much the camera matters: 0 stays on screen.
`clip` is the `(x, y, width, height)` that shows, relative to the group. `add`,
`remove`, `clear`, `len`, `in`, and looping work as they do for a scene. Details are in
[Camera, groups, and layers](camera-and-groups.md).

## Text

`pk.Text(text, x=0, y=0, *, size=24, font=None, color="white", align="center", rotation=0, opacity=1, visible=True, layer=0)`

`text` and `font` can be changed later. `size` is the font size in pixels. `align` is
`"left"`, `"center"`, or `"right"`. Details are in [Text](text.md).

| Call | Meaning |
|---|---|
| `pk.load_font(path, *, smooth=True)` | Load a TrueType or OpenType file |
| `pk.Font.from_image(image, characters, width, height, *, spacing=1, smooth=False)` | Letters from a picture, in cells of one size |
| `font.supports(text)` | Whether the font has every letter |

`font` is a `pk.Font`, a path, or `None` for the default font.

## Images

| Call | Result |
|---|---|
| `pk.load_image(path, *, cache=True)` | Load a file. The same live file returns the same `Image` |
| `pk.Image.from_bytes(pixels, width, height, *, premultiplied=False)` | Image from RGBA bytes. The input is copied |
| `image.width`, `image.height`, `image.size` | Pixel size |
| `image.region(x, y, width, height)` | Shared view of a rectangle |
| `image.update(pixels, *, premultiplied=False)` | Replace the pixels. Images shared by `load_image` refuse it |
| `image.save(path)` | Write a `.png`, `.jpg`, or `.bmp` file |
| `image.unload()` | Drop renderer copies. The image stays usable |

`pk.Image()` raises `TypeError`. Create images with `load_image` or
`Image.from_bytes`.

## Sound and music

| Call | Meaning |
|---|---|
| `pk.load_sound(path)` | Load a WAV, OGG, or MP3 file as a `Sound` |
| `pk.Sound.from_samples(samples, *, rate=44100)` | A sound from numbers between -1 and 1 |
| `sound.play(*, volume=1, pan=0, loop=False, fade_in=0)` | Play it, and return a `Playback` |
| `sound.stop(*, fade_out=0)` | Stop every playback of this sound |
| `sound.seconds` | Its length |
| `playback.volume`, `playback.pan`, `playback.paused` | Change a sound while it plays |
| `playback.playing`, `playback.stop(*, fade_out=0)` | Whether it still plays, and how to end it |
| `app.music.play(path, *, loop=True, fade_in=0)` | Play a music file instead of the current one |
| `app.music.stop(*, fade_out=0)` | End the music |
| `app.music.volume`, `app.music.paused`, `app.music.playing` | Control the music |

Sounds can only be played while the application runs; otherwise `play` raises
`LifecycleError`. Details are in [Sound and music](sound.md).

A missing file raises `pk.ResourceError`, which is also a `FileNotFoundError`.

## Input

`app.keyboard.is_down(*keys)` is true while any named key is held.
`was_pressed` and `was_released` are true only on the frame the key changed.

`app.keyboard.typed` is the text typed in this frame. `was_typed(*keys)` is like `was_pressed`,
and true again and again while a key is held. `app.keyboard.composing` is unfinished text of an
input method. See [Typed text](input-and-window.md#typed-text).

Key names include `"a"` to `"z"`, `"0"` to `"9"`, `"space"`, `"enter"`,
`"escape"`, `"tab"`, `"backspace"`, `"left"`, `"right"`, `"up"`, `"down"`,
`"shift"`, `"ctrl"`, `"alt"`, and `"f1"` to `"f12"`. An unknown name raises
`pk.InputError` with a suggestion.

`app.mouse.x`, `app.mouse.y`, and `app.mouse.position` are in logical pixels.
Mouse buttons are `"left"`, `"middle"`, and `"right"`.

| Member | Meaning |
|---|---|
| `app.mouse.dx`, `app.mouse.dy` | Movement since the last frame |
| `app.mouse.wheel`, `app.mouse.wheel_x` | How far the wheel turned since the last frame. Up and right are positive |
| `app.mouse.locked` | `True` hides the pointer and holds it in the window. `x` and `y` stand still, and `dx` and `dy` have no limit |
| `app.mouse.visible` | `False` hides the pointer but lets it move freely |

Both can be set before the app starts, and at any time while it runs.

### Gamepads

`app.gamepad` is the gamepad that was connected first. Without one, nothing is pressed.
`app.gamepads` is a tuple of all of them.

| Member | Meaning |
|---|---|
| `is_down(*buttons)`, `was_pressed(*buttons)`, `was_released(*buttons)` | Like the keyboard. The button names are in [Gamepads](input-and-window.md#gamepads) |
| `left_stick`, `right_stick` | `(x, y)` from -1 to 1. Right and down are positive |
| `left_trigger`, `right_trigger` | From 0 to 1 |
| `rumble(strength=1, seconds=0.3)` | Shake it, if it can |
| `name`, `connected` | What it is, and whether it is there |

### Clickable areas

`pk.ClickArea(x, y, width, height, *, rotation=0, visible=True, layer=0)`

An invisible object that notices the mouse. It gets the mouse only while it is on screen and
no other area is on top of it. An area inside a hidden or fully transparent group is not on
screen.

| Member | Meaning |
|---|---|
| `hovered` | The pointer is over the area |
| `was_pressed(button="left")` | The button went down on the area in this frame |
| `is_down(button="left")` | A button that went down on the area is still held, wherever the pointer is |
| `was_clicked(button="left")` | In this frame the button came up on the area where it went down |

A click counts where the area was in the last picture, which is what the player saw. A locked
mouse points at nothing.

## Colors

A color may be a name (`"gold"`, `"light blue"`), a hex string (`"#f80"`,
`"#ff8800"`, or with alpha `"#ff880080"`), or a tuple `(r, g, b)` or
`(r, g, b, a)` with channels from 0 to 255.

`pk.Color.parse(value)` returns a `pk.Color`. Invalid colors raise
`pk.ColorError`.

## Errors

`pk.PlayKitError` is the base. `ColorError` and `InputError` are also
`ValueError`. `BackendError` and `LifecycleError` are also `RuntimeError`.
`ResourceError` is also `OSError`. A missing image file is also a
`FileNotFoundError`.

Invalid numbers raise `ValueError` or `TypeError` when they are set, not later
when the frame is drawn.

## Testing

`play_kit.testing` is provisional and may change before 1.0.

```python
import play_kit as pk
from play_kit.testing import key_down, run_headless

app = pk.create_app(800, 600)
ball = app.add(pk.Circle(100, 300, 25, fill="orange"))


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        ball.x += 180 * frame.dt


result = run_headless(app, frames=60, backend="cpu", events={0: [key_down("right")]})
print(round(ball.x), result.pixel(280, 300))
```

`run_headless(app, *, frames, dt=1/60, backend="cpu", events=None, pixel_scale=1, draw=True)`

It runs the app for a fixed number of frames with no window. `draw=False` paints nothing and
skips `on_draw` functions, which is much faster. The result then has no pixels. While the
mouse is locked, send `mouse_move_by(dx, dy)` instead of `mouse_move(x, y)`.

Events for `events`: `key_down`, `key_up`, `type_text`, `compose_text`, `mouse_move`,
`mouse_move_by`, `mouse_down`, `mouse_up`, `mouse_wheel`, `gamepad_connect`,
`gamepad_disconnect`, `gamepad_down`, `gamepad_up`, `gamepad_stick` (a list of events),
`gamepad_trigger`, and `resize_window`.
