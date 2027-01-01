# Physics

With `pk.Physics`, objects fall, push each other, bounce, roll, and hang on ropes. You say what
takes part, and Play-Kit moves it. This page needs Play-Kit 0.2.0.

```python
import play_kit as pk

app = pk.create_app(800, 600, "Physics")
physics = pk.Physics(gravity=900)

floor = app.add(pk.Rectangle(400, 580, 800, 40, fill="slategray"))
ramp = app.add(pk.Rectangle(250, 350, 300, 20, rotation=20, fill="slategray"))
physics.add(floor, fixed=True)
physics.add(ramp, fixed=True)

for i in range(5):
    box = app.add(pk.Rectangle(550, 540 - i * 45, 40, 40, fill="orange"))
    physics.add(box)


@app.on_mouse_press
def drop(event):
    ball = app.add(pk.Circle(event.x, event.y, 20, fill="tomato"))
    physics.add(ball, bounce=0.5)


@app.on_fixed_update
def update(frame):
    physics.step(frame.dt)


app.start()
```

- `physics.add(obj)` lets an object take part, with the shape that it has: circles, rectangles,
  polygons, sprites (as rectangles), tile maps, and whole groups.
- `physics.step(frame.dt)` moves everything a little. Call it in `on_fixed_update`, where every
  step is the same. Then the same thing happens every time.
- Everything must be in the same place, such as the scene. Positions in a group are relative to the
  group. A whole group can be one body.

## How something behaves

`add` takes these options, and returns a `Body` where you can change them later:

| Option | Meaning |
|---|---|
| `fixed=True` | Nothing can push it: floors and walls. With a speed, it still moves, like a lift |
| `solid=False` | It stops nothing and only reports hits: a goal, or a coin |
| `turns=False` | It never falls over: for characters |
| `bounce` | From 0, like clay, to 1, like a perfect rubber ball |
| `friction` | From 0, like ice, to about 1, like rubber |
| `density` | How heavy it is for its size |
| `gravity` | How much gravity matters: 0 floats, and -1 falls up |

A body has a speed, `vx` and `vy` in pixels per second, and a `spin` in degrees per second.
`physics[obj]` finds the body of an object:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Jump")
physics = pk.Physics(gravity=1500)
physics.add(app.add(pk.Rectangle(400, 580, 800, 40, fill="slategray")), fixed=True)
crate = app.add(pk.Rectangle(500, 530, 60, 60, fill="peru"))
physics.add(crate)
hero = app.add(pk.Rectangle(200, 500, 36, 60, fill="tomato", corner_radius=6))
body = physics.add(hero, turns=False, friction=0)


@app.on_fixed_update
def update(frame):
    keys = app.keyboard
    body.vx = (keys.is_down("right") - keys.is_down("left")) * 260
    if keys.was_pressed("space") and body.on_ground:
        body.vy = -650
    physics.step(frame.dt)


app.start()
```

- Set the speed for something that you control. Use `body.push(dx, dy)` for a hit from outside. The
  heavier something is, the less a push does.
- `on_ground` tells whether it stands on something.
- Moving the object itself (`hero.x = 100`) puts it there at once.
- For a classic platform game, `move_object` of a [tile map](tile-maps.md) is often the better
  choice. It does exactly what you say, and nothing else.

## Hits

```python
import play_kit as pk

app = pk.create_app(800, 600, "Goal")
physics = pk.Physics(gravity=0)
ball = app.add(pk.Circle(200, 300, 20, fill="white"))
goal = app.add(pk.Rectangle(700, 300, 40, 200, fill="gold", opacity=0.5))
label = app.add(pk.Text("Press space", 400, 100, size=40))
physics.add(ball)
physics.add(goal, fixed=True, solid=False)


@physics.on_hit
def hit(event):
    if event.other(goal) is ball:
        label.text = "Goal!"


@app.on_key_press
def shoot(key):
    physics[ball].vx = 500


@app.on_fixed_update
def update(frame):
    physics.step(frame.dt)


app.start()
```

An event has `first` and `second`, the two objects, `x` and `y`, the place, and `speed`, how hard it
was. Use the speed for the volume of a sound, or for damage. `other(obj)` gives the object on the
other side. In this function you may add and remove objects.

`body.touching` lists what a body touches now. `physics.look(x1, y1, x2, y2)` finds the first thing
on a straight line: for shots, and for what an enemy can see.

## Ropes, wheels, and springs

| Call | Meaning |
|---|---|
| `physics.pin(a, b, x, y)` | Nail two objects together at a point. They can still turn: a wheel, or a door |
| `physics.rope(a, b, length)` | They can't get farther apart than this |
| `physics.rod(a, b, length)` | They keep this distance |
| `physics.spring(a, b, length, strength=2, damping=0.2)` | They swing around this distance |
| `physics.ignore(a, b)` | They pass through each other |

For a point on the background, use `None` as the second object of a pin, and a pair such as
`(400, 50)` for the others. Each call returns a `Joint` with `remove()` and `ends`, the two points,
so that you can draw the rope. `examples/17_physics.py` has a chain with a heavy ball.

## Good to know

- Objects that come to rest fall asleep and cost almost nothing, until something touches them.
- About 150 objects can move at the same time at 60 steps a second, as a rough guide. It is
  written in Python, and depends on your computer.
- Sizes between 10 and 500 pixels work best. Fast objects do not fly through walls.
- A tall stack stays up, but wobbles more than a real one would.
- `physics.remove(obj)` takes something out. Removing it from the scene is a separate step.
