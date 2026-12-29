'use strict';
/* Posting the line-up to Instagram: the title and description, connecting the account, and the Upload button.
   instagram.py does the work. Without a connected account the post can be finished by hand on instagram.com. */

const CAPTION_MAX = 2200, HASHTAG_MAX = 30;      // Instagram's limits
const POST = { title: '', text: '', auto: '' };  // what is being written (auto: see caption.js); saved a moment after the last key

/** Instagram has a single text per post: the title is its first line. */
const postCaption = () => [POST.title.trim(), POST.text.trim()].filter(Boolean).join('\n\n');
const hashtags = text => (text.match(/#[\p{L}\p{N}_]+/gu) || []).length;
const savePostText = debounce(() => call('update_settings', { post_title: POST.title, post_text: POST.text, post_auto: POST.auto }), 500);

function setPostText(title, text, auto = POST.auto) {
  Object.assign(POST, { title, text, auto });
  savePostText();
  if (S.ui.postPanel) S.ui.postPanel.sync();
  if (S.view === 'exports') { renderPostCaption(); renderToolbar(); }
}

// ---------------------------------------------------------------------------
// The panel in the inspector. It stays the same element, so typing isn't interrupted when the photo list changes.
// ---------------------------------------------------------------------------
function postPanel() {
  if (S.ui.postPanel) { S.ui.postPanel.sync(); return S.ui.postPanel; }
  const title = h('input', { type: 'text', id: 'post-title', value: POST.title, placeholder: t('post_title'), maxlength: 200 });
  const text = h('textarea', { id: 'post-text', placeholder: t('post_text'), rows: 5 });
  const count = h('div', { class: 'post-count' }), who = h('div'), format = h('span', { class: 'lbl' });
  text.value = POST.text;
  const grow = () => { text.style.height = 'auto'; text.style.height = Math.min(320, text.scrollHeight) + 'px'; };
  const typed = () => setPostText(title.value, text.value);
  title.addEventListener('input', typed);
  title.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); text.focus(); } });
  text.addEventListener('input', () => { typed(); grow(); });
  const panel = section(t('post_section'), [
    h('div', { class: 'field' }, title),
    h('div', { class: 'field area' }, text),
    h('div', { class: 'post-foot' }, h('button', { class: 'btn ghost', id: 'cap-format', title: t('cap_tip'), onClick: e => captionMenu(e.currentTarget) }, icon('type'), format, icon('chevronDown')), count),
    h('div', { class: 'card' }, who),
  ]);
  panel.sync = () => {
    if (title.value !== POST.title) title.value = POST.title;
    if (text.value !== POST.text) {
      const typing = document.activeElement === text, at = [text.selectionStart, text.selectionEnd];
      text.value = POST.text;
      if (typing) text.setSelectionRange(...at);
      grow();
    }
    format.textContent = captionFormat() ? formatLabel(captionFormat()) : t('cap_none');
    const n = postCaption().length, tags = hashtags(postCaption());
    count.textContent = tags > HASHTAG_MAX ? t('post_tags_over', { n: tags, max: HASHTAG_MAX }) : `${n.toLocaleString()} / ${CAPTION_MAX.toLocaleString()}`;
    count.classList.toggle('over', n > CAPTION_MAX || tags > HASHTAG_MAX);
    who.replaceChildren(accountRow());
  };
  S.ui.postPanel = panel;
  panel.sync();
  requestAnimationFrame(grow);
  return panel;
}

function accountRow() {
  const account = S.instagram;
  if (!account) return navRow(t('ig_connect'), null, connectInstagram, { iconName: 'send' });
  const row = navRow('@' + account.username, t(account.expired ? 'ig_expired' : 'ig_connected'), e => showMenu(e.currentTarget, [
    { label: t('ig_reconnect'), icon: 'refresh', action: connectInstagram },
    { label: t('ig_disconnect'), icon: 'x', destructive: true, action: async () => { setAccount((await call('instagram', 'disconnect') || {}).account); } },
  ], { align: 'right' }), { iconName: 'send' });
  row.classList.toggle('expired', account.expired);
  return row;
}

