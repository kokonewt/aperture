'use strict';
/* The line-up (Staging): photos picked for posting, in order. The library panel is what's on offer;
   this strip is what you took. Nothing here moves or deletes files: S.lineup is a list of file names,
   saved by Python, and "Save in Order" makes numbered copies. */

const LINEUP_MAX = 20;            // photos Instagram takes in one carousel
const lineupUndo = [], lineupRedo = [];
const lineupEls = new Map();      // name -> strip element (kept so thumbnails don't reload)
let lineupIndex = { names: null, list: null, map: new Map() };

/** Line-up photos that exist right now, in order (a deleted file is skipped until it returns). */
function lineupItems(names = S.lineup) {
  const byName = new Map((S.lists.exports || []).map(i => [i.name, i]));
  return names.map(n => byName.get(n)).filter(Boolean);
}

/** 1-based place in the line-up, 0 when not picked. */
function lineupNumber(name) {
  if (lineupIndex.names !== S.lineup || lineupIndex.list !== S.lists.exports) {
    lineupIndex = { names: S.lineup, list: S.lists.exports, map: new Map(lineupItems().map((item, i) => [item.name, i + 1])) };
  }
  return lineupIndex.map.get(name) || 0;
}

function setLineup(names, { history = true } = {}) {
  const next = lineupItems(names).map(i => i.name);
  const cur = currentItem('exports'), at = cur ? lineupNumber(cur.name) : 0;
  if (next.join('|') === S.lineup.join('|')) { renderLineup(); return; }
  if (history) { lineupUndo.push(S.lineup); lineupRedo.length = 0; if (lineupUndo.length > 100) lineupUndo.shift(); }
  S.lineup = next;
  // Taking the photo on show out of the post moves on to the one after it.
  if (at && next.length && !next.includes(cur.name) && S.ui.exportsFocus === 'post') {
    const path = lineupItems()[Math.min(at, next.length) - 1].path;
    S.sel.exports = new Set([path]);
    S.focus.exports = S.anchor.exports = path;
    renderInspector();
  }
  call('set_lineup', next);
  renderLineup();
  if (S.exportFilter === 'left') renderPanelBody(); else refreshTileStates();
  renderPanelFoot();
  renderToolbar();
  renderCanvas();
}

function undoLineup(redo = false) {
  const from = redo ? lineupRedo : lineupUndo, to = redo ? lineupUndo : lineupRedo;
  if (!from.length) return;
  to.push(S.lineup);
  setLineup(from.pop(), { history: false });
}

/** Add photos at the end; if every one is already in, take them out instead. */
function togglePicked(names) {
  if (!names.length) return;
  if (names.every(lineupNumber)) setLineup(S.lineup.filter(n => !names.includes(n)));
  else {
    setLineup([...S.lineup, ...names.filter(n => !S.lineup.includes(n))]);
    const track = S.ui.lineupTrack;
    if (track) track.scrollTo({ left: track.scrollWidth, behavior: reducedMotion.matches ? 'auto' : 'smooth' });
  }
}

/** Selected photos in the order they were clicked. */
function selectedNames() {
  const byPath = new Map((S.lists.exports || []).map(i => [i.path, i.name]));
  return [...S.sel.exports].map(p => byPath.get(p)).filter(Boolean);
}

function moveInLineup(name, to) {
  const rest = lineupItems().map(i => i.name).filter(n => n !== name);
  rest.splice(clamp(to, 0, rest.length), 0, name);
  setLineup(rest);
}

/** Alt+arrows: move the photo on the canvas earlier or later. */
function nudgeInLineup(delta) {
  const cur = currentItem(), at = cur ? lineupNumber(cur.name) : 0;
  if (!at) return;
  moveInLineup(cur.name, at - 1 + delta);
  const el = lineupEls.get(cur.name);
  if (el) el.scrollIntoView({ inline: 'nearest', block: 'nearest' });
}

async function saveLineup() {
  const names = lineupItems().map(i => i.name);
  if (!names.length || S.ui.savingLineup) return;
  S.ui.savingLineup = true;
  const res = await call('save_lineup', names);
  S.ui.savingLineup = false;
  if (!res) return;
  if (res.count) toast(tn('lineup_saved', res.count), { action: { label: t('open_folder'), fn: () => call('open_file', res.folder) } });
  if (res.failures.length) confirmDialog({ title: tn('n_failed', res.failures.length), message: res.failures.slice(0, 8).join('\n'), cancel: null });
}

