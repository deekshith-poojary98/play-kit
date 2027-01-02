"""Every runnable code sample in the user-facing docs must actually run."""

from __future__ import annotations

import functools
import re
import textwrap
from pathlib import Path
from typing import Any

import pytest

import play_kit as pk
from play_kit.testing import key_down, mouse_down, mouse_up, run_headless

ROOT = Path(__file__).parent.parent
DOCS = [
    ROOT / "README.md",
    ROOT / "docs" / "index.md",
    ROOT / "docs" / "getting-started.md",
    ROOT / "docs" / "tutorial.md",
    ROOT / "docs" / "scenes-and-time.md",
    ROOT / "docs" / "animation-and-effects.md",
    ROOT / "docs" / "tile-maps.md",
    ROOT / "docs" / "physics.md",
    ROOT / "docs" / "interface.md",
    ROOT / "docs" / "networking.md",
    ROOT / "docs" / "images-and-sprites.md",
    ROOT / "docs" / "text.md",
    ROOT / "docs" / "shapes.md",
    ROOT / "docs" / "input-and-window.md",
    ROOT / "docs" / "camera-and-groups.md",
    ROOT / "docs" / "sound.md",
    ROOT / "docs" / "api.md",
    ROOT / "docs" / "troubleshooting.md",
    ROOT / "docs" / "API_DESIGN.md",
]
FENCE = re.compile(r"```python[^\n]*\n(.*?)```", re.DOTALL)

SAMPLES = [
    pytest.param(textwrap.dedent(code), id=f"{path.name}#{i}")
    for path in DOCS
    for i, code in enumerate(FENCE.findall(path.read_text(encoding="utf-8")))
]


@pytest.mark.filterwarnings("ignore::play_kit.EffectsUnavailableWarning")
@pytest.mark.parametrize("code", SAMPLES)
def test_doc_sample_runs(code: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def start_headless(self: pk.Application) -> None:
        run_headless(self, frames=30, events={0: [key_down("right"), key_down("space")]})

    monkeypatch.setattr(pk.Application, "start", start_headless)
    private = functools.partial(pk.Host, port=0, only_here=True, findable=False)
    monkeypatch.setattr(pk, "Host", private)  # other tests may run at the same time
    exec(compile(code, "<doc sample>", "exec"), {"__name__": "__main__"})


TUTORIAL = (ROOT / "docs" / "tutorial.md").read_text(encoding="utf-8")
STEPS = re.findall(r"```py\n(.*?)```", TUTORIAL, re.DOTALL)


@pytest.mark.parametrize("step", range(1, len(STEPS) + 1))
def test_the_game_runs_after_every_step_of_the_tutorial(step: int) -> None:
    program = {"__name__": "__main__"}
    exec("\n\n".join(STEPS[:step]), program)
    click = [mouse_down(300, 450), mouse_up(300, 450)]
    events = {1: click, 60: [key_down("left")], 90: [key_down("space")]}
    run_headless(program["app"], frames=300, events=events)  # type: ignore[arg-type]
    assert (program["ship"].x < 300) == (step > 1)  # type: ignore[attr-defined]


def test_the_game_of_the_tutorial_ends() -> None:
    program: dict[str, Any] = {}
    exec("\n\n".join(STEPS), program)
    app, level, menu = program["app"], program["level"], program["menu"]
    # Two at once and without a pause, so that some still hit while the picture fades.
    level.every(0.1, lambda: program["meteors"].add(*(pk.Circle(300, 720, 20) for _ in "ab")))
    click = [mouse_down(300, 450), mouse_up(300, 450)]
    run_headless(app, frames=300, events={1: click}, draw=False)
    assert app.scene is menu and program["lives"] == 0
    assert program["result"].text == "You got 0 points. Again?"


def test_one_shot_can_hit_two_meteors_in_the_tutorial() -> None:
    program: dict[str, Any] = {}
    exec("\n\n".join(STEPS), program)
    app, level = program["app"], program["level"]
    level.after(0.05, lambda: program["meteors"].add(*(pk.Circle(300, 500, 20) for _ in "ab")))
    click = [mouse_down(300, 450), mouse_up(300, 450)]
    run_headless(app, frames=200, events={1: click, 60: [key_down("space")]}, draw=False)
    assert program["score"] >= 2 and len(program["shots"]) == 0


def test_the_whole_program_of_the_tutorial_is_its_steps_and_the_example() -> None:
    whole = FENCE.findall(TUTORIAL)[0]
    assert whole == "\n\n\n".join(step.rstrip() for step in STEPS) + "\n\n\napp.start()\n"
    example = (ROOT / "examples" / "23_meteors.py").read_text(encoding="utf-8")
    assert example.split('"""\n\n', 1)[1] == whole


def test_docs_have_samples() -> None:
    assert len(SAMPLES) >= 5


def test_every_code_block_names_its_language() -> None:
    # A block without a language, or Python marked as text, would be shown without colors.
    pages = [
        ROOT / "README.md",
        *(ROOT / "docs").rglob("*.md"),
        *(ROOT / "games").glob("*/README.md"),
    ]
    for path in pages:
        text = path.read_text(encoding="utf-8")
        for number, block in enumerate(re.findall(r"^ *```(.*?)^ *```", text, re.M | re.S), 1):
            language, _, code = block.partition("\n")
            assert language.strip(), f"{path.name}: block {number} names no language"
            is_python = re.search(r"^(import |from \w+ import |def |@app\.|\w+ = pk\.)", code, re.M)
            assert not (language == "text" and is_python), f"{path.name}: block {number} is Python"


def test_public_install_docs_use_pypi() -> None:
    pages = [
        ROOT / "README.md",
        ROOT / "docs" / "index.md",
        ROOT / "docs" / "getting-started.md",
    ]
    for path in pages:
        text = path.read_text(encoding="utf-8")
        assert "pip install play-kit-2d" in text, path.name
        assert "not on PyPI yet" not in text, path.name
        assert "pip install -e path/to/play-kit" not in text, path.name
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.1.0 - 2026-12-30" in changelog
    assert "## 0.2.0 - 2027-01-01" in changelog
    assert "## 0.3.0 - 2027-01-01" in changelog
    assert "## 0.3.1 - 2027-01-01" in changelog
    assert "Unreleased" not in changelog and "in development" not in changelog


def test_distribution_is_named_play_kit_2d_everywhere() -> None:
    # PyPI rejects "play-kit" as too similar to the unrelated "playkit" project.
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "play-kit-2d"' in pyproject
    stale = re.compile(r"pip install play[-_]?kit(?!-2d)")
    for path in [ROOT / "README.md", ROOT / "CHANGELOG.md", *(ROOT / "docs").rglob("*.md")]:
        assert not stale.search(path.read_text(encoding="utf-8")), path.name


def test_the_api_reference_has_every_public_name() -> None:
    text = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    hidden = {"__version__", "Application", "ColorLike", "MouseEvent", "GamepadEvent"}
    missing = [name for name in pk.__all__ if not re.search(rf"\b{name}\b", text)]
    assert set(missing) <= hidden, missing


def test_every_guide_is_in_the_navigation() -> None:
    navigation = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    for path in (ROOT / "docs").glob("*.md"):
        assert f": {path.name}\n" in navigation, path.name
