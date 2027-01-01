# Tutorial: your first game

In this tutorial you build **Meteors**, a complete small game: a ship that flies and shoots,
meteors that fall, points, lives, sounds, and a menu. It takes about half an hour. You need
Play-Kit 0.2.0 and a little Python: variables, functions, and `if`.

Make a file named `meteors.py`. In every step you add a piece of code **at the end of the file**,
and run the game to see what changed. To run it, this line must be the very last one:

```py title="Always at the end"
app.start()
```

If you get lost, the [whole program](#the-whole-program) is at the end of this page.

## Step 1: a window with a ship

```py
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
```

Add `app.start()` below it, and run `python meteors.py`. You see stars and a ship.

- `create_app` makes the program: 600 pixels wide and 800 high.
- A `Scene` is a list of things on screen. `level.add` puts something into it, and gives it back to
  you, so that you can keep it in a variable.
- Positions are pixels from the top left corner. `x` grows to the right, and `y` grows **down**. So
  720 is near the bottom.
- The ship is a picture that the program draws itself. If you have a picture of your own, write
  `pk.Sprite("ship.png", 300, 720)` instead.

## Step 2: fly

```py
@level.on_update
def fly(frame):
    keys = app.keyboard
    ship.x += (keys.is_down("right") - keys.is_down("left")) * 420 * frame.dt
    ship.x = min(max(ship.x, 40), 560)
```

Move the new lines above `app.start()`, run it, and press the arrow keys.

`@level.on_update` tells Play-Kit to call the function for every picture it shows, about 60 times
a second. `frame.dt` is the time since the last one. Multiplying by it makes 420 mean "pixels per
second", on slow and fast computers alike. The last line keeps the ship inside the window.

## Step 3: shoot

```py
shots = level.add(pk.Group())


@level.on_key_press
def shoot(key):
    if key == "space":
        shot = pk.Rectangle(ship.x, ship.top, 6, 24, fill="gold", corner_radius=3, glow=True)
        shots.add(shot)
        level.glide(shot, 0.8, y=-30, ease="steady", then=lambda: shots.remove(shot))
```

Every press of the space key makes one shot. `glide` moves it for you: within 0.8 seconds to
`y=-30`, which is above the window. `then` says what happens after that: the shot is removed.

All shots are in one `Group`. That will help in step 5, when we need to go through them.

## Step 4: meteors

```py
meteors = level.add(pk.Group())


def new_meteor():
    x = random.uniform(50, 550)
    meteor = pk.Circle(x, -50, random.uniform(20, 45), fill="#8d6e63", outline="#5d4037")
    meteors.add(meteor)
    seconds = random.uniform(2.5, 5)
    level.glide(meteor, seconds, y=860, ease="speed_up", then=lambda: meteors.remove(meteor))


level.every(0.7, new_meteor)
```

`level.every(0.7, new_meteor)` calls the function again and again, every 0.7 seconds. Each meteor
has its own size, place, and speed, because `random.uniform` picks a number between two others.

## Step 5: hit them

```py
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
```

- `shot.overlapping(meteors)` gives you all meteors that the shot touches.
- `Particles` are many small dots that fly apart and disappear. `burst(40)` lets 40 of them go.
- The sound is random noise that gets quieter. With a file, write `pk.load_sound("boom.wav")`.
- `list(shots)` makes a copy, because the loop takes shots out of the group while it goes through
  them.

You can call as many functions with `@level.on_update` as you like. Small ones that do one thing
are easier to understand than one that does everything.

## Step 6: a menu

```py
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
```

The menu is a second scene. Only one scene runs at a time, so no meteors fall while the menu is
there. `fade_to` changes to the level, and `@level.on_enter` runs each time that happens, to begin
a fresh game.

## Step 7: lives, and the end

```py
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
```

When a meteor hits the ship, the picture shakes, the ship flashes white, and a life is gone.
`pixels=True` counts only what you can see of the ship, not the empty corners of its picture. With
the last life gone, the game fades back to the menu, and the button starts a new one.

**That is a complete game.** Play it!

## Make it yours

- Let meteors fall faster the longer the game goes on: count the time in `on_update`, and use it in
  `new_meteor`.
- Add a strong meteor that needs three hits. Give it another color.
- Play music: `app.music.play("song.mp3")`.
- Remember the best score in a file.
- Play with a gamepad: `app.gamepad.left_stick` and `@level.on_gamepad_press`.

Where to read on:

- [Scenes and time](scenes-and-time.md) explains scenes, timers, and `glide`.
- [Animation, particles, and effects](animation-and-effects.md) makes things look good.
- [Tile maps and the level editor](tile-maps.md) is for games with levels.
- [Physics](physics.md) lets things fall, bounce, and roll by themselves.

## The whole program

```python title="examples/23_meteors.py"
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
```
