"""Every runnable code sample in the user-facing docs must actually run."""

from __future__ import annotations

import re
import textwrap
from pathlib import Path

import pytest

import play_kit as pk
from play_kit.testing import key_down, run_headless

ROOT = Path(__file__).parent.parent
DOCS = [
    ROOT / "README.md",
    ROOT / "docs" / "index.md",
    ROOT / "docs" / "getting-started.md",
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


@pytest.mark.parametrize("code", SAMPLES)
def test_doc_sample_runs(code: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def start_headless(self: pk.Application) -> None:
        run_headless(self, frames=30, events={0: [key_down("right"), key_down("space")]})

    monkeypatch.setattr(pk.Application, "start", start_headless)
    exec(compile(code, "<doc sample>", "exec"), {"__name__": "__main__"})


def test_docs_have_samples() -> None:
    assert len(SAMPLES) >= 5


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
    assert "Unreleased" not in changelog


def test_distribution_is_named_play_kit_2d_everywhere() -> None:
    # PyPI rejects "play-kit" as too similar to the unrelated "playkit" project.
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "play-kit-2d"' in pyproject
    stale = re.compile(r"pip install play[-_]?kit(?!-2d)")
    for path in [ROOT / "README.md", ROOT / "CHANGELOG.md", *(ROOT / "docs").rglob("*.md")]:
        assert not stale.search(path.read_text(encoding="utf-8")), path.name
