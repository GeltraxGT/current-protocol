"""Tests for current.core (slice A).

Ordering assertions are sanity checks on the model's intended physics, not
tuned-to-pass snapshots: powered must deliver in calm water, drift must be
free, an adverse current must hurt drift, and so on.  Exact-value assertions
are reserved for determinism and accounting invariants.
"""

import math
import unittest

from current import POLICIES, SCENARIOS, run_benchmark, run_demo
from current.core import (
    DELIVERY_RADIUS,
    HORIZON,
    current_field,
    make_traces,
    simulate_one,
    trace_digest,
)


class TestConstantsAndShape(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = run_benchmark(seeds=range(4))

    def test_scenarios_exact(self):
        self.assertEqual(
            SCENARIOS,
            ("favourable", "adverse", "gyre_trap", "boundary_jet", "calm",
             "shifting_currents", "conveyor"))

    def test_policies_exact(self):
        self.assertEqual(
            POLICIES,
            ("drift", "drift_steer", "powered", "powered_assist", "gyre_hop"))

    def test_benchmark_shape(self):
        self.assertEqual(set(self.bench), set(SCENARIOS))
        for scenario in SCENARIOS:
            self.assertEqual(set(self.bench[scenario]), set(POLICIES))
            for policy in POLICIES:
                m = self.bench[scenario][policy]
                for key in ("delivery_rate", "mean_transit_ticks",
                            "median_transit_ticks", "mean_energy",
                            "mean_distance", "mean_miss_distance",
                            "mean_waiting_ticks", "n", "delivered",
                            "trace_digest"):
                    self.assertIn(key, m, f"{scenario}/{policy} missing {key}")
                self.assertEqual(m["n"], 4)
                self.assertEqual(m["transit_ticks_basis"], "delivered_only")

    def test_seeds_int_count_accepted(self):
        bench = run_benchmark(seeds=2)
        self.assertEqual(bench["calm"]["powered"]["n"], 2)

    def test_unknown_scenario_and_policy_rejected(self):
        with self.assertRaises(ValueError):
            simulate_one("nowhere", "drift", (0, 0), (10, 10))
        with self.assertRaises(ValueError):
            simulate_one("calm", "teleport", (0, 0), (10, 10))
        with self.assertRaises(ValueError):
            current_field(50, 50, 0, "calm", "midwater")


class TestDeterminismAndTraces(unittest.TestCase):
    def test_benchmark_deterministic(self):
        first = run_benchmark(seeds=range(3))
        second = run_benchmark(seeds=range(3))
        self.assertEqual(first, second)

    def test_traces_deterministic_and_seed_sensitive(self):
        self.assertEqual(make_traces("favourable", range(5)),
                         make_traces("favourable", range(5)))
        self.assertNotEqual(make_traces("favourable", range(5)),
                            make_traces("favourable", range(5, 10)))

    def test_identical_traces_across_policies(self):
        bench = run_benchmark(seeds=range(3))
        for scenario in SCENARIOS:
            digests = {bench[scenario][p]["trace_digest"] for p in POLICIES}
            self.assertEqual(len(digests), 1, scenario)
            expected = trace_digest(make_traces(scenario, range(3)))
            self.assertEqual(digests.pop(), expected)

    def test_trace_digest_changes_with_seeds(self):
        self.assertNotEqual(trace_digest(make_traces("calm", range(3))),
                            trace_digest(make_traces("calm", range(3, 6))))

    def test_traces_inside_basin(self):
        for scenario in SCENARIOS:
            for origin, dest in make_traces(scenario, range(10)):
                for x, y in (origin, dest):
                    self.assertTrue(0.0 <= x <= 100.0)
                    self.assertTrue(0.0 <= y <= 100.0)

    def test_field_deterministic(self):
        for scenario in SCENARIOS:
            self.assertEqual(current_field(30, 40, 17, scenario),
                             current_field(30, 40, 17, scenario))


class TestFieldPhysics(unittest.TestCase):
    def test_equatorial_current_runs_west(self):
        u, _ = current_field(60, 12, 0, "favourable")
        self.assertLess(u, -0.5)

    def test_boundary_jet_runs_north_and_is_narrow(self):
        _, v_jet = current_field(15, 50, 0, "boundary_jet")
        _, v_away = current_field(45, 50, 0, "boundary_jet")
        self.assertGreater(v_jet, 0.8)
        self.assertLess(abs(v_away), abs(v_jet) * 0.5)

    def test_gyre_is_clockwise_and_calm_at_centre(self):
        # North of the centre a clockwise gyre runs east; south of it, west.
        u_north, _ = current_field(50, 80, 0, "gyre_trap")
        u_south, _ = current_field(50, 30, 0, "gyre_trap")
        self.assertGreater(u_north, 0.2)
        self.assertLess(u_south, -0.2)
        u_c, v_c = current_field(50, 55, 0, "gyre_trap")
        self.assertLess(math.hypot(u_c, v_c), 0.05)

    def test_conveyor_only_at_depth(self):
        u_surface, _ = current_field(50, 88, 0, "conveyor", "surface")
        u_deep, _ = current_field(50, 88, 0, "conveyor", "deep")
        self.assertLess(u_surface, 0.0)       # surface wind drift is westward
        self.assertGreater(u_deep, 0.35)     # deep lane runs east

    def test_calm_is_calm(self):
        for x, y in ((15, 50), (50, 12), (50, 80), (80, 88)):
            u, v = current_field(x, y, 0, "calm")
            self.assertLess(math.hypot(u, v), 0.05)

    def test_shifting_field_actually_shifts(self):
        early = current_field(82, 12, 0, "shifting_currents")
        later = current_field(82, 12, 140, "shifting_currents")
        self.assertNotEqual(early, later)
        # The equatorial band starts reversed (eastward) and rotates westward.
        self.assertGreater(early[0], 0.0)
        self.assertLess(later[0], 0.0)


class TestAccountingInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = run_benchmark(seeds=range(4))

    def test_metric_ranges(self):
        for scenario in SCENARIOS:
            for policy in POLICIES:
                m = self.bench[scenario][policy]
                self.assertTrue(0.0 <= m["delivery_rate"] <= 1.0)
                self.assertEqual(m["delivered"],
                                 round(m["delivery_rate"] * m["n"]))
                self.assertGreaterEqual(m["mean_energy"], 0.0)
                self.assertGreaterEqual(m["mean_distance"], 0.0)
                self.assertGreaterEqual(m["mean_waiting_ticks"], 0.0)
                self.assertLessEqual(m["mean_waiting_ticks"], HORIZON)
                if m["delivered"] == 0:
                    self.assertIsNone(m["mean_transit_ticks"])
                    self.assertIsNone(m["median_transit_ticks"])
                    self.assertIsNotNone(m["mean_miss_distance"])
                if m["delivered"] == m["n"]:
                    self.assertIsNone(m["mean_miss_distance"])
                if m["mean_transit_ticks"] is not None:
                    self.assertTrue(0 < m["mean_transit_ticks"] <= HORIZON)
                    self.assertTrue(0 < m["median_transit_ticks"] <= HORIZON)
                if m["mean_miss_distance"] is not None:
                    # Undelivered means never inside the delivery radius.
                    self.assertGreater(m["mean_miss_distance"], DELIVERY_RADIUS)

    def test_aliases_match_canonical(self):
        m = self.bench["favourable"]["powered"]
        self.assertEqual(m["energy"], m["mean_energy"])
        self.assertEqual(m["distance"], m["mean_distance"])
        self.assertEqual(m["miss_distance"], m["mean_miss_distance"])
        self.assertEqual(m["waiting_ticks"], m["mean_waiting_ticks"])

    def test_per_run_invariants(self):
        for scenario in SCENARIOS:
            origin, dest = make_traces(scenario, [0])[0]
            straight = math.hypot(dest[0] - origin[0], dest[1] - origin[1])
            for policy in POLICIES:
                run = simulate_one(scenario, policy, origin, dest)
                self.assertGreaterEqual(run["energy"], 0.0)
                self.assertGreaterEqual(run["distance"], 0.0)
                self.assertGreaterEqual(run["waiting_ticks"], 0)
                if run["delivered"]:
                    self.assertLessEqual(run["miss_distance"], DELIVERY_RADIUS)
                    self.assertTrue(0 <= run["transit_ticks"] <= HORIZON)
                    self.assertLessEqual(run["waiting_ticks"],
                                         run["transit_ticks"])
                    # Cannot travel less than the straight line minus the
                    # delivery radius.
                    self.assertGreaterEqual(
                        run["distance"], straight - DELIVERY_RADIUS - 1e-9)
                else:
                    self.assertIsNone(run["transit_ticks"])
                    self.assertGreater(run["miss_distance"], DELIVERY_RADIUS)

    def test_drift_is_free_everywhere(self):
        for scenario in SCENARIOS:
            self.assertEqual(self.bench[scenario]["drift"]["mean_energy"], 0.0)

    def test_powered_energy_equals_ticks(self):
        # Powered burns exactly 1 energy unit per tick by construction.
        run = simulate_one("calm", "powered", (20, 50), (80, 50))
        self.assertTrue(run["delivered"])
        self.assertEqual(run["energy"], float(run["transit_ticks"]))

    def test_already_at_target(self):
        run = simulate_one("calm", "drift", (50, 50), (51, 50))
        self.assertTrue(run["delivered"])
        self.assertEqual(run["transit_ticks"], 0)
        self.assertEqual(run["energy"], 0.0)
        self.assertEqual(run["distance"], 0.0)


class TestPolicyOrdering(unittest.TestCase):
    """Sanity ordering: the physics must reward and punish the right policies."""

    @classmethod
    def setUpClass(cls):
        cls.bench = run_benchmark(seeds=range(6))

    def test_powered_delivers_in_calm_drift_does_not(self):
        self.assertEqual(self.bench["calm"]["powered"]["delivery_rate"], 1.0)
        self.assertEqual(self.bench["calm"]["drift"]["delivery_rate"], 0.0)
        self.assertIsNone(self.bench["calm"]["drift"]["mean_transit_ticks"])

    def test_powered_delivers_everywhere(self):
        for scenario in SCENARIOS:
            self.assertEqual(
                self.bench[scenario]["powered"]["delivery_rate"], 1.0, scenario)

    def test_adverse_hurts_drift(self):
        favourable = self.bench["favourable"]["drift"]["delivery_rate"]
        adverse = self.bench["adverse"]["drift"]["delivery_rate"]
        self.assertGreater(favourable, adverse)
        self.assertEqual(adverse, 0.0)

    def test_drift_cheap_where_it_works(self):
        drift = self.bench["favourable"]["drift"]
        powered = self.bench["favourable"]["powered"]
        self.assertGreater(drift["delivery_rate"], 0.0)
        self.assertLess(drift["mean_energy"], powered["mean_energy"])

    def test_steering_helps_drift(self):
        for scenario in ("favourable", "boundary_jet", "conveyor"):
            self.assertGreaterEqual(
                self.bench[scenario]["drift_steer"]["delivery_rate"],
                self.bench[scenario]["drift"]["delivery_rate"], scenario)
        # ...at a small but nonzero energy cost, far below powered.
        steer = self.bench["favourable"]["drift_steer"]
        self.assertGreater(steer["mean_energy"], 0.0)
        self.assertLess(steer["mean_energy"],
                        self.bench["favourable"]["powered"]["mean_energy"] * 0.25)

    def test_assist_beats_powered_on_energy_where_current_helps(self):
        for scenario in ("favourable", "boundary_jet"):
            assist = self.bench[scenario]["powered_assist"]
            powered = self.bench[scenario]["powered"]
            self.assertEqual(assist["delivery_rate"], 1.0, scenario)
            self.assertLess(assist["mean_energy"], powered["mean_energy"],
                            scenario)
            self.assertLess(assist["mean_transit_ticks"],
                            powered["mean_transit_ticks"], scenario)

    def test_assist_still_delivers_adverse(self):
        # It detours out of the adverse lane and burns for the final approach;
        # delivery is what matters here, the energy bill is an honest loss.
        self.assertEqual(
            self.bench["adverse"]["powered_assist"]["delivery_rate"], 1.0)

    def test_gyre_trap_traps_drift_not_powered(self):
        self.assertLess(self.bench["gyre_trap"]["drift"]["delivery_rate"], 1.0)
        self.assertGreater(
            self.bench["gyre_trap"]["drift"]["mean_distance"],
            self.bench["gyre_trap"]["powered"]["mean_distance"])

    def test_gyre_hop_delivers_everywhere_cheaper_than_powered(self):
        for scenario in SCENARIOS:
            hop = self.bench[scenario]["gyre_hop"]
            self.assertEqual(hop["delivery_rate"], 1.0, scenario)
        for scenario in ("favourable", "boundary_jet", "conveyor", "calm"):
            self.assertLess(
                self.bench[scenario]["gyre_hop"]["mean_energy"],
                self.bench[scenario]["powered"]["mean_energy"], scenario)

    def test_waiting_happens_only_for_gyre_hop_in_shifting(self):
        self.assertGreater(
            self.bench["shifting_currents"]["gyre_hop"]["mean_waiting_ticks"],
            0.0)
        for scenario in SCENARIOS:
            for policy in POLICIES:
                if (scenario, policy) == ("shifting_currents", "gyre_hop"):
                    continue
                self.assertEqual(
                    self.bench[scenario][policy]["mean_waiting_ticks"], 0.0,
                    f"{scenario}/{policy}")

    def test_conveyor_drift_rides_deep_lane(self):
        # Surface drift at the conveyor latitude runs west (away from the
        # target); delivery at zero energy proves the drogue went deep.
        drift = self.bench["conveyor"]["drift"]
        self.assertGreater(drift["delivery_rate"], 0.0)
        self.assertEqual(drift["mean_energy"], 0.0)
        self.assertGreater(drift["mean_transit_ticks"],
                           self.bench["conveyor"]["powered"]
                           ["mean_transit_ticks"])


class TestDemo(unittest.TestCase):
    def test_run_demo(self):
        demo = run_demo()
        self.assertIn("summary", demo)
        self.assertIn("benchmark", demo)
        self.assertIn("favourable", demo["summary"])
        self.assertIn("delivered-only", demo["summary"])
        self.assertEqual(set(demo["benchmark"]), set(SCENARIOS))


if __name__ == "__main__":
    unittest.main()
