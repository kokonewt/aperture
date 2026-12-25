'use strict';
/* Rail (navigation), library panel (photo list), selection and file operations. */

// ---------------------------------------------------------------------------
// Rail - ordered like the workflow: card -> captures -> (Lightroom) -> edited -> exports
// ---------------------------------------------------------------------------
function renderRail() {
  const c = S.counts;
  const item = (view, iconName, label, extra) => {
    const el = h('div', {
      class: 'rail-item' + (S.view === view ? ' active' : ''), dataset: { view }, title: label,
      onClick: () => setView(view),
    }, icon(iconName), h('span', { class: 'label' }, label), extra);
    return el;
  };
  let importExtra = null;
  if (S.sd && S.sd.connected) importExtra = S.sd.jpgs ? h('span', { class: 'rail-badge' }, S.sd.jpgs) : h('span', { class: 'rail-dot' });
  const pill = h('div', { class: 'rail-pill' });
  const items = h('div', { class: 'rail-items' }, pill,
    item('import', 'sd', t('nav_import'), importExtra),
    item('captures', 'camera', t('nav_captures')),
    h('div', { class: 'rail-sep' }),
    item('edited', 'grid', t('nav_edited')),
    item('exports', 'share', t('nav_exports')),
    c.dropped ? item('dropped', 'tray', t('nav_dropped'), h('span', { class: 'rail-badge' }, c.dropped)) : null,
    h('div', { class: 'rail-spacer' }),
    item('settings', 'gear', t('nav_settings')));
  const rail = $('#rail');
  const prevY = S.ui.railPillY;
  rail.replaceChildren(h('div', { class: 'brand-mark', title: 'Aperture' }, icon('aperture')), items);
  // Slide the pill from where it was to the active item.
  const active = items.querySelector('.rail-item.active');
  if (!active) { pill.classList.add('off'); return; }
  const y = active.offsetTop;
  if (prevY != null && prevY !== y && !reducedMotion.matches) {
    pill.style.transition = 'none';
    pill.style.transform = `translateY(${prevY}px)`;
    pill.getBoundingClientRect();
    pill.style.transition = '';
  }
  pill.style.transform = `translateY(${y}px)`;
  S.ui.railPillY = y;
}

function nudgeRail(view) {
  const el = $(`#rail .rail-item[data-view="${view}"]`);
  if (!el) return;
  el.classList.remove('nudge');
  el.getBoundingClientRect();
  el.classList.add('nudge');
  setTimeout(() => el.classList.remove('nudge'), 2000);
}

// ---------------------------------------------------------------------------
// Library panel
// ---------------------------------------------------------------------------
const tiles = new Map();   // `${view}|${path}` -> tile element (kept so thumbnails don't reload)

function renderPanel() {
  const inner = $('#panel-vt');
  if (!isLibView()) { inner.replaceChildren(); S.ui.panelBody = null; return; }
  const view = S.view, items = S.lists[view] || [];
  const tools = [];
  if (view === 'dropped') tools.push(h('button', { class: 'btn ghost', onClick: clearDropped, title: t('clear_list') }, t('clear_list')));
  else {
    tools.push(h('button', { class: 'btn ghost icon', title: t('refresh_tip'), onClick: () => reload([view]) }, icon('refresh')));
    tools.push(h('button', { class: 'btn ghost icon', title: t('open_folder'), onClick: () => call('open_folder', view) }, icon('folder')));
  }
  const head = h('div', { class: 'panel-head' },
    h('div', { class: 'panel-title-row' },
      h('div', { class: 'panel-title' }, t('nav_' + view), items.length ? h('span', { class: 'count' }, items.length) : null),
      tools),
    panelSubtitle(view, items),
    view === 'edited' && items.length ? segmented([
      { value: 'all', label: t('filter_all') },
      { value: 'todo', label: t('filter_todo'), title: t('filter_todo_tip', { ratio: S.settings.ratio }) },
      { value: 'done', label: t('filter_done') },
    ], S.filter, v => { S.filter = v; renderPanelBody(); renderPanelFoot(); if (!S.sel[view].size) renderCanvas(); }, 'small') : null);
  const body = h('div', { class: 'panel-body' });
  body.addEventListener('click', onGridClick);
  body.addEventListener('dblclick', onGridDblClick);
  body.addEventListener('contextmenu', onGridContext);
  const foot = h('div', { class: 'panel-foot' });
  S.ui.panelBody = body; S.ui.panelFoot = foot;
  inner.replaceChildren(head, body, foot);
  renderPanelBody(true);
  renderPanelFoot();
}

