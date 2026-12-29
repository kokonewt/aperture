'use strict';
/* Masks in Develop: change a part of the photo only. A mask is the subject (found by subject.py on this PC), a linear or
   radial gradient, or painted; every kind can be turned around and touched up with the brush. gl.js does the picture maths.

   Masks are part of the look, so they are copied and saved in presets: on another photo, "subject" means its own subject.
   Shapes and strokes are kept in the "m" coordinates of gl.js (sensor, in units of the photo's long side). */

const SUBJECT_SIDE = 1024;                       // same as SIDE in subject.py
const MATTES_KEPT = 16;                          // photos whose subject stays in memory (1 MB each)
const MASK_ICONS = { subject: 'person', background: 'backdrop', linear: 'linear', radial: 'radial', brush: 'brush' };

D.mask = 0;                                      // number of the mask being edited
D.overlay = false;                               // paint it red
D.brush = { mode: 'off', size: 45, soft: 60 };   // mode: off, add, erase
D.mattes = new Map();                            // path -> promise of where the subject is (null: there is none)

const maskList = () => D.edits.masks || [];
const currentMask = () => maskList()[D.mask];
const maskKind = m => (m.type === 'subject' && m.invert ? 'background' : m.type);
const needsSubject = edits => (edits.masks || []).some(m => m.type === 'subject');
const brushing = () => D.tool === 'mask' && D.brush.mode !== 'off' && !!currentMask();

// ---------------------------------------------------------------------------
// The subject
// ---------------------------------------------------------------------------
/** Where the subject of a photo is, as SUBJECT_SIDE x SUBJECT_SIDE bytes over the sensor, or null without a clear one. */
function findSubject(path, info, photo) {
  if (D.mattes.has(path)) return D.mattes.get(path);
  const url = `/subject?t=${S.token}&p=${encodeURIComponent(path)}`;
  const read = async res => {
    if (!res.ok) throw new Error(t('cannot_read'));
    if ((res.headers.get('Content-Type') || '').includes('json')) throw new Error((await res.json()).error);
    return new Uint8Array(await res.arrayBuffer());
  };
  const search = (async () => {
    let found = await read(await fetch(url));
    if (!found.length) {                         // not looked at yet: send a small, neutral copy of the whole photo
      const state = await call('ai_model', 'subject');
      if (!state || !state.ready) throw new Error(t('mask_no_finder'));
      if (photo.gone) throw new Error(t('cannot_read'));
      const e = { ...info.defaults, turns: info.edits.turns, lens: false }, { w, h: hgt, data } = D.engine.small(photo, e, SUBJECT_SIDE, 'subject'), rgb = new Uint8Array(w * hgt * 3);
      for (let i = 0, o = 0; i < data.length; i += 4) { rgb[o++] = data[i]; rgb[o++] = data[i + 1]; rgb[o++] = data[i + 2]; }
      found = await read(await fetch(`${url}&w=${w}&h=${hgt}&turns=${photoTurns(info, e)}`, { method: 'POST', body: rgb }));
    }
    let inside = 0;
    for (const v of found) if (v > 127) inside++;
    return inside > found.length * 0.0005 ? found : null;
  })();
  D.mattes.set(path, search);
  search.catch(() => D.mattes.delete(path));
  if (D.mattes.size > MATTES_KEPT) D.mattes.delete(D.mattes.keys().next().value);
  return search;
}

/** Fetch what the masks in some edits need before a photo can be drawn with them. Throws when that isn't possible. */
async function readyMasks(path, info, photo, edits) {
  if (!needsSubject(edits) || photo.matte !== undefined) return;
  const found = await findSubject(path, info, photo);
  if (photo.matte === undefined && !photo.gone && D.engine) D.engine.setMatte(photo, SUBJECT_SIDE, found);
}

/** The same for the photo on screen, without waiting: it is drawn again once the subject is known. */
function wantSubject(edits, ...photos) {
  if (!needsSubject(edits)) return;
  for (const photo of photos) {
    if (!photo || photo.matte !== undefined || photo.asked) continue;
    photo.asked = true;
    const { path, info } = D;
    readyMasks(path, info, photo, edits).then(() => { if (D.path === path) { drawSoon(); syncDevPanel(); } },
      e => { if (D.path === path && photo === D.photo) toast(t('mask_failed', { msg: e.message }), { kind: 'error' }); });
  }
}