function setAccount(account) {
  S.instagram = account || null;
  if (S.ui.postPanel) S.ui.postPanel.sync();
  if (S.view === 'exports') { S.ui.post = null; renderCanvas(); renderToolbar(); }      // the preview shows the account's name
}

// ---------------------------------------------------------------------------
// Connecting
// ---------------------------------------------------------------------------
/** Resolves to true once an account is connected. */
function connectInstagram() {
  return new Promise(resolve => {
    const field = (name, label, type = 'password') => h('div', { class: 'field' }, h('input', { type, name, placeholder: label, title: label, spellcheck: 'false', autocomplete: 'off' }));
    const link = (label, page) => h('button', { class: 'btn ghost', type: 'button', onClick: () => call('instagram', 'open', page) }, icon('external'), label);
    const step = (n, title, body, ...rest) => h('div', { class: 'connect-step' }, h('span', { class: 'n' }, n), h('div', null, h('div', { class: 't' }, title), h('div', { class: 'd' }, body), rest));
    const note = h('div', { class: 'connect-note', role: 'alert' }), go = h('button', { class: 'btn primary', onClick: () => submit() }, t('ig_connect_go'));
    const scrim = h('div', { class: 'scrim' }), box = h('div', { class: 'dialog connect', role: 'dialog' },
      h('div', { class: 'title' }, t('ig_connect')), h('div', { class: 'msg' }, t('ig_intro')),
      step(1, t('ig_step1'), t('ig_step1_d'), link(t('ig_how'), 'professional')),
      step(2, t('ig_step2'), t('ig_step2_d'), link(t('ig_register'), 'register')),
      step(3, t('ig_step3'), t('ig_step3_d'), link(t('ig_open_meta'), 'meta')),
      step(4, t('ig_step4'), t('ig_step4_d'), link(t('ig_open_business'), 'business')),
      step(5, t('ig_step5'), t('ig_step5_d'), link(t('ig_open_meta'), 'meta'), link(t('ig_guide'), 'guide'), field('token', t('ig_token'))),
      step(6, t('ig_step6'), t('ig_step6_d'), link(t('ig_signup'), 'signup'), link(t('ig_open_keys'), 'cloudinary'), field('cloud', t('ig_cloud'), 'text'), field('key', t('ig_key'), 'text'), field('secret', t('ig_secret'))),
      note, h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => finish(false) }, t('cancel')), go));
    const inputs = Object.fromEntries([...box.querySelectorAll('input')].map(i => [i.name, i]));
    // Cloudinary also offers all three in one line: cloudinary://key:secret@cloud
    box.addEventListener('input', e => {
      const all = /cloudinary:\/\/(\d+):([^@\s]+)@([\w-]+)/.exec(e.target.value);
      if (all) [inputs.key.value, inputs.secret.value, inputs.cloud.value] = all.slice(1);
      if (all && e.target === inputs.token) inputs.token.value = '';
    });
    let working = false;
    const finish = ok => { if (working) return; leave(scrim); leave(box); popOverlay(entry); resolve(ok); };
    const submit = async () => {
      if (working) return;
      const missing = Object.values(inputs).find(i => !i.value.trim());
      if (missing) { missing.focus(); note.textContent = t('ig_missing'); return; }
      working = go.disabled = true;
      note.textContent = '';
      go.textContent = t('ig_connecting');
      const res = await call('instagram', 'connect', Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value]))) || {};
      working = go.disabled = false;
      go.textContent = t('ig_connect_go');
      if (!res.account) { note.textContent = res.error || t('ig_failed'); return; }
      setAccount(res.account);
      toast(t('ig_done', { name: res.account.username }));
      finish(true);
    };
    const entry = { onKey: e => { if (e.key === 'Escape') { e.preventDefault(); finish(false); } else if (e.key === 'Enter' && e.target.tagName === 'INPUT' && !e.isComposing) { e.preventDefault(); submit(); } } };
    pushOverlay(entry);
    $('#overlay-root').append(scrim, box);
    inputs.token.focus({ preventScroll: true });
  });
}

