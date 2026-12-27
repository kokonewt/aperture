'use strict';
/* Full-width pages (welcome, Import, Settings) and the first-run tips. */

// ---------------------------------------------------------------------------
// Welcome
// ---------------------------------------------------------------------------
function renderWelcome() {
  const missing = S.settings.root_dir && !S.paths.root_ok;
  const feature = (iconName, title, desc) => h('div', { class: 'feature' }, h('div', { class: 'fi' }, icon(iconName)),
    h('div', null, h('div', { class: 'ft' }, title), h('div', { class: 'fd' }, desc)));
  return h('div', { class: 'welcome' }, h('div', { class: 'welcome-card' },
    h('div', { class: 'brand-mark' }, icon('aperture')),
    h('h1', null, missing ? t('welcome_missing_title') : t('welcome_title')),
    h('p', null, missing ? t('welcome_missing_body', { path: S.settings.root_dir }) : t('welcome_body')),
    missing ? null : h('div', { class: 'features' },
      feature('sd', t('feat_import'), t('feat_import_d')),
      feature('frame', t('feat_frame'), t('feat_frame_d')),
      feature('info', t('feat_info'), t('feat_info_d'))),
    h('div', { style: { display: 'flex', gap: '8px' } },
      h('button', { class: 'btn primary lg', onClick: chooseRootFolder }, icon('folder'), t('choose_folder')),
      missing ? h('button', { class: 'btn lg', onClick: async () => {
        const res = await call('set_root_folder', S.settings.root_dir);
        if (res && res.ok) { S.paths = res.paths; await refreshEverything(); } else toast(t('still_unavailable'), { kind: 'error' });
      } }, t('try_again')) : null)));
}

async function chooseRootFolder() {
  const res = await call('choose_root_folder');
  if (!res) return;
  if (!res.ok) { toast(t('folder_unusable'), { kind: 'error' }); return; }
  const first = !S.paths.root_ok;
  S.paths = res.paths;
  S.settings.root_dir = res.paths.root;
  for (const v of LIB_VIEWS) { S.sel[v].clear(); S.lists[v] = []; }
  if (first && S.view === 'settings') S.view = 'edited';
  S.ui.enterAnim = true;
  await refreshEverything();
  toast(t('folder_set'), { kind: 'success' });
  if (first && !S.settings.tour_done) setTimeout(startTour, 500);
}

// ---------------------------------------------------------------------------
// Import
// ---------------------------------------------------------------------------
function renderImport() {
  const sd = S.sd || {};
  const importing = S.task && S.task.kind === 'import';
  const hero = h('div', { class: 'hero' });
  const status = sd.connected ? t('sd_ready_at', { path: sd.path }) : t('sd_insert_long', { folder: sd.expected || 'DCIM\\100NZ502' });
  add(hero, [h('div', { class: 'hero-top' },
    h('div', { class: 'hero-icon' + (sd.connected ? ' on' : '') }, icon('sd')),
    h('div', { style: { flex: 1, minWidth: 0 } },
      h('div', { class: 'hero-title' }, sd.connected ? t('sd_card_connected') : t('sd_card_none')),
      h('div', { class: 'hero-sub' + (sd.connected ? ' one-line' : ''), title: sd.connected ? sd.path : null }, status)),
    sd.connected ? null : h('button', { class: 'btn', onClick: async () => { await refreshSd(false); renderCanvas(); renderRail(); } }, icon('refresh'), t('rescan')))]);

  if (importing) {
    add(hero, [importProgress(),
    h('button', { class: 'btn', onClick: () => call('cancel_task') }, t('cancel'))]);
  } else if (sd.connected && sd.error) {
    hero.append(h('div', { class: 'hero-sub', style: { color: 'var(--bad)' } }, sd.error));
  } else if (sd.connected) {
    const n = sd.jpgs || 0;
    if (n) {
      hero.append(h('div', { class: 'flow' },
        h('div', { class: 'flow-end' }, h('div', { class: 'n' }, n), h('div', { class: 'l' }, t('stat_new_photos')),
          h('div', { class: 'x' }, `${sd.first} \u2013 ${sd.last}`)),
        icon('arrowRight', 'flow-arrow'),
        h('div', { class: 'flow-end' }, h('div', { class: 'n' }, formatBytes(sd.bytes || 0)), h('div', { class: 'l' }, tn('n_raw_files', sd.raws || 0)),
          h('div', { class: 'x' }, sd.newest_local ? t('after_local', { name: sd.newest_local }) : t('to_captures')))));
      hero.append(h('button', { class: 'btn primary lg block', id: 'import-btn', disabled: !!S.task, onClick: startImport }, icon('download'), tn('import_n', n)));
    } else {
      hero.append(h('div', { class: 'success-line' }, icon('checkCircle'), t('all_imported', { name: sd.newest_local || '' })));
    }
  }

  const raws = S.raws || { orphans: 0, kept: 0, names: [] };
  let rawCard;
  if (raws.orphans) {
    rawCard = h('div', { class: 'card' },
      h('div', { class: 'row' }, h('div', { class: 'row-icon', style: { background: 'var(--warn)' } }, icon('alert')),
        h('span', { class: 'label' }, tn('orphans_title', raws.orphans), h('span', { class: 'sub' }, raws.names.slice(0, 4).join(', ') + (raws.orphans > 4 ? ', \u2026' : '')))),
      h('div', { class: 'row tappable danger-row', onClick: cleanRaws }, icon('trash'), h('span', { class: 'label' }, tn('move_raws_to_bin', raws.orphans))));
  } else {
    rawCard = h('div', { class: 'card' }, h('div', { class: 'row' }, h('div', { class: 'row-icon', style: { background: 'var(--ok)' } }, icon('check')),
      h('span', { class: 'label' }, t('raws_clean'), h('span', { class: 'sub' }, tn('raws_kept', raws.kept)))));
  }

  return h('div', { class: 'page' },
    h('h1', { class: 'page-title' }, t('nav_import')),
    h('div', { class: 'page-sub' }, t('import_subtitle')),
    hero,
    section(t('captures_group'), h('div', { class: 'card' },
      navRow(t('nav_captures'), tn('n_photos', S.counts.captures || 0), () => setView('captures'), { iconName: 'camera' }),
      navRow(t('open_captures_folder'), null, () => call('open_folder', 'captures'), { iconName: 'folder' }),
      navRow(t('open_raw_folder'), null, () => call('open_folder', 'raws'), { iconName: 'folder' })),
    { foot: t('captures_footer') }),
    section(t('raw_cleanup'), rawCard, { foot: t('raw_cleanup_footer') }));
}

