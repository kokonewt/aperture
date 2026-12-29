'use strict';
/* Rail (navigation), library panel (photo list), selection and file operations. */

// ---------------------------------------------------------------------------
// Rail - ordered like the workflow: card -> develop -> edited -> staging ("exports" in the code)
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
  if (S.sd && S.sd.connected) importExtra = S.sd.photos ? h('span', { class: 'rail-badge' }, S.sd.photos) : h('span', { class: 'rail-dot' });
  const pill = h('div', { class: 'rail-pill' });
  const items = h('div', { class: 'rail-items' }, pill,
    item('import', 'sd', t('nav_import'), importExtra),
    item('develop', 'sliders', t('nav_develop')),
    h('div', { class: 'rail-sep' }),
    item('edited', 'grid', t('nav_edited')),
    item('exports', 'share', t('nav_exports')),
    c.dropped ? item('dropped', 'tray', t('nav_dropped'), h('span', { class: 'rail-badge' }, c.dropped)) : null,
    h('div', { class: 'rail-spacer' }),
    item('settings', 'gear', t('nav_settings'), U.found ? h('span', { class: 'rail-dot news' }) : null));
  const rail = $('#rail');
  const before = rail.querySelector('.rail-pill:not(.off)'), from = before && new DOMMatrix(getComputedStyle(before).transform).m42;
  rail.replaceChildren(h('div', { class: 'brand-mark', title: 'Aperture' }, icon('aperture')), items);
  // Slide the pill from where it is on screen to the active item. The rail is also redrawn without a new view: then it stays still.
  const active = items.querySelector('.rail-item.active');
  if (!active) { pill.classList.add('off'); return; }
  const y = active.offsetTop;
  pill.style.transition = 'none';
  pill.style.transform = `translateY(${from == null || reducedMotion.matches ? y : from}px)`;
  pill.getBoundingClientRect();
  pill.style.transition = '';
  pill.style.transform = `translateY(${y}px)`;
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
  renderLineup();
  if (!isLibView()) { inner.replaceChildren(); S.ui.panelBody = null; S.ui.grid = null; return; }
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
    ], S.filter, v => { S.filter = v; renderPanelBody(); renderPanelFoot(); if (!S.sel[view].size) renderCanvas(); }, 'small') : null,
    view === 'develop' && items.length ? segmented([
      { value: 'all', label: t('filter_all') },
      { value: 'flagged', icon: 'flag', label: h('span', { class: 'flag-count' }), title: t('filter_flagged') },
      { value: 'todo', label: t('dev_todo'), title: t('dev_todo_tip') },
      { value: 'done', label: t('filter_done_short'), title: t('dev_done_tip') },
    ], S.developFilter, setDevelopFilter, 'small four') : null,
    view === 'develop' && items.length ? h('div', { class: 'flag-bar' }) : null,
    view === 'exports' && items.length ? segmented([
      { value: 'all', label: t('filter_all') },
      { value: 'left', label: t('filter_left'), title: t('filter_left_tip') },
    ], S.exportFilter, v => { S.exportFilter = v; renderPanelBody(); renderPanelFoot(); }, 'small') : null);
  const body = h('div', { class: 'panel-body' });
  let scrollFrame = 0;
  body.addEventListener('scroll', () => { if (!scrollFrame) scrollFrame = requestAnimationFrame(() => { scrollFrame = 0; renderWindow(); }); }, { passive: true });
  panelObserver.disconnect();
  panelObserver.observe(body);
  body.addEventListener('click', onGridClick);
  body.addEventListener('dblclick', onGridDblClick);
  if (view === 'exports') body.addEventListener('pointerdown', e => {
    const tile = tileFromEvent(e);
    if (!tile || e.target.closest('.pick')) return;
    // Dragging a selected photo takes the whole selection, in the order it was clicked.
    beginPhotoDrag(e, () => (S.sel.exports.has(tile._item.path) ? selectedNames() : [tile._item.name]), false);
  });
  body.addEventListener('contextmenu', onGridContext);
  const foot = h('div', { class: 'panel-foot' });
  S.ui.panelBody = body; S.ui.panelFoot = foot;
  inner.replaceChildren(head, body, foot);
  if (view === 'develop') renderListBar();
  renderPanelBody(true);
  renderPanelFoot();
}

