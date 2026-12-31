"""Where the picture lies in the window.

The canvas has a size in logical pixels, and the window has one in physical pixels. The
picture is made as large as fits, in the middle, with bars at two sides when the shapes
differ. Renderers draw into that part, and pointer positions are converted with it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Layout:
    canvas: tuple[int, int]
    """Size of the canvas, in logical pixels."""
    pixels: tuple[int, int]
    """Size of the whole drawable window, in physical pixels."""
    density: float
    """Physical pixels per unit of pointer positions, which is up to the system."""
    scale: float
    """Physical pixels per logical pixel."""
    left: int
    top: int
    width: int
    height: int
    """The picture, in physical pixels from the top left corner of the window."""

    @classmethod
    def fit(cls, canvas: tuple[int, int], pixels: tuple[int, int], density: float) -> Layout:
        scale = min(pixels[0] / canvas[0], pixels[1] / canvas[1])
        width = min(max(round(canvas[0] * scale), 1), pixels[0])
        height = min(max(round(canvas[1] * scale), 1), pixels[1])
        left, top = (pixels[0] - width) // 2, (pixels[1] - height) // 2
        return cls(canvas, pixels, density, scale, left, top, width, height)

    @property
    def full(self) -> bool:
        """Whether the picture covers the whole window, without bars."""
        return (self.width, self.height) == self.pixels

    def to_canvas(self, x: float, y: float) -> tuple[float, float]:
        """The canvas position of a pointer position in the window."""
        return (
            (x * self.density - self.left) / self.scale,
            (y * self.density - self.top) / self.scale,
        )

    def distance(self, dx: float, dy: float) -> tuple[float, float]:
        return dx * self.density / self.scale, dy * self.density / self.scale

    def physical(self, area: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
        """``(left, top, width, height)`` of the pixels of the picture inside an area given as
        ``(left, top, right, bottom)`` in logical pixels. Neighboring areas share no pixel."""
        limits = (self.width, self.height) * 2
        left, top, right, bottom = (
            # Limiting first keeps numbers beyond the picture small enough for whole pixels.
            int(min(max(value * self.scale, 0.0), float(limit)) + 0.5)
            for value, limit in zip(area, limits, strict=True)
        )
        return left, top, max(right - left, 0), max(bottom - top, 0)
