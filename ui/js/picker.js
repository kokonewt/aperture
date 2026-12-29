/* The gallery window: choose photos out of a long list, grouped by day. */

const PICK_HEAD = 44, PICK_GAP = 8, PICK_SPACE = 14;

/**
 * items: photos, in any order. taken(item): already chosen earlier, shown but not selectable; takenLabel says so.
 * filters: [{ value, label, icon, title, test(item), empty }]. confirm(n): the button's label. onDone(paths, in list order).
 */
function openPicker({ title, items, taken, takenLabel, filters, confirm, onDone }) {
  const picked = new Set(), cells = new Map(), heads = new Map();
  const dayName = new Intl.DateTimeFormat(S.settings.app_language === 'JP' ? 'ja' : 'en', { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric' });
  const free = item => !taken(item);
  const newest = [...items].sort((a, b) => b.mtime - a.mtime);   // by time, not by number: a day must not come up twice
  let shown = [], days = [], m = null, anchor = null, frame = 0, width = 0, hold = null, size = S.ui.pickerTile || 150;

  // ---- window
  const grid = h('div', { class: 'picker-grid' }), body = h('div', { class: 'picker-body', tabIndex: -1 }, grid);
  const okLabel = h('span'), ok = h('button', { class: 'btn primary', id: 'picker-ok', onClick: () => finish() }, icon('plus'), okLabel);
  const count = h('span', { class: 'sel-text' }), none = h('button', { class: 'btn ghost', onClick: () => { picked.clear(); refresh(); } }, t('deselect'));
  const zoom = h('input', { class: 'slider', type: 'range', min: 100, max: 320, step: 2, value: size, title: t('tile_size') });
  const syncZoom = () => { zoom.style.setProperty('--pct', `${(zoom.value - 100) / 2.2}%`); };
  zoom.addEventListener('input', () => { hold = hold || atTop(); size = S.ui.pickerTile = Number(zoom.value); syncZoom(); layout(); });
  zoom.addEventListener('change', () => { hold = null; });
  syncZoom();
  const scrim = h('div', { class: 'scrim' });
  const sheet = h('div', { class: 'sheet picker', role: 'dialog', 'aria-label': title },
    h('div', { class: 'sheet-bar' },
      h('div', null, h('button', { class: 'btn ghost', onClick: () => close() }, t('cancel'))),
      h('div', { class: 'title' }, title),
      h('div', { class: 'right' }, ok)),
    h('div', { class: 'picker-tools' }, segmented(filters, filters[0].value, v => { show(filters.find(f => f.value === v)); body.scrollTop = 0; render(); }, 'small'), count, none, zoom),
    body);
  const watch = new ResizeObserver(() => { if (body.clientWidth !== width) layout(); });
  const close = () => { watch.disconnect(); cancelAnimationFrame(frame); leave(scrim); leave(sheet); popOverlay(entry); };
  const finish = () => {
    if (!picked.size) return;
    const paths = items.filter(i => picked.has(i.path)).map(i => i.path);
    close();
    onDone(paths);
  };
  const entry = {
    onKey: e => {
      if (e.key === 'Escape') { e.preventDefault(); close(); }
      else if (e.key === 'Enter') { e.preventDefault(); finish(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'a') { e.preventDefault(); for (const i of shown) if (free(i)) picked.add(i.path); refresh(); }
      else if (e.key === 'F5') e.preventDefault();
    },
  };
  scrim.addEventListener('click', () => { if (!picked.size) close(); });   // a stray click doesn't lose a selection

  // ---- photos, by day
  function show(filter) {
    shown = newest.filter(filter.test);
    anchor = null;
    days = [];
    heads.clear();
    for (const item of shown) {
      const date = new Date(item.mtime * 1000), key = date.toDateString();
      let day = days[days.length - 1];
      if (!day || day.key !== key) days.push(day = { key, name: dayName.format(date), items: [] });
      day.items.push(item);
    }
    grid.replaceChildren();
    if (!shown.length) grid.append(h('div', { class: 'panel-empty' }, icon(filter.icon || 'checkCircle'), h('div', { class: 't1' }, filter.empty)));
    layout();
  }

  /** What is at the top of the window: a photo (its place in the day), or a day's heading. */
  function atTop() {
    const day = days.find(d => d.y + d.h > body.scrollTop), above = day ? body.scrollTop - day.y : 0;
    if (!day) return null;
    return above <= PICK_HEAD ? { day, above } : { day, index: Math.min(day.items.length - 1, Math.floor((above - PICK_HEAD) / m.step) * m.cols) };
  }

  function layout() {
    const keep = hold || (m && atTop());         // the photo at the top stays there while tiles change size
    width = body.clientWidth;
    const w = grid.clientWidth, cols = Math.max(1, Math.floor((w + PICK_GAP) / (size + PICK_GAP))), tile = (w - PICK_GAP * (cols - 1)) / cols;
    m = { cols, tile, step: tile + PICK_GAP };
    let y = 0;
    for (const day of days) { day.y = y; day.h = PICK_HEAD + Math.ceil(day.items.length / cols) * m.step + PICK_SPACE; y += day.h; }
    grid.style.height = shown.length ? y + 'px' : '';
    if (keep) body.scrollTop = keep.day.y + (keep.index == null ? keep.above : PICK_HEAD + Math.floor(keep.index / cols) * m.step);
    render();
  }

  /** Only the days and rows within a screen of the window exist in the page. */
  function render() {
    const vh = body.clientHeight || 600, top = body.scrollTop - vh, bottom = body.scrollTop + vh * 2, want = new Set();
    for (const day of days) {
      if (day.y + day.h < top) continue;
      if (day.y > bottom) break;
      const head = dayHead(day);
      head.style.top = day.y + 'px';
      want.add(head);
      const y0 = day.y + PICK_HEAD, r0 = Math.max(0, Math.floor((top - y0) / m.step)), r1 = Math.floor((bottom - y0) / m.step);
      for (let i = r0 * m.cols; i < Math.min(day.items.length, (r1 + 1) * m.cols); i++) {
        const el = cell(day.items[i]);
        Object.assign(el.style, { left: (i % m.cols) * m.step + 'px', top: y0 + Math.floor(i / m.cols) * m.step + 'px', width: m.tile + 'px', height: m.tile + 'px' });
        want.add(el);
      }
    }
    if (shown.length) for (const el of [...grid.children]) if (!want.has(el)) el.remove();
    for (const el of want) if (el.parentNode !== grid) grid.append(el);
    refresh();
  }

  function cell(item) {
    let el = cells.get(item.path);
    if (el) return el;
    const img = h('img', { alt: '', decoding: 'async' });
    img.addEventListener('load', () => img.classList.add('loaded'));
    img.src = item.thumb;
    const mark = taken(item) ? h('span', { class: 'badge' }, takenLabel) : null;
    el = h('div', { class: 'tile' + (mark ? ' taken' : ''), title: item.name }, img,
      h('div', { class: 'badges' }, mark, item.flagged ? h('span', { class: 'badge' }, icon('flag')) : null, item.done ? h('span', { class: 'badge done', title: t('dev_badge_done') }, icon('check')) : null),
      h('div', { class: 'check' }, icon('check')), h('div', { class: 'name' }, item.name));
    el._item = item;
    cells.set(item.path, el);
    return el;
  }

  function dayHead(day) {
    let el = heads.get(day.key);
    if (el) return el;
    const all = h('button', { class: 'btn ghost', onClick: () => {
      const on = !wholeDay(day);
      for (const i of day.items) if (free(i)) { if (on) picked.add(i.path); else picked.delete(i.path); }
      refresh();
    } });
    el = h('div', { class: 'picker-day' }, h('span', { class: 'd' }, day.name), h('span', { class: 'n' }, tn('n_photos', day.items.length)), all);
    el._day = day;
    el._all = all;
    heads.set(day.key, el);
    return el;
  }
  const wholeDay = day => day.items.every(i => !free(i) || picked.has(i.path));

  /** Show what is selected. */
  function refresh() {
    for (const el of grid.children) {
      if (el._item) el.classList.toggle('selected', picked.has(el._item.path));
      else if (el._day) { const any = el._day.items.some(free); el._all.classList.toggle('hidden', !any); el._all.textContent = t(any && wholeDay(el._day) ? 'deselect' : 'pick_day'); }
    }
    const n = picked.size;
    ok.disabled = !n;
    okLabel.textContent = confirm(n);
    count.textContent = n ? t('pick_n', { n }) : t('pick_hint');
    none.classList.toggle('hidden', !n);
  }

  // ---- a click selects or deselects; Shift does the same for everything since the last click
  grid.addEventListener('click', e => {
    const el = e.target.closest('.tile');
    if (!el || !free(el._item)) return;
    const path = el._item.path, from = e.shiftKey && anchor ? shown.findIndex(i => i.path === anchor) : -1;
    const on = from >= 0 ? picked.has(anchor) : !picked.has(path);
    const to = shown.indexOf(el._item);
    for (const i of from >= 0 ? shown.slice(Math.min(from, to), Math.max(from, to) + 1) : [el._item]) if (free(i)) { if (on) picked.add(i.path); else picked.delete(i.path); }
    anchor = path;
    refresh();
  });
  body.addEventListener('scroll', () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; render(); }); }, { passive: true });

  pushOverlay(entry);
  $('#overlay-root').append(scrim, sheet);
  show(filters[0]);
  watch.observe(body);
  body.focus({ preventScroll: true });
}