// ---------------------------------------------------------------------------
// Adding, choosing, removing
// ---------------------------------------------------------------------------
async function addMask(kind) {
  if (!D.info || D.finding) return;
  if (maskList().length >= MASK_MAX) { toast(t('mask_most', { n: MASK_MAX }), { kind: 'info' }); return; }
  const type = kind === 'background' ? 'subject' : kind, mask = { type, ...(kind === 'background' ? { invert: true } : {}) };
  if (type === 'subject') {
    if (!await haveModel('subject') || D.tool !== 'mask' || !D.info) return;
    const { path, info, photo } = D;
    D.finding = kind;
    syncDevPanel();
    try { await readyMasks(path, info, photo, { masks: [mask] }); } catch (e) { toast(t('mask_failed', { msg: e.message }), { kind: 'error' }); return; } finally { D.finding = null; syncDevPanel(); }
    if (D.path !== path || D.tool !== 'mask') return;
    if (!photo.matte) { toast(t('mask_no_subject'), { kind: 'info' }); return; }
  } else if (type !== 'brush') Object.assign(mask, firstShape(type));
  D.edits.masks = [...maskList(), mask];
  D.brush.mode = type === 'brush' ? 'add' : 'off';
  chooseMask(maskList().length - 1, true);
  commitEdits();
}

function chooseMask(i, overlay = D.overlay) {
  if (i !== D.mask) D.brush.mode = maskList()[i].type === 'brush' ? 'add' : 'off';
  D.mask = i;
  D.overlay = overlay;
  syncDevPanel();
  drawSoon();
}

function removeMask(i) {
  const left = maskList().filter((_, k) => k !== i);
  if (left.length) D.edits.masks = left; else delete D.edits.masks;
  if (D.mask >= i && D.mask > 0) D.mask--;
  D.brush.mode = 'off';
  commitEdits();
}

function invertMask(i) {
  const mask = maskList()[i];
  if (mask.invert) delete mask.invert; else mask.invert = true;
  commitEdits();
}

function toggleOverlay() { D.overlay = !D.overlay; syncDevPanel(); drawSoon(); }

/** A gradient where it is likely to be wanted: from the top edge down, or an oval in the middle of what is on screen. */
function firstShape(type) {
  const { x, y, w, h: hgt, step, keep } = D.view, e = fullEdits(), at = (sx, sy) => toMask(D.info, e, D.photo.fill, [x + sx * step, y + sy * step]);
  const left = Math.max(0, keep[0]), top = Math.max(0, keep[1]), right = Math.min(w, keep[2]), bottom = Math.min(hgt, keep[3]), cx = (left + right) / 2, cy = (top + bottom) / 2;
  if (type === 'linear') { const [x0, y0] = at(cx, top + (bottom - top) * 0.1), [x1, y1] = at(cx, top + (bottom - top) * 0.55); return { x0, y0, x1, y1 }; }
  const c = at(cx, cy), r = Math.min(right - left, bottom - top) * 0.3, a = at(cx + r * 1.2, cy), b = at(cx, cy + r);
  return { x: c[0], y: c[1], rx: Math.hypot(a[0] - c[0], a[1] - c[1]), ry: Math.hypot(b[0] - c[0], b[1] - c[1]), angle: Math.atan2(a[1] - c[1], a[0] - c[0]) * 180 / Math.PI, feather: 50 };
}

// ---------------------------------------------------------------------------
// On the photo: gradient handles and the brush
// ---------------------------------------------------------------------------
const maskPoint = ev => toMask(D.info, fullEdits(), D.photo.fill, photoPoint(ev));
/** A place in mask coordinates, in CSS pixels on the stage. */
function maskOnScreen(m) {
  const [x, y] = fromMask(D.info, fullEdits(), D.photo.fill, m), v = D.view;
  return [(x - v.x) / v.step / v.dpr, (y - v.y) / v.step / v.dpr];
}

