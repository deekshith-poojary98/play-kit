# API reference

This page lists the public names exported by `play_kit`. It describes current
behavior. Design notes are in [API design](API_DESIGN.md).

Import the package as `play_kit`, usually `import play_kit as pk`.

## Application

`pk.create_app(width=800, height=600, title="Play-Kit", *, background="#111318", fps=60, backend="auto", vsync=True)`

Returns an `Application`. `background` is any [color](#colors). `backend` is
`"auto"`, `"gpu"`, or `"cpu"`. `fps=None` means no frame-rate cap.

| Member | Meaning |
|---|---|
| `app.start()` | Open the window and run until it closes or `app.stop()` |
| `app.stop()` | Ask the loop to finish the current frame and shut down |
| `app.add(obj)` | Keep a visual on screen and return it |
| `app.remove(obj)` | Stop drawing a visual |
| `app.scene` | The current `Scene`. Assign a new scene to switch |
| `app.draw(obj, ...)` | Draw existing objects for this frame |
| `app.width`, `app.height` | Window size in logical pixels |
| `app.keyboard`, `app.mouse` | Current input |
| `app.backend` | Which renderer is drawing, and why |
| `app.display` | Actual size, pixel scale, vsync, and refresh rate after start |

Hooks are decorators. The callback argument is optional:

| Hook | Called |
|---|---|
| `@app.on_start` | Once, after the window opens |
| `@app.on_update` | Every frame, before drawing. Receives a `Frame` |
| `@app.on_draw` | Every frame. Receives a `Canvas` |
| `@app.on_stop` | Once, during shutdown |

`Frame` has `dt` (seconds since the previous frame), `time` (seconds since
start), and `number` (frame count from 0).

One window per process. Starting a second window raises `pk.LifecycleError`.

## Canvas

The canvas is valid only inside `on_draw`. Each call draws for the current frame
and returns the object it drew.

| Method | Result |
|---|---|
| `canvas.background(color)` | Set this frame's background |
| `canvas.circle(x, y, radius=20, *, fill="white", outline=None, outline_width=2, opacity=1)` | Circle centered on `(x, y)` |
| `canvas.rectangle(x, y, width=40, height=40, *, fill="white", outline=None, outline_width=2, rotation=0, opacity=1)` | Rectangle centered on `(x, y)` |
| `canvas.image(image, x=0, y=0, *, width=None, height=None, scale=None, tint="white", flip_x=False, flip_y=False, smooth=True, rotation=0, opacity=1)` | Image or path, centered on `(x, y)` |
| `canvas.text(text, x=0, y=0, *, size=24, color="white", align="center", rotation=0, opacity=1)` | Text centered on `(x, y)` |
| `canvas.draw(*objects)` | Draw existing visuals once |

`x, y` is always the center. Coordinates are pixels from the top-left, and `y`
grows downward.

## Shapes and sprites

`pk.Circle(x, y, radius=20, *, fill="white", outline=None, outline_width=2, opacity=1, visible=True, layer=0)`

`pk.Rectangle(x, y, width=40, height=40, *, fill="white", outline=None, outline_width=2, rotation=0, opacity=1, visible=True, layer=0)`

`pk.Sprite(image, x=0, y=0, *, width=None, height=None, scale=None, tint="white", flip_x=False, flip_y=False, smooth=True, rotation=0, opacity=1, visible=True, layer=0)`

Every visual has `x`, `y`, `position`, `move(dx, dy)`, `rotation` (degrees,
clockwise), `opacity`, `visible`, `layer`, and edges `left`, `right`, `top`,
`bottom`. Higher `layer` values are drawn later. `contains(x, y)` tests whether
a point is inside the object. Rectangles and sprites include rotation.

`fill=None` draws only the outline. Outlines are drawn inside the edge.

Sprite sizing is described in [Images and sprites](images-and-sprites.md).

## Text

`pk.Text(text, x=0, y=0, *, size=24, color="white", align="center", rotation=0, opacity=1, visible=True, layer=0)`

`text` can be changed later. `size` is the font size in pixels. `align` is
`"left"`, `"center"`, or `"right"`. Details are in [Text](text.md).

## Images

| Call | Result |
|---|---|
| `pk.load_image(path, *, cache=True)` | Load a file. The same live file returns the same `Image` |
| `pk.Image.from_bytes(pixels, width, height, *, premultiplied=False)` | Image from RGBA bytes. The input is copied |
| `image.width`, `image.height`, `image.size` | Pixel size |
| `image.region(x, y, width, height)` | Shared view of a rectangle |
| `image.unload()` | Drop renderer copies. The image stays usable |

`pk.Image()` raises `TypeError`. Create images with `load_image` or
`Image.from_bytes`.

A missing file raises `pk.ResourceError`, which is also a `FileNotFoundError`.

## Input

`app.keyboard.is_down(*keys)` is true while any named key is held.
`was_pressed` and `was_released` are true only on the frame the key changed.

Key names include `"a"` to `"z"`, `"0"` to `"9"`, `"space"`, `"enter"`,
`"escape"`, `"tab"`, `"backspace"`, `"left"`, `"right"`, `"up"`, `"down"`,
`"shift"`, `"ctrl"`, `"alt"`, and `"f1"` to `"f12"`. An unknown name raises
`pk.InputError` with a suggestion.

`app.mouse.x`, `app.mouse.y`, and `app.mouse.position` are in logical pixels.
Mouse buttons are `"left"`, `"middle"`, and `"right"`.

## Colors

A color may be a name (`"gold"`, `"light blue"`), a hex string (`"#f80"`,
`"#ff8800"`, or with alpha `"#ff880080"`), or a tuple `(r, g, b)` or
`(r, g, b, a)` with channels from 0 to 255.

`pk.Color.parse(value)` returns a `pk.Color`. Invalid colors raise
`pk.ColorError`.

## Errors

`pk.PlayKitError` is the base. `ColorError` and `InputError` are also
`ValueError`. `BackendError` and `LifecycleError` are also `RuntimeError`.
`ResourceError` is also `OSError`. A missing image file is also a
`FileNotFoundError`.

Invalid numbers raise `ValueError` or `TypeError` when they are set, not later
when the frame is drawn.

## Testing

`play_kit.testing` is provisional and may change before 1.0.

```python
import play_kit as pk
from play_kit.testing import key_down, run_headless

app = pk.create_app(800, 600)
ball = app.add(pk.Circle(100, 300, 25, fill="orange"))


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        ball.x += 180 * frame.dt


result = run_headless(app, frames=60, backend="cpu", events={0: [key_down("right")]})
print(round(ball.x), result.pixel(280, 300))
```

`run_headless` runs the app for a fixed number of frames with no window.
