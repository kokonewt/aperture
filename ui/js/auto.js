'use strict';
/* Develop's automatic adjustments: level a tilted photo, and set the light sliders. Pure calculations. */

const LEVEL_MAX = 8, LEVEL_STEP = 0.1;           // degrees searched either way
const LEVEL_NEAR = 3, LEVEL_USUAL = 4;           // degrees: how far an edge may lean from a candidate; how far photos usually lean
const LEVEL_SURE = 2;                            // the best angle must stand out this much from the usual one
const LEVEL_LEFT = 0.25;                         // degrees a turned photo may still lean

/** How far a photo leans, in degrees to turn it by (positive = clockwise), or null when nothing in it says so.
    gray: one byte per pixel. Edges that are nearly level or upright are lined up along every candidate angle; at the
    right one, whole horizons and walls fall into a few narrow lines instead of spreading out. */
function levelAngle(gray, w, h) {
  const n = Math.round(2 * LEVEL_MAX / LEVEL_STEP) + 1, size = Math.ceil(Math.hypot(w, h)) + 6, margin = Math.round(Math.max(w, h) * 0.01) + 2;
  const edges = [0, 1].map(() => ({ n: 0, data: new Float32Array(w * h * 5) })), bins = new Float32Array(size), at = (x, y) => gray[y * w + x], reach = LEVEL_MAX + LEVEL_NEAR;
  for (let y = margin; y < h - margin; y++) {
    for (let x = margin; x < w - margin; x++) {
      const gx = 3 * (at(x + 1, y - 1) - at(x - 1, y - 1) + at(x + 1, y + 1) - at(x - 1, y + 1)) + 10 * (at(x + 1, y) - at(x - 1, y));
      const gy = 3 * (at(x - 1, y + 1) - at(x - 1, y - 1) + at(x + 1, y + 1) - at(x + 1, y - 1)) + 10 * (at(x, y + 1) - at(x, y - 1));
      const strength = Math.hypot(gx, gy);
      if (strength < 240) continue;
      const upright = Math.abs(gx) > Math.abs(gy), lean = Math.atan(upright ? -gy / gx : gx / gy) * 180 / Math.PI;      // the turn that would level this edge
      if (Math.abs(lean) > reach) continue;
      const nudge = ((x * 0.754877666 + y * 0.569840296) % 1) - 0.5;     // or the pixel grid itself would look like straight lines at 0 degrees
      const to = edges[+upright];
      to.data.set([x - w / 2, y - h / 2, Math.min(800, strength), lean, nudge], to.n);      // a few very hard edges mustn't outvote a long soft one
      to.n += 5;
    }
  }
  const total = new Float64Array(n);
  edges.forEach(({ n: length, data: points }, upright) => {
    if (length < 5 * 150) return;
    let sum = 0;
    for (let i = 2; i < length; i += 5) sum += points[i];
    for (let k = 0; k < n; k++) {
      const angle = k * LEVEL_STEP - LEVEL_MAX, c = Math.cos(angle * Math.PI / 180), s = Math.sin(angle * Math.PI / 180);
      bins.fill(0);
      for (let i = 0; i < length; i += 5) {
        const off = Math.abs(points[i + 3] - angle);
        if (off > LEVEL_NEAR) continue;
        const d = (upright ? points[i] * c - points[i + 1] * s : points[i] * s + points[i + 1] * c) + points[i + 4] + size / 2, j = d | 0, f = d - j;
        const weight = points[i + 2] * (1 - off / LEVEL_NEAR);
        bins[j] += weight * (1 - f);
        bins[j + 1] += weight * f;
      }
      let sharp = 0;
      for (let j = 0; j < size; j++) sharp += bins[j] * bins[j];
      total[k] += sharp / sum;
    }
  });
  for (let k = 0; k < n; k++) total[k] *= Math.exp(-(((k * LEVEL_STEP - LEVEL_MAX) / LEVEL_USUAL) ** 2));      // cameras are rarely held far off level
  let best = 0;
  for (let k = 1; k < n; k++) if (total[k] > total[best]) best = k;
  const usual = [...total].sort((x, y) => x - y)[n >> 1];
  if (!(total[best] > usual * LEVEL_SURE) || best < 2 || best > n - 3) return null;
  const [l, m, r] = [total[best - 1], total[best], total[best + 1]], bend = l - 2 * m + r;       // between the steps
  return (best + (bend ? 0.5 * (l - r) / bend : 0)) * LEVEL_STEP - LEVEL_MAX;
}

