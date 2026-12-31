"""Physics: objects that fall, collide, bounce, roll, and hang on each other.

`Physics` moves ordinary visuals. Each gets a `Body`, which holds its speed and weight, and
whose shape is what the visual looks like: circles, and convex pieces of everything else
(the parts that `overlap.py` compares).

One step finds the contacts once and then solves them in several short substeps, with
contacts and joints that act like very stiff springs, followed by a pass without the spring
that removes the speed it added (the "soft step" method of Box2D 3). That keeps stacks
still and chains together with few passes, which matters in Python. Impulses of the last
step are the first guess for the next one. Bodies at rest sleep: they cost almost nothing
until something touches them. Fast objects are moved along their way before the step, to find
what they will hit: they neither sink into things nor jump over thin walls.

The unit of length is the pixel, of time the second, and of angle, inside, the radian.
"""

from __future__ import annotations

import inspect
import itertools
import math
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any, TypeVar

from .objects import Visual, _flag, _number, _point, _shown, _size
from .overlap import Boxes, Part, _leaves, _signed_area

Point = tuple[float, float]
Callback = TypeVar("Callback", bound=Callable[..., Any])

SUBSTEPS = 4
MARGIN = 2.0
_MANY_PARTS = 16
"""Contacts exist before objects touch, when they are this close."""
SLOP = 0.1
"""Objects at rest sink in by about this much, so that their contact does not flicker."""
_PUSH_OUT_SPEED = 400.0  # overlapping objects separate no faster
_BOUNCE_SPEED = 40.0  # slower impacts do not bounce, or things would never come to rest
_REST_SPEED, _REST_SPIN = 6.0, 0.06
_REST_TIME = 0.5
_FASTEST = 20_000.0
_FASTEST_SPIN = 150.0  # radians per second
_GROUND = math.cos(math.radians(50))
_AREA_PER_MASS = 1000.0
MAX_STEP = 0.1


def _soft(hertz: float, damping: float, h: float) -> tuple[float, float, float]:
    """``(bias rate, mass scale, impulse scale)`` of a damped spring, for a substep ``h``."""
    omega = 2.0 * math.pi * hertz
    a1 = 2.0 * damping + h * omega
    a2 = h * omega * a1
    a3 = 1.0 / (1.0 + a2)
    return omega / a1, a2 * a3, a3


@dataclass(frozen=True, slots=True)
class Hit:
    """Two objects that just started to touch, for ``@physics.on_hit`` functions."""

    first: Visual
    second: Visual
    x: float
    """Where they touch."""
    y: float
    speed: float
    """How fast they came together, in pixels per second. Use it for sounds and damage."""

    def other(self, obj: Visual) -> Visual | None:
        """The object that ``obj`` touched, or None if it is not one of the two."""
        if obj is self.first:
            return self.second
        return self.first if obj is self.second else None


