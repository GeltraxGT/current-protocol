"use strict";
/* Current Protocol — in-browser miniature.
   Mirrors the core rules in miniature: analytic current field (subtropical
   gyre, western boundary jet, equatorial current, deep conveyor lane),
   five policies released from an identical seeded origin, a delivery
   radius, a tick horizon, and per-tick energy accounting.
   This is a labelled toy, not the repository benchmark. */

var W = 100, H = 60;               /* ocean grid, in chart units */
var HORIZON = 900;                 /* ticks */
var DELIVERY_RADIUS = 3;

var POLICIES = [
  { id: "drift",          name: "drift",          colour: "#e8c872", ship: false },
  { id: "drift_steer",    name: "drift_steer",    colour: "#7fd1c0", ship: false },
  { id: "powered",        name: "powered",        colour: "#e4572e", ship: true  },
  { id: "powered_assist", name: "powered_assist", colour: "#e8a2bf", ship: true  },
  { id: "gyre_hop",       name: "gyre_hop",       colour: "#6fb7d6", ship: false }
];

var SCENARIOS = {
  favourable: {
    origin: [22, 14], target: [80, 14], entry: [28, 13],
    note: "Favourable: release on the northern rim of the gyre, where the current already runs east toward the target. Drift should be slow but free; the ship is fast and pays for it."
  },
  adverse: {
    origin: [22, 44], target: [80, 44], entry: [24, 14],
    note: "Adverse: release on the southern rim, where the gyre and the equatorial current both run west, away from the target. Pure drift is carried backwards — but the gyre is a loop, so given enough ticks it comes the long way round: west, north up the boundary jet, east along the top, and down. Free, eventually. Steering against the current is the expensive way to be slow."
  },
  gyre_trap: {
    origin: [34, 28], target: [78, 28], entry: [36, 20],
    note: "Gyre trap: the target sits across the gyre centre, and the bottle is released on an inner orbit that never reaches it. Watch the miss distance shrink and grow again each lap. The powered ship simply crosses the middle; a rudder may slowly spiral out."
  },
  boundary_jet: {
    origin: [14, 50], target: [78, 14], entry: [14, 42],
    note: "Boundary jet: release inside the narrow, fast western boundary current. The jet throws the bottle north, then the northern rim of the gyre carries it east — a free ride if the timing works."
  },
  calm: {
    origin: [18, 30], target: [82, 30], entry: [22, 28],
    note: "Calm: the whole current field is scaled almost to nothing. Drift goes nowhere; this is the control case that shows what the currents were doing in every other scenario."
  },
  shifting: {
    origin: [22, 16], target: [80, 18], entry: [28, 14],
    note: "Shifting currents (shifting_currents): the gyre centre wanders and two eddies drift through the field, so a route that worked at release may not work later. Forecasts would lie; the ship does not care."
  },
  conveyor: {
    origin: [14, 55], target: [86, 55], entry: [18, 55],
    note: "Conveyor: bottles are drogued deep, into the slow thermohaline lane along the bottom. The surface gyre above runs the wrong way here, but the deep lane is steady, eastward, and nearly free — just very slow."
  }
};

