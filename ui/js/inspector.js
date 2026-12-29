'use strict';
/* Inspector: the controls that shape the photo in the canvas. */

function renderInspector() {
  const box = $('#insp-vt');
  if (!isLibView()) { box.replaceChildren(); S.ui.inspKey = null; return; }
  const key = `${S.view}|${isWorkView() ? S.mode : 'details'}`;
  const scroll = S.ui.inspKey === key ? box.scrollTop : 0;
  if (S.view === 'develop') {
    renderDevPanel(box);
    if (S.ui.inspKey !== key) box.scrollTop = 0;
    S.ui.inspKey = key;
    return;
  }
  let content;
  if (S.view === 'exports') {                                     // the post on top stays in place, only the details below change
    const panel = postPanel();
    if (box.firstElementChild !== S.ui.stagingInspector || !panel.isConnected) box.replaceChildren(S.ui.stagingInspector = h('div', { class: 'insp-inner' }, panel, h('div')));
    fill(S.ui.stagingInspector.lastElementChild, detailsInspector());
    if (S.ui.inspKey !== key) box.scrollTop = 0;
    S.ui.inspKey = key;
    return;
  }
  if (isWorkView()) content = S.mode === 'frame' ? frameInspector() : S.mode === 'stitch' ? stitchInspector() : infoInspector();
  else content = detailsInspector();
  box.replaceChildren(h('div', { class: 'insp-inner' }, content));
  box.scrollTop = scroll;
  S.ui.inspKey = key;
}

const RATIO_HINTS = { '4:5': 'ratio_hint_45', '1.91:1': 'ratio_hint_191', '16:9': 'ratio_hint_169', '1:1': 'ratio_hint_11' };

function ratioSection() {
  const aside = h('span', null, t(RATIO_HINTS[S.settings.ratio] || ''));
  return section(t('aspect_ratio'), ratioPicker(S.settings.ratio, v => {
    aside.textContent = t(RATIO_HINTS[v] || '');
    setSetting({ ratio: v }, { rerender: false });
    renderPanel();           // "exported" badges, the To Do filter and counts depend on the ratio
    if (!S.sel[S.view].size) renderCanvas();
  }), { aside });
}

/** How the photo is presented: a plain frame, or drawn as a postcard, film frame... on the chosen ratio. */
function formatSection() {
  const s = S.settings;
  const backdrop = reveal(s.format !== 'classic', h('div', { class: 'card backdrop-row' }, h('div', { class: 'row' }, h('span', { class: 'label' }, t('backdrop')),
    h('div', { class: 'backdrop-seg' }, segmented(['white', 'cream', 'black'].map(v => ({ value: v, label: t('backdrop_' + v) })), s.backdrop,
      v => setSetting({ backdrop: v }, { rerender: false }), 'small')))));
  const grid = h('div', { class: 'ratios formats' }, S.formats.map(f => {
    const btn = h('button', { class: 'ratio' + (f === s.format ? ' on' : ''), title: t(`format_${f}_tip`), dataset: { format: f } }, icon('fmt_' + f), h('span', { class: 'rl' }, t('format_' + f)));
    btn.addEventListener('click', () => {
      if (f === S.settings.format) return;
      grid.querySelectorAll('.ratio').forEach(b => b.classList.toggle('on', b === btn));
      backdrop.classList.toggle('open', f !== 'classic');
      if (S.ui.place) S.ui.place.design.classList.toggle('open', f === 'postcard');
      setSetting({ format: f }, { rerender: false });
    });
    return btn;
  }));
  return section(t('format'), [grid, backdrop]);
}

function finishSection() {
  const s = S.settings;
  const slider = reveal(s.add_border, sliderRow(t('border_width'), s.padding_percent, 1, 10, 0.1, v => setSetting({ padding_percent: v }, { rerender: false }), { onScrub: v => scrubSetting({ padding_percent: v }) }));
  return section(t('finish'), h('div', { class: 'card' },
    switchRow(t('add_border'), s.add_border, v => { slider.classList.toggle('open', v); setSetting({ add_border: v }, { rerender: false }); }),
    slider,
    switchRow(t('compress'), s.compress, v => setSetting({ compress: v }, { rerender: false }), t('compress_sub'))),
  { foot: t('saves_to', { folder: 'Edited\\Bordered' }) });
}