class Body:
    """How an object moves. ``physics.add(obj)`` returns it, and ``physics[obj]`` finds it."""

    __slots__ = (
        "_bounce",
        "_center",
        "_density",
        "_dx",
        "_dy",
        "_fixed",
        "_friction",
        "_gravity",
        "_grounded",
        "_index",
        "_inertia",
        "_inverse_inertia",
        "_inverse_mass",
        "_mass",
        "_parts",
        "_physics",
        "_placed",
        "_rest",
        "_shape_key",
        "_sleeping",
        "_solid",
        "_tree",
        "_turned",
        "_turns",
        "_visual",
        "_vx",
        "_vy",
        "_w",
        "_world",
        "_world_key",
        "_x",
        "_y",
        "angle",
        "box",
    )

    def __init__(
        self,
        physics: Physics,
        visual: Visual,
        index: int,
        *,
        fixed: bool,
        solid: bool,
        turns: bool,
        bounce: float,
        friction: float,
        density: float,
        gravity: float,
    ) -> None:
        self._physics = physics
        self._visual = visual
        self._index = index
        self._fixed = _flag("fixed", fixed)
        self._solid = _flag("solid", solid)
        self._turns = _flag("turns", turns)
        self._bounce = _bounce(bounce)
        self._friction = _size("friction", friction)
        self._density = _positive("density", density)
        self._gravity = _number("gravity", gravity)
        self._vx = self._vy = self._w = 0.0
        self._dx = self._dy = self._turned = 0.0  # movement within the current step
        self._rest = 0.0
        self._sleeping = False
        self._grounded = False
        self._parts: list[Part] = []
        self._world: list[_WorldPart] = []
        self._tree: Boxes | None = None  # only with many parts, such as those of a tile map
        self._world_key: tuple[float, float, float] | None = None
        self._shape_key: tuple[object, ...] = ()
        self.box = (0.0, 0.0, 0.0, 0.0)
        self._read_shape()

    # What it is ------------------------------------------------------------------

    @property
    def visual(self) -> Visual:
        """The object that this body moves."""
        return self._visual

    @property
    def mass(self) -> float:
        """How heavy it is: its area times its density. A 40 x 40 square weighs 1.6."""
        return self._mass * self._density

    @property
    def fixed(self) -> bool:
        """Whether nothing can push it. It still moves if you give it a speed, like a lift."""
        return self._fixed

    @fixed.setter
    def fixed(self, value: bool) -> None:
        self._fixed = _flag("fixed", value)
        self._weigh()
        self.wake()

    @property
    def solid(self) -> bool:
        """Whether it stops other objects. If not, hits are only reported, as for a goal."""
        return self._solid

    @solid.setter
    def solid(self, value: bool) -> None:
        self._solid = _flag("solid", value)
        self.wake()

    @property
    def turns(self) -> bool:
        """Whether hits can turn it. Turn it off for characters that stay upright."""
        return self._turns

    @turns.setter
    def turns(self, value: bool) -> None:
        self._turns = _flag("turns", value)
        self._weigh()
        self.wake()

    @property
    def bounce(self) -> float:
        """How much speed a hit gives back, from 0 (none) to 1 (all of it)."""
        return self._bounce

    @bounce.setter
    def bounce(self, value: float) -> None:
        self._bounce = _bounce(value)

    @property
    def friction(self) -> float:
        """How hard it is to slide: 0 is ice, and 1 is rubber."""
        return self._friction

    @friction.setter
    def friction(self, value: float) -> None:
        self._friction = _size("friction", value)
        self.wake()

    @property
    def density(self) -> float:
        return self._density

    @density.setter
    def density(self, value: float) -> None:
        self._density = _positive("density", value)
        self._weigh()
        self.wake()

    @property
    def gravity(self) -> float:
        """How much gravity matters: 1 as for everything, 0 not at all, -1 upward."""
        return self._gravity

    @gravity.setter
    def gravity(self, value: float) -> None:
        self._gravity = _number("gravity", value)
        self.wake()

    # How it moves ----------------------------------------------------------------

    @property
    def vx(self) -> float:
        """Speed to the right, in pixels per second."""
        return self._vx

    @vx.setter
    def vx(self, value: float) -> None:
        value = _number("vx", value)
        if value != self._vx:
            self._vx = value
            self.wake()

    @property
    def vy(self) -> float:
        """Speed downward, in pixels per second. Negative is up."""
        return self._vy

    @vy.setter
    def vy(self, value: float) -> None:
        value = _number("vy", value)
        if value != self._vy:
            self._vy = value
            self.wake()

    @property
    def velocity(self) -> Point:
        """``(vx, vy)``."""
        return (self._vx, self._vy)

    @velocity.setter
    def velocity(self, value: Point) -> None:
        self.vx, self.vy = _point("velocity", value)

    @property
    def speed(self) -> float:
        return math.hypot(self._vx, self._vy)

    @property
    def spin(self) -> float:
        """How fast it turns, in degrees per second, clockwise."""
        return math.degrees(self._w)

    @spin.setter
    def spin(self, value: float) -> None:
        value = math.radians(_number("spin", value))
        if value != self._w:
            self._w = value
            self.wake()

    def push(self, dx: float, dy: float, *, at: Point | None = None) -> None:
        """Hit it once. The heavier it is, the less it moves: the speed changes by the push
        divided by its mass. ``at`` is the point that is hit, which may turn it."""
        dx, dy = _number("dx", dx), _number("dy", dy)
        x, y = (self._x, self._y) if at is None else _point("at", at)
        self._vx += dx * self._inverse_mass
        self._vy += dy * self._inverse_mass
        self._w += ((x - self._x) * dy - (y - self._y) * dx) * self._inverse_inertia
        self.wake()

    # What it touches -------------------------------------------------------------

    @property
    def touching(self) -> list[Visual]:
        """The objects that it touched in the last step."""
        found: dict[Visual, None] = {}
        for contact in self._physics._contacts.values():
            if contact.touching and (contact.a is self or contact.b is self):
                found[(contact.b if contact.a is self else contact.a)._visual] = None
        return list(found)

    @property
    def on_ground(self) -> bool:
        """Whether it stands on something, on a slope of up to 50 degrees. Gravity says
        which side is down."""
        return self._grounded

    @property
    def sleeping(self) -> bool:
        """Whether it came to rest. It wakes up when something touches or changes it."""
        return self._sleeping

    def wake(self) -> None:
        """Let a body at rest move again, along with everything it rests on or against."""
        self._rest = 0.0
        if self._sleeping:
            self._physics._wake(self)

    # Inside ----------------------------------------------------------------------

    def _near(self, box: tuple[float, float, float, float], reach: float) -> Iterable[int]:
        """The numbers of the parts that come close to a box."""
        if self._tree is None:
            return range(len(self._world))
        return self._tree.near(box[0] - reach, box[1] - reach, box[2] + reach, box[3] + reach)

    def _read_shape(self) -> None:
        """Work out the shape and weight from the visual, where it is now."""
        visual = self._visual
        x, y, angle = visual._x, visual._y, math.radians(visual._rotation)
        c, s = math.cos(angle), math.sin(angle)
        parts: list[Part] = []
        for leaf in _leaves(visual, None):
            for part in leaf.parts:
                if isinstance(part, tuple):
                    if part[2] > 0:
                        dx, dy = part[0] - x, part[1] - y
                        parts.append((dx * c + dy * s, dy * c - dx * s, part[2]))
                else:
                    points = _tidy(
                        [((px - x) * c + (py - y) * s, (py - y) * c - (px - x) * s)
                         for px, py in part]
                    )  # fmt: skip
                    if len(points) >= 3:
                        parts.append(points)
        if not parts and visual._version and self._parts:
            # The last solid tile of a map is gone: it is still there, but touches nothing.
            parts = [(0.0, 0.0, 1e-3)]
        if not parts:
            raise ValueError(f"Physics needs objects with a size, got {_shown(visual)}.")
        area = cx = cy = 0.0
        for part in parts:
            a, px, py, _ = _mass_of(part)
            area += a
            cx += a * px
            cy += a * py
        cx, cy = cx / area, cy / area
        inertia = 0.0
        moved: list[Part] = []
        for part in parts:
            a, px, py, own = _mass_of(part)
            inertia += own + a * ((px - cx) ** 2 + (py - cy) ** 2)
            if isinstance(part, tuple):
                moved.append((part[0] - cx, part[1] - cy, part[2]))
            else:
                moved.append([(qx - cx, qy - cy) for qx, qy in part])
        self._parts = moved
        self._center = (cx, cy)
        self._mass = area / _AREA_PER_MASS
        self._inertia = inertia / _AREA_PER_MASS
        self._shape_key = _shape_key(visual)
        self._weigh()
        self._read_place()

    def _weigh(self) -> None:
        still = self._fixed
        self._inverse_mass = 0.0 if still else 1.0 / (self._mass * self._density)
        self._inverse_inertia = (
            0.0 if still or not self._turns else 1.0 / (self._inertia * self._density)
        )

    def _read_place(self) -> None:
        """Take over the position of the visual, which the program may have changed."""
        visual = self._visual
        self._placed = (visual._x, visual._y, visual._rotation)
        self.angle = math.radians(visual._rotation)
        c, s = math.cos(self.angle), math.sin(self.angle)
        cx, cy = self._center
        self._x = visual._x + cx * c - cy * s
        self._y = visual._y + cx * s + cy * c

    def _write_place(self) -> None:
        c, s = math.cos(self.angle), math.sin(self.angle)
        cx, cy = self._center
        visual = self._visual
        visual._x = self._x - cx * c + cy * s
        visual._y = self._y - cx * s - cy * c
        visual._rotation = math.degrees(self.angle)
        self._placed = (visual._x, visual._y, visual._rotation)

    def _settle(self) -> None:
        """Bring `_world`, the parts where they are now, up to date."""
        key = (self._x, self._y, self.angle)
        if key == self._world_key:
            return
        self._world_key = key
        x, y, angle = key
        c, s = math.cos(angle), math.sin(angle)
        world = []
        for part in self._parts:
            if isinstance(part, tuple):
                px, py, r = part
                px, py = x + px * c - py * s, y + px * s + py * c
                world.append(_WorldPart([], [], (px, py, r), (px - r, py - r, px + r, py + r)))
            else:
                points = [(x + px * c - py * s, y + px * s + py * c) for px, py in part]
                normals = []
                for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1], strict=True):
                    dx, dy = bx - ax, by - ay
                    size = math.hypot(dx, dy)
                    normals.append((dy / size, -dx / size))
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                box = (min(xs), min(ys), max(xs), max(ys))
                world.append(_WorldPart(points, normals, None, box))
        self._world = world
        self._tree = Boxes([part.box for part in world]) if len(world) > _MANY_PARTS else None
        boxes = [part.box for part in world]
        self.box = (
            min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes),
        )  # fmt: skip

    def __repr__(self) -> str:
        kind = "fixed " if self._fixed else ""
        return f"<Body of a {kind}{type(self._visual).__name__}, vx={self._vx:g}, vy={self._vy:g}>"


class _WorldPart:
    __slots__ = ("box", "circle", "normals", "points")

    def __init__(
        self,
        points: list[Point],
        normals: list[Point],
        circle: tuple[float, float, float] | None,
        box: tuple[float, float, float, float],
    ) -> None:
        self.points = points  # clockwise on screen, so that the normals point outward
        self.normals = normals
        self.circle = circle
        self.box = box

    def moved(self, dx: float, dy: float) -> _WorldPart:
        circle = self.circle
        if circle is not None:
            circle = (circle[0] + dx, circle[1] + dy, circle[2])
        points = [(x + dx, y + dy) for x, y in self.points]
        return _WorldPart(points, self.normals, circle, self.box)


# Shapes and their weight -------------------------------------------------------------------


def _tidy(points: list[Point]) -> list[Point]:
    """The corners without repeated ones, always in the same direction."""
    kept: list[Point] = []
    for point in points:
        if not kept or math.dist(point, kept[-1]) > 1e-3:
            kept.append(point)
    while len(kept) > 1 and math.dist(kept[0], kept[-1]) <= 1e-3:
        kept.pop()
    if len(kept) < 3 or abs(_signed_area(kept)) < 1e-6:
        return []
    return kept if _signed_area(kept) > 0 else kept[::-1]


