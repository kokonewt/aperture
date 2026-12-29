'use strict';
/* The RAW developer: turns sensor values into a finished picture with WebGL2.

   One pipeline serves the live view, thumbnails and exports, so they always match. Per photo, load()
   linearises the pixels and measures local brightness and haze. Each render() then runs:

     geometry   crop, rotation, lens correction, camera colours -> linear Rec. 2020; alpha = local brightness (log2)
     denoise    edge-aware wavelet passes (skipped at 0)
     sharpen    unsharp mask on brightness (skipped at 0)
     around     finer local brightness and haze, for texture and dehaze (skipped at 0)
     masks      how much each mask covers each pixel (skipped without masks)
     finish     dehaze, white balance, exposure, highlights/shadows, clarity, texture, vignette, tone curve,
                vibrance/saturation, colour mixer, colour grading -> sRGB, grain. Masks add their own values to these

   Geometry and detail are kept between renders, so dragging a tone slider only repeats the last step.

   Coordinates: "q" is a position on the turned and straightened photo, in full-size pixels from its centre,
   y down. A viewport is {w, h, x, y, step}: w x h output pixels whose top left corner is at q = (x, y), each
   covering step photo pixels. Masks use "m": a place on the sensor from its centre, in units of the photo's long side,
   so they stay on what they cover whatever the crop, rotation and lens correction do. */

const REC2020_FROM_SRGB = [0.627404, 0.329283, 0.043313, 0.069097, 0.919540, 0.011362, 0.016391, 0.088013, 0.895595];
const MIX_COLORS = ['red', 'orange', 'yellow', 'green', 'aqua', 'blue', 'purple', 'magenta'];     // the colour mixer (same list in raw.py)
const XYZ_FROM_REC2020 = [0.636958, 0.144617, 0.168881, 0.262700, 0.677998, 0.059302, 0, 0.028073, 1.060985];

// What a mask can change, in the order the "finish" shader reads it (same keys in raw.py). Exposure is in stops, the rest -100..100.
const LOCAL_KEYS = ['exposure', 'contrast', 'highlights', 'shadows', 'temp', 'tint', 'saturation', 'texture', 'clarity', 'dehaze', 'white'];
const MASK_MAX = 8;
const GRADE_ZONES = ['s', 'm', 'h', 'g'];      // shadows, midtones, highlights, whole picture

// 3x3 matrices are plain row-major arrays.
const mat = {
  mul: (a, b) => [0, 1, 2].flatMap(r => [0, 1, 2].map(c => a[r * 3] * b[c] + a[r * 3 + 1] * b[c + 3] + a[r * 3 + 2] * b[c + 6])),
  apply: (m, v) => [0, 1, 2].map(r => m[r * 3] * v[0] + m[r * 3 + 1] * v[1] + m[r * 3 + 2] * v[2]),
  diag: v => [v[0], 0, 0, 0, v[1], 0, 0, 0, v[2]],
  inv(m) {
    const [a, b, c, d, e, f, g, h_, i] = m;
    const A = e * i - f * h_, B = f * g - d * i, C = d * h_ - e * g, det = a * A + b * B + c * C;
    return [A, c * h_ - b * i, b * f - c * e, B, a * i - c * g, c * d - a * f, C, b * g - a * h_, a * e - b * d].map(v => v / det);
  },
};

/** Monotone cubic through points sorted by x (Fritsch-Carlson): never overshoots, so a tone curve can't fold back. */
function monotone(points) {
  const n = points.length, xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const d = [], m = [];
  for (let i = 0; i < n - 1; i++) d.push((ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]));
  m.push(d[0]);
  for (let i = 1; i < n - 1; i++) m.push(d[i - 1] * d[i] <= 0 ? 0 : 2 / (1 / d[i - 1] + 1 / d[i]));
  m.push(d[n - 2]);
  for (let i = 0; i < n - 1; i++) {
    if (d[i] === 0) { m[i] = m[i + 1] = 0; continue; }
    const s = Math.hypot(m[i] / d[i], m[i + 1] / d[i]);
    if (s > 3) { m[i] *= 3 / s; m[i + 1] *= 3 / s; }
  }
  return x => {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[n - 1]) return ys[n - 1];
    let i = 0;
    while (x > xs[i + 1]) i++;
    const w = xs[i + 1] - xs[i], t = (x - xs[i]) / w, u = 1 - t;
    return ys[i] * (1 + 2 * t) * u * u + m[i] * w * t * u * u + ys[i + 1] * t * t * (3 - 2 * t) - m[i + 1] * w * t * t * u;
  };
}

// ---------------------------------------------------------------------------
// Tone
// ---------------------------------------------------------------------------
/* How the camera itself turns light into JPEG brightness, one value per half stop from 2^-9 (1 = sensor full).
   Measured from the JPEGs inside 19 of the owner's photos, which all agreed to within a few percent. */
const CAMERA_TONE = [0.020, 0.026, 0.033, 0.043, 0.060, 0.083, 0.113, 0.155, 0.208, 0.281, 0.370, 0.468, 0.587, 0.698, 0.801, 0.878, 0.939, 0.982, 1];
const cameraTone = (() => {
  const f = monotone([[0, 0], ...CAMERA_TONE.map((y, i) => [Math.pow(2, (i / 2 - 9) / 2.4), y])]);
  return x => f(Math.pow(Math.max(0, x), 1 / 2.4));
})();

const LUT_SIZE = 1024, LUT_MAX = 4;    // the tone table covers light up to two stops above "sensor full"

/** The tone table for some edits: scene light -> sRGB-encoded brightness. Index = (light / LUT_MAX)^(1 / 2.4). */
function toneTable(e) {
  const v = k => (e[k] || 0) / 100;
  const whites = v('whites'), blacks = v('blacks'), contrast = v('contrast');
  const user = e.curve ? monotone(e.curve) : null;
  const out = new Float32Array(LUT_SIZE);
  for (let i = 0; i < LUT_SIZE; i++) {
    let x = Math.pow(i / (LUT_SIZE - 1), 2.4) * LUT_MAX;
    if (whites) x *= Math.pow(2, 0.7 * whites * Math.pow(cameraTone(x), 3));
    let y = cameraTone(x);
    if (blacks > 0) y *= 1 + 1.2 * blacks * Math.pow(1 - y, 4);
    else if (blacks < 0) y = Math.max(0, y + 0.1 * blacks * Math.pow(1 - y, 4));
    if (contrast) y += 1.7 * contrast * y * (1 - y) * (y - 0.42);
    out[i] = user ? user(clamp(y, 0, 1)) : y;
  }
  return out;
}

// ---------------------------------------------------------------------------
// White balance: colour temperature and tint <-> camera multipliers
// ---------------------------------------------------------------------------
/** Black-body colour in CIE 1960 uv (Krystek's fit). */
function planck(T) {
  return [(0.860117757 + 1.54118254e-4 * T + 1.28641212e-7 * T * T) / (1 + 8.42420235e-4 * T + 7.08145163e-7 * T * T),
    (0.317398726 + 4.22806245e-5 * T + 4.20481691e-8 * T * T) / (1 - 2.89741816e-5 * T + 1.61456053e-7 * T * T)];
}
function planckNormal(T) {
  const a = planck(T * 0.995), b = planck(T * 1.005), du = b[0] - a[0], dv = b[1] - a[1], len = Math.hypot(du, dv);
  return [-dv / len, du / len];
}
const TINT_SCALE = -3000;   // positive = more magenta in the picture, as in Lightroom

/** Camera multipliers (green = 1) that make light of this temperature and tint neutral. */
function wbFromTemp(matrix, temp, tint) {
  const [u0, v0] = planck(temp), [nu, nv] = planckNormal(temp);
  const u = u0 + nu * tint / TINT_SCALE, v = v0 + nv * tint / TINT_SCALE, k = 2 * u - 8 * v + 4;
  const x = 3 * u / k, y = 2 * v / k;
  const cam = mat.apply(matrix, [x / y, 1, (1 - x - y) / y]).map(c => Math.max(c, 1e-3));
  return [cam[1] / cam[0], 1, cam[1] / cam[2]];
}

function tempFromWb(matrix, wb) {
  const [X, Y, Z] = mat.apply(mat.inv(matrix), wb.map(m => 1 / m)), k = X + 15 * Y + 3 * Z;
  const u = 4 * X / k, v = 6 * Y / k;
  let lo = Math.log(2000), hi = Math.log(15000);
  // Distance along the locus changes sign once: bisect for the nearest point on it.
  for (let i = 0; i < 40; i++) {
    const mid = (lo + hi) / 2, T = Math.exp(mid), [pu, pv] = planck(T), [nu, nv] = planckNormal(T);
    if ((u - pu) * nv - (v - pv) * nu > 0) lo = mid; else hi = mid;
  }
  const T = Math.exp((lo + hi) / 2), [pu, pv] = planck(T), [nu, nv] = planckNormal(T);
  return { temp: T, tint: ((u - pu) * nu + (v - pv) * nv) * TINT_SCALE };
}

