#!/usr/bin/env python3
"""Benchmark runner for Current Protocol.

Imports ``run_benchmark`` from ``current.core`` and writes its result to
``bench/results.json``. If the core is absent this refuses with exit
code 2 and writes nothing: no fabricated results, ever (see SPEC.md
section 11).

Exit codes: 0 success, 2 usage error or refused run (core absent),
1 runtime failure (core present but broken/incompatible, or the
benchmark itself failed).

Usage:
    python3 bench/bench.py [--seeds 0,1,2,...] [--output PATH]
"""

import argparse
import importlib
import importlib.util
import json
import os
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SEEDS = list(range(10))
DEFAULT_OUTPUT = os.path.join(REPO_ROOT, "bench", "results.json")


class CoreAbsent(Exception):
    """current.core is not present; the run must be refused."""


class CoreBroken(Exception):
    """current.core is present but broken or incompatible."""


def load_core():
    """Import current.core, distinguishing absent from broken."""
    if REPO_ROOT not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    try:
        spec = importlib.util.find_spec("current.core")
    except (ImportError, ValueError) as exc:
        raise CoreAbsent(str(exc)) from exc
    if spec is None:
        raise CoreAbsent("no module named 'current.core'")
    try:
        return importlib.import_module("current.core")
    except Exception as exc:  # present but fails to import
        raise CoreBroken(f"current.core failed to import: {exc}") from exc


def parse_seeds(text):
    try:
        seeds = [int(part) for part in text.split(",") if part.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"seeds must be comma-separated integers, got {text!r}")
    if not seeds:
        raise argparse.ArgumentTypeError("seeds must not be empty")
    return seeds


def write_results(output_path, payload):
    """Write JSON atomically: no partial results file on failure."""
    directory = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp_path, output_path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def print_summary(results):
    for scenario in sorted(results):
        policies = results[scenario]
        if not isinstance(policies, dict):
            print(f"{scenario}: {policies!r}")
            continue
        for policy in sorted(policies):
            metrics = policies[policy]
            print(f"{scenario} / {policy}: "
                  f"{json.dumps(metrics, sort_keys=True, default=str)}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description="Run the Current Protocol benchmark via current.core.")
    parser.add_argument(
        "--seeds", type=parse_seeds, default=list(DEFAULT_SEEDS),
        metavar="N,N,...",
        help="comma-separated seeds (default: %(default)s)")
    parser.add_argument(
        "--output", default=DEFAULT_OUTPUT, metavar="PATH",
        help="where to write results JSON (default: bench/results.json)")
    args = parser.parse_args(argv)

    try:
        core = load_core()
    except CoreAbsent:
        print("error: current.core is not present in this checkout; "
              "refusing to run the benchmark or fabricate results. "
              "Merge the core slice first.", file=sys.stderr)
        return 2
    except CoreBroken as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    run_benchmark = getattr(core, "run_benchmark", None)
    if not callable(run_benchmark):
        print("error: current.core has no callable run_benchmark; "
              "core is incompatible with the contract.", file=sys.stderr)
        return 1

    try:
        results = run_benchmark(seeds=args.seeds)
    except Exception as exc:
        print(f"error: run_benchmark failed: {exc}", file=sys.stderr)
        return 1
    if not isinstance(results, dict):
        print("error: run_benchmark did not return a dict "
              "{scenario: {policy: {metrics}}}; refusing to write it.",
              file=sys.stderr)
        return 1

    payload = {"seeds": args.seeds, "results": results}
    try:
        write_results(args.output, payload)
    except (OSError, TypeError, ValueError) as exc:
        print(f"error: could not write results: {exc}", file=sys.stderr)
        return 1

    print_summary(results)
    print(f"wrote {args.output} (seeds={args.seeds})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
