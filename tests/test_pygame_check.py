"""Detecting a broken pygame / pygame-ce installation, with actionable repair steps.

Upstream ``pygame`` and ``pygame-ce`` both install a module called ``pygame``; pip lets
both be installed, and the loser's files are mixed into the winner's. These tests
fake each situation, in a subprocess where a whole fake package is needed.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import ModuleType

import pytest

from play_kit import _pygame
from play_kit.errors import BackendError


def fake_module(**attributes: object) -> ModuleType:
    module = ModuleType("pygame")
    for name, value in attributes.items():
        setattr(module, name, value)
    return module


def test_pygame_ce_passes() -> None:
    module = fake_module(IS_CE=True, Window=object)
    assert _pygame.check(module) is module


def test_the_real_pygame_is_pygame_ce() -> None:
    assert _pygame.pygame.IS_CE
    assert hasattr(_pygame.pygame, "Window")


def test_upstream_pygame_is_rejected_with_repair_steps() -> None:
    upstream = fake_module(version=ModuleType("version"), __file__="/site-packages/pygame/x.py")
    upstream.version.ver = "2.6.1"  # type: ignore[attr-defined]
    with pytest.raises(BackendError) as info:
        _pygame.check(upstream)
    message = str(info.value)
    assert "upstream pygame 2.6.1" in message
    assert "/site-packages/pygame/x.py" in message
    assert f'"{sys.executable}" -m pip uninstall -y pygame pygame-ce' in message
    assert f'"{sys.executable}" -m pip install pygame-ce' in message
    assert "cannot be installed side by side" in message


def test_a_mixed_up_installation_is_called_broken() -> None:
    with pytest.raises(BackendError, match="broken or incomplete pygame installation"):
        _pygame.check(fake_module())


def test_an_outdated_pygame_ce_is_reported_with_the_upgrade_command() -> None:
    old = fake_module(IS_CE=True, version=ModuleType("version"))
    old.version.ver = "2.1.0"  # type: ignore[attr-defined]
    with pytest.raises(BackendError, match=r"2\.5\.2 or newer.*2\.1\.0") as info:
        _pygame.check(old)
    assert "pip install --upgrade pygame-ce" in str(info.value)


def run_with_fake_pygame(tmp_path: Path, package_source: str, program: str) -> str:
    package = tmp_path / "pygame"
    package.mkdir()
    (package / "__init__.py").write_text(textwrap.dedent(package_source))
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(program)],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(tmp_path), str(Path(__file__).parents[1] / "src")]),
        },
        check=False,
    )
    return result.stdout + result.stderr


HEADLESS_RUN = """
    import play_kit as pk
    from play_kit.testing import run_headless
    try:
        run_headless(pk.create_app(8, 8), frames=1)
    except pk.BackendError as error:
        print("BackendError:", error)
"""


def test_a_conflicting_install_gives_a_backend_error_on_the_cpu_path(tmp_path: Path) -> None:
    output = run_with_fake_pygame(tmp_path, 'class version: ver = "2.6.1"\n', HEADLESS_RUN)
    assert "BackendError: Play-Kit found upstream pygame 2.6.1" in output
    assert "pip uninstall -y pygame pygame-ce" in output
    assert "Traceback" not in output


def test_a_conflicting_install_is_reported_before_a_window_opens(tmp_path: Path) -> None:
    program = """
        import play_kit as pk
        try:
            pk.create_app(8, 8).start()
        except pk.BackendError as error:
            print("BackendError:", error)
    """
    output = run_with_fake_pygame(tmp_path, "version = None\n", program)
    assert "BackendError: Play-Kit found a broken or incomplete pygame installation" in output
    assert "BackendFallbackWarning" not in output  # not mistaken for a GPU problem


def test_a_missing_pygame_is_reported_with_the_install_command(tmp_path: Path) -> None:
    output = run_with_fake_pygame(
        tmp_path, 'raise ImportError("libSDL2 is missing")\n', HEADLESS_RUN
    )
    assert "could not import pygame-ce" in output
    assert "libSDL2 is missing" in output
    assert "pip install pygame-ce" in output


def test_importing_play_kit_alone_does_not_need_pygame(tmp_path: Path) -> None:
    output = run_with_fake_pygame(
        tmp_path, 'raise ImportError("broken")\n', "import play_kit; print('imported fine')"
    )
    assert output.strip() == "imported fine"
