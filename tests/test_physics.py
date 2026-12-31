"""Physics: compared with formulas, and with what must never happen."""

from __future__ import annotations

import math
import random

import pytest

import play_kit as pk
from play_kit.testing import run_headless

STEP = 1 / 60


def run(physics: pk.Physics, seconds: float) -> None:
    for _ in range(round(seconds * 60)):
        physics.step(STEP)


def with_floor(gravity: float = 900, **options: float) -> tuple[pk.Physics, pk.Rectangle]:
    """A floor whose surface is at y=500."""
    physics = pk.Physics(gravity)
    floor = pk.Rectangle(400, 520, 4000, 40)
    physics.add(floor, fixed=True, **options)
    return physics, floor


def test_objects_fall_as_they_should() -> None:
    physics = pk.Physics(900)
    ball = pk.Circle(100, 0, 10)
    body = physics.add(ball)
    run(physics, 1)
    assert body.vy == pytest.approx(900)
    assert ball.y == pytest.approx(450, abs=3)
    assert ball.x == 100


def test_gravity_can_be_changed_for_all_or_for_one() -> None:
    physics = pk.Physics((300, 0))
    normal, floating, rising = pk.Circle(0, 0, 5), pk.Circle(0, 50, 5), pk.Circle(0, 100, 5)
    physics.add(normal)
    physics.add(floating, gravity=0)
    physics.add(rising, gravity=-1)
    run(physics, 1)
    assert normal.x > 100
    assert floating.position == (0, 50)
    assert rising.x < -100
    physics.gravity = 0
    assert physics.gravity == (0, 0)


def test_a_box_comes_to_rest_and_sleeps() -> None:
    physics, floor = with_floor()
    box = pk.Rectangle(400, 300, 40, 40)
    body = physics.add(box)
    assert not body.on_ground
    run(physics, 3)
    assert box.bottom == pytest.approx(500, abs=0.3)
    assert box.rotation == pytest.approx(0, abs=0.1)
    assert body.on_ground
    assert body.sleeping
    assert body.touching == [floor]
    assert body.speed == 0


@pytest.mark.parametrize(("bounce", "height"), [(1.0, 200), (0.5, 50), (0.0, 0)])
def test_bouncing(bounce: float, height: float) -> None:
    physics, _ = with_floor()
    ball = pk.Circle(400, 280, 20)
    physics.add(ball, bounce=bounce)
    highest = 0.0
    landed = False
    for _ in range(100):
        physics.step(STEP)
        assert ball.bottom < 500.5  # it never sinks in, however fast it is
        landed = landed or physics[ball].vy <= 0
        if landed:
            highest = max(highest, 500 - ball.bottom)
    assert highest == pytest.approx(height, abs=0.07 * height + 0.5)


@pytest.mark.parametrize("degrees", [20, 26, 28, 35])
def test_friction_holds_on_a_slope_up_to_the_right_angle(degrees: float) -> None:
    physics = pk.Physics(900)
    slope = pk.Rectangle(0, 0, 4000, 40, rotation=degrees)
    physics.add(slope, fixed=True, friction=0.5)
    angle = math.radians(degrees)
    box = pk.Rectangle(math.sin(angle) * 40, -math.cos(angle) * 40, 40, 40, rotation=degrees)
    physics.add(box, friction=0.5)
    start = box.position
    run(physics, 1)
    pull = max(0.0, 900 * (math.sin(angle) - 0.5 * math.cos(angle)))
    assert math.dist(start, box.position) == pytest.approx(pull / 2, abs=2)


def test_a_stack_stands_still() -> None:
    physics, _ = with_floor()
    boxes = [pk.Rectangle(400, 480 - 40 * i, 40, 40) for i in range(10)]
    for box in boxes:
        physics.add(box)
    run(physics, 5)
    assert all(abs(box.x - 400) < 1 for box in boxes)
    assert boxes[-1].y == pytest.approx(480 - 40 * 9, abs=3)
    assert all(physics[box].sleeping for box in boxes)


