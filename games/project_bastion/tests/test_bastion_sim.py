"""The rules: building, routes, targeting, damage, waves, and money."""

import math

import pytest
from data import ENEMIES, START_LIVES, TOWERS, WAVES, make_wave
from maps import CELL, load_map, middle
from sim import STEP, Bolt, Sim


def battle(name="Sunken Court", gold=99999):
    sim = Sim(load_map(name))
    sim.gold = gold
    sim.rest = 1e9  # no waves, unless a test wants them
    return sim


def spawn(sim, name, cell, health=None):
    enemy = sim._spawn(name, cell, 1.0)
    if health:
        enemy.health = enemy.max_health = health
    return enemy


def run(sim, seconds):
    for _ in range(round(seconds / STEP)):
        sim.update()


# Building


def test_building_costs_gold_and_selling_returns_a_share():
    sim = battle(gold=100)
    tower = sim.build("ballista", (6, 4))
    assert sim.gold == 50
    sim.sell(tower)
    assert sim.gold == 50 + 37
    assert not sim.towers


@pytest.mark.parametrize(
    ("name", "cell", "reason"),
    [
        ("ballista", (3, 1), "Cannot build here"),  # water
        ("ballista", (0, 0), "Cannot build here"),  # the core
        ("spikes", (3, 0), "Cannot build here"),  # a floor trap on a wall
        ("ballista", (15, 4), "Too close to a gate"),
        ("ballista", (3, 0), ""),  # walls carry towers
        ("ballista", (6, 4), ""),
    ],
)
def test_where_towers_can_stand(name, cell, reason):
    assert battle().why_not(name, cell) == reason


def test_the_way_can_never_be_closed():
    sim = battle()
    built = 0
    for c in range(17):
        for r in range(9):
            built += sim.build("barricade", (c, r)) is not None
    assert built > 30
    assert sim.direct.reaches([cell for gate in sim.board.gates for cell in gate])
    enemy = spawn(sim, "scout", sim.board.gates[0][0])
    run(sim, 60)
    assert not enemy.alive
    assert sim.lives == START_LIVES - 1


def test_a_walking_enemy_can_not_be_walled_in():
    sim = battle()
    for cell in ((4, 5), (5, 5), (6, 5), (4, 7)):
        sim.build("barricade", cell)
    enemy = spawn(sim, "raider", (5, 6))
    assert sim.why_not("barricade", enemy.cell) == "Enemies in the way"


def test_a_new_tower_changes_the_route():
    sim = battle()
    gate = sim.board.gates[0][0]
    before = sim.direct.distance[gate]
    way = [gate]
    while way[-1] in sim.direct.next_cell:
        way.append(sim.direct.next_cell[way[-1]])
    blocked = next(cell for cell in way[4:] if not sim.why_not("barricade", cell))
    sim.build("barricade", blocked)
    assert sim.direct.distance[gate] >= before
    assert blocked not in sim.direct.next_cell


def test_floor_traps_leave_the_way_open():
    sim = battle()
    before = dict(sim.direct.next_cell)
    sim.build("spikes", (8, 2))
    assert sim.direct.next_cell == before


def test_careful_enemies_avoid_towers_and_others_do_not():
    sim = battle("Twin Gates")
    for cell in ((6, 1), (7, 1), (8, 1)):
        tower = sim.build("beam", cell)
        assert tower
        sim.upgrade(tower)
        sim.upgrade(tower)
    assert sim.direct.next_cell != sim.careful.next_cell


# Towers


@pytest.mark.parametrize("name", [n for n in TOWERS if n not in {"barricade", "frost", "spikes"}])
def test_every_weapon_hurts_what_stands_near(name):
    sim = battle()
    sim.build(name, (6, 4))
    enemy = spawn(sim, "brute", (6, 2), health=5000)
    enemy.speed = 0.0
    run(sim, 6)
    assert enemy.health < 5000


def test_spikes_hurt_only_walkers_on_them():
    sim = battle()
    trap = sim.build("spikes", (6, 4))
    walker, flyer = spawn(sim, "brute", (6, 4), 500), spawn(sim, "bat", (6, 4), 500)
    other = spawn(sim, "brute", (4, 4), 500)
    for enemy in (walker, flyer, other):
        enemy.speed = 0.0
    run(sim, 0.5)
    assert walker.health == 500 - (trap.stats.damage - walker.armor)
    assert flyer.health == other.health == 500