function maskOverlay() {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'mask-shape');
  svg.addEventListener('pointerdown', ev => {
    const name = ev.target.dataset.handle, mask = currentMask();
    if (ev.button !== 0 || !name || !mask) return;
    ev.stopPropagation();
    svg.setPointerCapture(ev.pointerId);
    const start = { ...mask }, from = maskPoint(ev);
    const move = m => {
      let [x, y] = maskPoint(m);
      const dx = x - from[0], dy = y - from[1];
      if (name === 'middle') {
        for (const [kx, ky] of mask.type === 'linear' ? [['x0', 'y0'], ['x1', 'y1']] : [['x', 'y']]) { mask[kx] = start[kx] + dx; mask[ky] = start[ky] + dy; }
      } else if (mask.type === 'linear') {
        const [ox, oy] = name === '0' ? [mask.x1, mask.y1] : [mask.x0, mask.y0];
        if (m.shiftKey) { if (Math.abs(x - ox) < Math.abs(y - oy)) x = ox; else y = oy; }        // straight up and down or across
        if (Math.hypot(x - ox, y - oy) > 0.004) { mask['x' + name] = x; mask['y' + name] = y; }
      } else {
        const vx = x - mask.x, vy = y - mask.y, r = clamp(Math.hypot(vx, vy), 0.005, 3), side = 'eswn'.indexOf(name);
        mask[side % 2 ? 'ry' : 'rx'] = r;
        if (m.shiftKey) mask.rx = mask.ry = r;
        mask.angle = Math.atan2(vy, vx) * 180 / Math.PI - side * 90;
        if (mask.angle < -180) mask.angle += 360;
      }
      drawSoon();
    };
    const up = () => { for (const [n, fn] of [['pointermove', move], ['pointerup', up], ['pointercancel', up]]) svg.removeEventListener(n, fn); commitEdits(); };
    svg.addEventListener('pointermove', move);
    svg.addEventListener('pointerup', up);
    svg.addEventListener('pointercancel', up);
  });
  return svg;
}

