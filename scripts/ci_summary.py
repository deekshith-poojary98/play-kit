"""Turn the JSON written by ``PLAY_KIT_TEST_REPORT`` into a Markdown summary for CI.

Usage::

    python scripts/ci_summary.py REPORT.json "Job title" >> $GITHUB_STEP_SUMMARY
    python scripts/ci_summary.py --annotations REPORT.json

The table says, per kind of test, how many ran and passed versus were skipped, so a job
that skipped its GPU tests can't look the same as one that ran them. ``--annotations``
prints a GitHub warning for every kind of test that was skipped entirely, so the skip
also shows on the run's page and in pull request checks, not only in the summary.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

KINDS = ("headless", "gpu", "hardware_gpu", "window")


def _counts(report: dict[str, object], kind: str) -> tuple[int, int, int]:
    tests = report.get("tests", {})
    assert isinstance(tests, dict)
    c = tests.get(kind, {})
    return c.get("passed", 0), c.get("skipped", 0), c.get("failed", 0)


def _nothing_verified(report: dict[str, object], kind: str) -> bool:
    passed, skipped, _ = _counts(report, kind)
    return kind != "headless" and bool(skipped) and not passed


def render(report: dict[str, object], title: str) -> str:
    capabilities = report.get("capabilities", {})
    assert isinstance(capabilities, dict)
    lines = [
        f"### {title}",
        "",
        f"{report.get('platform')}, Python {report.get('python')}. "
        f"Required capabilities: {', '.join(report.get('required') or []) or 'none'}.",  # type: ignore[call-overload]
        "",
        "| Capability | Status | Detail |",
        "|---|---|---|",
    ]
    for name in ("gpu", "hardware_gpu", "window"):
        cap = capabilities.get(name)
        if cap is None:
            lines.append(f"| {name} | not probed | no selected test needed it |")
        else:
            status = "available" if cap["available"] else "**UNAVAILABLE**"
            lines.append(f"| {name} | {status} | {cap['detail']} |")
    lines += ["", "| Kind of test | Passed | Skipped | Failed |", "|---|--:|--:|--:|"]
    for kind in KINDS:
        passed, skipped, failed = _counts(report, kind)
        flag = " (**nothing verified**)" if _nothing_verified(report, kind) else ""
        lines.append(f"| {kind}{flag} | {passed} | {skipped} | {failed} |")
    return "\n".join(lines) + "\n"


def annotations(report: dict[str, object]) -> list[str]:
    capabilities = report.get("capabilities", {})
    assert isinstance(capabilities, dict)
    lines = []
    for kind in KINDS:
        if _nothing_verified(report, kind):
            _, skipped, _ = _counts(report, kind)
            detail = (capabilities.get(kind) or {}).get("detail", "unknown reason")
            where = report.get("platform")
            message = f"all {skipped} {kind} tests were skipped on {where}: {detail}"
            escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            lines.append(f"::warning title={kind} not verified::{escaped}")
    return lines


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the step summary is UTF-8 on every OS
    if len(argv) == 3 and argv[1] == "--annotations":
        path = Path(argv[2])
        if not path.exists():
            print("::warning title=No test report::the test run did not finish")
            return 0
        for line in annotations(json.loads(path.read_text(encoding="utf-8"))):
            print(line)
        return 0
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    path = Path(argv[1])
    if not path.exists():
        print(f"### {argv[2]}\n\nNo test report was produced (the run did not finish).\n")
        return 0
    print(render(json.loads(path.read_text(encoding="utf-8")), argv[2]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
