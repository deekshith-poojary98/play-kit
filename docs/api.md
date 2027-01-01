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
| `app.music` | The [music](#sound-and-music) player, a `pk.Music` |
| `app.sound_volume` | How loud all sounds are, from 0 to 1 |
| `app.scene` | The current `Scene`. Assign a new scene to switch |
| `app.width`, `app.height` | Canvas size in logical pixels. It follows the window with `scaling=False` |
| `app.fullscreen` | Whether the program fills the display. Set it at any time |
| `app.minimize()`, `app.maximize()` | Like the buttons of the window |
| `app.icon` | The picture for the program in the Dock or the taskbar: an image or a path. Until you set one, it is `None` and the program has the icon of Play-Kit |
| `app.effect` | An [effect](#effects) for the whole picture, or `None` |
| `app.fade_to(scene, seconds=0.6, *, color="black")` | Switch to another scene through a color |
| `app.after`, `app.every`, `app.glide` | See [Scenes and time](#scenes-and-time) |
| `app.focus` | The [control](#controls) that gets the keys, or `None` |
| `app.clipboard` | The text that was copied last. Assign a string to copy it |
| `app.open_window(width=400, height=300, title="Play-Kit", *, background="#111318", resizable=False, scaling=True)` | One more window. See [Windows](#windows) |
| `app.windows` | The open ones |
| `app.screenshot(path)` | Save the picture of this frame as `.png`, `.jpg`, or `.bmp` |
| `app.keyboard`, `app.mouse` | Current [input](#input): a `pk.Keyboard` and a `pk.Mouse` |
| `app.gamepad`, `app.gamepads` | The first gamepad, and all of them. See [Gamepads](#gamepads) |
| `app.joysticks` | Controllers whose layout is unknown |
| `app.touches` | The fingers on a touch screen |
| `app.fixed_progress` | How far time has moved from the last fixed update toward the next, from 0 to 1 |
| `app.backend` | Which renderer is drawing, and why: a `pk.BackendInfo` with `kind`, `name`, `device`, `hardware_accelerated`, `requested`, and `reason` |
| `app.display` | Actual size, pixel scale, vsync, and refresh rate after start, as a `pk.DisplayInfo` |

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
| `@app.on_joystick_press`, `@app.on_joystick_release` | For every button of a joystick. Receives a `JoystickEvent` |
| `@app.on_touch_press`, `@app.on_touch_move`, `@app.on_touch_release` | For every finger. Receives a `Touch` |
| `@app.on_file_drop` | For every file dragged onto the window. Receives its `pathlib.Path` |
| `@app.on_close` | When the player closes the window. `return False` keeps it open |
| `@app.on_resize` | After `app.width` or `app.height` changed |
| `@app.on_stop` | Once, during shutdown |

A `MouseEvent` has `x`, `y`, `button`, `dx`, `dy`, `wheel`, and `wheel_x`. A `GamepadEvent` has
`gamepad` and `button`, a `JoystickEvent` has `joystick` and `button`, and a `Touch` has `finger`,
`x`, `y`, `dx`, and `dy`. Input functions run before the updates of the frame, in the order in
which things happened.

`Frame` has `dt` (seconds since the previous frame), `time` (seconds since
start), and `number` (frame count from 0).

One frame may run the fixed updates several times, or not at all. A key press, a
button press, or a mouse movement reaches exactly one of them. Below ten frames a
second, fixed updates run slower than real time.

One application per process. Starting a second one raises `pk.LifecycleError`.

## Scenes and time

`pk.Scene(*objects, behind=None)`

A scene has `add`, `remove`, `clear`, `len`, `in`, and looping. `behind` is another scene that shows
under it, but stands still. It has its own hooks: `on_update`, `on_fixed_update`, `on_draw`, all input
hooks from above, and `on_enter` and `on_leave`, for when it comes on screen and goes. They run after
those of the app, and only while `app.scene` is this scene.

These work on the app and on every scene. Those of a scene stand still while it is not on screen:

| Call | Meaning |
|---|---|
| `after(seconds, function)` | Run a function once. Returns a `pk.Timer` |
| `every(seconds, function)` | Run it again and again. Returns a `pk.Timer` |
| `glide(obj, seconds, *, ease="smooth", delay=0, repeat=False, back=False, then=None, **targets)` | Change attributes little by little. Returns a `pk.Glide` |

A `Timer` has `cancel()`, `active`, and `remaining`. A `Glide` has `cancel()`, `finish()`, and
`active`. `ease` is `"smooth"`, `"steady"`, `"speed_up"`, `"slow_down"`, `"overshoot"`, `"bounce"`, or
a function. Details are in [Scenes and time](scenes-and-time.md).

## Windows

`app.open_window` returns a `pk.SideWindow`. It has the members and hooks of the application that are
about one window: `add`, `scene`, `camera`, `mouse`, `keyboard`, `on_update`, `on_draw`, and so on.
`is_open` tells whether it is there, and `close()` closes it. Sound, music, and gamepads belong to the
application. See [More windows](interface.md#more-windows).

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
| `with canvas.glow():` | Add the colors to the picture, like light, instead of covering it |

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

All of these, text, particles, and tile maps also take `glow=False`. With `True`, the color is added to
what is behind, like light. `pk.Sprite` also takes `effect=None`, an [effect](#effects).
`pk.Shape` is the base of circles, rectangles, ellipses, and polygons, and `pk.Visual` the base of
everything that can be added to a scene.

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

`pk.Text(text, x=0, y=0, *, size=24, font=None, color="white", align="center", wrap=None, rotation=0, opacity=1, visible=True, layer=0, glow=False)`

`wrap` is the largest width, in pixels: longer lines break between words. `text` and `font` can be changed later. `size` is the font size in pixels. `align` is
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
| `pk.Image.blank(width, height, color=None)` | An empty image to draw on. Without a color it is transparent |
| `with image.draw() as canvas:` | Draw into it, with everything a canvas can do |
| `image.width`, `image.height`, `image.size` | Pixel size |
| `image.grid(columns, rows)` | Cut a sheet into a list of images, row by row |
| `image.region(x, y, width, height)` | Shared view of a rectangle |
| `image.update(pixels, *, premultiplied=False)` | Replace the pixels. Images shared by `load_image` refuse it |
| `image.save(path)` | Write a `.png`, `.jpg`, or `.bmp` file |
| `image.unload()` | Drop renderer copies. The image stays usable |

`pk.Image()` raises `TypeError`. Create images with `load_image`, `Image.blank`, or
`Image.from_bytes`.

### Animations

`pk.Animation(images, *, fps=12, repeat=True)` has `images`, `fps`, `repeat`, `seconds`, and
`image_at(seconds)`. Sprites play it:

| Member of `pk.Sprite` | Meaning |
|---|---|
| `play(animation, *, then=None, restart=False)` | Show its pictures. `then` is the animation that follows |
| `animation`, `finished` | What is playing, and whether it has reached its end |

### Particles

`pk.Particles(x, y, *, rate=0, lifetime=(0.4, 0.8), speed=(40, 160), direction=0, spread=360, gravity=0, size=(6, 0), colors=("white",), image=None, spin=0, fade=True, most=1000, seed=None, opacity=1, visible=True, layer=0, glow=False)`

`burst(count)` lets many go at once, `clear()` removes all, and `count` is how many there are. The
options are explained in [Animation, particles, and effects](animation-and-effects.md#particles). With
a `seed`, they fly the same way every time.

### Effects

`pk.Effect(code, **values)`

GLSL with the function `vec4 effect(vec2 at)`, for `app.effect` or `sprite.effect`. The values are
attributes that can change at any time. Only the GPU renderer runs it. See
[Effects for the graphics card](animation-and-effects.md#effects-for-the-graphics-card).

## Tile maps

`pk.TileMap(rows, tiles, *, tile_size=32, solid=(), platforms=(), x=None, y=None, smooth=True, rotation=0, opacity=1, visible=True, layer=0, glow=False)`

| Member | Meaning |
|---|---|
| `level[column, row]` | The key of one tile. Can be assigned |
| `columns`, `rows`, `tile_size`, `tiles` | Size, and what every key looks like |
| `find(key)` | The centers of all tiles with this key |
| `move_object(obj, dx, dy)` | Move an object, but not into solid tiles. Returns a `pk.Blocked` with `left`, `right`, `top`, and `bottom` |
| `place_at(x, y)`, `center_of(column, row)` | Convert between places and tiles |
| `is_solid(column, row)`, `set_tile(key, look)`, `lines()` | Ask, change a look, and get the text back |

`pk.load_level(path, part="main", *, layer=0)` loads a level of the
[level editor](tile-maps.md#the-level-editor). `part` is `"back"`, `"main"`, or `"front"`.

## Physics

`pk.Physics(gravity=900)`

| Member | Meaning |
|---|---|
| `add(obj, *, fixed=False, solid=True, turns=True, bounce=0, friction=0.5, density=1, gravity=1)` | Let an object take part. Returns its `pk.Body` |
| `step(dt)` | Move time forward. Call it in `on_fixed_update` |
| `physics[obj]`, `remove(*objects)`, `clear()` | Find a body, and take objects out |
| `gravity` | `(x, y)`. A number is straight down |
| `pin`, `rope`, `rod`, `spring` | Connect two objects. Each returns a `pk.Joint` with `ends`, `removed`, and `remove()` |
| `ignore(first, second)` | Let two objects pass through each other |
| `@physics.on_hit` | When two start to touch. Receives a `pk.Hit` with `first`, `second`, `x`, `y`, `speed`, and `other(obj)` |
| `look(x1, y1, x2, y2, *, ignore=())` | The first thing on a line: `(object, x, y)`, or `None` |

A `Body` has all options of `add` as attributes, and `vx`, `vy`, `velocity`, `speed`, `spin`, `mass`,
`push(dx, dy, *, at=None)`, `touching`, `on_ground`, `sleeping`, and `wake()`. Details are in
[Physics](physics.md).

## Controls

| Class | Value and hooks |
|---|---|
| `pk.Button(text, x, y, width=180, height=48, *, color, text_color, size=20, font, corner_radius=8, enabled=True, ...)` | `on_click` |
| `pk.Checkbox(text, x, y, *, checked=False, ...)` | `checked`, `on_change` |
| `pk.Slider(x, y, low=0, high=1, *, value=None, step=None, width=220, height=28, ...)` | `value`, `on_change` |
| `pk.TextField(x, y, width=260, height=42, *, text="", hint="", most=200, ...)` | `text`, `selected`, `on_change`, `on_submit` |

All have `enabled`, `hovered`, `focused`, and the members of every visual. See
[Buttons, text fields, and windows](interface.md).

## Networking

| Call | Meaning |
|---|---|
| `pk.Host(game, *, port=50500, most=16, only_here=False, findable=True)` | Let others join. Has `update()`, `send(message, *, fast=False, but=None)`, `players`, `address`, `port`, `close()`, and the hooks `on_join`, `on_leave`, and `on_message` |
| `pk.Connection(game, address, *, port=50500, name="")` | Join. Has `update()`, `send(message, *, fast=False)`, `connected`, `state`, `reason`, `delay`, `close()`, and the hooks `on_open`, `on_message`, and `on_lost` |
| `pk.GameSearch(game)` | Find hosts on the local network. Has `update()`, `found`, and `close()` |

`found` is a list of `pk.FoundGame`, with `address`, `port`, `players`, and `most`. Messages are
numbers, text, lists, dictionaries, `True`, `False`, and `None`, up to 1 MB. They are not encrypted.
Details are in [Playing over a network](networking.md).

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

| `app.mouse.pointer` | The shape of the pointer: a [name](input-and-window.md#the-pointer), an image, or a `pk.Pointer(image, x, y)` |

They can be set before the app starts, and at any time while it runs.

### Gamepads

`app.gamepad` is the gamepad that was connected first. Without one, nothing is pressed.
`app.gamepads` is a tuple of all of them. Each is a `pk.Gamepad`.

| Member | Meaning |
|---|---|
| `is_down(*buttons)`, `was_pressed(*buttons)`, `was_released(*buttons)` | Like the keyboard. The button names are in [Gamepads](input-and-window.md#gamepads) |
| `left_stick`, `right_stick` | `(x, y)` from -1 to 1. Right and down are positive |
| `left_trigger`, `right_trigger` | From 0 to 1 |
| `rumble(strength=1, seconds=0.3)` | Shake it, if it can |
| `name`, `connected` | What it is, and whether it is there |

### Joysticks

`app.joysticks` has a `pk.Joystick` for every controller whose layout is unknown. It has `name`,
`connected`, `axes` (from -1 to 1), `hats`, `button_count`, and `is_down`, `was_pressed`, and
`was_released` with the number of a button.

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
| `@area.on_click` | Runs for every click with the left button |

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
`ResourceError` and `NetworkError` are also `OSError`, and `EffectError` is also `ValueError`. A missing image file is also a
`FileNotFoundError`.

The warnings are `pk.BackendFallbackWarning` (the CPU draws instead of the GPU),
`pk.EffectsUnavailableWarning` (it draws without effects), and `pk.SoundUnavailableWarning`.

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
`gamepad_trigger`, `joystick_connect`, `joystick_disconnect`, `joystick_down`, `joystick_up`,
`joystick_axis`, `joystick_hat`, `touch_down`, `touch_move`, `touch_up`, `drop_file`, `close_window`, and
`resize_window`. `in_window(window, event)` sends an event to a window from `app.open_window`, and
`result.windows` has their pictures.
