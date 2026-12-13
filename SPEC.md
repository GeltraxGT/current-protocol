# Current Protocol — Specification

```text
Independent research toy specification
Category: Informational (in the loose, non-IETF sense)
Status: Draft, unversioned, no standards standing
```

## Status of This Memo

This document is written in an RFC-like style for readability. It is
**not an IETF RFC**, has not been reviewed or published by the IETF, the
RFC Editor, or any standards body, has no RFC number, and creates no
interoperability obligation for anyone. The words "RFC-style" in this
repository describe the layout of this document and nothing else.

This is a research toy: a small, deterministic simulation of ocean
current routing (gyres, boundary currents, drift bottles, and the
thermohaline conveyor) benchmarked against powered routing. It models
the question "how much transport can you get for free if you are willing
to wait?" It is not a navigation system, not a shipping proposal, and
not safe to use for routing real vessels or real objects at sea.

## Abstract

A carrier released into an ocean current field is transported without
propulsion energy, at the cost of time, control, and delivery
certainty. This specification defines a two-dimensional analytic
current-field model, five routing policies ranging from pure drift to
fully powered transit, release/wait semantics, energy accounting rules,
and measurement rules (including survivorship handling) for comparing
them on identical seeded origin/destination traces. It also describes
abuse cases — forecast lying and current spoofing, gyre dumping, and
free-rider congestion — and states the honest limits of the model,
including why powered shipping won in the real world.

## Table of Contents

1. Introduction
2. Conventions and Terminology
3. The Current-Field Model
4. Carriers and Policies
5. Release and Wait Semantics
6. Energy Accounting
7. Measurement Rules
8. Abuse and Security Considerations
9. Honest Limits
10. Why Powered Shipping Won
11. Command-Line and Benchmark Behaviour
12. IANA Considerations
13. References

## 1. Introduction

Ocean currents move enormous volumes of water whether anyone uses them
or not. A subtropical gyre circulates surface water around a basin; a
western boundary current (the Gulf Stream and Kuroshio are the famous
examples) concentrates that return flow into a fast, narrow jet; deep
water creeps along the thermohaline conveyor on timescales of centuries
to a millennium. Drift bottles released into these flows have been used
for centuries to map them, precisely because they go where the water
goes and ask for nothing.

That suggests a transport bargain: surrender schedule and steering, and
propulsion is free. This protocol explores that bargain in simulation,
and — just as importantly — measures where the bargain is bad. Pure
drift is expected to lose, often badly, on delivery rate and transit
time. Publishing those losses is part of the exercise.

## 2. Conventions and Terminology

The key words "MUST", "MUST NOT", "REQUIRED", "SHOULD", "SHOULD NOT",
and "MAY" in this document are to be interpreted as in RFC 2119 /
RFC 8174 when, and only when, they appear in all capitals. (Citing
those documents does not make this one an RFC; see the Status section.)

- **Carrier**: the simulated object being transported — a drift bottle,
  a drogued drifter, or a powered vessel, depending on policy.
- **Current field**: a function from position (and, in some scenarios,
  time) to a water velocity vector.
- **Tick**: one discrete simulation step. Ticks are the unit of transit
  time and waiting time. A tick has no fixed real-world duration; any
  mapping to hours or days is illustrative only.
- **Horizon**: the maximum number of ticks a run is allowed. A carrier
  not delivered within the horizon is undelivered, full stop.
- **Trace**: one seeded origin/destination pair (plus any seeded
  perturbations). Policies being compared MUST be run on identical
  traces.
- **Delivery**: the carrier coming within the implementation's capture
  radius of its destination within the horizon.
- **Waiting**: ticks spent deliberately not released, or held at a
  release point, in order to enter a favourable flow. Waiting is part
  of transit, not an exemption from it (Section 5).
- **Energy unit**: an abstract accounting unit for propulsion and
  steering effort (Section 6). It is not a joule and MUST NOT be
  presented as one.

## 3. The Current-Field Model

### 3.1 General shape

The ocean is a two-dimensional grid. The current field is analytic: it
is computed from closed-form components rather than from oceanographic
data, so that runs are deterministic, seeded, and reproducible on any
machine with no external inputs. The field at a point is the sum of the
components below, modified by the scenario (Section 3.6). Numeric
parameters (grid size, component strengths, capture radius, horizon)
are defined by the implementation; this specification defines the
components and their semantics, and an implementation MUST document
its parameter values where its results are reported.

