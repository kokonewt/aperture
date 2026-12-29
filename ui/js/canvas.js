'use strict';
/* Toolbar, canvas (the photo being worked on), guides and the full-screen viewer. */

// ---------------------------------------------------------------------------
// Toolbar: [panel toggle + what you're looking at] [mode switch] [primary action]
// ---------------------------------------------------------------------------
function ensureToolbar() {
  if (!S.ui.tb || !S.ui.tb.left.isConnected) {
    S.ui.tb = { left: h('div', { class: 'tb-left' }), center: h('div', { class: 'tb-center' }), right: h('div', { class: 'tb-right' }) };
    $('#toolbar').replaceChildren(S.ui.tb.left, S.ui.tb.center, S.ui.tb.right);
    S.ui.modeSeg = null;
  }
  return S.ui.tb;
}

function renderToolbar() {
  const tb = ensureToolbar();
  if (!isLibView()) { tb.left.replaceChildren(); tb.center.replaceChildren(); tb.right.replaceChildren(); S.ui.modeSeg = null; return; }
  const view = S.view, list = S.lists[view] || [], sel = selectedItems(), cur = currentItem();
  let title, sub;
  if (isWorkView() && S.mode === 'stitch' && sel.length) {
    title = tn('stitch_title', sel.length);
    sub = t('stitch_sub');
  } else if (cur) {
    title = cur.name;
    sub = sel.length > 1 ? tn('n_selected', sel.length, { total: list.length }) : `${formatBytes(cur.size)} \u00b7 ${t('nav_' + view)}`;
  } else {
    title = t('nav_' + view);
    sub = tn('n_photos', list.length);
  }
  tb.left.replaceChildren(
    h('button', { class: 'btn ghost icon', title: `${t('toggle_panel')} (Ctrl+B)`, onClick: () => togglePanel() }, icon('sidebar')),
    h('div', { class: 'tb-titles' }, h('div', { class: 'tb-title', title }, title), h('div', { class: 'tb-sub' }, sub)));

  if (isWorkView()) {
    if (!S.ui.modeSeg || !tb.center.contains(S.ui.modeSeg)) {
      S.ui.modeSeg = segmented([
        { value: 'frame', label: t('tab_frame'), icon: 'frame', title: t('tab_frame_tip') },
        { value: 'stitch', label: t('tab_stitch'), icon: 'stitch', title: t('tab_stitch_tip') },
        { value: 'info', label: t('tab_info'), icon: 'info', title: t('tab_info_tip') },
      ], S.mode, setMode);
      S.ui.modeSeg.id = 'mode-seg';
      tb.center.replaceChildren(S.ui.modeSeg);
    } else S.ui.modeSeg.setValue(S.mode);
  } else { tb.center.replaceChildren(); S.ui.modeSeg = null; }

  fill(tb.right, toolbarActions());
}

function toolbarActions() {
  const sel = selectedItems();
  if (isWorkView() && S.mode === 'info') {
    const dirty = S.info && S.info.dirty && S.info.dirty.size;
    const editable = sel.filter(i => isJpeg(i.path)).length;
    return [
      dirty ? h('button', { class: 'btn ghost', onClick: revertInfo }, t('revert')) : null,
      h('button', { id: 'save-btn', class: 'btn primary', disabled: !dirty || !editable, onClick: saveInfo, title: 'Ctrl+S' },
        h('span', { class: 'lbl' }, icon('check'), editable > 1 ? tn('save_n', editable) : t('save'))),
    ];
  }
  if (isWorkView()) return exportButton();
  if (S.view === 'develop') return developActions();
  const upload = S.view === 'exports' ? uploadActions() : [];
  if (!sel.length) return upload;
  const cur = currentItem();
  return [
    h('button', { class: 'btn ghost icon', title: `${t('quick_look')} (Space)`, onClick: () => openViewer(S.view, cur.path) }, icon('eye')),
    h('button', { class: 'btn ghost icon', title: t('show_in_folder'), onClick: () => call('reveal', cur.path) }, icon('folder')),
    h('button', { class: 'btn danger', title: `${t('move_to_bin')} (Delete)`, onClick: () => deleteItems(S.view, sel.map(i => i.path)) },
      icon('trash'), sel.length > 1 ? String(sel.length) : null),
    ...upload,
  ];
}

function exportButton() {
  const kind = S.mode === 'stitch' ? 'stitch' : 'frame';
  const n = kind === 'stitch' ? S.stitchOrder.length : S.sel[S.view].size;
  const ok = kind === 'stitch' ? n >= 2 : n >= 1;
  if (S.task && S.task.kind === 'export') return exportProgressButton(() => call('cancel_task'));
  const btn = h('button', { id: 'export-btn', class: 'btn primary', disabled: !ok || !!S.task, onClick: runExport, title: 'Ctrl+Enter' });
  S.ui.exportBtn = null;
  let label;
  if (kind === 'stitch') label = ok ? t('stitch_n', { n }) : t('stitch_pick_two');
  else label = ok ? t('print_n', { n }) : t('print');
  btn.append(h('span', { class: 'lbl' }, icon(kind === 'stitch' ? 'stitch' : 'share'), label));
  return [btn];
}

