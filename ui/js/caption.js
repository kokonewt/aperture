'use strict';
/* Caption formats: text that writes itself into the description of every new post, with the camera and lens read
   from the photos. POST.auto holds what the format wrote, word for word. As long as that is still in the description
   it follows the photos; everything typed around it stays, and once it has been edited it is left alone. */

const GEAR_TOKEN = /(#?)\{(camera|lens)\}/gi;
const CAPTION_FORMATS_MAX = 20;                  // as in core.py
let gearLine = null, gearRun = 0;                // the photos last asked about, and a number for the latest question
let lineupGear = { camera: [], lens: [] };       // [as recorded, as people usually write it]

const captionFormat = () => S.settings.caption_formats[S.settings.caption_format] || null;
const writtenAs = ([recorded, usual], names) => names[recorded] || usual;

/** NikonZ50II -> #nikonZ50II */
function hashtagOf(name) {
  const tag = name.replace(/[^\p{L}\p{M}\p{N}_]+/gu, '');
  return '#' + (/^\p{Lu}(?!\p{Lu})/u.test(tag) ? tag[0].toLowerCase() + tag.slice(1) : tag);
}

/** The format's text for these photos. A line about something the photos don't say is left out. */
function fillFormat(text, gear, names = S.settings.gear_names) {
  let left = false;
  const lines = text.split('\n').flatMap(line => {
    const alone = /^\s*\{(camera|lens)\}\s*$/i.test(line);
    let unknown = false;
    const out = line.replace(GEAR_TOKEN, (_, tag, kind) => {
      const list = gear[kind.toLowerCase()].map(item => writtenAs(item, names));
      if (tag) return list.map(hashtagOf).join(' ');
      if (!list.length) unknown = true;
      return list.join(alone ? '\n' : ' & ');
    });
    if (!unknown && (out.trim() || !line.trim())) return [out];
    left = true;
    return [];
  }).join('\n').trim();
  return left ? lines.replace(/\n{3,}/g, '\n\n') : lines;
}

/** The other way round: a written text becomes a format. How the camera and lens are spelled in it is noted in names. */
function formatFrom(text, gear, names) {
  const letters = /[^\p{L}\p{N}]+/gu, gap = '[^\\p{L}\\p{N}#\\n]*';
  for (const kind of ['lens', 'camera']) for (const item of gear[kind]) {
    // As written before, as people usually write it, or that without the maker. Capitals, spaces and signs may differ.
    for (const name of [writtenAs(item, names), item[1], item[1].replace(/^\S+\s+(?=.*\d)/, '')]) {
      const chars = [...name.replace(letters, '')].join(gap), before = text;
      if (chars) text = text.replace(new RegExp(`(?<![\\p{L}\\p{N}#])${chars}(?:\\.0)?(?![\\p{L}\\p{N}]|\\.\\d)`, 'giu'), found => { names[item[0]] = found; return `{${kind}}`; });
      if (text !== before) break;
    }
    text = text.replace(/#[\p{L}\p{M}\p{N}_]+/gu, tag => tag === hashtagOf(writtenAs(item, names)) ? `#{${kind}}` : tag);
  }
  return text;
}

const formatLabel = f => f.name || (f.text.split('\n').find(line => line.trim()) || '').replace(GEAR_TOKEN, (_, tag, kind) => tag + t('cap_' + kind.toLowerCase())).trim();

// ---------------------------------------------------------------------------
// Filling in
// ---------------------------------------------------------------------------
/** After every change of the line-up. force: also when the text from the format was edited or deleted. */
async function fillCaption(force = false) {
  const names = lineupItems().map(i => i.name), line = names.join('|');
  if (line === gearLine && !force) return;
  gearLine = line;
  const run = ++gearRun;
  if (!names.length) {                           // the next post starts afresh, unless something was written for it
    lineupGear = { camera: [], lens: [] };
    if (POST.auto && [POST.auto, ''].includes(POST.text.trim())) setPostText(POST.title, '', '');
    return;
  }
  const gear = await call('photo_gear', names);
  if (run !== gearRun || !gear) return;
  lineupGear = gear;
  placeCaption(force);
}

function placeCaption(force = false) {
  if (!lineupItems().length) return;
  const format = captionFormat(), next = format ? fillFormat(format.text, lineupGear) : '', { text, auto } = POST;
  let out = text;
  if (auto && text.includes(auto)) out = text.replace(auto, () => next);
  else if (next && (force || !auto)) out = [text.trim(), next].filter(Boolean).join('\n\n');
  else if (!force) return;
  if (!next && out !== text) out = out.replace(/\n{3,}/g, '\n\n').trim();
  if (out !== text || next !== auto) setPostText(POST.title, out, next);
}

async function setCaptionFormats(patch) {
  await setSetting(patch, { rerender: false, preview: false });
  if (S.ui.postPanel) S.ui.postPanel.sync();
}

function captionMenu(anchor) {
  const { caption_formats: formats, caption_format: chosen } = S.settings, written = POST.text.trim() && POST.text.trim() !== POST.auto;
  const choose = async i => { await setCaptionFormats({ caption_format: i }); fillCaption(true); };
  showMenu(anchor, [
    ...formats.map((f, i) => ({ label: formatLabel(f), checked: i === chosen, action: () => { choose(i); } })),
    { label: t('cap_none'), checked: chosen < 0, action: () => { choose(-1); } },
    'sep',
    chosen >= 0 && { label: t('cap_edit'), icon: 'type', action: () => editFormat(chosen) },
    formats.length < CAPTION_FORMATS_MAX && { label: t(written ? 'cap_save' : 'cap_new'), icon: 'plus', action: () => editFormat() },
  ].filter(Boolean), { header: t('cap_menu') });
}

// ---------------------------------------------------------------------------
// Making and changing a format
// ---------------------------------------------------------------------------
/** index: the format to change. Without one, a new format starts from what is in the description now. */
function editFormat(index = -1) {
  const formats = S.settings.caption_formats, old = formats[index], names = { ...S.settings.gear_names };
  const written = !old && POST.text.trim() !== POST.auto ? POST.text.trim() : '';
  const name = h('input', { type: 'text', maxlength: 60, spellcheck: 'false', value: old ? old.name : '' });
  const text = h('textarea', { rows: 5, maxlength: 2000, spellcheck: 'false', 'aria-label': t('cap_title') });
  text.value = old ? old.text : formatFrom(written, lineupGear, names);
  const preview = h('div', { class: 'cap-preview' }), rows = h('div', { class: 'card' }), gearBox = h('div', { class: 'hidden' }, h('div', { class: 'cap-label' }, t('cap_gear')), rows);
  let gear = lineupGear;
  const sync = () => {
    // Without photos in the line-up, the latest photo's camera and lens stand in.
    const shown = { camera: lineupGear.camera.length ? lineupGear.camera : gear.camera.slice(0, 1), lens: lineupGear.lens.length ? lineupGear.lens : gear.lens.slice(0, 1) };
    preview.textContent = fillFormat(text.value, shown, names) || t('cap_preview_empty');
    name.placeholder = formatLabel({ name: '', text: text.value }) || t('cap_name');
  };
  const insert = token => { text.focus(); text.setRangeText(token, text.selectionStart, text.selectionEnd, 'end'); sync(); };
  const chip = (label, token) => h('button', { class: 'chip', type: 'button', onClick: () => insert(token) }, icon('plus'), label);
  const showGear = () => {
    fill(rows, [...gear.camera, ...gear.lens].map(item => {
      const input = h('input', { type: 'text', maxlength: 80, spellcheck: 'false', value: names[item[0]] || '', placeholder: item[1], 'aria-label': item[0] });
      input.addEventListener('input', () => { if (input.value.trim()) names[item[0]] = input.value.trim(); else delete names[item[0]]; sync(); });
      return h('div', { class: 'cap-gear' }, h('span', { title: item[0] }, item[0]), input);
    }));
    gearBox.classList.toggle('hidden', !rows.childElementCount);
    sync();
  };
  const scrim = h('div', { class: 'scrim' }), box = h('div', { class: 'dialog cap', role: 'dialog' },
    h('div', { class: 'title' }, t('cap_title')), h('div', { class: 'msg' }, t('cap_msg')),
    h('div', { class: 'field area' }, text),
    h('div', { class: 'chips' }, chip(t('cap_camera'), '{camera}'), chip(t('cap_lens'), '{lens}'), chip('#' + t('cap_camera'), '#{camera}')),
    h('div', { class: 'cap-label' }, t('cap_preview')), preview, gearBox,
    h('div', { class: 'cap-label' }, t('cap_name')), h('div', { class: 'field' }, name),
    h('div', { class: 'actions' }, old ? h('button', { class: 'btn danger cap-delete', onClick: () => remove() }, t('delete')) : null,
      h('button', { class: 'btn', onClick: () => close() }, t('cancel')), h('button', { class: 'btn primary', onClick: () => save() }, t('save'))));
  const close = () => { leave(scrim); leave(box); popOverlay(entry); };
  const save = async () => {
    const entered = { name: name.value.trim(), text: text.value.trim() };
    if (!entered.text) { text.focus(); return; }
    close();
    await setCaptionFormats({ caption_formats: old ? formats.with(index, entered) : [...formats, entered], caption_format: old ? index : formats.length, gear_names: names });
    const filled = fillFormat(entered.text, lineupGear);
    if (written && filled && POST.text.includes(filled)) setPostText(POST.title, POST.text, filled);    // made from the description: that part now belongs to the format
    else if (!written) placeCaption(!old);
  };
  const remove = async () => {
    const before = { caption_formats: formats, caption_format: index }, rest = formats.filter((_, i) => i !== index);
    close();
    await setCaptionFormats({ caption_formats: rest, caption_format: rest.length ? 0 : -1 });
    placeCaption();
    toast(t('cap_deleted'), { action: { label: t('undo'), fn: async () => { await setCaptionFormats(before); placeCaption(); } } });
  };
  const entry = { onKey: e => {
    if (e.key === 'Escape') { e.preventDefault(); close(); }
    else if (e.key === 'Enter' && !e.isComposing && (e.ctrlKey || e.target.tagName === 'INPUT')) { e.preventDefault(); save(); }
  } };
  text.addEventListener('input', sync);
  pushOverlay(entry);
  $('#overlay-root').append(scrim, box);
  showGear();
  text.focus({ preventScroll: true });
  // The names of everything used lately, not only of what is in the line-up.
  call('photo_gear', [...lineupItems(), ...(S.lists.exports || []).slice(0, 40)].map(i => i.name)).then(all => { if (all && box.isConnected) { gear = all; showGear(); } });
}
