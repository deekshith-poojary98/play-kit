<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/deekshith-poojary98/play-kit/main/docs/assets/play-kit-2d-logo-dark.png">
    <img src="https://raw.githubusercontent.com/deekshith-poojary98/play-kit/main/docs/assets/play-kit-2d-logo-light.png" alt="Play-Kit 2D: Build, Play, Create" width="480">
  </picture>
</p>

# Play-Kit

**A friendly Python framework for 2D graphics, animation, and games.**
Simple by default. Powerful when needed.

<p align="center">
  <img src="https://raw.githubusercontent.com/deekshith-poojary98/play-kit/main/games/gameplay.gif" alt="Gameplay from four games made with Play-Kit: a platformer, a first-person shooter, a tower defense game, and an arena shooter" width="640">
  <br>
  <em>Four games made with Play-Kit:
  <a href="https://github.com/deekshith-poojary98/play-kit/tree/main/games/skyline_fox">Skyline Fox</a>,
  <a href="https://github.com/deekshith-poojary98/play-kit/tree/main/games/ember_crypt">Ember Crypt</a>,
  <a href="https://github.com/deekshith-poojary98/play-kit/tree/main/games/project_bastion">Project Bastion</a>, and
  <a href="https://github.com/deekshith-poojary98/play-kit/tree/main/games/neon_survival">Neon Survival</a></em>
</p>

```python
import play_kit as pk

app = pk.create_app(800, 600, "Hello, Play-Kit")
ball = app.add(pk.Circle(x=100, y=300, radius=25, fill="orange"))


@app.on_update
def update(frame):
    ball.x += 200 * frame.dt
    if app.keyboard.is_down("space"):
        ball.y -= 200 * frame.dt


@app.on_draw
def draw(canvas):
    canvas.rectangle(x=400, y=590, width=800, height=20, fill="#2a3340")


app.start()
```

## Why Play-Kit

- **One object model.** A `pk.Circle` is the same thing whether you draw it once
  (`canvas.circle(...)`), keep it on screen (`app.add(...)`), animate it, or
  click it (`circle.contains(x, y)`).
- **One coordinate rule.** Pixels from the top-left; `x, y` is always the center.
- **Errors that help.** `Unknown key 'rigth'. Did you mean 'right'?`
- **Real GPU rendering, honestly reported.** Shapes render on the GPU via
  OpenGL 3.3 when a hardware driver is present, and on a CPU renderer otherwise.
  The fallback is never silent, and `app.backend` tells you exactly what is
  drawing and why. Both renderers produce the same picture (tested).
- **Testable.** `play_kit.testing.run_headless` runs your app for N frames with
  scripted input and no window, ready for CI.

## Install

Play-Kit needs Python 3.10 or newer:

```bash
pip install play-kit-2d
```

The package is `play-kit-2d` on PyPI and is imported as `play_kit`.

