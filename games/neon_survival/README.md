# Neon Survival

Neon Survival is a top-down arcade survival game built with Play-Kit's public
API. You are a small cyan hero in a dark, glowing arena. Dash through the swarm, chain
kills for combo score, collect gems, choose upgrades, and try to beat your best score.

## Install and run

From the Play-Kit repository root, with the project virtual environment active:

```
python games/neon_survival/game.py
```

The game needs the Play-Kit in this repository, which is newer than the one on PyPI:
`pip install -e .`

The window is 1280×720. The world is nine screens in size and scrolls with you. Close it or press Esc to quit.

## Controls

| Action | Input |
|---|---|
| Move | WASD or arrow keys |
| Aim | Mouse cursor. The hero looks toward the cursor |
| Shoot | Hold left mouse button, or hold Space |
| Dash | Shift. Brief burst of speed and immunity |
| Start | Enter, Space, or click |
| Choose an upgrade | 1, 2, 3, or click a card |
| Pause | P |
| Restart | R, Enter, or click |
| Quit | Esc |

## Gameplay

- Chasers are slower ghosts and take three hits.
- Runners are small, fast critters that weave as they close in.
- Chargers are horned beasts that close in, pause with a yellow telegraph, then charge along a locked line and recover.
- Early waves are mostly Chasers. Runners join in later, Chargers appear in small numbers, and every fifth wave is led by Titans.
- Titans are huge and slow, and throw rings of embers. Slashes put embers out.
- Later waves arrive in packs, and Chasers and Chargers slowly gain health.
- Defeated enemies leave gems. Collect enough to level up, then pick one of three upgrades.
  The fight waits while you choose. Upgrades last until the run ends.
- The camera follows you and stops at the glowing border around the world. Small lights at the
  edge of the screen point to enemies out of view, and enemies you outrun come back.
- Each wave telegraphs spawn points around you, then sends a pack. Clear the arena to start the next wave.
- Enemy speed still rises gradually as you survive.
- A shot damages one enemy, knocks it back, then disappears.
- Dash with Shift to slip through a crowd.
- Powerups spawn in the arena and sometimes drop from kills. Fly over them to collect.
- Green HP repair restores 35 health, and it appears and can be collected only when that full heal can be used. Yellow RAPID speeds up shooting. Purple SHIELD blocks hits for a few seconds.
- The thorned ring burns enemies that stay inside it: 1 damage every 0.4 seconds.
- Every third shot swings a crescent slash that cuts each enemy in its arc once for 1 damage.
  Dashing swings a wider one that deals 2.
- The hero flashes white after a hit, turns purple while shielded, and turns brighter cyan
  while dashing. The HUD marks the dash recharge bar with DASH.
- Slashes and dashes break crates, which hold gems and sometimes a powerup. Rocks are only
  scenery. Neither blocks your way.
- Uncollected powerups blink, then disappear.
- Contact costs health. After a hit you are briefly immune, and the hero flashes.
- Kills in quick succession raise a combo multiplier.
- The run ends at 0 health.
- Score comes from defeated enemies. The best score is saved in
  `.neon_survival.json` in your home folder. Delete that file to reset it.

The game-over screen shows final score, survival time, best score, and how to restart.

## Art

The art is code-drawn. No image model was used. The creatures are text files in `sprites/`, in which
each letter is one pixel. They are drawn in greys, and the game's tint gives them their color. You
can edit them by hand, and the `codeart2d` skill can preview and check them.

## Project structure

```text
games/neon_survival/
    game.py      application setup, states, spawning, and the update loop
    actors.py    player, enemies, projectiles, powerups, gems, and embers
    crowd.py     keeps enemies from standing on top of each other
    upgrades.py  levels and the upgrades to choose from
    storage.py   the saved best score
    art.py       pixel art, glow, and lettering, all built in code
    world.py     the camera, the scrolling ground, scenery, and the border
    collide.py   circle overlap using squared distance
    hud.py       menu, HUD, and game-over labels
    tests/       headless game-logic tests
    README.md
```

## How it uses Play-Kit

The game imports only `play_kit` and `play_kit.testing`. It does not use
Pygame, Turtle, OpenGL, or Play-Kit internals.

- `pk.create_app` opens the 1280×720 window.
- `pk.Image.from_bytes` turns small drawings in `art.py` into images. The game ships no
  image files. Each picture has a sharp core and a blurred copy that makes the glow.
- `app.add` and `app.remove` keep persistent sprites on screen and take them off
  when an enemy, shot, or finished run is done.
- `@app.on_update` advances movement with `frame.dt`.
- `@app.on_draw` paints the auras, slashes, lightning, particles, crosshair, lettering, and bars.
- The camera is part of the game. Actors keep world positions, and their sprites are placed
  at those positions minus the camera's.
- `app.keyboard` and `app.mouse` read movement, shooting, menus, and restart.
- `pk.Sprite` with `tint` lets one white picture change color for hits, warnings, and
  shields. Hidden `pk.Circle` objects hold positions for collision.
- Restart resets the same application. It does not call `app.start()` again.

## Tests

```
python -m pytest games/neon_survival/tests -q
```
