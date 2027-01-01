# API design

## Principles

1. **Simple by default, powerful when needed.** A window with a shape is five
   lines. Nothing has to be configured to get a good result.
2. **One object model.** Every visual is a `pk.Visual`. The same `pk.Circle` is
   drawn once, kept on screen, animated, and hit-tested.
3. **One coordinate rule.** Pixels, origin top-left, y down, `x, y` is the
   center of every object, rotation in degrees clockwise.
4. **Errors at the line that caused them, in plain words.** Values are validated
   when set, not when drawn. Misspellings get suggestions:
   `Unknown key 'rigth'. Did you mean 'right'?`
5. **No backend vocabulary.** No surfaces, contexts, blits, or key codes. Only
   names Play-Kit defines.
6. **Pythonic.** Keyword arguments with defaults, properties instead of
   getters/setters, decorators for callbacks, and nothing you must remember to
   close: the app cleans up after itself however it stops.

## The v0.1 public API

This sketch names the public calls. It is not a runnable program. Runnable
programs are in the [getting started](getting-started.md) guide and in
`examples/`.

```text
import play_kit as pk

app = pk.create_app(width=800, height=600, title="Play-Kit",
                    background="#111318", fps=60, backend="auto")

# Lifecycle hooks (decorators). The parameter is optional in every case.
@app.on_start            # def start(): ...
@app.on_fixed_update     # def step(frame): ...     app.fixed_rate times a second
@app.on_update           # def update(frame): ...   frame.dt, frame.time, frame.number
@app.on_draw             # def draw(canvas): ...
@app.on_stop             # def stop(): ...

app.start()              # runs until the window closes or app.stop()
app.stop()

# Persistent objects
ball = app.add(pk.Circle(x=100, y=300, radius=25, fill="orange"))
box = app.add(pk.Rectangle(400, 300, width=80, height=40, rotation=15))
app.remove(ball)
app.scene = pk.Scene(...)          # switch what is on screen

# Object model (shared by everything)
ball.x, ball.y, ball.position, ball.move(dx, dy)
ball.left, ball.right, ball.top, ball.bottom     # settable edges
ball.width, ball.height, ball.radius
ball.rotation, ball.opacity, ball.visible, ball.layer
ball.fill, ball.outline, ball.outline_width      # fill=None: outline only
ball.contains(x, y)

# Immediate drawing, inside @app.on_draw only
canvas.background("#101820")
canvas.circle(x, y, radius, fill=..., outline=..., outline_width=..., opacity=...)
canvas.rectangle(x, y, width, height, fill=..., rotation=..., ...)
canvas.image(image, x, y, scale=...)             # image or path, this frame only
canvas.draw(obj, ...)                            # draw existing objects once

canvas.line(x1, y1, x2, y2, thickness=..., color=...)
canvas.polygon(points), canvas.ellipse(...), canvas.arc(...), canvas.curve(points)
with canvas.clip(x, y, width, height): ...       # nothing outside is drawn

# Input
app.keyboard.is_down("left", "a")    # any of the keys
app.keyboard.was_pressed("space")    # only in the frame it went down
app.keyboard.was_released("space")
app.mouse.x, app.mouse.y, app.mouse.position
app.mouse.is_down("left"), app.mouse.was_pressed("right")
app.mouse.dx, app.mouse.dy           # movement since the last frame
app.mouse.locked = True              # hide and hold the pointer; only dx and dy change
app.mouse.visible = False            # only hide it

# Clickable areas: objects that notice the mouse, unless another area is on top
area = app.add(pk.ClickArea(x, y, width, height))
area.hovered, area.was_clicked(), area.was_pressed(), area.is_down()

app.mouse.wheel, app.mouse.wheel_x   # notches since the last frame, up is positive
app.keyboard.typed                   # text, in any language
app.keyboard.was_typed("backspace")  # again and again while held
app.gamepad.left_stick, app.gamepad.is_down("a"), app.gamepad.rumble()
@app.on_key_press, @app.on_text, @app.on_mouse_press, @app.on_gamepad_press, ...

# Overlaps
player.overlaps(wall), player.overlapping(coins), pk.find_overlaps(bullets, enemies)

# Colors: "orange", "light blue", "#f80", "#ff880080", (255, 136, 0), (255, 136, 0, 128)
pk.Color.parse("orange").with_alpha(128).hex     # '#ffa50080'

# Diagnostics
app.backend          # pk.BackendInfo: kind, name, device, hardware_accelerated, reason
app.display          # pk.DisplayInfo: size, pixel_size, pixel_scale, vsync, refresh_rate
                     # (None until the app starts)

# Display options
app.fullscreen = True                         # the picture is scaled, the canvas is not
app.screenshot("picture.png")
pk.create_app(800, 600, resizable=True, scaling=False)   # the canvas follows the window
pk.create_app(800, 600, vsync=True, fps=60)   # defaults; vsync=False presents as fast as possible
```

