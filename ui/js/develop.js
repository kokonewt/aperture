'use strict';
/* Develop: editing RAW photos. The canvas is one WebGL surface (gl.js does the picture maths); this file loads
   photos into it and holds the editing tools, their controls, undo, copy/paste and the export.

   Edits are a sparse object: a missing value means "default" (raw.py: default_edits, EDIT_RANGES). They are saved
   next to the RAW file as soon as a control is released; the RAW file itself is never written. */

const GEOMETRY_KEYS = ['crop', 'angle', 'turns', 'ratio'];     // belong to one photo: not copied (same list in raw.py)
const CROP_RATIOS = ['4:5', '1:1', '16:9', '1.91:1'];
const DEV_THUMB = 480;           // px, long side of the edited thumbnails for the list
const DEV_KEEP = 3;              // photos kept on the graphics card, for instant steps back and forth

const D = {
  engine: null, canvas: null, root: null,        // the surface, made once
  path: null, info: null, shot: null,            // the open photo; info is null while it loads; shot = its own temp and tint
  photo: null, full: null, loadingFull: false,   // its pixels on the graphics card: half size, and full size once zoomed in
  edits: {}, last: '{}', history: new Map(),     // history: path -> {undo, redo}, JSON snapshots
  cache: new Map(), clip: null, seq: 0,
  zoom: null, center: [0, 0], view: null,        // zoom: photo pixels per screen pixel; null = fit
  tool: null, toolStart: '{}', before: false, warn: false, trial: null,          // trial: edits only tried on, while the pointer is over a preset
  panel: null, rows: {}, exporting: null,
};

const devItem = path => (S.lists.develop || []).find(i => i.path === path);
const rawUrl = (path, size) => `/raw?t=${S.token}&s=${size}&p=${encodeURIComponent(path)}`;
const sameEdits = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** The edits with every default filled in: what the renderer works with. */
const fullEdits = (info = D.info, edits = D.edits) => ({ ...info.defaults, ...edits });

// ---------------------------------------------------------------------------
// Stage
// ---------------------------------------------------------------------------
function developEngine() {
  if (D.engine) return D.engine;
  if (!D.canvas) {
    D.canvas = h('canvas', { class: 'dev-canvas' });
    // The graphics driver can restart at any time (sleep, updates): start over with the same photo.
    D.canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); D.engine = null; D.cache.clear(); D.photo = D.full = null; });
    D.canvas.addEventListener('webglcontextrestored', () => { const path = D.path; D.path = null; if (path && S.view === 'develop') renderCanvas(); });
  }
  return (D.engine = new Developer(D.canvas));
}

const devObserver = new ResizeObserver(() => { if (D.root && D.root.isConnected) drawDevelop(); });

function mountDevelop() {
  const canvas = $('#canvas');
  if (D.root && canvas.contains(D.root)) return true;
  unmountStage();
  canvas.dataset.page = '';
  try { developEngine(); } catch (e) {
    showGuide(guideCard({ iconName: 'alert', title: t('dev_unavailable'), lead: e.message }));
    return false;
  }
  D.cropBox = cropOverlay();
  D.maskShape = maskOverlay();
  D.brushRing = h('div', { class: 'brush-ring hidden' });
  D.msg = h('div', { class: 'stage-msg hidden' });
  D.root = h('div', { class: 'stage dev-stage' + (S.settings.dev_on_white ? ' white' : '') }, D.canvas, D.cropBox, D.maskShape, D.brushRing, h('div', { class: 'spinner busy' }), D.msg, h('div', { class: 'compare-tag' }, t('dev_before')));
  D.cap = h('div', { class: 'caption' });
  bindDevStage(D.root);
  canvas.replaceChildren(D.root, D.cap);
  devObserver.disconnect();
  devObserver.observe(D.root);
  return true;
}

/** Called by renderCanvas() whenever the canvas shows something else. */
function leaveDevelop() {
  if (!D.root) return;
  flushThumb();
  endTool();
  devObserver.disconnect();
  D.root = null;
  D.seq++;
  D.path = null;
  D.info = null;
  D.calming = null;
  releaseFull();
}

function renderDevelop() {
  if (!mountDevelop()) return;
  const item = currentItem();
  if (item.path !== D.path) openDevelop(item);
  renderDevCaption();
}

function devLoading(on) { if (D.root) D.root.classList.toggle('loading', on); }

function devMessage(title, body) {
  devLoading(false);
  D.root.classList.add('blank');
  D.msg.replaceChildren(h('div', null, icon('alert'), h('div', { class: 't1' }, title), body ? h('div', null, body) : null));
  D.msg.classList.remove('hidden');
}

async function openDevelop(item) {
  const now = performance.now(), rapid = now - (D.openedAt || 0) < 180;
  D.openedAt = now;
  flushThumb();
  endTool();
  releaseFull();
  const seq = ++D.seq, current = () => seq === D.seq && D.root;
  Object.assign(D, { path: item.path, info: null, photo: null, zoom: null, before: false, calming: null, calmFailed: false });
  D.root.classList.remove('comparing');
  devLoading(true);
  waitPicture(item, current);
  syncDevPanel();
  if (rapid) { await new Promise(r => setTimeout(r, 140)); if (!current()) return; }   // held arrow key: only decode where it stops
  try {
    const { info, photo } = await loadDevelop(item.path);
    if (!current()) return;
    const clean = readyClean(item.path, photo, info.edits).catch(() => {});       // (asked for again, and reported, once it is drawn)
    await Promise.race([clean, new Promise(r => setTimeout(r, 400))]);     // often ready at once: then the noisy picture needn't show first
    if (!current()) return;
    D.info = info;
    D.photo = photo;
  } catch (e) {
    if (current()) { dropWaitPicture(); devMessage(t('dev_failed'), e.message); }
    return;
  }
  D.edits = D.info.edits;
  D.last = JSON.stringify(D.edits);
  D.shot = tempFromWb(D.info.matrix.flat(), D.info.wb);
  D.msg.classList.add('hidden');
  D.root.classList.remove('blank');
  drawDevelop();
  dropWaitPicture();
  devLoading(false);
  syncDevPanel();
  renderToolbar();
  prefetchDevelop();
}

/** A photo's info and its half-size pixels on the graphics card. */
async function loadDevelop(path) {
  const info = await call('open_raw', path);
  if (!info) throw new Error('');
  if (info.error) throw new Error(info.error);
  const hit = D.cache.get(path);
  if (hit) {
    D.cache.delete(path);
    D.cache.set(path, hit);                      // most recently used goes last
    return { info, photo: hit };
  }
  const pixels = await fetchRaw(path, 'half');
  const photo = developEngine().load(info, 'half', pixels);
  D.cache.set(path, photo);
  for (const [key, old] of D.cache) {
    if (D.cache.size <= DEV_KEEP) break;
    if (key !== D.path && key !== path) { D.engine.unload(old); D.cache.delete(key); }
  }
  return { info, photo };
}

async function fetchRaw(path, size) {
  const res = await fetch(rawUrl(path, size));
  if (!res.ok) throw new Error(t('cannot_read'));
  return new Uint16Array(await res.arrayBuffer());
}

/** While the RAW decodes: the camera's picture of it (or, once edited, the list's small copy). */
function waitPicture(item, current) {
  const img = new Image();
  img.className = 'dev-wait';
  img.alt = '';
  img.src = item.edited ? item.thumb : stageViewUrl(item.view);
  img.decode().then(() => {
    if (!current() || D.info) return;
    dropWaitPicture(true);
    D.root.classList.remove('blank');
    D.msg.classList.add('hidden');
    D.canvas.after(img);
    D.wait = img;
  }, () => {});
}
function dropWaitPicture(now = false) {
  const img = D.wait;
  D.wait = null;
  if (!img) return;
  if (now) img.remove(); else leave(img, 160);
}

function prefetchDevelop() {
  const pool = selectedItems().length > 1 ? selectedItems() : visibleItems();
  const i = pool.findIndex(x => x.path === D.path);
  const next = [pool[i + 1], pool[i - 1]].filter(Boolean);
  for (const x of next) new Image().src = x.edited ? x.thumb : stageViewUrl(x.view);
  call('prefetch_raws', next.filter(x => !(D.cache.get(x.path) || {}).clean).map(x => x.path));
}

// ---------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------
function drawSoon() {
  if (!D.frame) D.frame = requestAnimationFrame(() => { D.frame = 0; drawDevelop(); });
}

