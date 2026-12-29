'use strict';
/* Boot, layout, navigation, events from Python, keyboard and drag & drop. */

async function boot() {
  const b = await api().bootstrap();
  S.settings = b.settings; S.paths = b.paths; S.fonts = b.fonts; S.ratios = b.ratios; S.formats = b.formats;
  S.lineup = b.settings.lineup || [];
  S.token = b.token;
  S.instagram = b.instagram;
  Object.assign(POST, { title: b.settings.post_title, text: b.settings.post_text, auto: b.settings.post_auto });
  S.detailKeys = b.detail_keys; S.postcards = b.postcards; S.version = b.version; S.presets = b.presets;
  if (b.busy) S.task = { kind: b.busy, fraction: 0, done: 0, total: 0, name: '' };
  if (b.dropped && b.dropped.length) S.view = 'dropped';
  await loadLocale(S.settings.app_language);
  injectFontFaces();
  applyTheme();
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', applyTheme);
  document.documentElement.style.setProperty('--tile', (S.settings.tile_size || 112) + 'px');
  bindGlobalEvents();
  bindPanelResizer();
  bindPanelTab();
  S.ui.enterAnim = true;
  S.ui.pageEnter = true;
  S.ui.developFirst = true;
  await refreshEverything();
  document.body.classList.add('ready');
  if (S.paths.root_ok && !S.settings.tour_done) setTimeout(startTour, 700);
  if (b.updated) toast(t('update_done', { v: S.version }));
  if (S.settings.check_updates) setTimeout(() => checkUpdates(true), 2500);       // after the first photo is on screen
}

async function refreshEverything() {
  await Promise.all([loadCounts(), loadList(S.view), refreshSd(false)]);
  selectFirstPhoto();
  renderAll();
}

/** With nothing selected, open the first photo in the canvas (the caller renders). Stitch needs two and keeps its guide. */
function selectFirstPhoto() {
  const wanted = S.view === 'develop' ? isLibView() : isWorkView() && S.mode !== 'stitch';
  const first = wanted && !S.sel[S.view].size && visibleItems()[0];
  if (!first) return;
  S.sel[S.view].add(first.path);
  S.focus[S.view] = S.anchor[S.view] = first.path;
  syncStitchOrder();
}


function injectFontFaces() {
  const css = S.fonts.map((f, i) => `@font-face{font-family:"af-${i}";src:url("/fonts/${encodeURIComponent(f.file)}");font-display:swap}`).join('\n');
  const old = $('#font-faces');
  if (old) old.remove();
  document.head.append(h('style', { id: 'font-faces' }, css));
}
const fontFamily = file => { const i = S.fonts.findIndex(f => f.file === file); return i < 0 ? '' : `"af-${i}"`; };
const fontName = file => (S.fonts.find(f => f.file === file) || { name: file }).name;

function applyTheme() {
  const pref = S.settings.theme || 'system';
  const dark = pref === 'dark' || (pref === 'system' && matchMedia('(prefers-color-scheme: dark)').matches);
  const root = document.documentElement;
  root.dataset.theme = dark ? 'dark' : 'light';
  root.dataset.accent = S.settings.accent || 'sun';
  if (S.view === 'develop') drawSoon();
  call('set_appearance', dark, dark ? '#161618' : '#f8f8f6');
}

/** Which regions exist for the current view: pages use the whole width, library views get all three panes. */
function applyLayout() {
  const app = $('#app'), main = $('#main'), work = $('#work');
  const lib = isLibView();
  app.style.setProperty('--panel-w-open', (S.settings.panel_width || 296) + 'px');
  app.classList.toggle('panel-hidden', !lib || !S.settings.panel_open);
  main.classList.toggle('bare', !lib);
  work.classList.toggle('no-inspector', !lib);
  const tab = $('#panel-tab');
  tab.title = `${t('toggle_panel')} (Ctrl+B)`;
  tab.setAttribute('aria-label', t('toggle_panel'));
  tab.setAttribute('aria-expanded', String(!!S.settings.panel_open));
}

function renderAll() {
  tiles.clear();          // cached tiles and controls hold translated text
  D.panel = null;
  S.ui.postPanel = null;
  S.ui.modeSeg = null;    // so the mode switch is rebuilt with current labels
  document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
  applyLayout();
  renderRail();
  renderPanel();
  renderToolbar();
  renderCanvas();
  renderInspector();
}

