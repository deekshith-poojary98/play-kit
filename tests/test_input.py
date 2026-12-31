from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.events import FocusLost, KeyDown, KeyUp, MouseDown, MouseMove, MouseUp
from play_kit.gamepad import _Gamepads
from play_kit.input import KEY_NAMES, apply_event


def feed(keyboard: pk.Keyboard, mouse: pk.Mouse, *events: object) -> None:
    keyboard._begin_frame()
    mouse._begin_frame()
    for event in events:
        apply_event(keyboard, mouse, _Gamepads(), event)  # type: ignore[arg-type]


@pytest.fixture
def devices() -> tuple[pk.Keyboard, pk.Mouse]:
    return pk.Keyboard(), pk.Mouse()


def test_key_press_lifecycle(devices: tuple[pk.Keyboard, pk.Mouse]) -> None:
    kb, mouse = devices
    feed(kb, mouse, KeyDown("space"))
    assert kb.is_down("space") and kb.was_pressed("space") and not kb.was_released("space")
    feed(kb, mouse)
    assert kb.is_down("space") and not kb.was_pressed("space")
    feed(kb, mouse, KeyUp("space"))
    assert not kb.is_down("space") and kb.was_released("space")
    feed(kb, mouse)
    assert not kb.was_released("space")


def test_tap_within_one_frame_is_still_seen(devices: tuple[pk.Keyboard, pk.Mouse]) -> None:
    kb, mouse = devices
    feed(kb, mouse, KeyDown("a"), KeyUp("a"))
    assert kb.was_pressed("a") and kb.was_released("a") and not kb.is_down("a")


def test_any_of_several_keys(devices: tuple[pk.Keyboard, pk.Mouse]) -> None:
    kb, mouse = devices
    feed(kb, mouse, KeyDown("d"))
    assert kb.is_down("right", "d")
    assert not kb.is_down("left", "a")


def test_modifier_groups_and_aliases(devices: tuple[pk.Keyboard, pk.Mouse]) -> None:
    kb, mouse = devices
    feed(kb, mouse, KeyDown("right_shift"), KeyDown("enter"))
    assert kb.is_down("shift") and kb.is_down("Return") and kb.is_down("ENTER")
    assert kb.keys_down == {"right_shift", "enter"}


def test_unknown_keys_explain_themselves(devices: tuple[pk.Keyboard, pk.Mouse]) -> None:
    kb, _ = devices
    with pytest.raises(pk.InputError, match="Did you mean 'right'"):
        kb.is_down("rigth")
    with pytest.raises(pk.InputError):
        kb.is_down("left", "nonsense")  # every name is checked, not just until a match
    with pytest.raises(pk.InputError):
        kb.is_down()


def test_focus_loss_releases_everything(devices: tuple[pk.Keyboard, pk.Mouse]) -> None:
    kb, mouse = devices
    feed(kb, mouse, KeyDown("left"), MouseDown("left", 1, 2))
    feed(kb, mouse, FocusLost())
    assert not kb.is_down("left") and kb.was_released("left")
    assert not mouse.is_down() and mouse.was_released()


def test_mouse_position_and_buttons(devices: tuple[pk.Keyboard, pk.Mouse]) -> None:
    kb, mouse = devices
    feed(kb, mouse, MouseMove(10, 20))
    assert mouse.position == (10, 20)
    feed(kb, mouse, MouseDown("right", 30, 40))
    assert mouse.is_down("right") and mouse.was_pressed("right") and not mouse.is_down()
    assert (mouse.x, mouse.y) == (30, 40)
    feed(kb, mouse, MouseUp("right", 30, 40))
    assert mouse.was_released("right")
    with pytest.raises(pk.InputError, match="Did you mean 'middle'"):
        mouse.is_down("midle")


def test_every_key_name_maps_to_an_sdl_key() -> None:
    from play_kit.platform.sdl import KEY_MAP

    assert set(KEY_MAP.values()) == KEY_NAMES
