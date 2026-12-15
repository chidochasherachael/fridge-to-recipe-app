"""Run the tests and say in plain words what passed, what failed and what it cost.

    uv run python scripts/fridge_test.py                       # offline tests (never call Claude)
    uv run python scripts/fridge_test.py --live                # live tests only, stop by $0.25
    uv run python scripts/fridge_test.py --live --only scan    # one live part: search or scan

The fridge-test skill (.claude/skills/fridge-test) runs this. Exit code: 0 all passed,
1 something failed, 2 the tests couldn't run (or the arguments were refused).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LIVE_CAP_USD = 0.25
LIVE_PARTS = {"search": "tests/test_search_live.py", "scan": "tests/test_scan_live.py"}
NO_KEY = "live test: no ANTHROPIC_API_KEY"


# --- the command line ---


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Fridge-to-Recipe's tests and report in plain words.")
    parser.add_argument("--live", action="store_true", help="run the live tests (they call Claude and cost money)")
    parser.add_argument("--cap", type=float, default=LIVE_CAP_USD, help=f"live spend cap in USD, at most {LIVE_CAP_USD}")
    parser.add_argument("--only", help=f"with --live, run one part: {', '.join(LIVE_PARTS)}")
    args = parser.parse_args(argv)
    if args.only and not args.live:
        parser.error("--only picks a live part, so it needs --live")
    if args.only and args.only not in LIVE_PARTS:
        parser.error(f"--only must be one of: {', '.join(LIVE_PARTS)}")
    if not 0 < args.cap <= LIVE_CAP_USD:
        parser.error(f"--cap must be more than 0 and at most {LIVE_CAP_USD}")
    return args


def pytest_command(args: argparse.Namespace, junit_path: str, spend_path: str) -> list[str]:
    cmd = [sys.executable, "-m", "pytest", "-q", f"--junitxml={junit_path}"]
    if args.live:
        cmd += ["-m", "live", "--live-cap", str(args.cap), "--live-report", spend_path]
        if args.only:
            cmd.append(LIVE_PARTS[args.only])
    return cmd


# --- reading the results ---


def readable(classname: str, name: str) -> str:
    """`tests.test_app`, `test_the_pantry_ticks…` → `app › the pantry ticks…`; a parameter id goes in brackets."""
    module = classname.rsplit(".", 1)[-1].removeprefix("test_").replace("_", " ")
    name, _, param = name.partition("[")
    text = name.removeprefix("test_").replace("_", " ")
    if param:
        text += f" ({param.rstrip(']').replace('-', ' ')})"
    return f"{module} › {text}"


def _first_line(element: ET.Element) -> str:
    text = element.get("message") or element.text or ""
    return text.strip().splitlines()[0] if text.strip() else "(no message)"


def _results(junit_path: Path):
    passed, failed, skipped = [], [], []
    for tc in ET.parse(junit_path).getroot().iter("testcase"):
        key = (tc.get("classname", ""), tc.get("name", ""))
        problem = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
        if problem is not None:
            failed.append((key, _first_line(problem)))
        elif tc.find("skipped") is not None:
            skipped.append((key, _first_line(tc.find("skipped"))))
        else:
            passed.append(key)
    return passed, failed, skipped


def _node_key(nodeid: str) -> tuple[str, str]:
    path, _, name = nodeid.partition("::")
    return path.removesuffix(".py").replace("/", "."), name


def exit_code(junit_path: Path) -> int:
    return 1 if _results(junit_path)[1] else 0


# --- the report ---


def report(junit_path: Path, spend_path: Path | None, live: bool = False, only: str | None = None) -> str:
    passed, failed, skipped = _results(junit_path)
    spend = None
    if spend_path is not None and Path(spend_path).exists():
        spend = json.loads(Path(spend_path).read_text(encoding="utf-8"))

    if live:
        cap = spend["cap_usd"] if spend else LIVE_CAP_USD
        label = f"Live tests{f', {only} only' if only else ''} (cap ${cap:.2f})"
    else:
        label = "Offline tests"
    out = [f"{label}: {len(passed)} passed, {len(failed)} failed, {len(skipped)} skipped."]

    if any(reason == NO_KEY for _, reason in skipped):
        out.append("Live tests skipped: no ANTHROPIC_API_KEY in .env (the fridge-setup skill sets it up).")

    if not live:
        out.append("Cost: $0.00 (offline tests never call Claude).")
    elif spend is None:
        out.append("Cost: unknown (no spend report was written).")
    elif not spend["calls"]:
        out.append("Cost: $0.00 (no Claude calls were made).")
    else:
        out.append(f"Cost: ${spend['spent_usd']:.4f} of the ${spend['cap_usd']:.2f} cap, "
                   f"over {len(spend['calls'])} Claude calls.")
        per_test: dict[tuple[str, str], float] = defaultdict(float)
        for call in spend["calls"]:
            per_test[_node_key(call["test"])] += call["cost_usd"]
        out += [f"- {readable(*key)}: ${cost:.4f}" for key, cost in per_test.items()]

    if failed:
        out += ["", f"Failed ({len(failed)}):"]
        for key, why in failed:
            out += [f"- {readable(*key)}", f"    {why}"]

    reasons = Counter(reason for _, reason in skipped if reason != NO_KEY)
    if reasons:
        out.append("")
        out += [f"Skipped ({n}): {reason}" for reason, n in reasons.items()]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    with tempfile.TemporaryDirectory() as tmp:
        junit_path, spend_path = Path(tmp) / "junit.xml", Path(tmp) / "spend.json"
        proc = subprocess.run(pytest_command(args, str(junit_path), str(spend_path)), cwd=REPO_ROOT,
                              capture_output=True, text=True, check=False)
        if not junit_path.exists():
            print("The tests couldn't run. What pytest said:")
            print((proc.stdout + proc.stderr).strip()[-2000:])
            return 2
        print(report(junit_path, spend_path if args.live else None, live=args.live, only=args.only))
        return exit_code(junit_path)


if __name__ == "__main__":
    raise SystemExit(main())