def _mass_of(part: Part) -> tuple[float, float, float, float]:
    """``(area, center x, center y, inertia around the center)``."""
    if isinstance(part, tuple):
        area = math.pi * part[2] ** 2
        return area, part[0], part[1], area * part[2] ** 2 / 2
    ox, oy = part[0]
    area = cx = cy = inertia = 0.0
    for (ax, ay), (bx, by) in itertools.pairwise(part[1:]):
        ax, ay, bx, by = ax - ox, ay - oy, bx - ox, by - oy
        cross = ax * by - ay * bx
        area += cross / 2
        cx += cross * (ax + bx) / 6
        cy += cross * (ay + by) / 6
        squares = ax * ax + ax * bx + bx * bx + ay * ay + ay * by + by * by
        inertia += cross * squares / 12
    cx, cy = cx / area, cy / area
    return area, ox + cx, oy + cy, inertia - area * (cx * cx + cy * cy)


def _shape_key(visual: Visual) -> tuple[object, ...]:
    """Something that changes when the shape does. (Not for changes inside a group.)"""
    return (visual.width, visual.height, visual._version)


# Contacts ----------------------------------------------------------------------------------


class _ContactPoint:
    __slots__ = (
        "arrival", "gap", "mass", "most", "name", "press", "rub", "rub_mass",
        "xa", "xb", "ya", "yb",
    )  # fmt: skip

    def __init__(self, name: int, x: float, y: float, gap: float, a: Body, b: Body) -> None:
        self.name = name
        self.xa, self.ya = x - a._x, y - a._y
        self.xb, self.yb = x - b._x, y - b._y
        self.gap = gap  # negative: how far they overlap
        self.press = self.rub = 0.0  # impulses along the normal and across it
        self.most = 0.0
        self.arrival = 0.0
        self.mass = self.rub_mass = 0.0


class _Contact:
    """What two parts of two bodies do to each other. The normal points from a to b."""

    __slots__ = ("a", "b", "friction", "nx", "ny", "points", "solid", "speed", "touching")

    def __init__(self, a: Body, b: Body) -> None:
        self.a, self.b = a, b
        self.nx = self.ny = 0.0
        self.points: list[_ContactPoint] = []
        self.friction = 0.0
        self.solid = True
        self.speed = 0.0  # how fast the bodies come together, before the step
        self.touching = False


_Found = tuple[float, float, list[tuple[int, float, float, float]]]
"""A normal, and points as ``(name, x, y, gap)``."""


def _collide(first: _WorldPart, second: _WorldPart, margin: float) -> _Found | None:
    if first.circle is not None:
        if second.circle is not None:
            return _circles(first.circle, second.circle, margin)
        found = _polygon_circle(second, first.circle, margin)
        return None if found is None else (-found[0], -found[1], found[2])
    if second.circle is not None:
        return _polygon_circle(first, second.circle, margin)
    return _polygons(first, second, margin)


def _sweep(
    first: _WorldPart, second: _WorldPart, vx: float, vy: float, dt: float
) -> tuple[_Found, float, float] | None:
    """What ``second`` will touch if it moves with this speed, seen from ``first``.

    It is moved on by the free space again and again, until there is none (conservative
    advancement). Returns the contact there, and how far it had to move.
    """
    margin = math.hypot(vx, vy) * dt + MARGIN
    time = 0.0
    part = second
    for _ in range(12):
        found = _collide(first, part, margin)
        if found is None:
            return None
        nx, ny, points = found
        gap = min(point[3] for point in points)
        if gap <= MARGIN / 2:
            return found, vx * time, vy * time
        closing = -(vx * nx + vy * ny)
        if closing <= 0.0:
            return None
        time += (gap - MARGIN / 4) / closing
        if time > dt:
            return None
        part = second.moved(vx * time, vy * time)
    return None


def _circles(
    first: tuple[float, float, float], second: tuple[float, float, float], margin: float
) -> _Found | None:
    x1, y1, r1 = first
    x2, y2, r2 = second
    dx, dy = x2 - x1, y2 - y1
    distance = math.hypot(dx, dy)
    gap = distance - r1 - r2
    if gap > margin:
        return None
    nx, ny = (dx / distance, dy / distance) if distance > 1e-9 else (0.0, 1.0)
    reach = r1 + gap / 2
    return nx, ny, [(0, x1 + nx * reach, y1 + ny * reach, gap)]


def _polygon_circle(
    polygon: _WorldPart, circle: tuple[float, float, float], margin: float
) -> _Found | None:
    x, y, r = circle
    points, normals = polygon.points, polygon.normals
    best, edge = -math.inf, 0
    for i, (nx, ny) in enumerate(normals):
        px, py = points[i]
        distance = (x - px) * nx + (y - py) * ny
        if distance > best:
            best, edge = distance, i
    if best > r + margin:
        return None
    nx, ny = normals[edge]
    if best > 1e-9:  # the center is outside: the nearest point may be a corner
        ax, ay = points[edge]
        bx, by = points[(edge + 1) % len(points)]
        ex, ey = bx - ax, by - ay
        along = ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey)
        if not 0.0 <= along <= 1.0:
            cx, cy = (ax, ay) if along < 0.0 else (bx, by)
            dx, dy = x - cx, y - cy
            best = math.hypot(dx, dy)
            if best > r + margin:
                return None
            nx, ny = dx / best, dy / best
    gap = best - r
    reach = r + gap / 2
    return nx, ny, [(0, x - nx * reach, y - ny * reach, gap)]


def _widest_gap(first: _WorldPart, second: _WorldPart) -> tuple[float, int]:
    """The edge of ``first`` from which ``second`` is farthest away, and how far."""
    best, edge = -math.inf, 0
    others = second.points
    for i, (nx, ny) in enumerate(first.normals):
        px, py = first.points[i]
        base = px * nx + py * ny
        gap = min([qx * nx + qy * ny for qx, qy in others]) - base
        if gap > best:
            best, edge = gap, i
    return best, edge


