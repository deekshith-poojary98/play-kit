"""Menus and the in-game HUD. Labels are created once and shown by state."""

from __future__ import annotations

import play_kit as pk

HUD_LEFT = 20.0
HUD_RIGHT = 780.0


def _label(app: pk.Application, text: str, size: float, color: str) -> pk.Text:
    return app.add(pk.Text(text, 0, 0, size=size, color=color))


class Hud:
    """Persistent text for the menu, the run, and the game-over screen."""

    def __init__(self, app: pk.Application) -> None:
        self.title = _label(app, "Neon Survival", 28, "#7af0ff")
        self.health = _label(app, "Health: 100", 20, "#ffd166")
        self.score = _label(app, "Score: 0", 20, "#7af0ff")
        self.time = _label(app, "Time: 0.0", 20, "#9bb0c9")
        self.best = _label(app, "Best: 0", 20, "#c3b6ff")
        self.wave = _label(app, "Wave: 1", 20, "#ffd166")
        self.combo = _label(app, "", 20, "#ffe566")
        self.buff = _label(app, "", 18, "#d7e6f5")
        self.dash = _label(app, "DASH", 14, "#7af0ff")
        self.hint = _label(
            app, "WASD move   mouse/Space shoot   Shift dash", 16, "#9bb0c9"
        )

        self.menu_title = _label(app, "NEON SURVIVAL", 48, "#7af0ff")
        self.menu_sub = _label(app, "Dash through the swarm. Chain kills for combo.", 20, "#d7e6f5")
        self.menu_start = _label(app, "Press Enter, Space, or click to start", 20, "#ffd166")
        self.menu_best = _label(app, "Best: 0", 22, "#c3b6ff")

        self.over_title = _label(app, "GAME OVER", 48, "#ff6b81")
        self.over_score = _label(app, "Score: 0", 24, "#7af0ff")
        self.over_time = _label(app, "Survived: 0.0s", 24, "#ffd166")
        self.over_best = _label(app, "Best: 0", 24, "#c3b6ff")
        self.over_restart = _label(app, "Press R, Enter, or click to restart", 20, "#d7e6f5")

        self._play_labels = (
            self.title,
            self.health,
            self.score,
            self.time,
            self.best,
            self.wave,
            self.combo,
            self.buff,
            self.dash,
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

    def show_menu(self, best: int) -> None:
        self._set_group(self._play_labels, False)
        self._set_group(self._over_labels, False)
        self._set_group(self._menu_labels, True)
        self.menu_best.text = f"Best: {best}"
        self.menu_title.x = 400
        self.menu_title.y = 210
        self.menu_sub.x = 400
        self.menu_sub.y = 270
        self.menu_start.x = 400
        self.menu_start.y = 330
        self.menu_best.x = 400
        self.menu_best.y = 380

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
    ) -> None:
        self._set_group(self._menu_labels, False)
        self._set_group(self._over_labels, False)
        self._set_group(self._play_labels, True)
        self.health.text = f"Health: {health}"
        self.score.text = f"Score: {score}"
        self.time.text = f"Time: {elapsed:.1f}"
        self.best.text = f"Best: {best}"
        self.wave.text = f"Wave: {wave}"
        self.combo.text = f"Combo x{combo}" if combo > 1 else ""
        buffs = []
        if rapid > 0.0:
            buffs.append(f"Rapid {rapid:.1f}")
        if shield > 0.0:
            buffs.append(f"Shield {shield:.1f}")
        self.buff.text = "   ".join(buffs)
        self._pin_play()

    def show_game_over(self, score: int, elapsed: float, best: int) -> None:
        self._set_group(self._play_labels, False)
        self._set_group(self._menu_labels, False)
        self._set_group(self._over_labels, True)
        self.over_score.text = f"Score: {score}"
        self.over_time.text = f"Survived: {elapsed:.1f}s"
        self.over_best.text = f"Best: {best}"
        self.over_title.x = 400
        self.over_title.y = 200
        self.over_score.x = 400
        self.over_score.y = 270
        self.over_time.x = 400
        self.over_time.y = 310
        self.over_best.x = 400
        self.over_best.y = 350
        self.over_restart.x = 400
        self.over_restart.y = 410

    def _pin_play(self) -> None:
        self.title.left = HUD_LEFT
        self.title.top = 16
        self.health.left = HUD_LEFT
        self.health.top = 48
        self.wave.left = HUD_LEFT
        self.wave.top = 100
        self.combo.left = HUD_LEFT
        self.combo.top = 124
        self.buff.left = HUD_LEFT
        self.buff.top = 176
        self.dash.left = HUD_LEFT
        self.dash.top = 136
        self.score.right = HUD_RIGHT
        self.score.top = 16
        self.time.right = HUD_RIGHT
        self.time.top = 42
        self.best.right = HUD_RIGHT
        self.best.top = 68
        self.hint.x = 400
        self.hint.y = 572

    def _set_group(self, labels: tuple[pk.Text, ...], visible: bool) -> None:
        for label in labels:
            label.visible = visible