### 3.2 Subtropical gyre

A gyre is a broad, slow, closed circulation around a basin centre:
water flows around the centre rather than across it. A carrier inside
a gyre is transported along the circulation and can orbit the centre
repeatedly without approaching a destination on the far side. The gyre
interior is therefore both a highway (along the rim, in the direction
of circulation) and a trap (for destinations across the centre, or for
carriers that cannot exit). Implementations MUST include a scenario
that exposes the trap (see `gyre_trap`, Section 3.6) rather than only
scenarios where the gyre helps.

### 3.3 Western boundary current

The return flow of a gyre is not symmetric: it concentrates into a
narrow, fast jet along the western boundary of the basin. This
boundary current is the fastest surface transport in the model and the
most valuable flow to ride — and the easiest to miss, because it is
narrow. Entering it, staying in it, and exiting it near the
destination are the core skills of the `gyre_hop` and
`powered_assist` policies. A carrier that enters the jet at the wrong
place may be carried far past its destination with no cheap way back.

### 3.4 Equatorial current

A broad zonal (east–west) flow near the equator provides steady,
moderate transport in one direction across the basin. It rewards
destinations aligned with it and penalises destinations against it,
which is what the `favourable` and `adverse` scenarios contrast.

### 3.5 Deep conveyor lane

Below the surface, the thermohaline conveyor moves deep water slowly
and persistently. In the model this is a slow, steady lane available
to a carrier that chooses a deep drogue: weak transport, but steady,
and largely decoupled from surface eddies. The real conveyor operates
on timescales of centuries; the model compresses this beyond
recognition, and results from the `conveyor` scenario MUST be reported
as a statement about the model's lane, not about the real ocean. The
honest point of the lane is the trade it offers: certainty and zero
propulsion in exchange for extreme slowness.

### 3.6 Scenarios

An implementation MUST provide at least these scenarios, under these
names, so that benchmark results are comparable:

- `favourable` — currents broadly aligned with the desired transport.
- `adverse` — currents broadly opposed to it.
- `gyre_trap` — destination across the gyre centre from the origin.
- `boundary_jet` — transport dominated by the western boundary
  current.
- `calm` — weak currents everywhere; drift should mostly fail, and
  that failure is a result, not a bug.
- `shifting_currents` — the field rotates or develops eddies over
  time, so a plan made at release decays.
- `conveyor` — the slow deep lane versus the surface field.

Seasonal or eddy perturbation MAY be applied per scenario; when it is,
it MUST be seeded and therefore identical across policies.

## 4. Carriers and Policies

An implementation MUST provide at least these policies, under these
names:

- `drift` — release and ride. Current only; no propulsion, no
  steering. The carrier MAY choose a drogue depth at release (surface
  versus conveyor lane); after release it has no decisions.
- `drift_steer` — drift plus small rudder corrections toward the
  target, at tiny energy cost. This tests how much a little control
  authority buys.
- `powered` — straight-line powered routing that ignores currents and
  pays full energy. This is the control group: what certainty costs.
- `powered_assist` — powered, but route-planned to ride favourable
  currents and avoid adverse ones. This is what real weather routing
  already does, and it is expected to be the strongest policy overall.
- `gyre_hop` — wait for, enter, or position for a gyre or boundary
  current, ride it, and exit near the target. This is an ablation of
  pure drift: it isolates the value of choosing *when and where* to
  enter the flow.

All policies in a comparison MUST face identical seeded traces
(Section 7). A policy MUST NOT be given information another policy is
denied (for example, the future state of a shifting field) unless that
asymmetry is itself the subject of the experiment and is stated.

## 5. Release and Wait Semantics

Waiting is a legitimate strategy — releasing into a jet at the right
moment beats releasing immediately into slack water — but it is not
free, and the accounting MUST NOT pretend otherwise.

- The clock starts at the release decision, not at the moment the
  carrier enters moving water. Deliberate waiting counts toward
  transit ticks and toward the horizon.
- Waiting time MUST also be reported separately, so a reader can see
  how much of a transit was spent waiting for the ocean rather than
  moving with it.
- A policy that waits forever has not found a loophole; it has failed
  to deliver within the horizon, and MUST be scored as undelivered.