**Validation.** Numbers must be finite: `nan` and infinities raise `ValueError`, and
non-numbers (including `bool`) raise `TypeError`, naming the property:
`x must be a finite number, got nan.` This applies to every position, size,
rotation, opacity and the arguments of `move`. `layer` must be an `int` and
`visible` a `bool`. Validation happens on assignment and in constructors, so the
traceback points at your line, and a bad value can never reach a renderer.
Moving an object so far that its position would overflow also raises.

**Coordinates and HiDPI.** Everything public is in logical pixels, whatever the
display's density; `app.display.pixel_scale` says how many physical pixels one
logical pixel covers. Renderers draw at physical resolution so edges stay sharp.

**One application per process.** Starting a second one raises `LifecycleError`. Use
`app.scene = ...` to switch between scenes, and `app.open_window()` for one more window.

Exceptions: `pk.PlayKitError` is the base of `ColorError` (also a `ValueError`),
`InputError` (also `ValueError`), `BackendError` and `LifecycleError` (also
`RuntimeError`), `EffectError` (also `ValueError`), and `ResourceError` and `NetworkError` (also
`OSError`). A missing image file is
also a `FileNotFoundError`. Invalid sizes raise `ValueError`, wrong types
`TypeError`. `pk.BackendFallbackWarning` reports a GPU-to-CPU fallback.

### Testing support (provisional)

```python
import play_kit as pk
from play_kit.testing import key_down, key_up, run_headless

app = pk.create_app(800, 600)
ball = app.add(pk.Circle(100, 300, 25, fill="orange"))


@app.on_update
def update(frame):
    if app.keyboard.is_down("right"):
        ball.x += 180 * frame.dt


result = run_headless(
    app,
    frames=60,
    dt=1 / 60,
    backend="cpu",
    events={0: [key_down("right")], 30: [key_up("right")]},
)
print(round(ball.x), result.pixel(190, 300))
```

`play_kit.testing` may change before 1.0.

## Refinements to the original sketches, and why

| Sketch | v0.1 | Reason |
|---|---|---|
| `@app.scene def main(canvas)` | `@app.on_draw def draw(canvas)` | "Scene" names the collection of persistent objects (`pk.Scene`, `app.scene`). Using the same word for a per-frame drawing callback would give it two meanings. All hooks share the `on_*` pattern. |
| `pk.object.circle(...)` appearing on screen by itself | `ball = app.add(pk.Circle(...))` | Creating an object shouldn't have hidden global side effects; objects can exist without being shown (templates, off-screen state, immediate drawing). `app.add` returns the object, so it stays one line. Avoids a module named `object`. |
| `app.input.is_down("left")` | `app.keyboard.is_down("left")`, `app.mouse.is_down("left")` | `"left"` is both an arrow key and a mouse button. Separate devices make every name unambiguous and leave room for `app.gamepads`. |
| `canvas.rectangle(x=100, y=100, ...)` at its corner | `x, y` is the center, like every other object | One rule for all shapes; rotation and alignment are consistent. `left`/`top` cover edge alignment. |
| `ball.x += 3` | `ball.x += 180 * frame.dt` taught everywhere | Per-frame steps change speed with the frame rate; `dt` is the habit we teach from the first animation. (`+= 3` still works.) |
| `app.load_sprite("player.png")` | `pk.load_image("player.png")` and `pk.Sprite` | Loading does not need a running app. `Image` is pixels, not a visual. A `Sprite` is the visual: `position`, `move`, `rotation`, `contains`, and `app.add` work as they do for shapes. Draw once with `canvas.image(...)`. |

