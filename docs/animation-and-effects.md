# Animation, particles, and effects

Pictures that move, sparks, smoke, light, and programs for the graphics card. This page needs
Play-Kit 0.2.0.

## Animated sprites

An `Animation` is a list of pictures, and how many of them show each second. A sprite plays it:

```python
import play_kit as pk

app = pk.create_app(400, 300, "Animation")

# Eight pictures of a wheel. A game would load them: pk.load_image("wheel.png").grid(8, 1)
pictures = []
for step in range(8):
    image = pk.Image.blank(64, 64)
    with image.draw() as canvas:
        canvas.circle(32, 32, 30, fill="silver")
        canvas.rectangle(32, 32, 60, 6, fill="black", rotation=step * 22.5)
    pictures.append(image)

roll = pk.Animation(pictures, fps=16)
wheel = app.add(pk.Sprite(pictures[0], 50, 200))


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        wheel.play(roll)
        wheel.x += 150 * frame.dt
    else:
        wheel.image = pictures[0]


app.start()
```

- `image.grid(columns, rows)` cuts a sheet of pictures into a list, row by row.
- `play` can be called in every update. What is playing already goes on. `restart=True` begins
  again.
- With `repeat=False`, an animation stops at its last picture. `sprite.finished` tells when, and
  `play(attack, then=stand)` names what follows.
- Setting `image` ends it.

## Particles

Sparks, smoke, snow, and the trail of a comet are many small things that live for a moment:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Particles")
smoke = app.add(
    pk.Particles(200, 500, rate=25, direction=-90, spread=30, speed=(40, 80), lifetime=(1, 2),
                 size=(10, 50), colors=["#888888", "#333333"])
)
sparks = app.add(
    pk.Particles(0, 0, colors=["white", "gold", "orangered"], speed=(80, 400), gravity=500,
                 glow=True)
)


@app.on_mouse_press
def explode(event):
    sparks.position = event.x, event.y
    sparks.burst(60)


app.start()
```

- `rate` is how many appear each second. `burst(count)` lets many go at once.
- `lifetime` and `speed` can be a pair of numbers: each particle gets something between them.
  `size` can be a pair for the beginning and the end of its life, and `colors` are what it goes
  through.
- `direction` is where they fly (0 is right, 90 is down, -90 is up), and `spread` how wide.
- `image` shows a picture instead of a dot, and `spin` turns it.
- One `Particles` object can make many explosions. Moving it leaves those behind that fly already.
- There are at most 1,000 at once. `most` changes that.

## Glow

With `glow=True`, an object does not cover what is behind it. It adds its light to it, so things
that overlap get brighter, up to white. Every shape, text, sprite, group of particles, and tile
map has it. On the canvas, use a block:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Glow", background="#101020")
for i, color in enumerate(["red", "lime", "blue"]):
    app.add(pk.Circle(330 + i * 70, 300, 80, fill=color, opacity=0.8, glow=True))


@app.on_draw
def draw(canvas):
    with canvas.glow():
        canvas.circle(app.mouse.x, app.mouse.y, 60, fill="#604020")


app.start()
```

On a white background nothing can get brighter, so there is nothing to see.

## Drawing into a picture

`Image.blank` makes an empty picture, and `image.draw()` lets you draw on it, with everything a
canvas can do. That is for pictures that are made once and shown often: a generated map, a painting
program, or a part of the picture that is expensive to draw.

```python
import play_kit as pk

app = pk.create_app(800, 600, "Paint")
paper = pk.Image.blank(800, 600, "white")
app.add(pk.Sprite(paper, 400, 300))


@app.on_mouse_move
def paint(event):
    if app.mouse.is_down():
        with paper.draw() as canvas:
            canvas.line(event.x - event.dx, event.y - event.dy, event.x, event.y, thickness=6,
                        color="navy")


app.start()
```

Positions are pixels of the picture, and (0, 0) is its top left corner. The CPU does this drawing,
and the changed picture then goes to the graphics card. Do not do it with large pictures in every
frame.

## Effects for the graphics card

An `Effect` is a small program in GLSL, the language of graphics cards. It runs for every pixel
and decides its color: waves, blur, old televisions, outlines, burning paper.

```python
import play_kit as pk

app = pk.create_app(800, 600, "Waves")
app.add(pk.Text("Under water", 400, 300, size=80, color="aqua"))

wave = pk.Effect(
    """
    vec4 effect(vec2 at) {
        at.x += sin(at.y / 20.0 + time * speed) * strength;
        return picture(at);
    }
    """,
    speed=3,
    strength=5,
)
app.effect = wave
app.glide(wave, 2, strength=15, back=True, repeat=True)
app.start()
```

The program needs the function `effect`. It gets a place and returns the color for it. These are
there for you:

| Name | Meaning |
|---|---|
| `at` | The place, in pixels from the top left corner |
| `picture(at)` | The color of the picture at a place: red, green, blue, and opacity, from 0 to 1 |
| `size` | The width and height of the picture |
| `time` | Seconds since the program started |
| Your values | Numbers, `True` or `False`, two to four numbers (`vec2` to `vec4`), and colors (`vec4`) |

- `app.effect` changes the whole picture, at the very end. `None` turns it off.
- `sprite.effect` changes one sprite. There, places are pixels of its image. An effect can't draw
  outside the image, so leave transparent space around it for an outline or a shadow.
- Set the values like attributes: `wave.speed = 5`. All sprites with the same `Effect` share them.
  Make one `Effect` for each sprite that needs its own.
- In GLSL, numbers need a point: `20.0`, not `20`. Mistakes raise a `pk.EffectError` with the line.
- **Effects need the GPU renderer.** The CPU renderer draws everything without them, and warns
  once. So do side windows. Use them for beauty, not for something that the player must see.
- Effects that read many places for each pixel, such as a wide blur, cost a lot of time on a large
  window.
