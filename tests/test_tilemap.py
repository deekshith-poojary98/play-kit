"""Levels made of tiles."""

from __future__ import annotations

import random

import pytest

import play_kit as pk
from play_kit.testing import run_headless

ROWS = [
    "..........",
    ".P....==..",
    "..........",
    "###....###",
    "##########",
]
TILES: dict[str, object] = {"#": "red", "=": "blue", ".": None, "P": None}


def make_map(**options: object) -> pk.TileMap:
    options = {"tile_size": 10, "solid": "#", "platforms": "=", **options}
    return pk.TileMap(ROWS, TILES, **options)  # type: ignore[arg-type]


# Tiles --------------------------------------------------------------------------------------


def test_places_and_sizes() -> None:
    level = make_map()
    assert (level.columns, level.rows, level.width, level.height) == (10, 5, 100, 50)
    assert (level.left, level.top) == (0, 0)
    assert level.find("P") == [(15, 15)]
    assert level[1, 1] == "P" and level[-1, 0] == level[0, 99] == " "
    assert level.place_at(99, 49) == (9, 4) and level.place_at(-1, -1) == (-1, -1)
    assert level.contains(5, 35) and not level.contains(5, 5) and not level.contains(65, 15)
    assert level.is_solid(0, 3) and not level.is_solid(6, 1)


def test_places_in_a_map_that_moved_and_turned() -> None:
    level = make_map(x=300, y=200, rotation=30)
    for column in range(10):
        for row in range(5):
            assert level.place_at(*level.center_of(column, row)) == (column, row)


def test_tiles_can_change() -> None:
    level = make_map()
    level[0, 0] = "#"
    assert level.is_solid(0, 0) and level.lines()[0] == "#........."
    assert make_map().lines() == ROWS
    with pytest.raises(IndexError, match="outside"):
        level[10, 0] = "#"
    with pytest.raises(ValueError, match="'x'"):
        level[0, 0] = "x"
    level.set_tile("x", "green")
    level[0, 0] = "x"
    with pytest.raises(TypeError, match="column and row"):
        level[3]  # type: ignore[index]
    with pytest.raises(TypeError, match="whole numbers"):
        level[1.0, 2]  # type: ignore[index]


def test_rows_may_be_shorter_and_keys_anything() -> None:
    level = pk.TileMap([[1, 2], [1]], {1: "red", 2: None}, tile_size=(10, 20), solid=[1])
    assert level[1, 1] == " " and (level.width, level.height) == (20, 40)
    with pytest.raises(ValueError, match="single letters"):
        level.lines()


def test_wrong_maps() -> None:
    with pytest.raises(ValueError, match=r"'#'.*does not say"):
        pk.TileMap(["#"], {})
    with pytest.raises(ValueError, match="at least one tile"):
        pk.TileMap([], {})
    with pytest.raises(ValueError, match="tile_size"):
        pk.TileMap(["#"], {"#": "red"}, tile_size=0)
    with pytest.raises(ValueError, match="Tile '#' must be an image"):
        pk.TileMap(["#"], {"#": "rouge"})
    with pytest.raises(ValueError, match="'x'"):
        pk.TileMap(["#"], {"#": "red"}, solid="x")


# Drawing ------------------------------------------------------------------------------------


def test_every_tile_is_drawn_in_its_place(backend: pk.BackendPreference) -> None:
    app = pk.create_app(100, 50, background="black")
    app.add(make_map())
    result = run_headless(app, frames=1, backend=backend)
    names = {"#": "red", "=": "blue"}
    for row, line in enumerate(ROWS):
        for column, key in enumerate(line):
            color = pk.Color.parse(names.get(key, "black"))
            for x, y in ((1, 1), (8, 8)):
                assert result.pixel(column * 10 + x, row * 10 + y) == color, (column, row)


def test_only_what_shows_is_drawn() -> None:
    app = pk.create_app(100, 100)
    level = app.add(pk.TileMap(["#" * 500] * 500, {"#": "red"}, tile_size=10))
    counts = []
    app.on_draw(lambda canvas: counts.append(app._draw_list.count))
    run_headless(app, frames=1)
    app.camera.position = (2500, 2500)
    level.rotation = 45
    run_headless(app, frames=1)
    assert counts[0] in range(100, 122) and counts[1] < 300
    app.camera.position = (9000, 9000)
    run_headless(app, frames=1)
    assert counts[2] == 0


