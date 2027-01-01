"""A small platform game, with a level that is written as text.

Left and right to run, space to jump. Click to build and remove blocks.
"""

import math

import play_kit as pk

LEVEL = [
    "                                        ",
    "                                        ",
    "                  o o o                 ",
    "                 =======          o     ",
    "       o                         ###    ",
    "      ====                 o            ",
    "                 o        ###         o ",
    "   P         ====                    ###",
    "                     ##        o        ",
    "########  ########  ####~~~~~#####  ####",
    "::::::::  ::::::::  ::::~~~~~:::::  ::::",
    "::::::::  ::::::::  ::::::::::::::  ::::",
]
TILE = 48


def earth(grass: bool) -> pk.Image:
    """A picture of a tile, drawn by the program itself."""
    image = pk.Image.blank(TILE, TILE, "#7a5230")
    with image.draw() as canvas:
        if grass:
            canvas.rectangle(TILE / 2, 5, TILE, 10, fill="#5cb85c")
        canvas.circle(12, 28, 4, fill="#6b4628")
        canvas.circle(34, 38, 5, fill="#6b4628")
    return image


def water(step: int) -> pk.Image:
    image = pk.Image.blank(TILE, TILE, "#2f6fd0")
    with image.draw() as canvas:
        for x in range(0, TILE + 1, 4):
            y = 6 + 3 * math.sin((x / TILE + step / 8) * math.tau)
            canvas.circle(x, y, 4, fill="#9fd0ff")
    return image


app = pk.create_app(800, 576, "Tile map", background="#8ecae6")
waves = pk.Animation([water(step) for step in range(8)], fps=8)
level = app.add(
    pk.TileMap(
        LEVEL,
        {"#": earth(True), ":": earth(False), "=": "#a47148", "~": waves, "o": None, "P": None},
        tile_size=TILE,
        solid="#:",
        platforms="=",  # these can be jumped through from below
    )
)
coins = app.add(pk.Group())
for x, y in level.find("o"):
    coin = coins.add(pk.Circle(x, y, 10, fill="gold", outline="orange", outline_width=3))
    app.glide(coin, 0.7, y=y - 8, back=True, repeat=True)
start = level.find("P")[0]
player = app.add(pk.Rectangle(*start, 30, 42, fill="tomato", corner_radius=8, layer=1))
app.camera.follow(player, smoothing=0.15)
app.camera.bounds = (0, 0, level.width, level.height)
vy = 0.0
on_ground = False


@app.on_fixed_update
def update(frame: pk.Frame) -> None:
    global vy, on_ground
    keys = app.keyboard
    vx = (keys.is_down("right") - keys.is_down("left")) * 260
    if keys.was_pressed("space") and on_ground:
        vy = -640
    vy = min(vy + 1600 * frame.dt, 900)
    hit = level.move_object(player, vx * frame.dt, vy * frame.dt)
    on_ground = hit.bottom
    if hit.bottom or hit.top:
        vy = 0
    for coin in player.overlapping(coins):
        coins.remove(coin)
    column, row = level.place_at(*player.position)
    in_water = 0 <= row < level.rows and 0 <= column < level.columns and level[column, row] == "~"
    if in_water or player.y > level.height + 100:
        player.position, vy = start, 0


@app.on_mouse_press
def build(event: pk.MouseEvent) -> None:
    column, row = level.place_at(*app.camera.to_world(event.x, event.y))
    if 0 <= column < level.columns and 0 <= row < level.rows:
        level[column, row] = " " if level[column, row] in "#:" else "#"


@app.on_draw
def draw(canvas: pk.Canvas) -> None:
    with canvas.layer(5, scroll=0):
        text = "All found!" if not len(coins) else f"Coins left: {len(coins)}"
        canvas.text(text, 400, 24, size=22, color="#1d3557")


if __name__ == "__main__":
    app.start()
