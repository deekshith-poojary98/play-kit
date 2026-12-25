"""Image and polygon records: layout, the run table, and 16 KiB polygon vertex batches."""

from __future__ import annotations

import gc
import math
import struct
import weakref

import pytest

import play_kit as pk
from play_kit.rendering.drawlist import (
    BATCH_VERTICES,
    KIND_IMAGE,
    KIND_POLYGON,
    MAX_POLYGON_SIZE,
    MAX_POLYGON_VERTICES,
    SHAPE_STRIDE,
    UNIFORM_BLOCK_BYTES,
    DrawList,
)
from play_kit.rendering.resources import ImageData

WHITE = pk.Color(255, 255, 255)
RED = pk.Color(255, 0, 0)


def records(draw_list: DrawList) -> list[list[float]]:
    data = list(draw_list.data)
    return [data[i : i + SHAPE_STRIDE] for i in range(0, len(data), SHAPE_STRIDE)]


def image(width: int = 4, height: int = 4) -> ImageData:
    return ImageData(bytes([255, 0, 0, 255]) * (width * height), width, height)


def ngon(n: int, radius: float = 10.0) -> list[float]:
    points: list[float] = []
    for i in range(n):
        angle = 2 * math.pi * i / n
        points += [radius * math.cos(angle), radius * math.sin(angle)]
    return points


def add_polygon(draw_list: DrawList, n: int, x: float = 50.0, y: float = 50.0) -> None:
    draw_list.add_polygon(x, y, ngon(n), 0.0, RED, None, 0.0, 1.0)


def add_image(draw_list: DrawList, data: ImageData, x: float = 20.0, **kw: object) -> None:
    args: dict[str, object] = {
        "y": 20.0, "half_width": 8.0, "half_height": 6.0, "rotation_degrees": 0.0,
        "source": (0.0, 0.0, 4.0, 4.0), "tint": WHITE, "opacity": 1.0, "smooth": True,
    }  # fmt: skip
    args.update(kw)
    draw_list.add_image(data, x, **args)  # type: ignore[arg-type]


# Images --------------------------------------------------------------------------------


def test_image_record_layout() -> None:
    dl = DrawList()
    data = image()
    dl.add_image(data, 10, 20, 8, 6, 90, (4.0, 0.0, 0.0, 4.0), pk.Color(255, 0, 0, 128), 0.5, False)
    (rec,) = records(dl)
    assert rec[:5] == [10, 20, 8, 6, KIND_IMAGE]
    assert rec[5] == pytest.approx(math.pi / 2)
    assert rec[6:8] == [0.0, 0.0]  # nearest texel
    assert rec[8:11] == [1, 0, 0]
    assert rec[11] == pytest.approx(128 / 255 * 0.5)
    assert rec[12:16] == [4, 0, 0, 4]  # a horizontally flipped source
    assert dl.images == [(0, data)]


def test_the_image_table_only_grows_when_the_image_changes() -> None:
    dl = DrawList()
    a, b = image(), image()
    add_image(dl, a)
    pk.Circle(1, 1)._emit(dl)
    add_image(dl, a)
    add_image(dl, b)
    add_image(dl, b)
    add_image(dl, a)
    assert dl.images == [(0, a), (3, b), (5, a)]


def test_invisible_and_empty_images_are_dropped() -> None:
    dl = DrawList(viewport=(100, 100))
    data = image()
    add_image(dl, data, opacity=0.0)
    add_image(dl, data, tint=pk.Color(255, 255, 255, 0))
    add_image(dl, data, half_width=0.0)
    add_image(dl, data, x=math.nan)
    add_image(dl, data, x=1e9)  # far off-screen
    add_image(dl, data, rotation_degrees=math.inf)
    assert dl.count == 0
    assert dl.images == []


