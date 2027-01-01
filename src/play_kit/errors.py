"""Exceptions and warnings raised by Play-Kit."""

from __future__ import annotations

import difflib
from collections.abc import Iterable


class PlayKitError(Exception):
    """Base class for every error Play-Kit raises on purpose."""


class ColorError(PlayKitError, ValueError):
    """A value could not be understood as a color."""


class InputError(PlayKitError, ValueError):
    """An unknown key or mouse button name was used."""


class BackendError(PlayKitError, RuntimeError):
    """The requested renderer could not be started."""


class LifecycleError(PlayKitError, RuntimeError):
    """Something was used at the wrong point in the application lifecycle."""


class NetworkError(PlayKitError, OSError):
    """A host could not be started, or a connection was used in a wrong way."""


class ResourceError(PlayKitError, OSError):
    """An image or other resource could not be loaded."""


class _MissingResourceError(ResourceError, FileNotFoundError):
    """A resource file does not exist. Catchable as ResourceError and as FileNotFoundError."""


class EffectError(PlayKitError, ValueError):
    """The program of an effect has a mistake."""


class BackendFallbackWarning(UserWarning):
    """Play-Kit could not use the GPU renderer and switched to the CPU renderer."""


class EffectsUnavailableWarning(UserWarning):
    """The CPU renderer draws without effects."""


class SoundUnavailableWarning(UserWarning):
    """No sound device could be opened. The application runs on in silence."""


def did_you_mean(name: str, options: Iterable[str]) -> str:
    """Return a " Did you mean ...?" hint for a misspelled name, or an empty string."""
    matches = difflib.get_close_matches(name, list(options), n=1, cutoff=0.6)
    return f" Did you mean {matches[0]!r}?" if matches else ""