// ---------------------------------------------------------------------------
// The strip
// ---------------------------------------------------------------------------
function renderLineup() {
  const root = $('#lineup'), on = S.view === 'exports' && isLibView();
  $('#work').classList.toggle('has-lineup', on);
  if (!on) { root.replaceChildren(); S.ui.lineupTrack = null; lineupEls.clear(); return; }
  let track = S.ui.lineupTrack;
  if (!track || !root.contains(track)) {
    track = S.ui.lineupTrack = h('div', { class: 'lineup-track' });
    track.addEventListener('wheel', e => { if (!e.deltaX) { track.scrollLeft += e.deltaY; e.preventDefault(); } }, { passive: false });
    root.replaceChildren(h('div', { class: 'lineup-head' }), track);
  }
  if (S.meta.exports) { paintLineup(lineupItems()); fillCaption(); }
}

function paintLineup(items, held = null) {
  const track = S.ui.lineupTrack;
  if (!track) return;
  const curPath = (currentItem('exports') || {}).path;
  const before = new Map();
  for (const [name, el] of lineupEls) if (el.isConnected) before.set(name, el.offsetLeft);
  const wanted = new Set(items.map(i => i.name));
  for (const [name, el] of [...lineupEls]) if (!wanted.has(name)) { el.remove(); lineupEls.delete(name); }
  items.forEach((item, i) => {
    let el = lineupEls.get(item.name);
    if (!el || el._thumb !== item.thumb) {
      if (el) el.remove();
      el = makeLineupItem(item);
      lineupEls.set(item.name, el);
    }
    el._item = item;
    el.querySelector('.n').textContent = i + 1;
    el.classList.toggle('current', item.path === curPath);
    el.classList.toggle('held', !!held && held.includes(item.name));
    if (track.children[i] !== el) track.insertBefore(el, track.children[i] || null);
  });
  const empty = track.querySelector('.lineup-empty');
  if (items.length) { if (empty) empty.remove(); }
  else if (!empty) track.append(h('div', { class: 'lineup-empty' }, icon('plus'), h('span', null, t('lineup_empty'))));
  // Neighbours slide to their new places.
  if (!reducedMotion.matches) {
    for (const [name, el] of lineupEls) {
      const dx = before.has(name) ? before.get(name) - el.offsetLeft : 0;
      if (dx) el.animate([{ transform: `translateX(${dx}px)` }, { transform: 'none' }], { duration: 200, easing: 'cubic-bezier(.22, 1, .36, 1)' });
    }
  }
  renderLineupHead(items.length);
}

function renderLineupHead(count = lineupItems().length) {
  const head = $('#lineup .lineup-head');
  if (!head) return;
  const ratios = [...lineupEls.values()].map(el => el._img.naturalWidth / el._img.naturalHeight).filter(Number.isFinite);
  const mixed = ratios.length > 1 && Math.max(...ratios) / Math.min(...ratios) > 1.02;
  const note = count > LINEUP_MAX ? t('lineup_too_many', { max: LINEUP_MAX }) : mixed ? t('lineup_mixed') : '';
  const txt = key => h('span', { class: 'txt' }, t(key));      // left out when the strip is narrow
  fill(head,
    h('span', { class: 'lineup-title' }, t('lineup'), count ? h('span', { class: 'count' }, count) : null),
    h('span', { class: 'lineup-note', title: note }, note),
    count ? h('button', { class: 'btn ghost', title: t('lineup_preview_tip'), onClick: () => { const all = lineupItems(); openViewer('exports', all[0].path, all); } }, icon('eye'), txt('preview')) : null,
    h('button', { class: 'btn ghost', disabled: !lineupUndo.length, title: `${t('undo')} (Ctrl+Z)`, onClick: () => undoLineup() }, icon('undo'), txt('undo')),
    count ? h('button', { class: 'btn ghost', title: t('lineup_clear'), onClick: () => setLineup([]) }, icon('x'), txt('lineup_clear')) : null,
    count ? h('button', { class: 'btn ghost', id: 'save-lineup', title: t('lineup_save_tip'), onClick: saveLineup }, icon('download'), txt('lineup_save')) : null);
}

