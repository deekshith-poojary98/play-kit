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
from play_kit._editor_look import STARTERS, Press, starter_sheet
from play_kit.editor import Editor, _AddDialog, _CutDialog, _HelpDialog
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


def click(button: Press) -> list[Any]:
    x, y = button.area.position
    return [mouse_down(x, y), mouse_up(x, y)]


def write(field: pk.TextField, text: str) -> list[Any]:
    """Replace what is in a text field."""
    return [
        mouse_down(field.x, field.y), mouse_up(field.x, field.y),
        key_down("ctrl"), key_down("a"), key_up("a"), key_up("ctrl"), type_text(text),
    ]  # fmt: skip


def chord(*keys: str) -> list[Any]:
    """Keys pressed together."""
    return [*map(key_down, keys), *map(key_up, reversed(keys))]


def answer(editor: Editor, text: str) -> list[Any]:
    assert editor.dialog is not None
    return click(next(b for b in editor.dialog.buttons if b.text == text))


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


def test_the_parts_of_a_level(folder: Path) -> None:
    extra = {"names": {"#": "Wall"}, "background": "navy", "back": ["", "#"], "front": ["    g"]}
    file = folder / "parts.json"
    file.write_text(json.dumps({**LEVEL, **extra}), encoding="utf-8")
    back, main, front = (pk.load_level(file, part) for part in ("back", "main", "front"))
    assert back.lines() == ["     ", "#    ", "     "]  # all parts have one size
    assert main.lines() == ["  P  ", "g    ", "#### "]
    assert front.lines()[0] == "    g" and pk.load_level(file).lines() == main.lines()
    assert main.is_solid(0, 2) and not back.is_solid(0, 1)  # scenery stops nobody
    with pytest.raises(ValueError, match="front"):
        pk.load_level(file, "top")


@pytest.mark.parametrize(
    "change",
    [
        {"names": ["Wall"]}, {"names": {"#": 5}}, {"background": "no color"}, {"background": 5},
        {"back": "###"}, {"front": [5]}, {"back": ["?"]},
    ],
)  # fmt: skip
def test_mistakes_in_the_parts(folder: Path, change: dict[str, Any]) -> None:
    (folder / "bad.json").write_text(json.dumps({**LEVEL, **change}), encoding="utf-8")
    with pytest.raises(pk.ResourceError, match="has a mistake"):
        pk.load_level(folder / "bad.json")


# The editor ---------------------------------------------------------------------------------