def test_frost_slows_and_wears_off():
    sim = battle()
    sim.build("frost", (6, 3))
    enemy = spawn(sim, "brute", (6, 4), 500)
    run(sim, 0.1)
    assert enemy.chill == pytest.approx(TOWERS["frost"].stats.slow)
    enemy.x += 400
    run(sim, 0.1)
    assert enemy.chill == 0.0


def test_mortars_ignore_flyers_and_what_is_too_close():
    sim = battle()
    tower = sim.build("mortar", (6, 3))
    spawn(sim, "bat", (9, 3))
    spawn(sim, "brute", (6, 4)).speed = 0.0
    sim._sort_crowd()
    assert sim.choose_target(tower) is None
    far = spawn(sim, "brute", (9, 4))
    sim._sort_crowd()
    assert sim.choose_target(tower) is far


def test_targeting_modes():
    sim = battle()
    tower = sim.build("mortar", (6, 3))
    tower.name = "ballista"  # no blind spot, but a long reach
    front = spawn(sim, "raider", (3, 2), 50)
    strong = spawn(sim, "raider", (8, 2), 900)
    weak = spawn(sim, "raider", (7, 2), 5)
    back = spawn(sim, "raider", (9, 3), 60)
    sim._sort_crowd()
    chosen = {}
    for _ in range(5):
        chosen[tower.targeting] = sim.choose_target(tower)
        sim.next_targeting(tower)
    assert tower.targeting == "first"
    assert chosen["first"] is front
    assert chosen["last"] is back
    assert chosen["strong"] is strong
    assert chosen["weak"] is weak
    assert chosen["near"] is min(
        (front, strong, weak, back), key=lambda e: math.hypot(e.x - tower.x, e.y - tower.y)
    )


def test_a_bolt_hits_a_runner_because_it_leads_the_shot():
    sim = battle()
    tower = sim.build("ballista", (6, 1))
    spawn(sim, "scout", (9, 2), 4000)
    run(sim, 5)
    shots = 5 / tower.stats.wait
    assert tower.damage_done > shots * tower.stats.damage * 0.4


def test_fast_bolts_do_not_jump_over_enemies():
    sim = battle()
    tower = sim.build("ballista", (6, 4))
    enemy = spawn(sim, "imp", (8, 4), 500)
    enemy.speed = 0.0
    for shift in range(0, 11):  # wherever a step begins, the bolt must strike
        enemy.health = 500
        x = tower.x - shift
        sim.bolts = [Bolt(x, enemy.y, 330, 0, tower, 0.6, 1, set(), x, enemy.y)]
        tower.wait = 99
        run(sim, 0.5)
        assert enemy.health < 500


def test_armor_matters_but_never_stops_a_hit():
    sim = battle()
    tower = sim.build("ballista", (6, 4))
    knight = spawn(sim, "knight", (8, 4), 100)
    sim.hit(knight, 10, tower)
    assert knight.health == 94
    sim.hit(knight, 2, tower)
    assert knight.health == 93.5
    sim.hit(knight, 10, tower, pierces=True)
    assert knight.health == 83.5


def test_nobody_can_be_stunned_forever():
    sim = battle()
    enemy = spawn(sim, "raider", (8, 2), 9999)
    moved = 0
    for _ in range(300):
        sim._stun(enemy, 0.5)
        x = enemy.x
        sim.update()
        moved += enemy.x != x
    assert 100 < moved < 280
    boss = spawn(sim, "warlord", (8, 2))
    sim._stun(boss, 0.5)
    assert boss.stun == 0.0


def test_healers_do_not_add_up():
    def healed(count):
        sim = battle()
        hurt = spawn(sim, "brute", (6, 4), 1000)
        hurt.health = 100
        for _ in range(count):
            spawn(sim, "shaman", (6, 4))
        for enemy in sim.enemies:
            enemy.speed = 0.0
        run(sim, 1)
        return hurt.health - 100

    assert healed(1) > 0
    assert healed(5) == pytest.approx(healed(1), rel=0.01)


def test_a_slime_splits_where_it_falls():
    sim = battle()
    tower = sim.build("ballista", (6, 4))
    slime = spawn(sim, "slime", (9, 5))
    sim.hit(slime, 9999, tower)
    sim.update()
    assert [e.name for e in sim.enemies] == ["imp"] * ENEMIES["slime"].splits
    assert all(math.hypot(e.x - slime.x, e.y - slime.y) < 20 for e in sim.enemies)