// ---------------------------------------------------------------------------
// Geometry
// ---------------------------------------------------------------------------
const ORIENTATION_TURNS = { 1: 0, 3: 2, 6: 1, 8: 3 };   // quarter turns clockwise to bring the photo upright
const photoTurns = (info, e) => ((ORIENTATION_TURNS[info.orientation] || 0) + (e.turns || 0)) % 4;

/** Size of the whole photo once upright, in full-size pixels. */
function frameSize(info, e) {
  return photoTurns(info, e) % 2 ? [info.height, info.width] : [info.width, info.height];
}

/** The crop as {x, y, w, h}: centre and size in q coordinates. Without one: the largest part a straightened photo still fills. */
function cropRect(info, e) {
  const [fw, fh] = frameSize(info, e), c = e.crop;
  if (c) return { x: c.x * fw, y: c.y * fh, w: c.w * fw, h: c.h * fh };
  const a = Math.abs(e.angle || 0) * Math.PI / 180, cos = Math.cos(a), sin = Math.sin(a);
  const s = Math.min(fw / (fw * cos + fh * sin), fh / (fw * sin + fh * cos));
  return { x: 0, y: 0, w: fw * s, h: fh * s };
}

const lensAt = (d, r) => 1 + r * (d[3] + r * (d[2] + r * (d[1] + r * d[0])));

/** Scale that makes the corrected picture just fill the frame. */
function lensFill(info) {
  const w = info.width / 2, hgt = info.height / 2, diag = Math.hypot(w, hgt);
  let most = 0;
  for (let i = 0; i <= 200; i++) {
    const t = i / 200;
    most = Math.max(most, lensAt(info.lens.d, Math.hypot(t * w, hgt) / diag), lensAt(info.lens.d, Math.hypot(w, t * hgt) / diag));
  }
  return 1 / most;
}

/** q -> m: the same steps as sensor() in GLSL_PLACE. */
function toMask(info, e, fill, [x, y]) {
  const a = (e.angle || 0) * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), long = Math.max(info.width, info.height);
  let sx = x * c + y * s, sy = -x * s + y * c;
  for (let i = photoTurns(info, e); i > 0; i--) [sx, sy] = [sy, -sx];
  const k = info.lens && e.lens !== false ? lensAt(info.lens.d, Math.hypot(sx, sy) / Math.hypot(info.width, info.height) * 2) * fill : 1;
  return [sx * k / long, sy * k / long];
}

/** m -> q. */
function fromMask(info, e, fill, [mx, my]) {
  const a = (e.angle || 0) * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), long = Math.max(info.width, info.height), diag = Math.hypot(info.width, info.height) / 2;
  let sx = mx * long, sy = my * long;
  if (info.lens && e.lens !== false) {
    const [x, y] = [sx, sy];
    for (let i = 0; i < 8; i++) { const k = lensAt(info.lens.d, Math.min(1.5, Math.hypot(sx, sy) / diag)) * fill; sx = x / k; sy = y / k; }
  }
  for (let i = photoTurns(info, e); i > 0; i--) [sx, sy] = [-sy, sx];
  return [sx * c - sy * s, sx * s + sy * c];
}

/** A colour grading setting as the shader wants it: OKLab a and b to add, and stops of brightness. Hue is the usual colour circle
    (0 red, 120 green, 240 blue); the shader's own circle puts those colours elsewhere. */
const HUE_AT = [0, 30, 60, 120, 180, 240, 270, 300, 360], HUE_LAB = [0.384, 0.96, 1.745, 2.478, 3.403, 4.45, 5.236, 6.021, 6.667];
function gradeOf(e, zone) {
  const hue = e[`grade_${zone}_h`] || 0, sat = (e[`grade_${zone}_s`] || 0) / 100;
  const i = Math.max(0, HUE_AT.findIndex((v, k) => k && hue <= v) - 1), f = (hue - HUE_AT[i]) / (HUE_AT[i + 1] - HUE_AT[i]), at = HUE_LAB[i] + (HUE_LAB[i + 1] - HUE_LAB[i]) * f;
  return [Math.cos(at) * sat * 0.13, Math.sin(at) * sat * 0.13, (e[`grade_${zone}_l`] || 0) / 100 * 0.5];
}

// ---------------------------------------------------------------------------
// Shaders
// ---------------------------------------------------------------------------
const GLSL_VERTEX = `#version 300 es
void main() { gl_Position = vec4(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1., 0., 1.); }`;

const GLSL_HEAD = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D; precision highp usampler2D;
const vec3 LUMA = vec3(.2627, .678, .0593);
`;

// Shared by the steps that look something up on the sensor for each output pixel.
const GLSL_PLACE = `uniform sampler2D uImage; uniform vec2 uOrigin, uPhoto, uAngle; uniform float uStep; uniform int uTurns;
uniform bool uLens; uniform vec4 uDist, uVigA, uVigB; uniform float uFill, uVigK;
bool off;                                                     // beyond the photo's frame (the lens correction can still find picture there)
vec2 sensor(vec2 q, out float r) {                            // q -> place on the sensor (0..1); r = its distance from the centre
  vec2 s = vec2(q.x * uAngle.x + q.y * uAngle.y, -q.x * uAngle.y + q.y * uAngle.x);
  for (int i = 0; i < uTurns; i++) s = vec2(s.y, -s.x);
  off = any(greaterThan(abs(s), uPhoto * .5 + .5));
  float diag = length(uPhoto) * .5; r = length(s) / diag;
  if (uLens) { float k = (1. + r * (uDist.w + r * (uDist.z + r * (uDist.y + r * uDist.x)))) * uFill; s *= k; r *= k; }
  return s / uPhoto + .5;
}
float corner(float r) {                                       // the gain that makes up for the lens's dark corners
  if (!uLens) return 1.;
  r = min(r, 1.05);
  return 1. + uVigK * (((((((uVigA.x * r + uVigA.y) * r + uVigA.z) * r + uVigA.w) * r + uVigB.x) * r + uVigB.y) * r + uVigB.z) * r + uVigB.w) * r;
}`;

// Shared by the steps that read the sensor data itself: as recorded (noise may go below zero), and without its noise (denoise.py).
const GLSL_SENSOR = `uniform usampler2D uSensor, uClean; uniform vec3 uOffset, uGain, uCleanOffset, uCleanGain, uWb; uniform bool uHalf; out vec4 o;
const vec3 WEIGHTS = vec3(.25, .5, .25);
vec3 at(ivec2 p) { return vec3(texelFetch(uSensor, clamp(p, ivec2(0), textureSize(uSensor, 0) - 1), 0).rgb); }
vec3 recorded(ivec2 p) {
  vec3 v = at(p);
  if (uHalf) {                                                // red and blue were read a quarter pixel up-left and down-right of the middle: line them up (cubic)
    float K[4] = float[4](-.0703125, .8671875, .2265625, -.0234375); vec2 s = vec2(0.);
    for (int y = 0; y < 4; y++) for (int x = 0; x < 4; x++) s += K[x] * K[y] * vec2(at(p + ivec2(x - 1, y - 1)).r, at(p + ivec2(1 - x, 1 - y)).b);
    v.rb = s;
  }
  return min((v - uOffset) * uGain, uWb);
}
vec3 calm(ivec2 p) { return min((vec3(texelFetch(uClean, p, 0).rgb) - uCleanOffset) * uCleanGain, uWb); }`;

const GLSL = {
  // Sensor values -> linear camera colours, white-balanced as shot. Rebuilds clipped highlights from the channels that survived.
  // With AI Denoise, uClean is the same photo without its noise and uAmount how much of the noise goes. What is left of it only
  // changes brightness: fine grain, no colour blotches.
  linear: `${GLSL_SENSOR}
uniform sampler2D uLost; uniform float uAmount, uNoisy;
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy); vec3 c = recorded(p);
  if (uAmount > 0.) {
    vec3 still = calm(p), d = c - still, clipped = vec3(0.), base = max(still, 0.) + .002; float t = 0., lost = 0., tl = 0.;
    for (int y = -2; y <= 2; y++) for (int x = -2; x <= 2; x++) {
      float w = exp(-float(x * x + y * y) / 2.88); t += w;
      clipped += w * step(uWb * .97, (at(p + ivec2(x, y) * (uHalf ? 1 : 2)) - uOffset) * uGain);
    }
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
      float w = exp(-float(x * x + y * y) / 1.62); tl += w; lost += w * textureLod(uLost, (gl_FragCoord.xy + vec2(x, y) * 2.) / vec2(textureSize(uSensor, 0)), 0.).r;
    }
    float real = 1. - min(1., uNoisy * tl / max(lost, 1e-6));                 // more than noise can explain: detail the network took for noise
    real *= smoothstep(.9, 1.3, textureLod(uLost, gl_FragCoord.xy / vec2(textureSize(uSensor, 0)), 3.).g / uNoisy);      // (in a wider area as well: a few pixels can be chance)
    vec3 grain = dot(d, WEIGHTS) * base / dot(base, WEIGHTS) * (1. - uAmount);
    c = still + mix(grain, d, max(vec3(real), smoothstep(.1, .5, clipped / t)));      // (clipped areas stay as recorded, to be rebuilt below)
  }
  vec3 full = c / uWb, k = smoothstep(.96, .995, full);
  vec3 r = pow(max(c, 0.), vec3(1. / 3.)), other = vec3(r.g + r.b, r.r + r.b, r.r + r.g) * .5;
  vec3 fixed_ = mix(c, max(c, other * other * other), k);
  float all_ = smoothstep(.9, .995, min(full.r, min(full.g, full.b)));
  o = vec4(mix(fixed_, vec3(max(fixed_.r, max(fixed_.g, fixed_.b))), all_), 1.);
}`,

  // How much AI Denoise changed the brightness around a place, squared and in units of the noise the camera makes at that ISO and
  // brightness (see Developer.NOISE). Half the photo's size. g: the same, but no single place counts for much.
  lost: `${GLSL_SENSOR}
