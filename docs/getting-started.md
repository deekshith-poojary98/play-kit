# Getting started

## Install

Play-Kit needs Python 3.10 or newer. Use a virtual environment:

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install play-kit
```

Until the first release is on PyPI, install from a checkout:
`pip install -e path/to/play-kit`.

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
