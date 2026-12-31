# Project Bastion

Project Bastion is a tower-defense game built with Play-Kit's public API. Raiders pour out of the
gates and look for a way to your burning core. Build towers and traps in their way, upgrade them,
and survive 20 waves. Then play on without end.

## Install and run

From the Play-Kit repository root, with the project virtual environment active:

```
python games/project_bastion/game.py
```

The game needs the Play-Kit in this repository, which is newer than the one on PyPI:
`pip install -e .`

The window is 1280×720.

## Controls

| Action | Input |
|---|---|
| Choose a tower | 1 to 9, or click it in the bar |
| Build | Click a cell. Hold Shift to keep building |
| Cancel | Right-click or Esc |
| Open a tower's panel | Click the tower |
| Upgrade, sell, change target | U, X, T, or the buttons in the panel |
| Call the next wave early for extra gold | N, or the orange arrow |
| Show the enemies' routes | R, or the blue sign |
| Stop time, or let it run | Space or P. You can build while time stands still |
| Speed 1, 2, 3 | F, or the buttons at the lower right |
| Menu | Esc, when nothing is chosen |

Point at a tower in the bar, or at a wave card on the left, to read about it.

## Gameplay

- There are three maps. Sunken Court has one gate and is the easiest. The Crossing and Twin Gates have two.
- Towers block the way, so you can build a maze. You can never close it completely.
- Towers can also stand on brick walls. Nothing can be built within two cells of a gate.
- You start with 20 lives. Most enemies cost one, a Brute three, and a Warlord ten.
- Selling returns three quarters of what you spent.

| Tower | Cost | What it does | Masteries after level 3 |
|---|---|---|---|
| Ballista | 50 | Quick bolts that aim ahead of the target | Volley, Siege bolts |
| Spikes | 40 | A floor trap that enemies walk over | Barbs, Piston |
| Venom vat | 70 | Poison that ignores armor | Plague, Acid |
| Barricade | 15 | Only blocks the way | |
| Frost coil | 65 | Slows all in reach | Deep freeze, Brittle |
| Mortar | 110 | Blasts crowds on the ground, but nothing close by or in the air | Cluster, Quake |
| Arc orb | 125 | Lightning that jumps between enemies | Storm, Overload |
| Ruby lens | 150 | A steady ray that ignores armor | Prism, Focus |
| Saw thrower | 115 | Blades that cut through crowds and bounce off walls | Twin saws, Great saw |

| Enemy | What to know |
|---|---|
| Raider, Imp | Take the shortest way. Imps come in hundreds |
| Scout, Shaman | Take a longer way when it passes fewer towers. Shamans heal others |
| Knight, Brute, Warlord | Armor weakens each hit, so small, quick hits do little |
| Bat | Flies straight to the core, over everything |
| Slime | Splits into three imps |

The best wave on each map is saved in `.project_bastion.json` in your home folder.

## How it is built

| File | What it does |
|---|---|
| `maps.py` | The maps, drawn as text. The key to the letters is at the top |
| `routes.py` | Finds the way to the core from every cell at once |
| `data.py` | All numbers: towers, masteries, enemies, and waves |
| `sim.py` | All the rules. It does not use Play-Kit |
| `bot.py` | Plays whole battles without a window, to check the balance |
| `view.py` | Draws the battle and its effects |
| `hud.py` | The bars, the tower panel, and every button |
| `game.py` | Screens, input, and the main loop |
| `board_art.py`, `art.py`, `pixels.py`, `font.py` | Maps, towers, effects, and lettering, painted in code |
| `sprites/`, `pixelspec.py` | The enemies, drawn as text in PixelSpec files, and their reader |
| `storage.py` | The saved best waves |

The art is code-drawn. No image model was used.

To change the balance, edit `data.py`, then run `python games/project_bastion/bot.py`. It plays six
styles on every map in a few seconds and shows how far each one gets.

## Tests

```
python -m pytest games/project_bastion/tests
```

Run each game's tests separately. The games have files with the same names, such as `game.py`,
which clash in a single run.
