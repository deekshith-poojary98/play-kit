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
