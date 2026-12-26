# Text

`pk.Text` draws a string with the default font. No font file is required.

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

The constructor is `pk.Text(text, x=0, y=0, *, size=24, color="white", align="center", rotation=0, opacity=1, visible=True, layer=0)`.

`align` is `"left"`, `"center"`, or `"right"`. It matters when the string has
more than one line. Use `"\n"` for a line break.

`canvas.text(...)` takes the same options and draws for the current frame only.

## Characters

Text supports Basic Latin: letters, digits, spaces, and the usual punctuation
on a US keyboard. A newline starts a new line. Any other character raises
`ValueError` when the text is set.

The default font is pygame-ce's `freesansbold.ttf`. That binary is GNU FreeFont
FreeSans Bold, revision 0.4, with copyright `Copyright 2002 Free Software
Foundation.` pygame later changed one OS/2 metadata field in the file. The
font's own license notice is a GNU GPL notice. GNU currently publishes GNU
FreeFont under the GNU General Public License, version 3 or later, with a
special font-embedding exception.

Play-Kit loads that font from the installed pygame-ce package at runtime. It
does not ship or redistribute the TTF, and it does not expose font files or
backend font objects. pygame-ce itself is licensed under the GNU Lesser
General Public License; that is the license of the pygame-ce library, not of
the font. Using the font to draw text does not change Play-Kit's MIT license.

## See also

- [Getting started](getting-started.md)
- [API reference](api.md)
- `examples/08_text_and_hud.py`
