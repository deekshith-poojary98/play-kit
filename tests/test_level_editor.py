"""Level files, `load_level`, and the level editor."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import play_kit as pk
from play_kit import editor as editor_module
from play_kit.editor import HELP, Editor
from play_kit.testing import (
    close_window,
    drop_file,
    key_down,
    key_up,
    mouse_down,
    mouse_move,
    mouse_up,
    mouse_wheel,
    resize_window,
    run_headless,
    type_text,
)

LEVEL = {
    "play_kit_level": 1,
    "tile_size": 40,
    "tiles": {"#": "#336699", "g": {"image": "sheet.png", "region": [16, 0, 16, 16]}, "P": None},
    "solid": "#",
    "platforms": "g",
    "rows": ["  P", "g", "####"],
}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    sheet = pk.Image.blank(48, 32)
    with sheet.draw() as canvas:
        canvas.rectangle(8, 8, 16, 16, fill="red")
        canvas.rectangle(24, 8, 16, 16, fill="lime")
        canvas.rectangle(8, 24, 16, 16, fill="blue")
    sheet.save(tmp_path / "sheet.png")
    (tmp_path / "level.json").write_text(json.dumps(LEVEL), encoding="utf-8")
    return tmp_path


def play(editor: Editor, *steps: Any, frames: int = 2, **options: Any) -> None:
    """Every step is the input of one frame."""
    events = {i: step if isinstance(step, list) else [step] for i, step in enumerate(steps)}
    run_headless(editor.app, frames=len(steps) + frames, events=events, draw=False, **options)


def at(editor: Editor, column: int, row: int) -> tuple[float, float]:
    return editor.app.camera.to_screen(*editor.map.center_of(column, row))


def stroke(editor: Editor, *cells: tuple[int, int], button: str = "left") -> list[Any]:
    places = [at(editor, *cell) for cell in cells]
    return [
        mouse_down(*places[0], button),
        *(mouse_move(*place) for place in places[1:]),
        mouse_up(*places[-1], button),
    ]


def press(button: pk.Visual, group: pk.Group) -> list[Any]:
    x, y = button.x + group.x, button.y + group.y
    return [mouse_down(x, y), mouse_up(x, y)]


def button(group: pk.Group, text: str) -> pk.Button:
    return next(b for b in group if isinstance(b, pk.Button) and b.text == text)


def dialog(editor: Editor) -> pk.Group:
    group = next(iter(editor.app.scene))
    assert isinstance(group, pk.Group)
    return group


def answer(editor: Editor, text: str) -> list[Any]:
    return press(button(dialog(editor), text), dialog(editor))


# Files --------------------------------------------------------------------------------------


def test_load_level(folder: Path, backend: pk.BackendPreference) -> None:
    app = pk.create_app(160, 120, background="black")
    level = app.add(pk.load_level(folder / "level.json", layer=3))
    assert (level.columns, level.rows, level.tile_size, level.layer) == (4, 3, (40, 40), 3)
    assert level.find("P") == [(100, 20)] and level.is_solid(0, 2) and not level.is_solid(0, 1)
    result = run_headless(app, frames=1, backend=backend)
    assert result.pixel(20, 60) == pk.Color(0, 255, 0)
    assert result.pixel(20, 100) == pk.Color.parse("#336699")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"play_kit_level": 2}, "newer Play-Kit"),
        ({"rows": []}, "rows"),
        ({"rows": ["", ""]}, "empty"),
        ({"rows": "###"}, "rows"),
        ({"rows": ["x"]}, "'x' is used"),
        ({"solid": "z"}, "'z' is used"),
        ({"solid": ["#"]}, "solid"),
        ({"tiles": []}, "tiles"),
        ({"tiles": {"##": None}}, "one letter"),
        ({"tiles": {"#": 5, "g": None, "P": None}}, "tile '#'"),
        ({"tiles": {"#": {"image": "a.png", "region": [0]}, "g": None, "P": None}}, "tile '#'"),
        ({"tiles": {"#": "blurple", "g": None, "P": None}}, "blurple"),
        ({"tiles": {"#": "gone.png", "g": None, "P": None}}, "gone.png"),
        ({"tile_size": 0}, "tile_size"),
        ({"tile_size": "big"}, "tile_size"),
    ],
)
def test_mistakes_in_files(folder: Path, change: dict[str, Any], message: str) -> None:
    (folder / "bad.json").write_text(json.dumps({**LEVEL, **change}), encoding="utf-8")
    with pytest.raises(pk.ResourceError, match=message):
        pk.load_level(folder / "bad.json")


def test_files_that_are_no_levels(folder: Path) -> None:
    for content in ("", "{", "[]", "{}", '"text"'):
        (folder / "bad.json").write_text(content, encoding="utf-8")
        with pytest.raises(pk.ResourceError):
            pk.load_level(folder / "bad.json")
    (folder / "bad.json").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(pk.ResourceError):
        pk.load_level(folder / "bad.json")
    with pytest.raises(FileNotFoundError, match=r"nothing\.json"):
        pk.load_level(folder / "nothing.json")


# The editor ---------------------------------------------------------------------------------


def test_opening_and_saving_changes_nothing(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    assert not editor.changed and editor.message == HELP
    play(editor, [key_down("ctrl"), key_down("s")])
    saved = json.loads((folder / "level.json").read_text(encoding="utf-8"))
    rows = [row.ljust(4) for row in LEVEL["rows"]]  # type: ignore[attr-defined]
    assert saved == {**LEVEL, "rows": rows, "smooth": True}
    assert sorted(p.name for p in folder.iterdir()) == ["level.json", "sheet.png"]


def test_a_new_level_from_nothing(tmp_path: Path) -> None:
    editor = Editor(tmp_path / "new.json")
    play(
        editor,
        stroke(editor, (0, 14), (29, 14)),
        [type_text("P"), *stroke(editor, (3, 12))],
        [type_text("="), *stroke(editor, (5, 10), (8, 10))],
        press(button(editor._top, "Save"), editor._top),
    )
    level = pk.load_level(tmp_path / "new.json")
    assert level.lines()[14] == "#" * 30 and level.lines()[10] == " " * 5 + "====" + " " * 21
    assert level.find("P") == [(140, 500)] and not editor.changed


def test_fast_strokes_have_no_holes_and_the_right_button_erases(folder: Path) -> None:
    editor = Editor(folder / "new.json")
    play(editor, stroke(editor, (2, 2), (20, 11)), stroke(editor, (2, 2), (4, 3), button="right"))
    lines = editor.map.lines()
    assert all(any(lines[r][c] == "#" for r in range(15)) for c in range(5, 21))
    assert not any(lines[r][c] == "#" for r in range(15) for c in range(4))


def test_painting_outside_makes_the_level_larger(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    before = editor.map.center_of(0, 2)
    play(editor, stroke(editor, (0, 0), (-2, -1), (5, 3)))
    assert (editor.map.columns, editor.map.rows) == (8, 5)
    assert editor.map.center_of(2, 3) == before  # nothing jumped
    assert editor.map.lines()[3][2:6] == "####" and editor.map[7, 4] == "#"
    editor.undo()
    assert (editor.map.columns, editor.map.rows) == (4, 3)
    assert editor.map.center_of(0, 2) == before and not editor.changed
    editor.redo()
    assert (editor.map.columns, editor.map.rows) == (8, 5) and editor.changed
    editor.put([(5000, 0)], "#")
    assert "at most" in editor.message and editor.map.columns == 8


def test_erasing_outside_does_not(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    play(editor, stroke(editor, (-3, -3), (8, 8), button="right"))
    assert editor.map.columns == 4 and len(editor.past) == 1  # the diagonal went through it


def test_boxes_filling_and_picking(folder: Path) -> None:
    editor = Editor(folder / "new.json")
    shifted = [key_down("shift"), *stroke(editor, (2, 2), (6, 5)), key_up("shift")]
    play(
        editor,
        shifted,
        [type_text("="), *press(editor.tools["fill"], editor._top), *stroke(editor, (4, 4))],
        stroke(editor, (0, 0)),
        [*press(editor.tools["box"], editor._top), *stroke(editor, (6, 5), (5, 4), button="right")],
        [key_down("alt"), *stroke(editor, (5, 5)), key_up("alt")],
    )
    lines = editor.map.lines()
    assert lines[2][2:7] == "=====" and lines[0] == "=" * 30
    assert lines[5][5:7] == "  " and editor.key == " "


def test_undo_and_redo_go_all_the_way(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    states = [editor._state()]
    for change in (
        lambda: play(editor, stroke(editor, (-1, 0), (6, 6))),
        editor.new_tile,
        lambda: editor.change_look("gold"),
        lambda: editor.rename_tile("z"),
        lambda: editor.change_size("25"),
        lambda: editor.change_group(editor.level.platforms, editor.level.solid, True),
        editor.trim,
        lambda: editor.choose("#"),
        editor.remove_tile,
    ):
        change()
        if editor._state() != states[-1]:
            states.append(editor._state())
    assert len(states) == len(editor.past) + 1 >= 8
    for state in reversed(states[:-1]):
        editor.undo()
        assert editor._state() == state
    editor.undo()
    for state in states[1:]:
        editor.redo()
        assert editor._state() == state
    editor.redo()
    editor.save()
    pk.load_level(folder / "level.json")


def test_a_stroke_that_changes_nothing_is_no_step(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    play(editor, stroke(editor, (0, 2), (3, 2)))
    assert not editor.past and not editor.changed


def test_tiles_can_be_changed_in_the_panel(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    play(
        editor,
        press(button(editor._bottom, "New tile"), editor._bottom),
        [type_text("s"), *[key_down("ctrl"), key_down("a"), key_up("a"), key_up("ctrl")]],
        [type_text("sheet.png"), key_down("enter"), key_up("enter")],
        press(editor.platform, editor._bottom),
        [*press(editor.letter, editor._bottom), key_down("backspace"), type_text("N")],
        [key_up("backspace"), key_down("enter"), key_up("enter")],
    )
    assert editor.level.tiles["N"] == "sheet.png" and editor.key == "N"
    assert editor.level.platforms == {"g", "N"} and editor.level.solid == {"#"}
    editor.rename_tile("#")
    assert "no other tile" in editor.message and editor.key == "N"
    editor.change_look("nothing.png")
    assert "nothing.png" in editor.message and editor.level.tiles["N"] == "sheet.png"
    editor.change_look("")
    assert editor.level.tiles["N"] is None


def test_choosing_in_the_panel(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    places = {key: (x, y) for key, x, y in editor._swatches()}
    play(editor, [mouse_down(*places["g"]), mouse_up(*places["g"])])
    assert editor.key == "g" and editor.look.text == "sheet.png" and editor.platform.checked
    play(editor, [mouse_down(*places[" "]), mouse_up(*places[" "])])
    assert editor.key == " " and not editor.look.enabled
    assert not editor.changed


def test_a_dropped_sheet_is_cut_without_its_empty_pieces(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    editor.level.tile_size = 16
    editor._sync()
    play(editor, drop_file(str(folder / "sheet.png")))
    play(editor, answer(editor, "Cut it"))
    added = [look for look in editor.level.tiles.values() if isinstance(look, dict)][1:]
    assert [look["region"] for look in added] == [
        [0, 0, 16, 16], [16, 0, 16, 16], [0, 16, 16, 16]
    ]  # fmt: skip
    play(editor, drop_file(str(folder / "sheet.png")))
    play(editor, answer(editor, "Cancel"))
    assert editor.app.scene is editor.main and len(editor.level.tiles) == 6
    play(editor, drop_file(str(folder / "level.json")))
    assert "level.json" in editor.message


def test_missing_pictures_are_kept_in_the_file(folder: Path) -> None:
    (folder / "sheet.png").unlink()
    editor = Editor(folder / "level.json")
    assert "sheet.png" in editor.message and editor.map.tiles["g"] == pk.Color(255, 0, 255)
    editor.save()
    saved = json.loads((folder / "level.json").read_text(encoding="utf-8"))
    assert saved["tiles"]["g"] == {"image": "sheet.png", "region": [16, 0, 16, 16]}


def test_closing_asks_first(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    untouched = (folder / "level.json").read_text(encoding="utf-8")
    frames: list[int] = []
    editor.app.on_update(lambda frame: frames.append(frame.number))
    play(editor, close_window(), frames=20)
    assert len(frames) < 3  # nothing to save

    frames.clear()
    play(editor, stroke(editor, (0, 0)), close_window(), frames=5)
    assert len(frames) == 7 and editor.app.scene is not editor.main
    play(editor, answer(editor, "Go on"), frames=5)
    assert editor.app.scene is editor.main
    assert (folder / "level.json").read_text(encoding="utf-8") == untouched

    play(editor, close_window(), frames=1)
    frames.clear()
    play(editor, answer(editor, "Save"), frames=20)
    assert len(frames) < 4 and pk.load_level(folder / "level.json")[0, 0] == "#"


def test_saving_where_it_is_not_possible(folder: Path) -> None:
    editor = Editor(folder / "missing" / "level.json")
    assert not editor.save() and "Could not save" in editor.message and editor.message != HELP


def test_trying_the_level(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    view = editor.app.camera.position, editor.app.camera.zoom
    places = []

    @editor.app.on_update
    def watch() -> None:
        if editor.trial is not None:
            places.append(next(iter(editor.trial)).position)

    play(editor, key_down("f5"), *[[]] * 40, key_down("space"), *[[]] * 10, key_down("escape"))
    assert places[0][0] == 100 and places[39][1] == pytest.approx(80 - 18)  # it stands
    assert places[-1][1] < places[39][1]  # and jumps
    assert editor.app.scene is editor.main and editor.trial is None
    assert (editor.app.camera.position, editor.app.camera.zoom) == view and not editor.changed


def test_looking_around(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    camera = editor.app.camera
    start = camera.position
    place = at(editor, 1, 1)
    play(editor, [mouse_move(*place), key_down("ctrl"), mouse_wheel(3)])
    assert at(editor, 1, 1) == pytest.approx(place) and camera.zoom > 2
    play(editor, [key_up("ctrl"), key_down("ctrl"), key_down("0")])
    assert camera.position == pytest.approx(start)
    play(
        editor, [key_down("space"), mouse_down(600, 300), mouse_move(700, 340)], mouse_up(700, 340)
    )
    assert camera.x == pytest.approx(start[0] - 100 / camera.zoom) and not editor.changed
    sizes = []
    editor.app.on_update(lambda: sizes.append((editor.app.size, editor._back.height)))
    play(editor, mouse_wheel(-1), resize_window(900, 500))
    assert sizes[-1] == ((900, 500), 500)


def test_it_draws(folder: Path, backend: pk.BackendPreference) -> None:
    editor = Editor(folder / "level.json")
    place = at(editor, 1, 2)
    result = run_headless(editor.app, frames=2, backend=backend)
    assert result.pixel(round(place[0]), round(place[1])) == pk.Color.parse("#336699")


def test_the_command(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started = []
    monkeypatch.setattr(pk.Application, "start", lambda app: started.append(app.title))
    editor_module.main([str(folder / "level.json")])
    assert started == ["Level editor"]
    (folder / "bad.json").write_text("{}", encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-m", "play_kit.editor", str(folder / "bad.json")],
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert run.returncode == 1 and "play_kit_level" in run.stderr and "Trace" not in run.stderr