/** The main button (Develop, Print, Stitch or Upload) while it works: a progress bar, and a way to stop when there is more than one photo. */
function exportProgressButton(cancel) {
  const btn = h('button', { id: 'export-btn', class: 'btn primary working' }, h('div', { class: 'progress-fill' }), h('span', { class: 'lbl' }));
  S.ui.exportBtn = btn;
  updateExportProgress();
  return [btn, S.task.total > 1 ? h('button', { class: 'btn ghost icon', title: t('cancel'), onClick: cancel }, icon('x')) : null];
}

function updateExportProgress() {
  const btn = S.ui.exportBtn;
  if (!btn || !S.task) return;
  const pct = Math.round((S.task.fraction || 0) * 100);
  btn.style.setProperty('--p', pct + '%');
  const { kind, done, total } = S.task, word = kind === 'export' && S.ui.stitching ? 'stitching' : { develop: 'developing', publish: 'uploading' }[kind] || 'printing';
  btn.querySelector('.lbl').textContent = kind === 'publish' && total && done >= total ? t('posting')      // all photos are there: only the post itself is missing
    : total > 1 ? t(word + '_count', { done: Math.min(done + 1, total), total }) : t(word);
}

async function runExport() {
  if (!isWorkView() || S.mode === 'info') return;
  if (S.task) { toast(t('busy'), { kind: 'info' }); return; }
  const kind = S.mode === 'stitch' ? 'stitch' : 'frame';
  const paths = kind === 'stitch' ? [...S.stitchOrder] : selectedItems().map(i => i.path);
  if (!paths.length || (kind === 'stitch' && paths.length < 2)) return;
  S.ui.stitching = kind === 'stitch';          // before the call: the first progress event can be faster than its answer
  const res = await call('export', kind, paths, S.settings.stamped ? S.title : '');
  if (!res) return;
  if (res.busy) { toast(t('busy'), { kind: 'info' }); return; }
  if (res.error) { toast(t('error_' + res.error), { kind: 'error' }); return; }
  if (res.recent_titles) S.settings.recent_titles = res.recent_titles;
  S.task = { kind: 'export', done: 0, total: kind === 'stitch' ? 1 : paths.length, fraction: 0, name: '' };
  renderToolbar();
  const st = S.ui.stage;
  startPrint(S.task.total, st && st.img && st.key === previewKey(kind, kind === 'stitch' ? paths : [(currentItem() || {}).path]) ? st.img.src : null);
}

// ---------------------------------------------------------------------------
// Canvas
// ---------------------------------------------------------------------------
function renderCanvas() {
  const canvas = $('#canvas');
  if (S.view !== 'develop' || !S.paths.root_ok || !S.sel.develop.size) leaveDevelop();
  if (!S.paths.root_ok && S.view !== 'settings') { mountPage(renderWelcome()); return; }
  if (S.view === 'import') { mountPage(renderImport()); return; }
  if (S.view === 'settings') { mountPage(renderSettings()); return; }
  canvas.classList.remove('page-mode');
  const items = S.lists[S.view] || [];
  const sel = selectedItems();
  if (!items.length) { showGuide(emptyGuide(S.view)); return; }
  if (S.view === 'exports' && (sel.length || lineupItems().length)) { renderPost(); return; }
  if (!sel.length) { showGuide(viewGuide(S.view)); return; }
  if (S.view === 'develop') { renderDevelop(); return; }
  const st = ensureStage();
  // Frame/Stitch output is a photo on white paper: the frame itself is the paper, so ratio changes reshape it.
  st.root.classList.toggle('paper', isWorkView() && S.mode !== 'info');
  renderCaption();
  if (isWorkView() && S.mode === 'stitch' && sel.length < 2) {
    stageMessage('stitch', t('stitch_need_two_title'), t('select_photos_stitch'));
    return;
  }
  // Stepping quickly (held arrow keys) waits for a pause before asking for a render.
  const now = performance.now();
  const rapid = now - (S.ui.lastStageAt || 0) < 180;
  S.ui.lastStageAt = now;
  if (isWorkView() && S.mode !== 'info') { stageLoading(true); schedulePreview(rapid ? 140 : 20); }
  else {
    const cur = currentItem();
    if (st.key !== 'orig|' + cur.path) {
      st.key = 'orig|' + cur.path;
      stageLoading(true);
      clearTimeout(st.viewTimer);
      st.viewTimer = setTimeout(() => { if (st.key === 'orig|' + cur.path) showInStage(stageViewUrl(cur.view), { name: cur.name }); }, rapid ? 140 : 0);
    }
  }
}