function makeLineupItem(item) {
  const img = h('img', { alt: '', draggable: false });
  img.addEventListener('load', () => renderLineupHead());
  img.src = item.thumb;
  const remove = h('button', { class: 'rm', title: t('lineup_remove') }, icon('x'));
  const el = h('div', { class: 'lineup-item', title: item.name }, img, h('span', { class: 'n' }), remove);
  el._img = img;
  el._thumb = item.thumb;
  const drop = () => setLineup(S.lineup.filter(n => n !== item.name));
  remove.addEventListener('pointerdown', e => e.stopPropagation());
  remove.addEventListener('dblclick', e => e.stopPropagation());
  remove.addEventListener('click', e => { e.stopPropagation(); drop(); });
  el.addEventListener('click', () => { selectPaths([el._item.path]); revealPath(el._item.path); });
  el.addEventListener('dblclick', () => openViewer('exports', el._item.path, lineupItems()));
  el.addEventListener('pointerdown', e => beginPhotoDrag(e, () => [item.name], true));
  el.addEventListener('contextmenu', e => {
    e.preventDefault();
    showMenu({ x: e.clientX, y: e.clientY }, [
      { label: t('quick_look'), icon: 'eye', action: () => openViewer('exports', el._item.path, lineupItems()) },
      { label: t('lineup_first'), icon: 'chevronLeft', action: () => moveInLineup(item.name, 0) },
      { label: t('lineup_last'), icon: 'chevronRight', action: () => moveInLineup(item.name, S.lineup.length) },
      'sep',
      { label: t('lineup_remove'), icon: 'x', action: drop },
    ]);
  });
  return el;
}

// ---------------------------------------------------------------------------
// Dragging: from the library into the strip, within it, or out of it. The strip shows the result live.
// ---------------------------------------------------------------------------
function beginPhotoDrag(down, getNames, fromStrip) {
  if (down.button !== 0 || !S.ui.lineupTrack) return;
  const start = { x: down.clientX, y: down.clientY };
  let drag = null, x = start.x, y = start.y, frame = 0;

  const lift = () => {
    const names = getNames(), items = lineupItems(names);
    if (!items.length) { stop(); return; }
    const ghost = h('div', { class: 'photo-ghost' }, h('img', { src: items[0].thumb, alt: '' }), items.length > 1 ? h('span', { class: 'n' }, items.length) : null);
    $('#overlay-root').append(ghost);
    const original = lineupItems().map(i => i.name);
    drag = { names: items.map(i => i.name), ghost, original, order: original, inside: fromStrip, entry: { onKey: e => { if (e.key === 'Escape') { e.preventDefault(); finish(false); } } } };
    drag.rest = original.filter(n => !drag.names.includes(n));
    pushOverlay(drag.entry);
    document.body.classList.add('dragging-photo');
    frame = requestAnimationFrame(tick);
  };

  // Once per frame: follow the pointer, scroll at the strip's edges, preview the order.
  const tick = () => {
    const track = S.ui.lineupTrack;
    if (!drag || !track) { finish(false); return; }
    drag.ghost.style.transform = `translate(${x}px, ${y}px)`;
    const strip = $('#lineup').getBoundingClientRect(), r = track.getBoundingClientRect();
    drag.inside = x >= strip.left && x <= strip.right && y >= strip.top - 24 && y <= strip.bottom + 24;
    drag.ghost.classList.toggle('leaving', fromStrip && !drag.inside);
    $('#lineup').classList.toggle('over', drag.inside);
    let order = fromStrip ? drag.rest : drag.original;
    if (drag.inside) {
      if (x < r.left + 48) track.scrollLeft -= 10; else if (x > r.right - 48) track.scrollLeft += 10;
      const at = x - r.left + track.scrollLeft;
      const index = drag.rest.filter(n => { const el = lineupEls.get(n); return el && el.offsetLeft + el.offsetWidth / 2 < at; }).length;
      order = [...drag.rest.slice(0, index), ...drag.names, ...drag.rest.slice(index)];
    }
    if (order.join('|') !== drag.order.join('|') || !drag.painted) { drag.order = order; drag.painted = true; paintLineup(lineupItems(order), drag.names); }
    frame = requestAnimationFrame(tick);
  };

  const stop = () => {
    cancelAnimationFrame(frame);
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', up);
    window.removeEventListener('pointercancel', cancel);
  };
  const finish = commit => {
    stop();
    if (!drag) return;
    const { ghost, order, entry } = drag;
    drag = null;
    ghost.remove();
    popOverlay(entry);
    document.body.classList.remove('dragging-photo');
    $('#lineup').classList.remove('over');
    // The click that ends a drag must not select anything.
    const swallow = e => { e.stopPropagation(); e.preventDefault(); };
    window.addEventListener('click', swallow, true);
    setTimeout(() => window.removeEventListener('click', swallow, true), 0);
    if (commit) setLineup(order); else renderLineup();
  };
  const move = e => {
    x = e.clientX; y = e.clientY;
    if (!drag && Math.hypot(x - start.x, y - start.y) > 6) lift();
  };
  const up = e => {
    x = e.clientX; y = e.clientY;
    if (drag) { cancelAnimationFrame(frame); tick(); }   // the drop counts where it happened, not a frame ago
    finish(true);
  };
  const cancel = () => finish(false);
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', up);
  window.addEventListener('pointercancel', cancel);
}
