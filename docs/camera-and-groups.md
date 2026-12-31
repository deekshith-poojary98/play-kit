# Camera, groups, and layers

A world can be larger than the window. The camera chooses which part of it you see,
groups tie objects together, and layers decide what is in front. This page needs
Play-Kit 0.2.0.

## Look around a larger world

Every application has a camera, `app.camera`. Its `x` and `y` are the point in the middle
of the window. Put objects wherever they are in the world, and move the camera:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Large world")
for i in range(20):
    app.add(pk.Rectangle(i * 150, 400, 60, 60, fill="orange"))
player = app.add(pk.Circle(100, 340, 25, fill="white"))

app.camera.bounds = (0, 0, 3000, 600)
app.camera.follow(player, smoothing=0.2)


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        player.x += 300 * frame.dt
    if app.keyboard.is_down("left"):
        player.x -= 300 * frame.dt


app.start()
```

- `follow(target, smoothing=0)` keeps an object in the middle. `smoothing` is about how
  many seconds the camera lags behind. `follow(None)` stops.
- `bounds` is `(left, top, right, bottom)`, the edges of the world. The view never goes
  past them.
- `zoom` makes everything larger (2 is twice as large) or shows more of the world (0.5).
- `shake(size, seconds)` shakes the picture, for hits and explosions.
- `reset()` returns to the start. The camera stays the same when you switch scenes, so
  use this for a menu.

The camera moves canvas drawings in the same way as objects. Set it in `on_update` or
`on_fixed_update`: a change made in `on_draw` shows in the next frame. Objects outside the
view are skipped, so large worlds cost little.

For pixel art, whole numbers for `zoom` keep all pixels the same size. Tiles that touch
can show thin gaps when the zoom gives them an uneven size. Text is sharpest at a zoom of
1, 2, 4, or 8.

## The mouse and the world

`app.mouse.x` and `app.mouse.y` are positions in the window. Once the camera has moved,
turn them into a place in the world before you compare them with objects:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Click the coin")
coin = app.add(pk.Circle(2000, 300, 30, fill="gold"))
app.camera.x = 2000


@app.on_update
def update(frame):
    if app.mouse.was_pressed("left"):
        if coin.contains(*app.camera.to_world(app.mouse.x, app.mouse.y)):
            app.remove(coin)


app.start()
```

`app.camera.to_screen(x, y)` does the opposite. `camera.left`, `right`, `top`, and `bottom`
are the world positions at the edges of the window.

## Groups

A `Group` moves, turns, scales, fades, and hides several objects as one. Positions inside
are relative to the group:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Group")
ship = pk.Group(
    pk.Rectangle(0, 0, 80, 30, fill="silver"),
    pk.Circle(20, 0, 10, fill="skyblue"),
    x=400,
    y=300,
)
app.add(ship)


@app.on_update
def update(frame):
    ship.rotation += 60 * frame.dt


app.start()
```

A group at `(0, 0)`, the default, leaves its objects where they were. `scale` and
`rotation` work around the group's position. `left`, `right`, `top`, `bottom`, `width`, and
`height` cover everything inside, and `contains(x, y)` is true on any visible object in it.

Use `add`, `remove`, and `clear` to change what is inside. An object belongs either in the
group or in the scene: added to both, it is drawn twice. `layer` orders objects within
their group, and the group as a whole has its own `layer`. Each object fades separately,
so overlapping parts show through each other when a group is half see-through.

## Scores and scenery: `scroll`

`scroll` is how much the camera matters to a group:

| `scroll` | Use |
|---|---|
| `1` | Part of the world. The default |
| `0` | Fixed on screen: scores, buttons, and menus |
| between | Scenery far away, which moves less than the world |
| above `1` | Things passing close to the viewer |

```python
import play_kit as pk

app = pk.create_app(800, 600, "Score")
score = pk.Text("Score: 0", 100, 30)
app.add(pk.Group(score, scroll=0, layer=10))
mountains = app.add(pk.Group(scroll=0.3, layer=-10))
for i in range(8):
    mountains.add(pk.Circle(i * 200, 600, 180, fill="slategray"))


@app.on_update
def update(frame):
    app.camera.x += 100 * frame.dt


app.start()
```

## Canvas drawings between objects

Canvas drawings appear on top of all objects. A `with canvas.layer(...)` block puts them
somewhere else:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Shadow")
ball = app.add(pk.Circle(400, 300, 40, fill="tomato"))


@app.on_draw
def draw(canvas):
    with canvas.layer(-1):  # below the ball, which is on layer 0
        canvas.rectangle(ball.x, 345, 70, 10, fill="black", opacity=0.4)
    with canvas.layer(scroll=0):  # on top, and not moved by the camera
        canvas.text("Lives: 3", 20, 20, anchor="top_left")


app.start()
```

A drawing on the same layer as an object goes above it. `canvas.layer` only works in a
`with` statement.

## See also

- [Images and sprites](images-and-sprites.md)
- [API reference](api.md)
- `examples/11_camera_and_groups.py`
