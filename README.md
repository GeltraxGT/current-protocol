# Current Protocol

Ocean current routing — gyres, boundary currents, drift bottles, thermohaline conveyor. **Free transport if you wait.**

**Live demo:** https://geltraxgt.github.io/current-protocol/ · **Spec:** [SPEC.md](SPEC.md) (RFC-style, explicitly not an IETF RFC)

![Demo](docs/screenshots/demo.png)
![Gyres racing](docs/screenshots/gyres.gif)
![Gyre trap](docs/screenshots/gyre-trap.png)

Research toy simulation, Python standard library only. A deterministic analytic current field on a 100×100 basin: clockwise subtropical gyre, western boundary jet, westward equatorial current, slow deep conveyor lane (deep drogue only). Five policies race identical seeded origin/destination traces (SHA-256 trace digest per scenario) inside a 500-tick horizon, delivery radius 3:

- `drift` — release and ride; forecast drogue-depth choice, zero propulsion energy
- `drift_steer` — drift plus a small rudder (0.05 energy/tick)
- `gyre_hop` — power to a lane entry, ride, powered exit; waits anchored when a shifting field opposes
- `powered` — straight line, ignores currents, 1 energy/tick
- `powered_assist` — powered, but heading/thrust search rides favourable current and coasts

## Benchmark (real run, `bench/results.json`, seeds 0–9)

Delivery rate / mean transit ticks (**delivered only** — read with delivery rate) / mean energy:

| scenario | drift | drift_steer | gyre_hop | powered | powered_assist |
|---|---|---|---|---|---|
| favourable | 0.90 / 64 / 0.0 | 1.00 / 48 / 2.4 | 1.00 / 56 / 5.2 | 1.00 / 47 / 47.4 | 1.00 / 27 / 28.1 |
| boundary_jet | 0.60 / 54 / 0.0 | 1.00 / 45 / 2.3 | 1.00 / 47 / 6.0 | 1.00 / 56 / 55.8 | 1.00 / 28 / 26.1 |
| conveyor | 0.70 / 146 / 0.0 | 1.00 / 88 / 4.4 | 1.00 / 61 / 24.2 | 1.00 / 56 / 56.2 | 1.00 / 66 / 68.2 |
| gyre_trap | 0.70 / 176 / 0.0 | 0.30 / 183 / 20.2 | 1.00 / 70 / 21.2 | 1.00 / 48 / 48.2 | 1.00 / 38 / 39.4 |
| adverse | 0.00 / — / 0.0 | 1.00 / 434 / 21.7 | 1.00 / 124 / 47.9 | 1.00 / 48 / 47.8 | 1.00 / 82 / 88.1 |
| calm | 0.00 / — / 0.0 | 1.00 / 191 / 9.6 | 1.00 / 91 / 35.8 | 1.00 / 48 / 48.1 | 1.00 / 47 / 48.4 |
| shifting_currents | 0.00 / — / 0.0 | 0.80 / 205 / 13.2 | 1.00 / 379 / 66.2 | 1.00 / 76 / 75.9 | 1.00 / 60 / 62.1 |

## Honest reading

- **Free is unreliable.** Pure drift costs nothing and still only delivers 0.90 even when the gyre runs your way (overshoot/orbit misses), 0.60 in the boundary jet, 0.70 on the conveyor — and **0.00 adverse, 0.00 calm, 0.00 shifting**. A current is a road that decides where it goes.
- **A cheap rudder is the sweet spot.** `drift_steer` delivers 1.00 favourable/boundary/conveyor for 2.3–4.4 energy vs powered's 47–56, at comparable ticks. But in the gyre trap steering is *worse than doing nothing* (0.30 vs drift 0.70 — the rudder fights the orbit), and adverse steering takes 434 ticks.
- **Riding currents makes powered faster, not always cheaper.** `powered_assist` is fastest favourable (27 ticks, 28.1 energy vs 47.4) and boundary jet (28 / 26.1 vs 55.8). Adverse it is an honest loss: 82 ticks and **88.1 energy vs straight-line 47.8** — fighting a field you chose to enter. On the conveyor it also loses (66 / 68.2 vs 56 / 56.2); the deep lane is for drifters, not surface ships.
- **Waiting buys delivery, loses time.** In shifting currents `gyre_hop` waits a mean 94.6 ticks anchored and delivers 1.00 — at 379 ticks and 66.2 energy vs powered 76 / 75.9. Free transport if you wait; the waiting is the price.
- **Powered is the reliability baseline:** 1.00 delivery in every scenario, boringly, at full energy. That is why shipping won.

## Limits

Simulation with invented constants and abstract units; perfect current forecast assumed for drogue choice, assist lookahead and gyre-hop entry sampling — no forecast error, congestion, beaching damage (walls clamp), weather or coastlines. Single vessel per run. Transit ticks are delivered-only (survivorship): a policy that delivers rarely can look fast. The web demo mirrors the rules in miniature with legibility-tuned constants; the benchmark above is the source of record.

## Run

```sh
./bin/current demo
./bin/current bench          # writes bench/results.json
./bin/current sim --scenario gyre_trap --policy drift_steer --seed 3
python3 -m unittest discover -s tests -v
```

Exit codes: 0 ok, 2 usage/refusal, 1 runtime failure. MIT licence.
