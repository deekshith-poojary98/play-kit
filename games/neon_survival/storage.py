"""Keeps the best score between sessions."""

from __future__ import annotations

import json
from contextlib import suppress
from pathlib import Path

DEFAULT_FILE = Path.home() / ".neon_survival.json"


def load_best(path: Path | None) -> int:
    """The saved best score, or 0 when there is none or the file is damaged."""
    if path is None:
        return 0
    try:
        best = json.loads(path.read_text(encoding="utf-8"))["best"]
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    return best if type(best) is int and best > 0 else 0


def save_best(path: Path | None, best: int) -> None:
    """Save the score. A disk problem must never end the game, so failures are ignored."""
    if path is None or best <= load_best(path):
        return
    with suppress(OSError):
        path.write_text(json.dumps({"best": best}), encoding="utf-8")
