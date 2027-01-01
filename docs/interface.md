# Buttons, text fields, and windows

Ready-made controls for menus, settings, and tools, text with several lines, and more than one
window. This page needs Play-Kit 0.2.0.

```python
import play_kit as pk

app = pk.create_app(600, 400, "Settings")
name = app.add(pk.TextField(300, 80, hint="Your name", most=20))
sound = app.add(pk.Checkbox("Sound", 300, 140, checked=True))
volume = app.add(pk.Slider(300, 200, 0, 1, value=0.8))
done = app.add(pk.Button("Start", 300, 300))


@volume.on_change
def change_volume(value):
    app.sound_volume = value


@sound.on_change
def change_sound(checked):
    volume.enabled = checked
    app.sound_volume = volume.value if checked else 0


@name.on_submit
@done.on_click
def start():
    print("Hello", name.text)


app.start()
```

| Control | Value | Hooks |
|---|---|---|
| `pk.Button(text, x, y, width=180, height=48)` | | `on_click` |
| `pk.Checkbox(text, x, y, checked=False)` | `checked` | `on_change` |
| `pk.Slider(x, y, low=0, high=1, value=None, step=None, width=220, height=28)` | `value` | `on_change` |
| `pk.TextField(x, y, width=260, height=42, text="", hint="", most=200)` | `text`, `selected` | `on_change`, `on_submit` (Enter) |

- They are objects like all others: put them in scenes and groups, move, turn, and fade them.
- `color`, `text_color`, `size`, and `font` change how they look. `enabled = False` makes a control
  pale, and it can't be used.
- `on_change` functions run when the **player** changes something, not when your program does.
- `step` lets a slider stop only at some numbers: `step=1` for whole ones.
- Controls also work in [scenes](scenes-and-time.md): a pause menu covers the buttons of the game
  behind it.

For something that looks completely different, draw it yourself and put a
[`pk.ClickArea`](api.md#clickable-areas) on top, which has `on_click` as well.

## The keyboard

The Tab key goes from one control to the next, and Shift and Tab goes back. Enter and Space use a
button or a checkbox, and the arrow keys move a slider. Escape ends it. The control with the white
frame has the **focus**. `app.focus = name` gives it to one, and `None` takes it away.

While someone writes in a text field, your program does not see the keys. Writing "w" in a chat
does not move the player. Text fields know the usual keys of the system: marking with Shift or the
mouse, whole words, copying, cutting, and pasting.

A text field shows one line, in letters that its font has. The built-in font has the basic Latin
ones. For others, [load a font](text.md).

## Long texts

`wrap` breaks a text into lines, so that it is never wider than this:

```python
import play_kit as pk

app = pk.create_app(600, 400, "Story")
story = "Once upon a time, there was a small framework that wanted to draw circles. " * 3
app.add(pk.Text(story, 300, 200, size=20, wrap=400, align="left"))
app.start()
```

## More windows

`app.open_window` opens a second window, for tools, a map, or the other player:

```python
import play_kit as pk

app = pk.create_app(800, 600, "Main")
ball = app.add(pk.Circle(400, 300, 60, fill="tomato"))
tools = app.open_window(200, 200, "Colors")

for i, color in enumerate(["tomato", "gold", "skyblue"]):
    choice = tools.add(pk.Button("", 50 + i * 50, 100, 40, 40, color=color))

    @choice.on_click
    def choose(color=color):
        ball.fill = color


app.start()
```

It works like the application: it has a scene, a camera, a mouse, a keyboard, and hooks of its own.
`close()` closes it, `is_open` tells whether it is there, and `app.windows` lists all of them. The
program ends with the main window. The CPU draws these windows, without
[effects](animation-and-effects.md#effects-for-the-graphics-card), so keep the big picture in the
main one.