function panelSubtitle(view, items) {
  let text = null;
  if (view === 'captures' && items.length) text = t('n_with_raw', { n: items.filter(i => i.has_raw).length });
  else if (view === 'dropped') text = tn('dropped_subtitle', items.length);
  else if (view === 'edited' && items.length) {
    const todo = items.filter(i => !(i.exported || []).includes(S.settings.ratio)).length;
    text = todo ? tn('n_todo', todo, { ratio: S.settings.ratio }) : t('all_done_short', { ratio: S.settings.ratio });
  }
  return text ? h('div', { class: 'panel-sub' }, text) : null;
}

function renderPanelBody(enter = false) {
  const body = S.ui.panelBody;
  if (!body) return;
  const view = S.view;
  const items = visibleItems(view);
  if (!items.length) { body.replaceChildren(renderPanelEmpty(view)); return; }
  const grid = h('div', { class: 'grid' + (enter && S.ui.enterAnim ? ' enter' : '') });
  const keep = new Set();
  items.forEach((item, i) => {
    const key = `${view}|${item.path}`;
    keep.add(key);
    let tile = tiles.get(key);
    if (!tile) { tile = makeTile(item); tiles.set(key, tile); }
    updateTile(tile, item, view);
    if (i < 40) tile.style.setProperty('--i', i); else tile.style.removeProperty('--i');
    grid.append(tile);
  });
  for (const key of [...tiles.keys()]) if (key.startsWith(view + '|') && !keep.has(key)) tiles.delete(key);
  body.replaceChildren(grid);
  S.ui.enterAnim = false;
}

function renderPanelFoot() {
  const foot = S.ui.panelFoot;
  if (!foot) return;
  const view = S.view, sel = S.sel[view], items = visibleItems(view);
  const zoom = h('input', { class: 'slider', type: 'range', min: 72, max: 220, step: 2, value: S.settings.tile_size || 112, title: t('tile_size') });
  const syncZoom = () => {
    zoom.style.setProperty('--pct', `${(zoom.value - 72) / 1.48}%`);
    document.documentElement.style.setProperty('--tile', zoom.value + 'px');
  };
  zoom.addEventListener('input', syncZoom);
  zoom.addEventListener('change', () => setSetting({ tile_size: Number(zoom.value) }, { rerender: false, preview: false }));
  syncZoom();
  const text = sel.size ? tn('n_selected', sel.size, { total: (S.lists[view] || []).length }) : tn('n_photos', items.length);
  const action = sel.size
    ? h('button', { class: 'btn ghost', onClick: () => guardInfo().then(ok => ok && clearSelection()) }, t('deselect'))
    : (items.length ? h('button', { class: 'btn ghost', onClick: () => guardInfo().then(ok => ok && selectAll()), title: 'Ctrl+A' }, t('select_all')) : null);
  fill(foot, h('span', { class: 'sel-text' }, text), action, zoom);
}

function renderPanelEmpty(view) {
  const filtered = view === 'edited' && S.filter !== 'all' && (S.lists.edited || []).length;
  if (filtered) {
    return h('div', { class: 'panel-empty' }, icon('checkCircle'),
      h('div', { class: 't1' }, S.filter === 'todo' ? t('empty_todo_title') : t('empty_filtered_title')),
      h('div', { class: 't2' }, S.filter === 'todo' ? t('empty_todo_body', { ratio: S.settings.ratio }) : t('empty_filtered_body')));
  }
  const cfg = {
    edited: ['image', t('empty_edited_title'), t('empty_edited_short')],
    exports: ['share', t('empty_exports_title'), t('empty_exports_body')],
    captures: ['camera', t('empty_captures_title'), t('empty_captures_body')],
    dropped: ['tray', t('empty_dropped_title'), t('empty_dropped_body')],
  }[view];
  return h('div', { class: 'panel-empty' }, icon(cfg[0]), h('div', { class: 't1' }, cfg[1]), h('div', { class: 't2' }, cfg[2]),
    view === 'captures' ? h('button', { class: 'btn tint', onClick: () => setView('import') }, icon('sd'), t('go_import')) : null,
    view === 'edited' ? h('button', { class: 'btn', onClick: () => call('open_folder', 'edited') }, icon('folder'), t('open_folder')) : null);
}