/** The /view URL at the size the canvas shows it (bucketed so the server cache stays useful). */
function stageViewUrl(url) { return `${url}&s=${stageViewPx()}`; }

function stageViewPx() {
  const r = $('#canvas').getBoundingClientRect();
  const need = Math.max(r.width, r.height) * (window.devicePixelRatio || 1);
  return [1200, 1600, 2000].find(b => b >= need) || 2600;
}

function mountPage(el) {
  const canvas = $('#canvas');
  unmountStage();
  const sameView = canvas.dataset.page === S.view;
  const scroll = sameView ? canvas.scrollTop : 0;
  canvas.classList.add('page-mode');
  if (S.ui.pageEnter || !sameView) el.classList.add('enter');
  S.ui.pageEnter = false;
  canvas.dataset.page = S.view;
  canvas.replaceChildren(el);
  canvas.scrollTop = scroll;
}

function showGuide(card) {
  const canvas = $('#canvas');
  unmountStage();
  canvas.dataset.page = '';
  canvas.replaceChildren(h('div', { class: 'guide' }, card));
}

// --- the stage keeps its frame between photos so size/ratio changes morph instead of jumping ---
const stageObserver = new ResizeObserver(() => { cancelPrint(); fitStage(true); if (S.ui.stage && S.ui.stage.key) schedulePreview(400); });

function ensureStage() {
  const canvas = $('#canvas');
  let st = S.ui.stage;
  if (st && canvas.contains(st.root)) return st;
  canvas.dataset.page = '';
  const frame = h('div', { class: 'frame instant' });
  const busy = h('div', { class: 'spinner busy' });
  const msg = h('div', { class: 'stage-msg hidden' });
  const tag = h('div', { class: 'compare-tag' }, t('original'));
  const root = h('div', { class: 'stage', title: t('preview_tip') }, frame, busy, msg, tag);
  const cap = h('div', { class: 'caption' });
  canvas.replaceChildren(root, cap);
  st = S.ui.stage = { root, frame, busy, msg, cap, w: 0, h: 0, key: null, px: 0, seq: 0, img: null, orig: null, name: '' };
  root.addEventListener('dblclick', () => { if (st.img && st.img.src && !st.frame.style.visibility) openImageViewer(st.img.src, st.name); });
  stageObserver.observe(root);
  return st;
}

function unmountStage() {
  cancelPrint();
  if (S.ui.stage) stageObserver.unobserve(S.ui.stage.root);
  S.ui.stage = null;
}

function fitStage(instant) {
  const st = S.ui.stage;
  if (!st || !st.w) return;
  const r = st.root.getBoundingClientRect();
  const pad = r.width < 520 ? 20 : 40;
  const aw = Math.max(40, r.width - pad * 2), ah = Math.max(40, r.height - pad * 2);
  const s = Math.min(aw / st.w, ah / st.h);
  if (instant) st.frame.classList.add('instant');
  st.frame.style.width = Math.round(st.w * s) + 'px';
  st.frame.style.height = Math.round(st.h * s) + 'px';
  if (instant) { st.frame.getBoundingClientRect(); requestAnimationFrame(() => st.frame.classList.remove('instant')); }
}

function stageLoading(on) {
  const st = S.ui.stage;
  if (st) st.root.classList.toggle('loading', !!on);
}

function stageMessage(iconName, title, body) {
  const st = S.ui.stage;
  if (!st) return;
  cancelPrint();
  st.key = null;
  st.seq++;
  stageLoading(false);
  st.frame.style.visibility = 'hidden';
  st.msg.replaceChildren(h('div', null, icon(iconName), h('div', { class: 't1' }, title), body ? h('div', null, body) : null));
  st.msg.classList.remove('hidden');
}