Then read **[Getting started](https://deekshith-poojary98.github.io/play-kit/getting-started/)**. The examples live in
this repository and can be run from a checkout:

```bash
python examples/01_drawing.py
python examples/02_bouncing_ball.py
python examples/03_keyboard_and_mouse.py
python examples/04_particles.py
python examples/05_images.py
python examples/06_sprites.py
python examples/07_catch_the_star.py
python examples/08_text_and_hud.py
python examples/09_fixed_update_and_mouse_lock.py
python examples/10_picture_effects.py
python examples/11_camera_and_groups.py
python examples/12_sounds.py
python examples/13_buttons_and_clicks.py
python examples/14_shapes_and_clipping.py
python examples/15_typing_and_events.py
python examples/16_gamepad_and_fullscreen.py
python examples/17_physics.py
python examples/18_network.py
python examples/19_scenes_and_time.py
python examples/20_tile_map.py
python examples/21_interface.py
python examples/22_effects.py
python examples/23_meteors.py
```

New to games? The [tutorial](https://deekshith-poojary98.github.io/play-kit/tutorial/) builds a complete
small one, step by step.

## Level editor

Play-Kit comes with an editor for levels made of tiles. It starts with a set of tiles, so you can draw
at once. It has layers behind and in front of the player, and Play lets you run and jump through the
level. Your game loads it with `pk.load_level("level.json")`:

```bash
python -m play_kit.editor level.json
```

## Games

Four complete games, built only with Play-Kit's public API. They are in this
repository, not in the PyPI package, so run them from a checkout:

| Game | What it is | Run |
|---|---|---|
| [Neon Survival](https://github.com/deekshith-poojary98/play-kit/tree/main/games/neon_survival) | Arena survival shooter | `python games/neon_survival/game.py` |
| [Skyline Fox](https://github.com/deekshith-poojary98/play-kit/tree/main/games/skyline_fox) | Side-scrolling platformer | `python games/skyline_fox/game.py` |
| [Project Bastion](https://github.com/deekshith-poojary98/play-kit/tree/main/games/project_bastion) | Tower defense with mazes | `python games/project_bastion/game.py` |
| [Ember Crypt](https://github.com/deekshith-poojary98/play-kit/tree/main/games/ember_crypt) | First-person shooter | `python games/ember_crypt/game.py` |

Each folder has a README with the controls. The games need Play-Kit 0.2.0 or newer.

## Status: 0.3.1

An early release: the API may still change before 1.0. What it can do:

- **Drawing:** circles, rectangles, ellipses, lines, polygons, arcs, curves, images, sprites, and
  text, also in your own fonts. Layers, groups, clipping, and drawing into images.
- **Worlds:** a camera, scenes with their own functions, tile maps with a level editor, and physics.
- **Movement and effects:** updates at any frame rate or at a fixed one, timers, smooth movement,
  animated sprites, particles, glow, flashes, and effects in GLSL.
- **Input:** keyboard, mouse, mouse lock, typed text, gamepads, joysticks, touch, and events.
- **Interface:** buttons, checkboxes, sliders, text fields, and clickable areas.
- **Sound** effects and music, and **networking** between programs.
- **Windows:** fullscreen, resizable, and several at once. Sharp on high-density displays, with
  vsync, and screenshots.
- **GPU and CPU renderers** with automatic selection, and headless testing.

See the [roadmap](https://deekshith-poojary98.github.io/play-kit/DEVELOPMENT_ROADMAP/).

Full documentation: https://deekshith-poojary98.github.io/play-kit/

### Platform support

| Platform | Status |
|---|---|
| macOS, Apple Silicon | **Verified**: full test suite, real windows and GPU, Python 3.10 to 3.13 |
| macOS, Intel | Not verified |
| Windows 10 / 11 | **Not verified**: CI passes, but its machines have no GPU, so the GPU renderer has never run on Windows |
| Linux desktop | **Not verified**: CI passes, with the GPU renderer on a software rasterizer only |

Raspberry Pi and the browser are out of scope for 0.x. Details, and exactly what
"verified" means, are in [docs/PLATFORMS.md](https://deekshith-poojary98.github.io/play-kit/PLATFORMS/).

### Known limitations

- The CPU renderer cannot guarantee vsync; with `vsync=True` it caps the frame
  rate at the display's refresh rate by sleeping instead.
- A vsynced GPU window waits for the display. While the display is asleep or
  locked it does not advance (use `vsync=False`, or `run_headless`, for
  unattended runs).
- The CPU renderer draws rotated rectangles and very large circles without
  antialiasing, and snaps ordinary circles to whole pixels (at most 0.5 px).
- One application per process; a second one raises `pk.LifecycleError`. One application can have
  several windows, and the CPU draws all but the first.
- The CPU renderer is slow at enlarging many pictures smoothly, above all when they turn or change size.
  Use `smooth=False`, or pictures that already have their final size.
- Effects need the GPU renderer. The CPU renderer draws without them, and warns.
- Physics is written in Python: about 150 bodies can move at once.
- Network messages are not encrypted. Networking is tested with several programs on one computer, not
  between computers.
- Real gamepads, joysticks, and touch screens have not been tested yet.
- `play_kit.testing` is provisional and may change before 1.0.

### Troubleshooting: "found upstream pygame instead of pygame-ce"

Upstream `pygame` and `pygame-ce` both install a package named `pygame`, and pip
lets both be installed, so whichever was installed last wins. Play-Kit needs
pygame-ce and says so when it finds the wrong one. Repair it with:

```bash
python -m pip uninstall -y pygame pygame-ce
python -m pip install pygame-ce
```

Use a virtual environment for Play-Kit projects so this cannot happen to other
programs.

## Documentation

- [Getting started](https://deekshith-poojary98.github.io/play-kit/getting-started/): install, draw, animate, interact, images, test
- [Tutorial](https://deekshith-poojary98.github.io/play-kit/tutorial/): your first complete game
- [Scenes and time](https://deekshith-poojary98.github.io/play-kit/scenes-and-time/): menus, pauses, timers, and smooth movement
- [Animation, particles, and effects](https://deekshith-poojary98.github.io/play-kit/animation-and-effects/): sparks, light, and shaders
- [Tile maps and the level editor](https://deekshith-poojary98.github.io/play-kit/tile-maps/)
- [Physics](https://deekshith-poojary98.github.io/play-kit/physics/)
- [Buttons, text fields, and windows](https://deekshith-poojary98.github.io/play-kit/interface/)
- [Playing over a network](https://deekshith-poojary98.github.io/play-kit/networking/)
- [Images and sprites](https://deekshith-poojary98.github.io/play-kit/images-and-sprites/): load, draw, scale, and unload images
- [Camera, groups, and layers](https://deekshith-poojary98.github.io/play-kit/camera-and-groups/): worlds larger than the window
- [Sound and music](https://deekshith-poojary98.github.io/play-kit/sound/): effects, music, and volume
- [Text](https://deekshith-poojary98.github.io/play-kit/text/): labels, scores, and HUD text
- [API reference](https://deekshith-poojary98.github.io/play-kit/api/): public names and defaults
- [Troubleshooting](https://deekshith-poojary98.github.io/play-kit/troubleshooting/)
- [API design](https://deekshith-poojary98.github.io/play-kit/API_DESIGN/): the public API and the reasoning behind it
- [Architecture](https://deekshith-poojary98.github.io/play-kit/ARCHITECTURE/): layers, lifecycle, decision records, risks
- [Rendering design](https://deekshith-poojary98.github.io/play-kit/RENDERING_DESIGN/): the GPU and CPU renderers
- [Performance](https://deekshith-poojary98.github.io/play-kit/PERFORMANCE/): measured benchmarks and guidelines
- [Roadmap](https://deekshith-poojary98.github.io/play-kit/DEVELOPMENT_ROADMAP/)
- [Platform support](https://deekshith-poojary98.github.io/play-kit/PLATFORMS/): what is verified, and what is not
- [Changelog](https://github.com/deekshith-poojary98/play-kit/blob/main/CHANGELOG.md) and the [Phase 2.6 report](https://deekshith-poojary98.github.io/play-kit/PHASE_2_6_REPORT/)
- Phase 2.5 audit: [report](https://deekshith-poojary98.github.io/play-kit/AUDIT_REPORT/),
  [performance baseline](https://deekshith-poojary98.github.io/play-kit/PERFORMANCE_BASELINE/),
  [backend compatibility](https://deekshith-poojary98.github.io/play-kit/BACKEND_COMPATIBILITY/),
  [resource management design](https://deekshith-poojary98.github.io/play-kit/RESOURCE_MANAGEMENT/),
  [Phase 3 recommendations](https://deekshith-poojary98.github.io/play-kit/PHASE_3_RECOMMENDATIONS/)

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                  # GPU and window tests skip, and are reported, when unavailable
pytest --require=gpu,window             # ...or fail instead, to prove they ran
ruff check . && ruff format --check . && mypy
python benchmarks/bench_shapes.py       # renderer benchmark
python benchmarks/window_smoke.py gpu   # opens a real window for ~2 seconds
```

MIT licensed.
