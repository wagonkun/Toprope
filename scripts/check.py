"""Run every code quality check at the same time: `uv run scripts/check.py`."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

CHECKS = {
    "format": ["ruff", "format", "--check", "."],
    "lint": ["ruff", "check", "."],
    "types": ["ty", "check"],
    "imports": ["lint-imports"],
    "known vulnerabilities": [
        *["uv", "audit", "--frozen", "--quiet"],
        *["--preview-features", "audit-command"],
    ],
    "tests": ["pytest", "--cov", "--cov-fail-under=80", "--quiet"],
}
# The tools decide what the agent may touch, so every line of them must be tested.
SAFETY_COVERAGE = ["coverage", "report", "--include=src/toprope/tools/*", "--fail-under=100"]


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    """Run one check and keep its output, so parallel checks don't mix theirs."""
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )


def main() -> int:
    """Run the checks, print what failed and return the exit code."""
    with ThreadPoolExecutor() as pool:
        results = dict(zip(CHECKS, pool.map(run, CHECKS.values()), strict=True))
    results["safety coverage"] = run(SAFETY_COVERAGE)

    for name, result in results.items():
        print(f"{'ok  ' if result.returncode == 0 else 'FAIL'} {name}")
        if result.returncode != 0:
            print(result.stdout + result.stderr)
    return int(any(result.returncode != 0 for result in results.values()))


if __name__ == "__main__":
    sys.exit(main())
