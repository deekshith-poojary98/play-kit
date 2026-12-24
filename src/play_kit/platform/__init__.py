"""Platform layer: windows and native event translation.

`Window` is the contract. `sdl` implements it and is only imported when a real
window is opened.
"""

from __future__ import annotations

from typing import Protocol

from ..events import Event


class Window(Protocol):
    """An OS window (or a stand-in for one) that renderers present into."""

    def poll_events(self) -> list[Event]:
        """Return every input event received since the last call, oldest first."""

    def set_title(self, title: str) -> None: ...

    def present(self) -> None:
        """Show the frame that was just rendered."""

    def close(self) -> None:
        """Destroy the window. Safe to call more than once."""
