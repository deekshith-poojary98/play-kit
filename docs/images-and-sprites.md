# Images and sprites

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

The constructor is `pk.Sprite(image, x=0, y=0, *, width=None, height=None, scale=None, tint="white", flip_x=False, flip_y=False, smooth=True, rotation=0, opacity=1, visible=True, layer=0)`.

`image` may be an `Image` or a path. By default the sprite is drawn at the
image's pixel size.

Sizing rules:

- `scale` sets both axes. `scale=2` draws the image twice as large.
- `width` and `height` set the drawn size in pixels and update the scale.
- Passing `scale` together with `width` or `height` raises `ValueError`.
- `scale_x` and `scale_y` can be set separately. Reading `scale` raises
  `ValueError` when those two values differ.

`tint` multiplies the image color. `flip_x` and `flip_y` mirror the image.
`smooth=False` uses nearest-neighbor sampling, which keeps pixel art sharp when
the sprite is scaled up. `smooth=True` is the default.

`sprite.contains(x, y)` tests the sprite's current width and height, including
rotation, the same way a rectangle is tested.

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
- `examples/05_images.py`, `examples/06_sprites.py`, and `examples/07_catch_the_star.py`
