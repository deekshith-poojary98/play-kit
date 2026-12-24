"""Animate: objects that stay on screen and move smoothly at any frame rate.

Run: python examples/02_bouncing_ball.py
"""

import play_kit as pk

app = pk.create_app(800, 600, "Bouncing ball")

ball = app.add(pk.Circle(x=100, y=300, radius=25, fill="orange"))
speed_x, speed_y = 320.0, 240.0  # pixels per second
floor = app.add(pk.Rectangle(x=400, y=590, width=800, height=20, fill="#2a3340"))


@app.on_update
def update(frame):
    global speed_x, speed_y
    # Multiplying by frame.dt makes motion independent of the frame rate.
    ball.x += speed_x * frame.dt
    ball.y += speed_y * frame.dt
    ball.rotation += 180 * frame.dt

    if ball.left < 0 or ball.right > app.width:
        speed_x = -speed_x
        ball.left = max(ball.left, 0)
        ball.right = min(ball.right, app.width)
    if ball.top < 0 or ball.bottom > floor.top:
        speed_y = -speed_y
        ball.top = max(ball.top, 0)
        ball.bottom = min(ball.bottom, floor.top)


app.start()
