"""Finding objects that overlap."""

from __future__ import annotations

import math
import random

import pytest

import play_kit as pk


def disk(size: int = 40) -> pk.Image:
    """A white disk with transparent corners."""
    middle = (size - 1) / 2
    pixels = b"".join(
        b"\xff\xff\xff\xff" if math.hypot(x - middle, y - middle) <= size / 2 else bytes(4)
        for y in range(size)
        for x in range(size)
    )
    return pk.Image.from_bytes(pixels, size, size)


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (pk.Circle(0, 0, 10), pk.Circle(19, 0, 10), True),
        (pk.Circle(0, 0, 10), pk.Circle(15, 15, 10), False),
        (pk.Rectangle(0, 0, 20, 20), pk.Rectangle(19, 19, 20, 20), True),
        (pk.Rectangle(0, 0, 20, 20), pk.Rectangle(20, 0, 20, 20), False),  # side by side
        (pk.Circle(0, -10, 10), pk.Rectangle(0, 20, 99, 40), False),  # standing on the floor
        (pk.Rectangle(0, 0, 20, 20), pk.Rectangle(22, 0, 20, 20, rotation=45), True),
        (pk.Rectangle(0, 0, 20, 20), pk.Rectangle(22, 22, 20, 20, rotation=45), False),
        (pk.Circle(16, 16, 8), pk.Rectangle(0, 0, 20, 20), False),  # near the corner only
        (pk.Circle(15, 15, 8), pk.Rectangle(0, 0, 20, 20), True),
        (pk.Circle(0, 0, 100), pk.Rectangle(5, 5, 4, 4), True),  # one inside the other
        (pk.Rectangle(0, 0, 200, 200), pk.Circle(5, 5, 4), True),
        (pk.Line(0, 0, 100, 100, thickness=2), pk.Circle(60, 50, 10), True),
        (pk.Line(0, 0, 100, 100, thickness=2), pk.Circle(80, 40, 10), False),
        (pk.Rectangle(0, 0, 40, 40, corner_radius=20), pk.Circle(20, 20, 6), False),
        (pk.Rectangle(0, 0, 40, 40), pk.Circle(20, 20, 6), True),
        (pk.Ellipse(0, 0, 100, 20), pk.Circle(45, 8, 3), False),
        (pk.Ellipse(0, 0, 100, 20), pk.Circle(45, 0, 3), True),
        (pk.Arc(0, 0, 50, 0, 90, thickness=5), pk.Circle(20, 20, 10), False),
        (pk.Arc(0, 0, 50, 0, 90, thickness=None), pk.Circle(20, 20, 10), True),
        (pk.Arc(0, 0, 50, 0, 90, thickness=5), pk.Circle(-47, 0, 4), False),
        (pk.Curve([(0, 0), (50, 80), (100, 0)], thickness=4), pk.Circle(50, 80, 3), True),
        (pk.Curve([(0, 0), (50, 80), (100, 0)], thickness=4), pk.Circle(50, 20, 10), False),
        (pk.ClickArea(0, 0, 10, 10), pk.Circle(5, 5, 1), True),
        (pk.Circle(0, 0, 0), pk.Rectangle(0, 0, 20, 20), False),
        (pk.Rectangle(0, 0, 0, 20), pk.Rectangle(0, 0, 20, 20), False),
    ],
)
def test_shapes_overlap_as_they_look(first: pk.Visual, second: pk.Visual, expected: bool) -> None:
    assert first.overlaps(second) is expected
    assert second.overlaps(first) is expected


def test_a_hollow_polygon_is_hollow() -> None:
    u_shape = pk.Polygon([(0, 0), (10, 0), (10, 40), (40, 40), (40, 0), (50, 0), (50, 50), (0, 50)])
    ball = pk.Circle(25, 20, 10)
    assert not u_shape.overlaps(ball)
    ball.y = 32
    assert u_shape.overlaps(ball)
    ball.position = (25, 20)
    u_shape.rotation = 90
    assert not u_shape.overlaps(ball)
    ball.y = 5
    assert u_shape.overlaps(ball)


def test_random_polygons_agree_with_points_inside_both() -> None:
    """Compare with a grid of points: slow, but obviously right."""
    chance = random.Random(4)
    for _ in range(60):
        shapes = []
        for _ in range(2):
            n = chance.randint(3, 9)
            x, y = chance.uniform(0, 60), chance.uniform(0, 60)
            shapes.append(
                pk.Polygon(
                    [
                        (
                            x + math.cos(i / n * math.tau) * (r := chance.uniform(5, 30)),
                            y + math.sin(i / n * math.tau) * r,
                        )
                        for i in range(n)
                    ]
                )
            )
        a, b = shapes
        shared = sum(
            a.contains(x + 0.5, y + 0.5) and b.contains(x + 0.5, y + 0.5)
            for x in range(-30, 90)
            for y in range(-30, 90)
        )
        if shared:
            assert a.overlaps(b)
        elif a.overlaps(b):  # a sliver between the points of the grid
            assert min(a.right, b.right) > max(a.left, b.left)
            a.move(1.5 * (1 if a.x > b.x else -1), 1.5 * (1 if a.y > b.y else -1))
            assert not a.overlaps(b)


