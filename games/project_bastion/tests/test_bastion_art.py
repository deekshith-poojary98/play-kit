"""Pictures: every enemy has its frames, and every map can be painted."""

import pytest
from art import pictures
from board_art import VIEW_HEIGHT, VIEW_WIDTH, paint_board
from data import ENEMIES, TOWERS
from maps import MAPS, load_map
from pixelspec import read


@pytest.mark.parametrize("name", ENEMIES)
def test_enemy_frames(name):
    frames, flash = read(name), read(name, "flash")
    assert list(frames) == list(flash) == ["walk0", "walk1", "walk2", "walk3"]
    assert frames["walk0"].pixels != frames["walk2"].pixels
    for frame, drawing in frames.items():
        assert flash[frame].pixels[3::4] == drawing.pixels[3::4]


def test_every_tower_has_its_pictures():
    names = pictures()
    for name in TOWERS:
        assert name in names
        assert (names[name].width, names[name].height) == (36, 36)
        assert f"icon_{name}" in names


@pytest.mark.parametrize("name", MAPS)
def test_boards_are_solid_and_repeatable(name):
    page = paint_board(load_map(name))
    assert (page.width, page.height) == (VIEW_WIDTH, VIEW_HEIGHT)
    assert set(page.data[3::4]) == {255}
    assert page.data == paint_board(load_map(name)).data
