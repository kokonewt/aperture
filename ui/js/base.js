'use strict';
/* Aperture front end - shared foundation: DOM helpers, translations, state, Python bridge, motion.
   Talks to Python through window.pywebview.api (app.py: class Api); Python pushes events back
   through window.Aperture.onEvent(name, payload) (see main.js). */

// Collected for debugging (and read by the UI test driver).
window.__errors = [];
window.addEventListener('error', e => window.__errors.push(String(e.message)));
window.addEventListener('unhandledrejection', e => window.__errors.push('unhandled: ' + (e.reason && e.reason.message || e.reason)));

// ---------------------------------------------------------------------------
// DOM helpers
// ---------------------------------------------------------------------------
const $ = (sel, root = document) => root.querySelector(sel);
const PROPS = new Set(['value', 'checked', 'disabled', 'textContent', 'innerHTML', 'tabIndex', 'draggable']);

function h(tag, props, ...children) {
  const el = document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v == null || (v === false && k !== 'draggable')) continue;   // images are draggable unless told otherwise
      if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (PROPS.has(k)) el[k] = v;
      else el.setAttribute(k, v === true ? '' : v);
    }
  }
  add(el, children);
  return el;
}

/** replaceChildren that, like h(), skips null/false and flattens arrays (the DOM method would print "null"). */
function fill(el, ...children) { el.replaceChildren(); add(el, children); return el; }

function add(el, children) {
  for (const c of children) {
    if (c == null || c === false) continue;
    if (Array.isArray(c)) add(el, c);
    else el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

const debounce = (fn, ms) => { let id; return (...a) => { clearTimeout(id); id = setTimeout(() => fn(...a), ms); }; };
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

function formatBytes(n) {
  if (!n) return '0 MB';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return `${n >= 100 || i < 2 ? Math.round(n) : n.toFixed(1)} ${units[i]}`;
}

// ---------------------------------------------------------------------------
// Translations (locales/*.json; English fills any gaps)
// ---------------------------------------------------------------------------
let T = {}, TF = {};
function t(key, vars) {
  let s = T[key] ?? TF[key] ?? key;
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] ?? m));
  return s;
}
function tn(key, n, vars = {}) {
  // Singular forms are per-language: Japanese has none, so never borrow English's.
  const k = n === 1 && (key + '_one') in T ? key + '_one' : key;
  return t(k, { n, ...vars });
}
async function loadLocale(lang) {
  const get = file => fetch(`/locales/${file}`).then(r => r.json()).catch(() => ({}));
  TF = await get('en.json');
  T = lang === 'JP' ? await get('jp.json') : TF;
  document.documentElement.lang = lang === 'JP' ? 'ja' : 'en';
}

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const LIB_VIEWS = ['develop', 'edited', 'exports', 'dropped'];    // views with the library panel
const WORK_VIEWS = ['edited', 'dropped'];                          // views with Frame / Stitch / Info
const MODES = ['frame', 'stitch', 'info'];
const ACCENTS = { sun: '#ffc93c', coral: '#f2654f', mint: '#34d3a0', sky: '#3f86ff', violet: '#8b6dff', graphite: '#8e8e93' };

// [EXIF field, label key, format hint shown as tooltip (and placeholder when the 4th item is true)]
const INFO_SECTIONS = [
  { title: 'info_camera', fields: [['Camera Model', 'info_model', 'Nikon Z50_2']] },
  { title: 'info_captured', fields: [['Date', 'info_date', 'YYYY-MM-DD', true], ['Time', 'info_time', 'HH:MM:SS', true]] },
  { title: 'info_exposure', fields: [['ISO', 'info_iso', '400'], ['Shutter Speed', 'info_shutter', '1/250'], ['F-stop', 'info_aperture', 'f/2.8'], ['Focal Length', 'info_focal', '50mm']] },
  { title: 'info_location', fields: [['Latitude', 'info_latitude', '35.676200'], ['Longitude', 'info_longitude', '139.650300'], ['Altitude', 'info_altitude', '40.0']], map: true },
  { title: 'info_category', fields: [['Category', 'info_category_field', 'Street']] },
];
const INFO_FIELDS = INFO_SECTIONS.flatMap(s => s.fields.map(f => f[0]));
const DETAIL_LABELS = {
  'ISO': 'detail_iso', 'Shutter Speed': 'detail_shutter', 'F-stop': 'detail_aperture', 'Focal Length': 'detail_focal',
  'Date': 'detail_date', 'Time': 'detail_time', 'Camera Model': 'detail_camera', 'Location': 'detail_location', 'Show Divider': 'detail_divider',
};
const isJpeg = path => /\.jpe?g$/i.test(path);