/** Colour around the photo (the page's, or white), as the shader wants it. */
function backdropColor() {
  const c = getComputedStyle(S.settings.dev_on_white ? D.root : $('#canvas')).backgroundColor.match(/[\d.]+/g).map(Number);
  return c.slice(0, 3).map(v => v / 255);
}

/** The part of the photo on screen: {w, h} in device pixels, {x, y} its corner and step in photo pixels. */
function developView(e) {
  const dpr = window.devicePixelRatio || 1, box = D.root.getBoundingClientRect();
  const w = Math.max(1, Math.round(box.width * dpr)), hgt = Math.max(1, Math.round(box.height * dpr));
  const pad = (box.width < 520 ? 20 : 40) * dpr, crop = cropRect(D.info, e), cropping = D.tool === 'crop';
  let shown = crop;
  if (cropping) {                                // the whole frame, with the crop drawn over it
    const [fw, fh] = frameSize(D.info, e), a = Math.abs(D.cropAngle || 0) * Math.PI / 180;
    shown = { x: 0, y: 0, w: fw * Math.cos(a) + fh * Math.sin(a), h: fw * Math.sin(a) + fh * Math.cos(a) };
  }
  const fit = Math.max(shown.w / Math.max(40, w - pad * 2), shown.h / Math.max(40, hgt - pad * 2));
  const step = cropping || !D.zoom ? fit : Math.min(D.zoom, fit);
  let [cx, cy] = [shown.x, shown.y];
  if (step < fit) {                              // zoomed: keep the photo's edges at the edges of the canvas
    const rx = Math.max(0, (crop.w - w * step) / 2), ry = Math.max(0, (crop.h - hgt * step) / 2);
    cx = D.center[0] = clamp(D.center[0], crop.x - rx, crop.x + rx);
    cy = D.center[1] = clamp(D.center[1], crop.y - ry, crop.y + ry);
  }
  const x = cx - w * step / 2, y = cy - hgt * step / 2;
  const keep = [crop.x - crop.w / 2, crop.y - crop.h / 2, crop.x + crop.w / 2, crop.y + crop.h / 2].map((v, i) => Math.round((v - (i % 2 ? y : x)) / step));
  return { w, h: hgt, x, y, step, fit, dpr, keep, dim: cropping ? 0.7 : 1, outside: backdropColor() };
}

function toggleWhite() {
  const on = !S.settings.dev_on_white;
  setSetting({ dev_on_white: on }, { rerender: false, preview: false });
  D.root.classList.toggle('white', on);
  renderDevCaption();
  drawSoon();
}

function drawDevelop() {
  if (!D.info || !D.root || !D.engine) return;
  const e = D.before ? { ...D.info.defaults, ...geometryOf(D.edits) } : { ...fullEdits(), ...D.trial };
  const view = D.view = { ...developView(e), warn: D.warn, show: shownMask() };
  if (D.canvas.width !== view.w || D.canvas.height !== view.h) { D.canvas.width = view.w; D.canvas.height = view.h; }
  if (view.step < 1.9 && (!D.tool || D.tool === 'mask')) loadFull();
  const photo = view.step < 1.9 && D.full || D.photo;
  wantSubject(e, D.photo, D.full);
  wantClean(D.edits, D.photo, D.full);
  D.engine.render(photo, e, view);
  D.root.classList.toggle('zoomed', view.step < view.fit);
  if (D.tool === 'crop') placeCropBox();
  placeMaskShape();
  if (D.zoomLabel) D.zoomLabel.textContent = view.step < view.fit ? `${Math.round(100 / view.step)}%` : t('dev_fit');
  drawHistogram(D.engine.small(D.photo, e, 256, 'hist'));
}

const geometryOf = edits => Object.fromEntries(GEOMETRY_KEYS.filter(k => k in edits).map(k => [k, edits[k]]));

/** Zoomed in, every pixel counts: swap in the full-size decode when it is ready (about a second). */
async function loadFull() {
  if (D.full || D.loadingFull) return;
  D.loadingFull = true;
  const seq = D.seq, { path, info } = D;
  devLoading(true);
  try {
    const [pixels, clean] = await Promise.all([fetchRaw(path, 'full'), D.edits.ai_denoise ? fetchClean(path, 'full', 'screen').catch(() => null) : null]);
    if (seq !== D.seq) return;
    D.full = D.engine.load(info, 'full', pixels);
    if (clean) D.engine.setClean(D.full, clean);
    drawSoon();
  } catch (e) {
    if (seq === D.seq) toast(e.message, { kind: 'error' });
  } finally {
    D.loadingFull = false;
    if (seq === D.seq) devLoading(!!D.calming);
    else if (D.view && D.info) drawSoon();       // another photo is open by now and may need its own
  }
}

function releaseFull() {
  if (D.full && D.engine) D.engine.unload(D.full);
  D.full = null;
}

// ---------------------------------------------------------------------------
// Zoom, pan, before/after
// ---------------------------------------------------------------------------
/** Pointer position on the photo, in photo pixels from its centre. */
function photoPoint(ev) {
  const box = D.root.getBoundingClientRect(), v = D.view;
  return [v.x + (ev.clientX - box.left) * v.dpr * v.step, v.y + (ev.clientY - box.top) * v.dpr * v.step];
}

function toggleZoom(at = null) {
  if (!D.info || D.tool === 'crop') return;
  const crop = cropRect(D.info, fullEdits());
  if (D.zoom) D.zoom = null;
  else { D.zoom = 1; D.center = at || [crop.x, crop.y]; }
  drawSoon();
}

function setBefore(on) {
  on = !!on && !!D.info && !D.tool;
  if (D.before === on) return;
  D.before = on;
  D.root.classList.toggle('comparing', on);
  drawSoon();
}

function bindDevStage(root) {
  root.addEventListener('pointerdown', ev => {
    const middle = ev.button === 1 && D.tool === 'mask';       // moves the photo even with the brush in hand
    if ((ev.button !== 0 && !middle) || !D.info || D.tool === 'crop') return;
    if (middle) ev.preventDefault();
    if (D.tool === 'pick') { pickNeutral(photoPoint(ev)); return; }
    if (brushing() && !middle) { paintMask(ev); return; }
    const from = photoPoint(ev), start = [...D.center], x0 = ev.clientX, y0 = ev.clientY;
    let moved = false;
    root.setPointerCapture(ev.pointerId);
    const move = m => {
      if (Math.hypot(m.clientX - x0, m.clientY - y0) > 4) moved = true;
      if (!moved || !D.zoom) return;
      const k = D.view.dpr * D.view.step;
      D.center = [start[0] - (m.clientX - x0) * k, start[1] - (m.clientY - y0) * k];
      drawSoon();
    };
    const up = () => {
      root.removeEventListener('pointermove', move);
      root.removeEventListener('pointerup', up);
      root.removeEventListener('pointercancel', up);
      if (!moved && D.tool !== 'mask') toggleZoom(from);
    };
    root.addEventListener('pointermove', move);
    root.addEventListener('pointerup', up);
    root.addEventListener('pointercancel', up);
  });
  root.addEventListener('pointermove', ev => { if (D.info && brushing()) sizeBrushRing(ev); });
  root.addEventListener('pointerleave', () => D.brushRing.classList.add('hidden'));
  root.addEventListener('wheel', ev => {
    if (!D.info || D.tool === 'crop') return;
    ev.preventDefault();
    const [qx, qy] = photoPoint(ev), v = D.view, step = clamp(v.step * Math.exp(ev.deltaY * 0.0015), 0.5, v.fit);
    // The point under the pointer stays there.
    D.center = [qx + (v.x + v.w * v.step / 2 - qx) * step / v.step, qy + (v.y + v.h * v.step / 2 - qy) * step / v.step];
    D.zoom = step >= v.fit * 0.999 ? null : step;
    drawSoon();
  }, { passive: false });
}

