# Images and sprites

Brightness, flashes, anchors, and `image.update` need Play-Kit 0.2.0. Animated sprites, glow, and
drawing into an image are explained in [Animation, particles, and effects](animation-and-effects.md).

An `Image` is decoded pixels. A `Sprite` is an image, or a rectangular region of
one, that you can place, scale, rotate, flip, and tint. Images are not drawn by
themselves: draw them with `canvas.image(...)` or keep a `Sprite` on screen with
`app.add(...)`.

## Load an image

`pk.load_image` reads a file and returns an `Image`. It works before the app
starts, and it does not need a window or a GPU. A complete program that writes
a PNG and loads it is `examples/05_images.py`.

You can also build an image from raw RGBA bytes, top row first:

```python
import play_kit as pk

pixels = bytes([255, 160, 40, 255]) * 16  # 4x4 orange pixels
image = pk.Image.from_bytes(pixels, 4, 4)
print(image.size)  # (width, height) in pixels
```

Loading the same file again returns the same `Image` while that object is still
in use. Different spellings of one file, such as a symlink or `folder/../player.png`,
also return the same object. Pass `cache=False` when you want a separate image.

If the file is missing, Play-Kit raises `pk.ResourceError`. That error is also a
`FileNotFoundError`. The message contains the resolved path and, when a nearby
filename is close, a suggestion.

Images can be at most 4096 by 4096 pixels. Larger images are rejected.

`Image.from_bytes` copies the bytes and does not use the load cache. By default
the bytes are straight alpha. Pass `premultiplied=True` only when the color
channels are already multiplied by alpha.

## Draw an image

```python
import play_kit as pk

app = pk.create_app(800, 600, "Image")
pixels = bytes([255, 160, 40, 255]) * (32 * 32)
image = pk.Image.from_bytes(pixels, 32, 32)


@app.on_draw
def draw(canvas):
    canvas.image(image, 400, 300, scale=4)


app.start()
```

`canvas.image` draws the image centered on `(x, y)` for the current frame only.
It accepts an `Image` or a path. A path is loaded with `pk.load_image`.

To place an image by a corner or an edge, name it with `anchor`:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Corners")
image = pk.Image.from_bytes(bytes([255, 160, 40, 255]) * (32 * 32), 32, 32)


@app.on_draw
def draw(canvas):
    canvas.image(image, 0, 0, anchor="top_left")
    canvas.image(image, app.width, app.height, anchor="bottom_right")


app.start()
```

The anchors are `"center"` (the default), `"top_left"`, `"top"`, `"top_right"`,
`"left"`, `"right"`, `"bottom_left"`, `"bottom"`, and `"bottom_right"`.
`canvas.rectangle` and `canvas.text` accept them too. An anchor only places the
drawing: a rotated image still turns around its center. Objects that you keep are
placed with `left`, `right`, `top`, and `bottom` instead.

## Sprites

A sprite is a persistent object, like a circle or a rectangle. Its `x` and `y`
are the center.

```python
import play_kit as pk

app = pk.create_app(800, 600, "Sprite")
pixels = bytes([40, 160, 255, 255]) * (24 * 24)
player = app.add(pk.Sprite(pk.Image.from_bytes(pixels, 24, 24), 400, 300))


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        player.x += 200 * frame.dt
    if app.keyboard.was_pressed("space"):
        player.rotation += 45


