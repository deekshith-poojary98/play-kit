"""Finding the SDL2 library pygame-ce already loaded (parsing only; calls: tests/window)."""

from __future__ import annotations

from pathlib import Path

import pytest

from play_kit.platform import _sdl_native as native
from play_kit.platform import sdl

LIBS = "/venv/lib/python3.12/site-packages/pygame.libs"
LINUX_MAPS = f"""\
7f1c40000000-7f1c40200000 r-xp 00000000 08:01 1234  /usr/lib/x86_64-linux-gnu/libc.so.6
7f1c41000000-7f1c41400000 r-xp 00000000 08:01 5678  {LIBS}/libSDL2-2.0-0123abcd.so.0.3200.10
7f1c42000000-7f1c42100000 r-xp 00000000 08:01 9012  {LIBS}/libSDL2_image-2.0-4567.so.0
7f1c43000000-7f1c43100000 rw-p 00000000 00:00 0
7f1c44000000-7f1c44100000 r-xp 00000000 08:01 3456  /tmp/old/libSDL2-2.0.so.0 (deleted)
"""


@pytest.mark.parametrize(
    "path",
    [
        "/x/pygame/.dylibs/libSDL2-2.0.0.dylib",
        "/x/pygame.libs/libSDL2-2.0-0123abcd.so.0.3200.10",
        "/usr/lib/libSDL2-2.0.so.0",
        "libSDL2.so",
        r"C:\py\Lib\site-packages\pygame\SDL2.dll",
        r"C:\py\pygame_ce.libs\SDL2-4d6d4f7e.dll",
        "/x/SDL2.framework/SDL2",
    ],
)
def test_the_core_sdl_library_is_recognised(path: str) -> None:
    # The Windows paths only parse that way on Windows; match on the file name instead.
    name = path.replace("\\", "/")
    assert native.is_sdl_library(name)


@pytest.mark.parametrize(
    "path",
    [
        "/x/pygame/.dylibs/libSDL2_image-2.0.0.dylib",
        "/x/pygame.libs/libSDL2_ttf-2.0-12.so.0",
        "/x/libSDL2_mixer.so",
        "/usr/lib/libSDL3.so.0",
        "/usr/lib/libSDL.so",
        "/usr/lib/libc.so.6",
        "/x/SDL2main.lib",
    ],
)
def test_sdl_companions_and_other_libraries_are_not(path: str) -> None:
    assert not native.is_sdl_library(path)


def test_proc_maps_yield_only_file_paths() -> None:
    paths = native.parse_proc_maps(LINUX_MAPS)
    assert "/usr/lib/x86_64-linux-gnu/libc.so.6" in paths
    assert "/tmp/old/libSDL2-2.0.so.0" in paths  # " (deleted)" is stripped
    assert len(paths) == 4  # the anonymous mapping has no path


def test_sdl_paths_picks_the_core_library_once() -> None:
    paths = native.parse_proc_maps(LINUX_MAPS) * 2
    assert native.sdl_paths(paths) == [
        f"{LIBS}/libSDL2-2.0-0123abcd.so.0.3200.10",
        "/tmp/old/libSDL2-2.0.so.0",
    ]


def test_an_unknown_window_id_is_not_claimed_by_any_library() -> None:
    from play_kit._pygame import pygame

    pygame.display.init()
    try:
        assert native.load(window_id=987654) is None
    finally:
        pygame.display.quit()


def test_failure_to_enumerate_libraries_means_no_native_hooks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken() -> list[str]:
        raise OSError("no /proc here")

    monkeypatch.setattr(native, "_loaded_libraries", broken)
    assert native.load(window_id=1) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3.3.0 NVIDIA 551.23", (3, 3)),
        ("4.1 Metal - 90.5", (4, 1)),
        ("1.1.0", (1, 1)),
        ("4.5 (Core Profile) Mesa 24.0", (4, 5)),
        ("OpenGL ES 3.2 Mesa", (3, 2)),
        ("", None),
        ("unknown", None),
    ],
)
def test_the_opengl_version_string_is_parsed(text: str, expected: tuple[int, int] | None) -> None:
    assert native.parse_gl_version(text) == expected


def test_the_name_for_the_taskbar_of_windows() -> None:
    assert native.program_name("Neon Survival!") == "PlayKit.NeonSurvival"
    assert native.program_name("  ") == "PlayKit.Program"
    assert len(native.program_name("x" * 500)) < 128
    native.name_program("Any system")  # never raises


def test_the_icon_of_play_kit_comes_with_it(monkeypatch: pytest.MonkeyPatch) -> None:
    icon = sdl._usual_icon()
    assert icon is not None and icon.get_size() == (256, 256)
    monkeypatch.setattr(sdl, "__file__", str(Path("nowhere") / "platform" / "sdl.py"))
    assert sdl._usual_icon() is None  # a program without the file still starts
