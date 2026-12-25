"""Particles: hundreds of objects created, moved, faded, and removed every second.

The emitter traces a figure eight; hold the mouse button to spray from the pointer.

Run: python examples/04_particles.py
"""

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