uniform vec2 uNoise;
void main() {
  float s = 0.;
  for (int i = 0; i < 4; i++) {
    ivec2 p = min(ivec2(gl_FragCoord.xy) * 2 + ivec2(i & 1, i >> 1), textureSize(uSensor, 0) - 1); vec3 c = calm(p), w = WEIGHTS * uWb;
    float d = dot(recorded(p) - c, WEIGHTS); s += d * d / dot(w * w * (uHalf ? vec3(.65, .5, .65) : vec3(1.)), max(c, 0.) / uWb * uNoise.x + uNoise.y);
  }
  o = vec4(min(s * .25, 1e4), min(s * .25, 8.), 0., 1.);
}`,

  // Local brightness and haze, small: log2 of the luminance (l) and of the weakest channel (d) with their products, then
  // (after blurring) the guided filter's factors: brightness = r * l + g, haze = b * l + a.
  guide: `uniform sampler2D uImage; uniform vec3 uLuma; uniform vec2 uSize; uniform float uLod; out vec4 o;
void main() {
  vec3 c = textureLod(uImage, gl_FragCoord.xy / uSize, uLod).rgb;
  float l = log2(max(dot(c, uLuma), 1e-4)), d = log2(max(min(c.r, min(c.g, c.b)), 1e-4)); o = vec4(l, l * l, d, l * d);
}`,
  blur: `uniform sampler2D uImage; uniform ivec2 uDir; uniform float uSigma; out vec4 o;
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy), hi = textureSize(uImage, 0) - 1; vec4 s = vec4(0.); float t = 0.;
  for (int i = -14; i <= 14; i++) { float w = exp(-float(i * i) / (2. * uSigma * uSigma)); s += w * texelFetch(uImage, clamp(p + uDir * i, ivec2(0), hi), 0); t += w; }
  o = s / t;
}`,
  coeff: `uniform sampler2D uImage; uniform float uEdge; out vec4 o;
void main() {
  vec4 m = texelFetch(uImage, ivec2(gl_FragCoord.xy), 0); float v = max(0., m.y - m.x * m.x), a = v / (v + uEdge), k = (m.w - m.x * m.z) / (v + .02);
  o = vec4(a, m.x * (1. - a), k, m.z - k * m.x);
}`,

  recolor: `uniform sampler2D uImage; uniform mat3 uColor; out vec4 o;
void main() { o = vec4(uColor * texelFetch(uImage, ivec2(gl_FragCoord.xy), 0).rgb, 1.); }`,

  geometry: `${GLSL_PLACE}
uniform sampler2D uGuide; uniform mat3 uColor; uniform vec3 uLuma; out vec4 o;
vec3 bicubic(vec2 uv) {                                       // Catmull-Rom with 9 bilinear reads
  vec2 size = vec2(textureSize(uImage, 0)), p = uv * size, c = floor(p - .5) + .5, f = p - c;
  vec2 w0 = f * (-.5 + f * (1. - .5 * f)), w1 = 1. + f * f * (-2.5 + 1.5 * f), w2 = f * (.5 + f * (2. - 1.5 * f)), w3 = f * f * (-.5 + .5 * f);
  vec2 w12 = w1 + w2, t0 = (c - 1.) / size, t3 = (c + 2.) / size, t12 = (c + w2 / w12) / size;
  vec3 s = textureLod(uImage, vec2(t0.x, t0.y), 0.).rgb * w0.x * w0.y + textureLod(uImage, vec2(t12.x, t0.y), 0.).rgb * w12.x * w0.y + textureLod(uImage, vec2(t3.x, t0.y), 0.).rgb * w3.x * w0.y
         + textureLod(uImage, vec2(t0.x, t12.y), 0.).rgb * w0.x * w12.y + textureLod(uImage, t12, 0.).rgb * w12.x * w12.y + textureLod(uImage, vec2(t3.x, t12.y), 0.).rgb * w3.x * w12.y
         + textureLod(uImage, vec2(t0.x, t3.y), 0.).rgb * w0.x * w3.y + textureLod(uImage, vec2(t12.x, t3.y), 0.).rgb * w12.x * w3.y + textureLod(uImage, t3, 0.).rgb * w3.x * w3.y;
  return s;
}
float lanczos(float x) { x = abs(x); return x < 1e-3 ? 1. : x >= 2. ? 0. : 2. * sin(3.14159265 * x) * sin(1.57079633 * x) / (9.8696044 * x * x); }
vec3 shrink(vec2 uv, float perPixel) {                        // Lanczos, as sharp as shrinking the finished photo; on square roots, so bright spots get no dark rims
  int level = int(floor(log2(perPixel))); float k = perPixel / exp2(float(level));
  ivec2 hi = textureSize(uImage, level) - 1; vec2 p = uv * vec2(hi + 1) - .5; ivec2 from = ivec2(ceil(p - 2. * k)), to = ivec2(floor(p + 2. * k)); vec3 s = vec3(0.); float t = 0.;
  for (int y = from.y; y <= to.y; y++) { float wy = lanczos((float(y) - p.y) / k); for (int x = from.x; x <= to.x; x++) {
    vec3 v = texelFetch(uImage, clamp(ivec2(x, y), ivec2(0), hi), level).rgb; float w = wy * lanczos((float(x) - p.x) / k); s += w * sign(v) * sqrt(abs(v)); t += w; } }
  s /= t; return s * abs(s);
}
void main() {
  vec2 q = uOrigin + gl_FragCoord.xy * uStep; float r;
  vec2 uv = sensor(q, r);
  bool hide = off || any(lessThan(uv, vec2(-.0005))) || any(greaterThan(uv, vec2(1.0005)));     // marked, but with the colour of the edge, so smoothing and sharpening don't mix in black
  float perPixel = uStep * float(textureSize(uImage, 0).x) / uPhoto.x;   // texels under one output pixel
  vec3 c;
  if (perPixel <= 1.05) c = bicubic(uv);
  else c = shrink(uv, perPixel);
  float l = log2(max(dot(c, uLuma), 1e-4)); vec2 g = textureLod(uGuide, uv, 0.).rg; float local = g.x * l + g.y;
  float gain = corner(r); c *= gain; local += log2(gain);
  o = vec4(uColor * c, hide ? -30. : local);
}`,

  // For the finished pixels: brightness of their close surroundings (texture works on what differs from it) and the haze over them.
  around: `${GLSL_PLACE}
uniform sampler2D uSource, uFine, uGuide; out vec4 o;
void main() {
  float r; vec2 uv = sensor(uOrigin + gl_FragCoord.xy * uStep, r); float gain = log2(corner(r));
  float l = log2(max(dot(texelFetch(uSource, ivec2(gl_FragCoord.xy), 0).rgb, LUMA), 1e-4)) - gain;
  vec4 f = textureLod(uFine, uv, 0.), g = textureLod(uGuide, uv, 0.);
  o = vec4(f.x * l + f.y + gain, min(g.z * l + g.w, l) + gain, 0., 1.);
}`,

  // One brush stroke (or a part of it), and laying it over the ones before: x = what stays of the mask below, y = what is added to it.
  stroke: `uniform vec2 uPoints[64], uSize; uniform int uCount; uniform float uRadius, uSoft, uLong; out vec4 o;
void main() {
  vec2 m = (gl_FragCoord.xy / uSize - .5) * uSize / uLong; float d = distance(m, uPoints[0]);
  for (int i = 1; i < uCount; i++) { vec2 a = uPoints[i - 1], b = uPoints[i] - a, v = m - a; d = min(d, length(v - b * clamp(dot(v, b) / max(dot(b, b), 1e-12), 0., 1.))); }
  o = vec4(1. - smoothstep(1. - uSoft, 1., d / uRadius));
}`,
  lay: `uniform sampler2D uImage; uniform float uAdd; out vec4 o;
void main() { o = vec4(0., uAdd, 0., texelFetch(uImage, ivec2(gl_FragCoord.xy), 0).r); }`,

  // How much each of four masks covers a pixel. uKind: 1 subject, 2 linear, 3 radial, 4 brush only, 0 unused.
  masks: `${GLSL_PLACE}