def _polygons(first: _WorldPart, second: _WorldPart, margin: float) -> _Found | None:
    gap_a, edge_a = _widest_gap(first, second)
    if gap_a > margin:
        return None
    gap_b, edge_b = _widest_gap(second, first)
    if gap_b > margin:
        return None
    flipped = gap_b > gap_a + 0.1  # prefer one side, so that the choice does not flicker
    base, other, edge = (second, first, edge_b) if flipped else (first, second, edge_a)
    nx, ny = base.normals[edge]
    ax, ay = base.points[edge]
    count = len(base.points)
    bx, by = base.points[(edge + 1) % count]

    # The edge of the other polygon that faces this one, cut to the width of this edge.
    facing = min(
        range(len(other.normals)),
        key=lambda i: other.normals[i][0] * nx + other.normals[i][1] * ny,
    )
    n = len(other.points)
    cx, cy = other.points[facing]
    dx, dy = other.points[(facing + 1) % n]
    tx, ty = -ny, nx  # along the edge, from a to b
    start, end = ax * tx + ay * ty, bx * tx + by * ty
    c_at, d_at = cx * tx + cy * ty, dx * tx + dy * ty
    names = (edge * 64 + facing) * 4 + (2 if flipped else 0)
    ends = []
    for k, at in enumerate((min(max(c_at, start), end), min(max(d_at, start), end))):
        if c_at == d_at:
            px, py = (cx, cy) if k == 0 else (dx, dy)
        else:
            part = (at - c_at) / (d_at - c_at)
            part = min(max(part, 0.0), 1.0)
            px, py = cx + (dx - cx) * part, cy + (dy - cy) * part
        gap = (px - ax) * nx + (py - ay) * ny
        if gap <= margin:
            ends.append((names + k, px - nx * gap / 2, py - ny * gap / 2, gap))
    if not ends:
        return None
    if len(ends) == 2 and math.dist(ends[0][1:3], ends[1][1:3]) < 1e-3:
        ends.pop()
    # Corner against corner: the edges face each other, but do not lie side by side.
    if max(gap_a, gap_b) > 0 and (max(c_at, d_at) < start or min(c_at, d_at) > end):
        near = (ax, ay) if max(c_at, d_at) < start else (bx, by)
        corner = min(other.points, key=lambda p: math.dist(p, near))
        distance = math.dist(corner, near)
        if distance > margin or distance < 1e-9:
            return None
        nx, ny = (corner[0] - near[0]) / distance, (corner[1] - near[1]) / distance
        middle = ((corner[0] + near[0]) / 2, (corner[1] + near[1]) / 2)
        ends = [(names, *middle, distance)]
    return (-nx, -ny, ends) if flipped else (nx, ny, ends)


# Joints ------------------------------------------------------------------------------------


class Joint:
    """Two objects that hold on to each other. Made by `Physics.pin`, `rope` and others."""

    __slots__ = ("_a", "_b", "_broken", "_local_a", "_local_b", "_physics")

    def __init__(self, physics: Physics, a: Body, b: Body | None, at_a: Point, at_b: Point) -> None:
        self._physics = physics
        self._a, self._b = a, b
        self._local_a = _to_local(a, at_a)
        self._local_b = at_b if b is None else _to_local(b, at_b)
        self._broken = False

    @property
    def ends(self) -> tuple[Point, Point]:
        """The two points that are held together, to draw a rope or a spring between them."""
        return _to_world(self._a, self._local_a), _to_world(self._b, self._local_b)

    @property
    def removed(self) -> bool:
        """Whether it is gone, because it or one of its objects was removed."""
        return self._broken

    def remove(self) -> None:
        """Let go."""
        self._physics._remove_joint(self)

    def _prepare(self, h: float) -> None:
        raise NotImplementedError

    def _solve(self, h: float, bias: bool) -> None:
        raise NotImplementedError

    def _arms(self) -> tuple[float, float, float, float]:
        """From the center of each body to its end, as they are turned now."""
        a, b = self._a, self._b
        ax, ay = _to_world(a, self._local_a)
        if b is None:
            return ax - a._x, ay - a._y, 0.0, 0.0
        bx, by = _to_world(b, self._local_b)
        return ax - a._x, ay - a._y, bx - b._x, by - b._y

    def _apply(self, px: float, py: float, arms: tuple[float, float, float, float]) -> None:
        a, b = self._a, self._b
        a._vx -= px * a._inverse_mass
        a._vy -= py * a._inverse_mass
        a._w -= (arms[0] * py - arms[1] * px) * a._inverse_inertia
        if b is not None:
            b._vx += px * b._inverse_mass
            b._vy += py * b._inverse_mass
            b._w += (arms[2] * py - arms[3] * px) * b._inverse_inertia

    def _drift(self, arms: tuple[float, float, float, float]) -> tuple[float, float]:
        """The speed of the second end, seen from the first."""
        a, b = self._a, self._b
        vx, vy = -(a._vx - a._w * arms[1]), -(a._vy + a._w * arms[0])
        if b is not None:
            vx += b._vx - b._w * arms[3]
            vy += b._vy + b._w * arms[2]
        return vx, vy


class _Pin(Joint):
    """Holds two points together, so that the objects can only turn around them."""

    __slots__ = ("_px", "_py", "_softness")

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._px = self._py = 0.0
        self._softness = (0.0, 1.0, 0.0)

    def _prepare(self, h: float) -> None:
        self._softness = _soft(min(60.0, 0.25 / h), 5.0, h)
        self._apply(self._px, self._py, self._arms())

    def _solve(self, h: float, bias: bool) -> None:
        arms = self._arms()
        xa, ya, xb, yb = arms
        a, b = self._a, self._b
        mass, turn_a = a._inverse_mass, a._inverse_inertia
        turn_b = 0.0
        if b is not None:
            mass, turn_b = mass + b._inverse_mass, b._inverse_inertia
        vx, vy = self._drift(arms)
        scale, impulse_scale = 1.0, 0.0
        if bias:
            (ax, ay), (bx, by) = self.ends
            rate, scale, impulse_scale = self._softness
            vx += (bx - ax) * rate
            vy += (by - ay) * rate
        k11 = mass + ya * ya * turn_a + yb * yb * turn_b
        k12 = -xa * ya * turn_a - xb * yb * turn_b
        k22 = mass + xa * xa * turn_a + xb * xb * turn_b
        size = k11 * k22 - k12 * k12
        if size <= 0.0:
            return
        px = -scale * (k22 * vx - k12 * vy) / size - impulse_scale * self._px
        py = -scale * (k11 * vy - k12 * vx) / size - impulse_scale * self._py
        self._px += px
        self._py += py
        self._apply(px, py, arms)


class _Link(Joint):
    """Keeps two points at a distance: exactly, at most, or pulled there by a spring."""

    __slots__ = ("_impulse", "_kind", "_length", "_softness", "damping", "strength")

    def __init__(
        self, *args: Any, kind: str, length: float, strength: float = 0.0, damping: float = 0.0
    ) -> None:
        super().__init__(*args)
        self._kind = kind
        self._length = length
        self.strength, self.damping = strength, damping
        self._impulse = 0.0
        self._softness = (0.0, 1.0, 0.0)

    @property
    def length(self) -> float:
        """How long the rope, rod, or spring is, in pixels. Change it to pull or let out."""
        return self._length

    @length.setter
    def length(self, value: float) -> None:
        self._length = _size("length", value)
        for body in (self._a, self._b):
            if body is not None:
                body.wake()

    def _axis(self) -> tuple[float, float, float]:
        (ax, ay), (bx, by) = self.ends
        dx, dy = bx - ax, by - ay
        distance = math.hypot(dx, dy)
        if distance < 1e-9:
            return 0.0, 1.0, 0.0
        return dx / distance, dy / distance, distance

    def _prepare(self, h: float) -> None:
        if self._kind == "spring":
            self._softness = _soft(self.strength, self.damping, h)
        else:
            self._softness = _soft(min(60.0, 0.25 / h), 5.0, h)
        nx, ny, _ = self._axis()
        self._apply(self._impulse * nx, self._impulse * ny, self._arms())

    def _solve(self, h: float, bias: bool) -> None:
        if self._kind == "spring" and not bias:
            return  # a spring is meant to be soft
        nx, ny, distance = self._axis()
        arms = self._arms()
        a, b = self._a, self._b
        turn = arms[0] * ny - arms[1] * nx
        mass = a._inverse_mass + turn * turn * a._inverse_inertia
        if b is not None:
            turn = arms[2] * ny - arms[3] * nx
            mass += b._inverse_mass + turn * turn * b._inverse_inertia
        if mass <= 0.0:
            return
        vx, vy = self._drift(arms)
        speed = vx * nx + vy * ny
        stretch = distance - self._length
        scale, impulse_scale = 1.0, 0.0
        if self._kind == "rope" and stretch < 0.0:
            speed += stretch / h  # it may still get longer by this much
        elif bias:
            rate, scale, impulse_scale = self._softness
            speed += stretch * rate
        impulse = -scale * speed / mass - impulse_scale * self._impulse
        if self._kind == "rope":
            impulse = min(self._impulse + impulse, 0.0) - self._impulse  # it only pulls
        self._impulse += impulse
        self._apply(impulse * nx, impulse * ny, arms)


