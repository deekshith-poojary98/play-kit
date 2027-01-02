# Getting started

## Install

Play-Kit needs Python 3.10 or newer. Use a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install play-kit-2d
```

The package is `play-kit-2d` on PyPI and is imported as `play_kit`.

> Play-Kit installs `pygame-ce` internally. If the same environment already has
> the original `pygame`, the two will conflict; keep projects in separate
> virtual environments.

## 1. Draw

```python
import play_kit as pk

app = pk.create_app(800, 600, "My first drawing")


@app.on_draw
def draw(canvas):
    canvas.background("#101820")
    canvas.circle(x=400, y=300, radius=80, fill="#00d4ff")
    canvas.rectangle(x=175, y=150, width=150, height=100, fill="#ff5733")
    canvas.circle(620, 160, 60, fill=None, outline="gold", outline_width=8)


app.start()
```

Things to know:

- Coordinates are pixels from the **top-left** corner; `y` grows downward.
- `x, y` is always the **center** of the shape.
- Colors can be names (`"gold"`, `"light blue"`), hex (`"#ff5733"`, with an
  optional alpha pair: `"#ff573380"`), or tuples (`(255, 87, 51)`).
- Outlines are drawn inside the shape's edge. `fill=None` leaves just the outline.
- Make anything see-through with `opacity=0.5` or an alpha in its color.
- Everything drawn on the `canvas` lasts one frame: `on_draw` runs every frame.

## 2. Animate

To keep a shape on screen, create it once and `add` it. Then change it in
`on_update`, which runs every frame before drawing:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Animation")
ball = app.add(pk.Circle(x=100, y=300, radius=25, fill="orange"))


@app.on_update
def update(frame):
    ball.x += 200 * frame.dt          # 200 pixels per second
    if ball.left > app.width:
        ball.right = 0                # wrap around to the left side


app.start()
```

`frame.dt` is the time in seconds since the last frame. Multiplying speeds by it
makes motion look the same on a fast or a slow computer. `frame.time` is the
time since the app started; `frame.number` counts frames from 0.

Every object has `x`, `y`, `position`, `move(dx, dy)`, `rotation` (degrees,
clockwise), `opacity`, `visible`, `layer` (higher is drawn on top), and edges
`left`, `right`, `top`, `bottom` that you can read or set.

See `examples/02_bouncing_ball.py` for bouncing off the walls.

## 3. Interact

```python
import play_kit as pk

app = pk.create_app(800, 600, "Move me")
player = app.add(pk.Rectangle(400, 300, 50, 50, fill="#00d4ff"))


@app.on_update
def update(frame):
    step = 300 * frame.dt
    if app.keyboard.is_down("left", "a"):
        player.move(-step, 0)
    if app.keyboard.is_down("right", "d"):
        player.move(step, 0)
    if app.keyboard.was_pressed("space"):
        player.rotation += 45
    if app.mouse.was_pressed("left") and player.contains(app.mouse.x, app.mouse.y):
        player.fill = "gold"


app.start()
```

- `is_down(...)` is true while any of the named keys is held.
- `was_pressed(...)` / `was_released(...)` are true only in the frame the key
  changed: use them for one-off actions like jumping or shooting.
- Key names: `"a"`–`"z"`, `"0"`–`"9"`, `"space"`, `"enter"`, `"escape"`,
  `"tab"`, `"backspace"`, arrows `"left" "right" "up" "down"`, `"shift"`,
  `"ctrl"`, `"alt"`, `"f1"`–`"f12"`, and more. A misspelled name raises an error
  suggesting the right one.
- The mouse: `app.mouse.x`, `app.mouse.y`, `is_down("left" | "middle" | "right")`.

### Buttons

A `pk.ClickArea` is an invisible rectangle that notices the mouse. Put it on top of
whatever it stands for (needs Play-Kit 0.2.0):

```python
import play_kit as pk

app = pk.create_app(800, 600, "Button")
board = app.add(pk.ClickArea(400, 300, 800, 600))
button = app.add(pk.Rectangle(400, 300, 200, 60, fill="royalblue"))
area = app.add(pk.ClickArea(400, 300, 200, 60))


@app.on_update
def update(frame):
    button.fill = "cornflowerblue" if area.hovered else "royalblue"
    if area.was_clicked():
        print("Start!")
    if board.was_pressed():
        app.add(pk.Circle(app.mouse.x, app.mouse.y, 10, fill="gold"))


app.start()
```

- `hovered` is true while the pointer is over the area.
- `was_pressed()` is true in the frame the mouse button goes down on it.
- `was_clicked()` is true when the button also comes up on it. Players can change their mind
  by moving away first.
- `is_down()` stays true until the button comes up, even outside the area: use it for
  dragging.

Only the area on top gets the mouse, so a click on the button above never reaches the
board. Higher layers are on top, then whatever was added last. To stop clicks from going
through a panel, give the panel an area too, even if you never ask it anything.
`app.mouse.was_pressed()` still reports every press, wherever it is.

In a `pk.Group`, areas move, turn, and hide with everything else, and they follow the
camera. See `examples/13_buttons_and_clicks.py`.

### Look around with the mouse

`app.mouse.dx` and `app.mouse.dy` are how far the mouse moved since the last frame.
Set `app.mouse.locked = True` to hide the pointer and hold it in the window, so that
a player can turn without ever reaching an edge:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Turn")
app.mouse.locked = True
needle = app.add(pk.Line(400, 300, 400, 150, thickness=6, color="gold"))


