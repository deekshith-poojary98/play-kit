"""Put the game folder on sys.path so tests can import game modules."""

from __future__ import annotations

import sys
from pathlib import Path

GAME_ROOT = Path(__file__).resolve().parents[1]
if str(GAME_ROOT) not in sys.path:
    sys.path.insert(0, str(GAME_ROOT))