app.start()
```

The constructor is `pk.Sprite(image, x=0, y=0, *, width=None, height=None, scale=None, tint="white", brightness=1, flash=0, flash_color="white", flip_x=False, flip_y=False, smooth=True, rotation=0, opacity=1, visible=True, layer=0)`.

`image` may be an `Image` or a path. By default the sprite is drawn at the
image's pixel size.

Sizing rules:

- `scale` sets both axes. `scale=2` draws the image twice as large.
- `width` and `height` set the drawn size in pixels and update the scale.
- Passing `scale` together with `width` or `height` raises `ValueError`.
- `scale_x` and `scale_y` can be set separately. Reading `scale` raises
  `ValueError` when those two values differ.

`tint` multiplies the image color, so it can only darken. `flip_x` and `flip_y` mirror the image.
`smooth=False` uses nearest-neighbor sampling, which keeps pixel art sharp when
the sprite is scaled up. `smooth=True` is the default.

`sprite.contains(x, y)` tests the sprite's current width and height, including
rotation, the same way a rectangle is tested.

## Brightness and flashes

`brightness` makes an image darker (below 1) or brighter (above 1, up to 8). Colors
stop at white, and black stays black.

`flash` blends the image toward `flash_color`: 0 is the image, 1 is only its shape in
that color. It is made for the moment when something is hit:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Hit")
pixels = bytes([150, 40, 60, 255]) * (24 * 24)
enemy = app.add(pk.Sprite(pk.Image.from_bytes(pixels, 24, 24), 400, 300, scale=4))


@app.on_update
def update(frame):
    enemy.flash = max(0, enemy.flash - 5 * frame.dt)
    if app.mouse.was_pressed("left") and enemy.contains(app.mouse.x, app.mouse.y):
        enemy.flash = 1


app.start()
```

The order is `tint`, `brightness`, `flash`, and then `opacity`.

## Regions

`image.region(x, y, width, height)` returns a view of a rectangle inside the
image. The view shares pixels with the original. It does not copy them.

```python
import play_kit as pk

pixels = bytes([255, 90, 40, 255]) * (16 * 16)
sheet = pk.Image.from_bytes(pixels, 16, 16)
face = sheet.region(0, 0, 8, 16)
sprite = pk.Sprite(face, 400, 300, scale=3)
print(sprite.width, sprite.height)
```

A region can be drawn, loaded into a sprite, and unloaded like any other image.
Unloading a region asks the renderer to drop its copies of the shared pixels.
The original image and the other regions stay valid.

## Many pictures at full speed

- **Put small pictures on one sheet** and cut them out with `image.region`. All regions of a
  sheet are drawn together, however many there are. Separate images are fine too, as long as
  only a few of them take turns: the GPU renderer draws up to 16 together.
- **Make one picture of a background that never changes.** A board of 500 tiles is 500 things
  to draw. The same board as a single image is one.
- **Keep your regions and sprites.** Cut a sheet once at the start, not in every frame.

## Change the pixels

`image.update(pixels)` replaces the pixels of an image, for pictures that your program
computes while it runs. Everything that shows the image shows the new pixels:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Noise")
image = pk.Image.from_bytes(bytes(64 * 48 * 4), 64, 48)
app.add(pk.Sprite(image, 400, 300, scale=10, smooth=False))


@app.on_update
def update(frame):
    shade = frame.number % 256
    image.update(bytes([shade, 80, 255 - shade, 255]) * (64 * 48))


app.start()
```

This is faster than a new image in every frame. The size cannot change, and the bytes
are the same as for `Image.from_bytes`. Updating a region changes only that part.

An image from `pk.load_image` may be shared with other code that loaded the same file,
so updating it raises `ValueError`. Load it with `cache=False` to get your own.

## Unload and lifetime

You do not have to unload images. When the last `Image` for those pixels is
gone, Play-Kit releases the renderer's copies on the next frame.

`image.unload()` drops the renderer's copies immediately at the start of the
next frame. The image and its regions stay valid, and the next draw loads the
pixels again. Calling `unload()` twice is safe.

If the file on disk changes size or modification time, the next `load_image`
returns a new image with the new pixels. Images you already hold keep the pixels
they were loaded with.

## See also

- [Getting started](getting-started.md)
- [API reference](api.md)
- `examples/05_images.py`, `examples/06_sprites.py`, `examples/07_catch_the_star.py`,
  and `examples/10_picture_effects.py`
