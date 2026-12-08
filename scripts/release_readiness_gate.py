"""Evaluate the selected release gate's commit-bound evidence."""

from __future__ import annotations

import argparse
import json
import sys

from ireceptionist.release_gates import evaluate_release_gates


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gate", choices=("A", "B", "C", "D"), default="A")
    args = parser.parse_args()
    report = evaluate_release_gates(close_pools=True)
    print(json.dumps(report, indent=2))
    return 0 if report["gates"][args.gate]["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