function panelSubtitle(view, items) {
  let text = null;
  if (view === 'dropped') text = tn('dropped_subtitle', items.length);
  else if (view === 'edited' && items.length) {
    const todo = items.filter(i => !(i.exported || []).includes(S.settings.ratio)).length;
    text = todo ? tn('n_todo', todo, { ratio: S.settings.ratio }) : t('all_done_short', { ratio: S.settings.ratio });
  }
  return text ? h('div', { class: 'panel-sub' }, text) : null;
}

// ---------------------------------------------------------------------------
// Virtualized grid: only rows within a screen of the viewport exist in the DOM, so resizing,
// zooming, scrolling and view switches cost the same for 40 photos or 4,000.
// ---------------------------------------------------------------------------
const GRID_PAD = 3, GRID_GAP = 6;
// Width changes re-layout the grid on the next frame (doing it inside the callback, or reacting to
// height, would loop: the grid's height toggles the scrollbar).
const panelObserver = new ResizeObserver(entries => {
  const w = Math.round(entries[entries.length - 1].contentRect.width);
  if (w === S.ui.panelBodyW) return;
  S.ui.panelBodyW = w;
  cancelAnimationFrame(S.ui.layoutFrame);
  S.ui.layoutFrame = requestAnimationFrame(layoutGrid);
});

function renderPanelBody(enter = false) {
  const body = S.ui.panelBody;
  if (!body) return;
  const view = S.view;
  const items = visibleItems(view);
  if (!items.length) { S.ui.grid = null; body.replaceChildren(renderPanelEmpty(view)); return; }
  const keep = new Set(items.map(i => `${view}|${i.path}`));
  for (const key of [...tiles.keys()]) if (key.startsWith(view + '|') && !keep.has(key)) tiles.delete(key);
  let g = S.ui.grid;
  if (!g || g.view !== view || !body.contains(g.el)) {
    g = S.ui.grid = { view, el: h('div', { class: 'grid' }), items, first: -1, last: -1, m: null };
    body.replaceChildren(g.el);
  }
  g.items = items;
  // The entrance stagger plays once per view entry, not for rows scrolled into view later.
  if (enter && S.ui.enterAnim) {
    g.el.classList.add('enter');
    clearTimeout(g.enterTimer);
    g.enterTimer = setTimeout(() => g.el.classList.remove('enter'), 800);
  }
  S.ui.enterAnim = false;
  layoutGrid();
}

/** Column count and tile size, matching CSS repeat(auto-fill, minmax(tile, 1fr)). */
function gridMetrics(g) {
  const w = Math.max(0, g.el.clientWidth - GRID_PAD * 2);
  const min = S.ui.tileSize || S.settings.tile_size || 112;
  const cols = Math.max(1, Math.floor((w + GRID_GAP) / (min + GRID_GAP)));
  const size = Math.max(1, (w - GRID_GAP * (cols - 1)) / cols);
  return { cols, size, step: size + GRID_GAP };
}

function layoutGrid() {
  const g = S.ui.grid;
  if (!g || !g.el.isConnected) return;
  g.m = gridMetrics(g);
  const rows = Math.ceil(g.items.length / g.m.cols);
  g.el.style.height = (rows ? GRID_PAD * 2 + rows * g.m.step - GRID_GAP : 0) + 'px';
  g.first = g.last = -1;
  renderWindow();
}