## Fixed updates and the mouse: decisions

- **Every input change is seen once by the frames and once by the steps.** Steps do
  not line up with frames, so `was_pressed`, `was_released`, `dx`, and `dy` are kept
  separately for `on_fixed_update`. Without this, a press is lost when a frame has no
  step, and counted twice when it has two.
- **Time owed starts at half a step.** A display that runs at the same rate as the
  steps then gets one step in every frame, in spite of small timing noise.
- **`Line` takes two points, but is still a centered `Visual`.** Its `width` is how far
  it reaches from left to right, like every visual, so the line weight is `thickness`.
- **`locked` belongs to the mouse, not the window.** It is a wish that can be set at any
  time. When the window loses focus, the system frees the pointer until it returns.

## Pictures and fonts: decisions

- **`anchor` exists only on `canvas` calls.** It says what `x` and `y` mean for one
  drawing. Kept objects always have their center at `x` and `y`, so that there is one
  rule for movement and rotation; they have `left`, `right`, `top`, and `bottom`.
- **`brightness` is separate from `tint`.** A tint is a color, and colors stop at 255.
- **`flash` keeps the shape.** It blends the color, not the opacity, so it works for
  pictures of any color.
- **A `Font` has no size.** One font serves every text size, as in CSS.
- **Shared images refuse `update`.** `load_image` gives the same image to everyone who
  asks for the file, and a change would surprise the others.

## Camera, groups, and layers: decisions

- **The camera is a center, like every object.** `camera.position = player.position` then
  needs no arithmetic, and an untouched camera leaves every position as it was.
- **The camera moves the canvas too.** `canvas.circle` and `app.add(pk.Circle(...))` mean
  the same place. What stays on screen says so, with `scroll=0`.
- **`scroll` belongs to groups and canvas blocks, not to every object.** One number covers
  scores (0), scenery (between 0 and 1), and the world (1). Zoom follows the same number.
- **The mouse stays in window positions.** A click means different places in the world and
  in a menu, so `camera.to_world` makes the choice visible.
- **`follow` runs after the updates.** The camera then never shows where the target was one
  frame ago. Its smoothing gives the same path at every frame rate.
- **A `Group` at (0, 0) changes nothing.** Existing objects can be grouped without moving
  them. Its edges cover its objects, so `x` need not be halfway between them.
- **`canvas.layer` is a `with` block.** An argument on each call would have to be repeated,
  and could not cover `canvas.draw`.

## Sound: decisions

- **`Sound` and `Playback` are separate**, like `Image` and `Sprite`. One sound can play many
  times at once, and each playing has its own volume and pan.
- **A `Sound` has no volume.** `load_sound` gives the same sound to everyone who asks for the
  file, so a change would surprise the others.
- **Sounds need a running application; music may wait for it.** A sound before the start is
  usually a mistake, but "this is my music" is a natural thing to say while setting up.
- **No device means silence, not an error.** A missing speaker is no reason to end a game. The
  warning keeps the fallback visible, as for renderers.
- **Decoding happens when a file is loaded.** A broken file fails there, not in the middle of a
  game. Decoding needs no device, so it works in tests and on servers.