def test_pixels_ignore_transparent_corners() -> None:
    image = disk()
    a, b = pk.Sprite(image, 0, 0), pk.Sprite(image, 32, 32)
    assert a.overlaps(b) and not a.overlaps(b, pixels=True)
    b.position = (26, 26)
    assert a.overlaps(b, pixels=True)
    corner = pk.Rectangle(20, 20, 8, 8)
    assert a.overlaps(corner) and not a.overlaps(corner, pixels=True)
    assert not corner.overlaps(a, pixels=True)
    corner.position = (12, 12)
    assert corner.overlaps(a, pixels=True)


def test_pixels_follow_size_flips_rotation_and_updates() -> None:
    left_half = pk.Image.from_bytes((b"\xff" * 4 * 5 + bytes(4 * 5)) * 10, 10, 10)
    sprite = pk.Sprite(left_half, 0, 0, scale=4)
    right, bottom = pk.Rectangle(12, 0, 6, 6), pk.Rectangle(0, 12, 6, 6)
    top = pk.Rectangle(0, -12, 6, 6)
    assert not sprite.overlaps(right, pixels=True)
    sprite.flip_x = True
    assert sprite.overlaps(right, pixels=True)
    sprite.flip_x, sprite.rotation = False, 90  # its left side is up now
    assert sprite.overlaps(top, pixels=True) and not sprite.overlaps(bottom, pixels=True)
    left_half.update(b"\xff" * 400)
    assert sprite.overlaps(bottom, pixels=True)


def test_a_region_uses_its_own_pixels() -> None:
    sheet = pk.Image.from_bytes((bytes(4 * 8) + b"\xff" * 4 * 8) * 8, 16, 8)
    dot = pk.Circle(0, 0, 2)
    assert not pk.Sprite(sheet.region(0, 0, 8, 8)).overlaps(dot, pixels=True)
    assert pk.Sprite(sheet.region(8, 0, 8, 8)).overlaps(dot, pixels=True)


def test_groups_count_where_they_show_their_objects() -> None:
    wheel = pk.Circle(20, 0, 5)
    car = pk.Group(wheel, pk.Rectangle(0, 0, 10, 10), x=100, y=100, scale=2, rotation=90)
    assert car.overlaps(pk.Circle(100, 140, 3))
    assert not car.overlaps(pk.Circle(140, 100, 3))
    wheel.visible = False
    assert not car.overlaps(pk.Circle(100, 140, 3))
    outer = pk.Group(car, x=50)
    assert outer.overlaps(pk.Circle(150, 100, 3)) and not outer.overlaps(pk.Circle(100, 100, 3))


def test_overlapping_picks_from_a_collection() -> None:
    player = pk.Circle(100, 100, 10)
    near, far, hidden = pk.Circle(5, 0, 5), pk.Circle(80, 0, 5), pk.Circle(0, 0, 5, visible=False)
    group = pk.Group(far, near, hidden, x=100, y=100)
    assert player.overlapping(group) == [near]
    placed = [pk.Circle(100, 100, 2), pk.Circle(0, 0, 2), player]
    assert player.overlapping(placed) == placed[:1]
    assert player.overlapping(pk.Scene(*placed)) == placed[:1]


def test_find_overlaps_matches_testing_everything() -> None:
    chance = random.Random(1)

    def crowd(n: int) -> list[pk.Visual]:
        return [
            pk.Circle(chance.uniform(0, 400), chance.uniform(0, 400), chance.uniform(2, 20))
            if i % 2
            else pk.Rectangle(
                chance.uniform(0, 400), chance.uniform(0, 400), 30, 12, rotation=i * 7
            )
            for i in range(n)
        ]

    a, b = crowd(60), crowd(80)
    assert pk.find_overlaps(a, b) == [(x, y) for x in a for y in b if x.overlaps(y)]
    within = [(x, y) for i, x in enumerate(a) for y in a[i + 1 :] if x.overlaps(y)]
    assert pk.find_overlaps(a) == within and within
    group = pk.Group(*b, x=10, y=-5)
    for obj in b:
        obj.move(-10, 5)
    in_group = pk.find_overlaps(a, group)
    for obj in b:
        obj.move(10, -5)
    assert in_group == pk.find_overlaps(a, b)


def test_an_object_never_overlaps_itself_in_a_search() -> None:
    a, b = pk.Circle(0, 0, 5), pk.Circle(1, 0, 5)
    assert pk.find_overlaps([a, b], [a, b]) == [(a, b), (b, a)]
    assert pk.find_overlaps([]) == [] and pk.find_overlaps([], [a]) == []


def test_wrong_arguments_are_explained() -> None:
    ball = pk.Circle(0, 0)
    with pytest.raises(TypeError, match="between Play-Kit objects"):
        ball.overlaps((1, 2))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="Expected a group"):
        ball.overlapping(ball)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="between Play-Kit objects"):
        pk.find_overlaps([ball, 3])  # type: ignore[list-item]
    with pytest.raises(TypeError, match="pixels must be True or False"):
        ball.overlaps(ball, pixels=1)  # type: ignore[arg-type]


def test_the_empty_parts_of_a_star_do_not_overlap() -> None:
    corners = [
        (100 + 80 * math.sin(2 * math.pi * k * 2 / 5), 100 - 80 * math.cos(2 * math.pi * k * 2 / 5))
        for k in range(5)
    ]
    star = pk.Polygon(corners)
    assert not star.contains(100, 100)
    assert not star.overlaps(pk.Circle(100, 100, 10))
    assert star.overlaps(pk.Circle(100, 50, 5))
    assert star.overlaps(pk.Circle(100, 100, 40))
