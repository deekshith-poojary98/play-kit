# Text

`pk.Text` draws a string. It has a default font, so no font file is required.
[Your own fonts](#your-own-fonts) and `anchor` need Play-Kit 0.2.0.

```python
import play_kit as pk

app = pk.create_app(800, 600, "Text")
title = app.add(pk.Text("Hello, Play-Kit!", 400, 240, size=36, color="#7af0ff"))
score = app.add(pk.Text("Score: 0", 0, 0, size=24))
score.left = 20
score.top = 20


@app.on_update
def update(frame):
    score.text = f"Score: {frame.number}"
    score.left = 20
    score.top = 20


@app.on_draw
def draw(canvas):
    canvas.text("Press Esc to quit", 400, 540, size=18, color="#9bb0c9")
    if app.keyboard.was_pressed("escape"):
        app.stop()


app.start()
```

`x` and `y` are the center of the text box. `left`, `right`, `top`, and `bottom`
work as they do for shapes. Changing `text` or `size` changes `width` and
`height`. If a label is pinned by `left` or `top`, set that edge again after the
change.

The constructor is `pk.Text(text, x=0, y=0, *, size=24, font=None, color="white", align="center", wrap=None, rotation=0, opacity=1, visible=True, layer=0, glow=False)`.

`align` is `"left"`, `"center"`, or `"right"`. It matters when the string has
more than one line. Use `"\n"` for a line break. With `wrap=300`, a text breaks into lines by
itself, between words, so that it is never wider than 300 pixels. `None` turns that off. It needs
Play-Kit 0.2.0.

`canvas.text(...)` takes the same options and draws for the current frame only. It
also takes `anchor`, which says what point `x` and `y` are:
`canvas.text("Score", 20, 20, anchor="top_left")`. The names are listed in
[Images and sprites](images-and-sprites.md#draw-an-image).

## Your own fonts

`pk.load_font(path)` loads a TrueType or OpenType file. Give it to any text:

```text
title_font = pk.load_font("fonts/Title.ttf")
title = app.add(pk.Text("Café", 400, 100, size=48, font=title_font))
```

`font` also accepts the path itself. Loading the same file again returns the same font.
Fonts stay in memory until the program ends. Use `pk.load_font(path, smooth=False)` for
pixel fonts, at the size they were drawn for or a whole multiple of it.

Letters can also come from a picture. `pk.Font.from_image` cuts it into cells of one
size, from left to right and then row by row:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Pixel letters")
rows = ["#.#.###", "#.#..#.", "###..#.", "#.#..#.", "#.#.###"]  # H and I, 3 wide, 1 apart
pixels = b"".join(bytes([255, 255, 255, 255 * (dot == "#")]) for row in rows for dot in row + ".")
font = pk.Font.from_image(pk.Image.from_bytes(pixels, 8, 5), "HI", 4, 5, spacing=0)
app.add(pk.Text("HI HI", 400, 300, size=50, font=font, color="gold"))

app.start()
```

`spacing` is the gap after each letter in pixels of the picture, 1 by default. `size` is
the height of a cell on the canvas, so whole multiples of the cell height look sharpest.
Draw the letters white if you want to color them. Pass `smooth=True` for letters that are
not pixel art.

## Characters

The default font supports Basic Latin: letters, digits, spaces, and the usual punctuation
on a US keyboard. A newline starts a new line. Any other character raises
`ValueError` when the text is set. Your own fonts support every character that they
contain, one after another from left to right. Right-to-left and joined scripts are
not shaped.

The default font is pygame-ce's `freesansbold.ttf`. That binary is GNU FreeFont
FreeSans Bold, revision 0.4, with copyright `Copyright 2002 Free Software
Foundation.` pygame later changed one OS/2 metadata field in the file. The
font's own license notice is a GNU GPL notice. GNU currently publishes GNU
FreeFont under the GNU General Public License, version 3 or later, with a
special font-embedding exception.

Play-Kit loads that font from the installed pygame-ce package at runtime. It
does not ship or redistribute the TTF, and it does not expose backend font
objects. pygame-ce itself is licensed under the GNU Lesser
General Public License; that is the license of the pygame-ce library, not of
the font. Using the font to draw text does not change Play-Kit's MIT license.

## See also

- [Getting started](getting-started.md)
- [API reference](api.md)
- `examples/08_text_and_hud.py` and `examples/10_picture_effects.py`
