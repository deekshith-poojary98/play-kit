"""Polygons, ellipses, arcs, curves, round corners, and drawing only inside a frame.

Run: python examples/14_shapes_and_clipping.py
"""

import math

import play_kit as pk

app = pk.create_app(800, 600, "Shapes and clipping", background="#16202c")


def star(x, y, outer, inner):
    points = []
    for i in range(10):
        radius = inner if i % 2 else outer
        angle = math.radians(i * 36 - 90)
        points.append((x + math.cos(angle) * radius, y + math.sin(angle) * radius))
    return points


spinner = app.add(pk.Polygon(star(130, 130, 80, 36), fill="gold", outline="white"))
app.add(pk.Ellipse(330, 130, 160, 90, fill="#3a7be8", outline="white", rotation=-15))
app.add(pk.Rectangle(560, 130, 200, 120, corner_radius=28, fill="#2b3a4d", outline="#5a6675"))
app.add(pk.Text("Round corners", 560, 130, size=22))

# A gauge is a dark ring with a bright arc on it. 0 degrees points right, and 90 down.
app.add(pk.Arc(130, 330, 60, 135, 405, thickness=14, color="#2b3a4d"))
gauge = app.add(pk.Arc(130, 330, 60, 135, 135, thickness=14, color="lime"))
cooldown = app.add(pk.Arc(330, 330, 60, -90, 0, thickness=None, color="tomato"))


@app.on_update
def update(frame):
    spinner.rotation += 30 * frame.dt
    level = 0.5 + 0.5 * math.sin(frame.time)
    gauge.end = 135 + 270 * level
    cooldown.end = -90 + frame.time * 90 % 360


@app.on_draw
def draw(canvas):
    # A window into something larger: whatever reaches out of the frame is cut off.
    with canvas.clip(600, 400, 340, 200):
        canvas.rectangle(600, 400, 340, 200, fill="#0d141c")
        for i in range(3):
            wave = [
                (430 + step * 20, 400 + math.sin(step / 2 + i * 2) * (60 + 40 * i))
                for step in range(18)
            ]
            canvas.curve(wave, thickness=6, color=["#00d4ff", "#ff5733", "#ffd700"][i])
        canvas.circle(gauge.end + 380, 320, 40, fill="white", opacity=0.4)
    canvas.rectangle(600, 400, 340, 200, fill=None, outline="white")


app.start()
