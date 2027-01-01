# Scenes and time

A game is more than one screen, and things in it happen later, again and again, or little by
little. This page is about scenes, timers, and smooth movement. It needs Play-Kit 0.2.0.

## Several scenes

A `Scene` holds the objects that are on screen, and functions of its own. Only the scene in
`app.scene` runs. So the code of a menu and the code of a level never get in each other's way:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Scenes")
menu = pk.Scene(pk.Text("Press space", 400, 300, size=40))
level = pk.Scene()
player = level.add(pk.Circle(100, 300, 25, fill="orange"))
app.scene = menu


@menu.on_key_press
def begin(key):
    if key == "space":
        app.scene = level


@level.on_enter
def prepare():
    player.x = 100


@level.on_update
def play(frame):
    player.x += 200 * frame.dt
    if player.left > 800:
        app.fade_to(menu)


app.start()
```

- A scene has all hooks that are about playing: `on_update`, `on_fixed_update`, `on_draw`, and
  those for keys, text, the mouse, touch, gamepads, and joysticks.
- `on_enter` runs every time the scene comes on screen, and `on_leave` every time another one
  takes over. Use them to begin anew, to change the music, or to reset the camera.
- Functions of the app, such as `@app.on_update`, always run, and before those of the scene.
- `app.add` puts an object into the scene that is on screen at that moment.
- `app.fade_to(scene, seconds=0.6, color="black")` goes through a color instead of changing at
  once. The old scene runs until the middle of it.

## A pause menu

`behind` is a scene that can still be seen, but stands still:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Pause")
game = app.scene
ball = app.add(pk.Circle(100, 300, 30, fill="tomato"))
pause = pk.Scene(
    pk.Rectangle(400, 300, 800, 600, fill="black", opacity=0.6),
    pk.Text("Paused", 400, 300, size=50),
    behind=game,
)


@game.on_update
def move(frame):
    ball.x = (ball.x + 200 * frame.dt) % 800


@app.on_key_press
def key(name):
    if name == "p":
        app.scene = game if app.scene is pause else pause


app.start()
```

Timers, movement, animations, and particles of the game wait, too.

## Later, and again and again

```python
import play_kit as pk

app = pk.create_app(800, 600, "Timers")
label = app.add(pk.Text("Ready...", 400, 300, size=50))


def go():
    label.text = "Go!"


def blink():
    label.visible = not label.visible


app.after(1.5, go)
blinking = app.every(0.25, blink)
app.after(3, blinking.cancel)
app.start()
```

`after` and `every` return a `Timer`. It has `cancel()`, `active`, and `remaining`, the seconds
until it runs. Pass the function itself, without brackets: `app.after(1.5, go)`. To give it
values, use a `lambda`: `app.after(1, lambda: spawn(3))`.

Scenes have timers, too: `level.every(2, new_enemy)`. They stand still while the scene is not on
screen. Timers of the app always go on.

## Little by little

`glide` changes numbers, positions, and colors of an object over time:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Glide")
door = app.add(pk.Rectangle(400, 300, 100, 200, fill="sienna"))
coin = app.add(pk.Circle(200, 300, 20, fill="gold"))
title = app.add(pk.Text("Hello", 400, 100, size=40))

app.glide(door, 1, y=100, ease="bounce", delay=0.5)
app.glide(coin, 0.6, y=280, back=True, repeat=True)
app.glide(title, 2, opacity=0, color="red", then=lambda: app.remove(title))
app.start()
```

| Option | Meaning |
|---|---|
| `ease` | `"smooth"` starts and stops gently. Others: `"steady"`, `"speed_up"`, `"slow_down"`, `"overshoot"`, `"bounce"`, or your own function from 0–1 to 0–1 |
| `delay` | Seconds to wait first |
| `back` | Return to the start afterward, in the same time |
| `repeat` | Do it again and again, until `cancel()` |
| `then` | A function to run at the end |

- It works on any attribute that is a number, a color, or a few numbers, also on your own objects,
  on `app.camera`, and on `app.music`.
- A new glide of the same value replaces the old one, so you need not stop anything first.
- It returns a `Glide` with `cancel()`, which stops right there, and `finish()`, which jumps to
  the end.
- Setting the value yourself while it glides has no lasting effect: the glide sets it again in the
  next frame. Cancel it first.

## Which one to use

- Movement that the player controls, or that reacts to something, belongs in `on_update`, with
  `frame.dt`.
- Jumps and collisions belong in `on_fixed_update`, where every step is the same. See
  [Getting started](getting-started.md).
- Everything that is planned from start to end is a job for `glide`, `after`, and `every`.
