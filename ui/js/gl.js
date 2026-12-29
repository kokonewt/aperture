'use strict';
/* The RAW developer: turns sensor values into a finished picture with WebGL2.

   One pipeline serves the live view, thumbnails and exports, so they always match. Per photo, load()
   linearises the pixels and measures local brightness and haze. Each render() then runs:

     geometry   crop, rotation, lens correction, camera colours -> linear Rec. 2020; alpha = local brightness (log2)
     denoise    edge-aware wavelet passes (skipped at 0)
     sharpen    unsharp mask on brightness (skipped at 0)
     around     finer local brightness and haze, for texture and dehaze (skipped at 0)
     finish     dehaze, white balance, exposure, highlights/shadows, clarity, texture, vignette, tone curve,
                vibrance/saturation, colour mixer -> sRGB

   Geometry and detail are kept between renders, so dragging a tone slider only repeats the last step.

   Coordinates: "q" is a position on the turned and straightened photo, in full-size pixels from its centre,
   y down. A viewport is {w, h, x, y, step}: w x h output pixels whose top left corner is at q = (x, y), each
   covering step photo pixels. */

const REC2020_FROM_SRGB = [0.627404, 0.329283, 0.043313, 0.069097, 0.919540, 0.011362, 0.016391, 0.088013, 0.895595];
const MIX_COLORS = ['red', 'orange', 'yellow', 'green', 'aqua', 'blue', 'purple', 'magenta'];     // the colour mixer (same list in raw.py)
const XYZ_FROM_REC2020 = [0.636958, 0.144617, 0.168881, 0.262700, 0.677998, 0.059302, 0, 0.028073, 1.060985];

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

