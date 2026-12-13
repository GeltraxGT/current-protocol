"""CLI / bench / SPEC tests for slice B.

Tolerant of core absence: the real-checkout tests assert refusal
(exit 2, no fabricated results) when current.core is missing and
success when it is present. Fake-core tests copy bin/current and
bench/bench.py into a temp tree so they behave identically either way.
"""

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "bin" / "current"
BENCH = REPO / "bench" / "bench.py"

FAKE_CORE = '''
SCENARIOS = ("favourable", "calm")
POLICIES = ("drift", "powered")


def run_benchmark(seeds=()):
    return {
        scenario: {
            policy: {"delivery_rate": 0.5, "seeds": list(seeds)}
            for policy in POLICIES
        }
        for scenario in SCENARIOS
    }


def run_demo():
    return {"demo": "fake core", "scenarios": list(SCENARIOS)}
'''


def core_present():
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    try:
        return importlib.util.find_spec("current.core") is not None
    except (ImportError, ValueError):
        return False


def run(args, cwd):
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, *map(str, args)],
        cwd=str(cwd), env=env, capture_output=True, text=True, timeout=120)


class TempTree:
    """A minimal checkout: bin/current + bench/bench.py (+ optional core)."""

    def __init__(self, core_source=None):
        self.dir = Path(tempfile.mkdtemp(prefix="current-protocol-test-"))
        (self.dir / "bin").mkdir()
        (self.dir / "bench").mkdir()
        shutil.copy(CLI, self.dir / "bin" / "current")
        shutil.copy(BENCH, self.dir / "bench" / "bench.py")
        if core_source is not None:
            package = self.dir / "current"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "core.py").write_text(core_source)

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def cli(self, *args):
        return run([self.dir / "bin" / "current", *args], self.dir)

    def bench(self, *args):
        return run([self.dir / "bench" / "bench.py", *args], self.dir)


class TestRealCheckout(unittest.TestCase):
    def test_cli_is_executable(self):
        mode = CLI.stat().st_mode
        self.assertTrue(mode & stat.S_IXUSR, "bin/current must be executable")

    def test_help(self):
        proc = run([CLI, "--help"], REPO)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for word in ("demo", "bench", "sim"):
            self.assertIn(word, proc.stdout)

    def test_no_subcommand_is_usage_error(self):
        proc = run([CLI], REPO)
        self.assertEqual(proc.returncode, 2)

    def test_unknown_subcommand_is_usage_error(self):
        proc = run([CLI, "teleport"], REPO)
        self.assertEqual(proc.returncode, 2)

    def test_spec_states_not_ietf_and_abuse_cases(self):
        spec = (REPO / "SPEC.md").read_text(encoding="utf-8")
        self.assertIn("not an IETF RFC", spec)
        for topic in ("gyre", "boundary", "conveyor", "survivorship",
                      "spoofing", "Gyre dumping", "free-rider",
                      "Why Powered Shipping Won"):
            self.assertIn(topic, spec)

    def test_core_dependent_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "results.json"
            if core_present():
                demo = run([CLI, "demo"], REPO)
                self.assertEqual(demo.returncode, 0, demo.stderr)
                sim = run([CLI, "sim", "--seed", "0"], REPO)
                self.assertEqual(sim.returncode, 0, sim.stderr)
                bench = run([CLI, "bench", "--seeds", "0",
                             "--output", output], REPO)
                self.assertEqual(bench.returncode, 0, bench.stderr)
                payload = json.loads(output.read_text())
                self.assertEqual(payload["seeds"], [0])
                self.assertIsInstance(payload["results"], dict)
                self.assertTrue(payload["results"])
            else:
                for args in (["demo"], ["sim"],
                             ["bench", "--output", str(output)]):
                    proc = run([CLI, *args], REPO)
                    self.assertEqual(proc.returncode, 2, args)
                    self.assertIn("current.core is not present", proc.stderr)
                self.assertFalse(output.exists(),
                                 "refusal must not write results")
                proc = run([BENCH, "--output", str(output)], REPO)
                self.assertEqual(proc.returncode, 2)
                self.assertIn("refusing", proc.stderr)
                self.assertFalse(output.exists())


class TestAbsentCore(unittest.TestCase):
    def setUp(self):
        self.tree = TempTree(core_source=None)
        self.addCleanup(self.tree.cleanup)

    def test_all_subcommands_refuse(self):
        for args in (["demo"], ["bench"], ["sim"]):
            proc = self.tree.cli(*args)
            self.assertEqual(proc.returncode, 2, args)
            self.assertIn("refusing", proc.stderr)

    def test_bench_refuses_and_writes_nothing(self):
        proc = self.tree.bench()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("refusing to run the benchmark", proc.stderr)
        self.assertFalse((self.tree.dir / "bench" / "results.json").exists())


class TestFakeCore(unittest.TestCase):
    def setUp(self):
        self.tree = TempTree(core_source=FAKE_CORE)
        self.addCleanup(self.tree.cleanup)

    def test_demo(self):
        proc = self.tree.cli("demo")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["demo"], "fake core")

    def test_bench_writes_results_json(self):
        proc = self.tree.bench("--seeds", "3,4")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(
            (self.tree.dir / "bench" / "results.json").read_text())
        self.assertEqual(payload["seeds"], [3, 4])
        metrics = payload["results"]["favourable"]["drift"]
        self.assertEqual(metrics["delivery_rate"], 0.5)
        self.assertEqual(metrics["seeds"], [3, 4])

    def test_cli_bench(self):
        output = self.tree.dir / "out.json"
        proc = self.tree.cli("bench", "--seeds", "7", "--output", output)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(output.read_text())["seeds"], [7])

    def test_sim_filters_scenario_and_policy(self):
        proc = self.tree.cli("sim", "--scenario", "calm",
                             "--policy", "powered", "--seed", "9")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["seed"], 9)
        self.assertEqual(list(payload["results"]), ["calm"])
        self.assertEqual(list(payload["results"]["calm"]), ["powered"])

    def test_sim_unknown_scenario_or_policy_is_usage_error(self):
        for args in (["sim", "--scenario", "nope"],
                     ["sim", "--policy", "nope"],
                     ["sim", "--seed", "notanint"],
                     ["bench", "--seeds", "a,b"]):
            proc = self.tree.cli(*args)
            self.assertEqual(proc.returncode, 2, args)


class TestBrokenCore(unittest.TestCase):
    def test_import_failure_is_runtime_error(self):
        tree = TempTree(core_source="raise RuntimeError('boom')\n")
        self.addCleanup(tree.cleanup)
        proc = tree.cli("demo")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("failed to import", proc.stderr)
        proc = tree.bench()
        self.assertEqual(proc.returncode, 1)
        self.assertFalse((tree.dir / "bench" / "results.json").exists())

    def test_missing_api_is_runtime_error(self):
        tree = TempTree(core_source="SCENARIOS = ()\nPOLICIES = ()\n")
        self.addCleanup(tree.cleanup)
        self.assertEqual(tree.cli("demo").returncode, 1)
        self.assertEqual(tree.bench().returncode, 1)
        self.assertFalse((tree.dir / "bench" / "results.json").exists())

    def test_benchmark_failure_writes_nothing(self):
        tree = TempTree(core_source=(
            "def run_benchmark(seeds=()):\n"
            "    raise RuntimeError('sim exploded')\n"))
        self.addCleanup(tree.cleanup)
        proc = tree.bench()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("sim exploded", proc.stderr)
        self.assertFalse((tree.dir / "bench" / "results.json").exists())


if __name__ == "__main__":
    unittest.main()
