"""Menus and the in-game HUD, drawn in glowing pixel lettering."""

from __future__ import annotations

from dataclasses import dataclass

from art import BLUE, CYAN, EMBER, TEAL, draw_text

import play_kit as pk

EDGE = 24.0
BAR_WIDTH = 170.0
MUTED = "#6f8fa8"
SOFT = "#c9f6ff"
GOLD = "#ffe21f"
HINT_SECONDS = 8.0
CARD_WIDTH = 270.0
CARD_HEIGHT = 210.0


@dataclass
class Card:
    """One upgrade on offer, centered on ``x`` and ``y``."""

    key: str
    name: str
    lines: tuple[str, str]
    rank: str
    x: float
    y: float
    hovered: bool = False

    def contains(self, x: float, y: float) -> bool:
        return abs(x - self.x) <= CARD_WIDTH / 2 and abs(y - self.y) <= CARD_HEIGHT / 2


class Label:
    """One line of lettering at a fixed place. ``text`` and ``visible`` change over time."""

    def __init__(
        self,
        text: str,
        x: float,
        y: float,
        color: str,
        *,
        scale: float = 2.0,
        align: str = "center",
        glow: float = 0.5,
    ) -> None:
        self.text = text
        self.x = x
        self.y = y
        self.color = color
        self.scale = scale
        self.align = align
        self.glow = glow
        self.visible = False
        self.opacity = 1.0

    def draw(self, canvas: pk.Canvas) -> None:
        if self.visible and self.text:
            draw_text(
                canvas,
                self.text,
                self.x,
                self.y,
                self.color,
                scale=self.scale,
                align=self.align,
                glow=self.glow,
                opacity=self.opacity,
            )