const GLSL = {
  // Sensor values -> linear camera colours, white-balanced as shot. Rebuilds clipped highlights from the channels that survived.
  linear: `uniform usampler2D uSensor; uniform vec3 uOffset, uGain, uWb; out vec4 o;
void main() {
  vec3 c = min((vec3(texelFetch(uSensor, ivec2(gl_FragCoord.xy), 0).rgb) - uOffset) * uGain, uWb);     // noise may go below zero
  vec3 full = c / uWb, k = smoothstep(.96, .995, full);
  vec3 r = pow(max(c, 0.), vec3(1. / 3.)), other = vec3(r.g + r.b, r.r + r.b, r.r + r.g) * .5;
  vec3 fixed_ = mix(c, max(c, other * other * other), k);
  float all_ = smoothstep(.9, .995, min(full.r, min(full.g, full.b)));
  o = vec4(mix(fixed_, vec3(max(fixed_.r, max(fixed_.g, fixed_.b))), all_), 1.);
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
void main() {
  vec2 q = uOrigin + gl_FragCoord.xy * uStep; float r, r_;
  vec2 uv = sensor(q, r);
  bool hide = off || any(lessThan(uv, vec2(-.0005))) || any(greaterThan(uv, vec2(1.0005)));     // marked, but with the colour of the edge, so smoothing and sharpening don't mix in black
  float perPixel = uStep * float(textureSize(uImage, 0).x) / uPhoto.x;   // texels under one output pixel
  vec3 c;
  if (perPixel <= 1.05) c = bicubic(uv);
  else {                                                      // shrinking: average four reads from a level that is sharp enough
    float lod = max(0., log2(perPixel) - 1.), d = uStep * .25; c = vec3(0.);
    for (int i = 0; i < 4; i++) c += textureLod(uImage, sensor(q + d * vec2((i & 1) * 2 - 1, (i & 2) - 1), r_), lod).rgb;
    c *= .25;
  }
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

  // One level of an a-trous wavelet that smooths only what noise could explain. Works on square roots, where noise is even;
  // uFloor straightens the root near black, where noise no longer shrinks with the light.
  denoise: `uniform sampler2D uImage; uniform int uGap; uniform float uLumaNoise, uColorNoise, uFloor, uStray; out vec4 o;
vec3 split(vec3 c) { c /= sqrt(abs(c) + uFloor); float y = (c.r + 2. * c.g + c.b) * .25; return vec3(y, c.r - y, c.b - y); }
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy), hi = textureSize(uImage, 0) - 1; vec4 src = texelFetch(uImage, p, 0); vec3 m = split(src.rgb);
  float K[3] = float[3](.375, .25, .0625); vec3 s = vec3(0.); vec2 t = vec2(0.);
  float around = 0., agree = 0., ks = 1. / max(uStray * uStray, 1e-9), kl = 1. / max(uLumaNoise * uLumaNoise, 1e-9), kc = 1. / max(uColorNoise * uColorNoise, 1e-9);
  for (int y = -2; y <= 2; y++) for (int x = -2; x <= 2; x++) {
    vec3 n = split(texelFetch(uImage, clamp(p + ivec2(x, y) * uGap, ivec2(0), hi), 0).rgb), d = n - m; float w = K[abs(x)] * K[abs(y)];
    float wl = w * exp(-d.x * d.x * kl), wc = w * exp(-dot(d.yz, d.yz) * kc - d.x * d.x * kc * .5);
    s += vec3(n.x * wl, n.yz * wc); t += vec2(wl, wc);
    if ((x | y) != 0) { around += n.x * w; agree += w * exp(-d.x * d.x * ks); }
  }
  // A pixel hardly any neighbour agrees with (even allowing for noise) is a stray one: it takes the value around it.
  const float REST = 1. - .375 * .375; float stray = uStray > 0. ? 1. - smoothstep(.1, .27, agree / REST) : 0.;
  vec3 r = vec3(uLumaNoise > 0. ? mix(s.x / t.x, around / REST, stray) : m.x, uColorNoise > 0. ? s.yz / t.y : m.yz);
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
const float HUES[9] = float[9](.384, .96, 1.745, 2.478, 3.403, 4.45, 5.236, 6.021, 6.667);      // the mixer's colours around the circle, and red again
float tone(float x) { float i = pow(clamp(x / ${LUT_MAX}.0, 0., 1.), 1. / 2.4) * ${LUT_SIZE - 1}.0; int a = int(i); return mix(texelFetch(uTone, ivec2(a, 0), 0).r, texelFetch(uTone, ivec2(min(a + 1, ${LUT_SIZE - 1}), 0), 0).r, fract(i)); }
vec3 decode(vec3 v) { return mix(v / 12.92, pow((max(v, 0.) + .055) / 1.055, vec3(2.4)), step(.04045, v)); }
vec3 encode(vec3 v) { return mix(v * 12.92, 1.055 * pow(max(v, 1e-6), vec3(1. / 2.4)) - .055, step(.0031308, v)); }
vec3 root(vec3 v) { return sign(v) * pow(abs(v), vec3(1. / 3.)); }
const vec3 LUMA709 = vec3(.2126, .7152, .0722);
const mat3 SRGB = mat3(1.660496, -.124547, -.018151, -.587656, 1.132895, -.100597, -.072840, -.008348, 1.118748);
const mat3 LMS = mat3(.4122214708, .2119034982, .0883024619, .5363325363, .6806995451, .2817188376, .0514459929, .1073969566, .6299787005);
const mat3 LAB = mat3(.2104542553, 1.9779984951, .0259040371, .7936177850, -2.4285922050, .7827717662, -.0040720468, .4505937099, -.8086757660);
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy); if (uFlip > 0.) p.y = int(uFlip) - 1 - p.y;
  vec4 src = texelFetch(uImage, p, 0);
  float hide = p.x < int(uKeep.x) || p.y < int(uKeep.y) || p.x >= int(uKeep.z) || p.y >= int(uKeep.w) ? uDim : 0.;     // outside the crop
  if (src.a < -25. || hide >= 1.) { o = vec4(uOutside, 1.); return; }
  vec3 c = src.rgb; float around = src.a, detail = 0.;
  if (uClarity != 0.) { float d = log2(max(dot(c, LUMA), 1e-4)) - src.a; detail = uClarity * .75 * d / (1. + .7 * abs(d)) * smoothstep(-10., -6., src.a + uExposure) * (1. - .6 * smoothstep(-2., .5, src.a + uExposure)); }
  if (uTexture != 0.) { float d = log2(max(dot(c, LUMA), 1e-4)) - texelFetch(uAround, p, 0).r; detail += uTexture * .9 * d / (1. + 1.2 * abs(d)); }
  if (uDehaze > 0.) {                                        // haze adds the same light everywhere: take it off, and stretch what is left
    float veil = .85 * uDehaze * min(exp2(texelFetch(uAround, p, 0).g), uAir), left = 1. - veil / uAir, base = exp2(around);
    c = max(c - veil, 0.) / left; around = log2(max((base - min(veil, .9 * base)) / left, 1e-5));
  } else if (uDehaze < 0.) c += (uAir * .7 - c) * -uDehaze * .4;
  float local = around + uExposure;
  float ev = uExposure + detail + 2. * uHighlights * smoothstep(-3.5, .5, local) + 2. * uShadows * (1. - smoothstep(-8., -2.5, local));
  if (uVignette != 0.) ev += 2.2 * uVignette * smoothstep(.35, 1.1, length((uOrigin + (vec2(p) + .5) * uStep - uCrop.xy) / uCrop.zw) * .7071);
  c = max(uBalance * c, 0.) * exp2(ev);
  // The tone curve goes on the strongest and weakest channel, and the middle one keeps its place between them: hues stay put.
  float hi = max(c.r, max(c.g, c.b)), lo = min(c.r, min(c.g, c.b)), th = tone(hi), tl = tone(lo);
  float top = max(c.b, 1e-6), sky = smoothstep(0., .1, (c.b - c.g) / top) * smoothstep(0., .1, (c.g - c.r) / top);
  c = SRGB * decode(clamp(tl + (c - lo) / max(hi - lo, 1e-7) * (th - tl), 0., 1.));
  // Two habits of the camera's own look: bright colours keep a little more colour than the curve leaves them, blue skies a lot more.
  float y = dot(c, LUMA709); c = y + (c - y) * (1. + smoothstep(.15, .7, y) * (.2 + .6 * sky));
  if (uVibrance != 0. || uSaturation != 0. || uMixer) {
    vec3 lab = LAB * root(LMS * c); float chroma = length(lab.yz);
    float k = (1. + uSaturation) * (1. + uVibrance * (1. - smoothstep(.02, .24, chroma)));
    if (uMixer) {                                             // each colour shares the change of the two mixer colours it lies between
      float hue = atan(lab.z, lab.y); if (hue < HUES[0]) hue += 6.28318531;
      int i = 0; while (i < 7 && hue >= HUES[i + 1]) i++;
      vec3 m = mix(uMix[i], uMix[(i + 1) & 7], smoothstep(0., 1., (hue - HUES[i]) / (HUES[i + 1] - HUES[i]))); float much = smoothstep(.004, .06, chroma);
      float turn = m.x * .55 * much, sn = sin(turn), cs = cos(turn); lab.yz = vec2(lab.y * cs - lab.z * sn, lab.y * sn + lab.z * cs);
      float gain = exp2(m.z * .45 * much); if (gain > 1.) gain /= 1. + pow(max(lab.x, 0.), 4.) * (gain - 1.);      // brighter, but never up to plain white
      k *= 1. + m.y; lab *= vec3(gain, vec2(gain > 1. ? gain : sqrt(gain)));      // a darker color gets richer
    }
    lab.yz *= max(k, 0.); vec3 lms = inverse(LAB) * lab; c = inverse(LMS) * (lms * lms * lms);
  }
  y = clamp(dot(c, LUMA709), 0., 1.); vec3 d = c - y;                                                 // pull colours sRGB can't show towards grey
  vec3 room = mix(vec3(y) / max(-d, 1e-6), vec3(1. - y) / max(d, 1e-6), step(0., d)); c = y + d * min(1., min(room.r, min(room.g, room.b)));
  float grain = fract(52.9829189 * fract(dot(vec2(p), vec2(.06711056, .00583715)))) - .5;  // hides banding in skies
  c = encode(clamp(c, 0., 1.));
  if (uWarn) { if (min(c.r, min(c.g, c.b)) > .991) c = vec3(1., .16, .12); else if (max(c.r, max(c.g, c.b)) < .005) c = vec3(.16, .38, 1.); }     // no detail left here
  o = vec4(mix(c, uOutside, hide) + grain / 255., 1.);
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
        case gl.FLOAT: gl.uniform1f(u.at, value); break;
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
    const gl = this.gl, { w, h, offset, gain } = info[size];
    if (Math.max(w, h) > gl.getParameter(gl.MAX_TEXTURE_SIZE)) throw new Error(t('dev_no_gpu'));
    const sensor = this.texture(gl.RGB16UI, w, h, gl.NEAREST);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, w, h, gl.RGB_INTEGER, gl.UNSIGNED_SHORT, pixels);
    const levels = Math.floor(Math.log2(Math.max(w, h))) + 1;
    const image = this.makeTarget(gl.RGBA16F, w, h, gl.LINEAR, levels);
    this.draw('linear', image, { uSensor: sensor, uOffset: offset, uGain: gain, uWb: info.wb });
    gl.deleteTexture(sensor);
    gl.bindTexture(gl.TEXTURE_2D, image.tex);
    gl.generateMipmap(gl.TEXTURE_2D);

    // Camera -> Rec. 2020, with the camera's own white kept white.
    const toCamera = mat.mul(info.matrix.flat(), XYZ_FROM_REC2020);
    for (let r = 0; r < 3; r++) { const sum = toCamera[r * 3] + toCamera[r * 3 + 1] + toCamera[r * 3 + 2]; for (let c = 0; c < 3; c++) toCamera[r * 3 + c] /= sum; }
    const color = mat.inv(toCamera);
    const luma = [0, 1, 2].map(c => 0.2627 * color[c] + 0.678 * color[c + 3] + 0.0593 * color[c + 6]);

    const photo = { id: ++Developer.count, info, image, fine: null, color, toCamera, luma, fill: info.lens ? lensFill(info) : 1 };
    photo.guide = this.surroundings(photo, 348, 7, 0.3, g => { photo.air = g; });
    return photo;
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

  unload(photo) {
    if (!photo) return;
    if (this.cleanKey && this.cleanKey.startsWith(photo.id + '|')) this.cleanKey = null;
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
      this.draw('denoise', spare, { uImage: out.tex, uGap: gap, uFloor: 10 * noise * noise, uStray: gap * size < 4 ? noise * 3 * fade * Math.min(1, nl * 5) : 0, uLumaNoise: 4.5 * nl * noise * fade, uColorNoise: 11 * nc * noise * fade });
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
      const amount = e.sharpen / 100 * 1.6 / Math.max(1, step);
      this.draw('sharpen', spare, { uImage: out.tex, uAmount: amount, uRadius: Math.max(0.6, 0.9 / Math.max(step, 0.5)), uNoise: noise * (1 - 0.7 * (e.nr_luma || 0) / 100) });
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

  /** Develop a viewport into target (null: the canvas). view.keep: the part to show, in output pixels [left, top, right,
      bottom]; what lies around it fades towards view.outside by view.dim (1 = not shown at all). view.warn: mark blown and
      blocked areas. */
  render(photo, e, view, slot = 'view', target = null) {
    const gl = this.gl, source = this.detail(photo, e, view, slot), v = k => (e[k] || 0) / 100;
    const toneKey = JSON.stringify([e.whites, e.blacks, e.contrast, e.curve]);
    if (this.toneKey !== toneKey) {
      this.toneKey = toneKey;
      gl.bindTexture(gl.TEXTURE_2D, this.toneTex);
      gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, LUT_SIZE, 1, gl.RED, gl.FLOAT, toneTable(e));
    }
    const around = e.texture || e.dehaze ? this.around(photo, e, view, slot, source) : source, crop = cropRect(photo.info, e);
    const mix = MIX_COLORS.flatMap(c => ['h', 's', 'l'].map(part => v(`mix_${c}_${part}`)));
    this.draw('finish', target, {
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
    for (const name of ['tileA', 'tileB', 'tileOut', 'tileAround']) { this.freeTarget(this.targets[name]); delete this.targets[name]; }
    delete this.keys.tile;
    delete this.keys.tileAround;
  }
}
Developer.count = 0;