@pytest.mark.parametrize("name", [n for n in TOWERS if n != "barricade"])
@pytest.mark.parametrize("mastery", [0, 1])
def test_every_upgrade_path(name, mastery):
    sim = battle()
    tower = sim.build(name, (6, 4))
    for level in (2, 3):
        gold, cost = sim.gold, tower.upgrade_cost
        assert sim.upgrade(tower)
        assert (tower.level, sim.gold) == (level, gold - cost)
    before = tower.stats
    assert not sim.upgrade(tower)  # a mastery must be chosen
    assert sim.upgrade(tower, mastery)
    assert tower.stats != before
    assert tower.upgrade_cost is None
    enemy = spawn(sim, "brute", (6, 2) if name != "spikes" else (6, 4), 9000)
    enemy.speed = 0.0
    run(sim, 6)
    assert enemy.health < 9000 or name == "frost"


def test_upgrades_need_gold():
    sim = battle(gold=50)
    tower = sim.build("ballista", (6, 4))
    assert not sim.upgrade(tower)
    assert tower.level == 1


# Waves


def test_waves_are_the_same_every_time_and_grow():
    strength = []
    for number in range(1, 41):
        wave = make_wave(number, 2)
        assert wave == make_wave(number, 2)
        assert all(group.count > 0 and group.gate in (0, 1) for group in wave.groups)
        total = sum(ENEMIES[g.kind].health * g.count for g in wave.groups) * wave.toughness
        strength.append(total)
    assert all(late > early for early, late in zip(strength, strength[5:], strict=False))
    assert max(make_wave(n, 1).size for n in range(1, WAVES + 1)) > 200


def test_waves_come_by_themselves_or_early_for_gold():
    sim = Sim(load_map("Sunken Court"))
    run(sim, 11)
    assert sim.wave == 0
    run(sim, 2)
    assert sim.wave == 1
    assert sim.enemies
    early = Sim(load_map("Sunken Court"))
    gold = early.gold
    bonus = early.call_wave()
    assert bonus >= 11
    assert early.gold > gold + bonus
    assert early.wave == 1


def test_all_enemies_of_a_wave_arrive():
    sim = Sim(load_map("Twin Gates"))
    sim.lives = 10**9
    sim.wave = 11
    sim.call_wave()
    sim.rest = 1e9
    seen = set()
    for _ in range(round(make_wave(12, 2).length / STEP) + 5):
        sim.update()
        seen |= {e.number for e in sim.enemies}
    assert len(seen) == make_wave(12, 2).size == sim.wave_size


def test_victory_needs_the_last_wave_to_be_beaten():
    sim = battle()
    sim.wave = WAVES - 1
    sim.call_wave()
    sim.rest = 1e9
    run(sim, 1)
    assert not sim.won
    sim.coming.clear()
    assert not sim.won
    sim.enemies.clear()
    assert sim.won


def test_leaks_cost_lives_until_the_core_falls():
    sim = battle()
    sim.lives = 4
    for _ in range(2):
        spawn(sim, "brute", (2, 0))
    run(sim, 8)
    assert sim.lost
    assert sim.lives == 0
    time = sim.time
    sim.update()
    assert sim.time == time


def test_the_same_seed_gives_the_same_battle():
    from bot import play

    first, second = (play("scattered", "Twin Gates", seed=7) for _ in range(2))
    assert (first.wave, first.lives, first.most_enemies) == (
        second.wave,
        second.lives,
        second.most_enemies,
    )


def test_enemies_stay_on_open_ground():
    sim = Sim(load_map("The Crossing"))
    sim.lives = 10**9
    sim.wave = 5
    for step in range(1500):
        if step % 400 == 0:
            sim.call_wave()
        if step == 700:
            sim.gold = 9999
            for cell in ((5, 2), (6, 2), (10, 5)):
                sim.build("ballista", cell)
        sim.update()
        for e in sim.enemies:
            if not e.kind.flies:
                assert sim.is_open((int(e.x // CELL), int(e.y // CELL))), (e.x, e.y)


def test_middle_of_a_cell():
    assert middle((0, 0)) == (18, 18)
