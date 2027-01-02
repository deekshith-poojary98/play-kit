# Tile maps and the level editor

Many games have levels made of square pictures. This page shows how to write, draw, and load such
levels, and how to move through them. It needs Play-Kit 0.2.0.

## A level as text

```python
import play_kit as pk

app = pk.create_app(800, 480, "Tile map")
level = app.add(
    pk.TileMap(
        [
            "                    ",
            "                    ",
            "            o       ",
            "           ===      ",
            "      o             ",
            "     ===        o   ",
            "  P           #####  ",
            "########  ##########",
        ],
        {"#": "slategray", "=": "peru", "o": None, "P": None},
        tile_size=60,
        solid="#",
        platforms="=",
    )
)
player = app.add(pk.Rectangle(0, 0, 36, 50, fill="tomato"))
player.position = level.find("P")[0]
coins = app.add(pk.Group(*[pk.Circle(x, y, 12, fill="gold") for x, y in level.find("o")]))
app.camera.follow(player, smoothing=0.15)
app.camera.bounds = (0, 0, level.width, level.height)
fall = 0
on_ground = False


@app.on_fixed_update
def update(frame):
    global fall, on_ground
    keys = app.keyboard
    run = (keys.is_down("right") - keys.is_down("left")) * 300
    if keys.was_pressed("space") and on_ground:
        fall = -780
    fall = min(fall + 1800 * frame.dt, 1000)
    hit = level.move_object(player, run * frame.dt, fall * frame.dt)
    on_ground = hit.bottom
    if hit.top or hit.bottom:
        fall = 0
    for coin in player.overlapping(coins):
        coins.remove(coin)


app.start()
```

- Every letter is one tile, and a space is empty. The dictionary says what a letter looks like: a
  picture, an [animation](animation-and-effects.md), or a color. `None` is for a **mark**, a place
  without a picture: where the player starts, or where a coin lies.
- `solid` tiles stop objects from all sides. `platforms` only stop what falls on them, so one can
  jump through them from below.
- `move_object` moves an object and stops it at solid tiles. The answer says on which sides it was
  stopped: `left`, `right`, `top`, and `bottom`.
- `find(letter)` gives the centers of all tiles with that letter.

Only the tiles on screen are drawn, so levels can be large.

## Look at tiles, and change them

```python
import play_kit as pk

app = pk.create_app(400, 400, "Dig")
ground = app.add(pk.TileMap(["#" * 10] * 10, {"#": "sienna"}, tile_size=40, solid="#"))


@app.on_mouse_press
def dig(event):
    column, row = ground.place_at(event.x, event.y)
    if ground[column, row] == "#":
        ground[column, row] = " "


app.start()
```

`level[column, row]` reads and sets one tile, counted from 0. Outside the map it reads a space.
`place_at(x, y)` tells which tile is at a place, and `center_of(column, row)` the other way
around. With a moved camera, convert the mouse first: `app.camera.to_world(event.x, event.y)`.
`level.lines()` gives you the text back.

A tile map also works with `overlaps`, with [physics](physics.md) as a fixed body, and in groups.
For pixel art, `smooth=False` keeps the pixels sharp.

## The level editor

Play-Kit comes with an editor. Start it with the name of a level, which may be new:

```bash
python -m play_kit.editor level.json
```

![The level editor](assets/level-editor.png)

A new level has some ground, a mark for the player, and a set of tiles to begin with. Choose a tile on
the left, draw, and press Play to run and jump through the level.

### Tools

| Tool | Key | What it does |
|---|---|---|
| Brush | B | Draws. Drawing outside the level makes it larger. `[` and `]` change the size |
| Eraser | E | Erases. So does the right mouse button, with every tool that draws |
| Line | L | Drag from one end to the other |
| Rectangle | R | Drag from one corner to the other. Or hold Shift with the brush |
| Fill | G | Fills an area of equal tiles |
| Pick a tile | I | Takes the tile you click. Or hold Alt with any tool |
| Select | M | Drag to select, and drag the selection to move it |
| Move the view | H | Or use the wheel, the arrow keys, the middle button, or hold space and drag |

| To do this | Press |
|---|---|
| Play, and go back | P, or F5. Escape goes back, too |
| Save | Ctrl+S |
| Undo and redo | Ctrl+Z and Ctrl+Shift+Z |
| Copy, cut, paste, select all | Ctrl+C, Ctrl+X, Ctrl+V, Ctrl+A. Click to put down what you paste |
| Erase the selection | Delete |
| Choose one of the first nine tiles | 1 to 9 |
| Zoom | Ctrl with the wheel, or with + and -. Ctrl+0 shows the whole level |
| See all keys | F1 |

On a Mac, Cmd does the same as Ctrl.

### Tiles

Press Add for a color, a picture, or an invisible mark. It shows the pictures in the folder of the
level. Click a folder to open it, and the arrow (or Backspace) to go up. You can also drop a picture on
the window. If it is a sheet with many tiles, the editor shows how it will be cut up.

The panel on the right shows the chosen tile. Give it a name, and choose what it does: "Solid" and
"Platform" mean the same as above. "Letter in your code" is its key, for `level.find("P")`.

The first tiles are saved as a picture beside the level, such as `level-tiles.png`. Change the picture
in any paint program, or remove the tiles that you do not need.

### Layers

A level has three layers. The player walks on **Main**. **Back** is scenery behind, and **Front** covers
the player. Only tiles on Main can be solid. What covers the chosen layer looks pale while you draw, and
the eye hides a layer in the editor.

### The level in your game

```py
app.add(pk.load_level("level.json", "back", layer=-1))
level = app.add(pk.load_level("level.json"))
app.add(pk.load_level("level.json", "front", layer=1))

player.position = level.find("P")[0]
```

Each result is a `TileMap` like any other. A level without scenery needs only the line in the middle.
The background color in the editor is not part of it: use the same color for `app.background`.

The file is JSON, which can also be written by hand, or by a program. Pictures are found relative to
the level, so keep them together, and copy them together.

Names, the background, and the layers in front and behind are new in Play-Kit 0.3.0. Version 0.2.0
reads such a level, too, but sees only Main.