def test_a_stack_wakes_up_and_falls_when_its_lowest_box_is_removed() -> None:
    physics, _ = with_floor()
    boxes = [pk.Rectangle(400, 480 - 40 * i, 40, 40) for i in range(4)]
    for box in boxes:
        physics.add(box)
    run(physics, 3)
    physics.remove(boxes[0])
    run(physics, 2)
    assert boxes[1].bottom == pytest.approx(500, abs=1)
    assert boxes[0] not in physics


def test_equal_balls_exchange_their_speed() -> None:
    physics = pk.Physics(0)
    a, b = pk.Circle(0, 0, 20), pk.Circle(200, 0, 20)
    physics.add(a, bounce=1)
    physics.add(b, bounce=1)
    physics[a].vx = 300
    run(physics, 1)
    assert physics[a].vx == pytest.approx(0, abs=1)
    assert physics[b].vx == pytest.approx(300, abs=1)


def test_no_momentum_is_lost_in_a_hit() -> None:
    physics = pk.Physics(0)
    a = pk.Rectangle(0, 0, 60, 30, rotation=20)
    b = pk.Polygon([(150, -20), (190, 10), (150, 30)])
    physics.add(a)
    physics.add(b, density=3, bounce=0.5)
    physics[a].velocity = (500, 20)

    def momentum() -> tuple[float, float]:
        bodies = list(physics)
        return sum(o.mass * o.vx for o in bodies), sum(o.mass * o.vy for o in bodies)

    before = momentum()
    run(physics, 1)
    assert physics[b].vx > 50
    assert momentum() == pytest.approx(before, rel=1e-6)


def test_nothing_passes_through_a_thin_wall() -> None:
    for seed in range(60):
        rng = random.Random(seed)
        physics = pk.Physics(0)
        physics.add(pk.Rectangle(400, 0, 3, 4000), fixed=True)
        thing: pk.Visual = (
            pk.Circle(0, 0, rng.uniform(2, 20))
            if seed % 2
            else pk.Rectangle(0, 0, rng.uniform(4, 40), 10, rotation=rng.uniform(0, 360))
        )
        body = physics.add(thing)
        body.velocity = (rng.uniform(500, 15_000), rng.uniform(-3000, 3000))
        body.spin = rng.uniform(-700, 700)
        for _ in range(60):
            physics.step(STEP)
            assert thing.x < 401, seed


def test_a_fast_ball_misses_what_it_does_not_touch() -> None:
    physics = pk.Physics(0)
    ball = pk.Circle(0, 0, 10)
    physics.add(ball).vx = 6000
    physics.add(pk.Rectangle(400, 60, 80, 80), fixed=True)  # its top is 10 pixels too low
    run(physics, 0.2)
    assert ball.y == 0
    assert physics[ball].vx == 6000


def test_hits_are_reported_once() -> None:
    physics, floor = with_floor()
    ball = pk.Circle(400, 280, 20)
    physics.add(ball)
    hits: list[pk.Hit] = []
    physics.on_hit(hits.append)
    run(physics, 3)
    assert len(hits) == 1
    assert hits[0].other(ball) is floor
    assert hits[0].other(floor) is ball
    assert hits[0].other(pk.Circle(0, 0)) is None
    assert hits[0].speed == pytest.approx(600, abs=20)
    assert (hits[0].x, hits[0].y) == pytest.approx((400, 500), abs=2)


def test_objects_that_are_not_solid_report_hits_and_stop_nothing() -> None:
    physics = pk.Physics(900)
    goal = pk.Rectangle(100, 200, 200, 20)
    physics.add(goal, fixed=True, solid=False)
    ball = pk.Circle(100, 0, 10)
    physics.add(ball)
    seen = []

    @physics.on_hit
    def hit(event: pk.Hit) -> None:
        seen.append(event.other(ball))
        physics.remove(goal)  # allowed here

    run(physics, 1)
    assert seen == [goal]
    assert ball.y > 400


def test_a_fixed_object_with_a_speed_carries_others() -> None:
    physics = pk.Physics(900)
    lift = pk.Rectangle(100, 500, 200, 20)
    physics.add(lift, fixed=True)
    box = pk.Rectangle(100, 470, 40, 40)
    physics.add(box)
    run(physics, 2)
    assert physics[box].sleeping
    physics[lift].velocity = (60, -60)
    run(physics, 2)
    assert lift.position == pytest.approx((220, 380))
    assert box.bottom == pytest.approx(lift.top, abs=1)
    assert box.x == pytest.approx(220, abs=5)


