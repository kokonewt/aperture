'use strict';
/* Print effects: exports come out of a printer, imports pass over a scanner bed, new photos develop.
   Everything here is decoration: it never blocks input or the work itself, any change to the
   canvas cancels it, and it is skipped under reduced motion or when switched off in Settings. */

const printFxOn = () => S.settings.print_effects !== false && !reducedMotion.matches && !document.hidden;

/** Wrap an async function so calls made while it runs collapse into one more run at the end. */
function latest(fn) {
  let running = false, again = false;
  return async () => {
    if (running) { again = true; return; }
    running = true;
    try { do { again = false; await fn(); } while (again); } finally { running = false; }
  };
}

// ---------------------------------------------------------------------------
// Printer (export)
// ---------------------------------------------------------------------------
let printJob = null;

/** Begin printing. src: the finished look if the canvas already shows it (one sheet); batches queue sheets as they finish. */
function startPrint(total, src) {
  cancelPrint();
  const st = S.ui.stage;
  if (!printFxOn() || !st || !st.w || !st.img || st.frame.style.visibility === 'hidden') return;
  const root = st.root.getBoundingClientRect(), f = st.frame.getBoundingClientRect();
  const box = { left: f.left - root.left, top: f.top - root.top, width: f.width, height: f.height };
  const slot = box.top - 6;
  const bay = h('div', { class: 'printer-bay', style: { top: slot + 'px' } });
  const headW = Math.min(root.width - 16, box.width + 56);
  const head = h('div', { class: 'printer-head', style: { top: slot - 20 + 'px', left: box.left + (box.width - headW) / 2 + 'px', width: headW + 'px' } },
    h('span', { class: 'led' }), h('span', { class: 'slot' }, h('span', { class: 'carriage' })));
  const job = { st, total, bay, head, box: { ...box, top: box.top - slot }, queue: [], sheets: [], done: false, ok: true, dead: false, ready: total === 1 && !!src };
  job.killed = new Promise(r => { job.kill = r; });
  job.ended = new Promise(r => { job.end = r; });
  printJob = job;
  st.root.append(bay, head);
  st.root.classList.add('printing');
  runPrint(job, src).finally(() => {
    bay.remove(); head.remove();
    if (printJob === job) { printJob = null; st.root.classList.remove('printing'); }
    job.end();
  });
}

function cancelPrint() {
  const job = printJob;
  if (!job) return;
  printJob = null;
  job.dead = true;
  job.bay.remove(); job.head.remove();
  job.st.root.classList.remove('printing');
  job.kill();
}

/** A finished export from Python, small enough to show. */
function queueSheet(url) {
  const job = printJob;
  if (!job || job.ready || !url) return;
  job.queue.push(url);
  if (job.wake) job.wake();
}

/** The export is over: resolves once the last sheet has landed (or at once when nothing is printing). */
async function finishPrint(ok) {
  const job = printJob;
  if (!job) return;
  job.done = true;
  job.ok = ok;
  if (job.wake) job.wake();
  if (!ok) cancelPrint();
  await Promise.race([job.ended, new Promise(r => setTimeout(r, 5000))]);   // e.g. minimised: animations stop
  if (printJob === job) cancelPrint();
}

const playIn = (job, el, frames, options) => Promise.race([el.animate(frames, { fill: 'both', ...options }).finished.catch(() => {}), job.killed]);

async function makeSheet(job, src) {
  const img = new Image();
  img.src = src;
  try { await img.decode(); } catch (e) { return null; }
  const b = job.box;
  return h('div', { class: 'print', style: { left: b.left + 'px', top: b.top + 'px', width: b.width + 'px', height: b.height + 'px' } }, img);
}

/** Paper advances in short line feeds, like a real printer. */
function feedFrames(distance, lines) {
  const frames = [{ transform: `translateY(${-distance}px)`, offset: 0, easing: 'ease-out' }];
  for (let i = 1; i <= lines; i++) {
    const y = -distance * (1 - i / lines);
    frames.push({ transform: `translateY(${y}px)`, offset: (i - 0.3) / lines, easing: 'linear' });
    frames.push({ transform: `translateY(${y}px)`, offset: i / lines, easing: 'ease-out' });
  }
  return frames;
}

