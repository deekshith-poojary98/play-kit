---
title: Home
hide:
  - navigation
  - toc
---

# Play-Kit

<p class="pk-lede">A friendly Python framework for 2D graphics, animation, and games.
Simple by default. Powerful when needed.</p>

<div class="pk-example" markdown>

<div markdown>

=== "Particles"

    ```python title="examples/04_particles.py"
    import math
    import random

    import play_kit as pk

    app = pk.create_app(800, 600, "Particles")
    COLORS = ["#ff6b35", "#f7c548", "#ff3864", "#2ec4b6", "#9b5de5"]
    PER_SECOND = 240  # particles emitted per second
    LIFETIME = 1.8  # seconds
    GRAVITY = 520  # pixels per second, per second
    FLOOR_Y = 580

    floor = app.add(pk.Rectangle(x=400, y=590, width=800, height=20, fill="#2a3340"))
    emitter = app.add(pk.Circle(x=400, y=300, radius=6, fill="white", layer=1))
    particles = []
    to_emit = 0.0


    class Particle:
        def __init__(self, x, y):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(60, 240)
            self.vx = math.cos(angle) * speed
            self.vy = math.sin(angle) * speed - 260
            self.spin = random.uniform(-540, 540)  # degrees per second
            self.age = 0.0
            size = random.uniform(5, 11)
            color = random.choice(COLORS)
            self.shape = app.add(pk.Rectangle(x, y, size, size, fill=color, rotation=45))


    @app.on_update
    def update(frame):
        global particles, to_emit
        if app.mouse.is_down():
            emitter.x, emitter.y = app.mouse.position
        else:
            emitter.x = 400 + 260 * math.sin(frame.time * 1.1)
            emitter.y = 280 + 120 * math.sin(frame.time * 2.2)

        to_emit += PER_SECOND * frame.dt
        while to_emit >= 1:
            particles.append(Particle(emitter.x, emitter.y))
            to_emit -= 1

        alive = []
        for p in particles:
            p.age += frame.dt
            if p.age >= LIFETIME:
                app.remove(p.shape)
                continue
            p.vy += GRAVITY * frame.dt
            p.shape.move(p.vx * frame.dt, p.vy * frame.dt)
            if p.shape.y > FLOOR_Y:  # bounce, losing some energy
                p.shape.y = FLOOR_Y
                p.vy *= -0.55
                p.vx *= 0.8
            p.shape.rotation += p.spin * frame.dt
            p.shape.opacity = 1 - p.age / LIFETIME
            alive.append(p)
        particles = alive


    app.start()
    ```

=== "Hello"

    ```python
    import play_kit as pk

    app = pk.create_app(800, 600, "Hello, Play-Kit")
    ball = app.add(pk.Circle(x=100, y=300, radius=25, fill="orange"))


    @app.on_update
    def update(frame):
        ball.x += 200 * frame.dt
        if app.keyboard.is_down("space"):
            ball.y -= 200 * frame.dt


    @app.on_draw
    def draw(canvas):
        canvas.rectangle(x=400, y=590, width=800, height=20, fill="#2a3340")


    app.start()
    ```

=== "Bouncing ball"

    ```python title="examples/02_bouncing_ball.py"
    import play_kit as pk

    app = pk.create_app(800, 600, "Bouncing ball")

    ball = app.add(pk.Circle(x=100, y=300, radius=25, fill="orange"))
    speed_x, speed_y = 320.0, 240.0  # pixels per second
    floor = app.add(pk.Rectangle(x=400, y=590, width=800, height=20, fill="#2a3340"))


    @app.on_update
    def update(frame):
        global speed_x, speed_y
        # Multiplying by frame.dt makes motion independent of the frame rate.
        ball.x += speed_x * frame.dt
        ball.y += speed_y * frame.dt
        ball.rotation += 180 * frame.dt

        if ball.left < 0 or ball.right > app.width:
            speed_x = -speed_x
            ball.left = max(ball.left, 0)
            ball.right = min(ball.right, app.width)
        if ball.top < 0 or ball.bottom > floor.top:
            speed_y = -speed_y
            ball.top = max(ball.top, 0)
            ball.bottom = min(ball.bottom, floor.top)


    app.start()
    ```

