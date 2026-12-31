"""A world larger than the window: a camera, groups, scenery far away, and layers.

Move with the arrow keys or WASD. Hold Z to zoom in. Click to plant a flower.

Run: python examples/11_camera_and_groups.py
"""

import math
import random

import play_kit as pk

WORLD = 2400
GROUND = 500

app = pk.create_app(800, 600, "Camera and groups", background="#8fd3ff")
app.camera.bounds = (0, 0, WORLD, 600)
rng = random.Random(3)

# Far away: the camera moves these hills only a third as much as the ground.
hills = app.add(pk.Group(scroll=0.33, layer=-2))
for i in range(12):
    hills.add(pk.Circle(i * 130, GROUND + 60, rng.randint(110, 190), fill="#7fb98f"))

app.add(pk.Rectangle(WORLD / 2, GROUND + 100, WORLD + 100, 200, fill="#4d8b4a", layer=-1))

# One robot, made of parts. Positions inside a group start at the group's own position.
eyes = pk.Group(pk.Circle(-9, 0, 5, fill="#1b2b44"), pk.Circle(9, 0, 5, fill="#1b2b44"), y=-14)
robot = app.add(
    pk.Group(
        pk.Rectangle(0, 0, 50, 60, fill="#ff9f43"),
        pk.Line(0, -30, 0, -46, thickness=4, color="#1b2b44"),
        pk.Circle(0, -48, 6, fill="#ff5d73", layer=1),
        eyes,
        x=200,
    )
)
app.camera.follow(robot, smoothing=0.25)

# On screen: the camera does not move this group at all.
score = pk.Text("", 0, 0, size=24)
app.add(pk.Group(pk.Rectangle(110, 30, 180, 40, fill="#1b2b44", opacity=0.7), score, scroll=0))
score.position = (110, 30)

flowers = []
speed = 0.0


@app.on_fixed_update
def step(frame):
    global speed
    keys = app.keyboard
    across = keys.is_down("right", "d") - keys.is_down("left", "a")
    robot.x = min(max(robot.x + across * 320 * frame.dt, 30), WORLD - 30)
    robot.rotation = across * 6
    eyes.x = across * 8
    in_air = robot.y < GROUND - 30
    if keys.was_pressed("up", "w", "space") and not in_air:
        speed = -700.0
    speed += 1800 * frame.dt
    robot.y = min(robot.y + speed * frame.dt, GROUND - 30)
    if robot.y == GROUND - 30:
        if in_air and speed > 400:
            app.camera.shake(8, seconds=0.25)
        speed = 0.0


@app.on_update
def update(frame):
    goal = 2 if app.keyboard.is_down("z") else 1
    app.camera.zoom += (goal - app.camera.zoom) * min(1, frame.dt * 6)
    if app.mouse.was_pressed("left"):
        x, _ = app.camera.to_world(app.mouse.x, app.mouse.y)
        flowers.append((x, rng.choice(["#ff5d73", "#ffd166", "#f4f1ff"])))
    score.text = f"Flowers: {len(flowers)}"
    if app.keyboard.was_pressed("escape"):
        app.stop()


@app.on_draw
def draw(canvas):
    with canvas.layer(-1):  # above the ground, behind the robot
        size = 60 - (GROUND - 30 - robot.y) / 8
        canvas.rectangle(robot.x, GROUND + 2, max(10, size), 6, fill="#2f5d33")
        for x, color in flowers:
            canvas.line(x, GROUND, x, GROUND - 24, color="#2f5d33", thickness=3)
            for i in range(5):
                turn = i * math.tau / 5
                y = GROUND - 28 + math.sin(turn) * 6
                canvas.circle(x + math.cos(turn) * 6, y, 5, fill=color)


app.start()