function makeTile(item) {
  const img = h('img', { alt: '', decoding: 'async', loading: 'lazy' });
  const tile = h('div', { class: 'tile', dataset: { path: item.path }, title: item.name },
    img, h('div', { class: 'badges' }), h('div', { class: 'check' }, icon('check')), h('div', { class: 'name' }, item.name),
    h('div', { class: 'broken-note' }, icon('alert'), t('cannot_read')));
  img.addEventListener('load', () => { img.classList.add('loaded'); tile.classList.remove('broken'); });
  img.addEventListener('error', () => tile.classList.add('broken'));
  img.src = item.thumb;
  tile._img = img;
  tile._thumb = item.thumb;
  return tile;
}

function updateTile(tile, item, view) {
  if (tile._thumb !== item.thumb) { tile._thumb = item.thumb; tile._img.classList.remove('loaded'); tile._img.src = item.thumb; }
  tile._item = item;
  const sel = S.sel[view];
  const selected = sel.has(item.path);
  tile.classList.toggle('selected', selected);
  tile.classList.toggle('current', selected && sel.size > 1 && (currentItem(view) || {}).path === item.path);
  const badges = [];
  for (const r of item.exported || []) badges.push(h('span', { class: 'badge' + (r === S.settings.ratio ? ' done' : '') }, r));
  if (view === 'captures') badges.push(h('span', { class: 'badge' + (item.has_raw ? '' : ' warn') }, item.has_raw ? 'RAW' : t('jpg_only')));
  tile.children[1].replaceChildren(...badges);
}

function refreshTileStates() {
  const view = S.view;
  for (const item of visibleItems(view)) {
    const tile = tiles.get(`${view}|${item.path}`);
    if (tile) updateTile(tile, item, view);
  }
}

// ---------------------------------------------------------------------------
// Selection
// ---------------------------------------------------------------------------
const tileFromEvent = e => e.target.closest('.tile');

async function onGridClick(e) {
  const tile = tileFromEvent(e);
  const mods = { shiftKey: e.shiftKey, ctrlKey: e.ctrlKey, metaKey: e.metaKey };
  if (!tile && (e.ctrlKey || e.shiftKey)) return;
  if (!tile && !e.target.closest('.grid')) return;   // clicks on the empty state
  if (!await guardInfo()) return;
  if (!tile) clearSelection();
  else selectWithModifiers(tile.dataset.path, mods);
}

function selectWithModifiers(path, e = {}) {
  const view = S.view, sel = S.sel[view], items = visibleItems(view);
  if (e.shiftKey && S.anchor[view]) {
    const a = items.findIndex(i => i.path === S.anchor[view]), b = items.findIndex(i => i.path === path);
    if (!e.ctrlKey) sel.clear();
    if (a >= 0 && b >= 0) for (let i = Math.min(a, b); i <= Math.max(a, b); i++) sel.add(items[i].path);
  } else if (e.ctrlKey || e.metaKey) {
    if (sel.has(path)) sel.delete(path); else sel.add(path);
    S.anchor[view] = path;
  } else {
    sel.clear();
    sel.add(path);
    S.anchor[view] = path;
  }
  S.focus[view] = path;
  selectionChanged();
}

function onGridDblClick(e) {
  const tile = tileFromEvent(e);
  if (tile) openViewer(S.view, tile.dataset.path);
}

function onGridContext(e) {
  const tile = tileFromEvent(e);
  if (!tile) return;
  e.preventDefault();
  const view = S.view, path = tile.dataset.path;
  if (!S.sel[view].has(path)) selectWithModifiers(path);
  const paths = [...S.sel[view]];
  const items = [
    { label: t('quick_look'), icon: 'eye', action: () => openViewer(view, path) },
    { label: t('open_default'), icon: 'external', action: () => call('open_file', path) },
    { label: t('show_in_folder'), icon: 'folder', action: () => call('reveal', path) },
    'sep',
  ];
  if (view === 'dropped') items.push({ label: tn('remove_from_list', paths.length), icon: 'x', action: () => removeDropped(paths) });
  else items.push({ label: tn('move_n_to_bin', paths.length), icon: 'trash', destructive: true, action: () => deleteItems(view, paths) });
  showMenu({ x: e.clientX, y: e.clientY }, items);
}