/** Cross-fade a new image into the frame once it has loaded; the frame morphs to the new shape. */
function showInStage(url, { width = 0, height = 0, original = null, name = '' } = {}) {
  const st = S.ui.stage;
  if (!st) return;
  cancelPrint();
  const seq = ++st.seq;
  const pre = new Image();
  pre.decoding = 'async';
  pre.src = url;
  // decode() finishes off the main thread; the decoded element itself goes into the frame.
  pre.decode().then(() => {
    if (seq !== st.seq || S.ui.stage !== st) return;
    const first = !st.w || st.frame.style.visibility === 'hidden';
    st.w = width || pre.naturalWidth;
    st.h = height || pre.naturalHeight;
    st.name = name;
    st.frame.style.visibility = '';
    st.msg.classList.add('hidden');
    fitStage(first);
    const img = pre;
    img.className = 'preview' + (first ? '' : ' out');
    img.alt = '';
    st.frame.append(img);
    if (first && S.ui.developFirst && st.root.classList.contains('paper')) develop(img);
    S.ui.developFirst = false;
    const old = st.img;
    st.img = img;
    if (!first) requestAnimationFrame(() => requestAnimationFrame(() => { img.classList.remove('out'); if (old) old.classList.add('leaving', 'out'); }));
    for (const el of st.frame.querySelectorAll('img.preview')) if (el !== img && el !== old) el.remove();
    if (old) setTimeout(() => old.remove(), 360);
    // The original (for Compare) is fetched once the preview has settled, or on the first press,
    // so it never competes with the preview render.
    clearTimeout(st.origTimer);
    st.origUrl = original;
    if (original) {
      if (!st.orig) {
        st.orig = h('img', { class: 'original', alt: '' });
        st.orig.addEventListener('load', () => st.orig && st.orig.classList.add('ready'));
      }
      if (st.orig.dataset.want !== original) { st.orig.dataset.want = original; st.orig.removeAttribute('src'); st.orig.classList.remove('ready'); }
      st.frame.append(st.orig);
      st.origTimer = setTimeout(() => loadOriginal(st), 700);
    } else if (st.orig) { st.orig.remove(); st.orig = null; }
    stageLoading(false);
    prefetchNeighbors();
  }, () => {
    if (seq !== st.seq) return;
    stageMessage('alert', t('cannot_read'), name);
  });
}

/** After the canvas settles, warm up the photos the user is likely to step to next. */
function prefetchNeighbors() {
  clearTimeout(S.ui.prefetchTimer);
  S.ui.prefetchTimer = setTimeout(() => {
    const cur = currentItem();
    if (!cur || (isWorkView() && S.mode === 'stitch')) return;
    const sel = selectedItems();
    const pool = sel.length > 1 ? sel : visibleItems();
    const i = pool.findIndex(x => x.path === cur.path);
    if (i < 0) return;
    const next = [pool[i + 1], pool[i - 1], pool[i + 2]].filter(Boolean);
    if (isWorkView() && S.mode === 'frame') call('prefetch_previews', next.map(x => x.path));
    else for (const x of next.slice(0, 2)) { const im = new Image(); im.src = stageViewUrl(x.view); }
  }, 250);
}

function loadOriginal(st = S.ui.stage) {
  if (st && st.orig && st.orig.dataset.want && st.orig.getAttribute('src') !== st.orig.dataset.want) st.orig.src = st.orig.dataset.want;
}

function renderCaption() {
  const st = S.ui.stage;
  if (!st) return;
  const sel = selectedItems(), cur = currentItem();
  const parts = [];
  if (sel.length > 1 && !(isWorkView() && S.mode === 'stitch')) {
    const idx = Math.max(0, sel.findIndex(i => i.path === cur.path));
    parts.push(h('div', { class: 'pager' },
      h('button', { class: 'btn icon', title: `${t('prev')} ([)`, onClick: () => stepCurrent(-1) }, icon('chevronLeft')),
      h('span', null, `${idx + 1} / ${sel.length}`),
      h('button', { class: 'btn icon', title: `${t('next')} (])`, onClick: () => stepCurrent(1) }, icon('chevronRight'))));
  }
  st.fileEl = h('span', { class: 'file' });
  parts.push(st.fileEl);
  if (isWorkView() && S.mode === 'frame') {
    const cmp = h('button', { class: 'btn ghost', title: t('compare_tip') }, icon('compare'), h('span', { class: 'txt' }, t('compare')));
    const on = () => { loadOriginal(st); st.root.classList.add('comparing'); };
    const off = () => st.root.classList.remove('comparing');
    cmp.addEventListener('pointerdown', on);
    cmp.addEventListener('pointerup', off);
    cmp.addEventListener('pointerleave', off);
    parts.push(cmp);
  }
  if (!isWorkView() || S.mode === 'info') st.fileEl.textContent = cur ? cur.name : '';
  st.cap.replaceChildren(...parts);
}

function setCaptionFile(text) {
  const st = S.ui.stage;
  if (st && st.fileEl) { st.fileEl.textContent = text; st.fileEl.title = text; }
}

// --- live preview ---
let previewSeq = 0;
const schedulePreview = (() => { let id; return (ms = 150) => { clearTimeout(id); id = setTimeout(updatePreview, ms); }; })();

function previewKey(kind, paths) {
  const s = S.settings;
  return JSON.stringify([kind, paths, s.stamped ? S.title : '', s.ratio, s.format, s.backdrop, s.postcard, s.stamped, s.selected_details, s.detail_font,
    s.font_size_bottom, s.font_size_left, s.add_border, s.padding_percent, s.compress]);
}