function renderWindow() {
  const g = S.ui.grid, body = S.ui.panelBody;
  if (!g || !g.m || !body) return;
  const { cols, size, step } = g.m, n = g.items.length;
  const top = body.scrollTop - g.el.offsetTop, vh = body.clientHeight || 600;
  const rows = Math.ceil(n / cols);
  const r0 = Math.max(0, Math.floor((top - vh - GRID_PAD) / step));
  const r1 = Math.min(rows - 1, Math.floor((top + vh * 2 - GRID_PAD) / step));
  const first = r0 * cols, last = Math.min(n - 1, (r1 + 1) * cols - 1);
  if (first === g.first && last === g.last) return;
  g.first = first; g.last = last;
  const view = g.view, curPath = (currentItem(view) || {}).path;
  const want = [];
  for (let i = first; i <= last; i++) {
    const item = g.items[i], key = `${view}|${item.path}`;
    let tile = tiles.get(key);
    if (!tile) { tile = makeTile(item, view); tiles.set(key, tile); }
    updateTile(tile, item, view, curPath);
    const pos = `${GRID_PAD + (i % cols) * step}|${GRID_PAD + Math.floor(i / cols) * step}|${size}`;
    if (tile._pos !== pos) {
      tile._pos = pos;
      Object.assign(tile.style, { left: GRID_PAD + (i % cols) * step + 'px', top: GRID_PAD + Math.floor(i / cols) * step + 'px', width: size + 'px', height: size + 'px' });
    }
    if (i < 40) tile.style.setProperty('--i', i); else tile.style.removeProperty('--i');
    want.push(tile);
  }
  // Keep DOM order = list order, moving as few nodes as possible.
  const wanted = new Set(want);
  for (const el of [...g.el.children]) if (!wanted.has(el)) el.remove();
  let ref = g.el.firstChild;
  for (const tile of want) {
    if (tile === ref) { ref = ref.nextSibling; continue; }
    g.el.insertBefore(tile, ref);
  }
}

/** Scroll the list so a photo's tile is visible (it may not exist in the DOM yet). */
function revealPath(path) {
  const g = S.ui.grid, body = S.ui.panelBody;
  if (!g || !g.m || !body) return;
  const idx = g.items.findIndex(i => i.path === path);
  if (idx < 0) return;
  const y = g.el.offsetTop + GRID_PAD + Math.floor(idx / g.m.cols) * g.m.step;
  if (y < body.scrollTop) body.scrollTop = y - GRID_PAD;
  else if (y + g.m.size > body.scrollTop + body.clientHeight) body.scrollTop = y + g.m.size - body.clientHeight + GRID_PAD + 6;
  renderWindow();
}

function renderPanelFoot() {
  const foot = S.ui.panelFoot;
  if (!foot) return;
  const view = S.view, sel = S.sel[view], items = visibleItems(view);
  const zoom = h('input', { class: 'slider', type: 'range', min: 72, max: 220, step: 2, value: S.settings.tile_size || 112, title: t('tile_size') });
  const syncZoom = () => {
    zoom.style.setProperty('--pct', `${(zoom.value - 72) / 1.48}%`);
    document.documentElement.style.setProperty('--tile', zoom.value + 'px');
    if (S.ui.tileSize !== Number(zoom.value)) { S.ui.tileSize = Number(zoom.value); layoutGrid(); }
  };
  zoom.addEventListener('input', syncZoom);
  zoom.addEventListener('change', () => setSetting({ tile_size: Number(zoom.value) }, { rerender: false, preview: false }));
  syncZoom();
  const text = sel.size ? tn('n_selected', sel.size, { total: (view === 'develop' ? items : S.lists[view] || []).length }) : tn('n_photos', items.length);
  const action = sel.size
    ? h('button', { class: 'btn ghost', onClick: () => guardInfo().then(ok => ok && clearSelection()) }, t('deselect'))
    : (items.length ? h('button', { class: 'btn ghost', onClick: () => guardInfo().then(ok => ok && selectAll()), title: 'Ctrl+A' }, t('select_all')) : null);
  fill(foot, h('span', { class: 'sel-text' }, text), action, zoom);
}