async function runPrint(job, src) {
  const travel = job.box.top + job.box.height + 4;
  // The photo on the canvas goes in...
  const input = await makeSheet(job, job.st.img.src);
  if (job.dead) return;
  playIn(job, job.head, [{ transform: 'translateY(-16px)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 200, easing: 'ease-out' });
  if (input) {
    job.bay.append(input);
    await playIn(job, input, [{ transform: 'none' }, { transform: `translateY(${-travel}px)` }], { duration: 420, delay: 140, easing: 'cubic-bezier(.5, 0, .8, .6)' });
    input.remove();
  }
  if (job.ready) job.queue.push(src);
  // ...and prints come out.
  while (!job.dead) {
    if (job.queue.length > 2) job.queue.splice(0, job.queue.length - 2);   // rendering is faster than paper: skip ahead
    const next = job.queue.shift();
    if (!next) {
      if (job.done) break;
      await Promise.race([new Promise(r => { job.wake = r; }), job.killed]);
      continue;
    }
    const sheet = await makeSheet(job, next);
    if (job.dead) return;
    if (!sheet) continue;
    const under = job.sheets[job.sheets.length - 1];
    if (under) {
      const n = job.sheets.length, side = n % 2 ? 1 : -1;
      playIn(job, under, [{ transform: 'none' }, { transform: `translate(${side * (5 + n % 3 * 3)}px, ${4 + n % 2 * 4}px) rotate(${side * (1.2 + n % 3 * 0.7)}deg)` }], { duration: 260, easing: 'ease-out' });
    }
    job.bay.append(sheet);
    job.sheets.push(sheet);
    if (job.sheets.length > 4) job.sheets.shift().remove();
    job.head.classList.add('busy');
    const batch = job.total > 1;
    await playIn(job, sheet, feedFrames(travel, batch ? 5 : 11), { duration: batch ? (job.queue.length ? 420 : 700) : 1450 });
    job.head.classList.remove('busy');
  }
  if (job.dead) return;
  playIn(job, job.head, [{ transform: 'none', opacity: 1 }, { transform: 'translateY(-16px)', opacity: 0 }], { duration: 200, easing: 'ease-in' });
  await flyToExports(job);
}

/** The copies leave for Exports; the photo being edited stays on the canvas underneath. */
async function flyToExports(job) {
  const target = $('#rail .rail-item[data-view="exports"] svg.icon');
  if (!target || !job.sheets.length) return;
  const to = target.getBoundingClientRect(), origin = job.bay.getBoundingClientRect(), b = job.box;
  const flying = job.sheets.map(s => {
    const start = getComputedStyle(s).transform;
    const copy = h('div', { class: 'print flying', style: { left: origin.left + b.left + 'px', top: origin.top + b.top + 'px', width: b.width + 'px', height: b.height + 'px' } }, s.firstChild);
    return { copy, start: start === 'none' ? 'translate(0, 0)' : start };
  });
  const dx = to.left + to.width / 2 - (origin.left + b.left + b.width / 2);
  const dy = to.top + to.height / 2 - (origin.top + b.top + b.height / 2);
  const scale = to.width / Math.max(b.width, b.height);
  $('#overlay-root').append(...flying.map(x => x.copy));
  job.bay.replaceChildren();
  job.st.root.classList.remove('printing');
  await Promise.all(flying.map(({ copy, start }, i) => playIn(job, copy, [
    { transform: start, opacity: 1 },
    { transform: `translate(${dx}px, ${dy}px) scale(${scale})`, opacity: 0.5 },
  ], { duration: 560, delay: (flying.length - 1 - i) * 60, easing: 'cubic-bezier(.6, 0, .3, 1)' })));
  for (const { copy } of flying) copy.remove();
  if (!job.dead) nudgeRail('exports');
}

// ---------------------------------------------------------------------------
// Scanner bed (SD import): each copied photo is revealed by the passing light
// ---------------------------------------------------------------------------
function importProgress() {
  let live = S.ui.importLive;
  if (!live) {
    const photo = h('div', { class: 'scan-photo' }), light = h('div', { class: 'scan-light' });
    const name = h('span'), count = h('span', { class: 'mono' }), bar = h('div');
    live = S.ui.importLive = {
      photo, light, name, count, bar, bed: h('div', { class: 'scan-bed' }, photo, light), shown: '', want: '',
      root: h('div', { class: 'import-live' }, h('div', { class: 'task-line' }, name, count), h('div', { class: 'progress' }, bar)),
    };
    live.root.prepend(live.bed);
    live.scan = latest(() => scanPhoto(live));
  }
  const task = S.task, pct = Math.round((task.fraction || 0) * 100);
  live.name.textContent = task.name ? t('copying_name', { name: task.name }) : t('copying');
  live.count.textContent = `${Math.min(task.done + 1, task.total || 1)} / ${task.total || '?'} \u00b7 ${pct}%`;
  live.bar.style.width = pct + '%';
  if (task.photo && task.photo !== live.want) { live.want = task.photo; live.scan(); }
  return live.root;
}

async function scanPhoto(live) {
  const url = live.want;
  if (url === live.shown) return;
  live.shown = url;
  const img = new Image();
  img.src = url;
  try { await img.decode(); } catch (e) { return; }
  live.bed.classList.add('on');
  live.photo.append(img);
  if (printFxOn()) {
    const timing = { duration: 900, easing: 'linear' };
    live.light.animate([{ left: '0%', opacity: 1 }, { left: '100%', opacity: 1 }], timing);
    const pass = img.animate([{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0 0 0)' }], timing);
    await Promise.race([pass.finished.catch(() => {}), new Promise(r => setTimeout(r, 1500))]);
  }
  live.photo.replaceChildren(img);
}

// ---------------------------------------------------------------------------
// Developing: the image comes up on white paper (first photo of the session, new exports)
// ---------------------------------------------------------------------------
function develop(el, ms = 1700) {
  if (!printFxOn()) return;
  el.classList.add('develop');
  setTimeout(() => el.classList.remove('develop'), ms);
}

// ---------------------------------------------------------------------------
// Sample prints (Settings): a real photo rendered with the values under the sliders
// ---------------------------------------------------------------------------
function samplePhoto() {
  for (const v of ['edited', 'dropped', 'captures']) {
    const item = currentItem(v) || (S.lists[v] || [])[0];
    if (item) return item;
  }
  return null;
}

/** overrides: what the sample always shows, whatever the current settings are. Null without photos. */
function printSample(overrides) {
  const item = samplePhoto();
  if (!item) return null;
  const el = h('div', { class: 'row sample' });
  el.overrides = overrides;
  el.refresh = latest(async () => {
    const res = await call('render_sample', item.path, S.title, { ...renderValues(), compress: false, ...el.overrides });
    if (!res || !el.isConnected) return;
    const img = new Image();
    img.src = res.url;
    try { await img.decode(); } catch (e) { return; }
    el.replaceChildren(img);
  });
  S.ui.samples.push(el);
  requestAnimationFrame(() => el.refresh());
  return el;
}

function refreshSamples() {
  for (const el of S.ui.samples || []) if (el.isConnected) el.refresh();
}