/** How long the photo's long side is on this screen, at most: previews at rest are rendered at that size, so they are sharp. */
function previewPx(st) {
  const [a, b] = S.settings.ratio.split(':').map(Number), r = st.root.getBoundingClientRect(), pad = r.width < 520 ? 40 : 80;
  const w = Math.min(Math.max(40, r.width - pad), Math.max(40, r.height - pad) * a / b);
  return clamp(Math.ceil(Math.max(w, w * b / a) * (window.devicePixelRatio || 1) / 20) * 20, PREVIEW_QUICK, 2000);
}
const PREVIEW_QUICK = 1100;                      // px, while a slider moves (app.py: PREVIEW_MAX)

/** The settings that shape a render, sent along so previews never wait for (or race) a save. */
function renderValues() {
  const { ratio, format, backdrop, postcard, stamped, selected_details, detail_font, font_size_bottom, font_size_left, add_border, padding_percent, compress } = S.settings;
  return { ratio, format, backdrop, postcard, stamped, selected_details, detail_font, font_size_bottom, font_size_left, add_border, padding_percent, compress };
}

function previewTarget() {
  const kind = S.mode === 'stitch' ? 'stitch' : 'frame';
  const cur = currentItem();
  const paths = kind === 'stitch' ? [...S.stitchOrder] : (cur ? [cur.path] : []);
  return { kind, cur, paths, ok: paths.length >= (kind === 'stitch' ? 2 : 1) };
}

/** A slider is moving: show the value now, without saving it. The release (change event) saves. */
function scrubSetting(patch) {
  Object.assign(S.settings, patch);
  if (S.view === 'settings') refreshSamples();
  else if (S.ui.stage && isWorkView() && S.mode !== 'info') scrubStage();
}

/** Put a new rendering of the same photo in place of the one on show, without a cross-fade. */
async function swapPreview(st, url, current) {
  const img = new Image();
  img.src = url;
  try { await img.decode(); } catch (e) { return false; }
  if (!current()) return false;
  st.seq++;             // drops a cross-fade still on its way in
  img.className = 'preview live';
  img.alt = '';
  for (const el of st.frame.querySelectorAll('img.preview')) el.remove();
  st.frame.prepend(img);
  st.img = img;
  return true;
}

const scrubStage = latest(async () => {
  const st = S.ui.stage;
  if (!st || !isWorkView() || S.mode === 'info') return;
  const { kind, paths, ok } = previewTarget();
  const key = previewKey(kind, paths);
  if (!ok || key === st.key) return;
  if (!st.img || st.frame.style.visibility === 'hidden') { schedulePreview(0); return; }
  cancelPrint();
  const seq = ++previewSeq;
  const current = () => seq === previewSeq && S.ui.stage === st;
  const res = await call('render_preview', kind, paths, S.title, renderValues());
  if (!current() || !res || res.stale || res.error) return;
  if (!await swapPreview(st, res.url, current)) return;
  st.key = key;
  st.px = PREVIEW_QUICK;
  schedulePreview(260);                          // sharp again as soon as it rests
  // Rounding makes the shape wobble by a pixel between values; only follow real changes.
  if (Math.abs(res.width / res.height / (st.w / st.h) - 1) > 0.005) { st.w = res.width; st.h = res.height; fitStage(true); }
  setCaptionFile(res.name);
  showTextFit(res.layout);
});

async function updatePreview() {
  const st = S.ui.stage;
  if (!st || !isWorkView() || S.mode === 'info') return;
  const { kind, cur, paths, ok } = previewTarget();
  if (!ok) { stageLoading(false); return; }
  const key = previewKey(kind, paths);
  const px = previewPx(st), sharpen = key === st.key;      // the same picture again, only larger
  if (sharpen && (st.px >= px || printJob)) { stageLoading(false); return; }
  const seq = ++previewSeq;
  if (!sharpen) stageLoading(true);
  const res = await call('render_preview', kind, paths, S.title, renderValues(), px);
  if (seq !== previewSeq || S.ui.stage !== st || (res && res.stale)) return;
  if (sharpen) {
    if (res && !res.error && await swapPreview(st, res.url, () => seq === previewSeq && S.ui.stage === st && st.key === key)) st.px = px;
    return;
  }
  if (!res || res.error) {
    stageMessage('alert', t('preview_failed'), res && res.error ? res.error : '');
    setCaptionFile('');
    return;
  }
  st.key = key;
  st.px = px;
  showInStage(res.url, { width: res.width, height: res.height, name: res.name, original: kind === 'frame' && cur ? stageViewUrl(cur.view) : null });
  setCaptionFile(res.name);
  showTextFit(res.layout);
}