const S = {
  settings: {}, paths: {}, token: '', fonts: [], ratios: [], formats: [], detailKeys: [], version: '',
  view: 'edited', mode: 'frame', filter: 'all', developFilter: 'all', exportFilter: 'all', lineup: [],
  lists: {}, meta: {}, counts: {}, sel: {}, anchor: {}, focus: {},
  title: '', stitchOrder: [], task: null, sd: null, info: null, details: null,
  overlays: [], ui: {}, fresh: new Set(), presets: [],
};
for (const v of LIB_VIEWS) { S.lists[v] = []; S.sel[v] = new Set(); S.anchor[v] = null; S.focus[v] = null; }

const isLibView = (v = S.view) => LIB_VIEWS.includes(v) && S.paths.root_ok;
const isWorkView = (v = S.view) => WORK_VIEWS.includes(v) && S.paths.root_ok;

function visibleItems(view = S.view) {
  const items = S.lists[view] || [];
  if (view === 'exports' && S.exportFilter === 'left') return items.filter(i => !lineupNumber(i.name));
  if (view === 'develop') return S.developFilter === 'all' ? items : items.filter(i => i[S.developFilter]);   // flagged, todo or done
  if (view !== 'edited' || S.filter === 'all') return items;
  const ratio = S.settings.ratio;
  return items.filter(i => (S.filter === 'done') === (i.exported || []).includes(ratio));
}
function selectedItems(view = S.view) {
  const sel = S.sel[view];
  return (S.lists[view] || []).filter(i => sel.has(i.path));
}
/** The photo shown in the canvas: the focused one if it is selected, else the first selected. */
function currentItem(view = S.view) {
  const sel = selectedItems(view);
  return sel.find(i => i.path === S.focus[view]) || sel[0] || null;
}
function syncStitchOrder() {
  const sel = S.sel[S.view] || new Set();
  S.stitchOrder = S.stitchOrder.filter(p => sel.has(p));
  for (const p of sel) if (!S.stitchOrder.includes(p)) S.stitchOrder.push(p);
}

// ---------------------------------------------------------------------------
// Python bridge
// ---------------------------------------------------------------------------
const api = () => window.pywebview.api;
async function call(method, ...args) {
  try {
    return await api()[method](...args);
  } catch (e) {
    console.error(method, e);
    window.__errors.push(`${method}: ${e && e.message || e}`);
    toast(t('error_generic', { msg: e?.message || String(e) }), { kind: 'error' });
    return null;
  }
}

// ---------------------------------------------------------------------------
// Motion
// ---------------------------------------------------------------------------
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');

let activeTransition = null;

/* A view transition covers the page, and the browser drops clicks that land on it. End it on the press
   and hand the click to whatever is really under the pointer. */
window.addEventListener('pointerdown', e => {
  if (!activeTransition) return;
  activeTransition.skipTransition();
  const swallowed = e.target === document.documentElement;
  if (!swallowed || e.button !== 0) return;
  window.addEventListener('click', c => {
    if (c.target !== document.documentElement) return;
    const el = document.elementFromPoint(c.clientX, c.clientY);
    if (!el || el === document.documentElement) return;
    c.stopPropagation();
    el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window, clientX: c.clientX, clientY: c.clientY,
      ctrlKey: c.ctrlKey, shiftKey: c.shiftKey, metaKey: c.metaKey, altKey: c.altKey }));
  }, { capture: true, once: true });
}, true);

/** Run a synchronous DOM update as a view transition (cross-fade + rise), when available. The browser runs it a moment later: await the result to go on once it has happened. */
function navigate(update) {
  if (!document.startViewTransition || reducedMotion.matches || S.overlays.length) { update(); return null; }
  try {
    const vt = document.startViewTransition(update);
    activeTransition = vt;
    vt.finished.catch(() => {}).finally(() => { if (activeTransition === vt) activeTransition = null; });
    vt.ready.catch(() => {});
    return vt.updateCallbackDone.catch(() => {});
  } catch (e) {
    update();
    return null;
  }
}

/** Remove an element after its exit animation (class "out"). */
function leave(el, ms = 200) {
  if (!el || !el.isConnected) return;
  if (reducedMotion.matches) { el.remove(); return; }
  el.classList.add('out');
  setTimeout(() => el.remove(), ms);
}