/** Put the handles and the brush ring where the photo is now. */
function placeMaskShape() {
  const svg = D.maskShape, mask = D.tool === 'mask' ? currentMask() : null, on = brushing();
  if (!svg) return;
  D.root.classList.toggle('brushing', on);
  if (!on) D.brushRing.classList.add('hidden'); else sizeBrushRing();
  if (!mask || on || !['linear', 'radial'].includes(mask.type)) { svg.replaceChildren(); return; }
  const xy = p => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`, dot = (p, name) => `<circle class="grip" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="6" data-handle="${name}"/>`;
  const twice = path => `<path class="under" d="${path}"/><path d="${path}"/>`;
  if (mask.type === 'linear') {
    const a = maskOnScreen([mask.x0, mask.y0]), b = maskOnScreen([mask.x1, mask.y1]), len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, far = 3000;
    const nx = -(b[1] - a[1]) / len * far, ny = (b[0] - a[0]) / len * far, mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const across = p => `M${xy([p[0] - nx, p[1] - ny])}L${xy([p[0] + nx, p[1] + ny])}`;
    svg.innerHTML = twice(across(a) + across(b)) + `<path class="soft" d="${across(mid)}"/>` + dot(a, 0) + dot(b, 1) + dot(mid, 'middle');
  } else {
    const t0 = mask.angle * Math.PI / 180, at = (turn, k = 1) => {
      const x = Math.cos(turn) * mask.rx * k, y = Math.sin(turn) * mask.ry * k;
      return maskOnScreen([mask.x + x * Math.cos(t0) - y * Math.sin(t0), mask.y + x * Math.sin(t0) + y * Math.cos(t0)]);
    };
    const ring = k => Array.from({ length: 72 }, (_, i) => `${i ? 'L' : 'M'}${xy(at(i / 36 * Math.PI, k))}`).join('') + 'Z', inner = 1 - mask.feather / 100;
    svg.innerHTML = twice(ring(1)) + (inner > 0.03 ? `<path class="soft" d="${ring(inner)}"/>` : '') + dot(at(0), 'e') + dot(at(Math.PI / 2), 's') + dot(at(Math.PI), 'w') + dot(at(Math.PI * 1.5), 'n') + dot(at(0, 0), 'middle');
  }
}

const brushRadius = () => 0.003 * Math.pow(80, D.brush.size / 100);        // of the photo's long side: 0.3 % to 24 %

function sizeBrushRing(ev = null) {
  const ring = D.brushRing, r = brushRadius() * Math.max(D.info.width, D.info.height) / D.view.step / D.view.dpr;
  ring.style.width = ring.style.height = r * 2 + 'px';
  ring.style.setProperty('--core', `${100 - D.brush.soft}%`);
  if (!ev) return;
  const box = D.root.getBoundingClientRect();
  ring.classList.remove('hidden');
  ring.classList.toggle('erase', (D.brush.mode === 'erase') !== ev.altKey);
  ring.style.transform = `translate(${ev.clientX - box.left - r}px, ${ev.clientY - box.top - r}px)`;
}

function paintMask(ev) {
  const mask = currentMask(), root = D.root, r = brushRadius(), erase = (D.brush.mode === 'erase') !== ev.altKey;
  const begin = p => { mask.strokes = [...(mask.strokes || []), { ...(erase ? { e: true } : {}), r, s: D.brush.soft / 100, p: [...p] }]; };
  if ((mask.strokes || []).length >= 400) { toast(t('mask_strokes'), { kind: 'info' }); return; }
  root.setPointerCapture(ev.pointerId);
  begin(maskPoint(ev));
  D.painting = true;
  const move = m => {
    let stroke = mask.strokes[mask.strokes.length - 1];
    for (const c of m.getCoalescedEvents ? [...m.getCoalescedEvents(), m] : [m]) {
      const [x, y] = maskPoint(c), n = stroke.p.length;
      if (Math.hypot(x - stroke.p[n - 2], y - stroke.p[n - 1]) < r / 6) continue;
      if (n >= 7800) { begin(stroke.p.slice(-2)); stroke = mask.strokes[mask.strokes.length - 1]; }
      stroke.p.push(x, y);
    }
    drawSoon();
  };
  const up = () => {
    for (const [n, fn] of [['pointermove', move], ['pointerup', up], ['pointercancel', up]]) root.removeEventListener(n, fn);
    D.painting = false;
    commitEdits();
    drawSoon();
  };
  root.addEventListener('pointermove', move);
  root.addEventListener('pointerup', up);
  root.addEventListener('pointercancel', up);
  drawSoon();
}

/** The mask to paint red just now: on request, under the pointer in the list, or while painting one that changes nothing yet. */
function shownMask() {
  if (D.tool !== 'mask') return -1;
  if (D.peek != null && maskList()[D.peek]) return D.peek;
  const mask = currentMask();
  return mask && (D.overlay || (D.painting && !LOCAL_KEYS.some(k => mask[k]))) ? D.mask : -1;
}

// ---------------------------------------------------------------------------
// The panel
// ---------------------------------------------------------------------------
function changeMask(key, value) {
  const mask = currentMask();
  if (!mask) return;
  if (value || key === 'feather') mask[key] = value; else delete mask[key];
  if (key !== 'feather' && D.overlay) { D.overlay = false; D.rows.maskList.sync(); }       // red would hide what the slider does
  drawSoon();
}

function maskPanel() {
  const tiles = h('div', { class: 'mask-tiles' }, ['subject', 'background', 'linear', 'radial', 'brush'].map(kind =>
    h('button', { class: 'btn', id: 'mask-' + kind, dataset: { kind }, title: t('mask_' + kind + '_tip'), onClick: () => addMask(kind) }, icon(MASK_ICONS[kind]), h('span', null, t('mask_' + kind)))));
  tiles.sync = () => { for (const el of tiles.children) { el.classList.toggle('busy', D.finding === el.dataset.kind); el.disabled = !!D.finding; } };
  D.rows.maskTiles = tiles;

  const line = modelLine('subject');
  const list = h('div', { class: 'mask-list' });
  list.sync = () => {
    if (!currentMask()) D.mask = Math.max(0, maskList().length - 1);
    D.peek = null;
    fill(list, maskList().map((mask, i) => {
      const kind = maskKind(mask), missing = mask.type === 'subject' && D.photo && D.photo.matte === null;
      const button = (name, title, on, fn) => h('button', { class: 'btn ghost icon' + (on ? ' on' : ''), title, onClick: e => { e.stopPropagation(); fn(); } }, icon(name));
      const row = h('div', { class: 'mask-item' + (i === D.mask ? ' on' : '') + (missing ? ' missing' : ''), title: missing ? t('mask_no_subject') : null, onClick: () => chooseMask(i) }, icon(MASK_ICONS[kind]), h('span', { class: 'label' }, t('mask_' + kind)),
        i === D.mask ? button('eye', `${t('mask_show')} (O)`, D.overlay, toggleOverlay) : null,
        button('invert', t('mask_invert'), mask.invert && mask.type !== 'subject', () => invertMask(i)), button('trash', `${t('mask_delete')} (Delete)`, false, () => removeMask(i)));
      row.addEventListener('pointerenter', () => { if (i !== D.mask) { D.peek = i; drawSoon(); } });
      row.addEventListener('pointerleave', () => { if (D.peek === i) { D.peek = null; drawSoon(); } });
      return row;
    }));
  };
  D.rows.maskList = list;

  const setBrush = patch => { Object.assign(D.brush, patch); syncDevPanel(); drawSoon(); };
  const modes = segmented([{ value: 'off', label: t('mask_brush_off') }, { value: 'add', label: t('mask_brush_add') }, { value: 'erase', label: t('mask_brush_erase'), title: t('mask_erase_tip') }], 'off', mode => setBrush({ mode }), 'small');
  const own = (key, get, set, min, max, base, more = {}) => editSlider('mask_' + key, min, max, { label: t('mask_' + key), value: get, base: () => base, onChange: set, ...more });
  const redraw = key => v => { D.brush[key] = v; drawSoon(); };
  const brushBody = reveal(false, own('size', () => D.brush.size, redraw('size'), 1, 100, 45), own('soft', () => D.brush.soft, redraw('soft'), 0, 100, 60));
  modes.sync = () => { modes.setValue(D.brush.mode); brushBody.classList.toggle('open', D.brush.mode !== 'off'); };
  D.rows.maskBrush = modes;
  const feather = own('feather', () => (currentMask() || {}).feather ?? 50, v => changeMask('feather', v), 0, 100, 50), paint = feather.sync;
  feather.sync = () => { paint(); feather.classList.toggle('hidden', (currentMask() || {}).type !== 'radial'); };

  const local = (key, more = {}) => {
    const limit = key === 'exposure' ? 4 : 100;
    return editSlider('mask_' + key, key === 'white' ? 0 : -limit, limit, { label: t(key === 'white' ? 'mask_white' : 'dev_' + key), cls: key, value: () => (currentMask() || {})[key] || 0, base: () => 0, onChange: v => changeMask(key, v), ...more });
  };
  const body = h('div', { class: 'mask-body' },
    h('div', { class: 'mask-brush' }, h('span', null, t('mask_brush')), modes), brushBody, feather, h('div', { class: 'mask-line' }),
    local('exposure', { step: 0.05, fine: 0.01, digits: 2 }), LOCAL_KEYS.slice(1).map(key => local(key)));
  body.sync = () => { body.classList.toggle('hidden', !maskList().length); hint.classList.toggle('hidden', !!maskList().length); };
  const hint = h('div', { class: 'sec-foot' }, t('mask_hint'));
  D.rows.maskBody = body;
  return h('div', { class: 'mask-tools' }, tiles, line, list, hint, body, h('button', { class: 'btn primary block', id: 'mask-done', onClick: () => endTool() }, t('done')));
}

/** Shortcuts while masks are open. Returns true when the key was used. */
function maskKey(e, key) {
  if (key === 'o') { toggleOverlay(); return true; }
  if ((e.key === 'Delete' || e.key === 'Backspace')) { if (currentMask()) removeMask(D.mask); return true; }       // never the photo, while masks are open
  if (brushing() && (e.key === '[' || e.key === ']')) { D.brush.size = clamp(D.brush.size + (e.key === ']' ? 5 : -5), 1, 100); syncDevPanel(); placeMaskShape(); return true; }
  return false;
}