function renderPanelEmpty(view) {
  if (view === 'exports' && (S.lists.exports || []).length) {
    return h('div', { class: 'panel-empty' }, icon('checkCircle'), h('div', { class: 't1' }, t('lineup_all_in')), h('div', { class: 't2' }, t('lineup_all_in_body')));
  }
  if (view === 'develop' && S.developFilter === 'flagged' && (S.lists.develop || []).length) {
    return h('div', { class: 'panel-empty' }, icon('flag'), h('div', { class: 't1' }, t('flag_none')), h('div', { class: 't2' }, t('flag_none_body')));
  }
  if (view === 'develop' && S.developFilter === 'todo' && (S.lists.develop || []).length) {
    return h('div', { class: 'panel-empty' }, icon('todo'), h('div', { class: 't1' }, t('todo_none')), h('div', { class: 't2' }, t('todo_none_body')), chooseTodoButton());
  }
  if (view === 'develop' && S.developFilter === 'done' && (S.lists.develop || []).length) {
    return h('div', { class: 'panel-empty' }, icon('checkCircle'), h('div', { class: 't1' }, t('dev_none_done')), h('div', { class: 't2' }, t('dev_none_done_body')));
  }
  const filtered = view === 'edited' && S.filter !== 'all' && (S.lists.edited || []).length;
  if (filtered) {
    return h('div', { class: 'panel-empty' }, icon('checkCircle'),
      h('div', { class: 't1' }, S.filter === 'todo' ? t('empty_todo_title') : t('empty_filtered_title')),
      h('div', { class: 't2' }, S.filter === 'todo' ? t('empty_todo_body', { ratio: S.settings.ratio }) : t('empty_filtered_body')));
  }
  const cfg = {
    edited: ['image', t('empty_edited_title'), t('empty_edited_short')],
    exports: ['share', t('empty_exports_title'), t('empty_exports_body')],
    develop: ['sliders', t('empty_develop_title'), t('empty_develop_body')],
    dropped: ['tray', t('empty_dropped_title'), t('empty_dropped_body')],
  }[view];
  return h('div', { class: 'panel-empty' }, icon(cfg[0]), h('div', { class: 't1' }, cfg[1]), h('div', { class: 't2' }, cfg[2]),
    view === 'develop' ? h('button', { class: 'btn tint', onClick: () => setView('import') }, icon('sd'), t('go_import')) : null,
    view === 'edited' ? h('button', { class: 'btn', onClick: () => call('open_folder', 'edited') }, icon('folder'), t('open_folder')) : null);
}

function makeTile(item, view) {
  const img = h('img', { alt: '', decoding: 'async' });
  const tile = h('div', { class: 'tile', dataset: { path: item.path }, title: item.name },
    img, h('div', { class: 'badges' }), h('div', { class: 'check' }, icon('check')), h('div', { class: 'name' }, item.name));
  img.addEventListener('load', () => { img.classList.add('loaded'); tile.classList.remove('broken'); });
  img.addEventListener('error', () => {
    if (!tile.querySelector('.broken-note')) tile.append(h('div', { class: 'broken-note' }, icon('alert'), t('cannot_read')));
    tile.classList.add('broken');
  });
  if (view === 'exports') { tile._pick = h('button', { class: 'pick' }); tile.append(tile._pick); }
  if (view === 'develop') { tile._flag = h('button', { class: 'flag' }, icon('flag')); tile.append(tile._flag); }
  img.src = item.thumb;
  tile._img = img;
  tile._thumb = item.thumb;
  return tile;
}

/** curPath: the canvas photo's path, worked out once by the caller (it costs a pass over the list). */
function updateTile(tile, item, view, curPath = (currentItem(view) || {}).path) {
  if (tile._thumb !== item.thumb) { tile._thumb = item.thumb; tile._img.classList.remove('loaded'); tile._img.src = item.thumb; }
  tile._item = item;
  const sel = S.sel[view];
  const selected = sel.has(item.path);
  tile.classList.toggle('selected', selected);
  tile.classList.toggle('current', selected && sel.size > 1 && curPath === item.path);
  if (view === 'exports' && S.fresh.delete(item.path)) develop(tile, 2200);   // printed since Staging was last open
  if (tile._pick) {
    const n = lineupNumber(item.name);
    if (tile._pickN !== n) {
      tile._pickN = n;
      tile.classList.toggle('picked', n > 0);
      tile._pick.title = `${t(n ? 'lineup_remove' : 'lineup_add')} (P)`;
      tile._pick.replaceChildren(n ? String(n) : icon('plus'));
    }
  }
  if (tile._flag && tile._flagged !== !!item.flagged) {
    tile._flagged = !!item.flagged;
    tile.classList.toggle('flagged', tile._flagged);
    tile._flag.title = `${t(tile._flagged ? 'unflag' : 'flag')} (P)`;
  }
  // Badges don't depend on the selection: rebuild them only when what they show changes.
  const todo = view === 'develop' && item.todo && S.developFilter !== 'todo';
  const sig = `${(item.exported || []).join(',')}|${S.settings.ratio}|${item.edited}|${item.done}|${todo}|${S.settings.app_language}`;
  if (tile._badgeSig === sig) return;
  tile._badgeSig = sig;
  const badges = [];
  for (const r of item.exported || []) badges.push(h('span', { class: 'badge' + (r === S.settings.ratio ? ' done' : '') }, r));
  if (item.edited) badges.push(h('span', { class: 'badge', title: t('dev_badge_edited') }, icon('sliders')));
  if (todo) badges.push(h('span', { class: 'badge', title: t('dev_badge_todo') }, icon('todo')));
  if (item.done) badges.push(h('span', { class: 'badge done', title: t('dev_badge_done') }, icon('check')));
  tile.children[1].replaceChildren(...badges);
}