function frameInspector() {
  const s = S.settings;
  // Stamp settings slide in only when the Stamped look is chosen (progressive disclosure).
  const stampBox = reveal(s.stamped, stampSection());
  const look = section(t('style'), segmented([
    { value: false, label: t('style_clean') }, { value: true, label: t('style_stamped') },
  ], !!s.stamped, v => { stampBox.classList.toggle('open', v); setSetting({ stamped: v }, { rerender: false }); }),
  { aside: s.stamped ? null : t('style_hint') });
  return [ratioSection(), formatSection(), look, stampBox, finishSection()];
}

/** Say when a text-size slider can't change this photo: the other one applies, or the text already fills the width. */
function showTextFit(fit = S.ui.textFit) {
  S.ui.textFit = fit;
  showPlace(fit);
  for (const [slot, row] of Object.entries(S.ui.textRows || {})) {
    const other = !!(fit && fit.slot && fit.slot !== slot);
    row.setNote(other ? t('text_size_unused') : fit && fit.slot && fit.shrunk ? t('text_size_max') : '', other);
  }
}

/** Postcard designs, and the photo's location when it is one of the printed details. */
function placeSection() {
  const s = S.settings;
  const design = reveal(s.format === 'postcard', section(null, h('div', { class: 'card' }, h('div', { class: 'row' }, h('span', { class: 'label' }, t('postcard_design')),
    h('div', { class: 'design-seg' }, segmented(S.postcards.map(v => ({ value: v, label: t('postcard_' + v), title: t(`postcard_${v}_tip`) })), s.postcard,
      v => setSetting({ postcard: v }, { rerender: false }), 'small'))))));
  const name = h('span', { class: 'sub' });
  const pick = h('span', { class: 'map-link' });
  const box = reveal(s.selected_details.Location, section(t('location'), h('div', { class: 'card' },
    h('div', { class: 'row tappable', onClick: pinPhotos }, icon('pin'), h('span', { class: 'label' }, pick, name), icon('chevronRight', 'chev'))), { foot: t('location_hint') }));
  box.classList.add('place-box');
  design.classList.add('design-box');
  S.ui.place = { box, design, name, pick };
  showPlace(S.ui.textFit);
  return [design, box];
}

/** Name the place found for the photo in the canvas (sent along with its preview). */
function showPlace(fit) {
  const ui = S.ui.place;
  if (!ui || !fit || fit.position === undefined) return;
  ui.name.textContent = fit.place || fit.position || t('no_location');
  ui.pick.textContent = t(fit.position ? 'change_location' : 'add_location');
}

/** Pin the selected photos on the map without leaving the frame; saved into the files, like the Info tab does. */
async function pinPhotos() {
  const paths = selectedItems().map(i => i.path).filter(isJpeg);
  if (!paths.length) { toast(t('info_jpeg_only'), { kind: 'info' }); return; }
  const data = (await call('read_metadata', paths)) || {};
  const first = data[(currentItem() || {}).path] || data[paths[0]] || {};
  const lat = parseFloat(first.Latitude), lon = parseFloat(first.Longitude);
  openMapSheet(Number.isFinite(lat) && Number.isFinite(lon) ? [lat, lon] : null, async picked => {
    if (!picked) return;
    const position = { Latitude: picked[0].toFixed(6), Longitude: picked[1].toFixed(6) };
    const res = await call('write_metadata', paths.map(path => ({ path, original: data[path] || {}, values: { ...data[path], ...position } })));
    if (!res) return;
    if (res.errors.length) toast(`${res.errors[0].name}: ${res.errors[0].message}`, { kind: 'error' });
    else if (res.files) toast(tn('location_saved', res.files));
    S.info = S.details = null;                       // both hold the old position
    if (S.ui.stage) { S.ui.stage.key = null; schedulePreview(0); }
  });
}

