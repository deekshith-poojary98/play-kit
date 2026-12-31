"""Moving with a gamepad or the keyboard, collecting things, fullscreen, and screenshots.

Move with the left stick or the arrow keys. F or the Start button switches fullscreen, and
P saves a picture as screenshot.png in the current folder.

Run: python examples/16_gamepad_and_fullscreen.py
"""

import random

import play_kit as pk

app = pk.create_app(800, 600, "Gamepad and fullscreen", background="#16202c", resizable=True)

walls = app.add(pk.Group())
walls.add(pk.Rectangle(250, 300, 30, 320, corner_radius=8, fill="#5a6675"))
walls.add(pk.Rectangle(550, 300, 30, 320, corner_radius=8, fill="#5a6675", rotation=30))
coins = app.add(pk.Group())
player = app.add(pk.Circle(100, 300, 22, fill="#00d4ff"))
label = app.add(pk.Text("", 400, 30, size=22))
score = 0


def add_coin():
    coin = pk.Circle(0, 0, 12, fill="gold", outline="white")
    while True:
        coin.position = (random.uniform(40, 760), random.uniform(80, 560))
        if not coin.overlapping(walls):
            break
    coins.add(coin)


for _ in range(6):
    add_coin()


def switch_fullscreen():
    app.fullscreen = not app.fullscreen


@app.on_key_press
def key(name):
    if name == "f":
        switch_fullscreen()
    elif name == "p":
        app.screenshot("screenshot.png")


@app.on_gamepad_press
def button(event):
    if event.button == "start":
        switch_fullscreen()


@app.on_fixed_update
def step(frame):
    global score
    x, y = app.gamepad.left_stick
    x += app.keyboard.is_down("right") - app.keyboard.is_down("left")
    y += app.keyboard.is_down("down") - app.keyboard.is_down("up")

    # One direction at a time, so that the player slides along a wall.
    for dx, dy in ((x, 0), (0, y)):
        before = player.position
        player.move(dx * 260 * frame.dt, dy * 260 * frame.dt)
        if player.overlapping(walls):
            player.position = before
    player.x = min(max(player.x, 22), app.width - 22)
    player.y = min(max(player.y, 22), app.height - 22)

    for coin in player.overlapping(coins):
        coins.remove(coin)
        add_coin()
        score += 1
        app.gamepad.rumble(0.4, 0.1)


@app.on_update
def update(frame):
    pad = app.gamepad.name if app.gamepad.connected else "no gamepad, use the arrow keys"
    label.text = f"{score} coins  ({pad if label.font.supports(pad) else 'gamepad'})"


app.start()
