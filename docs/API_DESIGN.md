# API design

## Principles

1. **Simple by default, powerful when needed.** A window with a shape is five
   lines. Nothing has to be configured to get a good result.
2. **One object model.** Every visual is a `pk.Visual`. The same `pk.Circle` is
   drawn once, kept on screen, animated, and hit-tested.
3. **One coordinate rule.** Pixels, origin top-left, y down, `x, y` is the
   center of every object, rotation in degrees clockwise.
4. **Errors at the line that caused them, in plain words.** Values are validated
   when set, not when drawn. Misspellings get suggestions:
   `Unknown key 'rigth'. Did you mean 'right'?`
5. **No backend vocabulary.** No surfaces, contexts, blits, or key codes. Only
   names Play-Kit defines.
6. **Pythonic.** Keyword arguments with defaults, properties instead of
   getters/setters, decorators for callbacks, and nothing you must remember to
   close: the app cleans up after itself however it stops.

## The v0.1 public API

This sketch names the public calls. It is not a runnable program. Runnable
programs are in the [getting started](getting-started.md) guide and in
`examples/`.

```text
import play_kit as pk

app = pk.create_app(width=800, height=600, title="Play-Kit",
                    background="#111318", fps=60, backend="auto")

# Lifecycle hooks (decorators). The parameter is optional in every case.
@app.on_start            # def start(): ...
@app.on_update           # def update(frame): ...   frame.dt, frame.time, frame.number
@app.on_draw             # def draw(canvas): ...
@app.on_stop             # def stop(): ...

app.start()              # runs until the window closes or app.stop()
app.stop()

# Persistent objects
ball = app.add(pk.Circle(x=100, y=300, radius=25, fill="orange"))
box = app.add(pk.Rectangle(400, 300, width=80, height=40, rotation=15))
app.remove(ball)
app.scene = pk.Scene(...)          # switch what is on screen

# Object model (shared by everything)
ball.x, ball.y, ball.position, ball.move(dx, dy)
ball.left, ball.right, ball.top, ball.bottom     # settable edges
ball.width, ball.height, ball.radius
ball.rotation, ball.opacity, ball.visible, ball.layer
ball.fill, ball.outline, ball.outline_width      # fill=None: outline only
ball.contains(x, y)

# Immediate drawing, inside @app.on_draw only
canvas.background("#101820")
canvas.circle(x, y, radius, fill=..., outline=..., outline_width=..., opacity=...)
canvas.rectangle(x, y, width, height, fill=..., rotation=..., ...)
canvas.image(image, x, y, scale=...)             # image or path, this frame only
canvas.draw(obj, ...)                            # draw existing objects once

# Input
app.keyboard.is_down("left", "a")    # any of the keys
app.keyboard.was_pressed("space")    # only in the frame it went down
app.keyboard.was_released("space")
app.mouse.x, app.mouse.y, app.mouse.position
app.mouse.is_down("left"), app.mouse.was_pressed("right")

# Colors: "orange", "light blue", "#f80", "#ff880080", (255, 136, 0), (255, 136, 0, 128)
pk.Color.parse("orange").with_alpha(128).hex     # '#ffa50080'

# Diagnostics
app.backend          # pk.BackendInfo: kind, name, device, hardware_accelerated, reason
app.display          # pk.DisplayInfo: size, pixel_size, pixel_scale, vsync, refresh_rate
                     # (None until the app starts)

# Display options
pk.create_app(800, 600, vsync=True, fps=60)   # defaults; vsync=False presents as fast as possible
```

**Validation.** Numbers must be finite: `nan` and infinities raise `ValueError`, and
non-numbers (including `bool`) raise `TypeError`, naming the property:
`x must be a finite number, got nan.` This applies to every position, size,
rotation, opacity and the arguments of `move`. `layer` must be an `int` and
`visible` a `bool`. Validation happens on assignment and in constructors, so the
traceback points at your line, and a bad value can never reach a renderer.
Moving an object so far that its position would overflow also raises.

**Coordinates and HiDPI.** Everything public is in logical pixels, whatever the
display's density; `app.display.pixel_scale` says how many physical pixels one
logical pixel covers. Renderers draw at physical resolution so edges stay sharp.

**One window per process (0.x).** Starting a second window raises `LifecycleError`.
Use `app.scene = ...` to switch between scenes in one window.

Exceptions: `pk.PlayKitError` is the base of `ColorError` (also a `ValueError`),
`InputError` (also `ValueError`), `BackendError` and `LifecycleError` (also
`RuntimeError`), and `ResourceError` (also `OSError`). A missing image file is
also a `FileNotFoundError`. Invalid sizes raise `ValueError`, wrong types
`TypeError`. `pk.BackendFallbackWarning` reports a GPU-to-CPU fallback.

### Testing support (provisional)

```python
import play_kit as pk
from play_kit.testing import key_down, key_up, run_headless

app = pk.create_app(800, 600)
ball = app.add(pk.Circle(100, 300, 25, fill="orange"))


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        ball.x += 180 * frame.dt


result = run_headless(
    app,
    frames=60,
    dt=1 / 60,
    backend="cpu",
    events={0: [key_down("right")], 30: [key_up("right")]},
)
print(round(ball.x), result.pixel(190, 300))
```

`play_kit.testing` may change before 1.0.

## Refinements to the original sketches, and why

| Sketch | v0.1 | Reason |
|---|---|---|
| `@app.scene def main(canvas)` | `@app.on_draw def draw(canvas)` | "Scene" names the collection of persistent objects (`pk.Scene`, `app.scene`). Using the same word for a per-frame drawing callback would give it two meanings. All hooks share the `on_*` pattern. |
| `pk.object.circle(...)` appearing on screen by itself | `ball = app.add(pk.Circle(...))` | Creating an object shouldn't have hidden global side effects; objects can exist without being shown (templates, off-screen state, immediate drawing). `app.add` returns the object, so it stays one line. Avoids a module named `object`. |
| `app.input.is_down("left")` | `app.keyboard.is_down("left")`, `app.mouse.is_down("left")` | `"left"` is both an arrow key and a mouse button. Separate devices make every name unambiguous and leave room for `app.gamepads`. |
| `canvas.rectangle(x=100, y=100, ...)` at its corner | `x, y` is the center, like every other object | One rule for all shapes; rotation and alignment are consistent. `left`/`top` cover edge alignment. |
| `ball.x += 3` | `ball.x += 180 * frame.dt` taught everywhere | Per-frame steps change speed with the frame rate; `dt` is the habit we teach from the first animation. (`+= 3` still works.) |
| `app.load_sprite("player.png")` | `pk.load_image("player.png")` and `pk.Sprite` | Loading does not need a running app. `Image` is pixels, not a visual. A `Sprite` is the visual: `position`, `move`, `rotation`, `contains`, and `app.add` work as they do for shapes. Draw once with `canvas.image(...)`. |

## Conventions for future API

- New drawable things are `pk.Visual` subclasses with keyword-only style options,
  and a matching `canvas.<name>(...)` method that builds and draws one.
- Hooks are `app.on_<event>` decorators whose single parameter is optional.
- Names are full words (`rectangle`, not `rect`; `outline_width`, not `lw`).
- Colors are accepted anywhere as `ColorLike` and exposed as `pk.Color`.
- Anything returned to the user is a Play-Kit type or a builtin.

## Stability

Versions 0.x may change APIs, but every change will be listed in the changelog
with a migration note. Names starting with `_`, modules not re-exported from
`play_kit` (except `play_kit.testing`), and the draw-list layout are internal.