def _to_local(body: Body, point: Point) -> Point:
    c, s = math.cos(body.angle), math.sin(body.angle)
    dx, dy = point[0] - body._x, point[1] - body._y
    return dx * c + dy * s, dy * c - dx * s


def _to_world(body: Body | None, point: Point) -> Point:
    if body is None:
        return point
    c, s = math.cos(body.angle), math.sin(body.angle)
    x, y = point
    return body._x + x * c - y * s, body._y + x * s + y * c


# The world ---------------------------------------------------------------------------------


_Key = tuple[int, int, int, int]


class Physics:
    """Makes objects fall, collide, bounce, and hang on each other.

    Add the objects that take part, and move time forward in every fixed update::

        physics = pk.Physics(gravity=900)
        ball = app.add(pk.Circle(400, 100, 20))
        floor = app.add(pk.Rectangle(400, 580, 800, 40))
        physics.add(ball, bounce=0.6)
        physics.add(floor, fixed=True)

        @app.on_fixed_update
        def update(frame):
            physics.step(frame.dt)

    All of them must be in the same place, such as the scene: the position of an object in a
    group is relative to it. A whole group can be one body.
    """

    def __init__(self, gravity: float | Point = 900.0) -> None:
        self.gravity = gravity
        self._bodies: dict[Visual, Body] = {}
        self._contacts: dict[_Key, _Contact] = {}
        self._joints: list[Joint] = []
        self._ignored: set[tuple[int, int]] = set()
        self._islands: dict[int, list[Body]] = {}
        self._hooks: list[Callable[[Any], object]] = []
        self._next = 0
        self._stepping = False

    @property
    def gravity(self) -> Point:
        """``(x, y)``, in pixels per second, per second. Assign a number for straight down."""
        return self._gravity

    @gravity.setter
    def gravity(self, value: float | Point) -> None:
        self._gravity = (
            _point("gravity", value)
            if isinstance(value, (tuple, list))
            else (0.0, _number("gravity", value))
        )
        for body in getattr(self, "_bodies", {}).values():
            body.wake()

    # Bodies ----------------------------------------------------------------------

    def add(
        self,
        obj: Visual,
        *,
        fixed: bool = False,
        solid: bool = True,
        turns: bool = True,
        bounce: float = 0.0,
        friction: float = 0.5,
        density: float = 1.0,
        gravity: float = 1.0,
    ) -> Body:
        """Let an object take part, with the shape that it has. Returns its `Body`.

        ``fixed`` is for floors and walls. ``solid=False`` only reports hits. ``turns=False``
        keeps a character upright. ``bounce`` goes from 0 to 1, ``friction`` from 0 (ice) to
        about 1 (rubber), and ``density`` makes it heavier or lighter for its size.
        """
        if not isinstance(obj, Visual):
            raise TypeError(f"Physics moves objects such as pk.Circle, got {_shown(obj)}.")
        if obj in self._bodies:
            raise ValueError(f"This object is already part of the physics: {_shown(obj)}.")
        body = Body(
            self, obj, self._next, fixed=fixed, solid=solid, turns=turns, bounce=bounce,
            friction=friction, density=density, gravity=gravity,
        )  # fmt: skip
        self._next += 1
        self._bodies[obj] = body
        return body

    def remove(self, *objects: Visual) -> None:
        """Take objects out, with everything tied to them. Unknown ones are ignored."""
        for obj in objects:
            body = self._bodies.pop(obj, None)
            if body is None:
                continue
            for key, contact in list(self._contacts.items()):
                if contact.a is body or contact.b is body:
                    (contact.b if contact.a is body else contact.a).wake()
                    del self._contacts[key]
            for joint in [j for j in self._joints if body in (j._a, j._b)]:
                self._remove_joint(joint)
            body.wake()

    def clear(self) -> None:
        """Take everything out."""
        self.remove(*list(self._bodies))
        self._ignored.clear()

    def __getitem__(self, obj: Visual) -> Body:
        try:
            return self._bodies[obj]
        except (KeyError, TypeError):
            raise KeyError(f"Not part of the physics: {_shown(obj)}. Add it first.") from None

    def __contains__(self, obj: object) -> bool:
        return obj in self._bodies

    def __iter__(self) -> Iterator[Body]:
        return iter(list(self._bodies.values()))

    def __len__(self) -> int:
        return len(self._bodies)

    def __bool__(self) -> bool:
        return True

    def ignore(self, first: Visual, second: Visual) -> None:
        """Let two objects pass through each other."""
        a, b = self[first], self[second]
        self._ignored.add((min(a._index, b._index), max(a._index, b._index)))
        a.wake()
        b.wake()

    # Joints ----------------------------------------------------------------------

    def pin(self, first: Visual, second: Visual | None, x: float, y: float) -> Joint:
        """Pin two objects together at a point, as with a nail: a wheel on a car, or a door.

        They can still turn around it, and pass through each other. With None as the
        second object, the first one is nailed to the background.
        """
        a = self[first]
        b = None if second is None else self._other(first, second)
        at = (_number("x", x), _number("y", y))
        return self._join(_Pin(self, a, b, at, at))

    def rope(self, first: Visual, second: Visual | Point, length: float | None = None) -> Joint:
        """Tie two objects together. They can come closer, but not farther apart than
        ``length``, which is their distance now unless you say otherwise.

        The second one can also be a point, ``(x, y)``, on the background.
        """
        return self._link("rope", first, second, length)

    def rod(self, first: Visual, second: Visual | Point, length: float | None = None) -> Joint:
        """Hold two objects at a distance from each other. See `rope`."""
        return self._link("rod", first, second, length)

    def spring(
        self,
        first: Visual,
        second: Visual | Point,
        length: float | None = None,
        *,
        strength: float = 2.0,
        damping: float = 0.2,
    ) -> Joint:
        """Connect two objects with a spring. See `rope`.

        ``strength`` is about how many times it swings in a second. ``damping`` is how soon
        that stops: 0 is never, and 1 is at once.
        """
        return self._link(
            "spring", first, second, length,
            strength=_positive("strength", strength), damping=_size("damping", damping),
        )  # fmt: skip

    def _link(
        self,
        kind: str,
        first: Visual,
        second: Visual | Point,
        length: float | None,
        **spring: float,
    ) -> Joint:
        a = self[first]
        start = (a._x, a._y)
        b: Body | None
        if isinstance(second, Visual):
            b = self._other(first, second)
            end = (b._x, b._y)
        else:
            b, end = None, _point("second", second)
        length = math.dist(start, end) if length is None else _size("length", length)
        return self._join(_Link(self, a, b, start, end, kind=kind, length=length, **spring))

    def _other(self, first: Visual, second: Visual) -> Body:
        if first is second:
            raise ValueError("An object can't be tied to itself.")
        return self[second]

    def _join(self, joint: Joint) -> Joint:
        self._joints.append(joint)
        self._wake_joint(joint)
        return joint

    def _wake_joint(self, joint: Joint) -> None:
        joint._a.wake()
        if joint._b is not None:
            joint._b.wake()

    def _remove_joint(self, joint: Joint) -> None:
        if not joint._broken:
            joint._broken = True
            self._joints.remove(joint)
            self._wake_joint(joint)

    # Questions -------------------------------------------------------------------

    def on_hit(self, function: Callback) -> Callback:
        """Run ``function(hit)`` when two objects start to touch. See `Hit`.

        It runs at the end of the step, so it may add and remove objects.
        """
        if not callable(function):
            raise TypeError(f"@physics.on_hit must be used on a function, got {function!r}.")
        try:
            wants_none = not inspect.signature(function).parameters
        except (TypeError, ValueError):
            wants_none = False
        self._hooks.append((lambda _: function()) if wants_none else function)
        return function

    def look(
        self, x1: float, y1: float, x2: float, y2: float, *, ignore: Iterable[Visual] = ()
    ) -> tuple[Visual, float, float] | None:
        """The first solid object on the way from one point to another, and where it is hit.

        Returns ``(object, x, y)``, or None if the way is free. For shots, and for what
        someone can see. An object around the first point does not count.
        """
        start = (_number("x1", x1), _number("y1", y1))
        end = (_number("x2", x2), _number("y2", y2))
        skipped = set(ignore)
        best: tuple[Visual, float, float] | None = None
        nearest = 1.0
        for body in self._bodies.values():
            if not body._solid or body._visual in skipped:
                continue
            self._refresh(body)
            body._settle()
            part = _ray(body, start, end)
            if part is not None and part <= nearest:
                nearest = part
                x = start[0] + (end[0] - start[0]) * part
                y = start[1] + (end[1] - start[1]) * part
                best = (body._visual, x, y)
        return best

    # Time ------------------------------------------------------------------------

    def step(self, dt: float) -> None:
        """Move time forward by ``dt`` seconds. Call it once in every fixed update."""
        dt = _number("dt", dt)
        if dt < 0:
            raise ValueError(f"dt can't be negative, got {dt!r}.")
        if self._stepping:
            raise RuntimeError("physics.step() can't be called from an on_hit function.")
        if not dt:
            return
        self._stepping = True
        try:
            hits: list[Hit] = []
            pieces = max(1, math.ceil(dt / MAX_STEP - 1e-9))
            for _ in range(min(pieces, 10)):
                hits += self._step(dt / pieces)
        finally:
            self._stepping = False
        for hit in hits:
            for hook in self._hooks:
                hook(hit)

    def _refresh(self, body: Body) -> None:
        """Notice what the program did to the visual since the last step."""
        visual = body._visual
        if body._shape_key != _shape_key(visual):
            body._world_key = None
            body._read_shape()
            self._disturb(body)
            body._settle()
            left, top, right, bottom = body.box
            for other in self._bodies.values():  # it may have grown into others
                box = other.box
                if box[0] < right and box[2] > left and box[1] < bottom and box[3] > top:
                    other.wake()
        elif body._placed != (visual._x, visual._y, visual._rotation):
            body._read_place()
            self._disturb(body)

    def _disturb(self, body: Body) -> None:
        body.wake()
        for contact in self._contacts.values():
            if contact.a is body or contact.b is body:
                (contact.b if contact.a is body else contact.a).wake()

    def _wake(self, body: Body) -> None:
        for other in self._islands.pop(id(body), [body]):
            self._islands.pop(id(other), None)
            other._sleeping = False
            other._rest = 0.0

    def _step(self, dt: float) -> list[Hit]:
        bodies = list(self._bodies.values())
        for body in bodies:
            self._refresh(body)
        for joint in self._joints:
            if joint._b is not None:
                for body, tied in ((joint._a, joint._b), (joint._b, joint._a)):
                    if body._sleeping and not _idle(tied):
                        self._wake(body)
        touched = self._find_contacts(bodies, dt)
        moving = [
            body for body in bodies
            if not body._sleeping
            and (body._inverse_mass or body._vx or body._vy or body._w)
        ]  # fmt: skip
        solid = [
            c for c in self._contacts.values()
            if c.solid and not (_idle(c.a) and _idle(c.b))
        ]  # fmt: skip
        joints = [
            j for j in self._joints
            if not (_idle(j._a) and (j._b is None or _idle(j._b)))
        ]  # fmt: skip
        self._solve(moving, solid, joints, dt)
        gx, gy = self._gravity
        size = math.hypot(gx, gy)
        down = (gx / size, gy / size) if size else (0.0, 1.0)
        return self._finish(moving, down, dt, touched)

    def _find_contacts(self, bodies: list[Body], dt: float) -> set[tuple[int, int]]:
        """Find every contact of this step. Returns the pairs that touched before."""
        entries = []
        gx, gy = abs(self._gravity[0]) * dt * dt, abs(self._gravity[1]) * dt * dt
        for body in bodies:
            body._settle()
            left, top, right, bottom = body.box
            dx, dy = body._vx * dt, body._vy * dt  # including where it is going
            extra = 0.0 if _idle(body) else MARGIN
            entries.append((
                left + min(dx, 0.0) - gx - extra, top + min(dy, 0.0) - gy - extra,
                right + max(dx, 0.0) + gx + extra, bottom + max(dy, 0.0) + gy + extra, body,
            ))  # fmt: skip
        entries.sort(key=_left_side)
        before, found = self._contacts, dict[_Key, _Contact]()
        known: dict[tuple[int, int], list[_Key]] = {}
        for key in before:
            known.setdefault((key[0], key[1]), []).append(key)
        apart = {
            (min(j._a._index, j._b._index), max(j._a._index, j._b._index))
            for j in self._joints
            if j._b is not None and isinstance(j, _Pin)
        } | self._ignored
        waiting: list[tuple[float, float, float, float, Body]] = []
        for entry in entries:
            left, top, _, bottom, one = entry
            waiting = [other for other in waiting if other[2] >= left]
            for _, other_top, _, other_bottom, other in waiting:
                if other_top > bottom or other_bottom < top:
                    continue
                a, b = (one, other) if one._index < other._index else (other, one)
                if _idle(a) and _idle(b):
                    self._keep(known, before, found, a, b)
                elif (a._inverse_mass or b._inverse_mass or not (a._solid and b._solid)) and (
                    not apart or (a._index, b._index) not in apart
                ):
                    self._compare(a, b, before, found, dt)
            waiting.append(entry)
        # In order of the bodies, so that the result does not depend on where things are.
        self._contacts = dict(sorted(found.items()))
        return {(key[0], key[1]) for key, contact in before.items() if contact.touching}

    @staticmethod
    def _keep(
        known: dict[tuple[int, int], list[_Key]],
        before: dict[_Key, _Contact],
        found: dict[_Key, _Contact],
        a: Body,
        b: Body,
    ) -> None:
        """Nothing changes between two bodies at rest: keep what was known."""
        for key in known.get((a._index, b._index), ()):
            found[key] = before[key]

    def _compare(
        self,
        a: Body,
        b: Body,
        before: dict[_Key, _Contact],
        found: dict[_Key, _Contact],
        dt: float,
    ) -> None:
        vx, vy = b._vx - a._vx, b._vy - a._vy
        gravity = (b._gravity if b._inverse_mass else 0.0) - (
            a._gravity if a._inverse_mass else 0.0
        )
        vx += self._gravity[0] * gravity * dt
        vy += self._gravity[1] * gravity * dt
        fast = a._solid and b._solid and math.hypot(vx, vy) * dt > MARGIN
        reach = math.hypot(vx, vy) * dt + MARGIN if fast else MARGIN
        for i in a._near(b.box, reach):
            first = a._world[i]
            left, top, right, bottom = first.box
            for j in b._near(first.box, reach):
                second = b._world[j]
                box = second.box
                if (
                    box[0] - reach > right or box[2] + reach < left
                    or box[1] - reach > bottom or box[3] + reach < top
                ):  # fmt: skip
                    continue
                result = _collide(first, second, MARGIN)
                dx = dy = 0.0
                if result is None:
                    swept = _sweep(first, second, vx, vy, dt) if fast else None
                    if swept is None:
                        continue
                    result, dx, dy = swept
                key = (a._index, b._index, i, j)
                found[key] = self._contact(a, b, result, dx, dy, before.get(key), dt)

    def _contact(
        self,
        a: Body,
        b: Body,
        result: _Found,
        dx: float,
        dy: float,
        old: _Contact | None,
        dt: float,
    ) -> _Contact:
        contact = _Contact(a, b)
        contact.nx, contact.ny, points = result
        contact.solid = a._solid and b._solid
        contact.friction = math.sqrt(a._friction * b._friction)
        bounce = max(a._bounce, b._bounce)
        known = {} if old is None else {point.name: point for point in old.points}
        ahead = dx * contact.nx + dy * contact.ny
        for name, x, y, gap in points:
            point = _ContactPoint(name, x, y, gap - ahead, a, b)
            point.xb -= dx
            point.yb -= dy
            last = known.get(name)
            if last is not None:
                point.press, point.rub = last.press, last.rub
            contact.points.append(point)
            speed = -_approach(contact, point)
            contact.speed = max(contact.speed, speed)
            # Judged by the speed before the hit, which the solver then removes.
            point.arrival = speed * bounce if speed > _BOUNCE_SPEED else 0.0
        nearest = min(point.gap for point in contact.points)
        if contact.solid and nearest <= SLOP + max(contact.speed, 0.0) * dt:
            for body, against in ((a, b), (b, a)):
                if body._sleeping and not _idle(against):
                    self._wake(body)
        return contact

    def _solve(
        self, moving: list[Body], contacts: list[_Contact], joints: list[Joint], dt: float
    ) -> None:
        h = dt / SUBSTEPS
        gx, gy = self._gravity[0] * h, self._gravity[1] * h
        hertz = min(60.0, 0.25 / h)
        between = _soft(hertz, 10.0, h)
        against_fixed = _soft(2 * hertz, 10.0, h)
        work = []
        for contact in contacts:
            a, b, nx, ny = contact.a, contact.b, contact.nx, contact.ny
            mass = a._inverse_mass + b._inverse_mass
            if not mass and not (a._inverse_inertia or b._inverse_inertia):
                continue
            ia, ib = a._inverse_inertia, b._inverse_inertia
            for point in contact.points:
                across_a = point.xa * ny - point.ya * nx
                across_b = point.xb * ny - point.yb * nx
                point.mass = 1 / (mass + across_a * across_a * ia + across_b * across_b * ib)
                along_a = point.xa * nx + point.ya * ny
                along_b = point.xb * nx + point.yb * ny
                point.rub_mass = 1 / (mass + along_a * along_a * ia + along_b * along_b * ib)
                point.most = 0.0
            fixed = not a._inverse_mass or not b._inverse_mass
            work.append((contact, against_fixed if fixed else between))
        for body in moving:
            body._dx = body._dy = body._turned = 0.0
        for contact, _ in work:
            for body in (contact.a, contact.b):
                body._dx = body._dy = body._turned = 0.0
        for _ in range(SUBSTEPS):
            for body in moving:
                if body._inverse_mass:
                    body._vx += gx * body._gravity
                    body._vy += gy * body._gravity
                    speed = math.hypot(body._vx, body._vy)
                    if speed > _FASTEST:
                        body._vx *= _FASTEST / speed
                        body._vy *= _FASTEST / speed
                    if abs(body._w) > _FASTEST_SPIN:
                        body._w = math.copysign(_FASTEST_SPIN, body._w)
            for joint in joints:
                joint._prepare(h)
            for contact, _ in work:
                _repeat_impulses(contact)
            for joint in joints:
                joint._solve(h, True)
            for contact, softness in work:
                _solve_contact(contact, softness, h)
            for body in moving:
                dx, dy, turn = body._vx * h, body._vy * h, body._w * h
                body._x += dx
                body._y += dy
                body.angle += turn
                body._dx += dx
                body._dy += dy
                body._turned += turn
            for joint in joints:
                joint._solve(h, False)
            for contact, _ in work:
                _solve_contact(contact, None, h)
        for contact, _ in work:
            _bounce_back(contact)

    def _finish(
        self, moving: list[Body], down: Point, dt: float, touched: set[tuple[int, int]]
    ) -> list[Hit]:
        """Write the result to the visuals, report hits, and let bodies at rest sleep."""
        for body in moving:
            if body._inverse_mass and body._solid:
                self._stay_on_this_side(body)
            body._write_place()
            body._grounded = False
        hits: list[Hit] = []
        groups = _Groups()
        for contact in self._contacts.values():
            a, b = contact.a, contact.b
            if not (_idle(a) and _idle(b)):
                near = any(point.gap <= SLOP or point.most > 0 for point in contact.points)
                pair = (a._index, b._index)
                if near and pair not in touched:
                    touched.add(pair)
                    point = min(contact.points, key=lambda point: point.gap)
                    x, y = b._x + point.xb, b._y + point.yb
                    hits.append(Hit(a._visual, b._visual, x, y, max(contact.speed, 0.0)))
                # A tiny gap for one step, as in a stack that settles, is not the end of it.
                contact.touching = near or (
                    pair in touched and any(point.gap <= MARGIN / 2 for point in contact.points)
                )
            if contact.solid and contact.touching:
                along = contact.nx * down[0] + contact.ny * down[1]
                if min(_approach(contact, point) for point in contact.points) > _BOUNCE_SPEED:
                    along = 0.0  # it is jumping off
                if along > _GROUND:
                    a._grounded = True
                elif along < -_GROUND:
                    b._grounded = True
                if a._inverse_mass and b._inverse_mass:
                    groups.join(a, b)
                elif not a._inverse_mass and (a._vx or a._vy or a._w):
                    b._rest = 0.0  # carried by something that moves
                elif not b._inverse_mass and (b._vx or b._vy or b._w):
                    a._rest = 0.0
        for joint in self._joints:
            if joint._b is not None and joint._a._inverse_mass and joint._b._inverse_mass:
                groups.join(joint._a, joint._b)
        sets: dict[int, list[Body]] = {}
        for body in moving:
            if not body._inverse_mass:
                continue
            slow = abs(body._vx) + abs(body._vy) < _REST_SPEED and abs(body._w) < _REST_SPIN
            body._rest = body._rest + dt if slow else 0.0
            sets.setdefault(id(groups.top(body)), []).append(body)
        for members in sets.values():
            if all(body._rest >= _REST_TIME for body in members):
                for body in members:
                    body._sleeping = True
                    body._vx = body._vy = body._w = 0.0
                    self._islands[id(body)] = members
        return hits

    def _stay_on_this_side(self, body: Body) -> None:
        """Bring back a body whose center went into something fixed: a hard hit on one corner
        can spin the rest of it across a thin wall."""
        dx, dy = body._dx, body._dy
        if abs(dx) + abs(dy) < MARGIN:
            return
        end = (body._x, body._y)
        start = (end[0] - dx, end[1] - dy)
        nearest = 1.0
        for other in self._bodies.values():
            if other._inverse_mass or not other._solid:
                continue
            left, top, right, bottom = other.box
            if (
                max(start[0], end[0]) < left or min(start[0], end[0]) > right
                or max(start[1], end[1]) < top or min(start[1], end[1]) > bottom
            ):  # fmt: skip
                continue
            pair = (min(body._index, other._index), max(body._index, other._index))
            part = None if pair in self._ignored else _ray(other, start, end)
            if part is not None:
                nearest = min(nearest, part)
        if nearest < 1.0:
            part = max(nearest - 1.0 / math.hypot(dx, dy), 0.0)
            body._x, body._y = start[0] + dx * part, start[1] + dy * part

    def __repr__(self) -> str:
        return f"<Physics with {len(self._bodies)} bodies and {len(self._joints)} joints>"