function clearSelection() {
  const sel = S.sel[S.view];
  if (!sel || !sel.size) return;
  sel.clear();
  S.anchor[S.view] = null;
  selectionChanged();
}

function selectAll() {
  if (!isLibView()) return;
  for (const i of visibleItems()) S.sel[S.view].add(i.path);
  if (!S.focus[S.view] || !S.sel[S.view].has(S.focus[S.view])) S.focus[S.view] = [...S.sel[S.view]][0] || null;
  selectionChanged();
}

function selectPaths(paths) {
  const sel = S.sel[S.view];
  sel.clear();
  for (const p of paths) sel.add(p);
  S.focus[S.view] = paths[0] || null;
  S.anchor[S.view] = paths[0] || null;
  selectionChanged();
}

function selectionChanged() {
  syncStitchOrder();
  S.info = S.info && S.info.key === selectedItems().map(i => i.path).join('|') ? S.info : null;
  S.details = null;
  refreshTileStates();
  renderPanelFoot();
  renderToolbar();
  renderCanvas();
  renderInspector();
}

/** Step the canvas through the selected photos without changing the selection. */
function stepCurrent(delta) {
  const sel = selectedItems();
  if (sel.length < 2) return;
  const idx = Math.max(0, sel.findIndex(i => i.path === (currentItem() || {}).path));
  S.focus[S.view] = sel[(idx + delta + sel.length) % sel.length].path;
  S.details = null;   // (multi-photo Info edits keep their state: the selection is unchanged)
  refreshTileStates();
  renderToolbar();
  renderCanvas();
  if (S.mode === 'info' || !isWorkView()) renderInspector();
  const tile = tiles.get(`${S.view}|${S.focus[S.view]}`);
  if (tile) tile.scrollIntoView({ block: 'nearest' });
}

function moveFocus(dx, dy, extend) {
  const view = S.view, items = visibleItems(view);
  if (!items.length) return;
  const grid = S.ui.panelBody && S.ui.panelBody.querySelector('.grid');
  let cols = 1;
  if (grid && grid.children.length > 1) {
    const top = grid.children[0].offsetTop;
    while (cols < grid.children.length && grid.children[cols].offsetTop === top) cols++;
  }
  let idx = items.findIndex(i => i.path === S.focus[view]);
  idx = idx < 0 ? 0 : clamp(idx + dx + dy * cols, 0, items.length - 1);
  const path = items[idx].path;
  selectWithModifiers(path, { shiftKey: extend });
  const tile = tiles.get(`${view}|${path}`);
  if (tile) tile.scrollIntoView({ block: 'nearest' });
}

// ---------------------------------------------------------------------------
// Data loading
// ---------------------------------------------------------------------------
async function loadCounts() { S.counts = (await call('counts')) || {}; }

async function loadList(view) {
  if (!LIB_VIEWS.includes(view)) return;
  const res = await call('list_view', view);
  if (!res) return;
  S.lists[view] = res.items;
  S.meta[view] = res;
  const present = new Set(res.items.map(i => i.path));
  for (const p of [...S.sel[view]]) if (!present.has(p)) S.sel[view].delete(p);
  if (S.focus[view] && !present.has(S.focus[view])) S.focus[view] = null;
  if (S.anchor[view] && !present.has(S.anchor[view])) S.anchor[view] = null;
  if (view === S.view) syncStitchOrder();
}

async function refreshSd(announce) {
  const before = S.sd;
  S.sd = await call('sd_status');
  if (announce && S.sd && S.sd.connected && !(before && before.connected)) {
    const n = S.sd.jpgs || 0;
    toast(n ? tn('sd_connected_new', n) : t('sd_connected'), {
      kind: 'info', iconName: 'sd',
      action: n ? { label: t('nav_import'), fn: () => setView('import') } : null,
    });
    if (n) setTimeout(() => nudgeRail('import'), 60);
  }
}

