'use strict';
/* Reusable controls and overlays. */

// ---------------------------------------------------------------------------
// Segmented control: the thumb slides between options. el.setValue(v) updates in place.
// ---------------------------------------------------------------------------
function segmented(options, value, onChange, cls = '') {
  const thumb = h('div', { class: 'seg-thumb' });
  const buttons = options.map(o => h('button', { title: o.title || null, dataset: { value: String(o.value) } },
    o.icon ? icon(o.icon) : null, o.label));
  const el = h('div', { class: 'seg ' + cls, role: 'tablist' }, thumb, buttons);
  const n = options.length;
  thumb.style.width = `calc((100% - 4px) / ${n})`;
  let current = value;
  el.setValue = v => {
    current = v;
    const idx = Math.max(0, options.findIndex(o => o.value === v));
    thumb.style.transform = `translateX(${idx * 100}%)`;
    buttons.forEach((b, i) => b.classList.toggle('on', i === idx));
  };
  buttons.forEach((b, i) => b.addEventListener('click', () => {
    const v = options[i].value;
    if (v === current) return;
    el.setValue(v);
    onChange(v);
  }));
  el.setValue(value);
  return el;
}

// ---------------------------------------------------------------------------
// Rows and sections
// ---------------------------------------------------------------------------
function section(title, children, { aside = null, foot = null, cls = '' } = {}) {
  return h('div', { class: 'sec ' + cls },
    title ? h('div', { class: 'sec-title' }, title, aside ? h('span', { class: 'aside' }, aside) : null) : null,
    children,
    foot ? h('div', { class: 'sec-foot' }, foot) : null);
}

function switchRow(label, checked, onChange, sub) {
  const input = h('input', { type: 'checkbox', checked, onChange: e => onChange(e.target.checked) });
  return h('label', { class: 'row tappable' }, h('span', { class: 'label' }, label, sub ? h('span', { class: 'sub' }, sub) : null),
    h('span', { class: 'switch' }, input, h('span', { class: 'track' }), h('span', { class: 'knob' })));
}

/** onScrub runs on every movement, onCommit once on release. el.setNote(text, dim) explains a slider that has no (more) effect. */
function sliderRow(label, value, min, max, step, onCommit, { unit = '%', onScrub = null } = {}) {
  const num = h('span', { class: 'num' }, `${Number(value).toFixed(1)}${unit}`);
  const input = h('input', { class: 'slider', type: 'range', min, max, step, value });
  const paint = () => {
    input.style.setProperty('--pct', `${((input.value - min) / (max - min)) * 100}%`);
    num.textContent = `${Number(input.value).toFixed(1)}${unit}`;
  };
  input.addEventListener('input', () => { paint(); if (onScrub) onScrub(Number(input.value)); });
  input.addEventListener('change', () => onCommit(Number(input.value)));
  paint();
  const note = h('div', { class: 'slider-note' });
  const el = h('div', { class: 'row stack' }, h('div', { class: 'slider-line' }, h('span', null, label), num), input, note);
  el.setNote = (text, dim = false) => { note.textContent = text || ''; el.classList.toggle('dim', dim); };
  return el;
}

function navRow(label, value, onClick, { valueStyle = null, iconName = null } = {}) {
  return h('div', { class: 'row tappable', onClick },
    iconName ? icon(iconName) : null,
    h('span', { class: 'label' }, label),
    value != null ? h('span', { class: 'value', style: valueStyle }, value) : null, icon('chevronRight', 'chev'));
}

/** Content that slides open/closed (height animates from 0fr to 1fr). */
function reveal(open, ...children) {
  return h('div', { class: 'reveal' + (open ? ' open' : '') }, h('div', null, children));
}

/** A titled disclosure whose open state survives re-renders (keyed in S.ui.disc). */
function disclosure(key, title, ...children) {
  S.ui.disc = S.ui.disc || {};
  const el = h('div', { class: 'disc' + (S.ui.disc[key] ? ' open' : '') });
  const head = h('button', { class: 'disc-head', onClick: () => { S.ui.disc[key] = !S.ui.disc[key]; el.classList.toggle('open', S.ui.disc[key]); } },
    icon('chevronRight'), title);
  add(el, [head, h('div', { class: 'disc-body' }, h('div', null, children))]);
  return el;
}