## Clickable areas: decisions

- **An area is an object, not a property of every object.** What can be clicked is often not
  what is drawn: a panel is one area behind many pictures, and a small button wants a larger
  area. Games that draw on the canvas have no objects to ask. Checking every sprite would also
  cost time in programs that never use the mouse.
- **Areas are looked up in the last picture.** The player clicked on what was on screen, so
  layers, groups, scrolling, and the camera need no second set of rules.
- **`app.mouse` keeps reporting everything.** An area never takes a press away from it, so
  adding a button cannot change code that is elsewhere.
- **A `ClickArea` is not a button.** How a button looks is up to the program. `pk.Button` came
  later, for programs that do not care.
- **`draw=False` skips `on_draw` functions** instead of ignoring what they draw. That is where
  the time goes. Rules that must run in tests belong in the update functions anyway.

## Shapes, clipping, and overlaps: decisions

- **A polygon has a center, although it is made from corners.** The middle between its outermost
  points is its `x` and `y`, so the edges `left` to `bottom` are right, and movement and rotation
  need no special rule. `points` reads and sets the corners.
- **`Arc` and `Curve` have a `thickness` and a `color`, like `Line`.** They are lines, not areas
  with an outline. `thickness=None` turns an arc into a slice, instead of a second class for it.
- **A curve goes through its points.** The control points of other kinds of curves lie beside the
  line, which is hard to guess.
- **A clip is a rectangle with a center,** like every other rectangle. Its edges stay straight,
  because that costs nothing on both renderers. A turned group that clips raises an error instead
  of cutting off the wrong part.
- **Touching is not overlapping.** Otherwise a box on a floor could never move.
- **`pixels=True` is a choice.** It takes longer, and rectangles are often the better rule in a
  game anyway.
- **`overlapping` takes a group itself, not its objects.** Only then is it clear where they are.

## Events, text, and gamepads: decisions

- **Events do not replace the state.** `is_down` and `was_pressed` stay the first choice in the
  guides. The hooks run while the events are taken in, before the updates, so both agree.
- **Key and text hooks get a plain string.** `if key == "space"` needs no explanation. The mouse
  and gamepads need several values, so they get an event object.
- **Every press has a release,** also when the window loses the focus.
- **Text is separate from keys.** The key `"a"` writes another letter on another keyboard. Play-Kit
  repeats held keys itself for `was_typed`, so that this works the same everywhere and in tests.
- **These are the parts of a text field,** for programs that want their own. `pk.TextField` came
  later, and is made from them.
- **`app.gamepad` is never None.** Without a gamepad nothing is pressed, and a program for one
  player needs no special case.

## Windows of any size: decisions

- **Scaling is the default.** A game made for 800 x 600 then works in every window and in
  fullscreen, without a change. `scaling=False` is for tools that want more room.
- **Fullscreen uses the display as it is,** and never changes its resolution.
- **`app.fullscreen` follows the player,** who may leave it with a button of the system.
- **Screenshots wait for the end of the frame,** because there is no finished picture before. A
  wrong file name still fails at once. They leave out the black bars.

## Scenes, timers, and movement: decisions

- **A scene has the same hooks as the application,** instead of a class to inherit from. Nobody has
  to learn a second way. What belongs to the whole program stays with the application.
- **The hooks of the application run first,** and always. They see an input before a scene can change
  to another one because of it.
- **Time belongs to the scene.** Its timers, glides, animations, and particles stand still together
  while it is not on screen, so a pause menu needs no code for that.
- **`behind` shows a scene but does not run it.** Otherwise every game would have to ask whether it is
  paused.
- **`glide` names the attributes as keywords:** `glide(door, 1, y=100)`. A new one replaces an old one
  for the same attribute, because two that pull in different directions are never what was meant.
- **`then` is a function, not a list of steps.** Plans with many steps are easier to read as functions
  that call each other.

