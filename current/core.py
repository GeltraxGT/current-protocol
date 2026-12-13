"""Current Protocol core: deterministic seeded ocean-current routing simulation.

Research toy, Python standard library only.

Model
-----
A continuous 2-D ocean basin, ``[0, 100] x [0, 100]`` (abstract units; one
tick is one abstract time step).  The current field is analytic and composed
of four named features, each scaled (and, for ``shifting_currents``, moved /
oscillated) per scenario:

* **Subtropical gyre** -- clockwise tangential flow around a centre near
  (50, 55).  Speed is zero at the centre and at the rim (radius 38) and peaks
  in between, so a drifter released on the rim orbits rather than crossing.
* **Western boundary current** -- a narrow, fast northward jet near x = 15
  (Gaussian in x), the analogue of the Gulf Stream / Kuroshio.
* **Equatorial current** -- a westward band near y = 12 (Gaussian in y).
* **Deep conveyor lane** -- a slow eastward lane near y = 88 that exists only
  at drogue depth ``"deep"`` (the thermohaline conveyor analogue).  At depth
  the surface features are strongly damped; at the surface the conveyor is
  absent.  Choosing a drogue depth is therefore a real routing decision.

Policies (all run on identical seeded origin/destination traces)
------------------------------------------------------------------
``drift``          Release and ride the current only.  Chooses the drogue
                   depth (surface vs deep) whose forecast current at the
                   origin best aligns with the target direction.  Zero energy.
``drift_steer``    Drift plus small rudder corrections toward the target
                   (tiny thrust, tiny energy).
``powered``        Straight-line powered routing; ignores currents entirely
                   (not advected), full energy.
``powered_assist`` Powered, but replans its heading/thrust every tick over a
                   candidate set, scoring immediate progress, the alignment
                   of the current it would enter next (lookahead), and energy
                   cost.  Coasts when the current already carries it fast
                   enough; detours out of adverse lanes.
``gyre_hop``       Wait (only while a shifting field opposes release), power
                   at low thrust to a sampled entry point where the current
                   runs toward the target, drift that lane for free, then
                   power the final exit.  An ablation of pure drift: it pays
                   a little energy to choose *where* to drift.

Metrics and accounting
----------------------
Per scenario/policy: delivery rate within the horizon, mean/median transit
ticks **over delivered runs only** (survivorship: undelivered runs contribute
no transit time, which flatters policies that deliver rarely -- read transit
ticks together with delivery rate), mean energy units, mean distance
travelled, mean miss distance over undelivered runs only, and mean waiting
ticks.  Energy and distance are accumulated per tick from the actual thrust
and step length, so the accounting invariants in the tests hold by
construction.  Every policy in a scenario sees the same seeded traces; the
SHA-256 ``trace_digest`` in each metrics dict proves it.
"""

from __future__ import annotations

import hashlib
import math
import random
import statistics

__all__ = [
    "SCENARIOS",
    "POLICIES",
    "HORIZON",
    "DELIVERY_RADIUS",
    "current_field",
    "make_traces",
    "trace_digest",
    "simulate_one",
    "run_benchmark",
    "run_demo",
]

SCENARIOS = (
    "favourable",
    "adverse",
    "gyre_trap",
    "boundary_jet",
    "calm",
    "shifting_currents",
    "conveyor",
)

POLICIES = (
    "drift",
    "drift_steer",
    "powered",
    "powered_assist",
    "gyre_hop",
)

DOMAIN = 100.0          # basin is [0, DOMAIN] x [0, DOMAIN]
HORIZON = 500           # ticks; undelivered after this = missed
DELIVERY_RADIUS = 3.0   # within this distance of the target = delivered

# Base origin -> destination per scenario; seeded jitter is added per trace.
_ROUTES = {
    # Westward along the equatorial current: the ocean does the work.
    "favourable": ((80.0, 12.0), (20.0, 12.0)),
    # Eastward against the same current.
    "adverse": ((20.0, 12.0), (80.0, 12.0)),
    # Straight across the gyre centre: drift orbits the rim instead.
    "gyre_trap": ((20.0, 55.0), (80.0, 55.0)),
    # North along the western boundary jet.
    "boundary_jet": ((15.0, 15.0), (15.0, 85.0)),
    # Essentially no current anywhere: only thrust moves you.
    "calm": ((20.0, 50.0), (80.0, 50.0)),
    # Diagonal across a field whose gyre wanders and whose equatorial
    # current periodically reverses; timing the release matters.
    "shifting_currents": ((82.0, 12.0), (18.0, 82.0)),
    # East along the deep conveyor lane; the surface there drifts west.
    "conveyor": ((15.0, 88.0), (85.0, 88.0)),
}