def test_no_gaps_between_tiles(backend: pk.BackendPreference) -> None:
    """At every zoom, scroll, and pixel scale, a filled map is one even surface."""
    pick = random.Random(4)
    white = pk.Image.from_bytes(b"\xff" * 64, 4, 4)
    for look in ("white", white):
        for _ in range(12):
            app = pk.create_app(60, 60, background="black")
            app.add(pk.TileMap(["#" * 40] * 40, {"#": look}, tile_size=pick.uniform(3, 20)))
            app.camera.zoom = pick.uniform(0.9, 3)
            app.camera.position = (pick.uniform(50, 60), pick.uniform(50, 60))
            scale = pick.choice([1, 1.25, 1.5, 2])
            result = run_headless(app, frames=1, backend=backend, pixel_scale=scale)
            assert result.pixels == b"\xff" * len(result.pixels), (look, app.camera.zoom, scale)


def test_animated_tiles() -> None:
    red, blue = (
        pk.Image.from_bytes(bytes(c) * 4, 2, 2) for c in ((255, 0, 0, 255), (0, 0, 255, 255))
    )
    app = pk.create_app(20, 20)
    app.add(pk.TileMap(["~"], {"~": pk.Animation([red, blue], fps=10)}, tile_size=20))
    colors = [run_headless(app, frames=n, dt=0.1).pixel(10, 10).r for n in (1, 1, 1)]
    assert colors == [0, 255, 0]


# Moving -------------------------------------------------------------------------------------


def test_floors_walls_and_ceilings_stop() -> None:
    level = make_map()
    box = pk.Rectangle(15, 15, 8, 8)
    hit = level.move_object(box, 0, 1000)
    assert hit.bottom and hit and not (hit.top or hit.left or hit.right)
    assert box.bottom == 30
    assert not level.move_object(box, 0, -5)
    box.position = (45, 35)
    assert level.move_object(box, -1000, 0).left and box.left == 30
    assert level.move_object(box, 1000, 0).right and box.right == 70
    assert level.move_object(box, 0, 0) == pk.Blocked()


def test_sliding_along_the_floor_is_not_stopped() -> None:
    level = make_map()
    box = pk.Rectangle(5, 25.0, 10, 10)
    for _ in range(100):
        hit = level.move_object(box, 0.2, 3)
        assert hit.bottom and not hit.right and box.bottom == 30


def test_platforms_only_stop_what_falls_on_them() -> None:
    level = make_map()
    box = pk.Rectangle(65, 25, 8, 8)
    assert not level.move_object(box, 0, -10)  # up through it
    assert not level.move_object(box, 0, 1)  # still inside
    box.bottom = 10
    assert level.move_object(box, 0, 50).bottom and box.bottom == 10
    box.position = (45, 15)
    assert not level.move_object(box, 30, 0)


def test_the_world_ends_at_the_edge_of_the_map() -> None:
    level = make_map()
    box = pk.Rectangle(-50, -50, 8, 8)
    assert not level.move_object(box, 300, 0)  # above it
    assert not level.move_object(box, 0, 500)  # beside it


def test_an_object_above_the_map_does_not_hit_its_first_row() -> None:
    level = pk.TileMap(["#####"], {"#": "red"}, tile_size=10, solid="#")
    box = pk.Rectangle(-20, -30, 8, 8)
    assert not level.move_object(box, 100, 0)
    box.position = (-20, 40)
    assert not level.move_object(box, 100, 0)


