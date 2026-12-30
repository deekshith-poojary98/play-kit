"""Whole battles that a bot plays: weak plans must fail, and a mixed defense must win."""

import pytest
from bot import play
from data import WAVES
from maps import MAPS


@pytest.mark.parametrize("name", MAPS)
def test_a_mixed_defense_wins(name):
    for seed in (1, 2):
        result = play("mix", name, seed=seed)
        assert result.won, result


@pytest.mark.parametrize("name", MAPS)
def test_doing_nothing_fails_soon(name):
    assert play("nothing", name).wave <= 3


@pytest.mark.parametrize("style", ["ballistas", "spikes", "mortars"])
@pytest.mark.parametrize("name", MAPS)
def test_one_kind_of_tower_is_not_enough(style, name):
    result = play(style, name)
    assert not result.won
    assert 3 <= result.wave < WAVES


def test_endless_waves_end_every_defense():
    result = play("mix", "Twin Gates", waves=80)
    assert WAVES < result.wave < 80
    assert result.most_enemies > 300