- Repositioning before release (for example, carrying the bottle to a
  better release point) is not waiting; if an implementation allows
  it, its energy and time MUST be charged to the policy.

## 6. Energy Accounting

- `drift` spends zero propulsion energy. That is the whole appeal, and
  it MUST be stated precisely: zero *propulsion* energy inside the
  model. The model does not charge for manufacturing the carrier,
  transporting it to the release point, sensing, communications, or
  recovery at the destination, and reports MUST NOT describe drift as
  "zero cost" without that qualification.
- `drift_steer` pays a small energy cost per correction. Corrections
  MUST be charged whether or not they help.
- `powered` pays full propulsion energy for its route, regardless of
  whether the current happens to help or hinder; it ignores currents
  by definition.
- `powered_assist` pays propulsion energy for its planned route, so
  riding a favourable current shows up as reduced energy, reduced
  time, or both — the accounting MUST make which one visible.
- `gyre_hop` pays whatever its positioning and exit manoeuvres cost,
  plus its waiting time (Section 5). Waiting is charged in ticks, not
  energy, and the two MUST NOT be silently converted into each other.
- Energy, time, and delivery are separate axes. An implementation MUST
  NOT collapse them into a single score unless the weighting is stated
  alongside the score.

## 7. Measurement Rules

These rules exist because drift benchmarks are easy to rig, usually by
accident.

- **Identical traces.** Every policy in a comparison MUST run on the
  same seeded origin/destination traces. An implementation SHOULD
  expose a trace digest so a reader can verify the traces matched.
- **Delivery rate first.** The headline metric is the fraction of
  traces delivered within the horizon. Transit-time statistics are
  meaningless without it.
- **Survivorship.** Mean and median transit ticks are computed over
  delivered carriers only, because undelivered carriers have no
  transit time. This is survivorship bias by construction: a policy
  that delivers only its easiest 10% of traces can show a beautiful
  mean transit time. Therefore transit statistics MUST always be
  reported together with the delivery rate and with the mean miss
  distance of undelivered carriers, and MUST NOT be compared across
  policies with materially different delivery rates without saying so.
- **Censoring.** The horizon censors slow deliveries. The horizon MUST
  be stated wherever delivery rates are reported, and a policy that
  "would have arrived eventually" is undelivered.
- **Distance and waiting.** Distance travelled and waiting time MUST
  be reported per policy/scenario, so that a fast delivery achieved by
  an enormous detour, or a cheap one achieved by waiting most of the
  horizon, is visible as such.
- **Seeds.** The seed set MUST be stated and MUST NOT be cherry-picked
  after seeing results. Changing seeds between policies invalidates
  the comparison.
- **Losses.** Scenarios where drift (or any favoured policy) loses
  MUST be reported with the same prominence as scenarios where it
  wins. In `calm` and `adverse`, drift losing is the expected,
  publishable result.

## 8. Abuse and Security Considerations

This is a simulation, but the strategies it models have real-world
analogues, and the specification names the abuses rather than leaving
them as exercises.

### 8.1 Forecast lying and current spoofing

Any routing that trusts a current forecast can be attacked through the
forecast. A party that publishes a false favourable current — or
spoofs drifter telemetry to make a lane look faster or safer than it
is — can lure carriers into a gyre trap, away from a boundary jet, or
into waters where they can be intercepted or simply lost. Defences
that a real deployment would need, and that this model only gestures
at: signed forecasts with provenance, cross-checking independent
drifters against each other and against the analytic expectation, and
treating any single telemetry source as untrusted. Within the
simulation, the corresponding rule is that policies MUST NOT be fed a
field different from the one that actually moves them unless forecast
error is the explicit subject of the experiment.

### 8.2 Gyre dumping

Gyres accumulate what floats. The same circulation that makes a gyre a
highway along its rim makes its centre a collection point — the real
ocean's garbage patches sit in gyre centres for exactly this reason.
A drift-transport scheme that releases carriers it cannot recover is
a littering scheme with extra steps. Any real analogue MUST include
recovery of every released carrier, including undelivered ones, and
MUST treat the gyre centre as a place carriers are forbidden to end
up, not as a free parking orbit. In benchmark terms: undelivered
carriers are not merely late, they are debris, and miss distance is
partly a measure of that liability.

