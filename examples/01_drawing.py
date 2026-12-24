"""Create: draw a picture with a few lines of code.

Run: python examples/01_drawing.py
"""

import play_kit as pk

app = pk.create_app(800, 600, "Drawing")


@app.on_draw
def draw(canvas):
    canvas.background("#101820")

    # x and y are always the center of the shape.
    canvas.circle(x=400, y=300, radius=80, fill="#00d4ff")
    canvas.rectangle(x=175, y=150, width=150, height=100, fill="#ff5733")

    # Outlines are drawn inside the edge; fill=None leaves just the outline.
    canvas.circle(620, 160, 60, fill=None, outline="gold", outline_width=8)

    # Transparency: an alpha in the color, or opacity on any shape.
    canvas.rectangle(400, 470, 500, 60, fill="#ffffff22", outline="#ffffff66")
    for i in range(10):
        canvas.rectangle(
            190 + i * 47, 470, 30, 30, fill="hot pink", rotation=i * 9, opacity=0.2 + i * 0.08
        )


app.start()
