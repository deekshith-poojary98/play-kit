"""Text HUD: a title, a changing score, and a health bar.

x and y are the center of the text box. left and top place a label by its edges.

Run: python examples/08_text_and_hud.py
"""

import play_kit as pk

app = pk.create_app(800, 600, "Text and HUD", background="#0b1020")

title = app.add(pk.Text("Neon Drift", 400, 80, size=42, color="#7af0ff"))
score = app.add(pk.Text("Score: 0", 0, 0, size=24, color="white"))
health_label = app.add(pk.Text("Health", 0, 0, size=20, color="#ffd166"))
score.left = 24
score.top = 20
health_label.left = 24
health_label.top = 52

player = app.add(pk.Circle(400, 340, 22, fill="#7af0ff"))
health = 100
points = 0


@app.on_update
def update(frame):
    global health, points
    step = 220 * frame.dt
    if app.keyboard.is_down("left", "a"):
        player.x -= step
    if app.keyboard.is_down("right", "d"):
        player.x += step
    if app.keyboard.is_down("up", "w"):
        player.y -= step
    if app.keyboard.is_down("down", "s"):
        player.y += step
    player.x = min(max(player.x, player.radius), app.width - player.radius)
    player.y = min(max(player.y, 120), app.height - player.radius)

    points = int(frame.time * 10)
    health = max(0, 100 - int(frame.time * 8))
    score.text = f"Score: {points}"
    health_label.text = f"Health: {health}"
    score.left = 24
    score.top = 20
    health_label.left = 24
    health_label.top = 52
    if app.keyboard.was_pressed("escape"):
        app.stop()


@app.on_draw
def draw(canvas):
    canvas.rectangle(124, 86, 200, 12, fill="#1c2740")
    if health:
        canvas.rectangle(24 + health, 86, health * 2, 12, fill="#ff5d73")
    canvas.text("Move with WASD or arrows", 400, 560, size=18, color="#9bb0c9")


app.start()
