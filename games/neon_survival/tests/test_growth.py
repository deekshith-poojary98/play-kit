"""Gems, upgrades, crowds, titans, crates, pausing, and the saved best score."""

from __future__ import annotations

import random

import pytest
from actors import PLAYER_MAX_HEALTH, TITAN_EMBERS, TITAN_VOLLEY
from crowd import spread_out
from game import DASH_SLASH_DAMAGE, MAX_GEMS, Slash, build, extra_health, pack_size, wave_roster
from storage import load_best, save_best
from upgrades import UPGRADES, Growth, Stats, gems_for_level
from world import VIEW_HEIGHT, VIEW_WIDTH

from play_kit.testing import key_down, key_up, mouse_down, mouse_move, run_headless


def playing():
    app, game = build()
    game.auto_spawn = False
    game.start_run()
    return app, game


def level_up(app, game) -> None:
    game.growth.collect(gems_for_level(game.growth.level))
    run_headless(app, frames=1)
    assert game.state == "upgrade"


def test_defeated_enemies_leave_gems_that_fly_to_the_player() -> None:
    app, game = playing()
    game._kill(game.spawn_enemy("charger", game.player.body.x + 80, game.player.body.y))
    assert [gem.value for gem in game.gems] == [2]
    run_headless(app, frames=15, draw=False)
    assert game.gems == []
    assert game.growth.gems == 2


def test_distant_gems_wait_and_a_magnet_reaches_further() -> None:
    app, game = playing()
    game.drop_gem(game.player.body.x + 140, game.player.body.y, 1)
    run_headless(app, frames=20, draw=False)
    assert len(game.gems) == 1
    game.player.stats.magnet = 1.6
    run_headless(app, frames=30, draw=False)
    assert game.gems == []


def test_too_many_gems_merge_without_losing_value() -> None:
    _app, game = playing()
    for _ in range(MAX_GEMS + 25):
        game.drop_gem(100, 100, 1)
    assert len(game.gems) == MAX_GEMS
    assert sum(gem.value for gem in game.gems) == MAX_GEMS + 25


def test_leveling_up_stops_the_fight_until_an_upgrade_is_picked() -> None:
    app, game = playing()
    enemy = game.spawn_enemy("chaser", game.player.body.x + 400, game.player.body.y)
    level_up(app, game)
    assert len({card.name for card in game.cards}) == 3
    where, elapsed = enemy.body.x, game.elapsed
    run_headless(app, frames=30, draw=False)
    assert enemy.body.x == where
    assert game.elapsed == elapsed
    name = game.cards[1].name
    run_headless(app, frames=2, events={0: [key_down("2")]})
    assert game.state == "playing"
    assert game.growth.taken == {name: 1}
    assert enemy.body.x < where


def test_an_upgrade_can_be_clicked_but_not_by_accident() -> None:
    app, game = playing()
    level_up(app, game)
    card = game.cards[0]
    click = {0: [mouse_move(card.x, card.y), mouse_down(card.x, card.y)]}
    run_headless(app, frames=3, events=click)
    assert game.state == "upgrade"  # too soon after the screen appeared
    run_headless(app, frames=30, draw=False)
    run_headless(app, frames=2, events=click)
    assert game.state == "playing"
    assert game.growth.taken == {card.name: 1}


@pytest.mark.parametrize("upgrade", UPGRADES, ids=lambda up: up.name)
def test_every_upgrade_changes_something(upgrade) -> None:
    stats = Stats()
    upgrade.apply(stats)
    assert stats != Stats()


def test_upgrades_stop_at_their_limit() -> None:
    growth, stats, rng = Growth(), Stats(), random.Random(1)
    for _ in range(sum(up.limit for up in UPGRADES)):
        growth.collect(gems_for_level(growth.level))
        growth.take(growth.level_up(rng)[0], stats)
    assert growth.taken == {up.name: up.limit for up in UPGRADES}
    growth.collect(gems_for_level(growth.level))
    assert growth.level_up(rng) == []


def test_big_heart_raises_and_heals_and_restart_forgets_it() -> None:
    _app, game = playing()
    game.player.health = 50
    game._take_upgrade(next(up for up in UPGRADES if up.name == "Big heart"))
    assert game.player.stats.max_health == PLAYER_MAX_HEALTH + 25
    assert game.player.health == 75
    game.start_run()
    assert game.player.stats == Stats()
    assert game.player.health == PLAYER_MAX_HEALTH
    assert game.growth.level == 1


def test_split_bolt_fires_a_fan() -> None:
    app, game = playing()
    game.player.stats.bolts = 3
    run_headless(app, frames=1, events={0: [mouse_move(VIEW_WIDTH, VIEW_HEIGHT / 2)]})
    run_headless(app, frames=1, events={0: [key_down("space")], 1: [key_up("space")]})
    slopes = sorted(shot.vy for shot in game.projectiles)
    assert len(slopes) == 3
    assert slopes[0] < -50 < slopes[1] < 50 < slopes[2]


def test_crowds_spread_out() -> None:
    _app, game = playing()
    crowd = [game.spawn_enemy("chaser", 900, 900) for _ in range(12)]
    for _ in range(480):
        spread_out(crowd, 1 / 60)
    closest = min(
        ((a.body.x - b.body.x) ** 2 + (a.body.y - b.body.y) ** 2) ** 0.5
        for i, a in enumerate(crowd)
        for b in crowd[i + 1 :]
    )
    assert closest > 28


