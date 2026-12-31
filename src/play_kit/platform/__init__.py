"""Platform layer: windows and native event translation.

`Window` is the contract. `sdl` implements it and is only imported when a real
window is opened.
"""

from __future__ import annotations

from typing import Protocol

from ..events import Event


class Window(Protocol):
    """An OS window (or a stand-in for one) that renderers present into."""

    vsync: bool
    """True only when presenting a frame is known to wait for the display."""
    refresh_rate: float | None
    """Refresh rate in Hz of the display showing the window, if known."""
    pixel_size: tuple[int, int]
    """Size of the drawable area in physical pixels."""

    @property
    def pixel_scale(self) -> float:
        """Physical pixels per logical pixel (2.0 on a typical HiDPI display)."""

    def poll_events(self) -> list[Event]:
        """Return every input event received since the last call, oldest first."""

    def set_title(self, title: str) -> None: ...

    def set_pointer(self, *, locked: bool, visible: bool) -> None:
        """Lock the mouse pointer to the window (which hides it), or only show or hide it."""

    def present(self) -> None:
        """Show the frame that was just rendered."""

    def close(self) -> None:
        """Destroy the window. Safe to call more than once."""