def test_opening_and_saving_changes_nothing(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    assert not editor.changed and not editor.message
    play(editor, chord("ctrl", "s"))
    saved = json.loads((folder / "level.json").read_text(encoding="utf-8"))
    rows = [row.ljust(4) for row in LEVEL["rows"]]  # type: ignore[attr-defined]
    assert saved == {**LEVEL, "rows": rows, "smooth": True}  # also for Play-Kit 0.2.0
    assert sorted(p.name for p in folder.iterdir()) == ["level.json", "sheet.png"]


def test_a_new_level_is_ready_to_play(tmp_path: Path) -> None:
    editor = Editor(tmp_path / "new.json")
    assert editor.level.names["#"] == "Grass" and not list(tmp_path.iterdir())
    assert all(isinstance(editor.map.tiles[key], pk.Image) for key, *_ in STARTERS)
    editor.choose("=")
    play(editor, stroke(editor, (5, 10), (8, 10)), click(editor.save_button))
    assert not editor.changed and "Saved" in editor.message
    assert sorted(p.name for p in tmp_path.iterdir()) == ["new-tiles.png", "new.json"]
    level = pk.load_level(tmp_path / "new.json")
    assert level.lines()[10] == " " * 5 + "====" + " " * 21 and level.is_solid(0, 15)
    assert level.find("P") == [(4.5 * 32, 14.5 * 32)]
    play(Editor(tmp_path / "new.json"))  # the saved pictures work


def test_the_first_tiles_replace_no_other_picture(tmp_path: Path) -> None:
    mine = pk.Image.blank(4, 4, "red")
    mine.save(tmp_path / "new-tiles.png")
    editor = Editor(tmp_path / "new.json")
    assert editor.save()
    assert pk.load_image(tmp_path / "new-tiles.png").size == (4, 4)
    assert pk.load_image(tmp_path / "new-tiles-2.png").size == starter_sheet().size
    (tmp_path / "new.json").unlink()
    assert Editor(tmp_path / "new.json").sheet == "new-tiles-2.png"  # the same tiles again


def test_fast_strokes_have_no_holes_and_the_right_button_erases(folder: Path) -> None:
    editor = Editor(folder / "new.json")
    play(editor, stroke(editor, (2, 2), (20, 11)), stroke(editor, (2, 2), (4, 3), button="right"))
    lines = editor.map.lines()
    assert all(any(lines[r][c] == "#" for r in range(14)) for c in range(5, 21))
    assert not any(lines[r][c] == "#" for r in range(14) for c in range(4))


def test_painting_outside_makes_the_level_larger(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    before = editor.map.center_of(0, 2)
    play(editor, stroke(editor, (0, 0), (-1, -1), (4, 3)))
    assert (editor.map.columns, editor.map.rows) == (6, 5)
    assert editor.map.center_of(1, 3) == before  # nothing jumped
    assert editor.map.lines()[3][1:5] == "####" and editor.map[5, 4] == "#"
    assert {(m.columns, m.rows) for m in editor.maps.values()} == {(6, 5)}
    editor.undo()
    assert (editor.map.columns, editor.map.rows) == (4, 3)
    assert editor.map.center_of(0, 2) == before and not editor.changed
    editor.redo()
    assert (editor.map.columns, editor.map.rows) == (6, 5) and editor.changed
    editor.put([(5000, 0)], "#")
    assert "at most" in editor.message and editor.map.columns == 6


def test_erasing_outside_does_not(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    editor.use("eraser")
    play(editor, stroke(editor, (-1, -1), (4, 4)))
    assert editor.map.columns == 4 and len(editor.past) == 1  # the diagonal went through it
    assert editor.map.lines() == ["  P ", "g   ", "## #"]


def test_the_drawing_tools(folder: Path) -> None:
    editor = Editor(folder / "new.json")
    shifted = [key_down("shift"), *stroke(editor, (2, 2), (6, 5)), key_up("shift")]
    play(editor, shifted)
    assert [row[1:8] for row in editor.map.lines()[1:7]] == [
        "       ", " ##### ", " ##### ", " ##### ", " ##### ", "       "
    ]  # fmt: skip
    editor.choose("=")
    play(
        editor,
        [*chord("g"), *stroke(editor, (4, 4))],
        stroke(editor, (0, 0)),
        [*click(editor.tools["box"]), *stroke(editor, (6, 5), (5, 4), button="right")],
        [*chord("l"), *stroke(editor, (10, 1), (13, 4))],
        [key_down("alt"), *stroke(editor, (0, 15)), key_up("alt")],
    )
    lines = editor.map.lines()
    assert lines[2][2:7] == "=====" and lines[0] == "=" * 30
    assert lines[5][5:7] == "  " and editor.key == "#" and editor.tool == "brush"
    editor.choose("c")
    play(editor, [*chord("right_bracket"), *chord("right_bracket"), *stroke(editor, (20, 5))])
    assert editor.brush == 3
    assert [row[18:23] for row in editor.map.lines()[3:8]] == [
        "=====", "=ccc=", "=ccc=", "=ccc=", "====="
    ]  # fmt: skip


def test_drawing_on_the_layers(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    play(editor, click(editor.parts["back"]), stroke(editor, (0, 0), (3, 0)))
    play(editor, click(editor.eyes["front"]), click(editor.parts["front"]))
    assert editor.maps["front"].visible  # nobody draws on what they cannot see
    play(editor, stroke(editor, (1, 1)))
    assert editor.maps["main"].lines() == ["  P ", "g   ", "####"] and editor.save()
    saved = json.loads((folder / "level.json").read_text(encoding="utf-8"))
    assert saved["back"][0] == "####" and saved["front"][1] == " #  "
    play(editor, [key_down("alt"), *stroke(editor, (0, 1)), key_up("alt")])
    assert (editor.part, editor.key) == ("main", "g")
    editor.undo()
    assert not editor.maps["front"].lines()[1].strip()


def test_selecting_moving_and_copying(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    play(editor, chord("m"), stroke(editor, (0, 1), (2, 2)))
    assert editor.selection == ((0, 1), (2, 2))
    play(editor, stroke(editor, (1, 2), (2, 1)))  # one to the right and one up
    assert editor.map.lines() == [" gP ", " ###", "   #"]
    assert editor.selection == ((1, 0), (3, 1)) and len(editor.past) == 1
    play(editor, chord("ctrl", "c"), chord("escape"), [mouse_move(*at(editor, 1, 2))])
    play(editor, chord("ctrl", "v"))
    assert editor.floating is not None and editor.map.lines()[2] == "   #"
    play(editor, [mouse_move(*at(editor, 1, 4))], stroke(editor, (1, 4)))
    assert editor.map.lines() == [" gP ", " ###", "   #", "gP  ", "### "]
    assert sum(row.count("P") for row in editor.map.lines()) == 2
    play(editor, chord("ctrl", "x"))
    assert sum(row.count("P") for row in editor.map.lines()) == 1
    while editor.past:
        editor.undo()
    assert not editor.changed and editor.map.lines() == ["  P ", "g   ", "####"]


def test_moved_tiles_can_be_put_back(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    editor.select_all()
    start, end = at(editor, 1, 1), at(editor, 3, 1)
    play(editor, mouse_down(*start), mouse_move(*end))
    assert editor.floating is not None and not any(map(str.strip, editor.map.lines()))
    play(editor, chord("escape"), mouse_up(*end))
    assert editor.map.lines() == ["  P ", "g   ", "####"] and not editor.past
    editor.paste()
    assert "nothing to paste" in editor.message and editor.floating is None


def test_undo_and_redo_go_all_the_way(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    states = [editor._state()]
    for change in (
        lambda: play(editor, stroke(editor, (-1, 0), (4, 4))),
        lambda: editor.add_tiles(["red"], "Lava"),
        lambda: editor.change_look("gold"),
        lambda: editor.rename_tile("Gold"),
        lambda: editor.change_letter("z"),
        lambda: editor.change_size("25"),
        lambda: editor.change_kind("platform"),
        lambda: editor.change_background("navy"),
        editor.change_smooth,
        lambda: play(editor, click(editor.parts["back"]), stroke(editor, (1, 1))),
        editor.trim,
        lambda: editor.choose("#"),
        editor.remove_tile,
    ):
        change()
        if editor._state() != states[-1]:
            states.append(editor._state())
    assert len(states) == len(editor.past) + 1 >= 11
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
    editor.add_tiles(["red"], "Lava")
    play(
        editor,
        write(editor.name, "Bridge"),
        [*write(editor.look, "sheet.png"), *chord("enter")],
        click(editor.kinds["platform"]),
        write(editor.letter, "N"),
        stroke(editor, (1, 0)),  # a click anywhere else is enough
    )
    assert editor.level.tiles["N"] == "sheet.png" and editor.key == "N"
    assert editor.level.names == {"N": "Bridge"} and editor.map[1, 0] == "N"
    assert editor.level.platforms == {"g", "N"} and editor.level.solid == {"#"}
    editor.change_letter("#")
    assert "no other tile" in editor.message and editor.key == "N"
    editor.change_look("nothing.png")
    assert "nothing.png" in editor.message and str(folder) not in editor.message
    assert editor.level.tiles["N"] == "sheet.png"
    editor.change_look("")
    assert editor.level.tiles["N"] is None
    editor.change_size("0")
    editor.change_background("no color")
    assert editor.size.text == "40" and editor.background.text == ""


def test_keys_in_a_text_field_are_text(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    view = editor.app.camera.position
    play(
        editor,
        write(editor.name, "ab"),
        [key_down("e"), type_text("e"), key_up("e"), key_down("left")],
        [], [], [key_up("left"), *chord("ctrl", "s")],
    )  # fmt: skip
    assert editor.tool == "brush" and editor.app.camera.position == view
    saved = json.loads((folder / "level.json").read_text(encoding="utf-8"))
    assert saved["names"] == {"#": "abe"}


def test_choosing_in_the_panel(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    places = {key: (x, y) for key, x, y in editor.swatches()}
    play(editor, [mouse_down(*places["g"]), mouse_up(*places["g"])])
    assert editor.key == "g" and editor.look.text == "sheet.png"
    assert editor.kinds["platform"].active and not editor.changed
    play(editor, chord("1"))
    assert editor.key == "#"
    for i in range(80):
        editor.add_tile("red", f"Red {i}")
    editor._sync()
    play(editor, [mouse_move(*places["g"]), mouse_wheel(-500)])
    key, x, y = editor.swatches()[-1]
    play(editor, [mouse_down(x, y), mouse_up(x, y)])
    assert editor.key == key and editor.name.text == "Red 79"


def test_adding_tiles(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    play(editor, click(editor.add_button))
    assert isinstance(editor.dialog, _AddDialog)
    assert editor.dialog.entries == [(folder / "sheet.png", False)]
    play(editor, click(editor.dialog.colors[0]))
    assert (
        editor.dialog is None and editor.kind == "solid" and editor.name_of(editor.key) == "Color"
    )
    play(editor, click(editor.add_button))
    play(editor, answer(editor, "Add a mark"))
    assert editor.level.tiles[editor.key] is None and editor.kind == ""
    play(editor, click(editor.add_button))
    play(editor, *[[]] * 20, entry(editor, "sheet.png"))
    assert isinstance(editor.dialog, _CutDialog)


def entry(editor: Editor, name: str) -> list[Any]:
    """Click a file or folder in the dialog for new tiles."""
    assert isinstance(editor.dialog, _AddDialog)
    x, y = next((x, y) for path, _, x, y in editor.dialog.cells() if path.name == name)
    return [mouse_down(x, y), mouse_up(x, y)]


def test_pictures_from_any_folder(folder: Path) -> None:
    home = folder / "my game"
    for name in ("my game/art/deep", "my game/.hidden", "shared"):
        (folder / name).mkdir(parents=True)
    small = pk.Image.blank(16, 16, "red")
    for name in ("tile 10.png", "tile 2.PNG", "Tile 1.png"):
        small.save(home / "art" / name.lower())
    small.save(folder / "shared" / "rock.png")
    (home / "art" / "notes.txt").write_text("no picture", encoding="utf-8")
    (home / "art" / "broken.png").write_text("no picture", encoding="utf-8")
    editor = Editor(home / "level.json")
    dialog = _AddDialog(editor)
    assert [path.name for path, _ in dialog.entries] == ["art"] and not dialog.home.enabled
    wait: list[Any] = [[]] * 25
    play(editor, *wait, entry(editor, "art"), *wait)
    assert dialog.folder == home / "art" and [path.name for path, _ in dialog.entries] == [
        "deep", "broken.png", "tile 1.png", "tile 2.png", "tile 10.png"
    ]  # fmt: skip
    assert dialog.previews[home / "art" / "broken.png"] is None
    assert dialog.previews[home / "art" / "tile 10.png"] is not None
    play(editor, *wait, entry(editor, "tile 2.png"))
    assert editor.dialog is None and editor.level.tiles[editor.key] == "art/tile 2.png"

    dialog = _AddDialog(editor)  # it opens where it was
    assert dialog.folder == home / "art" and not dialog.outside
    play(editor, chord("backspace"), chord("backspace"), *wait)
    assert dialog.folder == folder and dialog.outside
    play(editor, entry(editor, "shared"), *wait)
    play(editor, *wait, entry(editor, "rock.png"))
    assert editor.level.tiles[editor.key] == "../shared/rock.png"
    dialog = _AddDialog(editor)
    play(editor, click(dialog.home))
    assert dialog.folder == home
    dialog.open(folder / "gone")
    assert "cannot be opened" in dialog.problem and not dialog.cells()
    play(editor, chord("escape"))
    assert editor.dialog is None and editor.save()
    pk.load_level(home / "level.json")


def test_a_double_click_on_a_folder_chooses_nothing_in_it(folder: Path) -> None:
    (folder / "a").mkdir()
    pk.Image.blank(16, 16, "red").save(folder / "a" / "red.png")
    editor = Editor(folder / "level.json")
    dialog = _AddDialog(editor)
    twice = entry(editor, "a")
    play(editor, *[[]] * 25, twice, twice)
    assert editor.dialog is dialog and dialog.folder == folder / "a"


def test_scrolling_through_many_pictures(folder: Path) -> None:
    (folder / "many").mkdir()
    for i in range(200):
        (folder / "many" / f"{i}.png").write_bytes(b"")
    editor = Editor(folder / "level.json")
    dialog = _AddDialog(editor)
    dialog.open(folder / "many")
    place = dialog.cells()[0][2:]
    play(editor, [mouse_move(*place), mouse_wheel(-4)])
    assert dialog.scroll == 200 and dialog.picture_at(*place) == folder / "many" / "12.png"
    play(editor, chord("end"))
    assert dialog.cells()[-1][0].name == "199.png"
    left, top, width, height = dialog._view
    bar = left + width + 5
    play(
        editor,
        mouse_down(bar, top + 5),
        mouse_move(bar, top + height / 2),
        mouse_up(bar, top + height / 2),
    )
    assert dialog.scroll == pytest.approx((dialog._content - height) / 2)
    play(editor, mouse_move(bar, top + height), chord("home"))
    assert dialog.scroll == 0
    seen = []
    editor.app.on_update(lambda: seen.append((dialog.height, dialog.cells()[0][0])))
    small, large = resize_window(960, 580), resize_window(1320, 820)
    play(editor, chord("end"), [], small, [], large, [])
    heights, first = zip(*seen, strict=True)
    assert 540 in heights and heights[-1] == 700 and len(set(first[1:])) == 1  # nothing jumped
    assert dialog.cells()[-1][0].name == "199.png"


def test_a_dropped_sheet_is_cut_without_its_empty_pieces(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    play(editor, drop_file(str(folder / "sheet.png")))
    assert isinstance(editor.dialog, _CutDialog) and editor.dialog.pixels == 16
    play(editor, click(editor.dialog.less))
    assert editor.dialog.pixels == 8 and len(editor.dialog.looks) == 12
    play(editor, write(editor.dialog.size, "500"))
    assert not editor.dialog.looks and not editor.dialog.answers[-1].enabled
    play(editor, write(editor.dialog.size, "16"))
    play(editor, answer(editor, "Add 3 tiles"))
    added = [look for look in editor.level.tiles.values() if isinstance(look, dict)][1:]
    assert [look["region"] for look in added] == [
        [0, 0, 16, 16], [16, 0, 16, 16], [0, 16, 16, 16]
    ]  # fmt: skip
    play(editor, drop_file(str(folder / "sheet.png")))
    play(editor, chord("escape"))
    assert editor.app.scene is editor.main and len(editor.level.tiles) == 6
    play(editor, drop_file(str(folder / "level.json")))
    assert "level.json" in editor.message and editor.bad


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
    assert len(frames) == 7 and editor.dialog is not None
    play(editor, answer(editor, "Keep editing"), frames=5)
    assert editor.app.scene is editor.main and editor.dialog is None
    assert (folder / "level.json").read_text(encoding="utf-8") == untouched

    play(editor, close_window(), frames=1)
    frames.clear()
    play(editor, chord("enter"), frames=20)
    assert len(frames) < 4 and pk.load_level(folder / "level.json")[0, 0] == "#"


def test_closing_without_saving(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    untouched = (folder / "level.json").read_text(encoding="utf-8")
    play(editor, write(editor.name, "Wall"), close_window())  # the field counts as well
    play(editor, answer(editor, "Don't save"))
    assert (folder / "level.json").read_text(encoding="utf-8") == untouched


def test_saving_where_it_is_not_possible(folder: Path) -> None:
    editor = Editor(folder / "missing" / "level.json")
    assert not editor.save() and "Could not save" in editor.message and editor.bad


def test_trying_the_level(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    view = editor.app.camera.position, editor.app.camera.zoom
    places = []

    @editor.app.on_update
    def watch() -> None:
        if editor.player is not None:
            places.append(editor.player.position)

    play(editor, key_down("f5"), *[[]] * 40, key_down("space"), *[[]] * 10, key_down("escape"))
    assert places[0][0] == 100 and places[39][1] == pytest.approx(80 - 18)  # it stands
    assert places[-1][1] < places[39][1]  # and jumps
    assert editor.app.scene is editor.main and editor.trial is None
    assert (editor.app.camera.position, editor.app.camera.zoom) == view and not editor.changed
    play(editor, click(editor.play_button), [key_down("right")], frames=150)
    assert editor.player is not None and editor.player.x < 400  # it fell down and came back


def test_looking_around(folder: Path) -> None:
    editor = Editor(folder / "level.json")
    camera = editor.app.camera
    start = camera.position
    place = at(editor, 1, 1)
    play(editor, [mouse_move(*place), key_down("ctrl"), mouse_wheel(-3)], key_up("ctrl"))
    assert at(editor, 1, 1) == pytest.approx(place) and camera.zoom < 2.5
    play(editor, chord("ctrl", "0"))
    assert camera.position == pytest.approx(start)
    play(
        editor, [key_down("space"), mouse_down(600, 300), mouse_move(700, 340)], mouse_up(700, 340)
    )
    assert camera.x == pytest.approx(start[0] - 100 / camera.zoom) and not editor.changed
    play(editor, resize_window(1000, 600), key_down("f1"), resize_window(700, 300), frames=3)
    assert isinstance(editor.dialog, _HelpDialog)


@pytest.mark.parametrize("size", [(1320, 820), (960, 580), (400, 200)])
def test_it_draws(folder: Path, backend: pk.BackendPreference, size: tuple[int, int]) -> None:
    editor = Editor(folder / "level.json")
    editor.select((0, 0), (1, 1))
    resize = {0: [resize_window(*size)]}
    result = run_headless(editor.app, frames=3, events=resize, backend=backend)
    assert (result.width, result.height) == size
    if size[0] == 1320:
        place = at(editor, 1, 2)
        assert result.pixel(round(place[0]), round(place[1])) == pk.Color.parse("#336699")
    for dialog in (_AddDialog, _HelpDialog):
        dialog(editor)
        run_headless(editor.app, frames=2, events=resize, backend=backend)
        assert editor.dialog is not None
        editor.dialog.close()
    editor.drop(folder / "sheet.png")
    run_headless(editor.app, frames=2, events=resize, backend=backend)


def test_the_command(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started = []
    monkeypatch.setattr(pk.Application, "start", lambda app: started.append(app.title))
    editor_module.main([str(folder / "level.json")])
    assert started == ["level.json - Level editor"]
    (folder / "bad.json").write_text("{}", encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-m", "play_kit.editor", str(folder / "bad.json")],
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert run.returncode == 1 and "play_kit_level" in run.stderr and "Trace" not in run.stderr