// Ask before throwing away unsaved Info edits (selection/mode/view changes reload the form).
async function guardInfo() {
  if (S.mode !== 'info' || !S.info || !S.info.dirty || !S.info.dirty.size) return true;
  const ok = await confirmDialog({ title: t('discard_title'), message: t('discard_msg'), confirm: t('discard'), destructive: true });
  if (ok) S.info.dirty.clear();
  return ok;
}

const listSig = view => (S.lists[view] || []).map(i => `${i.path}|${i.mtime}|${(i.exported || []).join(',')}|${i.thumb}|${i.done ? 1 : 0}|${i.flagged ? 1 : 0}|${i.todo ? 1 : 0}`).join('\n');

/** pick: open the first photo if none is selected there. */
async function setView(view, { pick = true } = {}) {
  if (S.view === view) return;
  if (!await guardInfo()) return;
  closeMenus();
  let drawn;
  const switched = navigate(() => {
    S.view = view;
    S.info = null;
    S.details = null;
    S.ui.enterAnim = true;
    S.ui.pageEnter = true;
    if (pick) selectFirstPhoto();
    drawn = listSig(view);
    syncStitchOrder();
    applyLayout();
    renderRail();
    renderPanel();
    renderToolbar();
    renderCanvas();
    renderInspector();
  });
  if (LIB_VIEWS.includes(view)) {
    await loadList(view);
    await switched;   // the list can arrive before the transition has changed the view
    if (S.view === view) renderLineup();
    if (S.view === view && listSig(view) !== drawn) {
      if (pick) selectFirstPhoto();   // the list wasn't there yet on the first visit
      renderPanel(); renderToolbar(); renderCanvas(); renderInspector();
    }
  }
  if (view === 'import') {
    await refreshSd(false);
    await switched;
    if (S.view === 'import') renderCanvas();
    renderRail();
  }
}

async function setMode(mode) {
  if (!isWorkView() || mode === S.mode) { if (S.ui.modeSeg) S.ui.modeSeg.setValue(S.mode); return; }
  if (!await guardInfo()) { if (S.ui.modeSeg) S.ui.modeSeg.setValue(S.mode); return; }
  if (S.ui.modeSeg) S.ui.modeSeg.setValue(mode);
  navigate(() => {
    S.mode = mode;
    renderToolbar();
    renderCanvas();
    renderInspector();
  });
}

async function setSetting(patch, { rerender = true, preview = true } = {}) {
  if (patch.selected_details) S.settings.selected_details = { ...S.settings.selected_details, ...patch.selected_details };
  for (const [k, v] of Object.entries(patch)) if (k !== 'selected_details') S.settings[k] = v;
  if (rerender) renderInspector();
  if (S.view === 'settings') refreshSamples();
  if (preview && S.ui.stage && isWorkView() && S.mode !== 'info') { stageLoading(true); schedulePreview(60); }
  const res = await call('update_settings', patch);
  if (res) S.settings = res;
}

async function showAndSelect(view, outputs) {
  await setView(view, { pick: false });
  await loadList(view);
  const present = new Set(visibleItems(view).map(i => i.path));
  const paths = outputs.filter(p => present.has(p));
  if (paths.length && S.view === view) {
    renderPanel();
    selectPaths(paths);
    revealPath(paths[0]);
  }
}

// ---------------------------------------------------------------------------
// Events from Python
// ---------------------------------------------------------------------------
window.Aperture = {
  onEvent(name, payload) {
    try { handlers[name] && handlers[name](payload || {}); } catch (e) { console.error(name, e); }
  },
};

const pendingFolderReload = new Set();
const flushFolderReload = debounce(() => { const v = [...pendingFolderReload]; pendingFolderReload.clear(); reload(v); }, 150);

