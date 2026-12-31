# Shapes, clipping, and overlaps

Everything on this page needs Play-Kit 0.2.0.

## More shapes

```python
import play_kit as pk

app = pk.create_app(800, 600, "Shapes")
app.add(pk.Polygon([(100, 60), (180, 200), (20, 200)], fill="gold", outline="white"))
app.add(pk.Ellipse(320, 130, 180, 90, fill="teal"))
app.add(pk.Rectangle(560, 130, 200, 120, corner_radius=24, fill="#2b3a4d"))
app.add(pk.Arc(130, 400, 60, 135, 405, thickness=12, color="lime"))
app.add(pk.Curve([(300, 450), (400, 330), (500, 450), (600, 330)], thickness=6))
app.start()
```

| Shape | What to know |
|---|---|
| `pk.Polygon(points)` | 3 to 256 points, in order around the shape. Where edges cross each other, the parts they go around twice stay empty |
| `pk.Ellipse(x, y, width, height)` | A circle with a width and a height |
| `pk.Rectangle(..., corner_radius=24)` | A large radius gives a pill shape |
| `pk.Arc(x, y, radius, start, end)` | Runs clockwise from one angle to the other. 0 degrees points right, 90 down, 180 left, and 270 up |
| `pk.Curve(points)` | 2 to 256 points. The line bends smoothly through all of them. `smooth=False` goes straight from point to point |

They work like all other objects: `x` and `y` are the center, and you can `move`, turn, and
fade them, put them in groups, and ask whether they contain a point. For polygons and curves,
the center is the middle between the outermost points. Read or set `points` to work with the
corners themselves.

An arc with `thickness=None` is filled to its center, like a slice of cake. Change `end` over
time for a health ring or a cooldown.

Every shape has a canvas method for drawing it in one frame only: `canvas.polygon`,
`canvas.ellipse`, `canvas.arc`, and `canvas.curve`.

## Draw only inside an area

`canvas.clip` cuts off everything that reaches out of a rectangle. Its `x` and `y` are the
center:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Clipping")


@app.on_draw
def draw(canvas):
    with canvas.clip(400, 300, 300, 200):
        canvas.circle(250, 300, 120, fill="orange")
    canvas.rectangle(400, 300, 300, 200, fill=None, outline="white")


app.start()
```

Blocks inside each other show what is inside all of them. For objects that stay on screen,
give a group a `clip`. It is relative to the group, like the objects in it:

```python
import play_kit as pk

app = pk.create_app(800, 600, "A list in a frame")
rows = pk.Group(*[pk.Text(f"Row {i}", 0, i * 30) for i in range(40)])
app.add(pk.Group(rows, x=400, y=300, clip=(0, 0, 200, 240)))


@app.on_update
def update(frame):
    rows.y += app.mouse.wheel * 30


app.start()
```

Parts that are cut off do not get mouse clicks. The edges of a clip are always straight, so a
group that clips can only make quarter turns.

## Do two things touch?

```python
import play_kit as pk

player = pk.Circle(100, 100, 20)
wall = pk.Rectangle(130, 100, 40, 200, rotation=10)
coins = pk.Group(pk.Circle(90, 90, 8), pk.Circle(500, 90, 8))

print(player.overlaps(wall))  # True
print(player.overlapping(coins))  # the coins that the player touches, as a list
```

The true shape counts, with its rotation. Objects that only share an edge do not overlap, so a
box that stands exactly on a floor is free to move.

Sprites count as rectangles. With `pixels=True` they count only where they are not transparent,
which is fairer for a round enemy but takes longer:

```python
import play_kit as pk

image = pk.Image.from_bytes(b"\xff\xff\xff\xff" + bytes(12), 2, 2)  # one solid corner
ghost = pk.Sprite(image, 100, 100, scale=20)
arrow = pk.Circle(115, 115, 3)
print(ghost.overlaps(arrow), ghost.overlaps(arrow, pixels=True))  # True False
```

For many objects against many others, `pk.find_overlaps` gives all pairs at once. It is much
faster than testing each object with every other one:

```python
import play_kit as pk

bullets = pk.Group(pk.Circle(10, 10, 3), pk.Circle(200, 200, 3))
enemies = pk.Group(pk.Rectangle(12, 12, 20, 20))

for bullet, enemy in pk.find_overlaps(bullets, enemies):
    bullets.remove(bullet)
    enemies.remove(enemy)
```

An object can be in several pairs. `pk.find_overlaps(balls)` finds the pairs within one group.

Two things to remember:

- The position of an object in a group is relative to the group. Pass the group to
  `overlapping` or `find_overlaps`, which take that into account, instead of its objects.
- `visible` does not matter for the objects you name yourself. Hidden objects inside a group do
  not count. A group's `clip` does not matter either.
