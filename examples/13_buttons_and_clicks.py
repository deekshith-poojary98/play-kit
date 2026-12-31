"""Buttons, a panel that covers the board behind it, and dragging.

Click the board to plant a dot, or drag the slider. A click on the panel never plants
anything behind it.

Run: python examples/13_buttons_and_clicks.py
"""

import play_kit as pk

app = pk.create_app(800, 600, "Buttons and clicks", background="#16202c")


class Button:
    """A rectangle, a label, and the area that notices the mouse."""

    def __init__(self, text, x, y, color):
        self.color = color
        self.box = pk.Rectangle(x, y, 160, 44, fill=color, outline="white", outline_width=0)
        self.area = pk.ClickArea(x, y, 160, 44)
        panel.add(self.box, pk.Text(text, x, y, size=20), self.area)

    def show_state(self):
        held = self.area.is_down() and self.area.hovered
        self.box.outline_width = 2 if self.area.hovered else 0
        self.box.opacity = 0.6 if held else 1.0


board = app.add(pk.ClickArea(400, 300, 800, 600))
dots = app.add(pk.Group())

# Everything on the panel moves with it, the clickable areas too.
panel = app.add(pk.Group(x=680, y=150, layer=1))
panel.add(pk.Rectangle(0, 0, 200, 240, fill="#2b3a4d"), pk.ClickArea(0, 0, 200, 240))
colors = [Button("Orange", 0, -80, "#e8833a"), Button("Blue", 0, -26, "#3a7be8")]
clear = Button("Clear", 0, 28, "#5a6675")
panel.add(pk.Line(-80, 86, 80, 86, thickness=4, color="#5a6675"))
knob = panel.add(pk.Circle(0, 86, 12, fill="white"))
grip = panel.add(pk.ClickArea(0, 86, 180, 32))

color = colors[0].color


@app.on_update
def update(frame):
    global color
    for button in (*colors, clear):
        button.show_state()
    for button in colors:
        if button.area.was_clicked():
            color = button.color
    if clear.area.was_clicked():
        dots.clear()

    # A held area stays held when the pointer leaves it, so the slider can be dragged.
    if grip.is_down():
        knob.x = min(max(app.mouse.x - panel.x, -80), 80)

    if board.was_pressed():
        size = 20 + knob.x / 5
        dots.add(pk.Circle(app.mouse.x, app.mouse.y, size, fill=color))


app.start()
