"""The sounds, judged by their numbers: nobody can listen to a test."""

from __future__ import annotations

import math

import pytest
from game import build
from sim import Event
from sounds import RATE, RECIPES, Ears, name_of, sounds

import play_kit as pk
from play_kit.testing import key_down, run_headless


@pytest.mark.parametrize("name", RECIPES)
def test_every_sound_is_audible_and_clean(name: str) -> None:
    samples = RECIPES[name]()
    assert 0.02 < len(samples) / RATE < 2
    assert 0.25 < max(map(abs, samples)) < 1  # never cut off
    assert max(abs(samples[0]), abs(samples[-1])) < 0.05  # no click at either end
    assert abs(sum(samples) / len(samples)) < 0.05


def test_shooting_is_heard() -> None:
    app, game = build()
    game.begin(0)
    result = run_headless(app, frames=5, events={0: [key_down("space")]})
    assert result.sounds[0] is sounds()["pistol"]


def test_n_turns_the_sound_off_and_on() -> None:
    app, game = build()
    for silent in (True, False):
        run_headless(app, frames=1, events={0: [key_down("n")]})
        assert game.ears.deaf is silent


def test_where_sounds_come_from() -> None:
    app, game = build()
    p = game.sim.player
    p.x, p.y, p.angle = 5, 5, 0.0  # facing the right side of the map; y grows to the right hand
    ears = Ears(app)
    near, right = ears._place(game.sim, Event("blast", 5, 7))
    far, left = ears._place(game.sim, Event("blast", 5, -5))
    assert near > far > 0 and right > 0.5 and left < -0.5
    assert ears._place(game.sim, Event("blast", 9, 5))[1] == pytest.approx(0)
    assert ears._place(game.sim, Event("dead")) == (1, 0)
    assert math.isclose(ears._place(game.sim, Event("take", 9, 9))[0], 1)


def test_many_hits_at_once_are_one_sound() -> None:
    app, game = build()
    p = game.sim.player
    game.sim.events = [Event("blood", p.x + i, p.y) for i in range(1, 9)]
    app.on_start(lambda: game.ears.hear(game.sim))
    game.state = "paused"
    assert run_headless(app, frames=1).sounds == (sounds()["blood"],)


def test_names() -> None:
    assert name_of(Event("take", name="gun_cannon")) == "prize"
    assert name_of(Event("take", name="shells")) == "take"
    assert name_of(Event("say", name="hello")) == ""
    assert isinstance(sounds()["door"], pk.Sound)