async function refreshRaws() { S.raws = await call('raw_cleanup_status'); }

async function reload(views) {
  const set = new Set(views);
  if (set.has('exports')) { set.add('edited'); set.add('dropped'); }
  if (set.has('raws')) { set.delete('raws'); set.add('captures'); await refreshRaws(); }
  const selBefore = [...(S.sel[S.view] || [])].join('|');
  await Promise.all([...set].filter(v => LIB_VIEWS.includes(v)).map(loadList));
  await loadCounts();
  renderRail();
  if (S.view === 'import') { renderCanvas(); return; }
  if (!set.has(S.view)) return;
  const selNow = [...(S.sel[S.view] || [])].join('|');
  renderPanel();
  renderToolbar();
  if (selNow !== selBefore || !selNow) { renderCanvas(); renderInspector(); }
}

async function deleteItems(view, paths) {
  if (!paths.length) return false;
  const n = paths.length;
  const ok = await confirmDialog({
    title: tn('delete_title', n),
    message: view === 'captures' ? t('delete_captures_msg') : t('delete_msg'),
    confirm: t('move_to_bin'), destructive: true,
  });
  if (!ok) return false;
  let res = await call('delete_photos', view, paths, false);
  if (res && !res.ok && !(res.failures || []).length) {
    const permanent = await confirmDialog({ title: t('bin_failed_title'), message: t('bin_failed_msg'), confirm: t('delete_permanently'), destructive: true });
    if (!permanent) return false;
    res = await call('delete_photos', view, paths, true);
  }
  if (!res) return false;
  if ((res.failures || []).length) await confirmDialog({ title: t('some_failed'), message: res.failures.slice(0, 8).join('\n'), cancel: null });
  toast(tn('moved_n_to_bin', res.removed), { iconName: 'trash' });
  // Keep culling flowing: move to the photo after the deleted one.
  const items = visibleItems(view);
  const lastIdx = Math.max(...paths.map(p => items.findIndex(i => i.path === p)));
  const next = items.slice(lastIdx + 1).find(i => !paths.includes(i.path)) || [...items].reverse().find(i => !paths.includes(i.path));
  for (const p of paths) S.sel[view].delete(p);
  if (next && view === S.view && !S.sel[view].size) { S.sel[view].add(next.path); S.focus[view] = next.path; S.anchor[view] = next.path; }
  await reload([view, view === 'captures' ? 'raws' : view]);
  if (view === S.view) { syncStitchOrder(); renderCanvas(); renderInspector(); renderToolbar(); }
  return true;
}

async function clearDropped() {
  await call('clear_dropped');
  S.lists.dropped = []; S.sel.dropped.clear();
  await loadCounts();
  setView('edited');
}

async function removeDropped(paths) {
  await call('remove_dropped', paths);
  for (const p of paths) S.sel.dropped.delete(p);
  await reload(['dropped']);
  if (!S.lists.dropped.length) clearDropped();
}

// ---------------------------------------------------------------------------
// Panel visibility and width
// ---------------------------------------------------------------------------
function togglePanel(force) {
  const open = typeof force === 'boolean' ? force : !S.settings.panel_open;
  setSetting({ panel_open: open }, { rerender: false, preview: false });
  applyLayout();
  renderToolbar();
}

function bindPanelResizer() {
  const handle = $('#panel-resizer');
  const app = $('#app');
  handle.addEventListener('pointerdown', e => {
    if (!S.settings.panel_open) return;
    e.preventDefault();
    handle.setPointerCapture(e.pointerId);
    app.classList.add('resizing');
    const startX = e.clientX, startW = S.settings.panel_width || 296;
    let w = startW;
    const move = ev => {
      w = clamp(startW + ev.clientX - startX, 220, 520);
      app.style.setProperty('--panel-w-open', w + 'px');
    };
    const up = () => {
      handle.removeEventListener('pointermove', move);
      handle.removeEventListener('pointerup', up);
      app.classList.remove('resizing');
      if (w !== startW) setSetting({ panel_width: Math.round(w) }, { rerender: false, preview: false });
      fitStage(true);
    };
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', up);
  });
  handle.addEventListener('dblclick', () => { app.style.setProperty('--panel-w-open', '296px'); setSetting({ panel_width: 296 }, { rerender: false, preview: false }); });
}
