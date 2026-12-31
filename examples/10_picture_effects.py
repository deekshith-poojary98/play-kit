"""Picture effects: brightness, flashes, pixels that change, pixel lettering, and anchors.

Move the mouse to carry the lamp. Click a gem to hit it.

Run: python examples/10_picture_effects.py
"""

import math

import play_kit as pk

app = pk.create_app(800, 600, "Picture effects", background="#0b0b16")


def picture(rows, colors):
    """An image from rows of letters. Letters without a color are see-through."""
    pixels = b"".join(bytes(colors.get(letter, (0, 0, 0, 0))) for row in rows for letter in row)
    return pk.Image.from_bytes(pixels, len(rows[0]), len(rows))


GEM = [
    "..####..",
    ".#oo###.",
    "#oo#####",
    "#o######",
    "########",
    ".######.",
    "..####..",
    "...##...",
]
gem = picture(GEM, {"#": (90, 40, 120, 255), "o": (150, 90, 170, 255)})
gems = [app.add(pk.Sprite(gem, 160 + i * 160, 250, scale=10, smooth=False)) for i in range(4)]

# Four letters, each 5 x 5 pixels, side by side. White letters can take any color.
LETTERS = [
    ".####.###.####.#####",
    "#....#...##...#..#..",
    "#..###...#####...#..",
    "#...##...##...#..#..",
    ".####.###.####...#..",
]
pixel_font = pk.Font.from_image(picture(LETTERS, {"#": (255, 255, 255, 255)}), "GOBT", 5, 5)

WIDE, HIGH = 80, 16
water = pk.Image.from_bytes(bytes(WIDE * HIGH * 4), WIDE, HIGH)
hits = 0


@app.on_update
def update(frame):
    global hits
    for sprite in gems:
        near = max(0.0, 1 - math.hypot(app.mouse.x - sprite.x, app.mouse.y - sprite.y) / 260)
        sprite.brightness = 0.5 + near * 2  # above 1 is brighter than the picture itself
        sprite.flash = max(0.0, sprite.flash - 4 * frame.dt)
        if app.mouse.was_pressed("left") and sprite.contains(app.mouse.x, app.mouse.y):
            sprite.flash = 1
            hits += 1

    pixels = bytearray()
    for y in range(HIGH):
        for x in range(WIDE):
            wave = math.sin(x * 0.35 + frame.time * 2) + math.sin(
                y * 0.9 - frame.time * 3 + x * 0.1
            )
            pixels += bytes((20, int(90 + wave * 25), int(150 + wave * 40), 255))
    water.update(pixels)

    if app.keyboard.was_pressed("escape"):
        app.stop()


@app.on_draw
def draw(canvas):
    canvas.image(water, 0, app.height, scale=10, smooth=False, anchor="bottom_left")
    canvas.text("GO GO" if hits < 10 else "BOOT", 400, 60, size=40, font=pixel_font,
                color="gold", anchor="top")  # fmt: skip
    canvas.text(f"Hits: {hits}", app.width - 20, 20, anchor="top_right")


app.start()
