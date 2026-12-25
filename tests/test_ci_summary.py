"""``scripts/ci_summary.py``: what a CI job's summary says ran, and what was skipped."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "ci_summary.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ci_summary", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ci_summary = load()

GPU_SKIPPED = {
    "platform": "Windows 11 AMD64",
    "python": "3.13.1",
    "required": ["window"],
    "capabilities": {
        "gpu": {"available": False, "detail": "no OpenGL 3.3 context (Error: 100%\nfailed)"},
        "hardware_gpu": {"available": False, "detail": "no OpenGL 3.3 context"},
        "window": {"available": True, "detail": "SDL video driver 'windows'"},
    },
    "tests": {
        "headless": {"passed": 3},
        "gpu": {"skipped": 20},
        "hardware_gpu": {"skipped": 2},
        "window": {"passed": 22, "skipped": 20},
    },
}


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_a_kind_of_test_that_only_skipped_is_flagged_in_the_table() -> None:
    table = ci_summary.render(GPU_SKIPPED, "Window and GPU")
    assert "| gpu (**nothing verified**) | 0 | 20 | 0 |" in table
    assert "| window | 22 | 20 | 0 |" in table
    assert "| gpu | **UNAVAILABLE** |" in table


def test_every_skipped_kind_becomes_a_warning_annotation() -> None:
    lines = ci_summary.annotations(GPU_SKIPPED)
    assert len(lines) == 2
    assert lines[0].startswith("::warning title=gpu not verified::all 20 gpu tests were skipped")
    assert lines[1].startswith("::warning title=hardware_gpu not verified::")


def test_annotation_messages_are_escaped_to_stay_on_one_line() -> None:
    (line,) = [a for a in ci_summary.annotations(GPU_SKIPPED) if "title=gpu " in a]
    assert "\n" not in line
    assert "100%25%0Afailed" in line


def test_nothing_is_annotated_when_everything_ran() -> None:
    report = {**GPU_SKIPPED, "tests": {"headless": {"passed": 3}, "gpu": {"passed": 20}}}
    assert ci_summary.annotations(report) == []


@pytest.mark.parametrize("args", [("{report}", "Title"), ("--annotations", "{report}")])
def test_the_command_line_succeeds_and_writes_utf8(tmp_path: Path, args: tuple[str, str]) -> None:
    report = tmp_path / "report.json"
    data = {**GPU_SKIPPED, "platform": "Windows 11 \u00e9t\u00e9"}
    report.write_text(json.dumps(data), encoding="utf-8")
    result = run(*(a.format(report=report) for a in args))
    assert result.returncode == 0, result.stderr
    assert "\u00e9t\u00e9" in result.stdout


@pytest.mark.parametrize("args", [("{report}", "Title"), ("--annotations", "{report}")])
def test_a_missing_report_is_reported_not_an_error(tmp_path: Path, args: tuple[str, str]) -> None:
    result = run(*(a.format(report=tmp_path / "missing.json") for a in args))
    assert result.returncode == 0
    assert "did not finish" in result.stdout
