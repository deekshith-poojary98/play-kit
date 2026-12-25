"""The test suite must never pass by silently skipping what it claims to verify.

Each case runs a small pytest session in a subprocess, with this project's conftest and
a missing capability simulated, and checks what that session reports.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SAMPLE = """
import pytest

@pytest.mark.gpu
def test_needs_gpu(): pass

@pytest.mark.window
def test_needs_window(): pass

def test_needs_nothing(): pass
"""


def environment(missing: str, env: dict[str, str] | None = None) -> dict[str, str]:
    """The outer run's settings (``PLAY_KIT_REQUIRE``, the report path) must not leak in."""
    inherited = {k: v for k, v in os.environ.items() if k != "PLAY_KIT_TEST_REPORT"}
    return {
        **inherited,
        "PLAY_KIT_TEST_SIMULATE_MISSING": missing,
        "PLAY_KIT_REQUIRE": "",
        **(env or {}),
    }


def session(
    tmp_path: Path, *args: str, missing: str = "", env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    shutil.copy(Path(__file__).with_name("conftest.py"), tmp_path / "conftest.py")
    (tmp_path / "test_sample.py").write_text(SAMPLE)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-W", "ignore", *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=environment(missing, env),
        check=False,
    )


def test_a_missing_capability_skips_and_says_so(tmp_path: Path) -> None:
    result = session(tmp_path, missing="gpu,window")
    assert result.returncode == 0
    assert "2 skipped" in result.stdout or "1 passed, 2 skipped" in result.stdout
    assert "gpu: UNAVAILABLE" in result.stdout
    assert "every gpu test was skipped: nothing verified gpu behavior" in result.stdout
    assert "every window test was skipped" in result.stdout


@pytest.mark.parametrize("required", ["gpu", "window", "gpu,window"])
def test_requiring_a_missing_capability_fails_instead_of_skipping(
    tmp_path: Path, required: str
) -> None:
    result = session(tmp_path, f"--require={required}", missing="gpu,window")
    assert result.returncode != 0
    assert "is required (--require) but unavailable" in result.stdout
    assert "skipped" not in result.stdout.split("short test summary")[-1].split("\n")[0]


def test_the_requirement_can_come_from_the_environment(tmp_path: Path) -> None:
    result = session(tmp_path, missing="gpu", env={"PLAY_KIT_REQUIRE": "gpu"})
    assert result.returncode != 0
    assert "gpu is required" in result.stdout


def test_requiring_only_what_is_missing_leaves_the_rest_to_pass(tmp_path: Path) -> None:
    result = session(tmp_path, "--require=gpu", missing="gpu")
    assert "1 failed" in result.stdout
    assert "test_needs_nothing" not in result.stdout.split("FAILURES")[-1].split("====")[0]


def test_a_required_capability_nobody_tested_fails_the_run(tmp_path: Path) -> None:
    result = session(tmp_path, "--require=gpu", "-m", "not gpu")
    assert result.returncode != 0
    assert "--require=gpu but no such test passed" in result.stdout


def test_an_unknown_capability_name_is_a_usage_error(tmp_path: Path) -> None:
    result = session(tmp_path, "--require=gpus")
    assert result.returncode != 0
    assert "unknown ['gpus']" in result.stderr + result.stdout


def test_the_json_report_distinguishes_verified_from_skipped(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    session(tmp_path, missing="gpu", env={"PLAY_KIT_TEST_REPORT": str(report)})
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["capabilities"]["gpu"]["available"] is False
    assert data["tests"]["gpu"] == {"skipped": 1}
    assert data["tests"]["headless"] == {"passed": 1}
    assert "required" in data and "platform" in data


def test_these_sessions_ignore_the_outer_runs_requirements_and_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outer_report = tmp_path / "outer.json"
    monkeypatch.setenv("PLAY_KIT_REQUIRE", "gpu,window")
    monkeypatch.setenv("PLAY_KIT_TEST_REPORT", str(outer_report))
    result = session(tmp_path, missing="gpu,window")
    assert result.returncode == 0, result.stdout
    assert not outer_report.exists()


HANGING_WINDOW_TEST = """
import time
import pytest
import conftest

conftest._probed["window"] = conftest.Capability(True, "assumed by this test")

@pytest.mark.window
def test_hangs_like_a_blocked_swap():
    time.sleep(60)
"""


def test_a_hung_window_test_ends_the_run_and_shows_where_it_hung(tmp_path: Path) -> None:
    shutil.copy(Path(__file__).with_name("conftest.py"), tmp_path / "conftest.py")
    (tmp_path / "test_hang.py").write_text(HANGING_WINDOW_TEST)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-W", "ignore"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=environment("", {"PLAY_KIT_WINDOW_TEST_TIMEOUT": "1"}),
        check=False,
        timeout=30,
    )
    assert result.returncode != 0
    assert "Timeout" in result.stderr
    assert "test_hangs_like_a_blocked_swap" in result.stderr


def test_a_test_needing_two_capabilities_counts_under_both(tmp_path: Path) -> None:
    shutil.copy(Path(__file__).with_name("conftest.py"), tmp_path / "conftest.py")
    (tmp_path / "test_both.py").write_text(
        "import pytest\n@pytest.mark.gpu\n@pytest.mark.window\ndef test_both(): pass\n"
    )
    report = tmp_path / "report.json"
    subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-W", "ignore"],
        cwd=tmp_path,
        capture_output=True,
        env=environment("gpu", {"PLAY_KIT_TEST_REPORT": str(report)}),
        check=False,
    )
    tests = json.loads(report.read_text(encoding="utf-8"))["tests"]
    assert tests["gpu"] == {"skipped": 1}
    assert "headless" not in tests or not tests["headless"].get("passed")
