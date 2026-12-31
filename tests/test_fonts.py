"""Font files, fonts from pictures, and text at different display densities."""

from __future__ import annotations

from pathlib import Path

import pytest

import play_kit as pk
from play_kit._pygame import pygame
from play_kit.testing import run_headless

FONT_FILE = Path(pygame.__file__).parent / "freesansbold.ttf"  # comes with pygame-ce
BACKENDS = ["cpu", pytest.param("gpu", marks=pytest.mark.gpu)]


def letters() -> pk.Image:
    """Three cells of 3x4 in one row: A is full, B has only its left column, C its top row."""
    full = [[1] * 3 for _ in range(4)]
    left = [[1, 0, 0] for _ in range(4)]
    top = [[1] * 3, [0] * 3, [0] * 3, [0] * 3]
    pixels = bytearray()
    for row in range(4):
        for cell in (full, left, top):
            for on in cell[row]:
                pixels += b"\xff\xff\xff\xff" if on else bytes(4)
    return pk.Image.from_bytes(pixels, 9, 4)


def inked(app: pk.Application, backend: str = "cpu", scale: float = 1.0) -> set[tuple[int, int]]:
    result = run_headless(app, frames=1, backend=backend, pixel_scale=scale)  # type: ignore[arg-type]
    black = pk.Color(0, 0, 0)
    return {
        (x, y)
        for x in range(result.width)
        for y in range(result.height)
        if result.pixel(x, y) != black
    }


@pytest.mark.parametrize("first", [None, 60])
def test_text_has_the_same_size_whatever_was_drawn_before(first: int | None) -> None:
    """Size 30 on a 2x display and size 60 on a 1x display share an atlas."""
    if first:
        assert pk.Text("ABC", size=first).width > 0
    app = pk.create_app(200, 60, background="black")
    label = app.add(pk.Text("ABC", 100, 30, size=30))
    before = label.width
    xs = [x for x, _ in inked(app, scale=2.0)]
    assert label.width == pytest.approx(before, abs=3)  # each letter is rounded to a pixel
    assert (max(xs) - min(xs)) / 2 == pytest.approx(before, abs=4)


# Font files ------------------------------------------------------------------------------


def test_a_font_file_draws_and_is_shared() -> None:
    font = pk.load_font(FONT_FILE)
    assert pk.load_font(str(FONT_FILE)) is font
    assert pk.load_font(FONT_FILE, smooth=False) is not font
    label = pk.Text("Hello", font=font, size=30)
    assert label.font is font
    assert label.width > pk.Text("Hello", size=30).width / 2
    label.font = None  # type: ignore[assignment]
    assert label.width == pk.Text("Hello", size=30).width
    assert pk.Text("Hello", font=str(FONT_FILE)).font is font


def test_font_files_can_draw_more_than_basic_latin() -> None:
    assert pk.Text("Café à Zürich", font=FONT_FILE).width > 0
    with pytest.raises(ValueError, match=r"freesansbold\.ttf.* has no letter '中'"):
        pk.Text("中", font=FONT_FILE)
    with pytest.raises(ValueError, match="load_font"):
        pk.Text("Café")
    label = pk.Text("é", font=FONT_FILE)
    with pytest.raises(ValueError, match="Basic Latin"):
        label.font = None  # type: ignore[assignment]
    assert label.font is pk.load_font(FONT_FILE)


def test_hard_edges_have_no_shades_between() -> None:
    app = pk.create_app(120, 40, background="black")
    app.add(pk.Text("Sg&8", 60, 20, size=30, font=pk.load_font(FONT_FILE, smooth=False)))
    result = run_headless(app, frames=1)
    colors = {result.pixels[i : i + 3] for i in range(0, len(result.pixels), 4)}
    assert colors == {b"\x00\x00\x00", b"\xff\xff\xff"}


