"""Keeps the best wave of each map between sessions."""

from __future__ import annotations

import json
from contextlib import suppress
from pathlib import Path

DEFAULT_FILE = Path.home() / ".project_bastion.json"


def load_best(path: Path | None) -> dict[str, int]:
    """The best wave on each map. Empty when nothing is saved or the file is damaged."""
    if path is None:
        return {}
    try:
        best = json.loads(path.read_text(encoding="utf-8"))["best"]
        return {str(name): wave for name, wave in best.items() if type(wave) is int and wave > 0}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def save_best(path: Path | None, best: dict[str, int]) -> None:
    """Save the best waves. A disk problem must never end the game, so failures are ignored."""
    if path is None or best == load_best(path):
        return
    with suppress(OSError):
        path.write_text(json.dumps({"best": best}), encoding="utf-8")
