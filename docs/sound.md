# Sound and music

This page needs Play-Kit 0.2.0.

## Sounds

`pk.load_sound(path)` loads a short sound, such as a jump or an explosion. `play()` starts
it, over anything that already plays:

```text
jump = pk.load_sound("sounds/jump.wav")


@app.on_update
def update(frame):
    if app.keyboard.was_pressed("space"):
        jump.play()
```

WAV, OGG, and MP3 files work. A file that is missing or is not a sound raises
`pk.ResourceError`. Load sounds once, before `app.start()`, and keep them in a variable.
They can only be played while the application runs, so play a first sound in
`@app.on_start`.

`play` has four options:

| Option | Meaning |
|---|---|
| `volume=1` | From 0 to 1 |
| `pan=0` | Where it comes from: -1 is left, 1 is right |
| `loop=False` | Repeat until it is stopped |
| `fade_in=0` | Seconds until it reaches its full volume |

At most 32 sounds play at once. After that, the oldest one that does not loop makes room.

## Control a sound while it plays

`play()` returns a `Playback`:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Engine")
hum = pk.Sound.from_samples([0.2, 0.2, -0.2, -0.2] * 500, rate=8000)
engine = None


@app.on_update
def update(frame):
    global engine
    if app.keyboard.was_pressed("space"):
        engine = hum.play(loop=True, fade_in=0.2)
    if engine:
        engine.pan = app.mouse.x / app.width * 2 - 1
        if app.keyboard.was_released("space"):
            engine.stop(fade_out=0.3)


app.start()
```

You can set its `volume`, `pan`, and `paused`, and read `playing`. After a sound has ended,
changing its playback does nothing. `sound.stop()` stops every playback of one sound.

## Music

`app.music` plays one long track at a time. It reads the file while it plays, so that a
whole song does not fill the memory:

```text
app.music.play("music/theme.ogg", fade_in=1)
app.music.volume = 0.4
```

Music repeats unless you pass `loop=False`. It may be called before `app.start()`; the
music then begins with the application. `app.music.paused = True` pauses it, and
`app.music.stop(fade_out=2)` ends it gently. Playing another track replaces the current one.

## Volume settings

`app.sound_volume` is the volume of all sounds, and `app.music.volume` that of the music.
Both go from 0 to 1. They multiply with the volume of each sound, and also change sounds
that already play.

## Sounds made by your program

`pk.Sound.from_samples(samples, rate=44100)` makes a sound from numbers between -1 and 1,
`rate` of them for each second:

```python
import math

import play_kit as pk

app = pk.create_app(800, 600, "Beep")
samples = [math.sin(i * 0.1) * (1 - i / 11025) for i in range(11025)]
beep = pk.Sound.from_samples(samples, rate=22050)


@app.on_update
def update(frame):
    if app.keyboard.was_pressed("space"):
        beep.play()


app.start()
```

Begin and end near 0, or you will hear a click.

## Without a sound device

A computer without a sound device gets one `pk.SoundUnavailableWarning`, and the program runs
on in silence. Programs that never load a sound do not open a device at all.

In tests with `run_headless`, nothing is heard. Sounds still take their normal time, counted
in frames, and `result.sounds` lists every sound that was played.

## See also

- [Getting started](getting-started.md)
- [API reference](api.md)
- `examples/12_sounds.py`