def test_a_crowd_moves_a_titan_very_little() -> None:
    _app, game = playing()
    titan = game.spawn_enemy("titan", 900, 900)
    chaser = game.spawn_enemy("chaser", 940, 900)
    for _ in range(60):
        spread_out([titan, chaser], 1 / 60)
    assert abs(titan.body.x - 900) < 2
    assert chaser.body.x > 955


def test_later_waves_arrive_in_bigger_packs() -> None:
    assert [pack_size(wave) for wave in (1, 2, 3, 6, 9, 50)] == [1, 1, 2, 3, 4, 4]


def test_titans_lead_every_fifth_wave_and_grow_tougher() -> None:
    assert [wave_roster(w).count("titan") for w in (4, 5, 6, 10, 15, 40)] == [0, 1, 0, 2, 3, 3]
    assert wave_roster(5)[0] == "titan"
    assert extra_health("titan", 10) > extra_health("titan", 5)
    assert extra_health("chaser", 1) == 0
    assert extra_health("runner", 30) == 0


def test_titan_throws_embers_that_hurt_and_can_be_cut() -> None:
    app, game = playing()
    titan = game.spawn_enemy("titan", game.player.body.x + 300, game.player.body.y)
    run_headless(app, frames=int(TITAN_VOLLEY * 60) + 2, draw=False)
    assert len(game.embers) == TITAN_EMBERS
    ember = game.embers[0]
    ember.x, ember.y = game.player.body.x + 50, game.player.body.y
    game.slashes.append(Slash(1.0, 0.0, "#ffffff", 2.0, 50.0, 1))
    run_headless(app, frames=1)
    assert ember not in game.embers
    game.slashes.clear()
    ember = game.embers[0]
    ember.x, ember.y = game.player.body.x, game.player.body.y
    run_headless(app, frames=1)
    assert game.player.health == PLAYER_MAX_HEALTH - 10
    assert ember not in game.embers
    game._kill(titan)
    assert sum(gem.value for gem in game.gems) + game.growth.gems == 14


def test_slashes_and_dashes_break_crates_which_return_next_run() -> None:
    app, game = playing()
    crate = game.world.crates[0]
    game.player.body.position = (crate.x - 60, crate.y)
    game.slashes.append(Slash(1.0, 0.0, "#ffffff", 2.0, 50.0, 1))
    run_headless(app, frames=1)
    assert crate.broken
    assert not crate.look.core.visible
    assert game.gems
    other = next(c for c in game.world.crates if not c.broken and c.x > 300)
    game.player.body.position = (other.x - 30, other.y)
    run_headless(app, frames=4, events={0: [key_down("right"), key_down("shift")]})
    assert other.broken
    game.start_run()
    assert not crate.broken
    assert not other.broken


def test_pause_freezes_the_run() -> None:
    app, game = playing()
    run_headless(app, frames=2, events={0: [key_down("p")]})
    assert game.state == "paused"
    elapsed = game.elapsed
    run_headless(app, frames=20, draw=False)
    assert game.elapsed == elapsed
    run_headless(app, frames=2, events={0: [key_down("p")]})
    assert game.state == "playing"


def test_knockback_is_frame_rate_independent() -> None:
    travelled = []
    for frames, dt in ((30, 1 / 30), (120, 1 / 120)):
        app, game = playing()
        enemy = game.spawn_enemy("chaser", game.player.body.x + 500, game.player.body.y)
        enemy.knock_from(1.0, 0.0)
        run_headless(app, frames=frames, dt=dt, draw=False)
        travelled.append(enemy.body.x)
    assert travelled[0] == pytest.approx(travelled[1], abs=6)


def test_hud_fades_when_the_player_is_behind_it() -> None:
    _app, game = playing()
    game.hud.make_way(60, 60)
    assert game.hud.health.opacity < 0.5
    assert game.hud.score.opacity == 1.0
    game.hud.make_way(VIEW_WIDTH / 2, VIEW_HEIGHT / 2)
    assert game.hud.health.opacity == 1.0


def test_best_score_survives_between_sessions(tmp_path) -> None:
    file = tmp_path / "best.json"
    app, game = build(file)
    assert game.best == 0
    game.start_run()
    game.best = 420
    run_headless(app, frames=1)  # leaving the game saves it
    assert build(file)[1].best == 420
    save_best(file, 10)
    assert load_best(file) == 420


def test_a_damaged_or_missing_score_file_is_harmless(tmp_path) -> None:
    file = tmp_path / "best.json"
    for damage in ("", "{", "[]", '{"best": "x"}', '{"best": -5}'):
        file.write_text(damage)
        assert load_best(file) == 0
    save_best(tmp_path / "missing" / "best.json", 5)
    save_best(None, 5)
    assert load_best(None) == 0


def test_dash_slash_grows_with_the_blade() -> None:
    app, game = playing()
    game.player.stats.slash_damage = 3
    run_headless(app, frames=2, events={0: [key_down("right"), key_down("shift")]})
    assert game.slashes[0].damage == DASH_SLASH_DAMAGE + 2