def test_font_file_mistakes_are_explained(tmp_path: Path) -> None:
    (tmp_path / "pixel.ttf").write_bytes(b"not a font")
    with pytest.raises(FileNotFoundError, match=r"find font .*Did you mean 'pixel\.ttf'"):
        pk.load_font(tmp_path / "pixle.ttf")
    # pygame opens these two, and crashes later. The third is empty.
    (tmp_path / "cut.ttf").write_bytes(FONT_FILE.read_bytes()[:20000])
    (tmp_path / "empty.ttf").write_bytes(b"")
    for name in ("pixel.ttf", "cut.ttf", "empty.ttf"):
        with pytest.raises(pk.ResourceError, match="Could not load font"):
            pk.load_font(tmp_path / name)
    with pytest.raises(TypeError, match=r"font must be a pk\.Font"):
        pk.Text("A", font=12)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="load_font"):
        pk.Font()


# Fonts from pictures ----------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_picture_letters_land_on_exact_pixels(backend: str) -> None:
    font = pk.Font.from_image(letters(), "ABC", 3, 4)
    app = pk.create_app(40, 20, background="black")
    label = app.add(pk.Text("B AC", font=font, size=8, color="red"))  # twice the picture's size
    label.left, label.top = 2, 4
    expected = {(2 + x, 4 + y) for x in range(2) for y in range(8)}
    expected |= {(2 + 16 + x, 4 + y) for x in range(6) for y in range(8)}
    expected |= {(2 + 24 + x, 4 + y) for x in range(6) for y in range(2)}
    assert inked(app, backend) == expected


def test_picture_font_spacing_and_lines() -> None:
    tight = pk.Font.from_image(letters(), "ABC", 3, 4, spacing=-1)
    label = pk.Text("AB\nC", font=tight, size=4)
    assert (label.width, label.height) == (4, 6)


def test_picture_font_mistakes_are_explained() -> None:
    image = letters()
    font = pk.Font.from_image(image, "ABC", 3, 4)
    with pytest.raises(ValueError, match="has no letter 'a'"):
        pk.Text("a", font=font)
    with pytest.raises(ValueError, match="room for 3 letters of 3x4, but characters names 4"):
        pk.Font.from_image(image, "ABCD", 3, 4)
    with pytest.raises(ValueError, match="every letter once"):
        pk.Font.from_image(image, "AAB", 3, 4)
    with pytest.raises(ValueError, match="positive size"):
        pk.Font.from_image(image, "A", 0, 4)
    with pytest.raises(TypeError, match=r"image must be a pk\.Image"):
        pk.Font.from_image("letters.png", "A", 3, 4)  # type: ignore[arg-type]


# Anchors ----------------------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize(
    ("anchor", "left", "top"),
    [
        ("top_left", 20, 20), ("top", 17, 20), ("top_right", 14, 20),
        ("left", 20, 18), ("center", 17, 18), ("right", 14, 18),
        ("bottom_left", 20, 16), ("bottom", 17, 16), ("bottom_right", 14, 16),
    ],
)  # fmt: skip
def test_anchors_place_images(backend: str, anchor: str, left: int, top: int) -> None:
    app = pk.create_app(40, 40, background="black")
    image = pk.Image.from_bytes(b"\xff" * (6 * 4 * 4), 6, 4)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        drawn = canvas.image(image, 20, 20, anchor=anchor)
        assert (drawn.left, drawn.top) == (left, top)

    assert inked(app, backend) == {(left + x, top + y) for x in range(6) for y in range(4)}


def test_anchors_work_for_rectangles_and_text_too() -> None:
    app = pk.create_app(200, 100)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        bar = canvas.rectangle(10, 90, 60, 8, anchor="bottom_left")
        assert (bar.left, bar.bottom) == (10, 90)
        label = canvas.text("Score", 190, 10, anchor="top_right")
        assert (label.right, label.top) == pytest.approx((190, 10))
        with pytest.raises(ValueError, match="Did you mean 'top_left'"):
            canvas.image(letters(), 0, 0, anchor="topleft")

    run_headless(app, frames=1, pixel_scale=2.0)
