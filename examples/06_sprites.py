"""Move, rotate, and flip a sprite. Press F to flip, N to toggle smoothing.

Run: python examples/06_sprites.py
"""

import play_kit as pk

app = pk.create_app(800, 600, "Sprites")

pixels = bytearray()
for _ in range(16):
    for x in range(16):
        pixels += bytes((255, 90, 40, 255) if x < 8 else (40, 170, 255, 255))
sheet = pk.Image.from_bytes(bytes(pixels), 16, 16)
player = app.add(pk.Sprite(sheet.region(0, 0, 8, 16), 400, 300, scale=4))
SPEED = 220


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
    if app.keyboard.was_pressed("space"):
        player.rotation += 45
    if app.keyboard.was_pressed("f"):
        player.flip_x = not player.flip_x
    if app.keyboard.was_pressed("n"):
        player.smooth = not player.smooth
    if app.keyboard.was_pressed("escape"):
        app.stop()


@app.on_draw
def draw(canvas):
    canvas.background("#101820")
    # The other half of the sheet, drawn once for this frame.
    canvas.image(sheet.region(8, 0, 8, 16), 120, 120, scale=4, smooth=False)


app.start()
