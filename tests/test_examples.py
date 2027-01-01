"""Every example must run. They are executed headlessly, with scripted input."""

from __future__ import annotations

import runpy
from pathlib import Path
from typing import Any

import pytest

import play_kit as pk
from play_kit.testing import key_down, key_up, mouse_down, mouse_up, run_headless

EXAMPLES = sorted((Path(__file__).parent.parent / "examples").glob("*.py"))

SCRIPTED_INPUT = {
    1: [key_down("right"), key_down("down")],
    20: [key_up("right"), key_up("down"), key_down("space")],
    21: [key_up("space"), mouse_down(100, 100)],
    22: [mouse_up(100, 100)],
}


def run_example(path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    def start_headless(self: pk.Application) -> None:
        run_headless(self, frames=60, events=SCRIPTED_INPUT)

    monkeypatch.setattr(pk.Application, "start", start_headless)
    return runpy.run_path(str(path), run_name="__main__")


def test_examples_exist() -> None:
    assert len(EXAMPLES) >= 3


@pytest.mark.filterwarnings("ignore::play_kit.EffectsUnavailableWarning")
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_example_runs(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run_example(path, monkeypatch)


def test_keyboard_example_responds_to_input(monkeypatch: pytest.MonkeyPatch) -> None:
    namespace = run_example(Path(EXAMPLES[0]).parent / "03_keyboard_and_mouse.py", monkeypatch)
    player, app = namespace["player"], namespace["app"]
    assert player.x == pytest.approx(400 + 300 * 19 / 60)
    assert player.y == pytest.approx(300 + 300 * 19 / 60)
    assert player.rotation == 45
    assert len(app.scene) == 2  # the player and one marker from the click


def test_bouncing_ball_stays_on_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    namespace = run_example(Path(EXAMPLES[0]).parent / "02_bouncing_ball.py", monkeypatch)
    ball, app = namespace["ball"], namespace["app"]
    assert ball.left >= 0 and ball.right <= app.width