### 8.3 Free-rider congestion

A boundary current is narrow. If drift transport were free and
unpriced, every free-rider would aim for the same jet at the same
favourable moment, and the lane would congest: collisions, carriers
forced out of the fast core, and exit points jammed near popular
destinations. The model's carriers do not interact, so congestion does
not appear in results — which means results MUST NOT be read as
evidence that the lane scales. A real scheme would need scheduling,
quotas, or pricing for the jet, at which point the transport is no
longer free in any meaningful sense.

### 8.4 Other considerations

Spoofed carrier identity (claiming another carrier's delivery),
selective reporting of seeds (Section 7), and quietly extending the
horizon for a favoured policy are all ways to fake a result without
touching the physics. The measurement rules are the defence.

## 9. Honest Limits

- The field is two-dimensional and analytic. The real ocean is
  three-dimensional, turbulent, wind-driven at the surface, and
  forecast with real error bars. Nothing here validates against
  oceanographic data.
- There are no waves, no weather, no biofouling, no grounding, no
  shipping lanes, no ports, and no other carriers (Section 8.3).
- Control authority is idealised: a rudder correction in the model
  always does what it is told, which real drifters mostly cannot do at
  all.
- Timescales are compressed arbitrarily. A tick is not an hour, the
  conveyor lane is not the thermohaline circulation, and delivery
  "within the horizon" says nothing about real transit times, which
  for drift across a basin are measured in months to years.
- Energy units are abstract. The model can rank policies against each
  other inside its own accounting; it cannot price a real voyage.
- A deterministic seeded simulation proves statements about the model.
  It does not prove statements about the ocean, and reports MUST keep
  that distinction.

## 10. Why Powered Shipping Won

If currents are free, why does the world's cargo move under power?
Because propulsion was never the binding constraint:

- **Schedule.** Commerce runs on arrival windows. A current delivers
  when it delivers; a powered ship delivers on Tuesday. Inventory,
  contracts, and connecting transport all price that certainty far
  above the fuel.
- **Direction.** Currents go where gyres go, which is around basins,
  not between the ports people actually trade between. The return leg
  is usually against the flow that helped outbound.
- **Speed and capacity.** Drift is slow and carries little. Powered
  hulls move orders of magnitude more cargo, orders of magnitude
  faster, in both directions.
- **Control.** Powered vessels manoeuvre: they enter ports, avoid
  weather and traffic, and correct errors. A drifter's plan is a hope
  with a release point.
- **Reliability and insurance.** A delivery probability well below 1,
  with the failures becoming debris (Section 8.2), is not a logistics
  product at any energy price.
- **Energy got cheap relative to time.** Once engines and fuel were
  affordable, the free-but-slow option lost to the paid-but-punctual
  one almost everywhere.

The surviving real-world use of currents is `powered_assist`:
weather routing that rides favourable flow and dodges adverse flow
while keeping an engine and a schedule. That is the policy this
benchmark expects to win overall, and if the numbers say otherwise,
the numbers — not this paragraph — are the result to publish.

## 11. Command-Line and Benchmark Behaviour

- `bench/bench.py` imports `run_benchmark` from `current.core`. If the
  core is absent, it MUST refuse with exit code 2 and a clear message,
  and MUST NOT write fabricated results. When the core is present, it
  writes the benchmark result to `bench/results.json`.
- `bin/current` provides `demo`, `bench`, and `sim` subcommands. Exit
  code 0 means success, 2 means a usage error or a refused run (for
  example, the core is absent), and 1 means a runtime failure in a
  core that is present but broken or incompatible.
- Neither tool may invent numbers. A missing core is a refusal, never
  an occasion to emit plausible-looking output.

## 12. IANA Considerations

None. This document requests no assignments from anyone, which is
consistent with it not being an RFC.

## 13. References

Descriptive references only; no claim of citation accuracy beyond the
concepts named.

- RFC 2119 / RFC 8174 — key words for requirement levels, borrowed
  here as a convention.
- The historical practice of releasing drift bottles to map surface
  currents, and early charting of the Gulf Stream as a transport lane.
- Standard physical-oceanography treatments of subtropical gyres,
  western boundary currents, equatorial currents, and the thermohaline
  conveyor.
- Modern weather routing practice, the real-world analogue of the
  `powered_assist` policy.
