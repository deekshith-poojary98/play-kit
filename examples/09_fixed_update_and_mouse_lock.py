"""Aim with a locked mouse, and shoot at a ball that moves in fixed steps.

Move the mouse to turn, click to fire, press escape to free the mouse, and press it
again to leave.

Run: python examples/09_fixed_update_and_mouse_lock.py
"""

import math

import play_kit as pk

app = pk.create_app(800, 600, "Fixed update and mouse lock")
app.mouse.locked = True

GRAVITY = 900  # pixels per second, every second
ball = app.add(pk.Circle(400, 100, 24, fill="gold"))
barrel = app.add(pk.Line(400, 560, 400, 500, thickness=14, color="#00d4ff", layer=1))
speed = {"x": 160.0, "y": 0.0}
aim = {"angle": 0.0, "flash": 0.0}


@app.on_fixed_update
def step(frame):
    """Runs 60 times a second on every computer, so the ball always bounces the same way."""
    speed["y"] += GRAVITY * frame.dt
    ball.move(speed["x"] * frame.dt, speed["y"] * frame.dt)
    if ball.bottom > 480:
        ball.bottom = 480
        speed["y"] = -750
    if ball.left < 0 or ball.right > app.width:
        speed["x"] = -speed["x"]
        ball.x = max(ball.radius, min(app.width - ball.radius, ball.x))


@app.on_update
def update(frame):
    if app.keyboard.was_pressed("escape"):
        if not app.mouse.locked:
            app.stop()
        app.mouse.locked = False
    aim["flash"] = max(0.0, aim["flash"] - frame.dt)
    if app.mouse.was_pressed("left"):
        app.mouse.locked = True
        aim["flash"] = 0.1
    aim["angle"] = max(-1.4, min(1.4, aim["angle"] + app.mouse.dx * 0.004))
    barrel.end = point_ahead(60)


def point_ahead(distance):
    return (400 + math.sin(aim["angle"]) * distance, 560 - math.cos(aim["angle"]) * distance)


@app.on_draw
def draw(canvas):
    canvas.line(0, 480, app.width, 480, color="#3a4658")
    if aim["flash"]:
        canvas.line(*point_ahead(60), *point_ahead(900), thickness=5, color="#ff5733")
    canvas.text("Move the mouse to aim, click to fire", 400, 30, size=20)


app.start()