const handlers = {
  task(p) {
    if (p.phase === 'progress') {
      S.task = { ...(S.task || {}), kind: p.kind, done: p.done, total: p.total, name: p.name, fraction: p.fraction, photo: p.photo || (S.task || {}).photo };
      if (p.sheet) queueSheet(p.sheet);
      if (p.kind === 'export') { if (S.ui.exportBtn && S.ui.exportBtn.isConnected) updateExportProgress(); else if (isWorkView()) renderToolbar(); }
      if (p.kind === 'publish') { if (S.ui.exportBtn && S.ui.exportBtn.isConnected) updateExportProgress(); else renderToolbar(); }
      if (p.kind === 'import' && S.view === 'import') {
        if (S.ui.importLive && S.ui.importLive.root.isConnected) importProgress(); else renderCanvas();
      }
      return;
    }
    const kind = p.kind, stitched = kind === 'export' && S.ui.stitching;
    S.task = null;
    S.ui.importLive = null;
    if (kind === 'publish') uploadDone(p);
    else if (p.error) {
      finishPrint(false);
      confirmDialog({ title: kind === 'import' ? t('import_failed') : t(stitched ? 'stitch_failed' : 'export_failed'), message: p.error, cancel: null });
    } else if (kind === 'export') {
      const r = p.result || {};
      const n = r.outputs.length;
      for (const path of r.outputs) S.fresh.add(path);
      finishPrint(n > 0).then(() => {
        if (n) toast(stitched ? t('stitched') : tn('exported_n', n), { action: { label: t('view'), fn: () => showAndSelect('exports', r.outputs) } });
        if (r.failures.length) confirmDialog({ title: tn('n_failed', r.failures.length), message: r.failures.slice(0, 8).join('\n'), cancel: null });
      });
      reload(['exports']);
    } else if (kind === 'import') {
      const r = p.result || {};
      if (r.cancelled) toast(tn('import_cancelled', r.nefs), { kind: 'info' });
      else toast(tn('import_done', r.nefs), { action: { label: t('nav_develop'), fn: () => setView('develop') } });
      if (r.failures.length) confirmDialog({ title: tn('n_failed', r.failures.length), message: r.failures.slice(0, 8).join('\n'), cancel: null });
      refreshSd(false).then(() => reload(['develop']));
    }
    if (isLibView()) renderToolbar();
    if (S.view === 'import') renderCanvas();
  },
  folders(p) {
    for (const v of p.changed || []) pendingFolderReload.add(v);
    if ((p.changed || []).includes('develop')) refreshSd(false).then(renderRail);
    flushFolderReload();
  },
  model: modelEvent,
  denoise: calmEvent, update: updateEvent,
  async sd() {
    await refreshSd(true);
    renderRail();
    if (S.view === 'import') renderCanvas();
  },
  async dropped(p) {
    if (!p.added) { toast(t('drop_nothing'), { kind: 'info' }); return; }
    await loadCounts();
    await loadList('dropped');
    S.sel.dropped = new Set(S.lists.dropped.map(i => i.path));
    S.focus.dropped = S.lists.dropped.length ? S.lists.dropped[0].path : null;
    if (S.mode === 'info') S.mode = 'frame';
    S.info = null;
    if (S.view !== 'dropped') await setView('dropped');
    else renderAll();
    syncStitchOrder();
    toast(tn('dropped_added', p.added), { kind: 'info', iconName: 'tray' });
  },
};

// ---------------------------------------------------------------------------
// Keyboard, drag & drop
// ---------------------------------------------------------------------------
function isTyping(el) {
  return el && (el.tagName === 'INPUT' && !['checkbox', 'range', 'radio'].includes(el.type) || el.tagName === 'TEXTAREA' || el.isContentEditable);
}

