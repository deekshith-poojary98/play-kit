# Neon Survival

Neon Survival is a top-down arcade survival game built with Play-Kit's public
API. You pilot a cyan ship around a dark arena, dash through the swarm, chain
kills for combo score, and try to beat your best score for the current session.

## Install and run

From the Play-Kit repository root, with the project virtual environment active:

```
python neon_survival/game.py
```

The window is 800×600. Close it or press Esc to quit.

## Controls

| Action | Input |
|---|---|
| Move | WASD or arrow keys |
| Aim | Mouse cursor. The ship faces the cursor |
| Shoot | Hold left mouse button, or hold Space |
| Dash | Shift. Brief burst of speed and immunity |
| Start | Enter, Space, or click |
| Restart | R, Enter, or click |
| Quit | Esc |

## Gameplay

- Chasers are slower spinning diamonds and take three hits.
- Runners are faster darts that weave as they close in.
- Chargers close in, pause with a yellow telegraph, then charge along a locked line and recover.
- Early waves are mostly Chasers. Runners join in later, Chargers appear in small numbers, and every fifth wave is tougher.
- Each wave telegraphs spawn points, then sends a pack. Clear the arena to start the next wave.
- Enemy speed still rises gradually as you survive.
- A shot damages one enemy, knocks it back, then disappears.
- Dash with Shift to slip through a crowd.
- Powerups spawn in the arena and sometimes drop from kills. Fly over them to collect.
- Green HP repair restores 35 health, and it only appears or collects when that full heal can be used. Yellow RAPID speeds up shooting. Purple SHIELD blocks hits for a few seconds.
- The ship flashes white after a hit, keeps a purple ring while shielded, and turns brighter cyan while dashing. The HUD marks the dash recharge bar with DASH.
- Uncollected powerups blink, then disappear.
- Contact costs health. After a hit you are briefly immune, and the ship flashes.
- Kills in quick succession raise a combo multiplier.
- The run ends at 0 health.
- Score comes from defeated enemies. Best score lasts for the current session.

The game-over screen shows final score, survival time, best score, and how to restart.

## Project structure

```text
neon_survival/
    game.py      application setup, states, spawning, and the update loop
    actors.py    player, enemies, projectiles, and powerups
    collide.py   circle overlap using squared distance
    hud.py       menu, HUD, and game-over labels
    tests/       headless game-logic tests
    README.md
```

## How it uses Play-Kit

The game imports only `play_kit` and `play_kit.testing`. It does not use
Pygame, Turtle, OpenGL, or Play-Kit internals.

- `pk.create_app` opens the 800×600 window.
- `app.add` and `app.remove` keep persistent shapes on screen and take them off
  when an enemy, shot, or finished run is done.
- `@app.on_update` advances movement with `frame.dt`.
- `@app.on_draw` paints the arena grid, health and dash bars, crosshair, trails, particles, and wave banners.
- `app.keyboard` and `app.mouse` read movement, shooting, menus, and restart.
- `pk.Circle`, `pk.Rectangle`, and `pk.Text` draw the scene.
- `pk.Text.left`, `right`, and `top` pin HUD labels, because `x` and `y` are
  centers.
- Restart resets the same application. It does not call `app.start()` again.

## Tests

```
python -m pytest neon_survival/tests -q
```