/** levelAngle with a second look: a real horizon is level once the photo is turned, while the edges of a road that runs into the
    distance ask for another turn. look(angle): the turned photo as {gray, w, h}. */
function findLevel(look) {
  const measure = angle => { const { gray, w, h } = look(angle); return levelAngle(gray, w, h); };
  const angle = measure(0), left = angle === null ? null : measure(angle);
  return left !== null && Math.abs(left) <= LEVEL_LEFT ? angle : null;
}

// ---------------------------------------------------------------------------
// Light
// ---------------------------------------------------------------------------
const LIGHT_KEYS = ['exposure', 'contrast', 'highlights', 'shadows', 'whites', 'blacks'];
const LIGHT_LEVELS = [0.005, 0.02, 0.1, 0.25, 0.5, 0.75, 0.9, 0.98, 0.995];     // the parts of a histogram that are compared
/* Where they should end up: [a, b] means a + b * (level before). Fitted to 549 photos the owner finished by hand: night stays
   night and mist stays misty, blacks sink a little, and dull highlights are lifted most. */
const LIGHT_GOAL = [[-0.018, 0.986], [-0.016, 0.988], [-0.011, 1], [0.007, 0.981], [0.045, 0.922], [0.113, 0.847], [0.184, 0.789], [0.316, 0.663], [0.402, 0.582]];
const LIGHT_TRUST = [0.6, 0.8, 1, 1, 1.4, 1, 1, 0.8, 0.6];

/** Brightness (0..1) below which each share of LIGHT_LEVELS of an RGBA picture lies. */
function lightLevels(data) {
  const bins = new Float64Array(256), n = data.length / 4;
  for (let i = 0; i < data.length; i += 4) bins[Math.round(0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2])]++;
  const out = [];
  let sum = 0, bin = 0;
  for (const level of LIGHT_LEVELS) {
    while (bin < 255 && sum + bins[bin] < level * n) sum += bins[bin++];
    out.push((bin + (bins[bin] ? (level * n - sum) / bins[bin] : 0) - 0.5) / 255);
  }
  return out;
}

/** The light sliders that bring a photo to LIGHT_GOAL. measure(edits) develops it with them and returns its lightLevels(). */
function autoLight(measure) {
  const n = LIGHT_KEYS.length, unit = [1, 100, 100, 100, 100, 100], most = [2, 0.4, 0.7, 0.7, 0.6, 0.6], stay = [0.02, 0.09, 0.05, 0.05, 0.05, 0.05];
  const edits = v => Object.fromEntries(LIGHT_KEYS.map((k, i) => [k, v[i] * unit[i]]));
  const start = measure({}), goal = start.map((y, i) => LIGHT_GOAL[i][0] + LIGHT_GOAL[i][1] * y);
  let at = new Array(n).fill(0), seen = start;
  for (let round = 0; round < 4; round++) {        // least squares, one small step at a time; "stay" keeps sliders that hardly help near 0
    const slope = at.map((v, i) => {
      const d = i ? 0.12 : 0.2, next = [...at];
      next[i] += d;
      return measure(edits(next)).map((y, k) => (y - seen[k]) / d);
    });
    const A = at.map((_, i) => at.map((__, j) => slope[i].reduce((s, y, k) => s + LIGHT_TRUST[k] * y * slope[j][k], i === j ? stay[i] : 0)));
    const b = at.map((v, i) => slope[i].reduce((s, y, k) => s + LIGHT_TRUST[k] * y * (goal[k] - seen[k]), -stay[i] * v));
    const step = solve(A, b);
    at = at.map((v, i) => clamp(v + clamp(step[i], -0.5, 0.5), -most[i], most[i]));
    seen = measure(edits(at));
  }
  return Object.fromEntries(at.map((v, i) => [LIGHT_KEYS[i], i ? Math.round(v * 100) : Math.round(v * 20) / 20]));
}

/** Solve A x = b (small, symmetric, positive). */
function solve(A, b) {
  const n = b.length, m = A.map((row, i) => [...row, b[i]]);
  for (let i = 0; i < n; i++) {
    for (let r = i + 1; r < n; r++) {
      const f = m[r][i] / m[i][i];
      for (let c = i; c <= n; c++) m[r][c] -= f * m[i][c];
    }
  }
  const x = new Array(n).fill(0);
  for (let i = n - 1; i >= 0; i--) x[i] = (m[i][n] - x.reduce((s, v, c) => s + (c > i ? m[i][c] * v : 0), 0)) / m[i][i];
  return x;
}
