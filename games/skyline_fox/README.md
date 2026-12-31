# Skyline Fox

Skyline Fox is a side-scrolling platformer built with Play-Kit's public API. You are a small
fox in a blue hood, with a staff that throws sparks. Run and double-jump across a pastel city, throw sparks at rocket plums,
and reach the flag at the end of each level.

## Install and run

From the Play-Kit repository root, with the project virtual environment active:

```
python games/skyline_fox/game.py
```

The game needs the Play-Kit in this repository, which is newer than the one on PyPI:
`pip install -e .`

The window is 1280×720.

## Controls

| Action | Input |
|---|---|
| Run | Left and right arrows, or A and D |
| Jump | Space, W, Z, or up arrow. Hold for a higher jump, and press again in the air for a second one |
| Throw sparks | Hold X, J, or the left mouse button |
| Start, continue | Enter, Space, or click |
| Pause | P |
| Quit | Esc |

## Gameplay

- There are three levels: Morning Park, Sunset Yard, and Midnight Line.
- You have three stars of health and five lives. Losing all your stars, or falling, costs a life
  and returns you to the last checkpoint.
- Spikes, saws, and enemies cost one star. You then blink for a moment and cannot be hurt.
- Land on rocket plums and walkers, or hit them with sparks.
- Sparks also break wooden crates. Metal containers are solid.
- Coins are worth 10 points, and every 50 coins give a life. Crystals are worth 200 points, and
  chests hold 8 coins.
- Hearts restore one star.
- Finishing within two minutes earns 10 points for every second left.
- After a game over you restart the same level with a score of zero.
- The best score is saved in `.skyline_fox.json` in your home folder.

## How it is built

| File | What it does |
|---|---|
| `levels.py` | The levels, drawn as text. The key to the letters is at the top |
| `sim.py` | All the rules: movement, collisions, enemies, items. It does not use Play-Kit |
| `view.py` | Camera, scrolling city, sprites, particles, and HUD |
| `sprites/` | The characters and effects, drawn as text in PixelSpec files |
| `pixelspec.py` | Reads those files |
| `art.py`, `pixels.py`, `font.py` | The blocks, items, city, and lettering, painted in code. Packs every picture into one image |
| `game.py` | Screens, input, and the main loop |
| `solver.py` | Finds a way through each level, to prove that it can be finished |
| `storage.py` | The saved best score |

The art is code-drawn. No image model was used. Each letter in a sprite file is one pixel,
so you can edit it by hand. The `codeart2d` skill can preview and check it.

To change a level, edit its text in `levels.py`, then run
`python games/skyline_fox/solver.py`. It reports whether each level can be finished and
saves the winning moves, which the tests replay.

## Tests

```
python -m pytest games/skyline_fox/tests
```

Run each game's tests separately. The games have files with the same names, such as `game.py`,
which clash in a single run.