function refreshTileStates() {
  const g = S.ui.grid;
  if (!g || g.view !== S.view) return;
  const curPath = (currentItem(g.view) || {}).path;
  for (const tile of g.el.children) if (tile._item) updateTile(tile, tile._item, g.view, curPath);   // detached tiles update when re-attached
}

// ---------------------------------------------------------------------------
// Lists (Develop). Flagged: the photos worth keeping, to export all at once. To Do: the photos to work on next,
// chosen by hand; a photo leaves it when it is exported.
// ---------------------------------------------------------------------------
/** Show some of the photos. Those that drop out of the list are deselected, so an export never includes a photo you can't see. */
function setDevelopFilter(value) {
  S.developFilter = value;
  renderListBar();
  renderPanelBody();
  const sel = S.sel.develop, shown = new Set(visibleItems('develop').map(i => i.path)), gone = [...sel].filter(p => !shown.has(p));
  for (const p of gone) sel.delete(p);
  const kept = sel.size;
  if (!sel.size) selectFirstPhoto();
  if (gone.length || !kept) selectionChanged(); else renderPanelFoot();
}

const flaggedItems = () => (S.lists.develop || []).filter(i => i.flagged);
const allFlagged = paths => { const on = new Set(flaggedItems().map(i => i.path)); return paths.every(p => on.has(p)); };

let marking = Promise.resolve();                 // one change at a time, in order
/** kind: 'flagged' or 'todo'. */
function setMarks(kind, paths, on) {
  const wanted = new Set(paths), items = (S.lists.develop || []).filter(i => wanted.has(i.path) && !!i[kind] !== on);
  if (!items.length) return marking;
  for (const i of items) i[kind] = on;
  marksChanged(kind);
  marking = marking.then(async () => {
    const res = await call('set_marks', kind, items.map(i => i.path), on);
    if (res && !res.error) return;
    for (const i of items) i[kind] = !on;
    marksChanged(kind);
    if (res) toast(t(kind === 'todo' ? 'todo_failed' : 'flag_failed', { msg: res.error }), { kind: 'error' });
  });
  return marking;
}
const setFlags = (paths, on) => setMarks('flagged', paths, on);

function marksChanged(kind) {
  if (S.view !== 'develop') return;
  refreshTileStates();
  renderListBar();
  if (S.developFilter === kind) {
    const before = S.ui.grid ? S.ui.grid.items : [], shown = new Set(visibleItems().map(i => i.path)), sel = S.sel.develop, gone = [...sel].filter(p => !shown.has(p));
    renderPanelBody();
    if (gone.length) {                           // photos that just left this list: go on with the one after them
      const last = Math.max(...gone.map(p => before.findIndex(i => i.path === p))), next = before.slice(last + 1).find(i => shown.has(i.path)) || [...before].reverse().find(i => shown.has(i.path));
      for (const p of gone) sel.delete(p);
      if (next && !sel.size) { sel.add(next.path); S.focus.develop = S.anchor.develop = next.path; }
    }
    if (!before.length) selectFirstPhoto();
    if (gone.length || !before.length || !shown.size) { selectionChanged(); return; }
  }
  renderPanelFoot();
  if (D.root && currentItem()) renderDevCaption();
}