function renderDevCaption() {
  const sel = selectedItems(), cur = currentItem(), parts = [];
  if (sel.length > 1) {
    parts.push(h('div', { class: 'pager' },
      h('button', { class: 'btn icon', title: `${t('prev')} ([)`, onClick: () => stepCurrent(-1) }, icon('chevronLeft')),
      h('span', null, `${sel.findIndex(i => i.path === cur.path) + 1} / ${sel.length}`),
      h('button', { class: 'btn icon', title: `${t('next')} (])`, onClick: () => stepCurrent(1) }, icon('chevronRight'))));
  }
  parts.push(h('button', { class: 'btn ghost icon flag-btn' + (cur.flagged ? ' on' : ''), title: `${t(cur.flagged ? 'unflag' : 'flag')} (P)`, onClick: () => flagSelected() }, icon('flag')), h('span', { class: 'file' }, cur.name));
  const hold = h('button', { class: 'btn ghost', title: t('dev_before_tip') }, icon('compare'), h('span', { class: 'txt' }, t('dev_before')));
  hold.addEventListener('pointerdown', () => setBefore(true));
  for (const end of ['pointerup', 'pointerleave', 'pointercancel']) hold.addEventListener(end, () => setBefore(false));
  D.zoomLabel = h('span', null, D.zoom && D.view ? `${Math.round(100 / D.view.step)}%` : t('dev_fit'));
  parts.push(hold, h('button', { class: 'btn ghost icon' + (S.settings.dev_on_white ? ' on' : ''), id: 'dev-white', title: `${t('dev_white_tip')} (B)`, onClick: toggleWhite }, icon('surround')), h('button', { class: 'btn ghost dev-zoom', title: t('dev_zoom_tip'), onClick: () => toggleZoom() }, icon('search'), D.zoomLabel));
  D.cap.replaceChildren(...parts);
}

// ---------------------------------------------------------------------------
// Edits: change -> draw; release -> remember for undo, save, refresh the thumbnail
// ---------------------------------------------------------------------------
const baseValue = key => (key === 'temp' || key === 'tint' ? D.shot[key] : D.info.defaults[key] ?? 0);
const editValue = key => D.edits[key] ?? baseValue(key);

function changeEdit(key, value) {
  if (key === 'temp' || key === 'tint') {        // one means nothing without the other
    const wb = { temp: editValue('temp'), tint: editValue('tint'), [key]: value };
    if (Math.abs(wb.temp - D.shot.temp) < 0.5 && Math.abs(wb.tint - D.shot.tint) < 0.05) { delete D.edits.temp; delete D.edits.tint; }
    else Object.assign(D.edits, wb);
  } else if (value === baseValue(key)) delete D.edits[key];
  else D.edits[key] = value;
  drawSoon();
}

function historyOf(path = D.path) {
  if (!D.history.has(path)) D.history.set(path, { undo: [], redo: [] });
  return D.history.get(path);
}

function commitEdits() {
  const now = JSON.stringify(D.edits);
  if (!D.info || now === D.last) return;
  const steps = historyOf();
  steps.undo.push(D.last);
  if (steps.undo.length > 100) steps.undo.shift();
  steps.redo = [];
  D.last = now;
  editsChanged();
}

function undoEdit(redo = false) {
  if (!D.info) return;
  const steps = historyOf(), from = redo ? steps.redo : steps.undo, to = redo ? steps.undo : steps.redo;
  if (!from.length) return;
  to.push(D.last);
  D.last = from.pop();
  D.edits = JSON.parse(D.last);
  D.toolStart = D.last;
  editsChanged();
}

/** Replace the whole set of edits (paste, reset), as one step that can be undone. */
function replaceEdits(edits) {
  D.edits = edits;
  commitEdits();
}

function editsChanged() {
  D.cropAngle = D.edits.angle || 0;
  drawSoon();
  syncDevPanel();
  renderToolbar();
  D.info.edits = D.edits;
  saveEdits(D.path, JSON.parse(D.last));
  D.thumbFor = { path: D.path, info: D.info, photo: D.photo };
  clearTimeout(D.thumbTimer);
  D.thumbTimer = setTimeout(flushThumb, 700);
}

let saving = Promise.resolve();                  // one save at a time, in order
function saveEdits(path, edits) {
  saving = saving.then(async () => {
    const res = await call('save_edits', path, edits);
    if (res && res.error) toast(t('dev_save_failed', { msg: res.error }), { kind: 'error' });
  });
  return saving;
}

/** Redraw the list's thumbnail of the photo that was just edited. */
function flushThumb() {
  clearTimeout(D.thumbTimer);
  const job = D.thumbFor;
  D.thumbFor = null;
  if (job && D.engine) sendThumb(job.path, job.info, job.photo);
}

async function sendThumb(path, info, photo) {
  if (needsSubject(info.edits) && photo.matte === undefined) await readyMasks(path, info, photo, info.edits).catch(() => {});       // (drawn without that mask)
  const item = devItem(path), edits = info.edits;
  if (photo.cleaning) await photo.cleaning.catch(() => {});
  if (photo.gone || !D.engine) return;
  if (!item) return;
  item.edited = Object.keys(edits).length > 0;
  if (!item.edited) item.thumb = item.thumb.replace(/(&v=\d+-\d+)-\d+/, '$1');      // back to the camera's own
  else {
    const { w, h: hgt, data } = D.engine.small(photo, fullEdits(info, edits), DEV_THUMB, 'thumb');
    const canvas = new OffscreenCanvas(w, hgt);
    canvas.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(data.buffer), w, hgt), 0, 0);
    const jpeg = await canvas.convertToBlob({ type: 'image/jpeg', quality: 0.85 });
    await saving;                                // the server only uses a drawing of saved edits
    const res = await fetch(`/drawn?t=${S.token}&p=${encodeURIComponent(path)}`, { method: 'POST', body: jpeg }).then(r => r.json()).catch(() => null);
    if (!res || !res.thumb) return;
    const now = devItem(path);
    if (now) { now.thumb = res.thumb; now.edited = true; }
  }
  if (S.view === 'develop') refreshTileStates();
}

function copyEdits() {
  if (!D.info) return;
  D.clip = structuredClone(lookOf(D.edits));
  toast(t('dev_copied'), { kind: 'info', iconName: 'copy' });
  renderToolbar();
}

/** Give the selected photos the copied edits. Each keeps its own crop. */
async function pasteEdits() { if (D.clip) await giveEdits(D.clip); }

/** Put a look on the selected photos. merge: keep the settings it doesn't mention. */
async function giveEdits(look, merge = false) {
  if (!D.info) return;
  const clip = JSON.stringify(look), others = selectedItems().filter(i => i.path !== D.path);
  const replaced = others.filter(i => i.edited).length;
  if (replaced && !merge && !await confirmDialog({ title: tn('dev_paste_title', replaced), message: t('dev_paste_msg'), confirm: t('dev_paste') })) return;
  if (!D.info) return;
  replaceEdits({ ...(merge ? D.edits : geometryOf(D.edits)), ...JSON.parse(clip) });
  if (!others.length) return;
  const res = await call('paste_edits', others.map(i => i.path), JSON.parse(clip), merge);
  if (!res) return;
  if (res.failures.length) confirmDialog({ title: tn('n_failed', res.failures.length), message: res.failures.slice(0, 8).join('\n'), cancel: null });
  else toast(tn('dev_pasted', others.length + 1));
  for (const item of others) {                   // their thumbnails follow, one by one
    D.history.delete(item.path);
    try {
      const { info, photo } = await loadDevelop(item.path);
      await sendThumb(item.path, info, photo);
    } catch (e) { /* unreadable: it keeps the thumbnail it has */ }
  }
}

// ---------------------------------------------------------------------------
// White balance picker
// ---------------------------------------------------------------------------
function startTool(tool) {
  if (!D.info) return;
  if (D.tool === tool) { endTool(); return; }
  endTool();
  setBefore(false);
  D.tool = tool;
  D.toolStart = D.last;
  D.cropAngle = D.edits.angle || 0;
  D.root.classList.add('tool-' + tool);
  if (tool === 'mask') { Object.assign(D, { mask: Math.max(0, maskList().length - 1), overlay: false, peek: null }); D.brush.mode = 'off'; call('ai_model', 'subject', 'warm'); }
  syncDevPanel();
  drawSoon();
}

/** Leave crop or the picker. cancel: put the edits back to what they were before the tool. */
function endTool(cancel = false) {
  if (!D.tool) return;
  if (D.root) D.root.classList.remove('tool-' + D.tool);
  D.tool = null;
  if (cancel && D.last !== D.toolStart) replaceEdits(JSON.parse(D.toolStart));
  if (!D.info) return;
  syncDevPanel();
  drawSoon();
}

function pickNeutral([x, y]) {
  const seen = D.engine.sample(D.photo, fullEdits(), x, y), top = Math.max(...seen);
  if (!(top > 0.002) || Math.min(...seen) <= 0 || top > 0.98 * Math.min(...D.info.wb)) { toast(t('dev_pick_bad'), { kind: 'info' }); return; }
  const wb = tempFromWb(D.info.matrix.flat(), D.info.wb.map((m, i) => m / seen[i] * seen[1]));
  Object.assign(D.edits, { temp: Math.round(clamp(wb.temp, 2000, 15000)), tint: Math.round(clamp(wb.tint, -150, 150)) });
  commitEdits();
  endTool();
}