function stampSection() {
  const s = S.settings;
  const [design, place] = placeSection();
  S.ui.textRows = {
    bottom: sliderRow(t('bottom_text_size'), s.font_size_bottom, 1, 5, 0.1, v => setSetting({ font_size_bottom: v }, { rerender: false }), { onScrub: v => scrubSetting({ font_size_bottom: v }) }),
    side: sliderRow(t('side_text_size'), s.font_size_left, 1, 5, 0.1, v => setSetting({ font_size_left: v }, { rerender: false }), { onScrub: v => scrubSetting({ font_size_left: v }) }),
  };
  showTextFit();
  const input = h('input', { type: 'text', value: S.title, placeholder: t('title_placeholder'), spellcheck: 'false', maxlength: 120 });
  input.addEventListener('input', () => { S.title = input.value; schedulePreview(320); });
  const recentBtn = h('button', { class: 'btn ghost icon', title: t('recent_titles') }, icon('clock'));
  recentBtn.addEventListener('click', () => showRecentTitles(recentBtn, input));
  const chips = h('div', { class: 'chips' }, S.detailKeys.map(k => {
    const chip = h('button', { class: 'chip' + (s.selected_details[k] ? ' on' : ''), title: t(DETAIL_LABELS[k]) }, t(DETAIL_LABELS[k] + '_short'));
    chip.addEventListener('click', () => {
      const on = !S.settings.selected_details[k];
      chip.classList.toggle('on', on);
      if (k === 'Location') place.classList.toggle('open', on);
      setSetting({ selected_details: { [k]: on } }, { rerender: false });
    });
    return chip;
  }));
  return h('div', null, design,
    section(t('stamp'), [h('div', { class: 'field' }, icon('type'), input, recentBtn)], { foot: t('title_hint') }),
    section(t('details'), chips),
    place,
    section(t('stamp_text'), [
      h('div', { class: 'card' }, navRow(t('font'), fontName(s.detail_font), e => showFontMenu(e.currentTarget), { valueStyle: { fontFamily: fontFamily(s.detail_font) } })),
      h('div', { style: { marginTop: '8px' } }, disclosure('textsize', t('text_size'), h('div', { class: 'card' },
        S.ui.textRows.bottom, S.ui.textRows.side))),
    ]));
}

function stitchInspector() {
  const sel = selectedItems();
  const out = [];
  if (sel.length < 2) out.push(h('div', { class: 'notice' }, icon('info'), h('span', null, t('stitch_need_two_hint'))));
  if (sel.length) {
    const byPath = new Map(sel.map(i => [i.path, i]));
    const rows = S.stitchOrder.map((p, idx) => {
      const item = byPath.get(p);
      if (!item) return null;
      const row = h('div', { class: 'row order-row', draggable: true, dataset: { path: p } },
        h('span', { class: 'idx' }, idx + 1), h('img', { src: item.thumb, alt: '' }),
        h('span', { class: 'label' }, item.name), icon('handle', 'handle'));
      row.addEventListener('dragstart', e => { e.dataTransfer.setData('text/x-aperture-order', p); e.dataTransfer.effectAllowed = 'move'; row.classList.add('dragging'); });
      row.addEventListener('dragend', () => row.classList.remove('dragging'));
      row.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('text/x-aperture-order')) { e.preventDefault(); row.classList.add('drop-before'); } });
      row.addEventListener('dragleave', () => row.classList.remove('drop-before'));
      row.addEventListener('drop', e => {
        row.classList.remove('drop-before');
        const from = e.dataTransfer.getData('text/x-aperture-order');
        if (!from || from === p) return;
        e.preventDefault();
        const order = S.stitchOrder.filter(x => x !== from);
        order.splice(order.indexOf(p), 0, from);
        S.stitchOrder = order;
        renderInspector();
        schedulePreview(30);
      });
      return row;
    });
    out.push(section(t('order'), h('div', { class: 'card' }, rows), { aside: t('top_to_bottom'), foot: t('order_hint') }));
  }
  out.push(ratioSection(), finishSection());
  return out;
}

// ---------------------------------------------------------------------------
// Info (metadata editor; several photos can be edited at once)
// ---------------------------------------------------------------------------
async function loadInfo() {
  const items = selectedItems();
  const paths = items.map(i => i.path);
  const key = paths.join('|');
  if (!paths.length) { S.info = null; return; }
  if (S.info && S.info.key === key) return;
  S.info = { key, paths, loading: true, dirty: new Set() };
  const data = (await call('read_metadata', paths)) || {};
  if (!S.info || S.info.key !== key) return;
  const values = {}, mixed = {};
  for (const f of INFO_FIELDS) {
    const vals = paths.map(p => (data[p] || {})[f] ?? '');
    const same = vals.every(v => v === vals[0]);
    values[f] = same ? vals[0] : '';
    mixed[f] = !same;
  }
  S.info = { key, paths, originals: data, values, mixed, dirty: new Set(), loading: false };
  if (isWorkView() && S.mode === 'info') { renderInspector(); renderToolbar(); }
}

