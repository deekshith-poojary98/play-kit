"""Buttons, a slider, checkboxes, a text field, and a second window.

They also work with the keyboard: Tab goes to the next one, and Enter or Space uses it.
"""

import play_kit as pk

app = pk.create_app(800, 600, "Interface", background="#161b26")
ball = app.add(pk.Circle(560, 300, 60, fill="tomato"))
greeting = app.add(pk.Text("Hello!", 560, 420, size=24, wrap=380))

app.add(pk.Text("Size", 180, 110, size=16, color="#9aa7c4"))
size = app.add(pk.Slider(180, 140, 10, 150, value=60))
glow = app.add(pk.Checkbox("Glow", 180, 200))
turning = app.add(pk.Checkbox("Move", 180, 245, checked=True))
glow.left = turning.left = 50
name = app.add(pk.TextField(180, 310, hint="Your name", most=40))
red, blue = pk.Button("Red", 115, 380, 120, color="#c0392b"), pk.Button("Blue", 245, 380, 120)
app.add(red, blue)
more = app.add(pk.Button("Open a window", 180, 450, 250, color="#3a4358"))


@size.on_change
def resize(value: float) -> None:
    ball.radius = value


@glow.on_change
def light(checked: bool) -> None:
    ball.glow = checked


@name.on_change
def greet(text: str) -> None:
    greeting.text = f"Hello, {text}!" if text else "Hello!"


@red.on_click
def make_red() -> None:
    ball.fill = "tomato"


@blue.on_click
def make_blue() -> None:
    ball.fill = "#58a6ff"


@more.on_click
def open_tools() -> None:
    more.enabled = False
    tools = app.open_window(260, 200, "Colors", background="#222a3a")
    tools.add(pk.Text("Click a color", 130, 30, size=18))
    for i, color in enumerate(["gold", "#7bc47f", "violet", "white"]):
        choice = tools.add(pk.Button("", 50 + i * 53, 110, 44, 44, color=color))

        @choice.on_click
        def choose(color: str = color) -> None:
            ball.fill = color

    @tools.on_stop
    def closed() -> None:
        more.enabled = True


@app.on_update
def update(frame: pk.Frame) -> None:
    if turning.checked:
        ball.x += 120 * frame.dt
        if ball.left > app.width:
            ball.right = 340


if __name__ == "__main__":
    app.start()
