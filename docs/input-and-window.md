# Input and the window

[Getting started](getting-started.md) explains keys, the mouse, and buttons on screen. This page
covers the rest: the wheel, typed text, events, gamepads, touch, files, the clipboard, fullscreen,
and screenshots. It needs Play-Kit 0.2.0. For text fields that are ready to use, see
[Buttons, text fields, and windows](interface.md).

## The mouse wheel

`app.mouse.wheel` is how far the wheel turned since the last frame. Up, away from you, is
positive, and one notch is 1. Touchpads report parts of a notch. `app.mouse.wheel_x` is for
scrolling sideways.

```python
import play_kit as pk

app = pk.create_app(800, 600, "Zoom")
app.add(pk.Circle(400, 300, 50, fill="orange"))


@app.on_update
def update(frame):
    zoom = app.camera.zoom * 1.1**app.mouse.wheel
    app.camera.zoom = min(max(zoom, 0.2), 5)


app.start()
```

## Typed text

Keys and text are different things. `app.keyboard.was_pressed("a")` is about a key.
`app.keyboard.typed` is what the player wrote with it, with capitals, accents, and the letters
of any language:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Your name")
label = app.add(pk.Text("", 400, 300, size=40))
name = ""


@app.on_update
def update(frame):
    global name
    if label.font.supports(app.keyboard.typed):
        name += app.keyboard.typed
    if app.keyboard.was_typed("backspace"):
        name = name[:-1]
    label.text = name + "|"


app.start()
```

- `was_typed` is true when a key goes down, and again and again while it is held. Use it for
  editing keys.
- `font.supports(text)` tells whether a font has all letters. The default font has only the
  Basic Latin ones, and showing others raises an error. Load a [font file](text.md) for more.
- `composing` is unfinished text, for languages such as Japanese and Chinese. Show it after the
  name if your font supports it. The finished text arrives in `typed`.

## Every event, in order

The update functions see the state of the keys and buttons once a frame. That is enough for
most games. To get every single change, in the order in which it happened, use these hooks:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Events")


@app.on_key_press
def key(name):
    if name == "escape":
        app.stop()


@app.on_mouse_press
def press(event):
    app.add(pk.Circle(event.x, event.y, 10, fill="gold"))


app.start()
```

| Hook | The function receives |
|---|---|
| `on_key_press`, `on_key_release` | The name of the key |
| `on_text` | The typed text |
| `on_mouse_press`, `on_mouse_release` | An event with `button`, `x`, and `y` |
| `on_mouse_move` | An event with `x`, `y`, `dx`, and `dy`. It can come many times in one frame |
| `on_mouse_wheel` | An event with `wheel` and `wheel_x` |
| `on_gamepad_press`, `on_gamepad_release` | An event with `gamepad` and `button` |
| `on_joystick_press`, `on_joystick_release` | An event with `joystick` and `button`, a number |
| `on_touch_press`, `on_touch_move`, `on_touch_release` | A touch with `finger`, `x`, `y`, `dx`, and `dy` |

They run before the update functions of the frame. Every press gets a release: when the window
loses the focus, whatever is held is let go.

## Gamepads

`app.gamepad` is the gamepad that was connected first. It is always there. Without a real one,
nothing is pressed and the sticks rest, so you need no special case:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Gamepad")
ship = app.add(pk.Circle(400, 300, 20, fill="cyan"))


@app.on_update
def update(frame):
    x, y = app.gamepad.left_stick
    ship.move(x * 300 * frame.dt, y * 300 * frame.dt)
    if app.gamepad.was_pressed("a"):
        app.gamepad.rumble(0.5, 0.2)


