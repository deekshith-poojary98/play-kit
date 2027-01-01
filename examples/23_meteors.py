"""Meteors, the game that the tutorial builds step by step: docs/tutorial.md."""

import random

import play_kit as pk

app = pk.create_app(600, 800, "Meteors", background="#0b1026")
level = pk.Scene()
app.scene = level

for _ in range(80):
    x, y = random.uniform(0, 600), random.uniform(0, 800)
    level.add(pk.Circle(x, y, random.uniform(0.5, 2), fill="white", opacity=0.6))

picture = pk.Image.blank(64, 64)
with picture.draw() as canvas:
    canvas.polygon([(32, 4), (58, 58), (32, 46), (6, 58)], fill="#58a6ff", outline="white")
ship = level.add(pk.Sprite(picture, 300, 720))


@level.on_update
def fly(frame):
    keys = app.keyboard
    ship.x += (keys.is_down("right") - keys.is_down("left")) * 420 * frame.dt
    ship.x = min(max(ship.x, 40), 560)


shots = level.add(pk.Group())


@level.on_key_press
def shoot(key):
    if key == "space":
        shot = pk.Rectangle(ship.x, ship.top, 6, 24, fill="gold", corner_radius=3, glow=True)
        shots.add(shot)
        level.glide(shot, 0.8, y=-30, ease="steady", then=lambda: shots.remove(shot))


meteors = level.add(pk.Group())


def new_meteor():
    x = random.uniform(50, 550)
    meteor = pk.Circle(x, -50, random.uniform(20, 45), fill="#8d6e63", outline="#5d4037")
    meteors.add(meteor)
    seconds = random.uniform(2.5, 5)
    level.glide(meteor, seconds, y=860, ease="speed_up", then=lambda: meteors.remove(meteor))


level.every(0.7, new_meteor)


score = 0
score_text = level.add(pk.Text("0", 300, 40, size=36, layer=1))
sparks = level.add(
    pk.Particles(0, 0, colors=["white", "gold", "orangered"], speed=(50, 300), glow=True)
)
boom = pk.Sound.from_samples([random.uniform(-0.4, 0.4) * (1 - i / 9000) ** 3 for i in range(9000)])


def explode(thing):
    sparks.position = thing.position
    sparks.burst(40)
    boom.play()


@level.on_update
def check_shots():
    global score
    for shot in list(shots):
        for meteor in shot.overlapping(meteors):
            explode(meteor)
            meteors.remove(meteor)
            shots.remove(shot)
            score += 1
            score_text.text = str(score)


menu = pk.Scene()
title = menu.add(pk.Text("Meteors", 300, 250, size=72, color="gold"))
result = menu.add(pk.Text("Arrows to fly, space to shoot", 300, 340, size=20))
start_button = menu.add(pk.Button("Start", 300, 450))
menu.glide(title, 1, y=265, back=True, repeat=True)
app.scene = menu


@start_button.on_click
def start():
    app.fade_to(level)


@level.on_enter
def begin():
    global score
    score = 0
    score_text.text = "0"
    shots.clear()
    meteors.clear()
    ship.x = 300


lives = 3
lives_text = level.add(pk.Text("", 520, 40, size=24, color="tomato", layer=1))


@level.on_enter
def refill():
    global lives
    lives = 3
    lives_text.text = "Lives: 3"


@level.on_update
def check_ship():
    global lives
    for meteor in ship.overlapping(meteors, pixels=True):
        if lives == 0:
            return  # The game is over, and the picture is fading.
        explode(meteor)
        meteors.remove(meteor)
        app.camera.shake(12)
        ship.flash = 1
        level.glide(ship, 0.4, flash=0)
        lives -= 1
        lives_text.text = f"Lives: {lives}"
        if lives == 0:
            result.text = f"You got {score} points. Again?"
            app.fade_to(menu)


app.start()
