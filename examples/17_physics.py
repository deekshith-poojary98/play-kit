"""Physics: things that fall, stack, roll, and hang.

Click to throw a ball. Press space to drop boxes, and R to start again.
"""

import random

import play_kit as pk

app = pk.create_app(800, 600, "Physics", background="#1b2030")
physics = pk.Physics(gravity=900)
things = app.add(pk.Group())
ropes: list[pk.Joint] = []

floor = app.add(pk.Rectangle(400, 585, 800, 30, fill="#39435c"))
ramp = app.add(pk.Rectangle(150, 330, 260, 16, rotation=20, fill="#39435c"))
for wall in (floor, ramp, pk.Rectangle(-10, 300, 20, 1200), pk.Rectangle(810, 300, 20, 1200)):
    physics.add(wall, fixed=True)


def drop(thing: pk.Visual, **options: float) -> pk.Body:
    things.add(thing)
    return physics.add(thing, **options)


def build() -> None:
    physics.remove(*things)
    things.clear()
    ropes.clear()
    for row in range(6):
        for column in range(6 - row):
            x = 520 + column * 42 + row * 21
            drop(pk.Rectangle(x, 550 - row * 40, 40, 40, fill="#e0a458", outline="#8a5a2b"))
    drop(pk.Circle(60, 240, 22, fill="tomato", outline="white"), bounce=0.4)

    # A ball that hangs on a chain of short ropes.
    above: pk.Visual | tuple[float, float] = (400, 40)
    for link in range(6):
        ball = link == 5
        bead = pk.Circle(400 + 22 * (link + 1), 40, 26 if ball else 5, fill="#8fb8de")
        drop(bead, density=3 if ball else 1)
        ropes.append(physics.rope(bead, above))
        above = bead


@app.on_mouse_press
def throw(event: pk.MouseEvent) -> None:
    ball = drop(pk.Circle(20, 150, 12, fill="gold"), density=4, bounce=0.3)
    ball.velocity = ((event.x - 20) * 2, (event.y - 150) * 2 - 200)


@app.on_key_press
def key(name: str) -> None:
    if name == "r":
        build()
    elif name == "space":
        for _ in range(5):
            x, y = random.uniform(250, 700), random.uniform(20, 100)
            drop(pk.Rectangle(x, y, 30, 30, corner_radius=6, fill="#7bc47f"))


@app.on_fixed_update
def update(frame: pk.Frame) -> None:
    physics.step(frame.dt)


@app.on_draw
def draw(canvas: pk.Canvas) -> None:
    with canvas.layer(-1):
        for rope in ropes:
            (x1, y1), (x2, y2) = rope.ends
            canvas.line(x1, y1, x2, y2, thickness=3, color="#667")
    canvas.text("Click: throw    Space: boxes    R: again", 400, 20, size=16, color="#9aa7c4")


build()

if __name__ == "__main__":
    app.start()