/** Ratio options drawn as their actual shapes. */
function ratioPicker(value, onChange) {
  const shapes = { '4:5': [4, 5], '1.91:1': [1.91, 1], '16:9': [16, 9], '1:1': [1, 1] };
  const wrap = h('div', { class: 'ratios' });
  for (const r of S.ratios) {
    const [w, hgt] = shapes[r] || [1, 1];
    const scale = 24 / Math.max(w, hgt);
    const btn = h('button', { class: 'ratio' + (r === value ? ' on' : ''), title: r, dataset: { ratio: r } },
      h('div', { class: 'glyph-box' }, h('div', { class: 'glyph', style: { width: `${w * scale}px`, height: `${hgt * scale}px` } })),
      h('span', { class: 'rl' }, r));
    btn.addEventListener('click', () => {
      if (r === S.settings.ratio) return;
      wrap.querySelectorAll('.ratio').forEach(b => b.classList.toggle('on', b === btn));
      onChange(r);
    });
    wrap.append(btn);
  }
  return wrap;
}

// ---------------------------------------------------------------------------
// Overlays: dialog, menu, toast
// ---------------------------------------------------------------------------
function pushOverlay(entry) { S.overlays.push(entry); }
function popOverlay(entry) { S.overlays = S.overlays.filter(o => o !== entry); }

/** Resolves to true, false (cancelled) or, when there is a second choice (alt: a label), 'alt'. */
function confirmDialog({ title, message = '', confirm = t('ok'), cancel = t('cancel'), alt = null, destructive = false }) {
  return new Promise(resolve => {
    const scrim = h('div', { class: 'scrim' });
    const finish = value => { leave(scrim); leave(box); popOverlay(entry); resolve(value); };
    const buttons = [];
    if (cancel) buttons.push(h('button', { class: 'btn', onClick: () => finish(false) }, cancel));
    if (alt) buttons.push(h('button', { class: 'btn', onClick: () => finish('alt') }, alt));
    const okBtn = h('button', { class: 'btn ' + (destructive ? 'danger solid' : 'primary'), onClick: () => finish(true) }, confirm);
    buttons.push(okBtn);
    const box = h('div', { class: 'dialog', role: 'alertdialog' },
      h('div', { class: 'title' }, title), message ? h('div', { class: 'msg' }, message) : null,
      h('div', { class: 'actions' }, buttons));
    scrim.addEventListener('click', () => { if (cancel) finish(false); });
    const entry = {
      onKey: e => {
        if (e.key === 'Escape') { e.preventDefault(); finish(false); }
        else if (e.key === 'Enter') { e.preventDefault(); finish(true); }
      },
    };
    pushOverlay(entry);
    $('#overlay-root').append(scrim, box);
    okBtn.focus();
  });
}

/** Ask for a short text. option: a switch below it. Resolves to {text, option} or null. */
function promptDialog({ title, placeholder = '', confirm = t('save'), option = null }) {
  return new Promise(resolve => {
    const scrim = h('div', { class: 'scrim' }), input = h('input', { type: 'text', placeholder, maxlength: 60, spellcheck: 'false' });
    let on = false;
    const finish = ok => { const text = input.value.trim(); if (ok && !text) { input.focus(); return; } leave(scrim); leave(box); popOverlay(entry); resolve(ok ? { text, option: on } : null); };
    const box = h('div', { class: 'dialog', role: 'dialog' }, h('div', { class: 'title' }, title), h('div', { class: 'field' }, input),
      option ? h('div', { class: 'card dialog-option' }, switchRow(option, false, v => { on = v; })) : null,
      h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => finish(false) }, t('cancel')), h('button', { class: 'btn primary', onClick: () => finish(true) }, confirm)));
    scrim.addEventListener('click', () => finish(false));
    const entry = { onKey: e => { if (e.key === 'Escape') { e.preventDefault(); finish(false); } else if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); finish(true); } } };
    pushOverlay(entry);
    $('#overlay-root').append(scrim, box);
    input.focus();
  });
}