function infoInspector() {
  const sel = selectedItems();
  if (!sel.length) {
    return h('div', { class: 'insp-empty' }, icon('info'), h('div', { class: 't1' }, t('select_photos_title')), h('div', null, t('select_photos_info')));
  }
  const key = sel.map(i => i.path).join('|');
  if (!S.info || S.info.key !== key) { loadInfo(); return h('div', { class: 'insp-empty' }, h('div', { class: 'spinner' })); }
  const info = S.info;
  if (info.loading) return h('div', { class: 'insp-empty' }, h('div', { class: 'spinner' }));
  const out = [];
  const nonJpeg = sel.filter(i => !isJpeg(i.path)).length;
  const readOnly = nonJpeg === sel.length;
  out.push(h('div', { class: 'insp-head' },
    h('div', { class: 'ih-title' }, sel.length === 1 ? sel[0].name : tn('editing_n', sel.length)),
    h('div', { class: 'ih-aside' }, sel.length > 1 ? t('applies_to_all') : '')));
  if (nonJpeg) out.push(h('div', { class: 'notice' }, icon('info'), h('span', null, readOnly ? t('info_jpeg_only') : tn('info_skip_non_jpeg', nonJpeg))));
  for (const sec of INFO_SECTIONS) {
    const rows = sec.fields.map(([field, labelKey, example, showFormat]) => {
      const row = h('div', { class: 'info-row' + (info.dirty.has(field) ? ' dirty' : '') });
      const input = h('input', {
        type: 'text', value: info.values[field] || '', spellcheck: 'false', disabled: readOnly,
        placeholder: info.mixed[field] ? t('mixed_values') : (showFormat ? example : t('not_set')),
        title: t('example', { example }),
      });
      input.dataset.field = field;
      input.addEventListener('input', () => {
        info.values[field] = input.value.trim();
        const wasDirty = info.dirty.size;
        info.dirty.add(field);
        row.classList.add('dirty');
        if (!wasDirty) renderToolbar();
        if (sec.map) updateMiniMap();
      });
      add(row, [h('span', { class: 'fl' }, t(labelKey)), input]);
      return row;
    });
    const card = h('div', { class: 'card' });
    if (sec.map) {
      const mapEl = h('div', { class: 'mini-map' });
      S.ui.miniMapEl = mapEl;
      card.append(mapEl);
      requestAnimationFrame(() => updateMiniMap());  // not the bare function: rAF would pass its timestamp as pos
    }
    add(card, rows);
    if (sec.map && !readOnly) card.append(h('div', { class: 'row tappable', onClick: openLocationPicker },
      icon('pin'), h('span', { class: 'label map-link' }, t('choose_on_map')), icon('chevronRight', 'chev')));
    out.push(section(t(sec.title), card));
  }
  out.push(h('div', { class: 'sec-foot' }, sel.length > 1 ? t('info_multi_hint') : t('info_hint')));
  return out;
}

function currentLatLon() {
  const info = S.info;
  if (!info || !info.values) return null;
  const lat = parseFloat(info.values.Latitude), lon = parseFloat(info.values.Longitude);
  return Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lat, lon] : null;
}

function updateMiniMap(pos = currentLatLon()) {
  const el = S.ui.miniMapEl;
  if (!el || !el.isConnected) return;
  el.classList.toggle('hidden', !pos);
  if (!pos) return;
  if (!el._map) el._map = new SlippyMap(el, { interactive: false, lang: mapLang() });
  el._map.setView(pos[0], pos[1], 14);
  el._map.setPin(pos[0], pos[1]);
}

const mapLang = () => (S.settings.app_language === 'JP' ? 'ja' : 'en');

function openLocationPicker() {
  openMapSheet(currentLatLon(), picked => {
    if (!picked || !S.info) return;
    S.info.values.Latitude = picked[0].toFixed(6);
    S.info.values.Longitude = picked[1].toFixed(6);
    S.info.dirty.add('Latitude');
    S.info.dirty.add('Longitude');
    renderInspector();
    renderToolbar();
  });
}

function revertInfo() {
  if (!S.info) return;
  S.info.key = null;
  loadInfo();
  renderToolbar();
}

