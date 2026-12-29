'use strict';
/* The canvas in Staging: the line-up as an Instagram-style post. Photos push sideways with the arrows,
   a drag, a trackpad swipe or the keyboard. Every photo is cropped to the first one's shape, as in a
   real carousel. A photo that isn't picked yet (or a multi-selection) is shown as a post of its own. */

const POST_RATIOS = [4 / 5, 1.91];   // tallest and widest shapes Instagram's API takes (SHAPES in instagram.py cuts the same way)
const POST_CHROME = 100;             // header + action row (px)
const POST_CAPTION = 74;             // the text below, when there is one (px)
const POST_GIVE = 36;                // how far the first and last photo can be pulled past the end (px)
const photoRatios = new Map();       // thumb url -> width / height

const postObserver = new ResizeObserver(() => layoutPost());

/** What the post shows: { items, index, picked }. */
function postContent() {
  const cur = currentItem('exports'), line = lineupItems();
  if (!cur || lineupNumber(cur.name)) {
    const index = cur ? line.findIndex(i => i.path === cur.path) : Math.min((S.ui.post || {}).index || 0, line.length - 1);
    return { items: line, index: Math.max(0, index), picked: true };
  }
  const byPath = new Map(S.lists.exports.map(i => [i.path, i]));
  const items = [...S.sel.exports].map(p => byPath.get(p)).filter(Boolean);
  return { items, index: Math.max(0, items.indexOf(cur)), picked: false };
}

function ensurePost() {
  const canvas = $('#canvas');
  let post = S.ui.post;
  if (post && canvas.contains(post.root)) return post;
  unmountStage();
  canvas.dataset.page = '';
  const track = h('div', { class: 'post-track' });
  const counter = h('div', { class: 'post-counter' });
  const prev = h('button', { class: 'post-nav prev', title: `${t('prev')} ([)`, onClick: () => stepPost(-1) }, icon('chevronLeft'));
  const next = h('button', { class: 'post-nav next', title: `${t('next')} (])`, onClick: () => stepPost(1) }, icon('chevronRight'));
  const view = h('div', { class: 'post-view' }, track, counter, prev, next);
  const name = S.instagram ? h('span', { class: 'post-name' }, S.instagram.username) : h('input', { class: 'post-name', type: 'text', value: S.settings.ig_name, placeholder: t('post_name'), title: t('post_name_tip'), spellcheck: 'false', maxlength: 30 });
  name.addEventListener('change', async () => {
    await setSetting({ ig_name: name.value }, { rerender: false, preview: false });
    name.value = S.settings.ig_name;    // cleaned up by Python
    renderPostCaption();
  });
  name.addEventListener('keydown', e => { if (e.key === 'Enter') name.blur(); });
  const caption = h('div', { class: 'post-caption' });
  const side = h('div', { class: 'post-side' }), dots = h('div', { class: 'post-dots' });
  const card = h('div', { class: 'post' },
    h('div', { class: 'post-head' }, h('div', { class: 'post-avatar' }, icon('aperture')), name, side),
    view,
    h('div', { class: 'post-actions', 'aria-hidden': 'true' }, icon('heart'), icon('comment'), icon('repost'), icon('send'), dots, icon('bookmark', 'end')),
    caption);
  const root = h('div', { class: 'post-stage' }, card);
  canvas.replaceChildren(root);
  post = S.ui.post = { root, card, view, track, counter, prev, next, side, dots, caption, slides: [], items: [], index: 0, sig: '' };
  bindSwipe(post);
  view.addEventListener('dblclick', e => {
    if (e.target.closest('button')) return;
    const { items, index } = postContent();
    if (items[index]) openViewer('exports', items[index].path, items);
  });
  postObserver.disconnect();
  postObserver.observe(root);
  renderPostCaption();
  return post;
}

function renderPost() {
  const post = ensurePost(), { items, index, picked } = postContent();
  const sig = items.map(i => i.view).join('|');
  const moved = sig !== post.sig;
  if (moved) {
    // Keep slides that are still in the post, so reordering doesn't reload anything.
    const old = new Map(post.slides.map(s => [s.item.view, s]));
    post.slides = items.map(item => old.get(item.view) || makeSlide(item));
    post.track.replaceChildren(...post.slides.map(s => s.el));
    post.sig = sig;
  }
  post.items = items;
  post.picked = picked;
  // Moving through the post pushes; a different post, or a new order around the same photo, just appears.
  placePost(post, index, !moved);
  layoutPost();
  const n = items.length;
  post.counter.textContent = `${index + 1}/${n}`;
  post.counter.classList.toggle('hidden', n < 2);
  post.prev.classList.toggle('hidden', index === 0);
  post.next.classList.toggle('hidden', index >= n - 1);
  fill(post.dots, n > 1 ? items.map((_, i) => {
    const d = Math.abs(i - index);
    return h('i', { class: i === index ? 'on' : d > 4 ? 'far' : d > 2 ? 'small' : '' });
  }) : null);
  post.view.title = items[index].name;
  fill(post.side, picked ? icon('more')
    : h('button', { class: 'btn tint', title: 'P', onClick: () => togglePicked(items.map(i => i.name)) }, icon('plus'), t('lineup_add')));
}