class _Groups:
    """Which bodies are connected through others (union-find)."""

    def __init__(self) -> None:
        self._up: dict[int, Body] = {}

    def top(self, body: Body) -> Body:
        while (above := self._up.get(id(body), body)) is not body:
            body = above
        return body

    def join(self, first: Body, second: Body) -> None:
        a, b = self.top(first), self.top(second)
        if a is not b:
            self._up[id(b)] = a


def _left_side(entry: tuple[float, float, float, float, Body]) -> float:
    return entry[0]


def _idle(body: Body) -> bool:
    """Whether a body neither moves nor could be moved right now."""
    return body._sleeping or not (body._inverse_mass or body._vx or body._vy or body._w)


def _approach(contact: _Contact, point: _ContactPoint) -> float:
    """How fast two bodies move apart at a point. Negative: toward each other."""
    a, b = contact.a, contact.b
    vx = b._vx - b._w * point.yb - a._vx + a._w * point.ya
    vy = b._vy + b._w * point.xb - a._vy - a._w * point.xa
    return vx * contact.nx + vy * contact.ny


def _push_apart(contact: _Contact, point: _ContactPoint, px: float, py: float) -> None:
    a, b = contact.a, contact.b
    a._vx -= px * a._inverse_mass
    a._vy -= py * a._inverse_mass
    a._w -= (point.xa * py - point.ya * px) * a._inverse_inertia
    b._vx += px * b._inverse_mass
    b._vy += py * b._inverse_mass
    b._w += (point.xb * py - point.yb * px) * b._inverse_inertia


