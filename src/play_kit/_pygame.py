"""The one place Play-Kit imports pygame, so a broken installation is reported clearly.

``pygame`` (upstream) and ``pygame-ce`` both install a module named ``pygame``.
pip lets both be installed at once; whichever was installed last wins, and
uninstalling either one leaves the other broken. Play-Kit needs pygame-ce, so
this module checks what ``import pygame`` really returned before anything uses it.
"""

from __future__ import annotations

import os
import sys
from types import ModuleType
from typing import TYPE_CHECKING

from .errors import BackendError

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

MINIMUM = "2.5.2"
"""The lowest pygame-ce Play-Kit declares; it is tested, see docs/PLATFORMS.md."""


def repair_instructions() -> str:
    pip = f'"{sys.executable}" -m pip'
    return (
        "To repair it, run:\n"
        f"    {pip} uninstall -y pygame pygame-ce\n"
        f"    {pip} install pygame-ce\n"
        "(Play-Kit needs pygame-ce. Upstream pygame and pygame-ce both install a module "
        "named 'pygame', so they cannot be installed side by side.)"
    )


def check(module: ModuleType) -> ModuleType:
    """Return ``module`` if it is a working pygame-ce, otherwise raise `BackendError`."""
    if getattr(module, "IS_CE", False):
        if not hasattr(module, "Window"):
            version = getattr(getattr(module, "version", None), "ver", "an unknown version")
            raise BackendError(
                f"Play-Kit needs pygame-ce {MINIMUM} or newer, but found pygame-ce {version}. "
                f'Upgrade it with:\n    "{sys.executable}" -m pip install --upgrade pygame-ce'
            )
        return module
    version = getattr(getattr(module, "version", None), "ver", None)
    found = (
        f"upstream pygame {version}" if version else "a broken or incomplete pygame installation"
    )
    raise BackendError(
        f"Play-Kit found {found} instead of pygame-ce at {getattr(module, '__file__', '?')}. "
        f"This usually happens after 'pip install pygame'. {repair_instructions()}"
    )


def load() -> ModuleType:
    try:
        import pygame
    except Exception as exc:
        raise BackendError(
            f"Play-Kit could not import pygame-ce ({type(exc).__name__}: {exc}). "
            f"{repair_instructions()}"
        ) from exc
    return check(pygame)


if TYPE_CHECKING:
    import pygame as pygame
else:
    pygame = load()
