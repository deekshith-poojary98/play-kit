"""Writing messages, a list that scrolls with the wheel, and drawing by hand.

Type and press Enter to send. Turn the wheel over the messages to scroll. Hold the left
mouse button on the right side to draw: every movement counts, however fast it is.

Run: python examples/15_typing_and_events.py
"""

import play_kit as pk

app = pk.create_app(800, 600, "Typing and events", background="#16202c")

LINE = 30
messages = ["Welcome!", "Type something and press Enter."]
draft = ""
scroll = 0.0

box = app.add(pk.ClickArea(210, 260, 380, 480))
strokes = app.add(pk.Group())
font = pk.Text("").font


@app.on_text
def text(letters):
    global draft
    # The default font has no accents. A font file shows the letters of other languages.
    if font.supports(letters) and len(draft) < 24:
        draft += letters


@app.on_key_press
def key(name):
    global draft, scroll
    if name == "enter" and draft.strip():
        messages.append(draft)
        draft = ""
        scroll = 0.0


@app.on_mouse_move
def move(event):
    if app.mouse.is_down("left") and event.x > 420:
        start = (event.x - event.dx, event.y - event.dy)
        strokes.add(pk.Line(*start, event.x, event.y, thickness=4, color="gold"))


@app.on_update
def update(frame):
    global draft, scroll
    # was_typed is true again and again while the key is held.
    if app.keyboard.was_typed("backspace"):
        draft = draft[:-1]
    if box.hovered:
        hidden = max(len(messages) * LINE - 460, 0)
        scroll = min(max(scroll + app.mouse.wheel * 20, 0), hidden)


@app.on_draw
def draw(canvas):
    canvas.rectangle(210, 260, 380, 480, corner_radius=12, fill="#0d141c")
    with canvas.clip(210, 260, 380, 460):
        for i, message in enumerate(reversed(messages)):
            y = 470 - i * LINE + scroll
            canvas.text(message, 36, y, size=20, anchor="left")
    canvas.rectangle(210, 550, 380, 50, corner_radius=12, fill="#2b3a4d")
    canvas.text(draft + "|", 36, 550, size=20, anchor="left")


app.start()
