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

```
python -m play_kit.editor level.json
```

![The level editor](assets/level-editor.png)

| To do this | Do that |
|---|---|
| Paint | Left button. Painting outside the level makes it larger |
| Erase | Right button |
| Choose a tile | Click it on the left, type its letter, or hold Alt and click it in the level |
| Paint a box | The Box tool, or hold Shift |
| Fill an area | The Fill tool |
| Move the view | Wheel, arrow keys, middle button, or hold space and drag |
| Zoom | Ctrl or Cmd with the wheel, or with + and -. With 0 you see everything |
| Undo and redo | Ctrl or Cmd with Z, and with Shift and Z |
| Save | The Save button, or Ctrl or Cmd with S |
| Run and jump through the level | The Try it button, or F5. Escape goes back |

**Tiles.** Drop a picture on the window to add a tile. If it is a sheet with many tiles, the editor
offers to cut it up. With "New tile" you can also write the name of a picture, or a color. Leave it
empty for a mark. Press Enter to finish. "Solid" and "Platform" mean the same as above.

Then load the level in your game:

```py
level = app.add(pk.load_level("level.json"))
player.position = level.find("P")[0]
```

The result is a `TileMap` like any other. The file is JSON, which can also be written by hand, or
by a program. Pictures are found relative to the level, so keep them together, and copy them
together.

The editor makes one layer of tiles. For scenery in front or behind, make a second level, and give
it another `layer`: `pk.load_level("trees.json", layer=1)`.