class Hud:
    """Lettering for the menu, the run, and the game-over screen."""

    def __init__(self, app: pk.Application) -> None:
        middle, right = app.width / 2, app.width - EDGE
        self._bottom = app.height - 56.0

        self.time = Label("00:00", middle, 26, CYAN, scale=3)
        self.wave = Label("Wave 1", middle, 54, MUTED, glow=0)
        self.level = Label("Level 1", middle, app.height - 26, CYAN, glow=0.3)
        self.health = Label("Health: 100", EDGE, 24, CYAN, align="left", glow=0.3)
        self.dash = Label("DASH", EDGE, 58, MUTED, scale=1.5, align="left", glow=0)
        self.buff = Label("", EDGE, 84, "#b79bff", align="left")
        self.score = Label("Score: 0", right, 24, CYAN, align="right", glow=0.3)
        self.best = Label("Best: 0", right, 46, MUTED, scale=1.5, align="right", glow=0)
        self.combo = Label("", right, 74, GOLD, scale=3, align="right")
        self.hint = Label(
            "WASD move   Mouse or Space shoot   Shift dash   P pause",
            middle,
            self._bottom,
            MUTED,
            glow=0,
        )

        top = app.height * 0.27
        self.menu_title = Label("NEON SURVIVAL", middle, top, TEAL, scale=9, glow=0.9)
        self.menu_sub = Label("Dash through the swarm. Chain kills for combo.", middle, 560, SOFT)
        self.menu_start = Label("Press Enter, Space, or click to start", middle, 600, GOLD)
        self.menu_best = Label("Best: 0", middle, 640, MUTED, glow=0)

        self.over_title = Label("GAME OVER", middle, top, EMBER, scale=9, glow=0.9)
        self.over_score = Label("Score: 0", middle, 320, CYAN, scale=4)
        self.over_time = Label("Survived: 0.0s", middle, 374, SOFT, scale=3)
        self.over_best = Label("Best: 0", middle, 420, MUTED, scale=3, glow=0)
        self.over_restart = Label("Press R, Enter, or click to restart", middle, 500, GOLD)

        self._corners = (
            (0, 260, (self.health, self.dash, self.buff)),
            (middle - 110, middle + 110, (self.time, self.wave)),
            (right - 240, right + EDGE, (self.score, self.best, self.combo)),
        )
        self._bars_opacity = 1.0
        self._play_labels = (
            self.time,
            self.wave,
            self.level,
            self.health,
            self.dash,
            self.buff,
            self.score,
            self.best,
            self.combo,
            self.hint,
        )
        self._menu_labels = (self.menu_title, self.menu_sub, self.menu_start, self.menu_best)
        self._over_labels = (
            self.over_title,
            self.over_score,
            self.over_time,
            self.over_best,
            self.over_restart,
        )
        self.show_menu(0)

    def draw(self, canvas: pk.Canvas) -> None:
        for label in (*self._play_labels, *self._menu_labels, *self._over_labels):
            label.draw(canvas)

    def make_way(self, x: float, y: float) -> None:
        """Fade whatever part of the HUD the player is standing behind."""
        for left, right, labels in self._corners:
            opacity = 0.25 if y < 150 and left - 40 < x < right + 40 else 1.0
            for label in labels:
                label.opacity = opacity
            if self.health in labels:
                self._bars_opacity = opacity

    def draw_bars(self, canvas: pk.Canvas, health: float, dash: float, gems: float) -> None:
        """Slim health and dash bars, and gems along the bottom. Values run from 0 to 1."""
        shown = self._bars_opacity
        color = CYAN if health > 0.35 else EMBER
        _bar(canvas, EDGE, 42, BAR_WIDTH, 6, health, color, shown)
        _bar(canvas, EDGE, 70, BAR_WIDTH, 3, dash, BLUE if dash < 1.0 else TEAL, shown)
        _bar(canvas, 0, canvas.height - 4, canvas.width, 8, gems, CYAN, 1.0)

    def draw_titan(self, canvas: pk.Canvas, health: float) -> None:
        middle = canvas.width / 2
        draw_text(canvas, "TITAN", middle, 82, EMBER, scale=2, glow=0.6)
        _bar(canvas, middle - 210, 100, 420, 8, health, EMBER, 1.0)

    def draw_offer(self, canvas: pk.Canvas, level: int, cards: list[Card]) -> None:
        """Darken the fight and show the upgrades to choose from."""
        middle = canvas.width / 2
        canvas.rectangle(
            middle, canvas.height / 2, canvas.width, canvas.height, fill="#020106", opacity=0.72
        )
        draw_text(canvas, f"Level {level}", middle, 170, TEAL, scale=7, glow=0.9)
        for card in cards:
            edge = GOLD if card.hovered else BLUE
            canvas.rectangle(
                card.x,
                card.y,
                CARD_WIDTH,
                CARD_HEIGHT,
                fill="#071422",
                outline=edge,
                outline_width=3,
            )
            top = card.y - CARD_HEIGHT / 2
            draw_text(canvas, card.key, card.x, top + 32, edge, scale=4, glow=0.6)
            draw_text(canvas, card.name, card.x, top + 82, SOFT, scale=3, glow=0.4)
            for i, line in enumerate(card.lines):
                draw_text(canvas, line, card.x, top + 120 + i * 22, MUTED)
            draw_text(canvas, card.rank, card.x, top + 178, CYAN, scale=1.5)
        draw_text(canvas, "Press 1, 2, or 3, or click a card", middle, 560, GOLD)

    def draw_paused(self, canvas: pk.Canvas) -> None:
        middle = canvas.width / 2
        canvas.rectangle(
            middle, canvas.height / 2, canvas.width, canvas.height, fill="#020106", opacity=0.6
        )
        draw_text(canvas, "PAUSED", middle, 300, CYAN, scale=8, glow=0.9)
        draw_text(canvas, "Press P to continue", middle, 380, GOLD)

    def show_menu(self, best: int) -> None:
        self._show_only(self._menu_labels)
        self.menu_best.text = f"Best: {best}"

    def show_play(
        self,
        health: int,
        score: int,
        elapsed: float,
        best: int,
        wave: int,
        combo: int,
        rapid: float = 0.0,
        shield: float = 0.0,
        level: int = 1,
    ) -> None:
        self._show_only(self._play_labels)
        self.hint.visible = elapsed < HINT_SECONDS
        self.health.text = f"Health: {health}"
        self.score.text = f"Score: {score}"
        self.time.text = f"{int(elapsed) // 60:02}:{int(elapsed) % 60:02}"
        self.best.text = f"Best: {best}"
        self.wave.text = f"Wave {wave}"
        self.level.text = f"Level {level}"
        self.combo.text = f"x{combo}" if combo > 1 else ""
        buffs = []
        if rapid > 0.0:
            buffs.append(f"Rapid {rapid:.1f}")
        if shield > 0.0:
            buffs.append(f"Shield {shield:.1f}")
        self.buff.text = "  ".join(buffs)

    def show_game_over(self, score: int, elapsed: float, best: int) -> None:
        self._show_only(self._over_labels)
        self.over_score.text = f"Score: {score}"
        self.over_time.text = f"Survived: {elapsed:.1f}s"
        self.over_best.text = f"Best: {best}"

    def _show_only(self, group: tuple[Label, ...]) -> None:
        for label in (*self._play_labels, *self._menu_labels, *self._over_labels):
            label.visible = False
        for label in group:
            label.visible = True


def _bar(
    canvas: pk.Canvas,
    left: float,
    y: float,
    full: float,
    height: float,
    amount: float,
    color: str,
    opacity: float,
) -> None:
    canvas.rectangle(left + full / 2, y, full, height, fill="#0d2430", opacity=opacity)
    width = full * max(0.0, min(1.0, amount))
    if width > 0:
        canvas.rectangle(left + width / 2, y, width, height, fill=color, opacity=opacity)