// ---------------------------------------------------------------------------
// Guides: empty canvases explain the next step and offer it as a button.
// ---------------------------------------------------------------------------
function guideCard({ iconName, title, lead, steps = [], actions = null }) {
  return h('div', { class: 'guide-card' },
    h('div', { class: 'guide-mark' }, icon(iconName)),
    h('h2', null, title),
    lead ? h('p', { class: 'lead' }, lead) : null,
    steps.length ? h('div', { class: 'steps' }, steps) : null,
    actions ? h('div', { class: 'step', style: { paddingLeft: 0 } }, h('div', { class: 'actions', style: { gridColumn: '1 / -1' } }, actions)) : null);
}

function step(n, state, title, desc, actions = null) {
  return h('div', { class: 'step ' + state },
    h('div', { class: 'num' }, state === 'done' ? icon('check') : n),
    h('div', null, h('div', { class: 'st' }, title), desc ? h('div', { class: 'sd' }, desc) : null,
      actions ? h('div', { class: 'actions' }, actions) : null));
}

const kbd = k => h('span', { class: 'kbd' }, k);

function viewGuide(view) {
  const items = S.lists[view] || [];
  if (view === 'develop') {
    const first = visibleItems(view)[0];
    if (!first && S.developFilter === 'todo') return guideCard({ iconName: 'todo', title: t('todo_none'), lead: t('todo_none_body'), actions: [chooseTodoButton()] });
    return guideCard({
      iconName: 'sliders', title: t('guide_dev_title'), lead: t('guide_dev_lead'),
      steps: [
        step(1, 'active', t('guide_dev_1'), [t('guide_dev_1d'), ' ', kbd('\u2190 \u2192')],
          first ? [h('button', { class: 'btn primary', onClick: () => { selectPaths([first.path]); revealPath(first.path); } }, t('guide_start_first'))] : null),
        step(2, '', t('guide_dev_2'), [t('guide_dev_2d'), ' ', kbd('Ctrl+C'), ' ', kbd('Ctrl+V')]),
        step(3, '', t('guide_dev_3'), [t('guide_dev_3d'), ' ', kbd('P')]),
        step(4, '', t('guide_export'), [t('guide_dev_4d'), ' ', kbd('Ctrl+Enter'), ' ', t('guide_dev_4e'), ' ', kbd('Ctrl+Shift+E')]),
      ],
    });
  }
  if (view === 'exports') {
    return guideCard({
      iconName: 'share', title: t('guide_exports_title'), lead: t('guide_exports_lead'),
      steps: [
        step(1, 'active', t('guide_post_1'), [t('guide_post_1d'), ' ', kbd('P')]),
        step(2, '', t('guide_post_2'), t('guide_post_2d')),
        step(3, '', t('guide_post_3'), t('guide_post_3d')),
      ],
    });
  }
  const todo = view === 'edited' ? items.filter(i => !(i.exported || []).includes(S.settings.ratio)) : items;
  const selectAllBtn = h('button', { class: 'btn', onClick: () => guardInfo().then(ok => ok && selectAll()) }, t('select_all'), ' ', kbd('Ctrl+A'));
  if (S.mode === 'info') {
    return guideCard({
      iconName: 'info', title: t('guide_info_title'), lead: t('guide_info_lead'),
      steps: [
        step(1, 'active', t('guide_pick'), t('guide_pick_d'), [selectAllBtn]),
        step(2, '', t('guide_info_2'), t('guide_info_2d')),
        step(3, '', t('guide_info_3'), [t('guide_info_3d'), ' ', kbd('Ctrl+S')]),
      ],
    });
  }
  if (S.mode === 'stitch') {
    return guideCard({
      iconName: 'stitch', title: t('guide_stitch_title'), lead: t('guide_stitch_lead'),
      steps: [
        step(1, 'active', t('guide_stitch_1'), [t('guide_stitch_1d'), ' ', kbd('Ctrl'), '+', t('click')]),
        step(2, '', t('guide_stitch_2'), t('guide_stitch_2d')),
        step(3, '', t('guide_stitch_3'), t('guide_stitch_3d')),
      ],
    });
  }
  if (view === 'edited' && !todo.length) {
    return guideCard({
      iconName: 'checkCircle', title: t('guide_done_title'), lead: t('guide_done_lead', { ratio: S.settings.ratio }),
      actions: [
        h('button', { class: 'btn primary', onClick: () => setView('exports') }, icon('share'), t('guide_view_exports')),
        selectAllBtn,
      ],
    });
  }
  const pickTodo = view === 'edited' && todo.length !== items.length
    ? h('button', { class: 'btn primary', onClick: () => guardInfo().then(ok => ok && selectPaths(todo.map(i => i.path))) }, tn('select_todo', todo.length))
    : null;
  return guideCard({
    iconName: 'frame', title: t('guide_frame_title'), lead: t('guide_frame_lead'),
    steps: [
      step(1, 'active', t('guide_pick'), t('guide_pick_d'), [pickTodo, selectAllBtn]),
      step(2, '', t('guide_look'), t('guide_look_d')),
      step(3, '', t('guide_export'), [t('guide_export_d'), ' ', kbd('Ctrl+Enter')]),
    ],
  });
}

