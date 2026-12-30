"""Remembers how far the player has come."""

from __future__ import annotations

import json
from contextlib import suppress
from pathlib import Path

DEFAULT_FILE = Path.home() / ".ember_crypt.json"


def load_reached(path: Path | None) -> int:
    """The number of the last level that is open. 0 when nothing valid is saved."""
    if path is None:
        return 0
    try:
        reached = json.loads(path.read_text(encoding="utf-8"))["reached"]
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    return reached if type(reached) is int and reached > 0 else 0


def save_reached(path: Path | None, reached: int) -> None:
    """A disk problem must never end the game, so failures are ignored."""
    if path is None or reached <= load_reached(path):
        return
    with suppress(OSError):
        path.write_text(json.dumps({"reached": reached}), encoding="utf-8")