def test_moving_the_object_moves_its_body() -> None:
    physics, floor = with_floor()
    box = pk.Rectangle(400, 480, 40, 40)
    physics.add(box)
    run(physics, 2)
    box.position = (700, 100)
    run(physics, 0.5)
    assert box.x == pytest.approx(700)
    assert box.y > 150
    run(physics, 3)
    assert physics[box].sleeping
    floor.y += 100  # what it stands on goes away
    run(physics, 3)
    assert box.bottom == pytest.approx(600, abs=0.5)


def test_a_changed_size_counts() -> None:
    physics, _ = with_floor()
    ball = pk.Circle(400, 480, 20)
    body = physics.add(ball)
    before = body.mass
    ball.radius = 40
    run(physics, 3)
    assert body.mass == pytest.approx(4 * before)
    assert ball.bottom == pytest.approx(500, abs=1)


def test_a_character_stays_upright_and_can_jump() -> None:
    physics, _ = with_floor()
    hero = pk.Rectangle(400, 450, 20, 60)
    body = physics.add(hero, turns=False, friction=0)
    physics.add(pk.Rectangle(600, 400, 40, 200), fixed=True)
    run(physics, 1)
    assert body.on_ground
    body.vy = -500
    physics.step(STEP)
    assert not body.on_ground
    for _ in range(240):
        body.vx = 200
        physics.step(STEP)
    assert hero.rotation == 0
    assert hero.right == pytest.approx(580, abs=1)  # stopped by the wall, on the ground again
    assert body.on_ground


def test_a_pendulum_swings_at_the_right_pace() -> None:
    physics = pk.Physics(900)
    ball = pk.Circle(400 + 200 * math.sin(0.1), 100 + 200 * math.cos(0.1), 5)
    physics.add(ball)
    physics.rod(ball, (400, 100))
    crossings = []
    before = ball.x
    for i in range(600):
        physics.step(STEP)
        if before < 400 <= ball.x:
            crossings.append(i)
        before = ball.x
        assert math.dist(ball.position, (400, 100)) == pytest.approx(200, abs=2)
    period = (crossings[-1] - crossings[0]) / (len(crossings) - 1) * STEP
    assert period == pytest.approx(2 * math.pi * math.sqrt(200 / 900), rel=0.02)


def test_a_rope_only_pulls() -> None:
    physics = pk.Physics(900)
    lamp = pk.Circle(100, 50, 10)
    physics.add(lamp)
    rope = physics.rope(lamp, (100, 0), 150)
    physics.step(STEP)
    assert physics[lamp].vy == pytest.approx(15)  # it is still slack
    run(physics, 4)
    assert lamp.y == pytest.approx(150, abs=2)
    assert rope.ends == (pytest.approx((100, lamp.y)), (100, 0))
    rope.remove()
    rope.remove()
    assert rope.removed
    run(physics, 0.5)
    assert lamp.y > 200


def test_a_spring_swings_and_calms_down() -> None:
    physics = pk.Physics(0)
    weight = pk.Circle(0, 100, 10)
    physics.add(weight)
    physics.spring(weight, (0, 0), 50, strength=2, damping=0.3)
    ys = []
    for _ in range(300):
        physics.step(STEP)
        ys.append(weight.y)
    assert min(ys) < 45
    assert ys[-1] == pytest.approx(50, abs=0.5)


def test_a_pin_holds_two_objects_together() -> None:
    physics = pk.Physics(900)
    door = pk.Rectangle(200, 100, 200, 10)
    physics.add(door)
    pin = physics.pin(door, None, 100, 100)
    lowest = 0.0
    for _ in range(300):
        physics.step(STEP)
        lowest = max(lowest, door.y)
        assert math.dist(*pin.ends) < 1.5
    assert lowest > 180
    car, wheel = pk.Rectangle(500, 0, 80, 20), pk.Circle(480, 10, 15)
    physics.add(car)
    physics.add(wheel)
    physics.pin(car, wheel, 480, 10)
    run(physics, 0.5)
    assert wheel not in physics[car].touching  # they overlap, and do not push each other
    physics.remove(car)
    assert len(physics) == 2


