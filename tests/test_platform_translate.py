"""Translating SDL events into Play-Kit events, with synthetic events (no window needed)."""

from __future__ import annotations

import pytest

from play_kit._pygame import pygame
from play_kit.events import (
    CloseRequested,
    FocusLost,
    KeyDown,
    KeyUp,
    MouseDown,
    MouseMove,
    MouseMoveBy,
    MouseUp,
)
from play_kit.input import KEY_NAMES
from play_kit.platform.sdl import KEY_MAP, _translate


def event(kind: int, **attributes: object) -> pygame.event.Event:
    return pygame.event.Event(kind, **attributes)


@pytest.mark.parametrize("kind", [pygame.QUIT, pygame.WINDOWCLOSE])
def test_closing_the_window_requests_a_close(kind: int) -> None:
    assert _translate(event(kind)) == CloseRequested()


@pytest.mark.parametrize(
    ("key", "name"),
    [(pygame.K_SPACE, "space"), (pygame.K_a, "a"), (pygame.K_F5, "f5"), (pygame.K_LEFT, "left")],
)
def test_keys_translate_to_names(key: int, name: str) -> None:
    assert _translate(event(pygame.KEYDOWN, key=key)) == KeyDown(name)
    assert _translate(event(pygame.KEYUP, key=key)) == KeyUp(name)


def test_unmapped_keys_are_ignored() -> None:
    assert _translate(event(pygame.KEYDOWN, key=pygame.K_KP_PLUS)) is None


def test_every_documented_key_has_an_sdl_code() -> None:
    assert set(KEY_MAP.values()) == set(KEY_NAMES)


def test_mouse_events_keep_logical_coordinates() -> None:
    assert _translate(event(pygame.MOUSEMOTION, pos=(12, 34))) == MouseMove(12, 34)
    assert _translate(event(pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 6))) == MouseDown(
        "left", 5, 6
    )
    assert _translate(event(pygame.MOUSEBUTTONUP, button=3, pos=(7, 8))) == MouseUp("right", 7, 8)
    assert _translate(event(pygame.MOUSEBUTTONDOWN, button=2, pos=(0, 0))) == MouseDown(
        "middle", 0, 0
    )


def test_a_locked_mouse_sends_distances() -> None:
    moved = event(pygame.MOUSEMOTION, pos=(12, 34), rel=(-3, 7))
    assert _translate(moved, locked=True) == MouseMoveBy(-3, 7)


@pytest.mark.parametrize("button", [4, 5, 8])
def test_wheel_and_extra_buttons_are_ignored(button: int) -> None:
    assert _translate(event(pygame.MOUSEBUTTONDOWN, button=button, pos=(1, 1))) is None


def test_focus_loss_translates() -> None:
    assert _translate(event(pygame.WINDOWFOCUSLOST)) == FocusLost()


def test_unrelated_events_are_ignored() -> None:
    assert _translate(event(pygame.WINDOWEXPOSED)) is None
    assert _translate(event(pygame.USEREVENT)) is None
