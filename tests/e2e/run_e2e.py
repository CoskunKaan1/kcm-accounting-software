"""CLI runner for the KCM Muhasebe opaque-box E2E test suite.

Usage:
    py tests/e2e/run_e2e.py --tier 1|2|3|4|all [-v] [--json-report <path>]
    py tests/e2e/run_e2e.py --self-test [-v] [--json-report <path>]

Exit codes:
    0: testsRun > 0 and failures == 0 and errors == 0 and skipped == 0
    1: any test failure, error, import error, or unexpected skip
    2: invalid CLI arguments or zero tests discovered
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import unittest
from typing import Any


E2E_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(E2E_DIR, "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TIER_MODULES: dict[str, list[str]] = {
    "1": ["tests.e2e.tier1_desktop", "tests.e2e.tier1_mobile"],
    "2": ["tests.e2e.tier2_desktop", "tests.e2e.tier2_mobile"],
    "3": ["tests.e2e.tier3_pairwise"],
    "4": ["tests.e2e.tier4_scenarios"],
}
TIER_MODULES["all"] = (
    TIER_MODULES["1"] + TIER_MODULES["2"] + TIER_MODULES["3"] + TIER_MODULES["4"]
)
SELFTEST_MODULES = ["tests.e2e.test_harness_selftest"]


class E2ETestResult(unittest.TextTestResult):
    def __init__(self, stream: Any, descriptions: bool, verbosity: int) -> None:
        super().__init__(stream, descriptions, verbosity)
        self.test_records: list[dict[str, Any]] = []
        self._start_times: dict[str, float] = {}

    def startTest(self, test: unittest.TestCase) -> None:
        self._start_times[test.id()] = time.perf_counter()
        super().startTest(test)

    def _record(self, test: unittest.TestCase, status: str, detail: str = "") -> None:
        elapsed = time.perf_counter() - self._start_times.get(test.id(), time.perf_counter())
        self.test_records.append(
            {
                "id": test.id(),
                "status": status,
                "duration_sec": round(elapsed, 4),
                "detail": detail,
            }
        )

    def addSuccess(self, test: unittest.TestCase) -> None:
        self._record(test, "passed")
        super().addSuccess(test)

    def addFailure(self, test: unittest.TestCase, err: Any) -> None:
        self._record(test, "failed", self._exc_info_to_string(err, test))
        super().addFailure(test, err)

    def addError(self, test: unittest.TestCase, err: Any) -> None:
        self._record(test, "error", self._exc_info_to_string(err, test))
        super().addError(test, err)

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        self._record(test, "skipped", reason)
        super().addSkip(test, reason)


class E2ETestRunner(unittest.TextTestRunner):
    resultclass = E2ETestResult


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_e2e.py",
        description="KCM Muhasebe E2E Test Suite Runner",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--tier",
        choices=["1", "2", "3", "4", "all"],
        help="Run E2E test tier(s) against real target implementations",
    )
    mode.add_argument(
        "--self-test",
        action="store_true",
        help="Verify E2E harness (MockTursoServer, fixtures, discovery >= 207, AST safety)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Verbose test output",
    )
    parser.add_argument(
        "--json-report",
        metavar="PATH",
        help="Write structured JSON test report to PATH",
    )
    return parser


def load_suite(module_names: list[str]) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for mod in module_names:
        suite.addTests(loader.loadTestsFromName(mod))
    return suite


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # argparse exits 2 on bad CLI args; preserve 2, or 0 on --help
        return 0 if exc.code == 0 else 2

    modules = SELFTEST_MODULES if args.self_test else TIER_MODULES[args.tier]
    verbosity = 2 if args.verbose else 1

    t0 = time.perf_counter()
    suite = load_suite(modules)
    discovered = suite.countTestCases()
    if discovered == 0:
        print("ERROR: Zero tests discovered.", file=sys.stderr)
        return 2

    runner = E2ETestRunner(verbosity=verbosity, stream=sys.stdout)
    result: E2ETestResult = runner.run(suite)  # type: ignore[assignment]
    elapsed_total = round(time.perf_counter() - t0, 3)

    passed_ok = (
        result.testsRun > 0
        and len(result.failures) == 0
        and len(result.errors) == 0
        and len(result.skipped) == 0
    )

    report = {
        "mode": "self-test" if args.self_test else f"tier-{args.tier}",
        "modules": modules,
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "passed": passed_ok,
        "duration_sec": elapsed_total,
        "records": getattr(result, "test_records", []),
    }

    if args.json_report:
        report_dir = os.path.dirname(os.path.abspath(args.json_report))
        if report_dir:
            os.makedirs(report_dir, exist_ok=True)
        with open(args.json_report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)

    if args.self_test:
        if passed_ok:
            print(
                "\nSELF-TEST PASSED (Harness Ready — Target M1-M4 Implementation NOT Tested)"
            )
            return 0
        print("\nSELF-TEST FAILED", file=sys.stderr)
        return 1

    if passed_ok:
        print(
            f"\nE2E PASSED: {result.testsRun} tests in {elapsed_total}s (0 failures, 0 errors, 0 skipped)"
        )
        return 0

    print(
        f"\nE2E FAILED: run={result.testsRun}, failures={len(result.failures)}, "
        f"errors={len(result.errors)}, skipped={len(result.skipped)}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