/** items: {label, icon, action, checked, disabled, destructive, keepOpen; onHover(on) while the pointer is over it; onRemove() adds an x}. */
function showMenu(anchor, items, { align = 'left', header = null, onClose = null } = {}) {
  closeMenus();
  const menu = h('div', { class: 'menu', role: 'menu' });
  const entry = { menu, onKey: e => { if (e.key === 'Escape') { e.preventDefault(); close(); } } };
  const close = () => { menu.remove(); popOverlay(entry); document.removeEventListener('pointerdown', outside, true); if (onClose) onClose(); };
  entry.close = close;
  const outside = e => { if (!menu.contains(e.target)) close(); };
  const fill = list => {
    menu.replaceChildren();
    if (header) menu.append(h('div', { class: 'menu-header' }, header));
    for (const item of list) {
      if (item === 'sep') { menu.append(h('div', { class: 'menu-sep' })); continue; }
      const el = h('div', { class: 'menu-item' + (item.destructive ? ' destructive' : '') + (item.disabled ? ' disabled' : ''), role: 'menuitem' },
        item.checked !== undefined ? h('span', { class: 'tick' }, item.checked ? icon('check') : null) : null,
        h('span', { class: 'lbl', style: item.style || null }, item.label),
        item.icon ? icon(item.icon, 'end') : null,
        item.onRemove ? h('button', { class: 'menu-x', title: t('delete'), onClick: e => { e.stopPropagation(); fill(item.onRemove()); } }, icon('x')) : null);
      if (item.onHover) { el.addEventListener('pointerenter', () => item.onHover(true)); el.addEventListener('pointerleave', () => item.onHover(false)); }
      el.addEventListener('click', () => {
        const next = item.action && item.action();
        if (item.keepOpen && Array.isArray(next)) fill(next);
        else close();
      });
      menu.append(el);
    }
  };
  fill(items);
  $('#overlay-root').append(menu);
  const r = anchor instanceof Element ? anchor.getBoundingClientRect() : { left: anchor.x, right: anchor.x, top: anchor.y, bottom: anchor.y };
  const mw = menu.offsetWidth, mh = menu.offsetHeight;
  let x = align === 'right' ? r.right - mw : r.left;
  let y = r.bottom + 6;
  let originY = 'top';
  if (y + mh > innerHeight - 8) { y = Math.max(8, r.top - mh - 6); originY = 'bottom'; }
  x = clamp(x, 8, innerWidth - mw - 8);
  menu.style.left = x + 'px';
  menu.style.top = y + 'px';
  menu.style.transformOrigin = `${align === 'right' ? 'right' : 'left'} ${originY}`;
  pushOverlay(entry);
  setTimeout(() => document.addEventListener('pointerdown', outside, true), 0);
}

function closeMenus() { for (const o of [...S.overlays]) if (o.menu) o.close(); }

function toast(text, { kind = 'success', action = null, iconName = null, timeout = 4000 } = {}) {
  const icons = { success: 'checkCircle', error: 'alert', info: 'info' };
  const el = h('div', { class: 'toast ' + kind, role: 'status' }, icon(iconName || icons[kind] || 'info'), h('span', null, text),
    action ? h('button', { class: 'btn', onClick: () => { action.fn(); dismiss(); } }, action.label) : null);
  const dismiss = () => leave(el, 200);
  const root = $('#toast-root');
  const live = [...root.children].filter(c => !c.classList.contains('out'));
  if (live.length >= 2) leave(live[0], 200);
  root.append(el);
  let timer = setTimeout(dismiss, action ? timeout + 2500 : timeout);
  el.addEventListener('mouseenter', () => clearTimeout(timer));
  el.addEventListener('mouseleave', () => { timer = setTimeout(dismiss, 1800); });
}