function bindGlobalEvents() {
  document.addEventListener('keydown', e => {
    if (S.overlays.length) { const top = S.overlays[S.overlays.length - 1]; if (top.onKey) top.onKey(e); return; }
    const typing = isTyping(e.target);
    const ctrl = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();
    if (e.key === 'F5' || (ctrl && key === 'r')) {
      e.preventDefault();
      if (isLibView()) reload([S.view]);
      else if (S.view === 'import') refreshSd(false).then(() => { renderCanvas(); renderRail(); });
      return;
    }
    if (ctrl && ['1', '2', '3'].includes(e.key)) { e.preventDefault(); setMode(MODES[Number(e.key) - 1]); return; }
    if (ctrl && e.shiftKey && key === 'e') { e.preventDefault(); if (S.view === 'develop') exportFlagged(); return; }
    if (ctrl && e.key === 'Enter') { e.preventDefault(); if (S.view === 'exports') uploadPost(); else if (S.view === 'develop') exportDeveloped(); else runExport(); return; }
    if (ctrl && key === 's') { e.preventDefault(); saveInfo(); return; }
    if (ctrl && e.key === ',') { e.preventDefault(); setView('settings'); return; }
    if (ctrl && key === 'b') { e.preventDefault(); if (isLibView()) togglePanel(); return; }
    if (ctrl && (e.key === '=' || e.key === '+' || e.key === '-')) {
      e.preventDefault();
      const size = clamp((S.settings.tile_size || 112) + (e.key === '-' ? -16 : 16), 72, 220);
      setSetting({ tile_size: size }, { rerender: false, preview: false });
      document.documentElement.style.setProperty('--tile', size + 'px');
      renderPanelFoot();
      return;
    }
    if (typing) { if (e.key === 'Escape') e.target.blur(); return; }
    if (!isLibView()) return;
    if (S.view === 'develop' && S.sel.develop.size && developKey(e, key, ctrl)) { e.preventDefault(); return; }
    if (ctrl && key === 'a') { e.preventDefault(); guardInfo().then(ok => ok && selectAll()); return; }
    if (e.key === 'Escape') { guardInfo().then(ok => ok && clearSelection()); return; }
    if (S.view === 'exports') {
      if (ctrl && (key === 'z' || key === 'y')) { e.preventDefault(); undoLineup(key === 'y' || e.shiftKey); return; }
      if (key === 'p' && !ctrl) { e.preventDefault(); togglePicked(selectedNames()); return; }
      if (e.altKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { e.preventDefault(); nudgeInLineup(e.key === 'ArrowLeft' ? -1 : 1); return; }
    }
    // Arrow keys follow the last click: they swipe the post, or browse the library.
    if (S.view === 'exports' && S.ui.exportsFocus === 'post' && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { e.preventDefault(); stepPost(e.key === 'ArrowLeft' ? -1 : 1); return; }
    const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (arrows[e.key]) { e.preventDefault(); const shift = e.shiftKey; guardInfo().then(ok => ok && moveFocus(...arrows[e.key], shift)); return; }
    if (e.key === '[' || e.key === ']') { e.preventDefault(); stepCurrent(e.key === ']' ? 1 : -1); return; }
    if (key === 'c' && !ctrl && S.ui.stage && isWorkView() && S.mode === 'frame') { loadOriginal(); S.ui.stage.root.classList.add('comparing'); return; }
    if (e.key === ' ' || e.key === 'Enter') {
      e.preventDefault();
      const cur = currentItem();
      if (cur) openViewer(S.view, cur.path);
      return;
    }
    if (e.key === 'Delete' && S.sel[S.view].size && S.view !== 'dropped') { e.preventDefault(); deleteItems(S.view, [...S.sel[S.view]]); }
  });
  document.addEventListener('keyup', e => {
    if (e.key.toLowerCase() !== 'c') return;
    if (S.ui.stage) S.ui.stage.root.classList.remove('comparing');
    if (D.root) setBefore(false);
  });
  window.addEventListener('blur', () => { if (S.ui.stage) S.ui.stage.root.classList.remove('comparing'); if (D.root) setBefore(false); });

  $('#panel').addEventListener('pointerdown', () => { S.ui.exportsFocus = 'library'; }, true);
  for (const id of ['#canvas', '#lineup']) $(id).addEventListener('pointerdown', () => { S.ui.exportsFocus = 'post'; }, true);
  document.addEventListener('contextmenu', e => { if (!isTyping(e.target)) e.preventDefault(); });

  const overlay = $('#drop-overlay');
  let depth = 0;
  const hasFiles = e => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
  window.addEventListener('dragenter', e => { if (hasFiles(e)) { depth++; overlay.classList.add('on'); } });
  window.addEventListener('dragleave', e => { if (hasFiles(e)) { depth = Math.max(0, depth - 1); if (!depth) overlay.classList.remove('on'); } });
  window.addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener('drop', () => { depth = 0; overlay.classList.remove('on'); }, true);
}

// Start once every script has loaded and the Python bridge is ready.
if (window.pywebview && window.pywebview.api && window.pywebview.api.bootstrap) boot();
else window.addEventListener('pywebviewready', boot, { once: true });