// ---------------------------------------------------------------------------
// One-click adjustments: automatic light, level, presets
// ---------------------------------------------------------------------------
function autoDevelop() {
  if (!D.info) return;
  endTool();
  const base = { ...fullEdits(), vignette: 0, masks: [] }, next = { ...D.edits };
  for (const key of LIGHT_KEYS) { delete base[key]; delete next[key]; }
  const light = autoLight(edits => lightLevels(D.engine.small(D.photo, { ...base, ...edits }, 256, 'hist').data));
  for (const [key, v] of Object.entries(light)) if (v) next[key] = v;
  replaceEdits(next);
}

function levelPhoto() {
  if (!D.info) return;
  const { turns, lens } = D.edits, angle = findLevel(turned => {
    const { w, h: hgt, data } = D.engine.small(D.photo, { ...D.info.defaults, turns, lens, angle: turned }, 768, 'level'), gray = new Uint8Array(w * hgt);
    for (let i = 0; i < gray.length; i++) gray[i] = 0.2126 * data[i * 4] + 0.7152 * data[i * 4 + 1] + 0.0722 * data[i * 4 + 2];
    return { gray, w, h: hgt };
  });
  if (angle === null) { toast(t('dev_level_none'), { kind: 'info' }); return; }
  straighten(Math.round(angle * 10) / 10, D.edits.crop ? cropRect(D.info, D.edits) : null);
  commitEdits();
  syncDevPanel();
}

const lookOf = edits => Object.fromEntries(Object.entries(edits).filter(([k]) => !GEOMETRY_KEYS.includes(k)));

function showPresets(anchor) {
  if (!D.info) return;
  const list = () => [
    ...S.presets.map(p => ({
      label: p.name, action: () => { applyPreset(p); },
      onHover: on => { D.trial = on ? p.edits : null; drawSoon(); },       // shown on the photo while the pointer is over it
      onRemove: () => { D.trial = null; drawSoon(); storePresets(S.presets.filter(x => x !== p)); return list(); },
    })),
    ...(S.presets.length ? ['sep'] : []),
    { label: t('preset_save'), icon: 'plus', disabled: !Object.keys(lookOf(D.edits)).length, action: () => { savePreset(); } },
  ];
  showMenu(anchor, list(), { align: 'right', header: S.presets.length ? null : t('preset_none'), onClose: () => { D.trial = null; drawSoon(); } });
}

async function storePresets(presets) {
  S.presets = presets;
  const res = await call('save_presets', presets);
  if (res && res.presets) S.presets = res.presets;
  else if (res) toast(t('dev_save_failed', { msg: res.error }), { kind: 'error' });
}

async function savePreset() {
  const look = structuredClone(lookOf(D.edits)), own = ['exposure', 'temp', 'tint'], answer = await promptDialog({ title: t('preset_save_title'), placeholder: t('preset_name'), option: own.some(k => k in look) ? t('preset_own') : null });
  if (!answer) return;
  if (!answer.option) for (const key of own) delete look[key];             // they suit one photo's light, rarely the next one's
  look.masks = (look.masks || []).filter(m => m.type !== 'brush').map(({ strokes, ...m }) => m);      // what was painted fits this photo only
  if (!look.masks.length) delete look.masks;
  if (!Object.keys(look).length) { toast(t('preset_empty'), { kind: 'info' }); return; }
  await storePresets([...S.presets.filter(p => p.name !== answer.text), { name: answer.text, edits: look }]);
  toast(t('preset_saved', { name: answer.text }), { iconName: 'bookmark' });
}

/** A preset changes what it was saved with and leaves the other settings alone. */
function applyPreset(preset) { return giveEdits(preset.edits, true); }

// ---------------------------------------------------------------------------
// Crop: the box is DOM over the canvas; its numbers are photo pixels until they are stored
// ---------------------------------------------------------------------------
const ratioNumber = name => { const [a, b] = name.split(':').map(Number); return a / b; };
const flipRatio = name => name.split(':').reverse().join(':');

/** Whether a crop lies entirely on the straightened photo. */
function cropFits(r, [fw, fh], angle) {
  const a = angle * Math.PI / 180, c = Math.cos(a), s = Math.sin(a);
  return [[-1, -1], [1, -1], [1, 1], [-1, 1]].every(([i, j]) => {
    const x = r.x + i * r.w / 2, y = r.y + j * r.h / 2;
    return Math.abs(x * c + y * s) <= fw / 2 + 0.05 && Math.abs(-x * s + y * c) <= fh / 2 + 0.05;
  });
}

/** As far from one crop (which fits) towards another as the photo allows. */
function cropTowards(from, to) {
  const frame = frameSize(D.info, D.edits), angle = D.edits.angle || 0;
  const at = k => ({ x: from.x + (to.x - from.x) * k, y: from.y + (to.y - from.y) * k, w: from.w + (to.w - from.w) * k, h: from.h + (to.h - from.h) * k });
  if (cropFits(to, frame, angle)) return to;
  let lo = 0, hi = 1;
  for (let i = 0; i < 20; i++) { const mid = (lo + hi) / 2; if (cropFits(at(mid), frame, angle)) lo = mid; else hi = mid; }
  return at(lo);
}

function storeCrop(r) {
  const [fw, fh] = frameSize(D.info, D.edits), whole = cropRect(D.info, { ...D.edits, crop: null });
  const near = ['x', 'y', 'w', 'h'].every(k => Math.abs(r[k] - whole[k]) < 2);
  if (near && !D.edits.ratio) delete D.edits.crop;
  else D.edits.crop = { x: r.x / fw, y: r.y / fh, w: r.w / fw, h: r.h / fh };
}

function setCropRatio(name) {
  const now = D.edits.ratio;
  if (name === 'orig') { delete D.edits.ratio; delete D.edits.crop; }
  else if (name === 'free') D.edits.ratio = 'free';
  else {
    const ratio = now === name && name !== '1:1' ? flipRatio(name) : name;     // a second click turns it on its side
    const { x, y } = cropRect(D.info, D.edits), r = ratioNumber(ratio), wide = 2 * Math.max(D.info.width, D.info.height);
    D.edits.ratio = ratio;
    storeCrop(cropTowards({ x, y, w: 8, h: 8 / r }, { x, y, w: wide, h: wide / r }));
  }
  commitEdits();
}

/** Straightening shrinks the crop towards the middle just enough to stay on the photo. start: the crop before the drag. */
function straighten(angle, start) {
  if (angle) D.edits.angle = angle; else delete D.edits.angle;
  if (start) storeCrop(cropTowards({ x: 0, y: 0, w: 8, h: 8 * start.h / start.w }, start));
  drawSoon();
}

function rotatePhoto() {
  if (!D.info) return;
  const { crop, turns = 0, ratio } = D.edits;
  if (turns === 3) delete D.edits.turns; else D.edits.turns = turns + 1;
  if (crop) D.edits.crop = { x: -crop.y, y: crop.x, w: crop.h, h: crop.w };
  if (ratio && ratio.includes(':')) D.edits.ratio = flipRatio(ratio);
  D.zoom = null;
  commitEdits();
}