uniform sampler2D uSubject, uBrush0, uBrush1, uBrush2, uBrush3; uniform vec4 uShape[4]; uniform vec3 uRound[4]; uniform float uKind[4], uInvert[4]; out vec4 o;
float subject(vec2 uv) {                                      // enlarged with a cubic B-spline, so the edge shows no steps
  vec2 size = vec2(textureSize(uSubject, 0)), p = uv * size - .5, c = floor(p), f = p - c, g = 1. - f;
  vec2 w0 = g * g * g / 6., w1 = 2. / 3. - .5 * f * f * (2. - f), w3 = f * f * f / 6., w2 = 1. - w0 - w1 - w3, a = w0 + w1, b = w2 + w3;
  vec2 lo = (c - .5 + w1 / a) / size, hi = (c + 1.5 + w3 / b) / size;
  return a.y * (a.x * textureLod(uSubject, lo, 0.).r + b.x * textureLod(uSubject, vec2(hi.x, lo.y), 0.).r) + b.y * (a.x * textureLod(uSubject, vec2(lo.x, hi.y), 0.).r + b.x * textureLod(uSubject, hi, 0.).r);
}
void main() {
  float r; vec2 uv = sensor(uOrigin + gl_FragCoord.xy * uStep, r), m = (uv - .5) * uPhoto / max(uPhoto.x, uPhoto.y);
  vec2 brush[4] = vec2[4](textureLod(uBrush0, uv, 0.).xy, textureLod(uBrush1, uv, 0.).xy, textureLod(uBrush2, uv, 0.).xy, textureLod(uBrush3, uv, 0.).xy);
  vec4 all_ = vec4(0.);
  for (int i = 0; i < 4; i++) {
    float w = 0.; vec4 s = uShape[i];
    if (uKind[i] < .5) continue;
    if (uKind[i] < 1.5) w = smoothstep(.3, .9, subject(uv));   // drawn in a little: what lies behind must not shine through at the edge
    else if (uKind[i] < 2.5) { vec2 d = s.zw - s.xy; w = 1. - smoothstep(0., 1., dot(m - s.xy, d) / max(dot(d, d), 1e-9)); }
    else if (uKind[i] < 3.5) { vec2 d = m - s.xy; vec3 a = uRound[i]; w = 1. - smoothstep(1. - a.z, 1., length(vec2(d.x * a.x + d.y * a.y, -d.x * a.y + d.y * a.x) / s.zw)); }
    if (uInvert[i] > .5) w = 1. - w;
    all_[i] = w * brush[i].x + brush[i].y;
  }
  o = all_;
}`,

  // One level of an a-trous wavelet that smooths only what noise could explain. Works on square roots, where noise is even;
  // uFloor straightens the root near black, where noise no longer shrinks with the light.
  denoise: `uniform sampler2D uImage; uniform int uGap; uniform float uLumaNoise, uColorNoise, uFloor, uStray, uNoise; out vec4 o;
vec3 split(vec3 c) { c /= sqrt(abs(c) + uFloor); float y = (c.r + 2. * c.g + c.b) * .25; return vec3(y, c.r - y, c.b - y); }
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy), hi = textureSize(uImage, 0) - 1; vec4 src = texelFetch(uImage, p, 0); vec3 m = split(src.rgb);
  float K[3] = float[3](.375, .25, .0625); vec3 s = vec3(0.); vec2 t = vec2(0.);
  float around = 0., squares = 0., agree = 0., ks = 1. / max(uStray * uStray, 1e-9), kl = 1. / max(uLumaNoise * uLumaNoise, 1e-9), kc = 1. / max(uColorNoise * uColorNoise, 1e-9);
  for (int y = -2; y <= 2; y++) for (int x = -2; x <= 2; x++) {
    vec3 n = split(texelFetch(uImage, clamp(p + ivec2(x, y) * uGap, ivec2(0), hi), 0).rgb), d = n - m; float w = K[abs(x)] * K[abs(y)];
    float wl = w * exp(-d.x * d.x * kl), wc = w * exp(-dot(d.yz, d.yz) * kc - d.x * d.x * kc * .5);
    s += vec3(n.x * wl, n.yz * wc); t += vec2(wl, wc);
    if ((x | y) != 0) { around += n.x * w; squares += n.x * n.x * w; agree += w * exp(-d.x * d.x * ks); }
  }
  // A pixel hardly any neighbour agrees with (even allowing for noise) is a stray one: it takes the value around it. Only where
  // the neighbours agree with each other, though: among leaves or hair, every pixel would count as stray and the detail be gone.
  const float REST = 1. - .375 * .375; around /= REST;
  float stray = uStray > 0. ? (1. - smoothstep(.1, .27, agree / REST)) * (1. - smoothstep(1.5, 2.25, sqrt(max(squares / REST - around * around, 0.)) / uNoise)) : 0.;
  vec3 r = vec3(uLumaNoise > 0. ? mix(s.x / t.x, around, stray) : m.x, uColorNoise > 0. ? s.yz / t.y : m.yz);
  vec3 c = vec3(r.x + r.y, r.x - (r.y + r.z) * .5, r.x + r.z);
  vec3 q = c * c; o = vec4(sign(c) * (q + sqrt(q * q + 4. * uFloor * q)) * .5, src.a);
}`,

  sharpen: `uniform sampler2D uImage; uniform float uAmount, uRadius, uNoise; out vec4 o;
float bright(ivec2 p) { return sqrt(max(dot(texelFetch(uImage, p, 0).rgb, LUMA), 0.)); }
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy), hi = textureSize(uImage, 0) - 1; vec4 c = texelFetch(uImage, p, 0); float y = bright(p), s = 0., t = 0.;
  for (int j = -2; j <= 2; j++) for (int i = -2; i <= 2; i++) { float w = exp(-float(i * i + j * j) / (2. * uRadius * uRadius)); s += w * bright(clamp(p + ivec2(i, j), ivec2(0), hi)); t += w; }
  float d = y - s / t; d *= smoothstep(uNoise, uNoise * 4., abs(d));       // leaves grain alone
  float k = clamp(max(y + uAmount * d, 0.) / max(y, 1e-4), .5, 2.);
  o = vec4(c.rgb * k * k, c.a);
}`,

  finish: `uniform sampler2D uImage, uTone, uAround; uniform mat3 uBalance; uniform float uExposure, uHighlights, uShadows, uVibrance, uSaturation, uFlip, uDim; uniform vec3 uOutside; uniform vec4 uKeep; out vec4 o;
