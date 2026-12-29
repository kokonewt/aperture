'use strict';
/* AI in Develop: getting the models (models.py) onto this PC, and AI Denoise (denoise.py).

   AI Denoise is one edit, ai_denoise: how much of the noise to take out, in percent; missing means off. Python takes all of it
   out of the sensor data, once per photo, and gl.js blends the result with the original, so the strength changes live. */

const AI_AMOUNT = 80;                            // where it starts: a little fine grain left looks more natural than none
const MODEL_WORDS = { subject: 'finder', denoise: 'denoiser' };        // what a model's strings start with

D.fetching = {};                                 // model name -> {percent, waiting} while it is being downloaded
D.calming = null;                                // {percent} while the noise of the photo on screen is being taken out
D.calmFailed = false;                            // it didn't work: don't try again by itself

// ---------------------------------------------------------------------------
// The models
// ---------------------------------------------------------------------------
/** Make sure a model is on this PC, asking before its one-time download. */
async function haveModel(name) {
  const state = await call('ai_model', name), words = MODEL_WORDS[name];
  if (!state || state.ready) return !!state;
  if (!state.downloading && !await confirmDialog({ title: t(words + '_title'), message: t(words + '_msg', { mb: state.mb }), confirm: t('model_get') })) return false;
  const job = D.fetching[name] = D.fetching[name] || { percent: 0, waiting: [] }, done = new Promise(resolve => job.waiting.push(resolve));
  if (!state.downloading) await call('ai_model', name, 'download');
  syncDevPanel();
  return done;
}

/** Progress of a download (event from Python). */
function modelEvent(p) {
  const job = D.fetching[p.name];
  if (!job) return;
  if (!p.done) { job.percent = p.percent; if (D.rows['model_' + p.name]) D.rows['model_' + p.name].sync(); return; }
  delete D.fetching[p.name];
  if (p.error) toast(t(MODEL_WORDS[p.name] + '_failed', { msg: p.error }), { kind: 'error' });
  for (const photo of [D.photo, D.full]) if (photo) photo.asked = false;
  D.calmFailed = false;
  syncDevPanel();
  drawSoon();
  job.waiting.slice(-1).forEach(resolve => resolve(!!p.ok));      // only what was asked for last
}

/** A line of text over a thin progress bar. state(): {percent, words}, or null to hide it. */
function progressLine(state, onCancel = null) {
  const bar = h('i'), words = h('span'), line = h('div', { class: 'progress-line hidden' },
    h('div', { class: 'slider-line' }, words, onCancel && h('button', { class: 'btn ghost icon', title: t('cancel'), onClick: onCancel }, icon('x'))), h('div', { class: 'progress-bar' }, bar));
  line.sync = () => {
    const now = state();
    line.classList.toggle('hidden', !now);
    if (now) { words.textContent = now.words; bar.style.transform = `scaleX(${now.percent / 100})`; }
  };
  return line;
}

function modelLine(name) {
  return (D.rows['model_' + name] = progressLine(() => {
    const job = D.fetching[name];
    return job && { percent: job.percent, words: t(MODEL_WORDS[name] + '_progress', { n: job.percent }) };
  }, () => call('ai_model', name, 'cancel')));
}

// ---------------------------------------------------------------------------
// AI Denoise
// ---------------------------------------------------------------------------
/** A photo's pixels without noise, or null when another photo is on screen by now. why: 'screen' or 'export'. */
async function fetchClean(path, size, why) {
  const res = await fetch(`${rawUrl(path, size)}&ai=${why}`);
  if (!res.ok) throw new Error(t('cannot_read'));
  if (!(res.headers.get('Content-Type') || '').includes('json')) return new Uint16Array(await res.arrayBuffer());
  const { error } = await res.json();
  if (error) throw new Error(t('denoise_failed', { msg: error }));
  return null;
}

/** Give a photo on the graphics card its pixels without noise, if some edits ask for them. */
function readyClean(path, photo, edits) {
  if (!edits.ai_denoise || photo.clean) return Promise.resolve();
  if (!photo.cleaning) {
    photo.cleaning = fetchClean(path, photo.size, 'screen').then(pixels => { if (pixels && !photo.gone && D.engine) D.engine.setClean(photo, pixels); })
      .finally(() => { photo.cleaning = null; });
  }
  return photo.cleaning;
}

/** The same for the photo on screen, without waiting: it is drawn again once its noise is gone. */
function wantClean(edits, ...photos) {
  if (!edits.ai_denoise || D.calmFailed) return;
  for (const photo of photos) {
    if (!photo || photo.clean || photo.askedClean) continue;
    const { path } = D, here = () => D.path === path && [D.photo, D.full].includes(photo);
    photo.askedClean = true;
    if (!D.calming) D.calming = { percent: 0 };
    devLoading(true);
    readyClean(path, photo, edits).catch(e => {
      if (!here() || D.calmFailed) return;
      D.calmFailed = true;
      toast(e.message, { kind: 'error', action: { label: t('try_again'), fn: async () => { if (await haveModel('denoise')) { D.calmFailed = false; drawSoon(); } } } });
    }).finally(() => {
      photo.askedClean = false;
      if (!here()) return;
      D.calming = null;
      devLoading(D.loadingFull);
      syncDevPanel();
      drawSoon();
    });
    syncDevPanel();
  }
}

/** Progress of it (event from Python). */
function calmEvent(p) {
  if (!D.calming || p.path !== D.path) return;
  D.calming.percent = p.percent;
  if (D.rows.calming) D.rows.calming.sync();
}

/** The switch, its strength, and what it is doing. It takes the place of the two noise sliders given to it. */
function denoiseControls(sliders) {
  const row = switchRow(t('dev_ai_denoise'), false, async on => {
    const { path } = D;
    if (on && (!await haveModel('denoise') || D.path !== path)) { row.sync(); return; }       // (another photo by now: leave that one alone)
    if (!D.info) return;
    if (on) D.edits.ai_denoise = AI_AMOUNT; else delete D.edits.ai_denoise;
    D.calmFailed = false;
    commitEdits();
  });
  row.title = t('dev_ai_denoise_tip');
  const amount = editSlider('ai_denoise', 1, 100, { label: t('dev_ai_amount'), value: () => D.edits.ai_denoise || AI_AMOUNT, base: () => AI_AMOUNT, onChange: v => { D.edits.ai_denoise = v; drawSoon(); } });
  const paint = amount.sync;
  amount.sync = () => {
    const on = !!D.edits.ai_denoise;
    row.querySelector('input').checked = on || !!D.fetching.denoise;
    amount.classList.toggle('hidden', !on);
    for (const slider of sliders) slider.classList.toggle('hidden', on);
    paint();
  };
  row.sync = amount.sync;
  const calming = D.rows.calming = progressLine(() => D.calming && D.edits.ai_denoise && { percent: D.calming.percent, words: t('denoise_progress', { n: D.calming.percent }) });
  return [row, modelLine('denoise'), amount, calming, sliders];
}