=== "Keyboard and mouse"

    ```python title="examples/03_keyboard_and_mouse.py"
    import play_kit as pk

    app = pk.create_app(800, 600, "Keyboard and mouse")

    player = app.add(pk.Rectangle(400, 300, 50, 50, fill="#00d4ff", outline="white", layer=1))
    SPEED = 300  # pixels per second


    @app.on_update
    def update(frame):
        step = SPEED * frame.dt
        if app.keyboard.is_down("shift"):
            step *= 2
        if app.keyboard.is_down("left", "a"):
            player.move(-step, 0)
        if app.keyboard.is_down("right", "d"):
            player.move(step, 0)
        if app.keyboard.is_down("up", "w"):
            player.move(0, -step)
        if app.keyboard.is_down("down", "s"):
            player.move(0, step)
        if app.keyboard.was_pressed("space"):
            player.rotation += 45

        if app.mouse.was_pressed("left"):
            app.add(pk.Circle(app.mouse.x, app.mouse.y, 10, fill="gold", opacity=0.8))
        if app.keyboard.was_pressed("escape"):
            app.stop()


    @app.on_draw
    def draw(canvas):
        # Objects are shared between drawing and logic: the same Rectangle answers
        # "is the mouse over me?" and is drawn by the renderer.
        if player.contains(app.mouse.x, app.mouse.y):
            canvas.rectangle(
                player.x, player.y, 70, 70, fill=None, outline="gold", rotation=player.rotation
            )


    app.start()
    ```

</div>

<div class="pk-stage">
<div class="pk-window" data-demo>
<div class="pk-window__bar"><span></span><span></span><span></span><b class="pk-window__title">Particles</b></div>
<canvas tabindex="0" aria-label="Live demo of the selected example. Click to give it keyboard focus."></canvas>
</div>
</div>

</div>

Install Play-Kit (Python 3.10 or newer), then read
[Getting started](getting-started.md):

```
pip install play-kit-2d
```

## What it gets right

<ul class="pk-facts" markdown>
<li markdown>**One object model.** A `pk.Circle` is the same thing whether you draw it once (`canvas.circle(...)`), keep it on screen (`app.add(...)`), animate it, or click it (`circle.contains(x, y)`).</li>
<li markdown>**One coordinate rule.** Pixels from the top-left; `x, y` is always the center.</li>
<li markdown>**Errors that help.** `Unknown key 'rigth'. Did you mean 'right'?`</li>
<li markdown>**Real GPU rendering, honestly reported.** OpenGL 3.3 when a hardware driver is present, a CPU renderer otherwise. The fallback is never silent, and `app.backend` tells you what is drawing and why.</li>
<li markdown>**Testable.** `play_kit.testing.run_headless` runs your app for N frames with scripted input and no window, ready for CI.</li>
</ul>

## Read next

- [Getting started](getting-started.md): install, draw, animate, interact, images, test
- [Tutorial: your first game](tutorial.md): build a complete small game, step by step
- [Scenes and time](scenes-and-time.md): menus, pauses, timers, and smooth movement
- [Images and sprites](images-and-sprites.md): load, draw, and move images
- [Animation, particles, and effects](animation-and-effects.md): sparks, light, and shaders
- [Tile maps and the level editor](tile-maps.md): levels made of square pictures
- [Physics](physics.md): things that fall, bounce, and roll
- [Buttons, text fields, and windows](interface.md): menus, settings, and tools
- [Playing over a network](networking.md): several computers, one game
- [Camera, groups, and layers](camera-and-groups.md): worlds larger than the window
- [Sound and music](sound.md): effects, music, and volume
- [Text](text.md): labels, scores, and HUD text
- [API reference](api.md): public names and defaults
- [Troubleshooting](troubleshooting.md)
- [API design](API_DESIGN.md): the public API and the reasoning behind it
- [Architecture](ARCHITECTURE.md): layers, lifecycle, decision records, risks
- [Rendering design](RENDERING_DESIGN.md): the GPU and CPU renderers
- [Performance](PERFORMANCE.md): measured benchmarks and guidelines
- [Platform support](PLATFORMS.md): what is verified, and what is not
- [Roadmap](DEVELOPMENT_ROADMAP.md)

Play-Kit 0.1.0 is the first public release. MIT licensed.
