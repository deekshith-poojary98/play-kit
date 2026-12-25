"""Test environment: which hardware-dependent tests can run, and making skips visible.

Three markers describe what a test needs:

``gpu``           an OpenGL 3.3 context (hardware or a software rasterizer such as Mesa llvmpipe)
``hardware_gpu``  an OpenGL 3.3 context on real graphics hardware, not a software rasterizer
``window``        a real native window (a display server, not SDL's dummy/offscreen drivers)

Unmarked tests need none of these and run everywhere.

A test whose requirement is missing is *skipped* and the skip is reported at the end of the run.
To make that a failure instead (CI jobs that claim to verify the GPU or the window must
not pass by skipping), name the capabilities::

    pytest --require=gpu,window
    PLAY_KIT_REQUIRE=gpu,window,hardware_gpu pytest

With ``--require``, a missing capability fails its tests, and so does a run that
selected no test needing it. ``PLAY_KIT_TEST_REPORT=path.json`` writes the same
summary as JSON. ``PLAY_KIT_TEST_SIMULATE_MISSING=gpu,window`` pretends those
capabilities are absent (used to test this machinery itself).

A window test that runs longer than ``PLAY_KIT_WINDOW_TEST_TIMEOUT`` seconds (60)
ends the run, printing every thread's stack to the real stderr.
"""

from __future__ import annotations

import faulthandler
import json
import os
import platform
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass

import pytest

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# Keep test runs independent of a developer's shell configuration.
os.environ.pop("PLAY_KIT_BACKEND", None)

CAPABILITIES = ("gpu", "hardware_gpu", "window")
BUCKETS = (*CAPABILITIES, "headless")


@dataclass
class Capability:
    available: bool
    detail: str


_probed: dict[str, Capability] = {}
_counts: dict[str, Counter[str]] = {bucket: Counter() for bucket in BUCKETS}
_buckets: dict[str, list[str]] = {}  # node id -> the kinds of test it counts as


def _simulated_missing() -> set[str]:
    return {n.strip() for n in os.environ.get("PLAY_KIT_TEST_SIMULATE_MISSING", "").split(",")}


def _probe_gpu() -> tuple[Capability, Capability]:
    if _simulated_missing() & {"gpu", "hardware_gpu"}:
        reason = "no OpenGL 3.3 context (simulated by PLAY_KIT_TEST_SIMULATE_MISSING)"
        return Capability(False, reason), Capability(False, reason)
    try:
        from play_kit.rendering.gpu import is_software_renderer, standalone_context

        ctx = standalone_context()
        try:
            renderer = str(ctx.info["GL_RENDERER"])
            major, minor = divmod(ctx.version_code, 100)
        finally:
            ctx.release()
    except Exception as exc:
        reason = f"no OpenGL 3.3 context ({type(exc).__name__}: {exc})"
        return Capability(False, reason), Capability(False, reason)
    device = f"{renderer} (OpenGL {major}.{minor // 10})"
    if is_software_renderer(renderer):
        return Capability(True, device), Capability(False, f"{device} is a software rasterizer")
    return Capability(True, device), Capability(True, device)


def _probe_window() -> Capability:
    if "window" in _simulated_missing():
        return Capability(False, "no window (simulated by PLAY_KIT_TEST_SIMULATE_MISSING)")
    try:
        from play_kit._pygame import pygame

        pygame.display.init()
        try:
            driver = pygame.display.get_driver()
            if driver in ("dummy", "offscreen"):
                return Capability(False, f"SDL video driver {driver!r} has no real windows")
            pygame.Window("probe", (64, 64)).destroy()
            rates = pygame.display.get_desktop_refresh_rates()
            return Capability(True, f"SDL video driver {driver!r}, refresh rates {rates}")
        finally:
            pygame.display.quit()
    except Exception as exc:
        return Capability(False, f"cannot open a window ({type(exc).__name__}: {exc})")


def capability(name: str) -> Capability:
    """Detect a capability once, on first use (so runs that need none never probe)."""
    if name not in _probed:
        if name in ("gpu", "hardware_gpu"):
            _probed["gpu"], _probed["hardware_gpu"] = _probe_gpu()
        else:
            _probed[name] = _probe_window()
    return _probed[name]


def _required(config: pytest.Config) -> set[str]:
    raw = str(config.getoption("require") or "").replace("-", "_")
    names = {part.strip() for part in raw.split(",") if part.strip()}
    unknown = names - set(CAPABILITIES)
    if unknown:
        raise pytest.UsageError(
            f"--require: unknown {sorted(unknown)}; choose from {list(CAPABILITIES)}"
        )
    return names


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--require",
        default=os.environ.get("PLAY_KIT_REQUIRE", ""),
        help="comma-separated capabilities (gpu, hardware_gpu, window) whose tests must "
        "run: missing ones fail instead of skipping",
    )