def test_a_huge_image_keeps_only_its_visible_texels() -> None:
    dl = DrawList(viewport=(100, 100))
    data = image(100, 100)
    # 1e7 px wide, its left edge at x = 0: the visible 100 px are the first 0.001 texels.
    dl.add_image(data, 5e6, 50, 5e6, 50, 0, (0, 0, 100, 100), WHITE, 1.0, True)
    (rec,) = records(dl)
    left, top, right, bottom = rec[12:16]
    assert rec[0] - rec[2] == pytest.approx(0.0, abs=1e-3)  # the left edge stays put
    assert left == pytest.approx(0.0, abs=1e-6)
    assert 100 / 1e7 * 100 < right < 0.01  # the visible texels, plus the margin
    assert (top, bottom) == (0, 100)


def test_reset_lets_go_of_the_frames_images() -> None:
    dl = DrawList()
    data = image()
    ref = weakref.ref(data)
    add_image(dl, data)
    del data
    gc.collect()
    assert ref() is not None  # the frame in flight keeps it
    dl.reset(pk.Color(0, 0, 0))
    gc.collect()
    assert ref() is None
    assert dl.images == []


# Polygons ------------------------------------------------------------------------------


def test_polygon_record_layout_and_vertices() -> None:
    dl = DrawList()
    points = [-10.0, -5.0, 10.0, -5.0, 0.0, 5.0]
    dl.add_polygon(30, 40, points, 45, RED, pk.Color(0, 0, 255), 2.0, 1.0)
    (rec,) = records(dl)
    assert rec[:5] == [30, 40, 10, 5, KIND_POLYGON]
    assert rec[5] == pytest.approx(math.pi / 4)
    assert rec[6] == 2.0
    assert rec[7] == 0 + 3 * BATCH_VERTICES  # first vertex 0, three vertices
    assert dl.polygon_runs == [[0, 1, 0]]
    assert dl.vertex_batches == 1
    assert len(dl.vertex_data) == UNIFORM_BLOCK_BYTES
    assert dl.polygon_vertices(0, 0, 3) == tuple(points)
    assert struct.unpack_from("6f", dl.vertex_data) == tuple(points)


def test_polygons_start_on_a_vec4_and_odd_counts_are_padded() -> None:
    dl = DrawList()
    add_polygon(dl, 3)
    add_polygon(dl, 5)
    add_polygon(dl, 4)
    firsts = [int(rec[7]) % BATCH_VERTICES for rec in records(dl)]
    assert firsts == [0, 4, 10]