/* Deterministic seeded RNG (mulberry32) so a seed means the same release. */
function mulberry32(seed) {
  var a = seed >>> 0;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    var t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function gauss(d, sigma) { return Math.exp(-(d * d) / (2 * sigma * sigma)); }
function dist(ax, ay, bx, by) { var dx = ax - bx, dy = ay - by; return Math.sqrt(dx * dx + dy * dy); }

var state = null;

function gyreCentre(scenario, tick, phase) {
  if (scenario === "shifting") {
    return [50 + 8 * Math.sin(tick / 90 + phase), 28 + 5 * Math.cos(tick / 70 + phase)];
  }
  return [50, 28];
}

/* Analytic current field: returns [u, v] in chart units per tick.
   Screen y grows downward, so a clockwise subtropical gyre has
   u = -(y - cy) and v = (x - cx), scaled and faded with distance. */
function currentAt(x, y, tick, scenario, phase) {
  var scale = scenario === "calm" ? 0.08 : 1;
  var gyreScale = scale * (scenario === "conveyor" ? 0.05 : 1); /* deep drogue: surface jet barely reaches */
  var c = gyreCentre(scenario, tick, phase);
  var dx = x - c[0], dy = (y - c[1]) * 1.35;
  var fall = Math.exp(-(dx * dx + dy * dy) / (2 * 26 * 26));
  var omega = 0.028 * gyreScale;
  var u = -dy * omega * fall;
  var v = dx * omega * fall / 1.35;

  var surface = scale * (scenario === "conveyor" ? 0.05 : 1); /* deep drogue: surface jet barely reaches */
  /* Western boundary jet: narrow, fast, northward, on the left edge. */
  v -= 0.85 * surface * gauss(x - 14, 4) * gauss(y - 30, 30);
  /* Equatorial current: broad, westward. */
  u -= 0.30 * surface * gauss(y - 46, 3.2);
  /* Deep conveyor lane: slow, steady, eastward, along the bottom. */
  var conveyor = scenario === "conveyor" ? 0.34 : 0.20;
  u += conveyor * (scenario === "calm" ? 0.08 : 1) * gauss(y - 55, 2.2);

  if (scenario === "shifting") {
    var eddies = [
      [34 + 14 * Math.sin(tick / 130 + phase), 20 + 8 * Math.cos(tick / 110)],
      [66 + 12 * Math.cos(tick / 150), 38 + 7 * Math.sin(tick / 95 + phase)]
    ];
    for (var i = 0; i < eddies.length; i++) {
      var ex = x - eddies[i][0], ey = y - eddies[i][1];
      var ef = Math.exp(-(ex * ex + ey * ey) / (2 * 11 * 11));
      var spin = (i === 0 ? 1 : -1) * 0.030;
      u += -ey * spin * ef;
      v += ex * spin * ef;
    }
  }
  return [u, v];
}

function makeAgent(policy, origin) {
  return {
    policy: policy, x: origin[0], y: origin[1],
    trail: [[origin[0], origin[1]]],
    energy: 0, travelled: 0, delivered: false, deliveredTick: null,
    phase: policy.id === "gyre_hop" ? "enter" : "underway",
    phaseTicks: 0, announced: false
  };
}

function reset() {
  var scenarioId = document.getElementById("scenario").value;
  var seed = parseInt(document.getElementById("seed").value, 10);
  if (!isFinite(seed)) seed = 0;
  var scen = SCENARIOS[scenarioId];
  var rng = mulberry32(seed * 2654435761 % 4294967296);
  /* Identical seeded origin for every policy: one jitter, shared. */
  var origin = [scen.origin[0] + (rng() - 0.5) * 3, scen.origin[1] + (rng() - 0.5) * 3];
  state = {
    scenario: scenarioId, seed: seed, tick: 0, playing: false, finished: false,
    origin: origin, target: scen.target.slice(), entry: scen.entry.slice(),
    phase: rng() * Math.PI * 2,
    agents: POLICIES.map(function (p) { return makeAgent(p, origin); })
  };
  document.getElementById("scenario-note").textContent = scen.note;
  setPlaying(false);
  render();
  updateCounters();
}

function steerToward(agent, tx, ty, speed) {
  var d = dist(agent.x, agent.y, tx, ty) || 1;
  return [(tx - agent.x) / d * speed, (ty - agent.y) / d * speed];
}

function stepAgent(agent) {
  if (agent.delivered || state.finished) return;
  var cur = currentAt(agent.x, agent.y, state.tick, state.scenario, state.phase);
  var vx = 0, vy = 0, id = agent.policy.id;
  var tx = state.target[0], ty = state.target[1];

  if (id === "drift") {
    vx = cur[0]; vy = cur[1];                       /* current only, no energy */
  } else if (id === "drift_steer") {
    var s = steerToward(agent, tx, ty, 0.22);       /* tiny rudder */
    vx = cur[0] + s[0]; vy = cur[1] + s[1];
    agent.energy += 0.05;
  } else if (id === "powered") {
    var p = steerToward(agent, tx, ty, 0.55);       /* ignores currents */
    vx = p[0]; vy = p[1];
    agent.energy += 1;
  } else if (id === "powered_assist") {
    var d = dist(agent.x, agent.y, tx, ty) || 1;
    var along = (cur[0] * (tx - agent.x) + cur[1] * (ty - agent.y)) / d;
    var thrust = Math.max(0.30, Math.min(0.62, 0.42 - along * 0.5));
    var a = steerToward(agent, tx, ty, thrust);     /* rides favourable flow */
    vx = cur[0] * 0.85 + a[0]; vy = cur[1] * 0.85 + a[1];
    agent.energy += thrust * 1.4;
  } else if (id === "gyre_hop") {
    agent.phaseTicks++;
    if (agent.phase === "enter") {
      var e = steerToward(agent, state.entry[0], state.entry[1], 0.28);
      vx = cur[0] * 0.5 + e[0]; vy = cur[1] * 0.5 + e[1];
      agent.energy += 0.08;
      if (dist(agent.x, agent.y, state.entry[0], state.entry[1]) < 2.5 || agent.phaseTicks > 400) {
        agent.phase = "ride"; agent.phaseTicks = 0;
      }
    } else if (agent.phase === "ride") {
      vx = cur[0]; vy = cur[1];                     /* waiting is free */
      if (dist(agent.x, agent.y, tx, ty) < 15 || agent.phaseTicks > 520) {
        agent.phase = "exit"; agent.phaseTicks = 0;
      }
    } else { /* exit */
      var x2 = steerToward(agent, tx, ty, 0.20);
      vx = cur[0] * 0.6 + x2[0]; vy = cur[1] * 0.6 + x2[1];
      agent.energy += 0.04;
    }
  }

  agent.x += vx; agent.y += vy;
  agent.travelled += Math.sqrt(vx * vx + vy * vy);
  /* Coastline of last resort: the chart edge. Bottles beach, they do not vanish. */
  agent.x = Math.max(1, Math.min(W - 1, agent.x));
  agent.y = Math.max(1, Math.min(H - 1, agent.y));
  if (state.tick % 3 === 0) agent.trail.push([agent.x, agent.y]);

  if (dist(agent.x, agent.y, tx, ty) <= DELIVERY_RADIUS) {
    agent.delivered = true;
    agent.deliveredTick = state.tick + 1;
  }
}

function step(n) {
  for (var i = 0; i < n && !state.finished; i++) {
    state.agents.forEach(stepAgent);
    state.tick++;
    if (state.tick >= HORIZON || state.agents.every(function (a) { return a.delivered; })) {
      state.finished = true;
      setPlaying(false);
      announce(finishSentence());
    }
  }
  state.agents.forEach(function (a) {
    if (a.delivered && !a.announced) {
      a.announced = true;
      announce(a.policy.name + " delivered at tick " + a.deliveredTick +
               ", using " + a.energy.toFixed(1) + " energy units.");
    }
  });
  render();
  updateCounters();
}

function statusWords(agent) {
  if (agent.delivered) return "Delivered at tick " + agent.deliveredTick;
  if (state.finished) {
    return "Missed — horizon reached, " +
      dist(agent.x, agent.y, state.target[0], state.target[1]).toFixed(1) + " units short";
  }
  if (state.tick === 0) return "Waiting at release";
  switch (agent.policy.id) {
    case "drift": return "Drifting with the current";
    case "drift_steer": return "Drifting, rudder correcting";
    case "powered": return "Under power, straight line";
    case "powered_assist": return "Under power, riding currents";
    case "gyre_hop":
      if (agent.phase === "enter") return "Entering the gyre";
      if (agent.phase === "ride") return "Riding the gyre, waiting to exit";
      return "Exiting toward the target";
    default: return "Underway";
  }
}

function finishSentence() {
  var delivered = state.agents.filter(function (a) { return a.delivered; });
  if (!delivered.length) {
    return "Race finished at tick " + state.tick + ": nobody delivered within the horizon.";
  }
  var fastest = delivered.slice().sort(function (a, b) { return a.deliveredTick - b.deliveredTick; })[0];
  var cheapest = delivered.slice().sort(function (a, b) { return a.energy - b.energy; })[0];
  return "Race finished at tick " + state.tick + ": " + delivered.length + " of 5 delivered. " +
    "Fastest was " + fastest.policy.name + " at tick " + fastest.deliveredTick + "; " +
    "cheapest delivery was " + cheapest.policy.name + " at " + cheapest.energy.toFixed(1) + " energy units.";
}

function updateCounters() {
  var highlight = document.getElementById("policy").value;
  var tbody = document.querySelector("#counters tbody");
  tbody.innerHTML = "";
  state.agents.forEach(function (a) {
    var tr = document.createElement("tr");
    if (a.policy.id === highlight) tr.className = "highlight";
    var miss = a.delivered ? "0.0 — delivered"
      : dist(a.x, a.y, state.target[0], state.target[1]).toFixed(1);
    var cells = [
      '<span class="swatch" style="background:' + a.policy.colour + '"></span>' + a.policy.name,
      statusWords(a),
      String(a.delivered ? a.deliveredTick : state.tick),
      a.energy.toFixed(1),
      a.travelled.toFixed(1),
      miss
    ];
    cells.forEach(function (html, i) {
      var td = document.createElement("td");
      if (i === 0) td.innerHTML = html; else td.textContent = html;
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });

  var delivered = state.agents.filter(function (a) { return a.delivered; }).length;
  var hl = state.agents.filter(function (a) { return a.policy.id === highlight; })[0];
  var summary;
  if (state.finished) {
    summary = finishSentence();
  } else if (state.tick === 0) {
    summary = "Race ready: five policies at the identical seeded release point (seed " +
      state.seed + "), target marked on the chart, horizon " + HORIZON +
      " ticks. Press Play, or step tick by tick.";
  } else {
    summary = "Tick " + state.tick + " of " + HORIZON + ": " + delivered +
      " of 5 delivered so far. Highlighted policy " + hl.policy.name + " is " +
      statusWords(hl).toLowerCase() + ", has used " + hl.energy.toFixed(1) +
      " energy units, and is " +
      (hl.delivered ? "at the target" :
        dist(hl.x, hl.y, state.target[0], state.target[1]).toFixed(1) + " units from the target") + ".";
  }
  document.getElementById("summary").textContent = summary;
}

function announce(msg) {
  document.getElementById("live").textContent = msg;
}

/* ---------- drawing ---------- */
var canvas, ctx, dashPhase = 0;

function px(x) { return x / W * canvas.width; }
function py(y) { return y / H * canvas.height; }

function arrow(x, y, u, v, colour, width) {
  var mag = Math.sqrt(u * u + v * v);
  if (mag < 0.02) return;
  var len = Math.min(26, 8 + mag * 34);
  var ux = u / mag, uy = v / mag;
  var x1 = px(x), y1 = py(y), x2 = x1 + ux * len, y2 = y1 + uy * len;
  ctx.strokeStyle = colour; ctx.fillStyle = colour; ctx.lineWidth = width;
  ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  var ang = Math.atan2(uy, ux);
  ctx.beginPath();
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - 6 * Math.cos(ang - 0.45), y2 - 6 * Math.sin(ang - 0.45));
  ctx.lineTo(x2 - 6 * Math.cos(ang + 0.45), y2 - 6 * Math.sin(ang + 0.45));
  ctx.closePath(); ctx.fill();
}

function label(text, x, y, colour, align) {
  ctx.fillStyle = colour;
  ctx.font = "600 11px ui-monospace, Menlo, Consolas, monospace";
  ctx.textAlign = align || "left";
  ctx.fillText(text, px(x), py(y));
}

function render() {
  if (!ctx || !state) return;
  var reduced = document.getElementById("reduce").checked;
  var grad = ctx.createLinearGradient(0, 0, 0, canvas.height);
  grad.addColorStop(0, "#10566b");
  grad.addColorStop(0.72, "#0b3b4a");
  grad.addColorStop(1, "#072a36");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  /* latitude grid */
  ctx.strokeStyle = "rgba(244,241,230,0.08)"; ctx.lineWidth = 1;
  for (var gx = 10; gx < W; gx += 10) {
    ctx.beginPath(); ctx.moveTo(px(gx), 0); ctx.lineTo(px(gx), canvas.height); ctx.stroke();
  }
  for (var gy = 10; gy < H; gy += 10) {
    ctx.beginPath(); ctx.moveTo(0, py(gy)); ctx.lineTo(canvas.width, py(gy)); ctx.stroke();
  }

  /* bands: boundary jet, equatorial, conveyor */
  ctx.fillStyle = "rgba(127,209,192,0.13)";
  ctx.fillRect(px(9.5), 0, px(18.5) - px(9.5), canvas.height);
  ctx.fillStyle = "rgba(232,200,114,0.10)";
  ctx.fillRect(0, py(42.5), canvas.width, py(49.5) - py(42.5));
  ctx.fillStyle = "rgba(111,183,214,0.16)";
  ctx.fillRect(0, py(52.4), canvas.width, py(57.6) - py(52.4));
  ctx.strokeStyle = "rgba(111,183,214,0.65)"; ctx.lineWidth = 1.6;
  ctx.setLineDash([9, 7]);
  ctx.lineDashOffset = reduced ? 0 : -dashPhase * 1.4;
  ctx.beginPath(); ctx.moveTo(0, py(55)); ctx.lineTo(canvas.width, py(55)); ctx.stroke();
  ctx.setLineDash([]);

  /* gyre streamlines */
  var centre = gyreCentre(state.scenario, state.tick, state.phase);
  [10, 17, 24, 31].forEach(function (r) {
    ctx.strokeStyle = "rgba(127,209,192,0.34)"; ctx.lineWidth = 1.4;
    ctx.setLineDash([7, 6]);
    ctx.lineDashOffset = reduced ? 0 : -dashPhase;
    ctx.beginPath();
    ctx.ellipse(px(centre[0]), py(centre[1]), px(r) - px(0), (py(r) - py(0)) / 1.35, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);
    /* arrowhead on the northern rim, pointing east (clockwise gyre) */
    var ax = centre[0], ay = centre[1] - r / 1.35;
    arrow(ax, ay, 1, 0, "rgba(127,209,192,0.8)", 1.8);
  });
  ctx.fillStyle = "rgba(244,241,230,0.75)";
  ctx.beginPath(); ctx.arc(px(centre[0]), py(centre[1]), 3, 0, Math.PI * 2); ctx.fill();
  label("GYRE CENTRE", centre[0] + 1.2, centre[1] + 0.6, "rgba(244,241,230,0.75)");

  /* current arrows sampled from the field */
  for (var x = 4; x < W; x += 6) {
    for (var y = 4; y < H; y += 6) {
      var cur = currentAt(x, y, state.tick, state.scenario, state.phase);
      arrow(x, y, cur[0], cur[1], "rgba(190,230,220,0.42)", 1.3);
    }
  }

  label("WESTERN BOUNDARY JET ↑", 1, 4.5, "rgba(127,209,192,0.95)");
  label("EQUATORIAL CURRENT ←", 58, 44.6, "rgba(232,200,114,0.9)");
  label("DEEP CONVEYOR →", 58, 53.6, "rgba(160,210,235,0.95)");

  /* release + target */
  ctx.strokeStyle = "#f4f1e6"; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.arc(px(state.origin[0]), py(state.origin[1]), 8, 0, Math.PI * 2); ctx.stroke();
  label("RELEASE", state.origin[0] + 1.4, state.origin[1] - 1.2, "#f4f1e6");
  ctx.strokeStyle = "#e8c872"; ctx.lineWidth = 2.4;
  ctx.beginPath(); ctx.arc(px(state.target[0]), py(state.target[1]),
    DELIVERY_RADIUS / W * canvas.width, 0, Math.PI * 2); ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(px(state.target[0]) - 9, py(state.target[1]));
  ctx.lineTo(px(state.target[0]) + 9, py(state.target[1]));
  ctx.moveTo(px(state.target[0]), py(state.target[1]) - 9);
  ctx.lineTo(px(state.target[0]), py(state.target[1]) + 9);
  ctx.stroke();
  label("TARGET", state.target[0] - 3.2, state.target[1] - 3.6, "#e8c872");

  /* trails + vessels */
  var highlight = document.getElementById("policy").value;
  state.agents.forEach(function (a, idx) {
    ctx.strokeStyle = a.policy.colour;
    ctx.globalAlpha = a.policy.id === highlight ? 0.95 : 0.5;
    ctx.lineWidth = a.policy.id === highlight ? 2.6 : 1.6;
    ctx.beginPath();
    a.trail.forEach(function (pt, i) {
      if (i === 0) ctx.moveTo(px(pt[0]), py(pt[1])); else ctx.lineTo(px(pt[0]), py(pt[1]));
    });
    ctx.lineTo(px(a.x), py(a.y));
    ctx.stroke();
    ctx.globalAlpha = 1;

    var cx = px(a.x), cy = py(a.y), r = a.policy.id === highlight ? 9 : 7;
    ctx.fillStyle = a.policy.colour;
    ctx.strokeStyle = "#f4f1e6"; ctx.lineWidth = 2;
    if (a.policy.ship) {
      var heading = Math.atan2(state.target[1] - a.y, state.target[0] - a.x);
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(heading) * (r + 4), cy + Math.sin(heading) * (r + 4));
      ctx.lineTo(cx + Math.cos(heading + 2.5) * r, cy + Math.sin(heading + 2.5) * r);
      ctx.lineTo(cx + Math.cos(heading - 2.5) * r, cy + Math.sin(heading - 2.5) * r);
      ctx.closePath(); ctx.fill(); ctx.stroke();
    } else {
      ctx.beginPath(); ctx.arc(cx, cy, r - 1, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(cx, cy - r + 1); ctx.lineTo(cx, cy - r - 4); ctx.stroke();
    }
    if (a.delivered) {
      ctx.strokeStyle = "#f4f1e6"; ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(cx - 4, cy); ctx.lineTo(cx - 1, cy + 4); ctx.lineTo(cx + 5, cy - 4);
      ctx.stroke();
    }
    label(a.policy.name, a.x + 1.3, a.y + (idx - 2) * 1.9 + 0.5, a.policy.colour);
  });

  label("tick " + state.tick + " / " + HORIZON, 1.5, 58.6, "rgba(244,241,230,0.9)");
}

/* ---------- controls / loop ---------- */
var rafId = null;

function setPlaying(on) {
  if (!state) return;
  state.playing = on && !state.finished;
  var btn = document.getElementById("play");
  btn.textContent = state.playing ? "Pause" : "Play";
  btn.setAttribute("aria-pressed", state.playing ? "true" : "false");
  if (state.playing && rafId === null) rafId = requestAnimationFrame(loop);
  if (!state.playing && rafId !== null) { cancelAnimationFrame(rafId); rafId = null; }
}

function loop() {
  rafId = null;
  if (!state.playing) return;
  var speed = parseInt(document.getElementById("speed").value, 10) || 1;
  if (!document.getElementById("reduce").checked) dashPhase += 1;
  step(speed);
  if (state.playing) rafId = requestAnimationFrame(loop);
}

function init() {
  canvas = document.getElementById("ocean");
  ctx = canvas.getContext("2d");

  var prefersReduced = window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (prefersReduced) document.getElementById("reduce").checked = true;

  document.getElementById("play").addEventListener("click", function () {
    if (state.finished) reset();
    setPlaying(!state.playing);
  });
  document.getElementById("step").addEventListener("click", function () {
    setPlaying(false); step(10);
  });
  document.getElementById("reset").addEventListener("click", reset);
  document.getElementById("scenario").addEventListener("change", reset);
  document.getElementById("seed").addEventListener("change", reset);
  document.getElementById("policy").addEventListener("change", function () {
    render(); updateCounters();
  });
  document.getElementById("reduce").addEventListener("change", render);

  canvas.addEventListener("keydown", function (ev) {
    if (ev.key === " " || ev.key === "Spacebar") {
      ev.preventDefault();
      if (state.finished) reset();
      setPlaying(!state.playing);
    } else if (ev.key === "ArrowRight") {
      ev.preventDefault(); setPlaying(false); step(10);
    } else if (ev.key === "r" || ev.key === "R") {
      ev.preventDefault(); reset();
    }
  });

  reset(); /* starts paused: reduced-motion safe, and the chart is readable first */

  /* Loading state clears only after the first real frame is drawn. */
  requestAnimationFrame(function () {
    render();
    var loading = document.getElementById("loading");
    if (loading) loading.hidden = true;
  });

  /* Small handle for headless verification; not part of the demo UI. */
  window.__currentDemo = {
    step: step, reset: reset,
    snapshot: function () {
      return {
        scenario: state.scenario, tick: state.tick, finished: state.finished,
        agents: state.agents.map(function (a) {
          return { policy: a.policy.id, delivered: a.delivered,
                   deliveredTick: a.deliveredTick, energy: a.energy,
                   miss: dist(a.x, a.y, state.target[0], state.target[1]) };
        })
      };
    }
  };
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