_real_stderr: int | None = None


def pytest_configure(config: pytest.Config) -> None:
    global _real_stderr
    _required(config)  # fail early on a typo
    # Output capture is suspended here, so this is the terminal (or CI log), not
    # pytest's capture file, which is lost when the watchdog ends the process.
    _real_stderr = os.dup(2)


def pytest_unconfigure(config: pytest.Config) -> None:
    global _real_stderr
    if _real_stderr is not None:
        os.close(_real_stderr)
        _real_stderr = None


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for item in items:
        kinds = [name for name in CAPABILITIES if item.get_closest_marker(name)]
        _buckets[item.nodeid] = kinds or ["headless"]


def pytest_runtest_setup(item: pytest.Item) -> None:
    required = _required(item.config)
    for name in CAPABILITIES:
        if not item.get_closest_marker(name):
            continue
        cap = capability(name)
        if cap.available:
            continue
        if name in required:
            pytest.fail(f"{name} is required (--require) but unavailable: {cap.detail}")
        pytest.skip(f"{name} unavailable: {cap.detail}")


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.when == "call":
        outcome = "passed" if report.passed else "failed" if report.failed else "skipped"
    elif report.when == "setup" and (report.skipped or report.failed):
        outcome = "skipped" if report.skipped else "failed"
    else:
        return
    for bucket in _buckets.get(report.nodeid, ["headless"]):
        _counts[bucket][outcome] += 1


def _summary(config: pytest.Config) -> dict[str, object]:
    return {
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "python": sys.version.split()[0],
        "required": sorted(_required(config)),
        "capabilities": {name: asdict(cap) for name, cap in _probed.items()},
        "tests": {bucket: dict(c) for bucket, c in _counts.items()},
    }


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    summary = _summary(config)
    write = terminalreporter.write_line
    terminalreporter.section("Play-Kit test environment")
    write(f"platform: {summary['platform']}   python: {summary['python']}")
    required = summary["required"]
    write(f"required capabilities: {', '.join(required) if required else '(none)'}")  # type: ignore[arg-type]
    for name in CAPABILITIES:
        if name in _probed:
            cap = _probed[name]
            write(f"  {name}: {'available' if cap.available else 'UNAVAILABLE'}  {cap.detail}")
        else:
            write(f"  {name}: not probed (no selected test needed it)")
    write("executed / skipped / failed by kind of test:")
    for bucket in BUCKETS:
        c = _counts[bucket]
        write(
            f"  {bucket:13} {c['passed']:4} passed {c['skipped']:4} skipped {c['failed']:4} failed"
        )
        if bucket != "headless" and c["skipped"] and not c["passed"]:
            terminalreporter.write_line(
                f"  !! every {bucket} test was skipped: nothing verified {bucket} behavior",
                yellow=True,
            )
    report = os.environ.get("PLAY_KIT_TEST_REPORT")
    if report:
        with open(report, "w", encoding="utf-8") as handle:
            json.dump(summary, handle, indent=2)
        write(f"report written to {report}")


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """A required capability must have been exercised, not merely not failed."""
    missing = [name for name in _required(session.config) if _counts[name]["passed"] == 0]
    if missing and exitstatus == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        reporter = session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(
                f"FAILED: --require={','.join(sorted(missing))} but no such test passed "
                "(deselected, or skipped)",
                red=True,
            )


WINDOW_TEST_TIMEOUT = float(os.environ.get("PLAY_KIT_WINDOW_TEST_TIMEOUT", "60"))


@pytest.fixture(autouse=True)
def _window_watchdog(request: pytest.FixtureRequest) -> Iterator[None]:
    """A real-window test that blocks (a swap waiting on a sleeping display, say) must not
    hang the session: after the timeout the process exits with every thread's stack."""
    if request.node.get_closest_marker("window") is None:
        yield
        return
    output = sys.stderr if _real_stderr is None else _real_stderr
    faulthandler.dump_traceback_later(WINDOW_TEST_TIMEOUT, exit=True, file=output)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


@pytest.fixture(params=["cpu", pytest.param("gpu", marks=pytest.mark.gpu)])
def backend(request: pytest.FixtureRequest) -> str:
    """Run a test once per renderer; the GPU run is skipped when there is no GPU."""
    return str(request.param)