function cropOverlay() {
  const handles = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
  const box = h('div', { class: 'crop-box' }, h('i'), h('i'), h('i'), h('i'), handles.map(n => h('b', { class: n, dataset: { handle: n } })));
  box.addEventListener('pointerdown', ev => {
    if (ev.button !== 0) return;
    ev.stopPropagation();
    box.setPointerCapture(ev.pointerId);
    const name = ev.target.dataset.handle || '', hx = name.includes('e') ? 1 : name.includes('w') ? -1 : 0, hy = name.includes('s') ? 1 : name.includes('n') ? -1 : 0;
    const start = cropRect(D.info, D.edits), k = D.view.dpr * D.view.step, x0 = ev.clientX, y0 = ev.clientY;
    const locked = D.edits.ratio !== 'free';
    const move = m => {
      const dx = (m.clientX - x0) * k, dy = (m.clientY - y0) * k, least = 48 * k;
      let r = start;
      if (!name) {
        r = cropTowards(start, { ...start, x: start.x + dx });
        r = cropTowards(r, { ...r, y: start.y + dy });
      } else if (locked) {                       // same shape: grow from the opposite corner or side
        const grow = Math.max(hx ? 1 + hx * dx / start.w : 0, hy ? 1 + hy * dy / start.h : 0, least / Math.min(start.w, start.h));
        const w = start.w * grow, hgt = start.h * grow;
        r = cropTowards(start, { x: start.x + hx * (w - start.w) / 2, y: start.y + hy * (hgt - start.h) / 2, w, h: hgt });
      } else {
        const w = Math.max(least, start.w + hx * dx), hgt = Math.max(least, start.h + hy * dy);
        r = cropTowards(start, { ...start, x: start.x + hx * (w - start.w) / 2, w });
        r = cropTowards(r, { ...r, y: start.y + hy * (hgt - start.h) / 2, h: hgt });
      }
      storeCrop(r);
      drawSoon();
    };
    const up = () => { box.removeEventListener('pointermove', move); box.removeEventListener('pointerup', up); box.removeEventListener('pointercancel', up); commitEdits(); };
    box.addEventListener('pointermove', move);
    box.addEventListener('pointerup', up);
    box.addEventListener('pointercancel', up);
  });
  box.addEventListener('dblclick', () => endTool());
  return box;
}

function placeCropBox() {
  const [x0, y0, x1, y1] = D.view.keep.map(v => v / D.view.dpr);
  Object.assign(D.cropBox.style, { left: x0 + 'px', top: y0 + 'px', width: x1 - x0 + 'px', height: y1 - y0 + 'px' });
}

// ---------------------------------------------------------------------------
// Controls
// ---------------------------------------------------------------------------
const KNOB = 4;                                  // px, width of a slider's handle (styles.css: .slider)

/** A slider for one edit. The fill starts at the default, and a double-click returns there. Dragging with Shift held moves a
    fifth as far. The number can be typed, dragged sideways, or stepped with the up and down keys. value and base: where a
    slider that doesn't stand for an edit of the same name finds its value and its default. */
function editSlider(key, min, max, { label = t('dev_' + key), step = 1, fine = step, digits = 0, log = false, cls = key, value = () => editValue(key), base = () => baseValue(key), onChange = v => changeEdit(key, v), onStart = null } = {}) {
  const num = h('input', { class: 'num', type: 'text', spellcheck: 'false' });
  const input = h('input', { class: 'slider edit ' + cls, type: 'range', min: log ? 0 : min, max: log ? 1000 : max, step: log ? 1 : fine, tabIndex: -1 });
  const track = h('div', { class: 'edit-track' }, input), lo = Number(input.min), hi = Number(input.max);
  const toPos = v => (log ? 1000 * Math.log(v / min) / Math.log(max / min) : v);
  const round = (v, by) => clamp(Number((Math.round(v / by) * by).toFixed(4)), min, max);
  const fromPos = (p, slow) => round(log ? min * Math.pow(max / min, p / 1000) : p, slow ? fine : step);
  const show = v => { const s = v.toFixed(digits); return (min < 0 && Number(s) > 0 ? '+' : '') + s; };
  const pct = p => (p - lo) / (hi - lo) * 100;
  const paint = v => {
    const a = pct(toPos(v)), b = pct(toPos(base()));
    input.value = toPos(v);
    input.style.setProperty('--a', `${Math.min(a, b)}%`);
    input.style.setProperty('--b', `${Math.max(a, b)}%`);
    if (document.activeElement !== num) num.value = show(v);
  };
  const set = v => { if (onStart) onStart(); onChange(v); el.sync(); commitEdits(); };

  /** Follow the pointer until it is released. perPixel: how far one pixel goes; from: where the drag starts. */
  const drag = (ev, target, from, perPixel, moved = () => {}) => {
    let x0 = ev.clientX, p0 = from, slow = ev.shiftKey, p = from;
    target.setPointerCapture(ev.pointerId);
    const move = m => {
      if (m.shiftKey !== slow) { x0 = m.clientX; p0 = p; slow = m.shiftKey; }              // Shift pressed or released on the way: carry on from here
      p = clamp(p0 + (m.clientX - x0) * perPixel * (slow ? 0.2 : 1), lo, hi);
      moved();
      const v = fromPos(p, slow);
      onChange(v);
      paint(v);
    };
    const up = () => {
      for (const [name, fn] of [['pointermove', move], ['pointerup', up], ['pointercancel', up]]) target.removeEventListener(name, fn);
      el.classList.remove('dragging');
      commitEdits();
    };
    target.addEventListener('pointermove', move);
    target.addEventListener('pointerup', up);
    target.addEventListener('pointercancel', up);
    el.classList.add('dragging');
  };
  track.addEventListener('pointerdown', ev => {
    if (ev.button !== 0 || !D.info) return;
    if (onStart) onStart();
    const box = track.getBoundingClientRect(), room = box.width - KNOB, now = toPos(value()), x = ev.clientX - box.left - KNOB / 2;
    let from = now;
    if (Math.abs(x - pct(now) / 100 * room) > 7) {        // beside the handle: it comes to the pointer. On it: it stays put until it is dragged.
      from = clamp(lo + x / room * (hi - lo), lo, hi);
      onChange(fromPos(from));
      paint(fromPos(from));
    }
    drag(ev, track, from, (hi - lo) / room);
  });
  num.addEventListener('pointerdown', ev => {
    if (ev.button !== 0 || !D.info || document.activeElement === num) return;
    ev.preventDefault();
    const x0 = ev.clientX;
    let dragged = false;
    const start = m => {
      if (Math.abs(m.clientX - x0) < 3) return;
      stop();
      dragged = true;
      if (onStart) onStart();
      drag(m, num, toPos(value()), log ? 1 : step);
    };
    const stop = () => { num.removeEventListener('pointermove', start); num.removeEventListener('pointerup', up); num.removeEventListener('pointercancel', stop); };
    const up = () => { stop(); if (!dragged) { num.focus(); num.select(); } };
    num.setPointerCapture(ev.pointerId);
    num.addEventListener('pointermove', start);
    num.addEventListener('pointerup', up);
    num.addEventListener('pointercancel', stop);
  });
  num.addEventListener('mousedown', ev => { if (document.activeElement !== num) ev.preventDefault(); });     // focus only when it was a click, not a drag
  num.addEventListener('keydown', e => {
    if (e.key === 'Enter') num.blur();
    if (e.key === 'Escape') { num.value = show(value()); }
    if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && D.info) {
      e.preventDefault();
      const by = step * (e.shiftKey ? 10 : 1), v = round(value() + (e.key === 'ArrowUp' ? by : -by), fine);
      set(v);
      num.value = show(v);
    }
  });
  num.addEventListener('change', () => { const v = parseFloat(num.value.replace('\u2212', '-')); if (D.info && Number.isFinite(v)) set(clamp(v, min, max)); else if (D.info) num.value = show(value()); });
  num.addEventListener('blur', () => { if (D.info) num.value = show(value()); });
  const el = h('div', { class: 'edit-row' }, h('div', { class: 'slider-line' }, h('span', { title: t('dev_reset_tip') }, label), num), track);
  el.addEventListener('dblclick', e => { if (e.target !== num && D.info) set(base()); });
  el.sync = () => paint(value());
  D.rows[key] = el;
  return el;
}