function emptyGuide(view) {
  if (view === 'edited' || view === 'dropped') {
    return guideCard({
      iconName: 'image', title: t('guide_empty_title'), lead: t('guide_empty_lead'),
      steps: [
        step(1, S.counts.develop ? 'done' : 'active', t('guide_empty_1'), t('guide_empty_1d'),
          S.counts.develop ? null : [h('button', { class: 'btn', onClick: () => setView('import') }, icon('sd'), t('go_import'))]),
        step(2, S.counts.develop ? 'active' : '', t('guide_empty_2'), t('guide_empty_2d', { path: S.paths.edited || 'Edited' }),
          [S.counts.develop ? h('button', { class: 'btn', onClick: () => setView('develop') }, icon('sliders'), t('nav_develop')) : null,
            h('button', { class: 'btn', onClick: () => call('open_folder', 'edited') }, icon('folder'), t('open_folder'))]),
        step(3, '', t('guide_empty_3'), t('guide_empty_3d')),
      ],
    });
  }
  if (view === 'develop') {
    return guideCard({
      iconName: 'sliders', title: t('empty_develop_title'), lead: t('empty_develop_body'),
      actions: [h('button', { class: 'btn primary', onClick: () => setView('import') }, icon('sd'), t('go_import'))],
    });
  }
  return guideCard({
    iconName: 'share', title: t('empty_exports_title'), lead: t('empty_exports_body'),
    actions: [h('button', { class: 'btn primary', onClick: () => setView('edited') }, icon('grid'), t('guide_go_edited'))],
  });
}

