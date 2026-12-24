"""The contract between Play-Kit and a renderer, plus renderer diagnostics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from .drawlist import DrawList

BackendKind = Literal["gpu", "cpu"]
BackendPreference = Literal["auto", "gpu", "cpu"]


class RenderBackend(Protocol):
    """A renderer: turns a `DrawList` into pixels on its target (a window or an image).

    Implementations must produce the same picture for the same draw list, within
    antialiasing tolerance. ``tests/test_rendering_parity.py`` enforces this.
    """

    kind: BackendKind
    name: str
    device: str
    hardware_accelerated: bool

    def render(self, draw_list: DrawList) -> None:
        """Clear the target and draw every command in order."""

    def read_pixels(self) -> bytes:
        """The current target as tightly packed RGBA8 rows, top row first."""

    def close(self) -> None:
        """Release every resource. Safe to call more than once."""


@dataclass(frozen=True, slots=True)
class BackendInfo:
    """Which renderer an application is using, and why. Available as ``app.backend``."""

    kind: BackendKind
    """``"gpu"`` or ``"cpu"``: where pixels are actually produced."""
    name: str
    """The implementation, e.g. ``"opengl"`` or ``"software"``."""
    device: str
    """What is doing the work, as reported by the driver, e.g. ``"Apple M4 (OpenGL 4.1)"``."""
    hardware_accelerated: bool
    """True only when the driver reports a hardware (non-software) rasterizer."""
    requested: BackendPreference
    """What the application asked for."""
    reason: str
    """Why this renderer was chosen, including the reason for any fallback."""

    def __str__(self) -> str:
        accel = "hardware accelerated" if self.hardware_accelerated else "not hardware accelerated"
        return f"{self.kind} renderer ({self.name}) on {self.device}, {accel}: {self.reason}"
