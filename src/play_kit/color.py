"""Colors: the `Color` type and the rules for turning user values into colors."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Union

from ._named_colors import NAMED_COLORS
from .errors import ColorError, did_you_mean

ColorLike = Union["Color", str, tuple[float, float, float], tuple[float, float, float, float]]
"""Anything Play-Kit accepts as a color.

* a name: ``"orange"``, ``"light blue"``, ``"transparent"``
* a hex string: ``"#f80"``, ``"#ff8800"``, ``"#ff880080"`` (the last pair is alpha)
* a tuple of 0-255 channels: ``(255, 136, 0)`` or ``(255, 136, 0, 128)``
* a `Color`
"""

_CHANNELS = ("r", "g", "b", "a")


@dataclass(frozen=True, slots=True)
class Color:
    """An immutable RGBA color with 0-255 channels. Alpha 255 is fully opaque."""

    r: int
    g: int
    b: int
    a: int = 255
    _unit: tuple[float, float, float, float] = field(
        init=False, repr=False, compare=False, hash=False
    )

    def __post_init__(self) -> None:
        for name in _CHANNELS:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255:
                raise ColorError(
                    f"Color channel {name!r} must be a whole number from 0 to 255, got {value!r}."
                )
        object.__setattr__(
            self, "_unit", (self.r / 255.0, self.g / 255.0, self.b / 255.0, self.a / 255.0)
        )

    @classmethod
    def parse(cls, value: ColorLike) -> Color:
        """Convert any `ColorLike` value into a `Color`."""
        if isinstance(value, Color):
            return value
        if isinstance(value, str):
            return _parse_text(value)
        if isinstance(value, (tuple, list)) and len(value) in (3, 4):
            return _parse_channels(value)
        raise ColorError(
            f"Can't use {value!r} as a color. Use a name like 'orange', a hex string like "
            "'#ff8800', or a tuple of 0-255 values like (255, 136, 0)."
        )

    @property
    def hex(self) -> str:
        """``"#rrggbb"``, or ``"#rrggbbaa"`` when the color is not fully opaque."""
        text = f"#{self.r:02x}{self.g:02x}{self.b:02x}"
        return text if self.a == 255 else f"{text}{self.a:02x}"

    def with_alpha(self, alpha: int) -> Color:
        """Return the same color with a different alpha (0-255)."""
        return Color(self.r, self.g, self.b, alpha)

    def __str__(self) -> str:
        return self.hex


TRANSPARENT = Color(0, 0, 0, 0)


@lru_cache(maxsize=512)
def _parse_text(text: str) -> Color:
    cleaned = text.strip().lower()
    if cleaned.startswith("#"):
        return _parse_hex(text, cleaned[1:])
    name = cleaned.replace(" ", "").replace("_", "").replace("-", "")
    if name == "transparent":
        return TRANSPARENT
    rgb = NAMED_COLORS.get(name)
    if rgb is None:
        raise ColorError(
            f"Unknown color name {text!r}.{did_you_mean(name, NAMED_COLORS)} "
            "You can also use a hex string like '#ff8800'."
        )
    return Color((rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF)


def _parse_hex(original: str, digits: str) -> Color:
    if len(digits) in (3, 4):
        digits = "".join(ch * 2 for ch in digits)
    if len(digits) not in (6, 8):
        raise ColorError(
            f"Hex color {original!r} must look like '#rgb', '#rgba', '#rrggbb' or '#rrggbbaa'."
        )
    try:
        values = [int(digits[i : i + 2], 16) for i in range(0, len(digits), 2)]
    except ValueError:
        raise ColorError(
            f"Hex color {original!r} contains characters that are not 0-9 or a-f."
        ) from None
    return Color(*values)


def _parse_channels(values: tuple[float, ...] | list[float]) -> Color:
    channels = []
    for name, value in zip(_CHANNELS, values, strict=False):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ColorError(f"Color channel {name!r} must be a number, got {value!r}.")
        if not 0 <= value <= 255:
            raise ColorError(f"Color channel {name!r} must be from 0 to 255, got {value!r}.")
        channels.append(round(value))
    return Color(*channels)