async function saveInfo() {
  const info = S.info;
  if (!info || !info.dirty || !info.dirty.size || !isWorkView() || S.mode !== 'info') return;
  const edits = info.paths.filter(isJpeg).map(p => {
    const original = info.originals[p] || {};
    const values = { ...original };
    for (const f of info.dirty) values[f] = info.values[f];
    return { path: p, values, original };
  });
  if (!edits.length) return;
  const res = await call('write_metadata', edits);
  if (!res) return;
  if (res.errors.length) {
    await confirmDialog({ title: t('info_errors_title'), message: res.errors.slice(0, 6).map(e => `${e.name}: ${e.message}`).join('\n\n'), cancel: null });
  }
  if (res.files) toast(tn('info_saved', res.files));
  else if (!res.errors.length) toast(t('info_no_changes'), { kind: 'info' });
  if (!res.errors.length || res.files) { S.info.key = null; await loadInfo(); renderToolbar(); }
}

// ---------------------------------------------------------------------------
// Details (Exports): read-only info and file actions
// ---------------------------------------------------------------------------
function detailsInspector() {
  const view = S.view, sel = selectedItems(), cur = currentItem();
  if (!cur) {
    return h('div', { class: 'insp-empty' }, icon('share'),
      h('div', { class: 't1' }, t('select_photos_title')), h('div', null, t('details_empty')));
  }
  const out = [h('div', { class: 'insp-head' }, h('div', { class: 'ih-title' }, cur.name), h('div', { class: 'ih-aside' }, formatBytes(cur.size)))];
  const kv = h('div', { class: 'kv' }, h('span', { class: 'k' }, t('loading')), h('span', { class: 'v' }, ''));
  const mapEl = h('div', { class: 'mini-map hidden' });
  S.ui.miniMapEl = mapEl;
  out.push(section(t('shooting_info'), h('div', { class: 'card' }, mapEl, kv)));
  const showDetails = d => {
    const rows = [
      [t('info_model'), d['Camera Model']],
      [t('info_exposure'), [d['F-stop'], d['Shutter Speed'], d.ISO && 'ISO ' + d.ISO].filter(Boolean).join('  ')],
      [t('info_focal'), d['Focal Length']],
      [t('info_captured'), [d.Date, d.Time].filter(Boolean).join(' ')],
      [t('info_category'), d.Category],
      [t('info_location'), d.Latitude && d.Longitude ? `${d.Latitude}, ${d.Longitude}` : ''],
    ];
    kv.replaceChildren(...rows.flatMap(([k, v]) => [h('span', { class: 'k' }, k), h('span', { class: 'v', title: v || '' }, v || '\u2014')]));
    const lat = parseFloat(d.Latitude), lon = parseFloat(d.Longitude);
    if (Number.isFinite(lat) && Number.isFinite(lon)) updateMiniMap([lat, lon]);
  };
  if (S.details && S.details.path === cur.path) showDetails(S.details.data);
  else call('photo_details', cur.path).then(d => {
    if (!d) return;
    S.details = { path: cur.path, data: d };
    if (kv.isConnected) showDetails(d);
  });
  out.push(section(t('actions'), h('div', { class: 'card' },
    navRow(t('quick_look'), 'Space', () => openViewer(view, cur.path), { iconName: 'eye' }),
    navRow(t('open_default'), null, () => call('open_file', cur.path), { iconName: 'external' }),
    navRow(t('show_in_folder'), null, () => call('reveal', cur.path), { iconName: 'folder' }),
    h('div', { class: 'row tappable danger-row', onClick: () => deleteItems(view, sel.map(i => i.path)) }, icon('trash'),
      h('span', { class: 'label' }, tn('move_n_to_bin', sel.length))))));
  return out;
}

// ---------------------------------------------------------------------------
// Menus
// ---------------------------------------------------------------------------
function showRecentTitles(anchor, input) {
  const titles = S.settings.recent_titles || [];
  const items = titles.length
    ? titles.map(title => ({ label: title, action: () => { input.value = title; S.title = title; schedulePreview(0); } }))
    : [{ label: t('no_recent_titles'), disabled: true }];
  if (titles.length) items.push('sep', { label: t('clear_history'), icon: 'trash', destructive: true, action: () => setSetting({ recent_titles: [] }, { rerender: false, preview: false }) });
  showMenu(anchor, items, { align: 'right', header: t('recent_titles') });
}

