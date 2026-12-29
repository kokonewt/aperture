'use strict';
/* New versions of Aperture: the check at every start, and the Updates section in Settings. updates.py does the work. */

// found: {version, notes, mb} once GitHub has something newer. percent: of the running download. ready: only a restart is missing.
const U = { checking: false, checked: false, failed: false, found: null, installable: false, percent: null, ready: false, restarting: false };

/** quiet: the check at the start, which says nothing unless there is a new version. */
async function checkUpdates(quiet = false) {
  if (U.checking || U.percent !== null || U.ready) return;
  U.checking = true;
  syncUpdates();
  const res = await call('update', 'check') || { error: true };
  U.checking = false;
  U.failed = !!res.error && !quiet;
  if (!res.error) { U.checked = true; U.found = res.found; U.installable = res.installable; }
  syncUpdates();
  // Point it out once per version; after that only the dot on Settings stays.
  if (quiet && U.found && S.view !== 'settings' && !S.ui.touring && S.settings.update_told !== U.found.version) {
    toast(t('update_found', { v: U.found.version }), { kind: 'info', iconName: 'download', timeout: 8000, action: { label: t('update_show'), fn: () => setView('settings') } });
    setSetting({ update_told: U.found.version }, { rerender: false, preview: false });
  }
}

async function startUpdate() {
  U.percent = 0;
  syncUpdates();
  await call('update', 'download');
}

/** Progress of the download (event from Python). */
function updateEvent(p) {
  if (!p.done) { U.percent = p.percent; if (S.ui.updateLine) S.ui.updateLine.sync(); return; }
  U.percent = null;
  U.ready = !!p.ok;
  syncUpdates();
  if (p.error) toast(t('update_failed', { msg: p.error }), { kind: 'error' });
  if (!p.ok) return;
  // Restart by itself only while the user is still watching; anywhere else it would interrupt.
  if (S.view === 'settings' && !S.task && !S.overlays.length) restartForUpdate();
  else toast(t('update_ready', { v: U.found.version }), { iconName: 'download', timeout: 8000, action: { label: t('update_restart'), fn: restartForUpdate } });
}

async function restartForUpdate() {
  if (S.task || U.restarting || !await guardInfo()) { if (S.task) toast(t('busy'), { kind: 'info' }); return; }
  U.restarting = true;
  syncUpdates();
  const res = await call('update', 'restart') || { error: '' };
  if (!res.busy && res.error === undefined) return;              // the window is about to close
  U.restarting = false;
  syncUpdates();
  toast(res.busy ? t('busy') : t('update_failed', { msg: res.error }), { kind: res.busy ? 'info' : 'error' });
}

/** Redraw what shows the state: the dot in the rail and, when open, the section in Settings. */
function syncUpdates() {
  renderRail();
  const card = S.ui.updateCard;
  if (card && card.isConnected) card.replaceWith(updateCard());
}

function updateCard() {
  const found = U.found, button = (label, fn, cls = '') => h('button', { class: 'btn ' + cls, disabled: U.checking || U.restarting, onClick: fn }, label);
  const title = found ? t('update_found', { v: found.version }) : U.failed ? t('update_unreachable') : U.checked ? t('update_none') : t('update_idle');
  const sub = !found ? null : !U.installable ? t('update_source') : U.ready ? t('update_ready_sub') : t('update_sub', { mb: found.mb });
  const action = !found ? button(t(U.checking ? 'update_checking' : 'update_check'), () => checkUpdates())
    : !U.installable ? button(t('update_page'), () => call('update', 'page'))
    : U.ready ? button(t(U.restarting ? 'update_restarting' : 'update_restart'), restartForUpdate, 'primary')
    : U.percent === null ? button(t('update_now'), startUpdate, 'primary') : null;
  const notes = found && (found.notes[S.settings.app_language === 'JP' ? 'jp' : 'en'] || found.notes.en);
  const line = S.ui.updateLine = progressLine(() => U.percent !== null && { percent: U.percent, words: t('update_progress', { n: U.percent }) }, () => call('update', 'cancel'));
  line.sync();
  return (S.ui.updateCard = h('div', { class: 'card', id: 'updates' },
    h('div', { class: 'row' }, h('div', { class: 'row-icon', style: { background: found ? 'var(--accent)' : 'var(--raised-3)', color: found ? 'var(--on-accent)' : 'var(--text-2)' } }, icon(found ? 'download' : 'refresh')),
      h('span', { class: 'label' }, title, sub && h('span', { class: 'sub' }, sub)), action),
    found && (U.percent !== null || (notes && notes.length)) ? h('div', { class: 'row stack update-more' },
      notes && notes.length ? h('ul', { class: 'update-notes' }, notes.map(n => h('li', null, n))) : null, line) : null,
    switchRow(t('update_auto'), S.settings.check_updates, v => setSetting({ check_updates: v }, { rerender: false, preview: false }), t('update_auto_sub'))));
}