def test_moving_never_ends_inside_a_wall() -> None:
    """Random maps, sizes, and speeds, compared with testing every tile."""
    pick = random.Random(7)
    for _ in range(150):
        rows = ["".join(pick.choice("...#") for _ in range(12)) for _ in range(9)]
        size = pick.choice([8, 16.5, 32])
        level = pk.TileMap(
            rows, {"#": "red", ".": None}, tile_size=size, solid="#",
            x=pick.uniform(-99, 99), y=pick.uniform(-99, 99),
        )  # fmt: skip
        free = [
            level.center_of(c, r) for c in range(12) for r in range(9) if not level.is_solid(c, r)
        ]
        box = pk.Rectangle(*pick.choice(free), size * pick.uniform(0.1, 0.99), size * 0.9)
        for _ in range(60):
            start = box.position
            dx, dy = pick.gauss(0, size * 2), pick.gauss(0, size * 2)
            hit = level.move_object(box, dx, dy)
            assert not box.overlaps(level)
            moved = (box.x - start[0], box.y - start[1])
            if not (hit.left or hit.right):
                assert moved[0] == pytest.approx(dx)
            if not (hit.top or hit.bottom):
                assert moved[1] == pytest.approx(dy)
            assert abs(moved[0]) <= abs(dx) + 1e-9 and abs(moved[1]) <= abs(dy) + 1e-9


def test_turned_maps_say_that_they_can_not() -> None:
    with pytest.raises(ValueError, match="turned"):
        make_map(rotation=10).move_object(pk.Circle(0, 0, 3), 1, 1)


# Overlaps and physics -----------------------------------------------------------------------


@pytest.mark.parametrize("rotation", [0, 33])
def test_overlaps_are_those_with_solid_tiles(rotation: float) -> None:
    pick = random.Random(rotation)
    rows = ["".join(pick.choice("..#") for _ in range(20)) for _ in range(20)]
    level = pk.TileMap(rows, {"#": "red", ".": None}, tile_size=10, solid="#", rotation=rotation)
    group = pk.Group(level, x=13, y=-20, rotation=17, scale=1.5)
    tiles = pk.Group(
        *(pk.Rectangle(*level.center_of(c, r), 10, 10, rotation=rotation)
          for c in range(20) for r in range(20) if level.is_solid(c, r)),
        x=13, y=-20, rotation=17, scale=1.5,
    )  # fmt: skip
    seen = set()
    for _ in range(400):
        ball = pk.Circle(pick.uniform(-100, 300), pick.uniform(-100, 300), pick.uniform(1, 9))
        assert ball.overlaps(group) == ball.overlaps(tiles)
        seen.add(ball.overlaps(group))
    assert seen == {True, False}


def test_physics_rests_on_tiles_and_notices_changes() -> None:
    level = make_map()
    ball, box = pk.Circle(15, 10, 4), pk.Rectangle(85, 10, 8, 8)
    physics = pk.Physics()
    physics.add(level, fixed=True)
    physics.add(ball)
    physics.add(box)
    for _ in range(240):
        physics.step(1 / 60)
    assert ball.y == pytest.approx(26, abs=0.5) and box.y == pytest.approx(26, abs=0.5)
    assert physics[ball].sleeping and physics[ball].on_ground
    level[8, 3] = level[7, 3] = level[9, 3] = "."
    for _ in range(240):
        physics.step(1 / 60)
    assert box.y == pytest.approx(36, abs=0.5) and ball.y == pytest.approx(26, abs=0.5)
    for column in range(10):
        for row in (3, 4):
            level[column, row] = "."
    for _ in range(60):
        physics.step(1 / 60)
    assert ball.y > 100 and box.y > 100


def test_a_ball_rolls_over_a_floor_of_tiles_without_tripping() -> None:
    rows = [" " * 60, "#" + " " * 59, "#" * 60, "## " * 20]
    level = pk.TileMap(rows, {"#": "red"}, tile_size=16, solid="#")
    physics = pk.Physics()
    physics.add(level, fixed=True)
    ball = pk.Circle(40, 23.9, 8)
    physics.add(ball).velocity = (300, 0)
    heights = []
    for _ in range(120):
        physics.step(1 / 60)
        heights.append(ball.y)
    assert ball.x > 400 and max(heights) - min(heights) < 1


def test_a_big_level_stays_fast() -> None:
    """Thousands of solid pieces must not cost more than those that are near."""
    pick = random.Random(1)
    rows = ["".join(pick.choice(".#") for _ in range(100)) for _ in range(100)]
    level = pk.TileMap(rows, {"#": "red", ".": None}, tile_size=20, solid="#")
    ball = pk.Circle(1000, 1000, 15)
    compared = 0
    for _ in range(50):
        compared += len(level._parts_near(ball.x, ball.y, 15))
    assert len(level._parts()) > 2000 and compared / 50 < 15