/** The tone curve: click to add a point, drag to move it, double-click or drag it off the square to remove it. */
function curveEditor() {
  const SIZE = 100, EDGE = 5, svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', `${-EDGE} ${-EDGE} ${SIZE + EDGE * 2} ${SIZE + EDGE * 2}`);
  svg.setAttribute('class', 'curve');
  const points = () => D.edits.curve || [[0, 0], [1, 1]];
  const store = pts => {
    if (pts.length === 2 && sameEdits(pts, [[0, 0], [1, 1]])) delete D.edits.curve; else D.edits.curve = pts;
    draw();
    drawSoon();
  };
  const at = ev => {
    const r = svg.getBoundingClientRect(), k = (SIZE + EDGE * 2) / r.width / SIZE;
    return [(ev.clientX - r.left) * k - EDGE / SIZE, 1 + EDGE / SIZE - (ev.clientY - r.top) * k];
  };
  const draw = () => {
    const pts = points(), f = monotone(pts), line = [];
    for (let i = 0; i <= 80; i++) line.push(`${i ? 'L' : 'M'}${(i / 80 * SIZE).toFixed(2)} ${((1 - f(i / 80)) * SIZE).toFixed(2)}`);
    svg.innerHTML = `<path class="g" d="M0 0H100V100H0ZM25 0V100M50 0V100M75 0V100M0 25H100M0 50H100M0 75H100M0 100L100 0"/><path class="c" d="${line.join('')}"/>`
      + pts.map((p, i) => `<circle cx="${p[0] * SIZE}" cy="${(1 - p[1]) * SIZE}" r="2.6" data-i="${i}"/>`).join('');
  };
  svg.addEventListener('pointerdown', ev => {
    if (ev.button !== 0 || !D.info) return;
    const [px, py] = at(ev), pts = points().map(p => [...p]);
    let i = pts.findIndex(p => Math.hypot(p[0] - px, p[1] - py) < 0.05);
    if (i < 0) {
      if (pts.length >= 16) return;
      i = pts.findIndex(p => p[0] > px);
      if (i <= 0 || pts.some(p => Math.abs(p[0] - px) < 0.02)) return;
      pts.splice(i, 0, [px, clamp(py, 0, 1)]);
    }
    svg.setPointerCapture(ev.pointerId);
    store(pts);
    const inner = i > 0 && i < pts.length - 1;
    const move = m => {
      const [x, y] = at(m), next = pts.map(p => [...p]);
      if (inner && (x < -0.12 || x > 1.12 || y < -0.12 || y > 1.12)) next.splice(i, 1);
      else next[i] = [clamp(x, i ? pts[i - 1][0] + 0.02 : 0, i < pts.length - 1 ? pts[i + 1][0] - 0.02 : 1), clamp(y, 0, 1)];
      store(next);
    };
    const up = () => { svg.removeEventListener('pointermove', move); svg.removeEventListener('pointerup', up); svg.removeEventListener('pointercancel', up); commitEdits(); };
    svg.addEventListener('pointermove', move);
    svg.addEventListener('pointerup', up);
    svg.addEventListener('pointercancel', up);
  });
  svg.addEventListener('dblclick', ev => {
    const pts = points(), [x, y] = at(ev), i = pts.findIndex(p => Math.hypot(p[0] - x, p[1] - y) < 0.05);
    if (i > 0 && i < pts.length - 1) { store(pts.filter((_, k) => k !== i)); commitEdits(); }
  });
  svg.sync = draw;
  return (D.rows.curve = svg);
}

function drawHistogram({ data }) {
  const canvas = D.histogram;
  if (!canvas || !canvas.isConnected) return;
  const bins = [0, 1, 2].map(() => new Float32Array(256));
  let blown = 0, blocked = 0;
  for (let i = 0; i < data.length; i += 4) {
    const r = data[i], g = data[i + 1], b = data[i + 2];
    bins[0][r]++; bins[1][g]++; bins[2][b]++;
    if (r > 252 && g > 252 && b > 252) blown++; else if (r < 2 && g < 2 && b < 2) blocked++;
  }
  D.warnDark.classList.toggle('hit', blocked > data.length / 4 * 0.002);
  D.warnLight.classList.toggle('hit', blown > data.length / 4 * 0.002);
  const dpr = window.devicePixelRatio || 1, w = canvas.width = Math.round(canvas.clientWidth * dpr), hgt = canvas.height = Math.round(canvas.clientHeight * dpr);
  // The ends hold everything that is clipped; leave them out when scaling, or a white sky would flatten the rest.
  const top = Math.max(1, ...bins.map(b => b.subarray(3, 252).reduce((m, v) => Math.max(m, v), 0)));
  const ctx = canvas.getContext('2d');
  ctx.globalCompositeOperation = document.documentElement.dataset.theme === 'dark' ? 'lighter' : 'multiply';
  const colors = ctx.globalCompositeOperation === 'lighter' ? ['#702020', '#1e6e2e', '#283a84'] : ['#ff9c95', '#93e0a6', '#9dbcff'];
  bins.forEach((b, c) => {
    ctx.fillStyle = colors[c];
    ctx.beginPath();
    ctx.moveTo(0, hgt);
    for (let i = 0; i < 256; i++) {
      const v = (b[Math.max(0, i - 1)] + b[i] * 2 + b[Math.min(255, i + 1)]) / 4;
      ctx.lineTo(i / 255 * w, hgt - Math.min(1, Math.sqrt(v / top)) * (hgt - 2 * dpr));
    }
    ctx.lineTo(w, hgt);
    ctx.fill();
  });
}

function cropControls() {
  let start = null;
  const ratios = h('div', { class: 'chips' }, ['orig', 'free', ...CROP_RATIOS].map(name =>
    h('button', { class: 'chip', dataset: { ratio: name }, title: name.includes(':') && name !== '1:1' ? t('dev_ratio_flip') : null, onClick: () => setCropRatio(name.includes(':') && D.edits.ratio === flipRatio(name) ? D.edits.ratio : name) },
      name.includes(':') ? name : t('dev_ratio_' + name))));
  ratios.sync = () => {
    const now = D.edits.ratio || (D.edits.crop ? '' : 'orig');
    for (const chip of ratios.children) {
      const name = chip.dataset.ratio, flipped = name.includes(':') && now === flipRatio(name);
      chip.classList.toggle('on', now === name || flipped);
      if (name.includes(':')) chip.textContent = flipped ? now : name;
    }
  };
  D.rows.ratios = ratios;
  return h('div', { class: 'crop-tools' }, ratios,
    editSlider('angle', -45, 45, { step: 0.1, digits: 1, onStart: () => { start = D.edits.crop ? cropRect(D.info, D.edits) : null; }, onChange: v => straighten(v, start) }),
    h('div', { class: 'crop-actions' },
      h('button', { class: 'btn', id: 'dev-level', title: t('dev_level_tip'), onClick: levelPhoto }, icon('level'), t('dev_level')),
      h('button', { class: 'btn icon', title: t('dev_rotate'), onClick: rotatePhoto }, icon('rotate')),
      h('button', { class: 'btn primary', onClick: () => endTool() }, t('done'))));
}

// The panel's groups, and which edits each one holds (for its dot and its reset button).
const MIX_KEYS = MIX_COLORS.map(c => ['h', 's', 'l'].map(part => `mix_${c}_${part}`));
const DEV_GROUPS = {
  light: LIGHT_KEYS, color: ['temp', 'tint', 'vibrance', 'saturation'], effects: ['texture', 'clarity', 'dehaze', 'vignette', 'grain', 'grain_size'],
  mixer: MIX_KEYS.flat(), grade: [...GRADE_ZONES.flatMap(zone => ['h', 's', 'l'].map(part => `grade_${zone}_${part}`)), 'grade_blend', 'grade_balance'], curve: ['curve'], detail: ['sharpen', 'ai_denoise', 'nr_luma', 'nr_color', 'lens'],
};
D.open = new Set(['light', 'color', 'effects']);

function devGroup(name, content, aside = null) {
  const keys = DEV_GROUPS[name], inner = (...c) => h('span', { class: 'group-aside', onClick: e => e.stopPropagation() }, c);
  const el = h('div', { class: 'dev-group' + (D.open.has(name) ? ' open' : ''), dataset: { group: name } });
  const toggle = () => { const on = el.classList.toggle('open'); if (on) D.open.add(name); else D.open.delete(name); };
  const reset = h('button', { class: 'btn ghost icon group-reset', title: t('dev_reset_group'), onClick: () => replaceEdits(Object.fromEntries(Object.entries(D.edits).filter(([k]) => !keys.includes(k)))) }, icon('undo'));
  add(el, [h('div', { class: 'group-head', onClick: toggle }, icon('chevronRight'), h('span', { class: 'group-title' }, t('dev_' + name)), h('i'), inner(aside, reset)),
    h('div', { class: 'group-body' }, h('div', null, content))]);
  el.sync = () => el.classList.toggle('changed', keys.some(k => k in D.edits));
  return (D.rows['group_' + name] = el);
}

/** Hue, saturation and luminance of eight colours, one colour at a time. */
function colorMixer() {
  const dots = h('div', { class: 'mix-dots' }), rows = h('div');
  const choose = color => {
    D.mix = color;
    for (const el of [...dots.children, ...rows.children]) el.classList.toggle('on', el.dataset.mix === color);
  };
  MIX_COLORS.forEach((color, i) => {
    const dot = h('button', { title: t('mix_' + color), dataset: { mix: color }, onClick: () => choose(color) });
    dot.sync = () => dot.classList.toggle('changed', MIX_KEYS[i].some(k => k in D.edits));
    D.rows['dot_' + color] = dot;
    dots.append(dot);
    rows.append(h('div', { class: 'mix-row', dataset: { mix: color } }, MIX_KEYS[i].map((key, part) => editSlider(key, -100, 100, { label: t(['dev_mix_h', 'dev_saturation', 'dev_mix_l'][part]) }))));
  });
  rows.querySelectorAll('.slider').forEach(el => el.classList.add('mix-' + el.classList[2].slice(-1)));
  choose(D.mix || 'red');
  return [dots, rows];
}

