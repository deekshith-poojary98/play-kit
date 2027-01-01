"""Effects: small programs that the graphics card runs for every pixel."""

from __future__ import annotations

from typing import Any

from .color import Color
from .errors import EffectError, did_you_mean
from .objects import _number, _shown

_TAKEN = ("at", "size", "time", "picture", "effect", "main", "code")
_TYPES = {1: "float", 2: "vec2", 3: "vec3", 4: "vec4"}


class Effect:
    """A small program in GLSL, the language of graphics cards, that colors every pixel::

        wave = pk.Effect(
            '''
            vec4 effect(vec2 at) {
                at.x += sin(at.y / 20 + time * speed) * 5;
                return picture(at);
            }
            ''',
            speed=3,
        )
        app.effect = wave  # the whole picture, or: sprite.effect = wave

    The program needs the function ``vec4 effect(vec2 at)``. It gets a place, in pixels from the
    top left corner, and returns the color there: red, green, blue, and opacity, from 0 to 1. It
    can use ``picture(at)``, the color of the picture at a place, ``size``, the width and height
    of the picture, and ``time``, the seconds since the program started.

    For a sprite, the picture is its image, places are in pixels of the image, and the effect can
    only draw where the image is, which includes its transparent parts.

    Every named value is there under its name, too: a number, True or False, two to four numbers,
    or a color. Change them at any time, as in ``wave.speed = 5``, also with ``app.glide``. All
    sprites with the same effect see the same values.

    Effects need the GPU renderer. The CPU renderer draws everything without them, and warns.
    """

    __slots__ = ("_code", "_types", "_values")
    _code: str
    _types: dict[str, str]
    _values: dict[str, Any]

    def __init__(self, code: str, **values: object) -> None:
        if not isinstance(code, str):
            raise TypeError(f"code must be a string, got {_shown(code)}.")
        if "effect" not in code:
            raise EffectError("An effect needs a function named effect: vec4 effect(vec2 at) {...}")
        types, kept = {}, {}
        for name, value in values.items():
            if name in _TAKEN or name.startswith(("_", "u_", "v_", "gl_")) or "__" in name:
                raise EffectError(f"A value of an effect can't be named {name!r}.")
            types[name], kept[name] = _convert(name, value)
        object.__setattr__(self, "_code", code)
        object.__setattr__(self, "_types", types)
        object.__setattr__(self, "_values", kept)

    @property
    def code(self) -> str:
        return self._code

    def __getattr__(self, name: str) -> Any:
        # Only for names that are not found in the usual way.
        if name.startswith("_") or name not in self._values:
            hint = "" if name.startswith("_") else did_you_mean(name, self._values)
            raise AttributeError(f"This effect has no value {name!r}.{hint}")
        return self._values[name]

    def __setattr__(self, name: str, value: object) -> None:
        if name not in self._values:
            hint = did_you_mean(name, self._values)
            raise AttributeError(f"This effect has no value {name!r} to set.{hint}")
        kind, new = _convert(name, value)
        if kind != self._types[name]:
            raise TypeError(
                f"{name} must stay the kind of value it was ({_shown(self._values[name])}), "
                f"got {_shown(value)}."
            )
        self._values[name] = new

    def __repr__(self) -> str:
        return f"Effect({', '.join(f'{name}={value}' for name, value in self._values.items())})"

    # For the GPU renderer ----------------------------------------------------------

    def _declarations(self) -> str:
        return "".join(f"uniform {kind} {name};\n" for name, kind in self._types.items())

    def _uniforms(self) -> list[tuple[str, Any]]:
        return [
            (name, value._unit if isinstance(value, Color) else value)
            for name, value in self._values.items()
        ]


def _convert(name: str, value: object) -> tuple[str, Any]:
    """The GLSL type of a value, and the value to keep."""
    if isinstance(value, bool):
        return "bool", value
    if isinstance(value, (str, Color)):
        return "vec4", Color.parse(value)
    if isinstance(value, (tuple, list)):
        if not 2 <= len(value) <= 4:
            raise ValueError(f"{name} must have 2 to 4 numbers, got {len(value)}.")
        return _TYPES[len(value)], tuple(_number(name, part) for part in value)
    return "float", _number(name, value)


def as_effect(value: object) -> Effect | None:
    if value is None or isinstance(value, Effect):
        return value
    raise TypeError(f"effect must be a pk.Effect or None, got {_shown(value)}.")
