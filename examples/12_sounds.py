"""Sounds made by the program itself, so this example needs no sound files.

Play notes with the keys A to K, or click: the note comes from where you click.
Hold Space for an engine. Up and Down change the volume of everything.

Run: python examples/12_sounds.py
"""

import math

import play_kit as pk

app = pk.create_app(800, 400, "Sounds", background="#14121f")
RATE = 22050


def bell(pitch):
    """A tone that fades out, with two quieter tones above it."""
    samples = []
    for i in range(RATE):
        time = i / RATE
        wave = sum(math.sin(time * math.tau * pitch * n) / n**2 for n in (1, 2, 3))
        samples.append(0.5 * wave * math.exp(-time * 5) * min(1, time * 200))
    return pk.Sound.from_samples(samples, rate=RATE)


# A loop sounds smooth when it ends where it began: here after exactly 8 waves of 80 Hz.
engine_sound = pk.Sound.from_samples(
    [0.4 * math.sin(i / RATE * math.tau * 80) ** 3 for i in range(RATE // 10)], rate=RATE
)
KEYS = "asdfghjk"
PITCHES = [262, 294, 330, 349, 392, 440, 494, 523]
notes = [bell(pitch) for pitch in PITCHES]
bars = [
    app.add(pk.Rectangle(100 + i * 86, 200, 74, 200 - i * 14, fill="#5a4fcf")) for i in range(8)
]
labels = [app.add(pk.Text(KEYS[i].upper(), bars[i].x, 200)) for i in range(8)]
engine = None


def play(number, pan=0.0):
    notes[number].play(volume=0.8, pan=pan)
    bars[number].opacity = 0.4


@app.on_update
def update(frame):
    global engine
    keys = app.keyboard
    for bar in bars:
        bar.opacity = min(1, bar.opacity + 2 * frame.dt)
    for number, key in enumerate(KEYS):
        if keys.was_pressed(key):
            play(number)
    if app.mouse.was_pressed("left"):
        for number, bar in enumerate(bars):
            if bar.contains(app.mouse.x, app.mouse.y):
                play(number, pan=app.mouse.x / app.width * 2 - 1)

    if keys.was_pressed("space"):
        engine = engine_sound.play(loop=True, volume=0.5, fade_in=0.2)
    elif keys.was_released("space") and engine:
        engine.stop(fade_out=0.3)

    change = (keys.is_down("up") - keys.is_down("down")) * frame.dt
    app.sound_volume = min(1, max(0, app.sound_volume + change))
    if keys.was_pressed("escape"):
        app.stop()


@app.on_draw
def draw(canvas):
    canvas.text(f"Volume {app.sound_volume:.0%}", 20, 20, size=18, anchor="top_left")


app.start()