def _repeat_impulses(contact: _Contact) -> None:
    nx, ny = contact.nx, contact.ny
    for point in contact.points:
        if point.press or point.rub:
            _push_apart(
                contact, point, point.press * nx - point.rub * ny, point.press * ny + point.rub * nx
            )


def _solve_contact(
    contact: _Contact, softness: tuple[float, float, float] | None, h: float
) -> None:
    """One pass over the points of a contact. Without ``softness``, only the speed counts."""
    a, b, nx, ny = contact.a, contact.b, contact.nx, contact.ny
    ma, mb, ia, ib = a._inverse_mass, b._inverse_mass, a._inverse_inertia, b._inverse_inertia
    avx, avy, aw, bvx, bvy, bw = a._vx, a._vy, a._w, b._vx, b._vy, b._w
    dx, dy = b._dx - a._dx, b._dy - a._dy
    turned_a, turned_b = a._turned, b._turned
    moved = dx * nx + dy * ny
    friction = contact.friction
    for point in contact.points:
        xa, ya, xb, yb = point.xa, point.ya, point.xb, point.yb
        across_a, across_b = xa * ny - ya * nx, xb * ny - yb * nx
        gap = point.gap + moved + turned_b * across_b - turned_a * across_a
        speed = (
            (bvx - bw * yb - avx + aw * ya) * nx + (bvy + bw * xb - avy - aw * xa) * ny
        )  # fmt: skip
        if gap > 0.0:
            impulse = -point.mass * (speed + gap / h)
        elif softness is not None:
            rate, scale, impulse_scale = softness
            bias = max(rate * min(gap + SLOP, 0.0), -_PUSH_OUT_SPEED)
            impulse = -point.mass * scale * (speed + bias) - impulse_scale * point.press
        else:
            impulse = -point.mass * speed
        press = point.press + impulse
        if press < 0.0:
            press = 0.0
        impulse = press - point.press
        point.press = press
        if press > point.most:
            point.most = press
        px, py = impulse * nx, impulse * ny
        avx -= px * ma
        avy -= py * ma
        aw -= across_a * impulse * ia
        bvx += px * mb
        bvy += py * mb
        bw += across_b * impulse * ib

        along_a, along_b = xa * nx + ya * ny, xb * nx + yb * ny
        slide = (bvy + bw * xb - avy - aw * xa) * nx - (bvx - bw * yb - avx + aw * ya) * ny
        most = friction * press
        rub = point.rub - point.rub_mass * slide
        rub = most if rub > most else -most if rub < -most else rub
        impulse = rub - point.rub
        point.rub = rub
        px, py = -impulse * ny, impulse * nx
        avx -= px * ma
        avy -= py * ma
        aw -= along_a * impulse * ia
        bvx += px * mb
        bvy += py * mb
        bw += along_b * impulse * ib
    a._vx, a._vy, a._w, b._vx, b._vy, b._w = avx, avy, aw, bvx, bvy, bw