// ---------------------------------------------------------------------------
// Uploading
// ---------------------------------------------------------------------------
function uploadActions() {
  if (S.task && S.task.kind === 'publish') return exportProgressButton(() => call('cancel_task'));
  const n = lineupItems().length, caption = postCaption();
  const why = !n ? t('upload_none') : n > LINEUP_MAX ? t('lineup_too_many', { max: LINEUP_MAX })
    : caption.length > CAPTION_MAX || hashtags(caption) > HASHTAG_MAX ? t('upload_too_long') : '';
  return [h('button', { id: 'upload-btn', class: 'btn primary', disabled: !!why || !!S.task, title: why || `${t('upload_tip')} (Ctrl+Enter)`, onClick: uploadPost },
    h('span', { class: 'lbl' }, icon('send'), n ? t('upload_n', { n }) : t('upload')))];
}

async function uploadPost() {
  const items = lineupItems(), caption = postCaption(), names = items.map(i => i.name), n = items.length;
  if (S.view !== 'exports' || !n || n > LINEUP_MAX || caption.length > CAPTION_MAX || hashtags(caption) > HASHTAG_MAX) return;
  if (S.task) { toast(t('busy'), { kind: 'info' }); return; }
  if (!S.instagram || S.instagram.expired) {
    const choice = await confirmDialog({ title: t(S.instagram ? 'ig_expired_title' : 'upload_connect_title'), message: t('upload_connect_msg'), confirm: t('ig_connect_go'), alt: t('upload_by_hand') });
    if (choice === 'alt') await postByHand(names, caption);
    if (choice !== true || !await connectInstagram()) return;
  }
  const before = (S.settings.posted || []).find(p => p.names.some(name => names.includes(name)));
  const again = before ? t('upload_again', { date: new Date(before.at * 1000).toLocaleDateString(S.settings.app_language === 'JP' ? 'ja' : 'en', { day: 'numeric', month: 'long' }) }) + '\n\n' : '';
  const sure = await confirmDialog({ title: tn('upload_ask', n, { name: S.instagram.username }), message: again + (caption || t('upload_no_text')), confirm: t('upload_post') });
  if (!sure || S.task) return;
  const res = await call('publish', names, caption);
  if (!res) return;
  if (res.busy || res.error) { toast(res.busy ? t('busy') : t('error_' + res.error), { kind: res.busy ? 'info' : 'error' }); return; }
  S.task = { kind: 'publish', done: 0, total: n, fraction: 0, name: '' };
  renderToolbar();
}

/** The end of an upload (from the "task" event). */
function uploadDone(p) {
  const r = p.result || { failed: p.error };
  if (r.stopped) { toast(t('upload_stopped'), { kind: 'info' }); return; }
  if (r.failed) {
    if (r.reconnect && S.instagram) setAccount({ ...S.instagram, expired: true });
    confirmDialog({ title: t('upload_failed'), message: r.failed, confirm: r.reconnect ? t('ig_reconnect') : t('ok'), cancel: r.reconnect ? t('cancel') : null })
      .then(ok => { if (ok && r.reconnect) connectInstagram(); });
    return;
  }
  // What is posted leaves the line-up (Ctrl+Z brings it back), and the next post starts with an empty page.
  S.settings.posted = r.posted;
  if (postCaption() === r.caption) setPostText('', '', '');
  setLineup(S.lineup.filter(name => !r.names.includes(name)));
  toast(tn('upload_done', r.names.length), { timeout: 8000, action: r.link ? { label: t('view'), fn: () => call('instagram', 'open', r.link) } : null });
  if (r.left) toast(tn('upload_left', r.left), { kind: 'info', timeout: 8000, action: { label: t('ig_open_cloudinary'), fn: () => call('instagram', 'open', 'cloudinary') } });
}

/** Without a connection: numbered copies in a folder, the text on the clipboard, and Instagram in the browser. */
async function postByHand(names, caption) {
  const copied = !caption || await navigator.clipboard.writeText(caption).then(() => true, () => false);
  const res = await call('save_lineup', names);
  if (!res) return;
  if (res.failures.length) { confirmDialog({ title: tn('n_failed', res.failures.length), message: res.failures.slice(0, 8).join('\n'), cancel: null }); return; }
  await call('instagram', 'open', 'web');
  await call('open_file', res.folder);
  toast(t(caption && copied ? 'upload_hand_text' : 'upload_hand'), { kind: 'info', timeout: 12000 });
}