@pytest.mark.parametrize(
    ("polygons", "vertices", "batches"),
    [
        (32, 64, 1),  # exactly 2,048 vertices
        (33, 64, 2),
        (40, 64, 2),  # 2,560 vertices
        (97, 64, 4),
        (100, 63, 4),  # odd counts are padded to 64: 32 per batch
        (512, 3, 1),  # triangles take 4 slots: 512 per batch
        (513, 3, 2),
    ],
)
def test_batches_hold_2048_vertices_and_never_split_a_polygon(
    polygons: int, vertices: int, batches: int
) -> None:
    dl = DrawList()
    for _ in range(polygons):
        add_polygon(dl, vertices)
    padded = vertices + (vertices & 1)
    per_batch = BATCH_VERTICES // padded
    assert dl.vertex_batches == batches
    for index, rec in enumerate(records(dl)):
        ref = int(rec[7])
        first, count = ref % BATCH_VERTICES, ref // BATCH_VERTICES
        assert count == vertices
        assert first == (index % per_batch) * padded
        assert first + count <= BATCH_VERTICES
    # Consecutive polygons form one run per batch.
    expected = [
        [start, min(start + per_batch, polygons), start // per_batch]
        for start in range(0, polygons, per_batch)
    ]
    assert dl.polygon_runs == expected
    assert len(dl.vertex_data) == dl.vertex_batches * UNIFORM_BLOCK_BYTES


def test_other_records_break_polygon_runs() -> None:
    dl = DrawList()
    add_polygon(dl, 4)
    add_polygon(dl, 4)
    pk.Circle(1, 1)._emit(dl)
    add_polygon(dl, 4)
    add_image(dl, image())
    add_polygon(dl, 4)
    assert dl.polygon_runs == [[0, 2, 0], [3, 4, 0], [5, 6, 0]]


def test_polygon_vertices_survive_buffer_growth() -> None:
    dl = DrawList(capacity=1)
    for i in range(200):
        dl.add_polygon(50, 50, ngon(64, 5 + i % 7), 0.0, RED, None, 0.0, 1.0)
    for index, rec in enumerate(records(dl)):
        ref = int(rec[7])
        batch = next(b for start, end, b in dl.polygon_runs if start <= index < end)
        points = dl.polygon_vertices(batch, ref % BATCH_VERTICES, ref // BATCH_VERTICES)
        assert points == pytest.approx(ngon(64, 5 + index % 7), abs=1e-5)


def test_reset_empties_polygons() -> None:
    dl = DrawList()
    add_polygon(dl, 64)
    dl.reset(pk.Color(0, 0, 0))
    assert (dl.count, dl.vertex_batches, dl.polygon_runs, len(dl.vertex_data)) == (0, 0, [], 0)
    add_polygon(dl, 3)
    assert dl.polygon_runs == [[0, 1, 0]]


@pytest.mark.parametrize("n", [0, 1, 2, MAX_POLYGON_VERTICES + 1])
def test_vertex_counts_outside_3_to_64_are_refused(n: int) -> None:
    dl = DrawList()
    with pytest.raises(ValueError, match="3 to 64 vertices"):
        dl.add_polygon(0, 0, ngon(n) if n else [], 0.0, RED, None, 0.0, 1.0)
    with pytest.raises(ValueError, match="3 to 64 vertices"):
        dl.add_polygon(0, 0, [1.0, 2.0, 3.0, 4.0, 5.0], 0.0, RED, None, 0.0, 1.0)
    assert dl.count == 0


@pytest.mark.parametrize(
    "points",
    [
        [0.0, 0.0, 1.0, 0.0, math.nan, 1.0],
        [0.0, 0.0, math.inf, 0.0, 0.0, 1.0],
        [-MAX_POLYGON_SIZE / 2 - 1, 0.0, MAX_POLYGON_SIZE / 2, 0.0, 0.0, 5.0],
    ],
)
def test_non_finite_and_oversized_vertices_are_refused(points: list[float]) -> None:
    dl = DrawList()
    with pytest.raises(ValueError, match="finite and at most"):
        dl.add_polygon(0, 0, points, 0.0, RED, None, 0.0, 1.0)
    assert dl.count == 0 and dl.vertex_batches == 0


def test_the_largest_polygon_is_accepted() -> None:
    dl = DrawList(viewport=(100, 100))
    half = MAX_POLYGON_SIZE / 2
    dl.add_polygon(50, 50, [-half, -half, half, -half, 0.0, half], 0.0, RED, None, 0.0, 1.0)
    assert dl.count == 1


def test_invisible_far_and_degenerate_polygons_are_dropped() -> None:
    dl = DrawList(viewport=(100, 100))
    triangle = [-5.0, -5.0, 5.0, -5.0, 0.0, 5.0]
    dl.add_polygon(50, 50, triangle, 0.0, None, None, 0.0, 1.0)
    dl.add_polygon(50, 50, triangle, 0.0, RED, None, 0.0, 0.0)
    dl.add_polygon(1e12, 50, triangle, 0.0, RED, None, 0.0, 1.0)  # far off-screen
    dl.add_polygon(math.nan, 50, triangle, 0.0, RED, None, 0.0, 1.0)
    dl.add_polygon(50, 50, triangle, math.nan, RED, None, 0.0, 1.0)
    dl.add_polygon(50, 50, [-5.0, 0.0, 5.0, 0.0, 0.0, 0.0], 0.0, RED, None, 0.0, 1.0)
    assert dl.count == 0 and dl.vertex_batches == 0


def test_a_polygon_just_off_screen_reaching_in_is_kept() -> None:
    dl = DrawList(viewport=(100, 100))
    half = MAX_POLYGON_SIZE / 4
    dl.add_polygon(-half + 10, 50, [-half, -10, half, -10, half, 10], 0.0, RED, None, 0.0, 1.0)
    assert dl.count == 1