/** Colour grading: a tint for the shadows, midtones, highlights or the whole picture, picked on a colour wheel. */
function gradeWheel() {
  const key = part => `grade_${D.zone}_${part}`, ZONE_NAMES = { s: 'dev_shadows', m: 'grade_mid', h: 'dev_highlights', g: 'grade_all' };
  D.zone = D.zone || 's';
  const knob = h('b'), ghosts = GRADE_ZONES.map(zone => h('i', { dataset: { zone } })), wheel = h('div', { class: 'grade-wheel', title: t('grade_tip') }, ghosts, knob);
  const place = (el, hue, sat) => { const a = hue * Math.PI / 180; el.style.left = `${50 + Math.cos(a) * sat / 2}%`; el.style.top = `${50 - Math.sin(a) * sat / 2}%`; };
  const zones = segmented(GRADE_ZONES.map(zone => ({ value: zone, label: t(ZONE_NAMES[zone]) })), D.zone, zone => { D.zone = zone; syncDevPanel(); }, 'small');
  const at = ev => { const r = wheel.getBoundingClientRect(); return [(ev.clientX - r.left - r.width / 2) / r.width * 200, (r.top + r.height / 2 - ev.clientY) / r.height * 200]; };       // percent from the middle, y up
  const choose = ([x, y]) => {
    changeEdit(key('h'), Math.round((Math.atan2(y, x) * 180 / Math.PI + 360) % 360));
    changeEdit(key('s'), Math.round(Math.min(100, Math.hypot(x, y))));
    for (const row of ['grade_h', 'grade_s', 'gradeWheel']) D.rows[row].sync();
  };
  wheel.addEventListener('pointerdown', ev => {
    if (ev.button !== 0 || !D.info) return;
    wheel.setPointerCapture(ev.pointerId);
    const a = editValue(key('h')) * Math.PI / 180, sat = editValue(key('s')), now = [Math.cos(a) * sat, Math.sin(a) * sat];
    let last = at(ev), p = Math.hypot(last[0] - now[0], last[1] - now[1]) < 14 || ev.shiftKey ? now : last;       // on the knob: it stays put until it is dragged
    if (p === last) choose(p);
    const move = m => { const next = at(m), k = m.shiftKey ? 0.2 : 1; p = [p[0] + (next[0] - last[0]) * k, p[1] + (next[1] - last[1]) * k]; last = next; choose(p); };
    const up = () => { for (const [name, fn] of [['pointermove', move], ['pointerup', up], ['pointercancel', up]]) wheel.removeEventListener(name, fn); commitEdits(); };
    wheel.addEventListener('pointermove', move);
    wheel.addEventListener('pointerup', up);
    wheel.addEventListener('pointercancel', up);
  });
  wheel.addEventListener('dblclick', () => { if (!D.info) return; delete D.edits[key('h')]; delete D.edits[key('s')]; drawSoon(); commitEdits(); });
  wheel.sync = () => {
    const spot = zone => [editValue(`grade_${zone}_h`), editValue(`grade_${zone}_s`)];
    place(knob, ...spot(D.zone));
    for (const ghost of ghosts) { const [hue, sat] = spot(ghost.dataset.zone); ghost.classList.toggle('hidden', !sat || ghost.dataset.zone === D.zone); place(ghost, hue, sat); }
  };
  D.rows.gradeWheel = wheel;
  const part = (name, min, max, label) => editSlider('grade_' + name, min, max, { label, cls: 'grade-' + name, value: () => editValue(key(name)), base: () => 0, onChange: v => { changeEdit(key(name), v); wheel.sync(); } });
  return [zones, wheel, part('h', 0, 360, t('dev_mix_h')), part('s', 0, 100, t('dev_saturation')), part('l', -100, 100, t('dev_mix_l')), h('div', { class: 'mask-line' }), editSlider('grade_blend', 0, 100), editSlider('grade_balance', -100, 100)];
}

function developPanel() {
  D.rows = {};
  D.shotFor = null;                              // the new panel's shooting line is still empty
  D.histogram = h('canvas', { class: 'histogram' });
  const corner = side => h('button', { class: 'warn ' + side, title: `${t('dev_warn_tip')} (J)`, onClick: () => toggleWarnings() });
  D.warnDark = corner('dark');
  D.warnLight = corner('light');
  D.shotLine = h('div', { class: 'shot-line' });
  const tool = (name, iconName, title, onClick) => h('button', { class: 'btn', id: 'dev-' + name, title, onClick }, icon(iconName), t('dev_' + name));
  const maskBody = reveal(false, maskPanel()), masks = tool('masks', 'mask', `${t('dev_masks_tip')} (M)`, () => startTool('mask'));
  masks.sync = () => {
    masks.classList.toggle('on', D.tool === 'mask');
    masks.classList.toggle('changed', !!maskList().length);
    maskBody.classList.toggle('open', D.tool === 'mask');
    D.panel.classList.toggle('masking', D.tool === 'mask');
  };
  D.rows.masks = masks;
  const grainSize = editSlider('grain_size', 0, 100), paintSize = grainSize.sync;
  grainSize.sync = () => { paintSize(); grainSize.classList.toggle('hidden', !D.edits.grain); };
  const cropBody = reveal(false, cropControls()), crop = tool('crop', 'crop', `${t('dev_crop_tip')} (R)`, () => startTool('crop'));
  crop.sync = () => {
    crop.classList.toggle('on', D.tool === 'crop');
    crop.classList.toggle('changed', GEOMETRY_KEYS.some(k => k in D.edits));
    cropBody.classList.toggle('open', D.tool === 'crop');
  };
  D.rows.crop = crop;
  const pick = h('button', { class: 'btn ghost icon', title: `${t('dev_pick_tip')} (W)`, onClick: () => startTool('pick') }, icon('pipette'));
  const shot = h('button', { class: 'btn ghost', onClick: () => { delete D.edits.temp; delete D.edits.tint; commitEdits(); } }, t('dev_as_shot'));
  pick.sync = () => { pick.classList.toggle('on', D.tool === 'pick'); shot.classList.toggle('hidden', !D.edits.temp); };
  D.rows.pick = pick;
  const lens = switchRow(t('dev_lens'), true, on => { if (on) delete D.edits.lens; else D.edits.lens = false; commitEdits(); });
  lens.title = t('dev_lens_sub');
  lens.sync = () => { const box = lens.querySelector('input'); box.checked = !!D.info.lens && D.edits.lens !== false; box.disabled = !D.info.lens; };
  D.rows.lens = lens;
  const sliders = (...keys) => keys.map(k => editSlider(k, -100, 100));
  return h('div', { class: 'insp-inner dev-panel' },
    h('div', { class: 'histo' }, D.histogram, D.warnDark, D.warnLight), D.shotLine,
    h('div', { class: 'dev-tools' }, tool('auto', 'wand', `${t('dev_auto_tip')} (Ctrl+U)`, autoDevelop), crop, masks, tool('presets', 'bookmark', t('dev_presets_tip'), e => showPresets(e.currentTarget))),
    cropBody, maskBody,
    devGroup('light', [editSlider('exposure', -5, 5, { step: 0.05, fine: 0.01, digits: 2 }), sliders(...LIGHT_KEYS.slice(1))]),
    devGroup('color', [editSlider('temp', 2000, 15000, { log: true, step: 50, fine: 10 }), editSlider('tint', -150, 150), sliders('vibrance', 'saturation')], [shot, pick]),
    devGroup('effects', [sliders('texture', 'clarity', 'dehaze', 'vignette'), editSlider('grain', 0, 100, { onChange: v => { changeEdit('grain', v); grainSize.sync(); } }), grainSize]),
    devGroup('mixer', colorMixer()),
    devGroup('grade', gradeWheel()),
    devGroup('curve', [curveEditor(), h('div', { class: 'sec-foot' }, t('dev_curve_hint'))]),
    devGroup('detail', [editSlider('sharpen', 0, 150), denoiseControls([editSlider('nr_luma', 0, 100), editSlider('nr_color', 0, 100)]), lens]),
    h('button', { class: 'btn ghost block', id: 'dev-reset', onClick: () => replaceEdits({}) }, icon('undo'), t('dev_reset')));
}

