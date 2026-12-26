# Play-Kit

**A friendly Python framework for 2D graphics, animation, and games.**
Simple by default. Powerful when needed.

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

Play-Kit is not on PyPI yet. Install it from a checkout (Python 3.10 or newer):

```
pip install -e path/to/play-kit
```

Then read **[Getting started](docs/getting-started.md)** and run the examples:

```
python examples/01_drawing.py
python examples/02_bouncing_ball.py
python examples/03_keyboard_and_mouse.py
python examples/04_particles.py
python examples/05_images.py
python examples/06_sprites.py
python examples/07_catch_the_star.py
python examples/08_text_and_hud.py
```

## Status: 0.1 in development

Works today: windows, circles and rectangles (fill, outline, rotation,
transparency), images and sprites, text, persistent objects and immediate
drawing,
layers and scene switching, frame-rate-independent updates, keyboard and mouse
input, GPU and CPU renderers with automatic selection, headless testing.

Also works: vsync (`pk.create_app(vsync=False)` to turn it off), HiDPI
rendering with coordinates that stay in logical pixels, `app.display` (real
size, pixel scale, refresh rate, vsync), and clear errors for invalid values,
a second window, and a broken pygame installation.

Not yet: lines and polygons, audio, input event callbacks, resizable and
fullscreen windows. See the [roadmap](docs/DEVELOPMENT_ROADMAP.md).

Full documentation: https://deekshith-poojary98.github.io/play-kit/

### Platform support

| Platform | Status |
|---|---|
| macOS, Apple Silicon | **Verified**: full test suite, real windows and GPU, Python 3.10 to 3.13 |
| macOS, Intel | Not verified |
| Windows 10 / 11 | **Not verified**: CI passes, but its machines have no GPU, so the GPU renderer has never run on Windows |
| Linux desktop | **Not verified**: CI passes, with the GPU renderer on a software rasterizer only |

Raspberry Pi and the browser are out of scope for 0.x. Details, and exactly what
"verified" means, are in [docs/PLATFORMS.md](docs/PLATFORMS.md).

### Known limitations

- The CPU renderer cannot guarantee vsync; with `vsync=True` it caps the frame
  rate at the display's refresh rate by sleeping instead.
- A vsynced GPU window waits for the display. While the display is asleep or
  locked it does not advance (use `vsync=False`, or `run_headless`, for
  unattended runs).
- The CPU renderer draws rotated rectangles and very large circles without
  antialiasing, and snaps ordinary circles to whole pixels (at most 0.5 px).
- One window per process in 0.x; a second one raises `pk.LifecycleError`.
- `play_kit.testing` is provisional and may change before 1.0.

### Troubleshooting: "found upstream pygame instead of pygame-ce"

Upstream `pygame` and `pygame-ce` both install a package named `pygame`, and pip
lets both be installed, so whichever was installed last wins. Play-Kit needs
pygame-ce and says so when it finds the wrong one. Repair it with:

```
python -m pip uninstall -y pygame pygame-ce
python -m pip install pygame-ce
```

Use a virtual environment for Play-Kit projects so this cannot happen to other
programs.

## Documentation

- [Getting started](docs/getting-started.md): install, draw, animate, interact, images, test
- [Images and sprites](docs/images-and-sprites.md): load, draw, scale, and unload images
- [Text](docs/text.md): labels, scores, and HUD text
- [API reference](docs/api.md): public names and defaults
- [Troubleshooting](docs/troubleshooting.md)
- [API design](docs/API_DESIGN.md): the public API and the reasoning behind it
- [Architecture](docs/ARCHITECTURE.md): layers, lifecycle, decision records, risks
- [Rendering design](docs/RENDERING_DESIGN.md): the GPU and CPU renderers
- [Performance](docs/PERFORMANCE.md): measured benchmarks and guidelines
- [Roadmap](docs/DEVELOPMENT_ROADMAP.md)
- [Platform support](docs/PLATFORMS.md): what is verified, and what is not
- [Changelog](CHANGELOG.md) and the [Phase 2.6 report](docs/PHASE_2_6_REPORT.md)
- Phase 2.5 audit: [report](docs/AUDIT_REPORT.md),
  [performance baseline](docs/PERFORMANCE_BASELINE.md),
  [backend compatibility](docs/BACKEND_COMPATIBILITY.md),
  [resource management design](docs/RESOURCE_MANAGEMENT.md),
  [Phase 3 recommendations](docs/PHASE_3_RECOMMENDATIONS.md)

## Development

```
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                  # GPU and window tests skip, and are reported, when unavailable
pytest --require=gpu,window             # ...or fail instead, to prove they ran
ruff check . && ruff format --check . && mypy
python benchmarks/bench_shapes.py       # renderer benchmark
python benchmarks/window_smoke.py gpu   # opens a real window for ~2 seconds
```

MIT licensed.
