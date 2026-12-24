"""Guards for the public API: nothing from the implementation libraries may leak out."""

from __future__ import annotations

import inspect
import subprocess
import sys

import play_kit as pk

BACKEND_LIBRARIES = ("pygame", "moderngl", "glcontext")


def test_importing_play_kit_does_not_load_backend_libraries() -> None:
    code = f"import sys, play_kit; print([m for m in {BACKEND_LIBRARIES!r} if m in sys.modules])"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_every_public_name_is_defined_by_play_kit() -> None:
    for name in pk.__all__:
        obj = getattr(pk, name)
        module = getattr(obj, "__module__", "play_kit")
        if inspect.isclass(obj) or inspect.isfunction(obj):
            assert module.startswith("play_kit"), f"pk.{name} comes from {module}"


def test_public_signatures_never_mention_backend_libraries() -> None:
    for name in pk.__all__:
        obj = getattr(pk, name)
        members = inspect.getmembers(obj) if inspect.isclass(obj) else [(name, obj)]
        for member_name, member in members:
            if member_name.startswith("_") and member_name != "__init__":
                continue
            if not callable(member):
                continue
            try:
                text = str(inspect.signature(member))
            except (TypeError, ValueError):
                continue
            for library in BACKEND_LIBRARIES:
                assert library not in text, f"pk.{name}.{member_name} exposes {library}: {text}"


def test_version() -> None:
    assert pk.__version__.startswith("0.1")
