"""A small game: move the sprite with the arrow keys and catch the gold circle.

There is no text API yet, so the caught circle simply moves to a new place.

Run: python examples/07_catch_the_star.py
"""

import random

import play_kit as pk

app = pk.create_app(800, 600, "Catch the star")

pixels = bytes((80, 200, 255, 255)) * (20 * 20)
player = app.add(pk.Sprite(pk.Image.from_bytes(pixels, 20, 20), 400, 300, scale=2))
star = app.add(pk.Circle(160, 140, 16, fill="gold"))
SPEED = 260


def place_star() -> None:
    star.x = random.randint(40, 760)
    star.y = random.randint(40, 560)


@app.on_update
def update(frame):
    step = SPEED * frame.dt
    if app.keyboard.is_down("left", "a"):
        player.x -= step
    if app.keyboard.is_down("right", "d"):
        player.x += step
    if app.keyboard.is_down("up", "w"):
        player.y -= step
    if app.keyboard.is_down("down", "s"):
        player.y += step
    player.x = min(max(player.x, player.width / 2), app.width - player.width / 2)
    player.y = min(max(player.y, player.height / 2), app.height - player.height / 2)

    if player.contains(star.x, star.y):
        place_star()
    if app.keyboard.was_pressed("escape"):
        app.stop()


@app.on_draw
def draw(canvas):
    canvas.background("#101820")


app.start()