async function startImport() {
  if (S.task) { toast(t('busy'), { kind: 'info' }); return; }
  const res = await call('start_import');
  if (!res) return;
  if (res.error) { toast(t('error_' + res.error), { kind: 'error' }); await refreshSd(false); renderCanvas(); return; }
  if (res.busy) { toast(t('busy'), { kind: 'info' }); return; }
  S.task = { kind: 'import', done: 0, total: 0, fraction: 0, name: '' };
  renderCanvas();
}

async function cleanRaws() {
  const n = (S.raws || {}).orphans || 0;
  if (!n) return;
  const ok = await confirmDialog({ title: tn('orphans_title', n), message: t('clean_raws_msg'), confirm: t('move_to_bin'), destructive: true });
  if (!ok) return;
  let res = await call('clean_raws', false);
  if (res && !res.ok && !(res.failures || []).length) {
    if (!await confirmDialog({ title: t('bin_failed_title'), message: t('bin_failed_msg'), confirm: t('delete_permanently'), destructive: true })) return;
    res = await call('clean_raws', true);
  }
  if (!res) return;
  toast(tn('moved_n_to_bin', res.removed), { iconName: 'trash' });
  await refreshRaws();
  renderCanvas();
}

// ---------------------------------------------------------------------------
// Settings (controls update in place, so nothing re-animates while you adjust)
// ---------------------------------------------------------------------------
function renderSettings() {
  const s = S.settings;
  S.ui.samples = [];
  const stampSample = printSample({ format: 'classic', stamped: true, add_border: false, ratio: '1:1' });
  const borderSample = printSample({ add_border: true });
  // Bottom size applies to 1:1 and side size to photos padded at the sides, so each slider gets a shape it changes.
  const scrubText = (patch, ratio) => { if (stampSample) stampSample.overrides.ratio = ratio; scrubSetting(patch); };
  const swatches = h('div', { class: 'swatches' }, Object.entries(ACCENTS).map(([name, color]) => {
    const b = h('button', { class: 'swatch' + (s.accent === name ? ' on' : ''), title: t('accent_' + name), style: { background: name === 'graphite' ? 'var(--text)' : color }, dataset: { accent: name } });
    b.addEventListener('click', () => {
      swatches.querySelectorAll('.swatch').forEach(x => x.classList.toggle('on', x === b));
      S.settings.accent = name;
      applyTheme();
      setSetting({ accent: name }, { rerender: false, preview: false });
    });
    return b;
  }));
  const shortcuts = [
    ['Ctrl+1 / 2 / 3', t('sc_tabs')], ['Ctrl+Enter', t('sc_export')], ['Ctrl+S', t('sc_save')],
    ['Ctrl+A \u00b7 Esc', t('sc_select')], ['\u2190 \u2191 \u2192 \u2193', t('sc_move')], ['[ \u00b7 ]', t('sc_step')],
    ['Space', t('sc_quicklook')], [t('hold') + ' C', t('sc_compare')], ['Delete', t('sc_delete')],
    ['Ctrl+B', t('sc_panel')], ['Ctrl+= / \u2212', t('sc_zoom')], ['F5', t('sc_refresh')],
    ['P', t('sc_pick')], ['Alt+\u2190 \u2192', t('sc_reorder')], ['Ctrl+Z', t('sc_undo')], ['Ctrl+,', t('sc_settings')],
  ];
  return h('div', { class: 'page' },
    h('h1', { class: 'page-title' }, t('nav_settings')),
    h('div', { class: 'page-sub' }, `Aperture ${S.version}`),

    section(t('set_library'), h('div', { class: 'card' },
      h('div', { class: 'row' }, h('div', { class: 'row-icon', style: { background: 'var(--info)' } }, icon('folder')),
        h('span', { class: 'label' }, t('photo_folder'), h('span', { class: 'sub', title: S.paths.root || '' }, S.paths.root || t('not_set'))),
        h('button', { class: 'btn', onClick: chooseRootFolder }, t('change'))),
      S.paths.root_ok ? navRow(t('open_photo_folder'), null, () => call('open_folder', 'root')) : null),
    { foot: t('photo_folder_footer') }),

    section(t('set_appearance'), h('div', { class: 'card' },
      h('div', { class: 'row' }, h('span', { class: 'label' }, t('theme')),
        h('div', { style: { width: '250px' } }, segmented([
          { value: 'system', label: t('theme_system') }, { value: 'light', label: t('theme_light') }, { value: 'dark', label: t('theme_dark') },
        ], s.theme, v => { S.settings.theme = v; applyTheme(); setSetting({ theme: v }, { rerender: false, preview: false }); }, 'small'))),
      h('div', { class: 'row' }, h('span', { class: 'label' }, t('accent')), swatches),
      switchRow(t('print_effects'), s.print_effects, v => setSetting({ print_effects: v }, { rerender: false, preview: false }), t('print_effects_sub')),
      h('div', { class: 'row' }, h('span', { class: 'label' }, t('language')),
        h('div', { style: { width: '250px' } }, segmented([
          { value: 'EN', label: 'English' }, { value: 'JP', label: '\u65e5\u672c\u8a9e' },
        ], s.app_language, async v => { await setSetting({ app_language: v }, { rerender: false, preview: false }); await loadLocale(v); S.ui.pageEnter = false; renderAll(); }, 'small'))))),

    section(t('stamp_details'), h('div', { class: 'card' }, S.detailKeys.map(k => switchRow(t(DETAIL_LABELS[k]), !!s.selected_details[k],
      v => setSetting({ selected_details: { [k]: v } }, { rerender: false, preview: false })))),
    { foot: t('stamp_details_footer') }),

    section(t('stamp_text'), h('div', { class: 'card' }, stampSample,
      navRow(t('font'), fontName(s.detail_font), e => showFontMenu(e.currentTarget), { valueStyle: { fontFamily: fontFamily(s.detail_font), fontSize: '15px' } }),
      navRow(t('import_fonts'), null, () => importFonts()),
      sliderRow(t('bottom_text_size'), s.font_size_bottom, 1, 5, 0.1, v => setSetting({ font_size_bottom: v }, { rerender: false, preview: false }), { onScrub: v => scrubText({ font_size_bottom: v }, '1:1') }),
      sliderRow(t('side_text_size'), s.font_size_left, 1, 5, 0.1, v => setSetting({ font_size_left: v }, { rerender: false, preview: false }), { onScrub: v => scrubText({ font_size_left: v }, '1.91:1') })),
    { foot: t('stamp_text_footer') }),

    section(t('set_border'), h('div', { class: 'card' }, borderSample,
      sliderRow(t('border_width'), s.padding_percent, 1, 10, 0.1, v => setSetting({ padding_percent: v }, { rerender: false, preview: false }), { onScrub: v => scrubSetting({ padding_percent: v }) }))),

    section(t('help'), h('div', { class: 'card' },
      navRow(t('show_tips'), null, () => startTour(), { iconName: 'help' }),
      h('div', { class: 'shortcut-grid' }, shortcuts.flatMap(([k, label]) => [h('span', { class: 'sk' }, label), h('span', null, h('span', { class: 'kbd' }, k))])))),

    section(t('about'), h('div', { class: 'card' },
      h('div', { class: 'row' }, h('span', { class: 'label' }, 'Aperture'), h('span', { class: 'value' }, S.version)),
      h('div', { class: 'row' }, h('span', { class: 'label' }, t('stamp_fonts')), h('span', { class: 'value' }, S.fonts.length)),
      h('div', { class: 'row' }, h('span', { class: 'label' }, t('place_names')), h('span', { class: 'value' }, 'GeoNames, CC BY 4.0')))));
}

