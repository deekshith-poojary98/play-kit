"""The characters' drawings, and the poses that the view asks for."""

from __future__ import annotations

import json

import pytest
from art import EFFECT_FRAMES, pictures
from levels import LEVELS, load_level
from pixelspec import read
from sim import Inputs, Sim
from solver import MOVES, ROUTES
from view import View

import play_kit as pk


@pytest.mark.parametrize("name", ["plum", "walker"])
def test_the_flash_has_the_same_shape_as_the_normal_drawing(name: str) -> None:
    normal, flash = read(name, "normal"), read(name, "flash")
    assert normal.keys() == flash.keys()
    for frame, drawing in normal.items():
        assert drawing.pixels[3::4] == flash[frame].pixels[3::4]
        assert sum(flash[frame].pixels) > sum(drawing.pixels)


def test_effects_have_every_frame() -> None:
    names = pictures().keys()
    for kind, count in EFFECT_FRAMES.items():
        assert {f"{kind}{i}" for i in range(count)} <= names


@pytest.mark.parametrize("number", range(len(LEVELS)))
def test_every_pose_on_the_way_through_a_level_is_drawn(number: int) -> None:
    names, seen = pictures().keys(), set()
    sim = Sim(load_level(number))
    view = View(sim, pk.create_app().camera)
    for move in json.loads(ROUTES.read_text(encoding="utf-8"))[number]:
        left, right, jump = MOVES[move]
        for step in range(8):
            sim.update(Inputs(left, right, jump, jump and step == 0, True))
            view.update()
            seen.add(view._pose())
    assert {f"run{i}" for i in range(8)} | {"jump", "apex", "fall"} <= seen
    for pose in seen | {"land", "hurt", "blink", "stand", "breathe", "sway"}:
        assert {f"fox_{pose}", f"fox_{pose}_cast"} <= names
