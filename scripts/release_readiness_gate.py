"""CLI entrypoint for Phase 35 Release Acceptance Gate verification."""

from __future__ import annotations

import json
import sys

from ireceptionist.release_gates import evaluate_release_gates


def main() -> int:
    report = evaluate_release_gates(close_pools=True)
    print(json.dumps(report, indent=2))
    return 0 if report["gates"]["A"]["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