uniform float uTexture, uClarity, uDehaze, uAir, uVignette, uStep; uniform vec2 uOrigin; uniform vec4 uCrop; uniform vec3 uMix[8]; uniform bool uMixer, uWarn;
uniform sampler2D uMaskA, uMaskB; uniform int uMasks, uShow; uniform vec4 uLocal[${MASK_MAX * 3}]; uniform vec3 uGrade[4], uZones; uniform bool uGraded; uniform vec2 uGrain;
const float HUES[9] = float[9](.384, .96, 1.745, 2.478, 3.403, 4.45, 5.236, 6.021, 6.667);      // the mixer's colours around the circle, and red again
float tone(float x) { float i = pow(clamp(x / ${LUT_MAX}.0, 0., 1.), 1. / 2.4) * ${LUT_SIZE - 1}.0; int a = int(i); return mix(texelFetch(uTone, ivec2(a, 0), 0).r, texelFetch(uTone, ivec2(min(a + 1, ${LUT_SIZE - 1}), 0), 0).r, fract(i)); }
vec3 decode(vec3 v) { return mix(v / 12.92, pow((max(v, 0.) + .055) / 1.055, vec3(2.4)), step(.04045, v)); }
vec3 encode(vec3 v) { return mix(v * 12.92, 1.055 * pow(max(v, 1e-6), vec3(1. / 2.4)) - .055, step(.0031308, v)); }
vec3 root(vec3 v) { return sign(v) * pow(abs(v), vec3(1. / 3.)); }
const vec3 LUMA709 = vec3(.2126, .7152, .0722);
const mat3 SRGB = mat3(1.660496, -.124547, -.018151, -.587656, 1.132895, -.100597, -.072840, -.008348, 1.118748);
const mat3 LMS = mat3(.4122214708, .2119034982, .0883024619, .5363325363, .6806995451, .2817188376, .0514459929, .1073969566, .6299787005);
const mat3 LAB = mat3(.2104542553, 1.9779984951, .0259040371, .7936177850, -2.4285922050, .7827717662, -.0040720468, .4505937099, -.8086757660);
float hash(ivec2 p) { uvec2 v = uvec2(p) * 1664525u + 1013904223u; v.x += v.y * 1664525u; v.y += v.x * 1664525u; v ^= v >> 16; v.x += v.y * 1664525u; v.y += v.x * 1664525u; v ^= v >> 16; return float(v.x) / 2147483648. - 1.; }
float film(vec2 q) {                                          // soft random dots one unit apart, spread 1; the same at the same place in every tile
  vec2 b = floor(q), f = q - b; float s = 0., t = 0.;
  for (int y = -1; y <= 2; y++) for (int x = -1; x <= 2; x++) { vec2 d = f - vec2(x, y); float w = exp(-1.6 * dot(d, d)); s += w * hash(ivec2(b) + ivec2(x, y)); t += w * w; }
  return s / sqrt(t / 3.);
}
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy); if (uFlip > 0.) p.y = int(uFlip) - 1 - p.y;
  vec4 src = texelFetch(uImage, p, 0);
  float hide = p.x < int(uKeep.x) || p.y < int(uKeep.y) || p.x >= int(uKeep.z) || p.y >= int(uKeep.w) ? uDim : 0.;     // outside the crop
  if (src.a < -25. || hide >= 1.) { o = vec4(uOutside, 1.); return; }
  vec4 light = vec4(uExposure, 0., uHighlights, uShadows), color = vec4(0., 0., uSaturation, uTexture), air = vec4(uClarity, uDehaze, 0., 0.); float shown = 0.;    // see LOCAL_KEYS
  if (uMasks > 0) {
    vec4 wa = texelFetch(uMaskA, p, 0), wb = texelFetch(uMaskB, p, 0);
    for (int i = 0; i < uMasks; i++) { float w = i < 4 ? wa[i] : wb[i - 4]; light += w * uLocal[i * 3]; color += w * uLocal[i * 3 + 1]; air += w * uLocal[i * 3 + 2]; if (i == uShow) shown = w; }
    air.y = clamp(air.y, -1., 1.); light.y = clamp(light.y, -1., 1.);
  }
  vec2 q = uOrigin + (vec2(p) + .5) * uStep;
  vec3 c = src.rgb; float around = src.a, detail = 0.;
  if (air.x != 0.) { float d = log2(max(dot(c, LUMA), 1e-4)) - src.a; detail = air.x * .75 * d / (1. + .7 * abs(d)) * smoothstep(-10., -6., src.a + light.x) * (1. - .6 * smoothstep(-2., .5, src.a + light.x)); }
  if (color.w != 0.) { float d = log2(max(dot(c, LUMA), 1e-4)) - texelFetch(uAround, p, 0).r; detail += color.w * .9 * d / (1. + 1.2 * abs(d)); }
  if (air.y > 0.) {                                          // haze adds the same light everywhere: take it off, and stretch what is left
    float veil = .85 * air.y * min(exp2(texelFetch(uAround, p, 0).g), uAir), left = 1. - veil / uAir, base = exp2(around);
    c = max(c - veil, 0.) / left; around = log2(max((base - min(veil, .9 * base)) / left, 1e-5));
  } else if (air.y < 0.) c += (uAir * .7 - c) * -air.y * .4;
  float local = around + light.x;
  float ev = light.x + detail + 2. * light.z * smoothstep(-3.5, .5, local) + 2. * light.w * (1. - smoothstep(-8., -2.5, local));
  if (uVignette != 0.) ev += 2.2 * uVignette * smoothstep(.35, 1.1, length((q - uCrop.xy) / uCrop.zw) * .7071);
  c = max(uBalance * c, 0.) * exp2(ev);
  if (color.x != 0. || color.y != 0.) { vec3 g = exp2(color.x * vec3(.42, 0., -.6) + color.y * vec3(.2, -.25, .2)); c *= g / dot(g, LUMA); }
  // The tone curve goes on the strongest and weakest channel, and the middle one keeps its place between them: hues stay put.
  float hi = max(c.r, max(c.g, c.b)), lo = min(c.r, min(c.g, c.b)), th = tone(hi), tl = tone(lo);
  if (light.y != 0.) { th += 1.7 * light.y * th * (1. - th) * (th - .42); tl += 1.7 * light.y * tl * (1. - tl) * (tl - .42); }      // as in toneTable()
  float top = max(c.b, 1e-6), sky = smoothstep(0., .1, (c.b - c.g) / top) * smoothstep(0., .1, (c.g - c.r) / top);
  c = SRGB * decode(clamp(tl + (c - lo) / max(hi - lo, 1e-7) * (th - tl), 0., 1.));
  // Two habits of the camera's own look: bright colours keep a little more colour than the curve leaves them, blue skies a lot more.
  float y = dot(c, LUMA709); c = y + (c - y) * (1. + smoothstep(.15, .7, y) * (.2 + .6 * sky));
  if (uVibrance != 0. || color.z != 0. || uMixer || uGraded) {
    vec3 lab = LAB * root(LMS * c); float chroma = length(lab.yz);
    float k = (1. + color.z) * (1. + uVibrance * (1. - smoothstep(.02, .24, chroma)));
    if (uMixer) {                                             // each colour shares the change of the two mixer colours it lies between
      float hue = atan(lab.z, lab.y); if (hue < HUES[0]) hue += 6.28318531;
      int i = 0; while (i < 7 && hue >= HUES[i + 1]) i++;
      vec3 m = mix(uMix[i], uMix[(i + 1) & 7], smoothstep(0., 1., (hue - HUES[i]) / (HUES[i + 1] - HUES[i]))); float much = smoothstep(.004, .06, chroma);
      float turn = m.x * .55 * much, sn = sin(turn), cs = cos(turn); lab.yz = vec2(lab.y * cs - lab.z * sn, lab.y * sn + lab.z * cs);
      float gain = exp2(m.z * .45 * much); if (gain > 1.) gain /= 1. + pow(max(lab.x, 0.), 4.) * (gain - 1.);      // brighter, but never up to plain white
      k *= 1. + m.y; lab *= vec3(gain, vec2(gain > 1. ? gain : sqrt(gain)));      // a darker color gets richer
    }
    lab.yz *= max(k, 0.);
    if (uGraded) {                                            // uZones: where shadows end, where highlights begin, half the width of the change
      float x = lab.x, s = 1. - smoothstep(uZones.x - uZones.z, uZones.x + uZones.z, x), h = smoothstep(uZones.y - uZones.z, uZones.y + uZones.z, x);
      vec3 g = uGrade[3] + s * uGrade[0] + (1. - s - h) * uGrade[1] + h * uGrade[2]; float gain = exp2(g.z); if (gain > 1.) gain /= 1. + pow(max(x, 0.), 4.) * (gain - 1.);
      lab.yz += g.xy * smoothstep(0., .2, x); lab *= gain;
    }
    vec3 lms = inverse(LAB) * lab; c = inverse(LMS) * (lms * lms * lms);
  }
  y = clamp(dot(c, LUMA709), 0., 1.); vec3 d = c - y;                                                 // pull colours sRGB can't show towards grey
  vec3 room = mix(vec3(y) / max(-d, 1e-6), vec3(1. - y) / max(d, 1e-6), step(0., d)); c = y + d * min(1., min(room.r, min(room.g, room.b)));
  float dither = fract(52.9829189 * fract(dot(vec2(p), vec2(.06711056, .00583715)))) - .5;  // hides banding in skies
  c = encode(clamp(c, 0., 1.)); float least = min(c.r, min(c.g, c.b)), most = max(c.r, max(c.g, c.b));
  if (uGrain.x > 0.) { y = dot(c, LUMA709); c = clamp(c + uGrain.x * film(q / uGrain.y) * (.12 + 1.76 * sqrt(max(y * (1. - y), 0.))), 0., 1.); }
  if (uWarn) { if (least > .991) c = vec3(1., .16, .12); else if (most < .005) c = vec3(.16, .38, 1.); }     // no detail left here
  c = mix(c, vec3(1.), clamp(air.z, 0., 1.));
  if (uShow >= 0) c = mix(c, vec3(.93, .16, .14), .55 * clamp(shown, 0., 1.));
  o = vec4(mix(c, uOutside, hide) + dither / 255., 1.);
}`,
};

// ---------------------------------------------------------------------------
// The developer
// ---------------------------------------------------------------------------
class Developer {
  constructor(canvas) {
    this.canvas = canvas;
    const gl = this.gl = canvas.getContext('webgl2', { alpha: false, antialias: false, depth: false, stencil: false, powerPreference: 'high-performance' });
    if (!gl || !gl.getExtension('EXT_color_buffer_float')) throw new Error(t('dev_no_gpu'));
    this.programs = {};
    this.targets = {};
    this.keys = {};
    gl.bindVertexArray(gl.createVertexArray());
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.pixelStorei(gl.PACK_ALIGNMENT, 1);
    this.toneTex = this.texture(gl.R32F, LUT_SIZE, 1, gl.NEAREST);
    this.untouched = this.texture(gl.RGBA8, 1, 1, gl.NEAREST);       // the brush map of a mask nobody painted on
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([255, 0, 0, 0]));
    this.brushes = [];
  }

  program(name) {
    if (this.programs[name]) return this.programs[name];
    const gl = this.gl, prog = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, GLSL_VERTEX], [gl.FRAGMENT_SHADER, GLSL_HEAD + GLSL[name]]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(`${name}: ${gl.getShaderInfoLog(s)}`);
      gl.attachShader(prog, s);
    }
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(`${name}: ${gl.getProgramInfoLog(prog)}`);
    const uniforms = {};
    for (let i = 0, n = gl.getProgramParameter(prog, gl.ACTIVE_UNIFORMS) || 0; i < n; i++) {
      const u = gl.getActiveUniform(prog, i);
      uniforms[u.name] = { at: gl.getUniformLocation(prog, u.name), type: u.type };
    }
    return (this.programs[name] = { prog, uniforms });
  }

  texture(format, w, h, filter, levels = 1) {
    const gl = this.gl, tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texStorage2D(gl.TEXTURE_2D, levels, format, w, h);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, levels > 1 ? gl.LINEAR_MIPMAP_LINEAR : filter);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return tex;
  }

  makeTarget(format, w, h, filter, levels) {
    const gl = this.gl, tex = this.texture(format, w, h, filter, levels), fbo = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    return { tex, fbo, w, h };
  }

  freeTarget(target) {
    if (!target) return;
    this.gl.deleteTexture(target.tex);
    this.gl.deleteFramebuffer(target.fbo);
  }

  /** A reusable render target, remade when its size changes. */
  target(name, w, h, format = this.gl.RGBA16F) {
    const old = this.targets[name];
    if (old && old.w === w && old.h === h) return old;
    this.freeTarget(old);
    return (this.targets[name] = this.makeTarget(format, w, h, this.gl.NEAREST));
  }

  draw(name, target, uniforms) {
    const gl = this.gl, { prog, uniforms: known } = this.program(name);
    gl.useProgram(prog);
    gl.bindFramebuffer(gl.FRAMEBUFFER, target ? target.fbo : null);
    gl.viewport(0, 0, target ? target.w : this.canvas.width, target ? target.h : this.canvas.height);
    let unit = 0;
    for (const [key, value] of Object.entries(uniforms)) {
      const u = known[key];
      if (!u) continue;                          // optimised away
      switch (u.type) {
        case gl.SAMPLER_2D: case gl.UNSIGNED_INT_SAMPLER_2D:
          gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, value); gl.uniform1i(u.at, unit++); break;
        case gl.FLOAT: if (Array.isArray(value)) gl.uniform1fv(u.at, value); else gl.uniform1f(u.at, value); break;
        case gl.INT: case gl.BOOL: gl.uniform1i(u.at, value); break;
        case gl.FLOAT_VEC2: gl.uniform2fv(u.at, value); break;
        case gl.INT_VEC2: gl.uniform2iv(u.at, value); break;
        case gl.FLOAT_VEC3: gl.uniform3fv(u.at, value); break;
        case gl.FLOAT_VEC4: gl.uniform4fv(u.at, value); break;
        case gl.FLOAT_MAT3: gl.uniformMatrix3fv(u.at, true, value); break;
      }
    }
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.activeTexture(gl.TEXTURE0);
  }

  /** Put a decoded photo on the graphics card. info: raw.describe(); size: 'half' or 'full'. */
  load(info, size, pixels) {
    const gl = this.gl, { w, h } = info[size];
    if (Math.max(w, h) > gl.getParameter(gl.MAX_TEXTURE_SIZE)) throw new Error(t('dev_no_gpu'));
    const image = this.makeTarget(gl.RGBA16F, w, h, gl.LINEAR, Math.floor(Math.log2(Math.max(w, h))) + 1);

    // Camera -> Rec. 2020, with the camera's own white kept white.
    const toCamera = mat.mul(info.matrix.flat(), XYZ_FROM_REC2020);
    for (let r = 0; r < 3; r++) { const sum = toCamera[r * 3] + toCamera[r * 3 + 1] + toCamera[r * 3 + 2]; for (let c = 0; c < 3; c++) toCamera[r * 3 + c] /= sum; }
    const color = mat.inv(toCamera);
    const luma = [0, 1, 2].map(c => 0.2627 * color[c] + 0.678 * color[c + 3] + 0.0593 * color[c + 6]);

    const photo = { id: 0, info, size, image, sensor: this.sensorTexture(w, h, pixels), clean: null, lost: null, amount: 0, fine: null, color, toCamera, luma, fill: info.lens ? lensFill(info) : 1 };
    this.expose(photo, 0);
    photo.guide = this.surroundings(photo, 348, 7, 0.3, g => { photo.air = g; });
    return photo;
  }

  sensorTexture(w, h, pixels) {
    const gl = this.gl, tex = this.texture(gl.RGB16UI, w, h, gl.NEAREST);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, w, h, gl.RGB_INTEGER, gl.UNSIGNED_SHORT, pixels);
    return tex;
  }

  /** Give a photo its pixels without noise (denoise.py), as large as its own. How much of them shows is up to e.ai_denoise. */
  setClean(photo, pixels) {
    const gl = this.gl, { w, h } = photo.image, { iso } = photo.info;
    if (photo.clean) return;
    photo.clean = this.sensorTexture(w, h, pixels);
    photo.lost = this.makeTarget(gl.RG16F, Math.ceil(w / 2), Math.ceil(h / 2), gl.LINEAR, 4);
    this.draw('lost', photo.lost, { ...this.sensorOf(photo), uNoise: [Developer.NOISE[0] * iso, (Developer.NOISE[1] * iso) ** 2] });
    gl.bindTexture(gl.TEXTURE_2D, photo.lost.tex);
    gl.generateMipmap(gl.TEXTURE_2D);
  }

  /** What the steps that read a photo's sensor data need (GLSL_SENSOR). */
  sensorOf({ info, size, sensor, clean }) {
    return { uSensor: sensor, uClean: clean || sensor, uOffset: info[size].offset, uGain: info[size].gain, uCleanOffset: info.full.offset, uCleanGain: info.full.gain, uWb: info.wb, uHalf: size === 'half' };
  }

  /** Turn a photo's sensor data into the picture everything else starts from, with AI Denoise at strength amount (0..1). */
  expose(photo, amount) {
    const gl = this.gl, { image } = photo;
    this.draw('linear', image, { ...this.sensorOf(photo), uLost: (photo.lost || { tex: this.untouched }).tex, uAmount: amount, uNoisy: photo.size === 'half' ? 1.8 : 2.5 });
    gl.bindTexture(gl.TEXTURE_2D, image.tex);
    gl.generateMipmap(gl.TEXTURE_2D);
    photo.amount = amount;
    photo.id = ++Developer.count;                // whatever was kept of it is out of date
    this.freeTarget(photo.fine);
    photo.fine = null;
  }

  /** A guided filter's factors for a photo (see "guide" in GLSL): local brightness that follows strong edges. width: of the
      small copy it is measured on; sigma: how far it looks, in pixels of that copy; edge: contrast that counts as an edge.
      air: receives the brightness of the photo's haziest part. */
  surroundings(photo, width, sigma, edge, air = null) {
    const gl = this.gl, { image, luma } = photo, gw = Math.min(width, image.w), gh = Math.round(gw * image.h / image.w);
    const a = this.target('guideA' + gw, gw, gh, gl.RGBA32F), b = this.target('guideB' + gw, gw, gh, gl.RGBA32F);
    this.draw('guide', a, { uImage: image.tex, uLuma: luma, uSize: [gw, gh], uLod: Math.max(0, Math.log2(image.w / gw)) });
    this.draw('blur', b, { uImage: a.tex, uDir: [1, 0], uSigma: sigma });
    this.draw('blur', a, { uImage: b.tex, uDir: [0, 1], uSigma: sigma });
    if (air) {
      const px = new Float32Array(gw * gh * 4);
      gl.readPixels(0, 0, gw, gh, gl.RGBA, gl.FLOAT, px);
      const weakest = new Float32Array(gw * gh).map((_, i) => px[i * 4 + 2]).sort();
      air(clamp(Math.pow(2, weakest[Math.floor(weakest.length * 0.995)]), 0.02, 1.5));
    }
    this.draw('coeff', b, { uImage: a.tex, uEdge: edge });
    this.draw('blur', a, { uImage: b.tex, uDir: [1, 0], uSigma: sigma });
    const out = this.makeTarget(gl.RGBA16F, gw, gh, gl.LINEAR);
    this.draw('blur', out, { uImage: a.tex, uDir: [0, 1], uSigma: sigma });
    return out;
  }

  /** Tell the engine where a photo's subject is: side x side grey bytes over the whole sensor, or null when it has none. */
  setMatte(photo, side, bytes) {
    const gl = this.gl;
    photo.matte = null;
    if (!bytes) return;
    const tex = this.texture(gl.R8, side, side, gl.LINEAR);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, side, side, gl.RED, gl.UNSIGNED_BYTE, bytes);
    photo.matte = { tex, fbo: null };
  }

  unload(photo) {
    if (!photo) return;
    photo.gone = true;
    this.freeTarget(photo.matte);
    if (this.cleanKey && this.cleanKey.startsWith(photo.id + '|')) this.cleanKey = null;
    for (const tex of [photo.sensor, photo.clean]) if (tex) this.gl.deleteTexture(tex);
    this.freeTarget(photo.lost);
    this.freeTarget(photo.image);
    this.freeTarget(photo.guide);
    this.freeTarget(photo.fine);
  }

  /** Smooth noise out of target `out`, using `spare` in turns; returns the two swapped so that the result comes first.
      noise: expected at full brightness, per pixel. size: how many full-size pixels one pixel of the target covers. */
  denoise(out, spare, e, noise, size) {
    const nl = (e.nr_luma || 0) / 100, nc = (e.nr_color || 0) / 100;
    for (let gap = 1; gap === 1 || gap * size <= 16; gap *= 2) {
      const fade = 1 / Math.sqrt(gap);           // coarser levels carry less noise
      this.draw('denoise', spare, { uImage: out.tex, uGap: gap, uNoise: noise * fade, uFloor: 10 * noise * noise, uStray: gap * size < 4 ? noise * 3 * fade * Math.min(1, nl * 5) : 0, uLumaNoise: 4.5 * nl * noise * fade, uColorNoise: 11 * nc * noise * fade });
      [out, spare] = [spare, out];
    }
    return [out, spare];
  }

  /** A noise-free copy of a photo in Rec. 2020 that shrunk views sample, so they show what shrinking an export would:
      smoothing after shrinking can't tell fine detail from noise. Kept for the photo drawn last. */
  clean(photo, e, noise) {
    const gl = this.gl, { w, h } = photo.image, key = `${photo.id}|${e.nr_luma || 0}|${e.nr_color || 0}`;
    if (this.cleanKey === key) return this.cleaned.tex;
    if (!this.cleaned || this.cleaned.w !== w || this.cleaned.h !== h) {
      this.freeTarget(this.cleaned);
      this.cleaned = this.makeTarget(gl.RGBA16F, w, h, gl.LINEAR, Math.floor(Math.log2(Math.max(w, h))) + 1);
    }
    const spare = this.target('cleanB', w, h);
    this.draw('recolor', this.cleaned, { uImage: photo.image.tex, uColor: photo.color });
    const [out] = this.denoise(this.cleaned, spare, e, noise, photo.info.width / w);
    if (out !== this.cleaned) this.draw('recolor', this.cleaned, { uImage: out.tex, uColor: mat.diag([1, 1, 1]) });
    gl.bindTexture(gl.TEXTURE_2D, this.cleaned.tex);
    gl.generateMipmap(gl.TEXTURE_2D);
    this.cleanKey = key;
    return this.cleaned.tex;
  }

  /** Everything before the tone steps, for a viewport. slot names the set of targets to use and keep. */
  detail(photo, e, view, slot) {
    const ai = photo.clean ? (e.ai_denoise || 0) / 100 : 0;
    if (photo.amount !== ai) this.expose(photo, ai);
    if (ai) e = { ...e, nr_luma: 0, nr_color: 0 };           // nothing left to do for them
    const { info } = photo, { w, h, step } = view, place = this.place(photo, e, view);
    const key = JSON.stringify([photo.id, w, h, place.uOrigin, step, place.uLens, place.uAngle, place.uTurns, e.sharpen, e.nr_luma, e.nr_color]);
    if (this.keys[slot] && this.keys[slot].key === key && this.targets[slot + 'A'] && this.targets[slot + 'A'].w === w) return this.keys[slot].out;
    let out = this.target(slot + 'A', w, h), spare = this.target(slot + 'B', w, h);
    // Expected noise grows with the square root of ISO. A half-size photo averages some of it, and so does a shrunk view.
    const noisy = e.nr_luma > 0 || e.nr_color > 0, half = photo.image.w < info.width, shrink = Math.max(1, step * photo.image.w / info.width);
    const grain = 0.0022 * Math.sqrt(info.iso / 100) * (half ? 0.7 : 1), noise = grain / shrink;
    const clean = noisy && half && shrink > 1 ? this.clean(photo, e, grain) : null;
    this.draw('geometry', out, {
      ...place, uImage: clean || photo.image.tex, uGuide: photo.guide.tex, uColor: clean ? mat.diag([1, 1, 1]) : photo.color, uLuma: clean ? [0.2627, 0.678, 0.0593] : photo.luma,
    });
    if (noisy && !clean) [out, spare] = this.denoise(out, spare, e, noise, shrink * info.width / photo.image.w);
    if (e.sharpen > 0) {
      const amount = e.sharpen / 100 * 1.6 / Math.max(1, step) + (half && shrink > 1 ? Developer.CRISP : 0);
      this.draw('sharpen', spare, { uImage: out.tex, uAmount: amount, uRadius: Math.max(0.6, 0.9 / Math.max(step, 0.5)), uNoise: noise * (1 - (0.9 * ai || 0.7 * (e.nr_luma || 0) / 100)) });
      [out, spare] = [spare, out];
    }
    this.keys[slot] = { key, out };
    return out;
  }

  /** Where a viewport lies on the sensor, as uniforms. */
  place({ info, fill }, e, { x, y, step }) {
    const lens = !!info.lens && e.lens !== false, angle = (e.angle || 0) * Math.PI / 180;
    return { uOrigin: [x, y], uStep: step, uPhoto: [info.width, info.height], uAngle: [Math.cos(angle), Math.sin(angle)], uTurns: photoTurns(info, e), uLens: lens,
      ...(lens ? { uDist: info.lens.d, uVigA: info.lens.v.slice(0, 4), uVigB: info.lens.v.slice(4), uVigK: info.lens.vs, uFill: fill } : {}) };
  }

  /** What texture and dehaze need to know about each pixel's surroundings. source: the result of detail(). */
  around(photo, e, view, slot, source) {
    const { key } = this.keys[slot], name = slot + 'Around', old = this.targets[name];
    if (this.keys[name] === key && old && old.w === view.w && old.h === view.h) return old;
    if (!photo.fine) photo.fine = this.surroundings(photo, 1392, 3, 0.08);
    const out = this.target(name, view.w, view.h);
    this.draw('around', out, { ...this.place(photo, e, view), uSource: source.tex, uFine: photo.fine.tex, uGuide: photo.guide.tex });
    this.keys[name] = key;
    return out;
  }

  /** The painted part of the mask with this number, as a texture. While a stroke grows, only that stroke is drawn again. */
  brushMap(photo, strokes, number) {
    if (!strokes || !strokes.length) return this.untouched;
    const gl = this.gl, { width, height } = photo.info, w = 1392, hgt = Math.round(w * height / width), keyOf = list => JSON.stringify(list);      // (the same for both sizes of a photo)
    const map = this.brushes[number] || (this.brushes[number] = {}), key = keyOf(strokes), below = keyOf(strokes.slice(0, -1));
    if (map.key === key) return map.out.tex;
    for (const part of ['base', 'out']) if (!map[part] || map[part].h !== hgt) { this.freeTarget(map[part]); map[part] = this.makeTarget(gl.RGBA8, w, hgt, gl.LINEAR); map.key = map.baseKey = null; }
    const one = this.target('stroke', w, hgt, gl.RGBA8);
    const lay = (stroke, onto) => {
      gl.bindFramebuffer(gl.FRAMEBUFFER, one.fbo);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.BLEND);
      gl.blendEquation(gl.MAX);
      for (let i = 0, n = stroke.p.length / 2; i === 0 || i < n - 1; i += 63) {
        const part = stroke.p.slice(i * 2, (i + 64) * 2);
        this.draw('stroke', one, { 'uPoints[0]': part, uCount: part.length / 2, uSize: [w, hgt], uLong: Math.max(w, hgt), uRadius: stroke.r, uSoft: Math.max(0.02, stroke.s) });
      }
      gl.blendEquation(gl.FUNC_ADD);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      this.draw('lay', onto, { uImage: one.tex, uAdd: stroke.e ? 0 : 1 });
      gl.disable(gl.BLEND);
    };
    if (map.baseKey !== below) {
      if (map.key === below) [map.base, map.out] = [map.out, map.base];
      else {
        gl.bindFramebuffer(gl.FRAMEBUFFER, map.base.fbo);
        gl.clearColor(1, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        for (const stroke of strokes.slice(0, -1)) lay(stroke, map.base);
      }
      map.baseKey = below;
    }
    gl.bindFramebuffer(gl.READ_FRAMEBUFFER, map.base.fbo);
    gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, map.out.fbo);
    gl.blitFramebuffer(0, 0, w, hgt, 0, 0, w, hgt, gl.COLOR_BUFFER_BIT, gl.NEAREST);
    lay(strokes[strokes.length - 1], map.out);
    map.key = key;
    return map.out.tex;
  }

  /** How much each mask covers each pixel of a viewport: two targets for four masks each. */
  weigh(photo, e, view, slot, masks) {
    const names = [slot + 'MaskA', slot + 'MaskB'], shape = masks.map(m => LOCAL_KEYS.reduce((rest, k) => { delete rest[k]; return rest; }, { ...m }));
    const key = this.keys[slot].key + JSON.stringify(shape), out = names.map(name => this.target(name, view.w, view.h));
    if (this.keys[names[0]] === key) return out;
    const place = this.place(photo, e, view), kinds = { subject: 1, linear: 2, radial: 3, brush: 4 };
    out.forEach((target, half) => {
      const four = [0, 1, 2, 3].map(i => masks[half * 4 + i]), turn = m => ((m && m.angle) || 0) * Math.PI / 180;
      if (half && !four[0]) return;
      this.draw('masks', target, {
        ...place, uSubject: (photo.matte || { tex: this.untouched }).tex, 'uKind[0]': four.map(m => (m ? kinds[m.type] : 0)), 'uInvert[0]': four.map(m => (m && m.invert ? 1 : 0)),
        'uShape[0]': four.flatMap(m => (!m ? [0, 0, 0, 0] : m.type === 'linear' ? [m.x0, m.y0, m.x1, m.y1] : m.type === 'radial' ? [m.x, m.y, m.rx, m.ry] : [0, 0, 1, 1])),
        'uRound[0]': four.flatMap(m => [Math.cos(turn(m)), Math.sin(turn(m)), Math.max(0.02, ((m && m.feather) ?? 50) / 100)]),
        ...Object.fromEntries(four.map((m, i) => ['uBrush' + i, this.brushMap(photo, m && m.strokes, half * 4 + i)])),
      });
    });
    this.keys[names[0]] = key;
    return out;
  }

  /** Develop a viewport into target (null: the canvas). view.keep: the part to show, in output pixels [left, top, right,
      bottom]; what lies around it fades towards view.outside by view.dim (1 = not shown at all). view.warn: mark blown and
      blocked areas. view.show: the number of a mask to paint red. */
  render(photo, e, view, slot = 'view', target = null) {
    const gl = this.gl, source = this.detail(photo, e, view, slot), v = k => (e[k] || 0) / 100;
    const toneKey = JSON.stringify([e.whites, e.blacks, e.contrast, e.curve]);
    if (this.toneKey !== toneKey) {
      this.toneKey = toneKey;
      gl.bindTexture(gl.TEXTURE_2D, this.toneTex);
      gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, LUT_SIZE, 1, gl.RED, gl.FLOAT, toneTable(e));
    }
    const all = (e.masks || []).slice(0, MASK_MAX), shown = all[view.show ?? -1];
    const masks = all.filter(m => (m.type !== 'subject' || photo.matte) && (m === shown || LOCAL_KEYS.some(k => m[k])));
    const [maskA, maskB] = masks.length ? this.weigh(photo, e, view, slot, masks) : [source, source];
    const around = e.texture || e.dehaze || masks.some(m => m.texture || m.dehaze) ? this.around(photo, e, view, slot, source) : source, crop = cropRect(photo.info, e);
    const mix = MIX_COLORS.flatMap(c => ['h', 's', 'l'].map(part => v(`mix_${c}_${part}`)));
    const grade = GRADE_ZONES.map(zone => gradeOf(e, zone)), middle = 0.56 - 0.2 * v('grade_balance'), width = 0.04 + 0.4 * v('grade_blend');
    const cell = 1.2 + 0.05 * (e.grain_size || 0);           // photo pixels between the dots; a shrunk photo averages them away
    this.draw('finish', target, {
      uMasks: masks.length, uShow: masks.indexOf(shown), uMaskA: maskA.tex, uMaskB: maskB.tex,
      'uLocal[0]': [...masks.flatMap(m => [...LOCAL_KEYS.map(k => (m[k] || 0) / (k === 'exposure' ? 1 : 100)), 0]), ...new Array((MASK_MAX - masks.length) * 12).fill(0)],
      'uGrade[0]': grade.flat(), uGraded: grade.flat().some(Boolean), uZones: [middle - 0.17, middle + 0.17, width], uGrain: [0.1 * v('grain') * Math.min(1, cell / view.step), cell],
      uTexture: v('texture'), uClarity: v('clarity'), uDehaze: v('dehaze'), uAir: photo.air, uAround: around.tex, uVignette: v('vignette'),
      uOrigin: [view.x, view.y], uStep: view.step, uCrop: [crop.x, crop.y, crop.w / 2, crop.h / 2], 'uMix[0]': mix, uMixer: mix.some(Boolean), uWarn: !!view.warn,
      uImage: source.tex, uTone: this.toneTex, uBalance: this.balance(photo, e), uExposure: e.exposure || 0, uHighlights: v('highlights'), uShadows: v('shadows'),
      uVibrance: v('vibrance'), uSaturation: v('saturation'), uFlip: target ? 0 : this.canvas.height,
      uKeep: view.keep || [0, 0, view.w, view.h], uDim: view.dim ?? 1, uOutside: view.outside || [0, 0, 0],
    });
  }

  /** Change of white balance as a matrix on Rec. 2020 (identity as shot). */
  balance(photo, e) {
    if (!e.temp) return mat.diag([1, 1, 1]);
    const { info, color, toCamera } = photo, wb = wbFromTemp(info.matrix.flat(), e.temp, e.tint || 0);
    return mat.mul(color, mat.mul(mat.diag(wb.map((m, i) => m / info.wb[i])), toCamera));
  }

  /** Develop a viewport and read it back as RGBA bytes. */
  read(photo, e, view, slot, into = new Uint8Array(view.w * view.h * 4)) {
    const gl = this.gl, target = this.target(slot + 'Out', view.w, view.h, gl.RGBA8);
    this.render(photo, e, view, slot, target);
    gl.bindFramebuffer(gl.FRAMEBUFFER, target.fbo);
    gl.readPixels(0, 0, view.w, view.h, gl.RGBA, gl.UNSIGNED_BYTE, into);
    return into;
  }

  /** The whole crop at a given long side, for thumbnails and the histogram. */
  small(photo, e, longSide, slot) {
    const r = cropRect(photo.info, e), step = Math.max(r.w, r.h) / longSide, w = Math.max(1, Math.round(r.w / step)), h = Math.max(1, Math.round(r.h / step));
    return { w, h, data: this.read(photo, e, { w, h, x: r.x - r.w / 2, y: r.y - r.h / 2, step }, slot) };
  }

  /** The whole crop at full size as RGB bytes, drawn in tiles. tick() runs between tiles so the page stays responsive. */
  async full(photo, e, tick) {
    const r = cropRect(photo.info, e), W = Math.max(1, Math.floor(r.w + 0.05)), H = Math.max(1, Math.floor(r.h + 0.05));
    const TILE = 2048, EDGE = 72;                // EDGE: how far denoise and sharpen look
    const out = new Uint8Array(W * H * 3), side = TILE + EDGE * 2;
    const buffer = new Uint8Array(side * side * 4);
    for (let ty = 0; ty < H; ty += TILE) {
      for (let tx = 0; tx < W; tx += TILE) {
        this.read(photo, e, { w: side, h: side, x: r.x - W / 2 + tx - EDGE, y: r.y - H / 2 + ty - EDGE, step: 1 }, 'tile', buffer);
        const w = Math.min(TILE, W - tx), h = Math.min(TILE, H - ty);
        for (let row = 0; row < h; row++) {
          let from = ((row + EDGE) * side + EDGE) * 4, to = ((ty + row) * W + tx) * 3;
          for (let i = 0; i < w; i++, from += 4) { out[to++] = buffer[from]; out[to++] = buffer[from + 1]; out[to++] = buffer[from + 2]; }
        }
        await tick();
      }
    }
    return { w: W, h: H, data: out };
  }

  /** Average colour around a point, white-balanced as shot, in camera colours: what the neutral picker needs. */
  sample(photo, e, x, y) {
    const gl = this.gl, n = 9;
    const out = this.detail(photo, { ...e, sharpen: 0, nr_luma: 0, nr_color: 0 }, { w: n, h: n, x: x - n, y: y - n, step: 2 }, 'pick');
    const px = new Float32Array(n * n * 4);
    gl.bindFramebuffer(gl.FRAMEBUFFER, out.fbo);
    gl.readPixels(0, 0, n, n, gl.RGBA, gl.FLOAT, px);
    const sum = [0, 0, 0];
    for (let i = 0; i < px.length; i += 4) for (let c = 0; c < 3; c++) sum[c] += px[i + c];
    return mat.apply(photo.toCamera, sum.map(v => v / (n * n)));
  }

  /** Free the big targets used by full-size exports. */
  releaseTiles() {
    for (const name of ['tileA', 'tileB', 'tileOut', 'tileAround', 'tileMaskA', 'tileMaskB']) { this.freeTarget(this.targets[name]); delete this.targets[name]; }
    delete this.keys.tile;
    delete this.keys.tileAround;
    delete this.keys.tileMaskA;
  }
}
Developer.count = 0;
Developer.NOISE = [2.2e-7, 2.1e-7];              // the camera's noise, per ISO: variance = a * light + b^2 (1 = sensor full). Measured on the owner's photos, ISO 250 to 102400.
Developer.CRISP = 0.3;                           // extra sharpening for views shrunk from a half-size decode, measured against exports shrunk to the same size