/** The number on the Flagged filter and the buttons that go with Flagged and To Do. */
function renderListBar() {
  const bar = $('.flag-bar', S.ui.panelBody ? S.ui.panelBody.parentElement : document), n = flaggedItems().length;
  if (!bar) return;
  $('.flag-count', bar.parentElement).textContent = n || '';
  bar.classList.toggle('hidden', !['flagged', 'todo'].includes(S.developFilter) || !visibleItems('develop').length);
  if (S.developFilter === 'todo') fill(bar, h('button', { class: 'btn tint', id: 'todo-add', onClick: chooseTodo }, icon('plus'), t('todo_add')), h('button', { class: 'btn', id: 'todo-clear', onClick: () => removeTodo(todoItems().map(i => i.path)) }, t('todo_clear')));
  else fill(bar, h('button', { class: 'btn primary', id: 'export-flagged', disabled: !!S.task, title: `${t('dev_export_tip')} (Ctrl+Shift+E)`, onClick: () => exportFlagged() }, icon('share'), tn('flag_export_n', n)),
    h('button', { class: 'btn ghost icon', title: t('flag_clear'), onClick: clearFlags }, icon('x')));
}

function clearFlags() {
  const paths = flaggedItems().map(i => i.path);
  setFlags(paths, false);
  toast(tn('flag_cleared', paths.length), { kind: 'info', iconName: 'flag', action: { label: t('undo'), fn: () => setFlags(paths, true) } });
}

const todoItems = () => (S.lists.develop || []).filter(i => i.todo);
const allTodo = paths => { const on = new Set(todoItems().map(i => i.path)); return paths.every(p => on.has(p)); };

function addTodo(paths) {
  const on = new Set(todoItems().map(i => i.path)), n = paths.filter(p => !on.has(p)).length;
  setMarks('todo', paths, true);
  toast(tn('todo_added', n), { kind: 'info', iconName: 'todo' });
}

function removeTodo(paths) {
  setMarks('todo', paths, false);
  toast(tn('todo_removed', paths.length), { kind: 'info', iconName: 'todo', action: { label: t('undo'), fn: () => setMarks('todo', paths, true) } });
}

function toggleTodo(paths) { if (allTodo(paths)) removeTodo(paths); else addTodo(paths); }

/** Pick photos for To Do out of all of them. */
function chooseTodo() {
  openPicker({
    title: t('todo_title'), items: S.lists.develop, taken: i => i.todo, takenLabel: t('dev_todo'),
    filters: [
      { value: 'all', label: t('filter_all'), test: () => true, empty: '' },
      { value: 'flagged', icon: 'flag', label: t('pick_flagged'), test: i => i.flagged, empty: t('flag_none') },
      { value: 'new', label: t('pick_new'), title: t('pick_new_tip'), test: i => !i.done, empty: t('dev_all_done') },
    ],
    confirm: n => (n ? tn('todo_add_n', n) : t('todo_add')),
    onDone: paths => setMarks('todo', paths, true),
  });
}

const chooseTodoButton = () => h('button', { class: 'btn primary todo-choose', onClick: chooseTodo }, icon('plus'), t('todo_choose'));

/** Export every flagged photo; those already in Edited only when asked to. */
async function exportFlagged() {
  const all = flaggedItems(), fresh = all.filter(i => !i.done), n = all.length - fresh.length;
  if (!all.length) { toast(t('flag_none') + ' ' + t('flag_none_body'), { kind: 'info', iconName: 'flag' }); return; }
  if (S.task) { toast(t('busy'), { kind: 'info' }); return; }
  let items = all;
  if (n) {
    const answer = await confirmDialog({ title: tn('flag_done_title', n), message: t('flag_done_msg'), confirm: fresh.length ? t('flag_export_new', { n: fresh.length }) : t('flag_export_again'), alt: fresh.length ? t('flag_export_all', { n: all.length }) : null });
    if (!answer) return;
    if (answer !== 'alt' && fresh.length) items = fresh;
  }
  exportDeveloped(items);
}

// ---------------------------------------------------------------------------
// Selection
// ---------------------------------------------------------------------------
const tileFromEvent = e => e.target.closest('.tile');

async function onGridClick(e) {
  const tile = tileFromEvent(e);
  if (tile && e.target.closest('.pick')) { togglePicked([tile._item.name]); return; }
  if (tile && e.target.closest('.flag')) { tile._flag.blur(); setFlags([tile._item.path], !tile._item.flagged); return; }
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
  if (tile && S.view !== 'develop' && !e.target.closest('.pick')) openViewer(S.view, tile.dataset.path);
}

