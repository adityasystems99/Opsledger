"""Turn recorded evaluation reports into the data behind the web app's Evals page.

From apps/api, after ``python -m evals.run``::

    uv run python -m evals.publish

It copies results; it never runs a case or computes a score of its own. The offline run is
read from ``evals/reports/latest.json``, the live runs from the unedited reports in
``docs/evaluations``.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from app.domain.enums import EvalGroup
from evals.model import CASES_DIR, GROUP_TITLES, load_cases

API_DIR = Path(__file__).resolve().parents[1]
ROOT = API_DIR.parents[1]
TARGET = ROOT / "apps" / "web" / "lib" / "eval-results.json"

_ROW = re.compile(r"^\| ([A-Z]{2}-\d+): .*?\| [A-E]\. [^|]+\| (\w+) \| (\d+)/(\d+) \| ?(.*?) ?\|$")


def _header(text: str, name: str) -> str:
    found = re.search(rf"^- {name}: (.+)$", text, re.MULTILINE)
    return found.group(1) if found else ""


def offline_run(path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    report = json.loads(path.read_text(encoding="utf-8"))
    results = {}
    for case in report["suites"]["mandatory"]["cases"]:
        failures = [a["detail"] for a in case["assertions"] if not a["passed"]]
        results[case["case_id"]] = {
            "status": case["status"],
            "passed": sum(a["passed"] for a in case["assertions"]),
            "total": len(case["assertions"]),
            "note": case["error"] or case["pending_reason"] or "; ".join(failures),
        }
    run = {
        "key": "offline",
        "label": "Offline rules",
        "model": report["settings"]["brain"],
        "commit": report["git_commit"][:7],
        "uncommitted": report["uncommitted_changes"],
        "started_at": report["started_at"],
    }
    return run, results


def live_run(path: Path, number: int) -> tuple[dict[str, Any], dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    mandatory = text.split("## Foundation suite")[0]
    results = {}
    for line in mandatory.splitlines():
        if row := _ROW.match(line):
            case_id, status, passed, total, note = row.groups()
            results[case_id] = {
                "status": status,
                "passed": int(passed),
                "total": int(total),
                "note": note,
            }
    commit = _header(text, "Commit")
    run = {
        "key": f"live-{number}",
        "label": f"Live run {number}",
        "model": re.sub(r".*\(model (.+)\)", r"\1", _header(text, "Mode")),
        "commit": commit.split("`")[1][:7] if "`" in commit else "",
        "uncommitted": "uncommitted" in commit,
        "started_at": _header(text, "Started"),
    }
    return run, results


def build(offline: Path, live: list[Path]) -> dict[str, Any]:
    runs = [offline_run(offline)]
    runs += [live_run(path, number) for number, path in enumerate(live, start=1)]
    cases = [
        {
            "id": case.id,
            "title": case.title,
            "group": case.group.value,
            "group_title": GROUP_TITLES[EvalGroup(case.group)],
            "results": {
                run["key"]: results[case.id] for run, results in runs if case.id in results
            },
        }
        for case in load_cases(CASES_DIR / "mandatory.yaml")
    ]
    return {"runs": [run for run, _ in runs], "cases": cases}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.publish", description=__doc__)
    parser.add_argument("--offline", type=Path, default=API_DIR / "evals/reports/latest.json")
    parser.add_argument("--out", type=Path, default=TARGET)
    args = parser.parse_args(argv)
    live = sorted((ROOT / "docs" / "evaluations").glob("live-run-*.md"))
    data = build(args.offline, live)
    args.out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(data['cases'])} cases, {len(data['runs'])} runs -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
