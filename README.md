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

```
pip install play-kit          # Python 3.10+; or: pip install -e . from a checkout
```

Then read **[Getting started](docs/getting-started.md)** and run the examples:

```
python examples/01_drawing.py
python examples/02_bouncing_ball.py
python examples/03_keyboard_and_mouse.py
```

## Status: 0.1 in development

Works today: windows, circles and rectangles (fill, outline, rotation,
transparency), persistent objects and immediate drawing, layers and scene
switching, frame-rate-independent updates, keyboard and mouse input, GPU and
CPU renderers with automatic selection, headless testing.

Not yet: text, images/sprites, lines/polygons, audio, input event callbacks,
window options (resizable, fullscreen, HiDPI, vsync). See the
[roadmap](docs/DEVELOPMENT_ROADMAP.md).

### Known limitations

- On HiDPI/Retina screens the window renders at 1x and is scaled.
- Frames are paced by sleeping, not vsync; very fast motion may show slight judder.
- The CPU renderer snaps circles to whole pixels (≤ 0.5 px) and draws rotated
  rectangles without antialiasing.
- `pygame-ce`, used internally, conflicts with the original `pygame` package in
  the same environment. Use a virtual environment.
- Verified on macOS (Apple silicon). Linux and Windows are covered by the CI
  configuration but not yet verified on hardware.
- `play_kit.testing` is provisional and may change before 1.0.

## Documentation

- [Getting started](docs/getting-started.md): install, draw, animate, interact, test
- [API design](docs/API_DESIGN.md): the public API and the reasoning behind it
- [Architecture](docs/ARCHITECTURE.md): layers, lifecycle, decision records, risks
- [Rendering design](docs/RENDERING_DESIGN.md): the GPU and CPU renderers
- [Performance](docs/PERFORMANCE.md): measured benchmarks and guidelines
- [Roadmap](docs/DEVELOPMENT_ROADMAP.md)
- Phase 2.5 audit: [report](docs/AUDIT_REPORT.md),
  [performance baseline](docs/PERFORMANCE_BASELINE.md),
  [backend compatibility](docs/BACKEND_COMPATIBILITY.md),
  [resource management design](docs/RESOURCE_MANAGEMENT.md),
  [Phase 3 recommendations](docs/PHASE_3_RECOMMENDATIONS.md)

## Development

```
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                  # GPU tests skip when no OpenGL is available
ruff check . && ruff format --check . && mypy
python benchmarks/bench_shapes.py       # renderer benchmark
python benchmarks/window_smoke.py gpu   # opens a real window for ~2 seconds
```

MIT licensed.
