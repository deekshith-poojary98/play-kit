"""A menu, a game, and a pause, with things that glide, wait, and sparkle."""

import random

import play_kit as pk

app = pk.create_app(800, 600, "Scenes", background="#101426")
menu, game = pk.Scene(), pk.Scene()
pause = pk.Scene(
    pk.Rectangle(400, 300, 800, 600, fill="black", opacity=0.6),
    pk.Text("Paused", 400, 280, size=50),
    pk.Text("Press P to go on", 400, 340, size=20),
    behind=game,  # still there to see, but it stands still
)
app.scene = menu

# Menu ----------------------------------------------------------------------------------------

title = menu.add(pk.Text("Star Catcher", 400, 230, size=60, color="gold"))
start = menu.add(pk.Button("Start", 400, 360))
app.glide(title, 1.2, y=250, back=True, repeat=True)


@start.on_click
def begin() -> None:
    app.fade_to(game)


# Game ----------------------------------------------------------------------------------------

score = 0
label = game.add(pk.Text("0", 400, 40, size=32))
sparks = game.add(
    pk.Particles(0, 0, colors=["white", "gold", "orangered"], gravity=300, glow=True, layer=2)
)
comet = game.add(
    pk.Particles(0, 0, rate=60, size=(14, 0), speed=(0, 30), colors=["#58a6ff"], glow=True)
)
stars = game.add(pk.Group())


def new_star() -> None:
    x = random.uniform(60, 740)
    star = stars.add(pk.Circle(x, -20, 14, fill="gold"))
    # It falls by itself, and is gone at the bottom.
    game.glide(star, 3, y=620, ease="speed_up", then=lambda: stars.remove(star))


@game.on_enter
def welcome() -> None:
    label.text = str(score)


@game.on_update
def play() -> None:
    global score
    comet.position = app.mouse.position
    for star in list(stars):
        if star.contains(*app.mouse.position):
            stars.remove(star)
            sparks.position = star.position
            sparks.burst(40)
            score += 1
            label.text = str(score)
            label.size = 48
            game.glide(label, 0.3, size=32)


@game.on_key_press
def stop_time(key: str) -> None:
    if key == "p":
        app.scene = pause
    elif key == "escape":
        app.fade_to(menu)


@pause.on_key_press
def go_on(key: str) -> None:
    if key == "p":
        app.scene = game


game.every(0.5, new_star)  # timers of a scene wait while it is not on screen

if __name__ == "__main__":
    app.start()
