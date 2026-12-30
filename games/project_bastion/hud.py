"""The bars around the battle, and the panel of the chosen tower.

Each frame the interface lists its buttons once. Drawing and clicking use the same list, so a
button can never be drawn in one place and work in another.
"""

from __future__ import annotations

from dataclasses import dataclass

from board_art import LEFT, VIEW_HEIGHT, VIEW_WIDTH
from data import ENEMIES, TOWERS, WAVES, Stats, Wave
from maps import CELL
from sim import Sim, Tower
from view import Brush

GOLD, RED, GREEN, CYAN, GRAY = "#ffd040", "#ff5040", "#80f060", "#80e0ff", "#a8a8b0"
BAR = 324
SPEEDS = (0, 1, 2, 3)
NAMES = tuple(TOWERS)


@dataclass(frozen=True)
class Button:
    action: str
    x: float
    y: float
    width: float
    height: float

    def holds(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


def buttons(tower: Tower | None) -> list[Button]:
    found = [
        Button("call", 66, BAR + 2, 32, 32),
        Button("routes", 101, BAR + 2, 32, 32),
    ]
    for i, name in enumerate(NAMES):
        found.append(Button(f"build:{name}", 142 + i * 34, BAR + 2, 32, 32))
    found += [Button(f"speed:{s}", 530 + i * 27, BAR + 18, 26, 17) for i, s in enumerate(SPEEDS)]
    found += [Button(f"wave:{i}", 0, BAR - 47 - i * 42, LEFT, 42) for i in range(7)]
    if tower:
        x, y = panel_corner(tower)
        bottom = y + 46
        if tower.level == 3 and tower.mastery is None and tower.kind.masteries:
            found += [Button(f"mastery:{i}", x + 4, bottom + i * 19, 140, 17) for i in (0, 1)]
            bottom += 38
        elif tower.upgrade_cost is not None:
            found.append(Button("upgrade", x + 4, bottom, 140, 17))
            bottom += 19
        if tower.kind.aims:
            found.append(Button("aim", x + 4, bottom, 69, 17))
        found.append(Button("sell", x + 75, bottom, 69, 17))
    return found


def panel_height(tower: Tower) -> int:
    choosing = tower.level == 3 and tower.mastery is None and bool(tower.kind.masteries)
    return 66 + (38 if choosing else 19 if tower.upgrade_cost is not None else 0)


def panel_corner(tower: Tower) -> tuple[float, float]:
    """Beside the tower, on whichever side has room."""
    x = tower.x + LEFT + 24
    if x + 150 > VIEW_WIDTH:
        x = tower.x + LEFT - 24 - 148
    return x, max(2.0, min(tower.y - 40, BAR - 2 - panel_height(tower)))


def find(listed: list[Button], x: float, y: float) -> str:
    """The action under a point, or an empty string. Later buttons lie on top."""
    return next((b.action for b in reversed(listed) if b.holds(x, y)), "")


def covers(tower: Tower | None, x: float, y: float) -> bool:
    """Whether the interface, and not the board, is under this point."""
    if y >= BAR or x < LEFT or (x > 510 and y < 34):
        return True
    if tower is None:
        return False
    left, top = panel_corner(tower)
    return left <= x < left + 148 and top <= y < top + panel_height(tower)


def draw_hud(
    brush: Brush,
    sim: Sim,
    *,
    listed: list[Button],
    near: str,
    building: str,
    tower: Tower | None,
    speed: int,
    routes: bool,
    hurt: bool,
    best: int,
) -> None:
    _draw_waves(brush, sim)
    _draw_summary(brush, sim, best)
    brush.put("bar", LEFT, BAR)
    brush.fill(0, BAR, LEFT, 36, "#121214")
    brush.put("warden_hurt" if hurt else "warden", 26, BAR + 2)
    if tower:
        _draw_panel(brush, sim, tower, near)
    for button in listed:
        lit = near == button.action
        if tower and button.action.partition(":")[0] in {"upgrade", "mastery", "aim", "sell"}:
            _draw_choice(brush, sim, tower, button, lit)
        else:
            _draw_button(brush, sim, button, lit, building, speed, routes)
    brush.put("coin", 531, BAR + 4)
    brush.text(str(sim.gold), 588, BAR + 5, tint=GOLD, align="right")
    brush.put("heart", 598, BAR + 4)
    brush.text(str(sim.lives), 632, BAR + 5, tint=RED if sim.lives < 8 else "white", align="right")
    _draw_tip(brush, sim, near, tower)


def _draw_button(
    brush: Brush, sim: Sim, button: Button, near: bool, building: str, speed: int, routes: bool
) -> None:
    kind, _, value = button.action.partition(":")
    x, y = button.x, button.y
    if kind == "build":
        cost = TOWERS[value].cost
        poor = sim.gold < cost
        brush.put("slot_on" if building == value else "slot_near" if near else "slot", x, y)
        brush.put(f"icon_{value}", x + 4, y + 2, opacity=0.35 if poor else 1.0)
        brush.text(str(cost), x + 31, y + 22, tint=RED if poor else GOLD, align="right")
        brush.text(str(NAMES.index(value) + 1), x + 1, y + 1, tint=GRAY)
    elif kind in {"call", "routes"}:
        lit = near or (kind == "routes" and routes)
        brush.put("round_near" if lit else "round", x, y)
        ready = kind == "routes" or not sim.coming
        sign = "sign_wave" if kind == "call" else "sign_routes"
        tint = "#ff8040" if kind == "call" else CYAN
        brush.at(sign, x + 16, y + 16, zoom=1.5, tint=tint if ready else "#606068")
    elif kind == "speed":
        sign = "sign_" + ("pause", "play", "fast", "faster")[int(value)]
        brush.put("button_on" if int(value) == speed or near else "button", x, y)
        brush.at(sign, x + 13, y + 8.5, tint=GOLD if int(value) == speed else "#c0c0c8")


def _draw_choice(brush: Brush, sim: Sim, tower: Tower, button: Button, near: bool) -> None:
    kind, _, value = button.action.partition(":")
    x, y = button.x, button.y
    brush.fill(x, y, button.width, button.height, "#08080a")
    brush.fill(x + 1, y + 1, button.width - 2, button.height - 2, "#54545c" if near else "#34343a")
    if kind == "sell":
        brush.at("sign_sell", x + 9, y + 8.5, tint=GOLD)
        brush.text(f"Sell {tower.worth}", x + 17, y + 4, tint=GOLD)
    elif kind == "aim":
        brush.at("sign_aim", x + 9, y + 8.5, tint=CYAN)
        brush.text(tower.targeting, x + 17, y + 4, tint=CYAN)
    else:
        cost = tower.upgrade_cost or 0
        name = tower.kind.masteries[int(value)].name if value else f"Level {tower.level + 1}"
        tint = GREEN if sim.gold >= cost else GRAY
        brush.at("sign_upgrade", x + 9, y + 8.5, tint=tint)
        brush.text(name, x + 17, y + 4, tint=tint)
        cost_tint = GOLD if sim.gold >= cost else RED
        brush.text(str(cost), x + button.width - 4, y + 4, tint=cost_tint, align="right")


def _draw_panel(brush: Brush, sim: Sim, tower: Tower, near: str) -> None:
    x, y = panel_corner(tower)
    high = panel_height(tower)
    brush.fill(x + 3, y + 3, 148, high, "#000000", 0.35)
    brush.fill(x, y, 148, high, "#08080a")
    brush.fill(x + 1, y + 1, 146, high - 2, "#5c5c62")
    brush.fill(x + 2, y + 2, 144, high - 4, "#202024")
    top = tower.kind.masteries[tower.mastery].name if tower.mastery is not None else ""
    brush.text(top or tower.kind.name, x + 5, y + 4, tint=GOLD)
    level = "Top" if tower.mastery is not None else f"Lv {tower.level}"
    if tower.kind.masteries:
        brush.text(level, x + 143, y + 4, tint=GRAY, align="right")
    now = _numbers(tower.stats)
    after: list[tuple[str, str]] = []
    if near == "upgrade" and tower.level < 3:
        after = _numbers(tower.kind.at(tower.level + 1))
    elif near.startswith("mastery"):
        after = _numbers(tower.kind.at(3, int(near[-1])))
    for i, (label, value) in enumerate(now[:4]):
        px, py = x + 5 + i % 2 * 71, y + 16 + i // 2 * 10
        better = dict(after).get(label, value)
        brush.text(f"{label} {better}", px, py, tint=GREEN if better != value else "white")
    if tower.kind.masteries:
        brush.text(f"Dealt {tower.damage_done:.0f}", x + 5, y + 36, tint=GRAY)


def _numbers(stats: Stats) -> list[tuple[str, str]]:
    """The numbers that matter for a tower, in short words."""
    found = []
    if stats.damage:
        found.append(("Hit", f"{stats.damage:.0f}"))
    if stats.poison:
        found.append(("Poison", f"{stats.poison:.0f}"))
    if stats.slow:
        found.append(("Slow", f"{stats.slow * 100:.0f}%"))
    if stats.wait:
        found.append(("Every", f"{stats.wait:.1f}"))
    if stats.reach:
        found.append(("Range", f"{stats.reach / CELL:.1f}"))
    if stats.count > 1:
        found.append(("Count", f"{stats.count:.0f}"))
    elif stats.splash:
        found.append(("Blast", f"{stats.splash / CELL:.1f}"))
    return found


def _draw_waves(brush: Brush, sim: Sim) -> None:
    """Cards slide down as the next wave comes closer."""
    brush.fill(0, 0, LEFT, VIEW_HEIGHT, "#1c120c")
    brush.fill(LEFT - 1, 0, 1, VIEW_HEIGHT, "#08080a")
    late = 0.0 if sim.coming else 1.0 - min(1.0, sim.rest / 22.0)
    for i in range(8):
        number = sim.wave + 1 + i
        y = BAR - 52 - i * 42 + late * 11
        brush.put("card_next" if i == 0 else "card", 1, y)
        tint = "white" if number <= WAVES else CYAN
        brush.text(str(number), 10.5, y + 16, align="center", tint=tint)
        if number % 10 == 0:
            brush.at("skull", 10, y + 32)
    if not sim.coming:
        brush.text(f"{max(0, sim.rest):.0f}", 10.5, BAR + 14, align="center", tint=GOLD)


def _draw_summary(brush: Brush, sim: Sim, best: int) -> None:
    brush.fill(512, 0, 128, 33, "#08080a")
    brush.fill(513, 0, 126, 32, "#4c4c52")
    brush.fill(514, 0, 124, 31, "#1c1c20")
    brush.put("skull", 517, 3)
    brush.text(f"{len(sim.enemies)}", 530, 4)
    brush.text(f"Score {sim.score}", 634, 4, align="right", tint=GRAY)
    goal = f"/{WAVES}" if sim.wave <= WAVES else ""
    brush.text(f"Wave {sim.wave}{goal}", 518, 15, tint=GOLD)
    brush.text(f"Best {best}", 634, 15, align="right", tint=GRAY)
    left = len(sim.coming)
    whole = max(1, sim.wave_size)
    brush.fill(518, 26, 116, 3, "#08080a")
    brush.fill(518, 26, 116 * (1 - left / whole) if sim.wave else 0, 3, "#c03020")


def _draw_tip(brush: Brush, sim: Sim, near: str, chosen: Tower | None) -> None:
    """A line or two about what the pointer rests on."""
    kind, _, value = near.partition(":")
    lines: list[tuple[str, str]] = []
    if kind == "build":
        offer = TOWERS[value]
        lines = [(f"{offer.name}  {offer.cost} gold", GOLD), (offer.about, "white")]
    elif kind == "mastery" and chosen:
        lines = [(chosen.kind.masteries[int(value)].about, "white")]
    elif kind == "call":
        wave = sim.peek(1)[0]
        extra = f"  +{int(sim.rest) + sim.wave} gold" if not sim.coming else ""
        lines = [(f"Call wave {wave.number}{extra}  (N)", GOLD), (contents(wave), "white")]
    elif kind == "routes":
        lines = [
            ("Show routes  (R)", GOLD),
            ("Red is the short way. Yellow is the careful way", "white"),
        ]
    elif kind == "wave":
        wave = sim.peek(int(value) + 1)[-1]
        lines = [(f"Wave {wave.number}", GOLD), (contents(wave), "white")]
    if not lines:
        return
    wide = max(len(text) for text, _ in lines) * 6 + 9
    x = 24 if kind == "wave" else min(66 if kind in {"call", "routes"} else 142, VIEW_WIDTH - wide)
    y = BAR - 6 - 11 * len(lines)
    brush.fill(x, y, wide, 11 * len(lines) + 4, "#08080a", 0.9)
    for i, (text, tint) in enumerate(lines):
        brush.text(text, x + 4, y + 3 + i * 11, tint=tint)


def contents(wave: Wave) -> str:
    counts: dict[str, int] = {}
    for group in wave.groups:
        counts[group.kind] = counts.get(group.kind, 0) + group.count
    return "  ".join(f"{count} {ENEMIES[kind].name}" for kind, count in counts.items())
