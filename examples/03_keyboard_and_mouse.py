"""Interact: move with the arrow keys (or WASD), click to drop markers.

Run: python examples/03_keyboard_and_mouse.py
"""

import play_kit as pk

app = pk.create_app(800, 600, "Keyboard and mouse")

player = app.add(pk.Rectangle(400, 300, 50, 50, fill="#00d4ff", outline="white", layer=1))
SPEED = 300  # pixels per second


@app.on_update
def update(frame):
    step = SPEED * frame.dt
    if app.keyboard.is_down("shift"):
        step *= 2
    if app.keyboard.is_down("left", "a"):
        player.move(-step, 0)
    if app.keyboard.is_down("right", "d"):
        player.move(step, 0)
    if app.keyboard.is_down("up", "w"):
        player.move(0, -step)
    if app.keyboard.is_down("down", "s"):
        player.move(0, step)
    if app.keyboard.was_pressed("space"):
        player.rotation += 45

    if app.mouse.was_pressed("left"):
        app.add(pk.Circle(app.mouse.x, app.mouse.y, 10, fill="gold", opacity=0.8))
    if app.keyboard.was_pressed("escape"):
        app.stop()


@app.on_draw
def draw(canvas):
    # Objects are shared between drawing and logic: the same Rectangle answers
    # "is the mouse over me?" and is drawn by the renderer.
    if player.contains(app.mouse.x, app.mouse.y):
        canvas.rectangle(
            player.x, player.y, 70, 70, fill=None, outline="gold", rotation=player.rotation
        )


app.start()