/** The title and description, the way Instagram shows them: after the name, and cut off when long. */
function renderPostCaption() {
  const post = S.ui.post, text = postCaption();
  if (!post) return;
  post.caption.classList.toggle('hidden', !text);
  fill(post.caption, h('b', null, (S.instagram && S.instagram.username) || S.settings.ig_name || t('post_name')), ' ', text);
  layoutPost();
}

function makeSlide(item) {
  const thumb = h('img', { alt: '', draggable: false });
  const slide = { item, el: h('div', { class: 'post-slide' }, thumb), loaded: false };
  thumb.addEventListener('load', () => { photoRatios.set(item.thumb, thumb.naturalWidth / thumb.naturalHeight); layoutPost(); });
  thumb.src = item.thumb;
  return slide;
}

/** The sharp image takes the thumbnail's place once decoded. */
function loadSlide(slide) {
  if (!slide || slide.loaded) return;
  slide.loaded = true;
  const img = new Image();
  img.alt = '';
  img.draggable = false;
  img.src = stageViewUrl(slide.item.view);
  img.decode().then(() => slide.el.replaceChildren(img), () => {});   // alone: a thumbnail underneath shows at the edges while moving
}

function placePost(post, index, animate) {
  post.index = index;
  post.track.classList.toggle('still', !animate);
  post.track.style.transform = `translateX(${-index * 100}%)`;
  if (!animate) post.track.getBoundingClientRect();    // apply before transitions come back
  post.track.classList.remove('still');
  for (const i of [index, index + 1, index - 1]) loadSlide(post.slides[i]);
}

function layoutPost() {
  const post = S.ui.post;
  if (!post || !post.root.isConnected || !post.items.length) return;
  const ratio = clamp(photoRatios.get(post.items[0].thumb) || 4 / 5, ...POST_RATIOS);
  const r = post.root.getBoundingClientRect();
  const w = Math.max(180, Math.floor(Math.min(640, r.width - 32, (r.height - POST_CHROME - (postCaption() ? POST_CAPTION : 0) - 16) * ratio)));
  post.card.style.width = w + 'px';
  post.view.style.height = Math.round(w / ratio) + 'px';
}

function stepPost(delta) {
  const post = S.ui.post;
  if (!post || !post.root.isConnected) return;
  const to = clamp(post.index + delta, 0, post.items.length - 1), item = post.items[to];
  if (to === post.index) { placePost(post, to, true); return; }   // springs back
  if (post.picked) S.sel.exports = new Set([item.path]);          // otherwise the selection is the post: keep it
  S.focus.exports = S.anchor.exports = item.path;
  selectionChanged();
  revealPath(item.path);
  const el = lineupEls.get(item.name);
  if (el) el.scrollIntoView({ inline: 'nearest', block: 'nearest', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
}

function bindSwipe(post) {
  const { view, track } = post;
  view.addEventListener('pointerdown', down => {
    if (down.button !== 0 || down.target.closest('button')) return;
    const width = view.clientWidth, x0 = down.clientX;
    let trail = [{ x: x0, t: down.timeStamp }];     // the last moments of the drag, for its speed at release
    // Grab the photo where it is, even halfway through a push.
    const grabbed = new DOMMatrix(getComputedStyle(track).transform).m41 + post.index * width;
    let dx = 0, moving = false, frame = 0;
    const follow = () => {
      frame = 0;
      let shift = grabbed + dx;
      // Nothing further this way: the photo gives a little and holds.
      if ((post.index === 0 && shift > 0) || (post.index === post.items.length - 1 && shift < 0)) shift = Math.sign(shift) * POST_GIVE * (1 - Math.exp(-Math.abs(shift) / 120));
      track.classList.add('still');
      track.style.transform = `translateX(${Math.round(-post.index * width + shift)}px)`;
    };
    const move = e => {
      dx = e.clientX - x0;
      trail = [...trail.filter(p => e.timeStamp - p.t < 100), { x: e.clientX, t: e.timeStamp }];
      if (!moving && Math.abs(dx) < 4) return;
      moving = true;
      if (!frame) frame = requestAnimationFrame(follow);      // a fast mouse reports several moves per frame
    };
    const end = e => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      cancelAnimationFrame(frame);
      if (!moving) return;
      track.classList.remove('still');
      const recent = trail.filter(p => e.timeStamp - p.t < 100);
      const speed = recent.length > 1 ? (e.clientX - recent[0].x) / Math.max(1, e.timeStamp - recent[0].t) : 0;   // px per ms
      const flick = Math.abs(speed) > 0.3 && Math.abs(dx) > 12 && speed * dx > 0;
      const far = Math.abs(dx) > width * 0.25 && speed * dx >= 0;      // unless it was being pulled back
      stepPost(e.type === 'pointerup' && (flick || far) ? (dx < 0 ? 1 : -1) : 0);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
  });
  // Trackpad: one photo per swipe. Its momentum keeps sending events, so wait for a pause before the next.
  let last = 0, sum = 0, used = false;
  view.addEventListener('wheel', e => {
    const d = e.shiftKey && !e.deltaX ? e.deltaY : e.deltaX;
    if (Math.abs(d) <= Math.abs(e.shiftKey ? 0 : e.deltaY)) return;
    e.preventDefault();
    if (e.timeStamp - last > 140) { sum = 0; used = false; }
    last = e.timeStamp;
    sum += d;
    if (!used && Math.abs(sum) > 30) { used = true; stepPost(sum > 0 ? 1 : -1); }
  }, { passive: false });
}
