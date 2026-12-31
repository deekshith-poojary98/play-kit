# Ember Crypt

Ember Crypt is a first-person shooter in the style of the 1990s, built with Play-Kit's public API.
Fight through three levels under an old graveyard, find the keys, and put out the Furnace.

## Install and run

The game needs the Play-Kit in this repository, which is newer than the one on PyPI. From the
repository root, with the project virtual environment active and Play-Kit installed by
`pip install -e .`:

```
python games/ember_crypt/game.py
```

The window is 1280×720.

## Controls

| Action | Input |
|---|---|
| Move and sidestep | W, A, S, D. The up and down arrows also move |
| Turn | Left and right arrows, or move the mouse |
| Fire | Space or left click |
| Go through a door | Walk up to it |
| Leave through the gate, press on cracked walls | E or Enter |
| Choose a weapon | 1 to 4 |
| Map of what you have seen | M |
| Pause | Esc or P |
| Sound on or off | N |

The pointer is hidden and held in the window while you play. Pause to get it back.

## Gameplay

- Reach the glowing gate at the end of each level. Orange and pale blue doors need a key.
- Cracked walls may hide a secret room.
- Red barrels explode, and set each other off.
- Armor takes half of every hit until it is used up.
- When you die, the level starts again with what you brought into it.
- The levels you have opened are saved in `.ember_crypt.json` in your home folder.

| Weapon | Use |
|---|---|
| Sidearm | Never runs out |
| Scattergun | Nine pellets. Best up close |
| Repeater | Fast and exact enough for long halls |
| Ember cannon | Explodes, and can hurt you too |

| Enemy | What to know |
|---|---|
| Husk | Slow, and claws at you |
| Hound | Fast, and leaps |
| Warden | Shoots blue bolts that you can sidestep |
| Shade | Throws fire that hits hard |
| The Furnace | The boss. Below half health it throws more fire |

## How it is built

| File | What it does |
|---|---|
| `levels.py` | The levels, drawn as text. The key to the letters is at the top |
| `data.py` | All numbers: weapons, enemies, and items |
| `sim.py` | All the rules, including the rays. It does not use Play-Kit |
| `bot.py` | Plays the whole game without a window |
| `light.py` | Works out the light, and paints the floor and ceiling of a level |
| `view.py` | Draws the world, its effects, and the weapon |
| `hud.py` | The status bar, the map, and lettering |
| `sounds.py` | Computes every sound, and plays them from where they happen |
| `game.py` | Screens, input, and the main loop |
| `storage.py`, `font.py` | The saved progress, and the pixel letters |
| `assets/` | The finished pictures |
| `tools/` | Paints the pictures |

The art is code-drawn. No image model was used. The figures and weapons are simple 3D shapes, turned
into pixel art from five sides. To paint them again, run `tools/build_art.py` with a Python that has
NumPy and Pillow. The game itself does not need them.

After a change to `levels.py` or `data.py`, run `python games/ember_crypt/bot.py`. It plays the whole
game eight times in about 20 seconds and shows whether each level can still be finished.

## Tests

```
python -m pytest games/ember_crypt/tests
```

Run each game's tests separately. The games have files with the same names, such as `game.py`,
which clash in a single run.