## Animation, particles, and glow: decisions

- **An `Animation` is shared, like an `Image`.** Where a sprite is in it belongs to the sprite.
- **`play` may be called in every update.** "Show the walk while walking" then needs no memory of what
  played before.
- **`Particles` is one object** with many dots, not a dot with many objects. It can't be clicked or
  hit, because hundreds of things that collide are a job for real objects.
- **Glow is a property and not a blend mode.** Adding light is the one that games need. Names from
  graphics cards stay out of the API.
- **Drawing into an image is a `with` block,** so that the picture goes to the graphics card once, at
  the end.

## Tile maps and levels: decisions

- **A level is text.** It can be read in the source code, in a diff, and by someone who never saw
  Play-Kit. Keys other than letters are possible for programs that make levels.
- **Marks are tiles without a picture.** So the place of the player is in the level, and not in the
  code.
- **`move_object` is not physics.** Platform games want exact control. It moves one axis after the
  other, and says what was in the way.
- **The editor is a Play-Kit program,** and its files are JSON that one can also write by hand. What is
  missing in the editor is probably missing in the framework.
- **Three layers with names,** and not any number of them: behind the player, with the player, and in
  front. Each one is an ordinary `TileMap`, so a game decides where it goes. Only the main one can be
  solid, so that scenery never stops anybody by accident.

## Physics: decisions

- **Nothing moves by itself.** `physics.step` is a line in the program, so pausing it, slowing it down,
  and testing it need no new API.
- **A `Body` is separate from the object.** Most objects never need one. `physics[obj]` finds it.
- **The shape is the shape that you see.** There is no second one to keep up to date.
- **Written in Python, without a new dependency.** That limits it to about 150 moving bodies. Larger
  worlds need an engine in another language.

## Networking: decisions

- **One host and many players.** It is the design that beginners can reason about, and it has one place
  that decides.
- **Messages are data.** JSON can't contain code, which would be dangerous to accept from strangers.
  Everything that arrives is checked for its size and form.
- **No threads in user code.** Functions run only inside `update()`, so they can use objects freely.
- **`fast=True` instead of TCP and UDP.** The question for the program is whether a late message is still
  worth something.
- **Not encrypted.** That needs keys or accounts, which a library can't decide on. The guides say so.

## Controls and windows: decisions

- **Controls are objects.** They live in scenes and groups, follow the camera, and are tested like
  everything else. There is no separate layout system: positions are numbers, as everywhere.
- **`on_change` is for the player.** Setting a value in the program does not call it, so two controls can
  set each other without going around in circles.
- **The focus swallows keys while writing.** A game can't know that "w" belongs to a name. Gamepads and
  the mouse still reach it.
- **A second window is like the application,** with the same hooks and objects. It closes with the
  program, and uses the CPU renderer (see ADR-006).

## Effects: decisions

- **GLSL, and not a language of our own.** Thousands of examples exist. Play-Kit only adds `picture(at)`,
  `size`, and `time`, and uses pixels from the top left corner, as everywhere else.
- **Values are attributes,** so that `glide` can change them.
- **The CPU renderer leaves them out,** with a warning. Running GLSL in Python would take seconds for
  each picture.

## Conventions for future API

- New drawable things are `pk.Visual` subclasses with keyword-only style options,
  and a matching `canvas.<name>(...)` method that builds and draws one.
- Hooks are `app.on_<event>` decorators whose single parameter is optional.
- Names are full words (`rectangle`, not `rect`; `outline_width`, not `lw`).
- Colors are accepted anywhere as `ColorLike` and exposed as `pk.Color`.
- Anything returned to the user is a Play-Kit type or a builtin.

## Stability

Versions 0.x may change APIs, but every change will be listed in the changelog
with a migration note. Names starting with `_`, modules not re-exported from
`play_kit` (except `play_kit.testing`), and the draw-list layout are internal.
