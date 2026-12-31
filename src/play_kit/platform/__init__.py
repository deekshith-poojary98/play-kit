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
    size: tuple[int, int]
    """Size in the units of pointer positions. Up to date after `poll_events`."""
    pixel_size: tuple[int, int]
    """Size of the drawable area in physical pixels. Up to date after `poll_events`."""

    @property
    def pixel_scale(self) -> float:
        """Physical pixels per unit of `size` (2.0 on a typical HiDPI display)."""

    @property
    def fullscreen(self) -> bool:
        """Whether the window covers the display. The player may change it, too."""

    @property
    def has_pointer(self) -> bool:
        """Whether the mouse pointer is over the window. Only matters with several windows."""

    def poll_events(self) -> list[Event]:
        """Return every input event received since the last call, oldest first."""

    def set_title(self, title: str) -> None: ...

    def set_icon(self, pixels: bytes, width: int, height: int) -> None:
        """Show a picture, as RGBA bytes, where the system shows icons of programs."""

    def set_fullscreen(self, fullscreen: bool) -> None: ...

    def minimize(self) -> None: ...

    def maximize(self) -> None: ...

    def rumble(self, pad: int, strength: float, seconds: float) -> None:
        """Shake a gamepad, if it can."""

    def set_pointer(self, *, locked: bool, visible: bool) -> None:
        """Lock the mouse pointer to the window (which hides it), or only show or hide it."""

    def set_pointer_shape(self, shape: str) -> None:
        """Show one of the system's pointers, by its name in `play_kit.input.POINTERS`."""

    def set_pointer_picture(self, pixels: bytes, width: int, height: int, x: int, y: int) -> None:
        """Show a picture, as RGBA bytes, as the pointer. The pixel ``(x, y)`` points."""

    def get_clipboard(self) -> str: ...

    def set_clipboard(self, text: str) -> None: ...

    def present(self) -> None:
        """Show the frame that was just rendered."""

    def close(self) -> None:
        """Destroy the window. Safe to call more than once."""