function onGridContext(e) {
  const tile = tileFromEvent(e);
  if (!tile) return;
  e.preventDefault();
  const view = S.view, path = tile.dataset.path;
  if (!S.sel[view].has(path)) selectWithModifiers(path);
  const paths = [...S.sel[view]];
  const items = [
    ...(view === 'develop' ? [
      { label: t(allFlagged(paths) ? 'unflag' : 'flag'), icon: 'flag', action: () => { setFlags(paths, !allFlagged(paths)); } },
      { label: t(allTodo(paths) ? 'todo_remove_sel' : 'todo_add_sel'), icon: 'todo', action: () => toggleTodo(paths) },
      { label: t('dev_copy'), icon: 'copy', disabled: !D.info, action: copyEdits },
      { label: tn('dev_paste_n', paths.length), icon: 'paste', disabled: !D.info || !D.clip, action: () => { pasteEdits(); } },
      'sep',
    ] : [{ label: t('quick_look'), icon: 'eye', action: () => openViewer(view, path) }]),
    { label: t('open_default'), icon: 'external', action: () => call('open_file', path) },
    { label: t('show_in_folder'), icon: 'folder', action: () => call('reveal', path) },
    'sep',
  ];
  if (view === 'exports') {
    const names = selectedNames();
    items.unshift({ label: names.every(lineupNumber) ? t('lineup_remove') : t('lineup_add'), icon: names.every(lineupNumber) ? 'x' : 'plus', action: () => togglePicked(names) }, 'sep');
  }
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
  if (S.view === 'exports') renderLineup();
  renderPanelFoot();
  renderToolbar();
  renderCanvas();
  renderInspector();
}

/** Step the canvas through the selected photos without changing the selection. */
function stepCurrent(delta) {
  if (S.view === 'exports') { stepPost(delta); return; }
  const sel = selectedItems();
  if (sel.length < 2) return;
  const idx = Math.max(0, sel.findIndex(i => i.path === (currentItem() || {}).path));
  S.focus[S.view] = sel[(idx + delta + sel.length) % sel.length].path;
  S.details = null;   // (multi-photo Info edits keep their state: the selection is unchanged)
  refreshTileStates();
  renderToolbar();
  renderCanvas();
  if (S.mode === 'info' || !isWorkView()) renderInspector();
  revealPath(S.focus[S.view]);
}

function moveFocus(dx, dy, extend) {
  const view = S.view, items = visibleItems(view);
  if (!items.length) return;
  const cols = S.settings.panel_open && S.ui.grid && S.ui.grid.m ? S.ui.grid.m.cols : 1;   // no rows to jump while the list is hidden
  let idx = items.findIndex(i => i.path === S.focus[view]);
  idx = idx < 0 ? 0 : clamp(idx + dx + dy * cols, 0, items.length - 1);
  const path = items[idx].path;
  selectWithModifiers(path, { shiftKey: extend });
  revealPath(path);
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
    const n = S.sd.photos || 0;
    toast(n ? tn('sd_connected_new', n) : t('sd_connected'), {
      kind: 'info', iconName: 'sd',
      action: n ? { label: t('nav_import'), fn: () => setView('import') } : null,
    });
    if (n) setTimeout(() => nudgeRail('import'), 60);
  }
}

async function reload(views) {
  const set = new Set(views);
  if (set.has('exports')) { set.add('edited'); set.add('dropped'); }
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
    message: t(view === 'develop' ? 'delete_develop_msg' : 'delete_msg'),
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
  await reload([view]);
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

/** The tab on the edge between the list and the photo; it stays put (at the left edge) while the list is hidden. */
function bindPanelTab() {
  const tab = $('#panel-tab');
  tab.append(icon('chevronLeft'));
  tab.addEventListener('mousedown', e => e.preventDefault());   // keep the keyboard on the photo
  tab.addEventListener('click', () => togglePanel());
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
    let w = startW, frame = 0;
    const move = ev => {
      w = clamp(startW + ev.clientX - startX, 220, 520);
      // pointermove can fire several times a frame; lay out at most once per frame.
      if (!frame) frame = requestAnimationFrame(() => { frame = 0; app.style.setProperty('--panel-w-open', w + 'px'); });
    };
    const up = () => {
      if (frame) { cancelAnimationFrame(frame); frame = 0; app.style.setProperty('--panel-w-open', w + 'px'); }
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
