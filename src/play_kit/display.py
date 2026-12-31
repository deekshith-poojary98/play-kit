"""What the screen actually gives the application, as opposed to what it asked for."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DisplayInfo:
    """The window's real dimensions and presentation mode. Available as ``app.display``.

    Everything you draw and every mouse coordinate uses *logical* pixels (the
    ``width`` x ``height`` you asked for). On a HiDPI screen the window has more
    *physical* pixels than that, and Play-Kit renders at full physical sharpness
    without changing your coordinates.
    """

    size: tuple[int, int]
    """Logical size: the coordinate space of drawing and input."""
    pixel_size: tuple[int, int]
    """Physical size of the whole window, in device pixels."""
    pixel_scale: float
    """Physical pixels per logical pixel: 1.0 normally, 2.0 on a typical Retina display.

    A picture that is scaled to a larger window, or to the whole display, has more."""
    vsync: bool
    """True only if the driver confirmed that presenting a frame waits for the display.

    False for the CPU renderer, for ``vsync=False``, and whenever the request
    could not be honored; the frame rate is then paced by timing instead.
    """
    refresh_rate: float | None
    """Refresh rate of the display in Hz, or None if the system didn't say."""

    def __str__(self) -> str:
        w, h = self.size
        pw, ph = self.pixel_size
        rate = f"{self.refresh_rate:g} Hz" if self.refresh_rate else "unknown refresh rate"
        mode = "vsync on" if self.vsync else "vsync off"
        return f"{w}x{h} logical, {pw}x{ph} physical (x{self.pixel_scale:g}), {rate}, {mode}"