/** Red over areas that are pure white, blue over pure black. */
function toggleWarnings() {
  D.warn = !D.warn;
  D.histogram.parentElement.classList.toggle('warning', D.warn);
  drawSoon();
}

/** Inspector content for Develop: built once, then only its values change, so stepping through photos doesn't flicker. */
function renderDevPanel(box) {
  if (!currentItem()) {
    D.panel = null;
    fill(box, h('div', { class: 'insp-empty' }, icon('sliders'), h('div', { class: 't1' }, t('select_photos_title')), h('div', null, t('dev_select'))));
    return;
  }
  if (!D.panel || !box.contains(D.panel)) { D.panel = developPanel(); box.replaceChildren(D.panel); }
  syncDevPanel();
}

function syncDevPanel() {
  if (!D.panel) return;
  D.panel.classList.toggle('waiting', !D.info);
  if (!D.info) return;
  for (const row of Object.values(D.rows)) row.sync();
  $('#dev-reset', D.panel).classList.toggle('hidden', !Object.keys(D.edits).length);
  if (D.shotFor === D.path) return;
  const path = D.shotFor = D.path;
  D.shotLine.textContent = '\u00a0';
  call('photo_details', path).then(d => {
    if (d && D.path === path) D.shotLine.textContent = [d['Focal Length'], d['F-stop'], d['Shutter Speed'], d.ISO && 'ISO ' + d.ISO].filter(Boolean).join('   ') || '\u2014';
  });
}

// ---------------------------------------------------------------------------
// Toolbar, keyboard, export
// ---------------------------------------------------------------------------
function developActions() {
  const n = selectedItems().length;
  if (D.exporting) return exportProgressButton(() => { D.exporting.cancelled = true; });
  if (!n) return [];
  const steps = D.path ? historyOf() : { undo: [], redo: [] }, ready = !!D.info;
  const tool = (name, title, on, fn, cls = '') => h('button', { class: 'btn ghost icon ' + cls, title, disabled: !on, onClick: fn }, icon(name));
  return [
    tool('undo', `${t('dev_undo')} (Ctrl+Z)`, ready && steps.undo.length, () => undoEdit()),
    tool('undo', `${t('dev_redo')} (Ctrl+Y)`, ready && steps.redo.length, () => undoEdit(true), 'mirror'),
    tool('copy', `${t('dev_copy')} (Ctrl+C)`, ready, copyEdits),
    tool('paste', `${tn('dev_paste_n', n)} (Ctrl+V)`, ready && D.clip, pasteEdits),
    h('button', { class: 'btn danger', title: `${t('move_to_bin')} (Delete)`, onClick: () => deleteItems('develop', selectedItems().map(i => i.path)) }, icon('trash'), n > 1 ? String(n) : null),
    h('button', { id: 'export-btn', class: 'btn primary', disabled: !!S.task, title: `${t('dev_export_tip')} (Ctrl+Enter)`, onClick: () => exportDeveloped() }, h('span', { class: 'lbl' }, icon('share'), t('develop_n', { n }))),
  ];
}

/** Develop's own shortcuts. Returns true when the key was used. */
function developKey(e, key, ctrl) {
  if (ctrl && key === 'z') { undoEdit(e.shiftKey); return true; }
  if (ctrl && key === 'y') { undoEdit(true); return true; }
  if (ctrl && key === 'c') { copyEdits(); return true; }
  if (ctrl && key === 'v') { pasteEdits(); return true; }
  if (ctrl && key === 'u') { autoDevelop(); return true; }
  if (ctrl) return false;
  if (D.tool === 'mask' && maskKey(e, key)) return true;
  if (D.tool && e.key === 'Escape') { endTool(D.tool !== 'mask'); return true; }        // masks stay: undo takes them back
  if (D.tool && e.key === 'Enter') { endTool(); return true; }
  if (key === 'r') { startTool('crop'); return true; }
  if (key === 'w') { startTool('pick'); return true; }
  if (key === 'm') { startTool('mask'); return true; }
  if (key === 'b') { toggleWhite(); return true; }
  if (key === 'c') { setBefore(true); return true; }
  if (e.key === '\\') { setBefore(!D.before); return true; }
  if (key === 'j') { toggleWarnings(); return true; }
  if (key === 'p') { flagSelected(e.shiftKey || null); if (e.shiftKey && S.sel.develop.size < 2) moveFocus(1, 0, false); return true; }
  if (key === 'u') { flagSelected(false); return true; }
  if (key === 't') { toggleTodo(selectedItems('develop').map(i => i.path)); return true; }
  if (e.key === ' ' || e.key === 'Enter') { toggleZoom(); return true; }
  return false;
}

const breathe = () => new Promise(r => { const c = new MessageChannel(); c.port1.onmessage = r; c.port2.postMessage(0); });   // (timers stall in a minimised window)

/** Flag the selected photos, or take the flags away when all of them have one. on: true or false to decide it. */
function flagSelected(on = null) {
  const paths = selectedItems('develop').map(i => i.path);
  setFlags(paths, on ?? !allFlagged(paths));
}

async function exportDeveloped(items = selectedItems('develop')) {
  if (!items.length || S.view !== 'develop') return;
  if (S.task) { toast(t('busy'), { kind: 'info' }); return; }
  const begun = await call('begin_develop_export');
  if (!begun) return;
  if (begun.busy) { toast(t('busy'), { kind: 'info' }); return; }
  if (begun.error) { toast(t('error_' + begun.error), { kind: 'error' }); return; }
  const job = D.exporting = { cancelled: false }, outputs = [], finished = [], failures = [], total = items.length;
  const read = async path => {
    const info = await call('open_raw', path);
    if (!info || info.error) throw new Error(info ? info.error : '');
    const [pixels, clean] = await Promise.all([fetchRaw(path, 'full'), info.edits.ai_denoise ? fetchClean(path, 'full', 'export') : null]);
    return { info, pixels, clean };
  };
  let ahead = null;                              // the next photo decodes while this one is being saved
  const progress = (done, name) => { S.task = { kind: 'develop', done: Math.floor(done), total, fraction: done / total, name }; updateExportProgress(); };
  progress(0, items[0].name);
  if (S.view === 'develop') { renderToolbar(); renderListBar(); }
  try {
    await saving;
    for (let i = 0; i < total && !job.cancelled; i++) {
      const { path, name } = items[i];
      let photo = null;
      progress(i, name);
      try {
        const mine = ahead || read(path);
        ahead = null;
        const { info, pixels, clean } = await mine;
        if (i + 1 < total) { ahead = read(items[i + 1].path); ahead.catch(() => {}); }     // (its own turn reports the error)
        progress(i + 0.4, name);
        photo = developEngine().load(info, 'full', pixels);
        if (clean) D.engine.setClean(photo, clean);
        await readyMasks(path, info, photo, info.edits);
        const { w, h: hgt, data } = await D.engine.full(photo, fullEdits(info, info.edits), breathe);
        progress(i + 0.5, name);
        const res = await (await fetch(`/developed?t=${S.token}&w=${w}&h=${hgt}&p=${encodeURIComponent(path)}`, { method: 'POST', body: new Blob([data]) })).json();     // (a Blob uploads twice as fast as the array)
        if (res.error) throw new Error(res.error);
        outputs.push(res.path);
        finished.push(path);
        const item = devItem(path);
        if (item) item.done = true;
      } catch (e) {
        failures.push(`${name}: ${e.message || t('dev_failed')}`);
      } finally {
        if (photo && D.engine) D.engine.unload(photo);
      }
    }
  } finally {
    if (D.engine) D.engine.releaseTiles();
    D.exporting = null;
    S.task = null;
    await call('end_develop_export');
    if (S.view === 'develop') renderListBar();
  }
  if (S.view === 'develop') { refreshTileStates(); renderToolbar(); }
  setMarks('todo', finished, false);
  if (outputs.length) toast(tn('dev_exported', outputs.length), { action: { label: t('view'), fn: () => showAndSelect('edited', outputs) } });
  else if (job.cancelled) toast(t('dev_export_stopped'), { kind: 'info' });
  if (failures.length) confirmDialog({ title: tn('n_failed', failures.length), message: failures.slice(0, 8).join('\n'), cancel: null });
}