# Per-scenario feature scales: gyre, boundary jet, equatorial, conveyor,
# plus a surface wind-drift (westward) used by the conveyor scenario.
_SCALES = {
    "favourable":       dict(gyre=0.7, jet=0.7, equatorial=1.0, conveyor=1.0, wind=0.0),
    "adverse":          dict(gyre=0.7, jet=0.7, equatorial=1.25, conveyor=1.0, wind=0.0),
    "gyre_trap":        dict(gyre=1.15, jet=0.4, equatorial=0.5, conveyor=1.0, wind=0.0),
    "boundary_jet":     dict(gyre=0.8, jet=1.2, equatorial=0.6, conveyor=1.0, wind=0.0),
    "calm":             dict(gyre=0.02, jet=0.02, equatorial=0.02, conveyor=0.02, wind=0.0),
    "shifting_currents": dict(gyre=1.0, jet=0.8, equatorial=1.0, conveyor=1.0, wind=0.0),
    "conveyor":         dict(gyre=0.15, jet=0.3, equatorial=0.4, conveyor=1.0, wind=0.28),
}

_GYRE_CENTRE = (50.0, 55.0)
_GYRE_RADIUS = 38.0
_GYRE_SPEED = 0.85
_JET_X = 15.0
_JET_SPEED = 1.15
_EQUATOR_Y = 12.0
_EQUATOR_SPEED = 0.95
_CONVEYOR_Y = 88.0
_CONVEYOR_SPEED = 0.5
_DEEP_DAMPING = 0.15  # surface features at drogue depth


def _check_scenario(scenario):
    if scenario not in _ROUTES:
        raise ValueError(f"unknown scenario {scenario!r}; expected one of {SCENARIOS}")


def _check_policy(policy):
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}; expected one of {POLICIES}")


def current_field(x, y, t=0, scenario="favourable", depth="surface"):
    """Analytic current velocity ``(u, v)`` at ``(x, y)`` on tick ``t``.

    ``depth`` is ``"surface"`` or ``"deep"``.  Pure and deterministic: the
    same arguments always give the same velocity, which is what makes the
    seeded traces comparable across policies.
    """
    _check_scenario(scenario)
    if depth not in ("surface", "deep"):
        raise ValueError(f"unknown depth {depth!r}; expected 'surface' or 'deep'")
    s = _SCALES[scenario]
    u = v = 0.0

    # --- subtropical gyre (clockwise tangential) ---
    cx, cy = _GYRE_CENTRE
    gyre_scale = s["gyre"]
    if scenario == "shifting_currents":
        cx += 10.0 * math.sin(t / 50.0)
        cy += 8.0 * math.cos(t / 60.0)
        gyre_scale *= 0.75 + 0.45 * math.sin(t / 45.0)
    dx, dy = x - cx, y - cy
    r = math.hypot(dx, dy)
    if 1e-9 < r < _GYRE_RADIUS:
        speed = _GYRE_SPEED * gyre_scale * math.sin(math.pi * r / _GYRE_RADIUS)
        # Clockwise tangential unit vector is (dy/r, -dx/r).
        u += speed * dy / r
        v += speed * -dx / r

    # --- western boundary current jet (northward, narrow in x) ---
    jet = _JET_SPEED * s["jet"] * math.exp(-(((x - _JET_X) / 4.0) ** 2))
    # Fade the jet out near the northern/southern walls.
    jet *= max(0.0, min(1.0, (y - 4.0) / 10.0, (96.0 - y) / 10.0))
    v += jet

    # --- equatorial current (westward band) ---
    eq_scale = s["equatorial"]
    if scenario == "shifting_currents":
        eq_scale *= math.cos(t / 35.0 + 2.2)  # starts reversed, rotates favourable, keeps reversing
    u -= _EQUATOR_SPEED * eq_scale * math.exp(-(((y - _EQUATOR_Y) / 5.0) ** 2))

    # --- shifting eddies: a wandering counter-rotating eddy pair ---
    if scenario == "shifting_currents":
        for phase, sign in ((0.0, 1.0), (2.4, -1.0)):
            ex = 50.0 + 26.0 * math.sin(t / 65.0 + phase)
            ey = 45.0 + 24.0 * math.cos(t / 55.0 + phase)
            edx, edy = x - ex, y - ey
            er = math.hypot(edx, edy)
            if 1e-9 < er < 22.0:
                espeed = sign * 0.55 * math.sin(math.pi * er / 22.0) * math.sin(t / 40.0 + phase)
                u += espeed * edy / er
                v += espeed * -edx / er

    if depth == "deep":
        u *= _DEEP_DAMPING
        v *= _DEEP_DAMPING
        # --- deep conveyor lane (slow, eastward, deep only) ---
        u += _CONVEYOR_SPEED * s["conveyor"] * math.exp(-(((y - _CONVEYOR_Y) / 5.0) ** 2))
    else:
        # Surface wind drift (westward), only where a scenario enables it.
        u -= s["wind"] * math.exp(-(((y - _CONVEYOR_Y) / 9.0) ** 2))

    return (u, v)