def test_ignored_pairs_pass_through_each_other() -> None:
    physics, floor = with_floor()
    ghost = pk.Circle(400, 400, 20)
    physics.add(ghost)
    physics.ignore(ghost, floor)
    run(physics, 1.5)
    assert ghost.y > 700


def test_looking_finds_the_first_solid_object() -> None:
    physics = pk.Physics()
    near, far = pk.Rectangle(100, 0, 20, 40), pk.Circle(200, 0, 10)
    glass = pk.Rectangle(50, 0, 10, 40)
    physics.add(near, fixed=True)
    physics.add(far, fixed=True)
    physics.add(glass, fixed=True, solid=False)
    assert physics.look(0, 0, 300, 0) == (near, pytest.approx(90), 0)
    assert physics.look(0, 0, 300, 0, ignore=[near]) == (far, pytest.approx(190), 0)
    assert physics.look(0, 0, 80, 0) is None
    assert physics.look(0, 100, 300, 100) is None


def test_a_group_is_one_body() -> None:
    physics, _ = with_floor()
    hammer = pk.Group(pk.Circle(0, 0, 10), pk.Rectangle(50, 0, 40, 40), x=300, y=300)
    body = physics.add(hammer)
    assert body.mass == pytest.approx((math.pi * 100 + 1600) / 1000)
    run(physics, 5)
    assert body.sleeping
    assert hammer.rotation != 0  # it fell over
    assert 400 < hammer.y < 500


def test_a_scene_is_repeatable() -> None:
    def play() -> list[tuple[float, float]]:
        rng = random.Random(4)
        physics, _ = with_floor()
        things: list[pk.Visual] = []
        for _ in range(15):
            x, y = rng.uniform(300, 500), rng.uniform(0, 400)
            things.append(pk.Circle(x, y, 15) if rng.random() < 0.5 else pk.Rectangle(x, y))
            physics.add(things[-1])
        run(physics, 3)
        return [thing.position for thing in things]

    assert play() == play()


def test_a_push_is_divided_by_the_weight() -> None:
    physics = pk.Physics(0)
    box = pk.Rectangle(0, 0, 40, 40)
    body = physics.add(box, density=2)
    assert body.mass == pytest.approx(3.2)
    body.push(32, 0)
    assert body.velocity == (pytest.approx(10), 0)
    assert body.spin == 0
    body.push(0, 32, at=(20, 0))
    assert body.spin > 0  # clockwise: its right side was pushed down


def test_physics_in_an_app() -> None:
    app = pk.create_app(200, 200)
    physics = pk.Physics()
    ball = app.add(pk.Circle(100, 20, 10))
    physics.add(ball)
    app.on_fixed_update(lambda frame: physics.step(frame.dt))
    run_headless(app, frames=30, draw=False)
    assert ball.y > 100


def test_mistakes_are_explained() -> None:
    physics = pk.Physics()
    ball = pk.Circle(0, 0, 10)
    body = physics.add(ball)
    with pytest.raises(ValueError, match="already part"):
        physics.add(ball)
    with pytest.raises(TypeError, match=r"pk\.Circle"):
        physics.add("ball")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="with a size"):
        physics.add(pk.Circle(0, 0, 0))
    with pytest.raises(ValueError, match="bounce must be from 0 to 1"):
        body.bounce = 2
    with pytest.raises(ValueError, match="density must be more than 0"):
        body.density = 0
    with pytest.raises(KeyError, match="Add it first"):
        physics[pk.Circle(0, 0)]
    with pytest.raises(ValueError, match="tied to itself"):
        physics.rope(ball, ball)
    with pytest.raises(ValueError, match="negative"):
        physics.step(-1)

    @physics.on_hit
    def hit() -> None:
        physics.step(STEP)

    physics.add(pk.Circle(0, 5, 10))
    physics.step(STEP)  # hooks run after the step, so this is allowed