@app.on_update
def update(frame):
    needle.rotation += app.mouse.dx * 0.3
    if app.keyboard.was_pressed("escape"):
        app.mouse.locked = False


app.start()
```

Always offer a key that unlocks it.

### Rules that must not depend on the frame rate

Multiplying by `frame.dt` is enough for simple movement. Jumps, collisions, and
anything you want to test exactly are safer in `on_fixed_update`. It runs 60 times a
second on every computer, and `frame.dt` is always the same:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Jump")
player = app.add(pk.Rectangle(400, 500, 40, 40, fill="gold"))
speed = 0.0


@app.on_fixed_update
def step(frame):
    global speed
    if app.keyboard.was_pressed("space") and player.bottom >= 520:
        speed = -600.0
    speed += 1500 * frame.dt
    player.y += speed * frame.dt
    if player.bottom > 520:
        player.bottom, speed = 520, 0.0


app.start()
```

A key press reaches exactly one step, so `was_pressed` works here too. Use
`pk.create_app(fixed_rate=120)` for another rate. If the display is faster than the
steps, `app.fixed_progress` says how far time has moved toward the next one, for
drawing things between their last two positions.

## 4. Images and sprites

```python
import play_kit as pk

app = pk.create_app(800, 600, "Sprite")
pixels = bytes([40, 160, 255, 255]) * (24 * 24)
player = app.add(pk.Sprite(pk.Image.from_bytes(pixels, 24, 24), 400, 300, scale=3))


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        player.x += 200 * frame.dt


app.start()
```

`pk.load_image("player.png")` loads a file. `canvas.image(image, x, y)` draws an
image for one frame. A `Sprite` stays on screen and can move, rotate, scale, and
flip. Details are in [Images and sprites](images-and-sprites.md).

## 5. Text

```python
import play_kit as pk

app = pk.create_app(800, 600, "Score")
score = app.add(pk.Text("Score: 0", 0, 0, size=28))
score.left = 20
score.top = 20


@app.on_update
def update(frame):
    score.text = f"Score: {frame.number}"
    score.left = 20
    score.top = 20


app.start()
```

`x` and `y` are the center of the text box, like every other object. For a HUD,
set `left` and `top`. After changing `text`, set them again if the label should
stay pinned. `canvas.text("Hello", 400, 300)` draws text for one frame.
Details are in [Text](text.md).

## Which renderer am I using?

Play-Kit draws on the GPU when your computer has a working graphics driver and
falls back to a CPU renderer otherwise, with a warning. To see which:

```python
import play_kit as pk

app = pk.create_app()


@app.on_start
def report():
    print(app.backend)
    app.stop()


app.start()
```

Force one with `pk.create_app(backend="cpu")` / `"gpu"`, or without changing
code: `PLAY_KIT_BACKEND=cpu python my_game.py`. Your program behaves the same
on either; only speed differs.

## Frame rate, vsync and sharp screens

`fps` (default 60) is the most frames per second you want; `vsync` (default
`True`) asks the display to pace them, which avoids tearing and stutter:

```python
import play_kit as pk

app = pk.create_app(800, 600, fps=60)                # vsync on (default)
app = pk.create_app(800, 600, vsync=False)           # as fast as possible
app = pk.create_app(800, 600, fps=None, vsync=False) # unlimited, for benchmarks
```

What you get depends on the renderer and the machine, so Play-Kit reports it
instead of promising it. After the app starts, `app.display` says what really
happened:

```python
import play_kit as pk

app = pk.create_app(800, 600)


@app.on_start
def report():
    print(app.display)  # 800x600 logical, 1600x1200 physical (x2), 60 Hz, vsync on
    app.stop()


app.start()
```

(That output is from a 2x display. `app.display.size`, `.pixel_size`,
`.pixel_scale`, `.vsync` and `.refresh_rate` are also available separately.)

- `size` is the window in the pixels you draw in. `pixel_size` is the real
  number of pixels; on a Retina or other high-density display it is larger.
  You never convert between them: positions, sizes and mouse coordinates are
  always in `size` units, and edges stay sharp.
- `vsync` is `True` only when the driver confirmed it. The GPU renderer can
  confirm it; the CPU renderer cannot, so it reports `False` and, if you left
  `vsync=True` and `fps=None`, limits itself to the refresh rate by sleeping.
- With vsync on, a window waits for the display. If the display is asleep or
  locked, the window does not advance until it wakes. For unattended runs use
  `vsync=False` or [`run_headless`](#test-your-app-without-a-window).

## If Play-Kit says pygame is the wrong one

Upstream `pygame` and `pygame-ce` both install a package called `pygame`, and
pip lets both be installed. Play-Kit needs pygame-ce and, when it finds
something else, raises a `BackendError` with the commands to fix it:

```bash
python -m pip uninstall -y pygame pygame-ce
python -m pip install pygame-ce
```

## Test your app without a window

```python
import play_kit as pk
from play_kit.testing import key_down, run_headless

app = pk.create_app(800, 600)
player = app.add(pk.Rectangle(400, 300, 50, 50))


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        player.move(300 * frame.dt, 0)


result = run_headless(app, frames=60, events={0: [key_down("right")]})
assert round(player.x) == 700
assert result.pixel(700, 300) == pk.Color.parse("white")
```

`run_headless` runs your real app loop for a fixed number of frames and renders
offscreen, so it works in CI without a display.

Drawing takes most of the time. Tests that only check what the program does run much
faster with `run_headless(app, frames=60, draw=False)` (needs Play-Kit 0.2.0). Everything
else happens as usual, but `on_draw` functions do not run and there are no pixels to look at.