def _bounce_back(contact: _Contact) -> None:
    for point in contact.points:
        if point.arrival > 0.0 and point.most > 0.0:
            speed = _approach(contact, point)
            press = max(point.press - point.mass * (speed - point.arrival), 0.0)
            impulse = press - point.press
            point.press = press
            _push_apart(contact, point, impulse * contact.nx, impulse * contact.ny)


def _ray(body: Body, start: Point, end: Point) -> float | None:
    """How much of the way from ``start`` to ``end`` is free, from 0 to 1. None: all of it.
    A part that ``start`` is inside of does not count."""
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    best: float | None = None
    around = (min(x, end[0]), min(y, end[1]), max(x, end[0]), max(y, end[1]))
    for index in body._near(around, 0.0):
        part = body._world[index]
        if part.circle is not None:
            cx, cy, r = part.circle
            fx, fy = x - cx, y - cy
            a, b, c = dx * dx + dy * dy, fx * dx + fy * dy, fx * fx + fy * fy - r * r
            inside = b * b - a * c
            if c <= 0.0 or a == 0.0 or inside < 0.0:
                continue
            entry = (-b - math.sqrt(inside)) / a
            if not 0.0 <= entry <= 1.0:
                continue
        else:
            entry, leave = -math.inf, 1.0
            for (px, py), (nx, ny) in zip(part.points, part.normals, strict=True):
                distance = (px - x) * nx + (py - y) * ny
                along = dx * nx + dy * ny
                if along == 0.0:
                    if distance < 0.0:
                        entry, leave = 1.0, 0.0
                        break
                elif along < 0.0:
                    entry = max(entry, distance / along)
                else:
                    leave = min(leave, distance / along)
            if entry < 0.0 or entry > leave:
                continue
        if best is None or entry < best:
            best = entry
    return best


def _bounce(value: object) -> float:
    number = _number("bounce", value)
    if not 0.0 <= number <= 1.0:
        raise ValueError(f"bounce must be from 0 to 1, got {value!r}.")
    return number


def _positive(name: str, value: object) -> float:
    number = _number(name, value)
    if number <= 0:
        raise ValueError(f"{name} must be more than 0, got {value!r}.")
    return number