// ---------------------------------------------------------------------------
// Full-screen viewer
// ---------------------------------------------------------------------------
/** list: what next/previous step through (the line-up passes itself, to swipe through a post in order). */
function openViewer(view, path, list = visibleItems(view)) {
  // A filter may hide the photo on the canvas: step through the whole list then.
  const items = [...(list.some(i => i.path === path) ? list : S.lists[view])];
  let idx = items.findIndex(i => i.path === path);
  if (idx < 0) return;
  const pushes = view === 'exports' && list !== S.lists.exports && items.length > 1 && items.every(i => lineupNumber(i.name));   // a post swipes, the library fades
  const canDelete = view === 'exports';
  const bar = h('div', { class: 'viewer-bar' }), photo = h('div', { class: 'viewer-photo' }), chips = h('div', { class: 'viewer-info' });
  const prev = h('button', { class: 'btn icon viewer-nav prev', onClick: () => go(-1) }, icon('chevronLeft'));
  const next = h('button', { class: 'btn icon viewer-nav next', onClick: () => go(1) }, icon('chevronRight'));
  const stage = h('div', { class: 'viewer-stage' }, photo, h('div', { class: 'spinner light' }), prev, next);
  const root = h('div', { class: 'viewer' }, bar, stage, chips);
  const close = () => { seq++; leave(root); popOverlay(entry); };
  let seq = 0, lastShow = 0;

  /** Put el on top. The photo before it stays underneath until el covers it, so the screen never blinks to black. */
  const present = async (el, ms, push = 0) => {
    const old = [...photo.children];
    photo.append(el);
    if (ms && push && old.length && !reducedMotion.matches) {
      const timing = { duration: 320, easing: 'cubic-bezier(.25, .1, .25, 1)', fill: 'both' };
      const off = photo.clientWidth + 144;       // past the arrows, out of the window
      const slide = el.animate([{ transform: `translateX(${push * off}px)` }, { transform: 'none' }], timing);
      for (const o of old) o.animate([{ transform: getComputedStyle(o).transform }, { transform: `translateX(${-push * off}px)` }], timing);
      await new Promise(r => setTimeout(r, 320));
      slide.cancel();
    } else if (ms && !reducedMotion.matches) {
      const easing = 'ease-in-out';
      el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: ms, easing });
      for (const o of old) o.animate([{ opacity: getComputedStyle(o).opacity }, { opacity: 0 }], { duration: ms * 0.6, delay: ms * 0.4, easing, fill: 'both' });
      await new Promise(r => setTimeout(r, ms));
    }
    for (const o of old) o.remove();
  };
  const load = async url => { const im = new Image(); im.alt = ''; im.src = url; await im.decode(); return im; };

  const showPhoto = async (item, rapid, push) => {
    const mine = ++seq, current = () => mine === seq && root.isConnected;
    const fade = rapid ? 0 : photo.firstChild ? 240 : 320;   // no fades while an arrow key is held
    stage.classList.add('loading');
    // The canvas-size image comes first (usually cached), then the full-size one replaces it in place.
    const px = stageViewPx();
    let quick = null;
    try { quick = await load(stageViewUrl(item.view)); } catch (e) { /* the full-size request below decides */ }
    if (!current()) return;
    if (quick) {
      const reduced = Math.max(quick.naturalWidth, quick.naturalHeight) >= px;
      quick.classList.toggle('fill', reduced);     // same size on screen as the full-size image
      stage.classList.remove('loading');
      await present(quick, fade, push);
      if (!current()) return;
      for (const n of [items[idx + 1], items[idx - 1]]) if (n) new Image().src = stageViewUrl(n.view);   // next/previous open instantly
      if (!reduced) return;                        // already every pixel there is
      await new Promise(r => setTimeout(r, 120));  // don't fetch full size for photos just passed over
      if (!current()) return;
    }
    try {
      const full = await load(item.view);
      if (current()) await present(full, quick ? 0 : fade);
    } catch (e) {
      if (current() && !quick) await present(h('div', { class: 'viewer-broken' }, icon('alert'), h('div', null, t('cannot_read'))), fade);
    }
    if (current()) stage.classList.remove('loading');
  };

  const pickButton = item => {
    const n = lineupNumber(item.name);
    return h('button', { class: 'btn viewer-pick' + (n ? ' on' : ''), title: 'P', onClick: pickCurrent }, icon(n ? 'check' : 'plus'), n ? t('lineup_number', { n }) : t('lineup_add'));
  };
  const pickCurrent = () => {
    togglePicked([items[idx].name]);
    bar.querySelector('.viewer-pick').replaceWith(pickButton(items[idx]));
  };

  const show = (dir = 0) => {
    const item = items[idx], now = performance.now();
    const rapid = now - lastShow < 180;
    lastShow = now;
    fill(bar,
      h('button', { class: 'btn', onClick: close }, icon('x'), t('close')),
      view === 'exports' ? pickButton(item) : null,
      h('div', { class: 'name' }, item.name, h('span', { class: 'sub' }, `${idx + 1} / ${items.length}`)),
      h('button', { class: 'btn icon', title: t('open_default'), onClick: () => call('open_file', item.path) }, icon('external')),
      h('button', { class: 'btn icon', title: t('show_in_folder'), onClick: () => call('reveal', item.path) }, icon('folder')),
      canDelete ? h('button', { class: 'btn icon danger', title: t('move_to_bin'), onClick: removeCurrent }, icon('trash')) : null);
    prev.classList.toggle('hidden', idx === 0);
    next.classList.toggle('hidden', idx === items.length - 1);
    showPhoto(item, rapid, pushes ? dir : 0);
    call('photo_details', item.path).then(d => {
      if (!d || items[idx] !== item) return;
      const parts = [d['Camera Model'], d['Focal Length'], d['F-stop'], d['Shutter Speed'], d.ISO && 'ISO ' + d.ISO,
        [d.Date, d.Time].filter(Boolean).join(' '), d.Category,
        d.Latitude && d.Longitude ? `${d.Latitude}, ${d.Longitude}` : null];
      chips.replaceChildren(...parts.filter(Boolean).map(p => h('span', { class: 'vchip' }, p)));
    });
  };
  const go = d => { const n = idx + d; if (n >= 0 && n < items.length) { idx = n; show(d); } };
  async function removeCurrent() {
    const item = items[idx];
    if (await deleteItems(view, [item.path])) {
      items.splice(idx, 1);
      if (!items.length) { close(); return; }
      idx = Math.min(idx, items.length - 1);
      show();
    }
  }
  const entry = {
    onKey: e => {
      if (e.key === 'Escape' || e.key === ' ') { e.preventDefault(); close(); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); go(-1); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); go(1); }
      else if (view === 'exports' && !e.ctrlKey && e.key.toLowerCase() === 'p') { e.preventDefault(); pickCurrent(); }
      else if (e.key === 'Delete' && canDelete) { e.preventDefault(); removeCurrent(); }
    },
  };
  pushOverlay(entry);
  $('#overlay-root').append(root);
  show();
}

function openImageViewer(src, name) {
  const root = h('div', { class: 'viewer' });
  const close = () => { leave(root); popOverlay(entry); };
  root.append(h('div', { class: 'viewer-bar' }, h('button', { class: 'btn', onClick: close }, icon('x'), t('close')),
    h('div', { class: 'name' }, name, h('span', { class: 'sub' }, t('preview'))), h('span', { style: { width: '80px' } })),
  h('div', { class: 'viewer-stage' }, h('img', { src, alt: '' })), h('div', { class: 'viewer-info' }));
  root.addEventListener('dblclick', close);
  const entry = { onKey: e => { if (e.key === 'Escape' || e.key === ' ') { e.preventDefault(); close(); } } };
  pushOverlay(entry);
  $('#overlay-root').append(root);
}