// ---------------------------------------------------------------------------
// First-run tips: a spotlight walks through the layout once (re-run from Settings).
// ---------------------------------------------------------------------------
const TOUR = [
  { target: '#panel', title: 'tour1_title', body: 'tour1_body', place: 'right', inset: 8 },
  { target: '#mode-seg', title: 'tour2_title', body: 'tour2_body', place: 'below', inset: -6 },
  { target: '#canvas', title: 'tour3_title', body: 'tour3_body', place: 'center', inset: 16 },
  { target: '#inspector', title: 'tour4_title', body: 'tour4_body', place: 'left', inset: 8 },
  { target: '#export-btn', title: 'tour5_title', body: 'tour5_body', place: 'below-left', inset: -6 },
  { target: '#rail .rail-item[data-view="import"]', title: 'tour6_title', body: 'tour6_body', place: 'right', inset: -2 },
];

function startTour() {
  if (!S.paths.root_ok || S.ui.touring) return;
  closeMenus();
  const begin = () => {
    S.ui.touring = true;
    const block = h('div', { class: 'tour-block' });
    const spot = h('div', { class: 'tour-spot' });
    const card = h('div', { class: 'tour-card', role: 'dialog' });
    $('#overlay-root').append(block, spot, card);
    let i = 0;
    const finish = () => {
      leave(block); leave(spot); leave(card);
      popOverlay(entry);
      S.ui.touring = false;
      window.removeEventListener('resize', place);
      if (!S.settings.tour_done) setSetting({ tour_done: true }, { rerender: false, preview: false });
    };
    const place = () => {
      const st = TOUR[i];
      const el = $(st.target);
      if (!el) { if (i < TOUR.length - 1) { i++; place(); } else finish(); return; }
      const r = el.getBoundingClientRect();
      const ins = st.inset;
      const box = { left: r.left + ins, top: r.top + ins, width: Math.max(0, r.width - ins * 2), height: Math.max(0, r.height - ins * 2) };
      Object.assign(spot.style, { left: box.left + 'px', top: box.top + 'px', width: box.width + 'px', height: box.height + 'px' });
      const last = i === TOUR.length - 1;
      card.replaceChildren(h('div', { class: 'tc' },
        h('div', { class: 'tstep' }, t('tour_step', { n: i + 1, total: TOUR.length })),
        h('div', { class: 'tt' }, t(st.title)),
        h('div', { class: 'td' }, t(st.body)),
        h('div', { class: 'tf' },
          h('div', { class: 'tour-dots' }, TOUR.map((_, k) => h('span', { class: k === i ? 'on' : '' }))),
          last ? null : h('button', { class: 'btn ghost', onClick: finish }, t('skip')),
          h('button', { class: 'btn primary', id: 'tour-next', onClick: next }, last ? t('done') : t('next')))));
      const cw = 300, ch = card.offsetHeight || 170, gap = 14;
      let x, y;
      if (st.place === 'right') { x = box.left + box.width + gap; y = box.top + Math.min(40, box.height / 2 - ch / 2); if (box.height > 300) y = box.top + 60; }
      else if (st.place === 'left') { x = box.left - cw - gap; y = box.top + 60; }
      else if (st.place === 'below') { x = box.left + box.width / 2 - cw / 2; y = box.top + box.height + gap; }
      else if (st.place === 'below-left') { x = box.left + box.width - cw; y = box.top + box.height + gap; }
      else { x = box.left + box.width / 2 - cw / 2; y = box.top + box.height / 2 - ch / 2; }
      card.style.left = clamp(x, 12, innerWidth - cw - 12) + 'px';
      card.style.top = clamp(y, 12, innerHeight - ch - 12) + 'px';
    };
    const next = () => { if (i < TOUR.length - 1) { i++; place(); } else finish(); };
    const prev = () => { if (i > 0) { i--; place(); } };
    const entry = {
      onKey: e => {
        if (e.key === 'Escape') { e.preventDefault(); finish(); }
        else if (e.key === 'Enter' || e.key === 'ArrowRight') { e.preventDefault(); next(); }
        else if (e.key === 'ArrowLeft') { e.preventDefault(); prev(); }
      },
    };
    pushOverlay(entry);
    window.addEventListener('resize', place);
    place();
    requestAnimationFrame(place);   // card height is known after the first layout
  };
  // The tips point at the frame workspace: go there first.
  if (S.view !== 'edited' || S.mode !== 'frame' || !S.settings.panel_open) {
    S.mode = 'frame';
    if (!S.settings.panel_open) setSetting({ panel_open: true }, { rerender: false, preview: false });
    if (S.view !== 'edited') setView('edited'); else { applyLayout(); renderToolbar(); renderCanvas(); renderInspector(); }
    setTimeout(begin, 450);
  } else begin();
}