def make_traces(scenario, seeds):
    """Seeded origin/destination traces for a scenario.

    One trace per seed: the scenario's base route jittered by up to +-3 units
    per coordinate (clamped inside the basin).  Generated once per scenario
    and shared by every policy, so policy differences are never trace luck.
    """
    _check_scenario(scenario)
    (ox, oy), (dx, dy) = _ROUTES[scenario]
    traces = []
    for seed in seeds:
        rng = random.Random(f"current-protocol:{scenario}:{seed}")
        def jitter(base):
            return max(2.0, min(DOMAIN - 2.0, base + rng.uniform(-3.0, 3.0)))
        traces.append(((jitter(ox), jitter(oy)), (jitter(dx), jitter(dy))))
    return traces


def trace_digest(traces):
    """SHA-256 digest of a trace list; identical across policies by design."""
    payload = ";".join(
        f"{ox:.6f},{oy:.6f}->{dx:.6f},{dy:.6f}"
        for (ox, oy), (dx, dy) in traces
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Policy controllers.  Each returns (vx, vy, energy_cost, waiting) for a tick
# given the vessel state; simulate_one integrates and accounts.
# ---------------------------------------------------------------------------

def _unit(dx, dy):
    norm = math.hypot(dx, dy)
    if norm < 1e-12:
        return (0.0, 0.0)
    return (dx / norm, dy / norm)


def _choose_depth(scenario, origin, dest):
    """Drogue depth whose forecast current best serves the route.

    Scored by the best alignment with the target direction forecast at the
    origin over the next 150 ticks, so a shifting field that starts adverse
    but rotates favourable still selects the surface, while the conveyor
    lane (favourable only at depth, at every tick) selects deep.
    """
    ux, uy = _unit(dest[0] - origin[0], dest[1] - origin[1])
    best_depth, best_score = "surface", -math.inf
    for depth in ("surface", "deep"):
        score = max(
            current_field(origin[0], origin[1], t, scenario, depth)[0] * ux
            + current_field(origin[0], origin[1], t, scenario, depth)[1] * uy
            for t in range(0, 151, 10))
        if score > best_score:
            best_depth, best_score = depth, score
    return best_depth


class _Drift:
    def __init__(self, scenario, origin, dest, steer):
        self.scenario = scenario
        self.dest = dest
        self.steer = steer
        self.depth = _choose_depth(scenario, origin, dest)

    def step(self, x, y, t):
        u, v = current_field(x, y, t, self.scenario, self.depth)
        if not self.steer:
            return (u, v, 0.0, False)
        ux, uy = _unit(self.dest[0] - x, self.dest[1] - y)
        thrust = 0.3  # rudder / small sail trim
        return (u + thrust * ux, v + thrust * uy, 0.05, False)


class _Powered:
    """Straight-line powered routing; deliberately ignores the current."""

    SPEED = 1.2
    ENERGY_PER_TICK = 1.0

    def __init__(self, scenario, origin, dest):
        self.dest = dest

    def step(self, x, y, t):
        ux, uy = _unit(self.dest[0] - x, self.dest[1] - y)
        return (self.SPEED * ux, self.SPEED * uy, self.ENERGY_PER_TICK, False)


class _PoweredAssist:
    """Powered routing that plans around / rides the current field.

    Every tick it scores candidate (heading, thrust) pairs by immediate
    progress toward the target, plus the alignment of the current at a
    lookahead point (so it leaves adverse lanes and enters favourable ones),
    minus an energy penalty.  Thrust 0 (coasting) is always a candidate, so
    a favourable current is ridden for free.
    """

    MAX_THRUST = 0.95
    ENERGY_PER_THRUST = 1.0 / 1.2  # matches powered's energy per unit thrust
    _HEADINGS = 24
    _THRUSTS = (0.0, 0.3, 0.6, 0.95, 1.2)
    _LOOKAHEAD = 12.0

    def __init__(self, scenario, origin, dest):
        self.scenario = scenario
        self.dest = dest

    def step(self, x, y, t):
        tx, ty = _unit(self.dest[0] - x, self.dest[1] - y)
        cu, cv = current_field(x, y, t, self.scenario, "surface")
        dist = math.hypot(self.dest[0] - x, self.dest[1] - y)
        # Final approach: a stronger burn is available so an adverse lane
        # around the target can be punched through, and the lookahead bonus
        # fades out -- near the target, entering its lane is the point.
        thrusts = self._THRUSTS + (1.45,) if dist <= 15.0 else self._THRUSTS
        lookahead_weight = 0.8 * min(1.0, dist / 25.0)
        best = None
        for i in range(self._HEADINGS):
            angle = 2.0 * math.pi * i / self._HEADINGS
            hx, hy = math.cos(angle), math.sin(angle)
            for thrust in thrusts:
                vx, vy = cu + thrust * hx, cv + thrust * hy
                progress = vx * tx + vy * ty
                # Where would this choice put us, and what current runs there?
                lx = max(0.0, min(DOMAIN, x + vx * self._LOOKAHEAD))
                ly = max(0.0, min(DOMAIN, y + vy * self._LOOKAHEAD))
                lu, lv = current_field(lx, ly, t + int(self._LOOKAHEAD),
                                       self.scenario, "surface")
                lookahead_alignment = lu * tx + lv * ty
                energy = thrust * self.ENERGY_PER_THRUST
                score = (progress + lookahead_weight * lookahead_alignment
                         - 0.35 * energy)
                if best is None or score > best[0]:
                    best = (score, vx, vy, energy)
        _, vx, vy, energy = best
        return (vx, vy, energy, False)


class _GyreHop:
    """Wait / enter a favourable lane, drift it, then power the exit.

    Phases: ``wait`` (anchored, only while a shifting field opposes release;
    capped), ``enter`` (low thrust to a sampled entry point where the current
    runs toward the target), ``drift`` (current only), ``exit`` (low thrust
    to the target, with a stronger final burn when close against a current).
    Stall detection in every phase guarantees the state machine cannot hang:
    a phase that stops making progress falls through to ``exit``.
    """

    LITE_THRUST = 0.6
    LITE_ENERGY = 0.35
    EXIT_BURN_THRUST = 1.05
    EXIT_BURN_ENERGY = 0.9
    MAX_WAIT = 130

    def __init__(self, scenario, origin, dest):
        self.scenario = scenario
        self.origin = origin
        self.dest = dest
        self.depth = _choose_depth(scenario, origin, dest)
        self.entry = self._pick_entry(origin, dest)
        self.phase = "wait" if scenario == "shifting_currents" else (
            "enter" if self.entry is not None else "exit")
        self.phase_ticks = 0
        self.bad_alignment_ticks = 0

    def _pick_entry(self, origin, dest, t=0):
        """Sample the basin for a point whose current runs toward the target."""
        tx, ty = _unit(dest[0] - origin[0], dest[1] - origin[1])
        best, best_score = None, 0.35  # require a genuinely favourable lane
        step = 5.0
        gx = step
        while gx < DOMAIN:
            gy = step
            while gy < DOMAIN:
                cu, cv = current_field(gx, gy, t, self.scenario, self.depth)
                alignment = cu * tx + cv * ty
                score = (2.0 * alignment
                         - 0.02 * math.hypot(gx - origin[0], gy - origin[1])
                         - 0.01 * math.hypot(gx - dest[0], gy - dest[1]))
                if alignment > 0.35 and score > best_score:
                    best, best_score = (gx, gy), score
                gy += step
            gx += step
        return best

    def _lite_toward(self, x, y, t, target, burn=False):
        cu, cv = current_field(x, y, t, self.scenario, self.depth)
        ux, uy = _unit(target[0] - x, target[1] - y)
        if burn:
            thrust, energy = self.EXIT_BURN_THRUST, self.EXIT_BURN_ENERGY
        else:
            thrust, energy = self.LITE_THRUST, self.LITE_ENERGY
        return (cu + thrust * ux, cv + thrust * uy, energy, False)

    def step(self, x, y, t):
        self.phase_ticks += 1
        dist_dest = math.hypot(self.dest[0] - x, self.dest[1] - y)
        tx, ty = _unit(self.dest[0] - x, self.dest[1] - y)

        if self.phase == "wait":
            cu, cv = current_field(x, y, t, self.scenario, self.depth)
            if cu * tx + cv * ty > 0.1 or self.phase_ticks > self.MAX_WAIT:
                # The field moved while we waited: re-pick the entry lane
                # against the current field, not the release-time one.
                self.entry = self._pick_entry((x, y), self.dest, t=t)
                self.phase = "enter" if self.entry is not None else "exit"
                self.phase_ticks = 0
            else:
                return (0.0, 0.0, 0.0, True)  # anchored: waiting for the field

        if self.phase == "enter":
            if math.hypot(self.entry[0] - x, self.entry[1] - y) <= 4.0:
                self.phase, self.phase_ticks = "drift", 0
            elif self.phase_ticks > 160:
                self.phase, self.phase_ticks = "exit", 0
            else:
                return self._lite_toward(x, y, t, self.entry)

        if self.phase == "drift":
            cu, cv = current_field(x, y, t, self.scenario, self.depth)
            alignment = cu * tx + cv * ty
            self.bad_alignment_ticks = (
                self.bad_alignment_ticks + 1 if alignment < 0.0 else 0)
            stalled = math.hypot(cu, cv) < 0.05 and self.phase_ticks > 10
            if dist_dest <= 16.0 or self.bad_alignment_ticks >= 15 or stalled \
                    or self.phase_ticks > 320:
                self.phase, self.phase_ticks = "exit", 0
            else:
                return (cu, cv, 0.0, False)

        # exit phase
        return self._lite_toward(x, y, t, self.dest, burn=dist_dest <= 10.0)


def _make_controller(policy, scenario, origin, dest):
    if policy == "drift":
        return _Drift(scenario, origin, dest, steer=False)
    if policy == "drift_steer":
        return _Drift(scenario, origin, dest, steer=True)
    if policy == "powered":
        return _Powered(scenario, origin, dest)
    if policy == "powered_assist":
        return _PoweredAssist(scenario, origin, dest)
    if policy == "gyre_hop":
        return _GyreHop(scenario, origin, dest)
    raise ValueError(f"unknown policy {policy!r}; expected one of {POLICIES}")


def simulate_one(scenario, policy, origin, dest, horizon=HORIZON):
    """Simulate one vessel.  Returns a per-run accounting dict.

    Keys: ``delivered`` (bool), ``transit_ticks`` (int, or None if
    undelivered), ``energy``, ``distance``, ``miss_distance`` (final distance
    to target; <= DELIVERY_RADIUS iff delivered), ``waiting_ticks``.
    """
    _check_scenario(scenario)
    _check_policy(policy)
    controller = _make_controller(policy, scenario, origin, dest)
    x, y = float(origin[0]), float(origin[1])
    energy = distance = 0.0
    waiting = 0
    delivered = math.hypot(dest[0] - x, dest[1] - y) <= DELIVERY_RADIUS
    transit = 0 if delivered else None
    t = 0
    while not delivered and t < horizon:
        vx, vy, cost, is_waiting = controller.step(x, y, t)
        # Clamp to the basin (beaching): the step actually travelled is what
        # distance accounting charges for.
        nx = max(0.0, min(DOMAIN, x + vx))
        ny = max(0.0, min(DOMAIN, y + vy))
        distance += math.hypot(nx - x, ny - y)
        energy += cost
        waiting += 1 if is_waiting else 0
        x, y = nx, ny
        t += 1
        if math.hypot(dest[0] - x, dest[1] - y) <= DELIVERY_RADIUS:
            delivered, transit = True, t
    return {
        "delivered": delivered,
        "transit_ticks": transit,
        "energy": energy,
        "distance": distance,
        "miss_distance": math.hypot(dest[0] - x, dest[1] - y),
        "waiting_ticks": waiting,
    }


def _summarise(runs, digest):
    n = len(runs)
    delivered_runs = [r for r in runs if r["delivered"]]
    undelivered = [r for r in runs if not r["delivered"]]
    transits = [r["transit_ticks"] for r in delivered_runs]
    metrics = {
        "n": n,
        "delivered": len(delivered_runs),
        "delivery_rate": len(delivered_runs) / n if n else 0.0,
        # Delivered-only (survivorship): None when nothing was delivered.
        "mean_transit_ticks": statistics.fmean(transits) if transits else None,
        "median_transit_ticks": statistics.median(transits) if transits else None,
        "transit_ticks_basis": "delivered_only",
        "mean_energy": statistics.fmean(r["energy"] for r in runs) if n else 0.0,
        "mean_distance": statistics.fmean(r["distance"] for r in runs) if n else 0.0,
        # Undelivered-only: None when everything was delivered.
        "mean_miss_distance": (
            statistics.fmean(r["miss_distance"] for r in undelivered)
            if undelivered else None),
        "mean_waiting_ticks": (
            statistics.fmean(r["waiting_ticks"] for r in runs) if n else 0.0),
        "horizon": HORIZON,
        "trace_digest": digest,
    }
    # Short aliases for bench/CLI consumers.
    metrics["energy"] = metrics["mean_energy"]
    metrics["distance"] = metrics["mean_distance"]
    metrics["miss_distance"] = metrics["mean_miss_distance"]
    metrics["waiting_ticks"] = metrics["mean_waiting_ticks"]
    return metrics


def _normalise_seeds(seeds):
    if isinstance(seeds, int):
        if seeds < 0:
            raise ValueError("seeds count must be non-negative")
        return list(range(seeds))
    return list(seeds)


def run_benchmark(seeds=range(20)):
    """Run every policy on identical seeded traces for every scenario.

    ``seeds`` is an iterable of seed values (or an int count).  Returns
    ``{scenario: {policy: metrics}}`` -- see the module docstring for the
    metric definitions and the survivorship caveat on transit ticks.
    """
    seed_list = _normalise_seeds(seeds)
    results = {}
    for scenario in SCENARIOS:
        traces = make_traces(scenario, seed_list)
        digest = trace_digest(traces)
        results[scenario] = {}
        for policy in POLICIES:
            runs = [simulate_one(scenario, policy, origin, dest)
                    for origin, dest in traces]
            results[scenario][policy] = _summarise(runs, digest)
    return results


def run_demo():
    """Small benchmark (8 seeds) plus a human-readable summary.

    Returns ``{"summary": str, "benchmark": {...}}`` where the benchmark has
    the same shape as :func:`run_benchmark`.
    """
    benchmark = run_benchmark(seeds=range(8))
    lines = [
        "Current Protocol demo -- ocean-current routing, 8 seeded traces "
        "per scenario, identical traces across policies.",
        "Transit ticks are delivered-only (survivorship): read them with "
        "delivery rate.",
        "",
        f"{'scenario':<18} {'policy':<15} {'delivered':>9} {'mean ticks':>10} "
        f"{'energy':>8} {'distance':>9} {'miss':>7} {'wait':>6}",
    ]
    for scenario in SCENARIOS:
        for policy in POLICIES:
            m = benchmark[scenario][policy]
            ticks = (f"{m['mean_transit_ticks']:.1f}"
                     if m["mean_transit_ticks"] is not None else "-")
            miss = (f"{m['mean_miss_distance']:.1f}"
                    if m["mean_miss_distance"] is not None else "-")
            lines.append(
                f"{scenario:<18} {policy:<15} "
                f"{m['delivery_rate']:>9.2f} {ticks:>10} "
                f"{m['mean_energy']:>8.1f} {m['mean_distance']:>9.1f} "
                f"{miss:>7} {m['mean_waiting_ticks']:>6.1f}")
    lines += [
        "",
        "Drift is free but only where the ocean already goes your way; "
        "powered always arrives and always pays.  gyre_hop buys most of "
        "drift's saving with a little thrust spent choosing where to drift.",
    ]
    return {"summary": "\n".join(lines), "benchmark": benchmark}