function showFontMenu(anchor) {
  const fonts = S.fonts.map(f => ({
    label: f.name, checked: f.file === S.settings.detail_font, style: { fontFamily: fontFamily(f.file), fontSize: '15px' },
    action: () => { setSetting({ detail_font: f.file }, { rerender: false }); const v = anchor.querySelector('.value'); if (v) { v.textContent = f.name; v.style.fontFamily = fontFamily(f.file); } },
  }));
  // First, so it isn't hidden below a long list of fonts.
  showMenu(anchor, [{ label: t('import_fonts'), icon: 'plus', action: () => { importFonts(); } }, 'sep', ...fonts], { align: 'right', header: t('stamp_font') });
}

/** Pick font files, add them to the list and switch the stamp to the first one. */
async function importFonts() {
  const res = await call('import_fonts', t('stamp_fonts'));
  if (!res) return;
  S.fonts = res.fonts;
  injectFontFaces();
  if (res.imported.length) {
    await setSetting({ detail_font: res.imported[0] });
    toast(tn('fonts_imported', res.imported.length, { name: fontName(res.imported[0]) }));
  }
  if (S.view === 'settings') renderCanvas();
  if (res.failures.length) confirmDialog({ title: t('fonts_failed_title'), message: t('fonts_failed_msg') + '\n\n' + res.failures.slice(0, 8).join('\n'), cancel: null });
}

// ---------------------------------------------------------------------------
// Map sheet
// ---------------------------------------------------------------------------
function openMapSheet(pos, onDone) {
  let picked = pos ? [...pos] : null;
  const scrim = h('div', { class: 'scrim' });
  const coords = h('div', { class: 'map-coords' });
  const showCoords = () => { coords.textContent = picked ? `${picked[0].toFixed(6)}, ${picked[1].toFixed(6)}` : t('map_tap_hint'); };
  const mapEl = h('div', { style: { position: 'absolute', inset: 0 } });
  const search = h('input', { type: 'text', placeholder: t('map_search_placeholder'), spellcheck: 'false' });
  const doneBtn = h('button', { class: 'btn primary', onClick: () => { close(); onDone(picked); } }, t('done'));
  const close = () => { map.destroy(); leave(scrim); leave(sheet); popOverlay(entry); };
  const sheet = h('div', { class: 'sheet', role: 'dialog' },
    h('div', { class: 'sheet-bar' },
      h('div', null, h('button', { class: 'btn ghost', onClick: close }, t('cancel'))),
      h('div', { class: 'title' }, t('map_title')),
      h('div', { class: 'right' }, doneBtn)),
    h('div', { class: 'sheet-body' }, mapEl));
  scrim.addEventListener('click', close);
  $('#overlay-root').append(scrim, sheet);
  const map = new SlippyMap(mapEl, { interactive: true, lang: mapLang(), onPick: (lat, lon) => { picked = [lat, lon]; showCoords(); } });
  const seg = segmented([{ value: 'm', label: t('map_standard') }, { value: 'y', label: t('map_satellite') }], map.layer, v => map.setLayer(v));
  const runSearch = async () => {
    const q = search.value.trim();
    if (!q) return;
    search.disabled = true;
    const res = await call('geocode', q);
    search.disabled = false;
    search.focus();
    if (!res) { toast(t('map_not_found', { q }), { kind: 'error' }); return; }
    picked = res;
    map.setView(res[0], res[1], 15);
    map.setPin(res[0], res[1]);
    showCoords();
  };
  search.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); runSearch(); } });
  mapEl.append(
    h('div', { class: 'map-search' }, h('div', { class: 'search-field' }, icon('search'), search), seg),
    h('div', { class: 'map-controls' },
      h('button', { class: 'btn icon', onClick: () => map.zoomBy(1), title: t('zoom_in') }, icon('plus')),
      h('button', { class: 'btn icon', onClick: () => map.zoomBy(-1), title: t('zoom_out') }, icon('minus'))),
    coords);
  if (pos) { map.setView(pos[0], pos[1], 15); map.setPin(pos[0], pos[1]); } else map.setView(35.6762, 139.6503, 5);
  showCoords();
  const entry = { onKey: e => { if (e.key === 'Escape' && document.activeElement !== search) { e.preventDefault(); close(); } } };
  pushOverlay(entry);
  setTimeout(() => search.focus(), 50);
}