app.start()
```

The buttons are `"a"`, `"b"`, `"x"`, `"y"`, the direction pad `"up"`, `"down"`, `"left"`,
`"right"`, and `"left_shoulder"`, `"right_shoulder"`, `"left_trigger"`, `"right_trigger"`,
`"left_stick"`, `"right_stick"`, `"start"`, `"back"`, and `"guide"`. The triggers are also
numbers from 0 to 1: `app.gamepad.left_trigger`.

For several players, `app.gamepads` has all connected gamepads. They can be connected and
unplugged while the game runs.

### Wheels, flight sticks, and unknown gamepads

Controllers whose layout the system library does not know are in `app.joysticks`. Their buttons and
axes only have numbers, counted from 0, and every device orders them in its own way. So let the
player choose: wait for `on_joystick_press`, and remember `event.button`.

```python
import play_kit as pk

app = pk.create_app(800, 600, "Joystick")
car = app.add(pk.Rectangle(400, 500, 40, 70, fill="red"))


@app.on_update
def update(frame):
    for stick in app.joysticks:
        if stick.axes:
            car.x += stick.axes[0] * 300 * frame.dt


app.start()
```

## Touch screens

The first finger also moves and presses the mouse, so a program that only knows the mouse works on a
touch screen. For several fingers, use `app.touches`, the fingers that are down now, and the touch
hooks:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Fingers")


@app.on_draw
def draw(canvas):
    for touch in app.touches:
        canvas.circle(touch.x, touch.y, 50, fill="gold")


app.start()
```

## The pointer

`app.mouse.pointer = "hand"` changes its shape. The names are `"arrow"`, `"hand"`, `"text"`,
`"cross"`, `"wait"`, `"move"`, `"no"`, `"resize_across"`, and `"resize_down"`. An image makes a pointer
of your own, and `pk.Pointer(image, x, y)` says which of its pixels is the tip.

## The clipboard, files, and closing

```python
import play_kit as pk

app = pk.create_app(800, 600, "Notes")
note = app.add(pk.Text("Drop a picture here", 400, 300, size=30, wrap=700))
saved = True


@app.on_file_drop
def drop(path):
    global saved
    if path.suffix in (".png", ".jpg"):
        app.add(pk.Sprite(path, 400, 300))
        saved = False


@app.on_key_press
def key(name):
    if name == "c" and app.keyboard.is_down("ctrl", "meta"):
        app.clipboard = note.text


@app.on_close
def closing():
    if not saved:
        note.text = "Press Escape to leave without saving"
        return False


app.start()
```

- `app.clipboard` is the text that was copied last, in any program. Assign a string to copy it.
- `on_file_drop` runs for every file or folder that is dragged onto the window, with its
  `pathlib.Path`.
- `on_close` runs when the player closes the window. If it returns `False`, the window stays open.
  `app.stop()` ends the program without asking.

## Fullscreen and resizing

```python
import play_kit as pk

app = pk.create_app(800, 600, "Fullscreen", resizable=True)


@app.on_key_press
def key(name):
    if name == "f":
        app.fullscreen = not app.fullscreen


app.start()
```

Nothing else has to change. The canvas stays 800 x 600, the picture is made as large as fits,
and mouse positions are converted. Black bars fill the rest when the shapes differ. Shapes and
text are drawn at the full sharpness of the display. `create_app(..., fullscreen=True)` starts
that way.

Tools and editors often want more room instead of a larger picture. With `scaling=False` the
canvas gets the size of the window:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Editor", resizable=True, scaling=False)
status = app.add(pk.Rectangle(400, 585, 800, 30, fill="#2b3a4d"))


@app.on_resize
def place():
    status.width = app.width
    status.x = app.width / 2
    status.bottom = app.height


app.start()
```

While the player drags the edge of the window, the system may hold the program up. The picture
then adapts when the mouse is released.

`app.minimize()` and `app.maximize()` do what the buttons of the window do.

Your program has the icon of Play-Kit in the Dock or the taskbar. To show your own, give `app.icon` an
image or a path:

```py
app.icon = "icon.png"
```

## Screenshots

`app.screenshot("picture.png")` saves the picture of the current frame, at the end of that frame.
`.png`, `.jpg`, and `.bmp` files work. To save one image, use `image.save("picture.png")`.
