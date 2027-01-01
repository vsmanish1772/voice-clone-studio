'use strict';
const $ = (id) => document.getElementById(id);
const paths = {
  plus: 'M12 5v14M5 12h14',
  mic: 'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2M12 19v3',
  upload: 'M4 15v5h16v-5M12 16V3m-5 5 5-5 5 5',
  text: 'M4 6V4h16v2M12 4v16m-4 0h8',
  sliders: 'M4 7h3m4 0h9M4 17h9m4 0h3M7 5h4v4H7zM13 15h4v4h-4z',
  wave: 'M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4',
  eye: 'M2 12q10-16 20 0-10 16-20 0ZM9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 4v3',
  download: 'M4 16v4h16v-4M12 3v12m-5-5 5 5 5-5',
  star: 'm12 2 3 6.5 7 1-5 5 1 7-6-3.5-6 3.5 1-7-5-5 7-1z',
  trash: 'M3 6h18M9 6V3h6v3m-9 0 1 15h10l1-15m-8 4v7m4-7v7',
  edit: 'M14 6l4 4M4 20l5-1L21 7l-4-4L5 15z',
  play: 'M7 4l13 8-13 8z',
  pause: 'M6 5h4v14H6zm8 0h4v14h-4z',
  vox: 'M2 8l5 11 4-9m1-6 5 12 5-12',
  qwen: 'M12 2l3 7 7 3-7 3-3 7-3-7-7-3 7-3zM19 3v4m-2-2h4',
  omni: 'M4 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0M8 14a6 6 0 1 0 12 0 6 6 0 1 0-12 0',
};
const icon = (k) =>
  '<svg width="18" height="18" viewBox="0 0 24 24" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" fill="' +
  (['play', 'pause'].includes(k) ? 'currentColor' : 'none') +
  '"><path d="' +
  paths[k] +
  '"/></svg>';
document.querySelectorAll('[data-icon]').forEach((el) => (el.innerHTML = icon(el.dataset.icon)));
const models = {
  vox: ['VoxCPM2', '2B · 8-bit', '#504be4'],
  qwen: ['Qwen3-TTS', '1.7B Base · 8-bit', '#008880'],
  omni: ['OmniVoice', '32 steps · Noncommercial', '#ce643c'],
};
const keys = Object.keys(models);
let state = { refs: [], jobs: [], models: {} },
  ref,
  job,
  page = 'compare',
  blind = false,
  order = [],
  current,
  timer,
  toastTimer;
let selected = new Set(keys),
  busy = false,
  favorites = false,
  blindPick = false;
const esc = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const date = (t) =>
  new Date(t * 1000).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
const secs = (n) => Number(n).toFixed(1) + 's';
function tell(msg) {
  clearTimeout(toastTimer);
  $('toast').textContent = msg;
  $('toast').hidden = false;
  toastTimer = setTimeout(() => ($('toast').hidden = true), 4600);
}
async function request(route, body) {
  const file = body instanceof File;
  const resp = await fetch(
    route,
    body
      ? {
          method: 'POST',
          headers: {
            'X-Voice-Studio': '1',
            ...(file ? { 'X-Name': encodeURIComponent(body.name) } : {}),
          },
          body: file ? body : JSON.stringify(body),
        }
      : {},
  );
  if (!resp.headers.get('content-type')?.includes('json'))
    throw Error('Session unavailable. Reopen the private link from your terminal.');
  const data = await resp.json();
  if (!resp.ok) throw Error(data.error);
  return data;
}
const attempt =
  (fn) =>
  async (...args) => {
    try {
      await fn(...args);
    } catch (e) {
      tell(e.message);
    }
  };
function halt() {
  if (current) {
    current.pause();
    current = null;
  }
}
let listeningContext;
function player(
  container,
  url,
  stats,
  label,
  color = '#5148df',
  start = 0,
  end = stats.duration,
  gain = 1,
) {
  const duration = end - start;
  container.innerHTML =
    '<div class="player"><button class="play" aria-label="Play ' +
    esc(label) +
    '">' +
    icon('play') +
    '</button><canvas tabindex="0" role="slider" aria-label="Seek ' +
    esc(label) +
    '" aria-valuemin="0" aria-valuemax="100"></canvas><span class="time"></span></div>';
  const btn = container.querySelector('button'),
    canvas = container.querySelector('canvas'),
    time = container.querySelector('.time');
  const audio = new Audio();
  audio.preload = 'none';
  audio.src = url;
  let pos = 0;
  function draw() {
    const w = canvas.clientWidth;
    if (!w) return;
    const h = 44,
      d = window.devicePixelRatio || 1;
    canvas.width = w * d;
    canvas.height = h * d;
    const ctx = canvas.getContext('2d');
    ctx.scale(d, d);
    const count = Math.max(2, Math.floor(w / 4)),
      stride = w / count;
    for (let i = 0; i < count; i++) {
      const idx = (f) =>
        Math.floor(((start + (duration * f) / count) / stats.duration) * stats.peaks.length);
      const a = idx(i),
        b = Math.max(a + 1, idx(i + 1));
      const size = 3 + Math.pow(Math.max(...stats.peaks.slice(a, b), 0) / 100, 0.72) * 38;
      ctx.globalAlpha = pos === 0 ? 0.8 : i / count <= pos ? 1 : 0.27;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.roundRect(i * stride, (h - size) / 2, 2.4, size, 1.2);
      ctx.fill();
    }
    time.textContent = secs(pos ? duration * pos : duration);
    canvas.setAttribute('aria-valuenow', Math.round(pos * 100));
  }
  canvas.paint = draw;
  const reset = () => {
    audio.pause();
    pos = 0;
    draw();
  };
  audio.ontimeupdate = () => {
    if (audio.currentTime >= end - 0.008) return reset();
    pos = Math.max(0, (audio.currentTime - start) / duration);
    draw();
  };
  audio.onended = reset;
  function stopAtCut() {
    if (audio.paused) return;
    if (audio.currentTime >= end - 0.01) reset();
    else requestAnimationFrame(stopAtCut);
  }
  audio.onplaying = () => requestAnimationFrame(stopAtCut);
  audio.onpause = () => {
    btn.innerHTML = icon('play');
    btn.classList.remove('on');
    btn.setAttribute('aria-label', 'Play ' + label);
  };
  audio.onplay = () => {
    btn.innerHTML = icon('pause');
    btn.classList.add('on');
    btn.setAttribute('aria-label', 'Pause ' + label);
  };
  let connected = false;
  function play() {
    halt();
    current = audio;
    if (gain !== 1 && window.AudioContext) {
      listeningContext ??= new AudioContext();
      const ctx = listeningContext;
      if (ctx.state === 'suspended') ctx.resume();
      if (!connected) {
        const volume = ctx.createGain();
        volume.gain.value = gain;
        ctx.createMediaElementSource(audio).connect(volume).connect(ctx.destination);
        connected = true;
      }
    }
    audio.currentTime = start + pos * duration;
    audio.play().catch(() => tell('Could not play this file. Reopen the comparison and try again.'));
  }
  btn.onclick = () => (audio.paused ? play() : audio.pause());
  function seek(f) {
    pos = Math.max(0, Math.min(0.999, f));
    audio.currentTime = start + duration * pos;
    draw();
    if (audio.paused) play();
  }
  canvas.onclick = (e) => seek(e.offsetX / canvas.clientWidth);
  canvas.onkeydown = (e) => {
    if (['ArrowRight', 'ArrowLeft'].includes(e.key)) {
      e.preventDefault();
      seek(pos + (e.key === 'ArrowRight' ? 1 : -1) / duration);
    }
  };
  requestAnimationFrame(draw);
}
window.addEventListener('resize', () => document.querySelectorAll('canvas').forEach((c) => c.paint()));
function show(p) {
  halt();
  page = p;

  document.querySelectorAll('main section').forEach((el) => (el.hidden = el.id !== p));
  document
    .querySelectorAll('nav button')
    .forEach((el) => el.classList.toggle('active', el.dataset.page === p));
  if (p === 'compare') {
    drawRef();
    results();
  } else if (p !== 'prompter') lists();
}
let qwenVariant = '';
function syncQwen() {
  const info = state.engines.qwen;
  if (!info.profiles) {
    qwenVariant = 'qwen';
    return;
  }
  if (!qwenVariant) {
    try {
      qwenVariant = localStorage.getItem('vcs-qwen-device') || '';
    } catch {}
  }
  if (!info.profiles[qwenVariant]) qwenVariant = info.default;
  const variant = info.profiles[qwenVariant];
  models.qwen[1] = variant.detail;
  state.models.qwen = variant.ready;
}
const activeKeys = () => keys.filter((k) => selected.has(k) && !disabled(k));
const disabled = (k) => !state.models[k] || (k === 'qwen' && $('lang').value === 'hi');
function controls() {
  const text = $('script').value.trim(),
    n = activeKeys().length;
  $('stopStudio').disabled = !!state.active || !!state.setup?.busy || busy || $('pmNext').disabled;
  $('count').textContent = $('script').value.length + ' / 500';
  $('estimate').textContent = text ? '≈ ' + Math.ceil(text.split(/\s+/).length / 2.5) + ' sec' : '';
  $('options').disabled = !keys.some((k) => state.models[k]);
  $('options').querySelector('span').textContent = n + (n === 1 ? ' model' : ' models');
  $('generate').disabled =
    busy ||
    !!state.active ||
    state.setup?.busy ||
    !$('consent').checked ||
    !ref ||
    !text ||
    !n ||
    !$('transcript').value.trim();
  $('generate').querySelector('span').textContent = state.active
    ? 'Generating…'
    : n
      ? 'Generate ' + n + (n === 1 ? ' take' : ' takes')
      : 'Choose models';
  $('reason').textContent = state.setup?.busy
    ? 'Installing one model at a time. Keep the studio running.'
    : !keys.some((k) => state.models[k])
      ? 'Install a model below to get started.'
      : state.active
        ? 'Rendering one model at a time. You can visit History.'
        : $('lang').value === 'hi'
          ? 'Hindi uses VoxCPM2 and OmniVoice. Qwen3-TTS lacks Hindi support.'
          : ref && !$('transcript').value.trim()
            ? 'Add the exact reference words before generating.'
            : '';
  $('choices').innerHTML = keys
    .map(
      (k) =>
        '<label><input type="checkbox" value="' +
        k +
        '" ' +
        (selected.has(k) && !disabled(k) ? 'checked ' : '') +
        (disabled(k) ? 'disabled' : '') +
        '>' +
        models[k][0] +
        '<small>' +
        (!state.models[k] ? 'Install below' : disabled(k) ? 'No Hindi' : '') +
        '</small></label>',
    )
    .join('');
}
function drawRef() {
  $('replace').hidden = !ref;
  $('capture').hidden = !!ref;
  $('empty').hidden = !!ref;
  $('editor').hidden = !ref;
  $('cut').hidden = true;
  $('saved').textContent = '';
  $('transcript').value = ref?.transcript || '';
  if (ref) {
    $('reference').replaceChildren(
      ...state.refs.map(
        (r) => new Option(r.name + (r.microphone ? ' · ' + date(r.created) : ''), r.id),
      ),
    );
    $('reference').value = ref.id;
    $('begin').value = ref.start;
    $('end').value = ref.end;
    $('end').max = ref.duration;
    $('begin').max = ref.duration - 3;
    $('trim').textContent =
      ref.start || ref.end < ref.duration ? 'Trim · ' + secs(ref.end - ref.start) : 'Trim';
    refWave();
    $('context').textContent = '';
  }
  controls();
}
function refWave() {
  if (!ref) return;
  if (job)
    player($('referencePlayer'), '/audio/' + job.id + '/reference.wav', job.reference, 'reference');
  else
    player(
      $('referencePlayer'),
      '/audio/' + ref.id + '/memo.wav',
      ref,
      'reference',
      '#5148df',
      ref.start,
      ref.end,
    );
}
function openRef(r, clear = false) {
  if (ref?.id !== r?.id) $('consent').checked = false;
  ref = r;
  job = null;
  blind = false;
  order = [];
  if (!clear && r && scriptFor(r.name)) {
    $('script').value = readings[6][5].join(' ');
    $('lang').value = 'en';
    selected = new Set(keys);
  } else if (clear) {
    $('script').value = '';
    $('lang').value = 'en';
    selected = new Set(keys);
  }
  show('compare');
}
function openJob(j) {
  if (ref?.id !== j.ref) $('consent').checked = false;
  job = j;
  const profile = j.takes.qwen?.variant || 'qwen';
  if (j.takes.qwen && state.engines?.qwen?.profiles?.[profile]?.ready) {
    qwenVariant = profile;
    syncQwen();
  }
  blind = false;
  order = [];
  ref = {
    ...state.refs.find((r) => r.id === j.ref),
    start: j.start,
    end: j.end,
    transcript: j.transcript,
  };
  $('script').value = j.text;
  $('lang').value = j.lang;
  selected = new Set(Object.keys(j.takes));
  show('compare');
}
function detach() {
  if (!job) return;
  job = null;
  blind = false;
  order = [];
  halt();
  refWave();
  results();
}
async function persist() {
  if (!ref || job || !ref.dirty) return;
  const saved = await request('/recording', ref);
  state.refs = state.refs.map((r) => (r.id === saved.id ? saved : r));
  if (ref?.id === saved.id && ref.transcript === saved.transcript) {
    ref.dirty = false;
    $('saved').textContent = 'Saved';
  }
}
function results() {
  controls();
  $('context').textContent = job
    ? 'Saved comparison · ' + date(job.created)
    : ref && scriptFor(ref.name)
      ? 'Check the transcript against your recording. Edit any words you changed.'
      : 'Choose a reference and compare the same line across models.';
  const takes = job?.takes || {},
    list = job ? keys.filter((k) => takes[k]) : keys;
  const ready = keys.filter((k) => state.models[k]).length;
  $('roomTitle').textContent = job ? 'Listening room' : 'Voice models';
  $('timing').textContent = job
    ? 'Times include model loading.'
    : ready === 3
      ? 'Models run one at a time.'
      : 'Sizes exclude Python packages. Install any model to try it.';
  const done = list.filter((k) => takes[k]?.status === 'ready');
  $('blind').hidden = !job;
  $('export').hidden = blind || done.length < 2 || !!state.active;
  if (job && !blind) $('export').href = '/export/' + job.id + '.zip';
  else $('export').removeAttribute('href');
  $('status').textContent = job
    ? done.length + ' of ' + list.length + ' ready'
    : ready + ' of 3 installed';
  $('blind').disabled = done.length < 2 || state.active === job?.id;
  $('blind').setAttribute('aria-pressed', blind);
  $('blind').querySelector('span').textContent = blind ? 'Reveal models' : 'Blind test';
  $('results').innerHTML = '';

  const rows = order.length ? [...order, ...list.filter((k) => !order.includes(k))] : list;
  rows.forEach((k, i) => {
    const t = takes[k],
      [model, currentDetail, tint] = models[k];
    const detail =
      k === 'qwen' && t
        ? t.variant === 'qwen-cuda'
          ? '1.7B Base · NVIDIA'
          : state.engines.qwen.detail
        : currentDetail;
    const letter = String.fromCharCode(65 + i);
    const name = blind ? 'Take ' + letter : model,
      color = blind ? '#5148df' : tint;
    const caption = blind
      ? 'Hidden model'
      : order.includes(k)
        ? 'Take ' + letter + ' · ' + detail
        : detail;
    const row = document.createElement('div');
    row.className = 'row';
    row.style.setProperty('--color', color);
    row.innerHTML =
      '<div class="name"><div class="mark">' +
      icon(blind ? 'wave' : k) +
      '</div><div><strong>' +
      name +
      '</strong><small>' +
      caption +
      '</small></div></div>';
    if (!t) {
      const engine = state.engines?.[k],
        setup = state.setup;
      const runner = k === 'qwen' ? qwenVariant : k;
      const info = engine?.profiles ? { ...engine, ...engine.profiles[runner] } : engine;
      const installing = setup?.busy && setup.key === runner;
      const failed = setup?.error && setup.key === runner;
      if (engine?.profiles) {
        const select = document.createElement('select');
        select.id = 'qwenVariant';
        select.setAttribute('aria-label', 'Qwen model and device');
        select.disabled = !!state.active || setup.busy;
        for (const [id, version] of Object.entries(engine.profiles)) {
          select.add(new Option(version.detail + (version.ready ? ' · Installed' : ''), id));
        }
        select.value = runner;
        select.onchange = () => {
          qwenVariant = select.value;
          try {
            localStorage.setItem('vcs-qwen-device', qwenVariant);
          } catch {}
          syncQwen();
          selected.add('qwen');
          results();
        };
        const picker = document.createElement('div');
        picker.className = 'gpuChoice';
        const note = document.createElement('small');
        note.textContent = engine.hint;
        picker.append(select, note);
        row.querySelector('.name small').hidden = true;
        row.append(picker);
      } else if (engine?.hint) {
        const hint = document.createElement('small');
        hint.textContent = engine.hint;
        hint.className = 'gpuChoice';
        row.append(hint);
      }

      const enabled = activeKeys().includes(k);
      const msg = installing
        ? setup.message
        : failed
          ? setup.error
          : state.models[k]
            ? disabled(k)
              ? 'Unavailable for Hindi'
              : enabled
                ? 'Ready · Selected'
                : 'Ready · Not selected'
            : info
              ? info.size + ' GB download'
              : 'Checking…';
      row.insertAdjacentHTML(
        'beforeend',
        '<div class="pending ' +
          (installing ? 'running' : failed ? 'failed' : enabled ? 'selected' : '') +
          '">' +
          esc(msg) +
          '</div>',
      );
      if (!state.models[k] && info) {
        const button = document.createElement('button');
        button.className = 'outline install';
        button.disabled = setup.busy || !!state.active;
        button.textContent = installing ? 'Installing…' : failed ? 'Retry' : 'Install';
        button.setAttribute('aria-label', 'Install ' + model);
        button.onclick = attempt(async () => {
          const note =
            k === 'omni'
              ? 'OmniVoice weights are for noncommercial use only. '
              : info.legacy
                ? 'This model requires an older Transformers release with security advisories. Review the README before installing. '
                : '';
          if (
            !confirm(
              note +
                'Download ' +
                model +
                (engine.profiles ? ' ' + info.detail : '') +
                ' from Hugging Face (' +
                info.size +
                (runner === 'qwen-cuda'
                  ? ' GB) plus CUDA-enabled PyTorch (about 2 GB) and other packages? Allow 15 GB free disk.'
                  : ' GB) and install its isolated Python packages?'),
            )
          )
            return;
          button.disabled = true;
          try {
            await request('/install', { key: runner });
            selected.add(k);
          } finally {
            await refresh();
          }
        });
        row.append(button);
      }
    } else if (t.status === 'ready') {
      const url = '/audio/' + job.id + '/' + k + '.wav';
      row.insertAdjacentHTML(
        'beforeend',
        '<div class="playwrap" style="flex:1;min-width:0"></div>' +
          (blind
            ? ''
            : '<div class="speed" title="Generation only: ' +
              t.elapsed +
              ' seconds"><strong>' +
              secs(t.wall) +
              ' total</strong>' +
              t.rate / 1000 +
              ' kHz</div>') +
          '<div class="tools"><button aria-label="Favorite ' +
          name +
          '" title="Favorite" class="icon star ' +
          (job.favorite === k && (!blind || blindPick) ? 'picked' : '') +
          '" ' +
          (state.active === job.id ? 'disabled' : '') +
          '>' +
          icon('star') +
          '</button>' +
          (blind
            ? ''
            : '<a class="icon" aria-label="Download ' +
              name +
              '" title="Download WAV" href="' +
              url +
              '" download="AI-' +
              esc(job.name.replace(/[^\w -]/g, '_')) +
              '-' +
              model +
              '-' +
              job.id.slice(0, 6) +
              '.wav">' +
              icon('download') +
              '</a>') +
          '</div>',
      );
      player(row.querySelector('.playwrap'), url, t, name, color);
      row.querySelector('.star').onclick = attempt(async () => {
        const updated = await request('/favorite', {
          id: job.id,
          key: job.favorite === k && (!blind || blindPick) ? '' : k,
        });
        blindPick = true;
        state.jobs = state.jobs.map((j) => (j.id === updated.id ? updated : j));
        if (job?.id === updated.id) {
          job = updated;
          document
            .querySelectorAll('.star')
            .forEach((b) =>
              b.classList.toggle('picked', !!job.favorite && b === row.querySelector('.star')),
            );
        }
      });
    } else {
      const msg = t
        ? { queued: 'Queued', running: 'Generating…', failed: t.error }[t.status]
        : 'Waiting for generation';
      row.insertAdjacentHTML(
        'beforeend',
        '<div class="pending ' + (t?.status || '') + '">' + esc(msg) + '</div>',
      );
    }
    $('results').append(row);
  });
}
function lists() {
  const recording = page === 'library',
    box = $(recording ? 'recordList' : 'historyList');
  box.innerHTML = '';
  const entries = recording
    ? [...state.refs, ...(state.checks || [])].sort((a, b) => b.created - a.created)
    : state.jobs.filter((j) => !favorites || j.favorite);
  if (!entries.length)
    box.innerHTML =
      '<div class="row">' +
      (recording
        ? 'Import audio or use Record to make your first take.'
        : favorites
          ? 'Star a take in the listening room to save it here.'
          : 'Your comparisons will appear here.') +
      '</div>';
  for (const data of entries) {
    const row = document.createElement('div');
    row.className = 'row';
    const check = data.purpose === 'listening';
    const sub = check
      ? 'Listening check only · ' + date(data.created)
      : recording
        ? secs(data.duration) +
          ' · ' +
          date(data.created) +
          ' · ' +
          (data.transcript ? 'Transcript saved' : 'Needs transcript')
        : date(data.created) +
          ' · ' +
          (state.active === data.id
            ? 'Generating…'
            : Object.keys(data.takes)
                .map((k) => models[k][0])
                .join(' / ')) +
          (data.favorite ? ' · ★ ' + models[data.favorite][0] : '');
    row.innerHTML =
      '<div class="detail"><strong>' +
      esc(data.name) +
      '</strong><small>' +
      esc(sub) +
      '</small>' +
      (recording ? '' : '<p>' + esc(data.text) + '</p>') +
      '</div>' +
      (recording
        ? '<div class="playwrap" style="flex:1;min-width:135px"></div><button aria-label="Rename" class="icon rename">' +
          icon('edit') +
          '</button>'
        : '') +
      '<button class="outline use">' +
      (recording ? 'Use recording' : 'Open') +
      '</button><button aria-label="Delete" class="icon remove">' +
      icon('trash') +
      '</button>';
    box.append(row);
    if (recording) {
      player(
        row.querySelector('.playwrap'),
        '/audio/' + data.id + (check ? '/check.wav' : '/memo.wav'),
        data,
        data.name,
      );
      if (check) {
        row.querySelector('.rename').hidden = true;
        row.querySelector('.use').hidden = true;
      }
      row.querySelector('.rename').onclick = attempt(async () => {
        const name = prompt('Recording name', data.name)?.trim();
        if (!name) return;
        const updated = await request('/recording', { ...data, name });
        if (ref?.id === updated.id) ref.name = updated.name;
        await refresh();
        lists();
      });
    }
    row.querySelector('.use').onclick = () => (recording ? openRef({ ...data }) : openJob(data));
    row.querySelector('.remove').onclick = attempt(async () => {
      const related = state.jobs.filter((j) => j.ref === data.id);
      if (recording && related.length)
        throw Error(
          'Delete the ' + related.length + ' saved comparison(s) using this memo in History first.',
        );
      if (
        !confirm(
          recording
            ? 'Delete this recording and transcript from this computer?'
            : 'Delete this comparison, including its generated WAVs?',
        )
      )
        return;
      halt();
      await request('/remove', { kind: check ? 'check' : recording ? 'ref' : 'job', id: data.id });
      if (job?.id === data.id) {
        job = null;
        blind = false;
        order = [];
      }
      if (ref?.id === data.id) ref = null;
      await refresh();
      lists();
    });
  }
}
async function refresh() {
  clearTimeout(timer);
  try {
    const before = JSON.stringify([state.models, state.setup, state.active]);
    state = await request('/state');
    for (const k of keys) models[k][1] = state.engines[k].detail;
    syncQwen();
    $('connection').textContent = state.active
      ? 'Generating locally'
      : state.setup.busy
        ? 'Installing'
        : 'Local session';
    if (
      page === 'compare' &&
      !job &&
      before !== JSON.stringify([state.models, state.setup, state.active])
    )
      results();
    if (job) {
      const updated = state.jobs.find((j) => j.id === job.id);
      if (JSON.stringify(updated) !== JSON.stringify(job)) {
        job = updated;
        if (page === 'compare') {
          halt();
          results();
        }
      }
    }
    if (page === 'history' || page === 'library') lists();
    controls();
    if (state.active || state.setup.busy) timer = setTimeout(attempt(refresh), 1200);
  } catch (e) {
    $('connection').textContent = 'Disconnected';
    timer = setTimeout(attempt(refresh), 5000);
    throw e;
  }
}
async function upload(files) {
  if (!files.length || busy || $('pmNext').disabled) return;
  busy = true;
  controls();
  try {
    await persist();
    const added = [],
      issues = [];
    for (const file of files) {
      tell('Importing ' + file.name + '…');
      try {
        if (file.size > 64 * 1024 ** 2) throw Error('Maximum size is 64 MB.');
        const memo = await request('/import', file);
        const reading = scriptFor(memo.name);
        if (reading && memo.duration <= 30) {
          memo.transcript = reading[5].join(' ');
          memo.end = memo.duration;
          await request('/recording', memo);
        }
        added.push(memo);
      } catch (e) {
        issues.push(file.name + ' · ' + e.message);
      }
    }
    await refresh();
    if (added.length) selected = new Set(keys);
    if (added.length) {
      if (files.length > 1 || added[0].purpose === 'listening') show('library');
      else openRef({ ...added[0] });
    }
    tell(
      issues.length
        ? issues.join(' / ')
        : added.length === 1
          ? 'Recording saved locally.'
          : 'Imported ' + added.length + ' recordings.',
    );
  } finally {
    busy = false;
    controls();
  }
}
document.querySelectorAll('nav button').forEach(
  (btn) =>
    (btn.onclick = attempt(async () => {
      await persist();
      show(btn.dataset.page);
    })),
);
document.querySelectorAll('[data-import]').forEach((btn) => (btn.onclick = () => $('files').click()));
$('stopStudio').onclick = attempt(async () => {
  if (
    busy ||
    $('pmNext').disabled ||
    !confirm('Stop the local studio? Saved recordings and comparisons stay on this computer.')
  )
    return;
  await persist();
  await request('/shutdown', { stop: true });
  clearTimeout(timer);
  halt();
  document.body.innerHTML =
    '<main class="wrap"><div class="heading"><div><h1>Studio stopped</h1><p>You can close this tab. Open Start Studio to return to your recordings.</p></div></div></main>';
});
$('capture').onclick = attempt(async () => {
  await persist();
  show('prompter');
});
$('consent').onchange = controls;
$('files').onchange = attempt(async () => {
  const files = [...$('files').files];
  $('files').value = '';
  await upload(files);
});
document.ondragover = (e) => {
  e.preventDefault();
  $('drop').classList.add('drag');
};
document.ondragleave = (e) => {
  if (!e.relatedTarget) $('drop').classList.remove('drag');
};
document.ondrop = attempt(async (e) => {
  e.preventDefault();
  $('drop').classList.remove('drag');
  await upload([...e.dataTransfer.files]);
});
$('reference').onchange = attempt(async (e) => {
  const id = e.target.value;
  await persist();
  openRef({ ...state.refs.find((r) => r.id === id) });
});
$('fresh').onclick = attempt(async () => {
  await persist();
  openRef(ref ? { ...state.refs.find((r) => r.id === ref.id) } : null, true);
  $('script').focus();
});
$('trim').onclick = attempt(async () => {
  if ($('cut').hidden) {
    detach();
    $('cut').hidden = false;
    $('trim').textContent = 'Apply';
    $('cut').querySelector('small').textContent = '3–30s of ' + secs(ref.duration);
  } else {
    const updated = await request('/recording', {
      ...ref,
      start: +$('begin').value,
      end: +$('end').value,
    });
    const words = $('script').value,
      lang = $('lang').value,
      chosen = selected;
    state.refs = state.refs.map((r) => (r.id === updated.id ? updated : r));
    openRef(updated);
    $('script').value = words;
    $('lang').value = lang;
    selected = chosen;
    results();
    tell('Check that the transcript matches this excerpt.');
  }
  controls();
});
$('transcript').oninput = () => {
  detach();
  ref.transcript = $('transcript').value;
  ref.dirty = true;
  $('saved').textContent = 'Editing';
  controls();
};
$('transcript').onchange = attempt(persist);
$('script').oninput = $('lang').onchange = () => {
  detach();
  results();
};
$('options').onclick = () => ($('choices').hidden = !$('choices').hidden);
document.addEventListener('click', (e) => {
  if (!e.target.closest('#options,#choices')) $('choices').hidden = true;
});
document.onkeydown = (e) => {
  if (e.key === 'Escape') $('choices').hidden = true;
};
$('choices').onchange = (e) => {
  detach();
  e.target.checked ? selected.add(e.target.value) : selected.delete(e.target.value);
  results();
};
$('generate').onclick = attempt(async () => {
  if (!$('cut').hidden) throw Error('Apply the excerpt before generating.');
  busy = true;
  controls();
  halt();
  try {
    if (!job) await persist();
    const j = await request('/compare', {
      consent: $('consent').checked,
      text: $('script').value,
      source: job?.id,
      ref: ref.id,
      lang: $('lang').value,
      models: activeKeys(),
      qwen_variant: qwenVariant,
      start: ref.start,
      end: ref.end,
      transcript: ref.transcript,
    });
    state.active = j.id;
    openJob(j);
    await refresh();
  } finally {
    busy = false;
    controls();
  }
});
$('blind').onclick = () => {
  halt();
  blind = !blind;
  if (blind) {
    blindPick = false;
    order = keys.filter((k) => job.takes[k]?.status === 'ready');
    for (let i = order.length - 1; i > 0; i--) {
      let j = Math.floor(Math.random() * (i + 1));
      [order[i], order[j]] = [order[j], order[i]];
    }
  }
  results();
};
$('favorites').onclick = () => {
  favorites = !favorites;
  $('favorites').setAttribute('aria-pressed', favorites);
  lists();
};

let readings = [];
function scriptFor(name) {
  name = name.replace(/ · [0-9]+$/, '');
  return readings.slice(0, 6).find((r) => r[0].toLowerCase() === name.toLowerCase());
}
function initPrompter() {
  const el = (id) => document.getElementById('pm' + id),
    panel = el('Read'),
    board = el('Board');
  let index = 0,
    recorded = new Set(),
    elapsed = 0,
    started = 0,
    raf = 0,
    active = -1,
    scale = 1;
  readings.push([
    '08-Free',
    'Your own words',
    'Free recording',
    145,
    'Speak naturally in a quiet room. You can transcribe the take after saving.',
    ['Tell a short story in your own words.', 'Aim for 8–15 seconds of clear speech.'],
  ]);
  const note = 'The optional pace guide starts after a silent three-second count.';
  try {
    recorded = new Set(JSON.parse(localStorage.getItem('vcs-takes-v1') || '[]'));
  } catch {}
  function menu() {
    el('Progress').textContent = recorded.size + ' / ' + readings.length + ' recorded';
    el('List').replaceChildren();
    readings.forEach(([name, title, tag], i) => {
      const b = document.createElement('button'),
        done = recorded.has(i);
      b.innerHTML =
        '<span class="pmNum ' +
        (done ? 'done' : '') +
        '">' +
        (done ? '✓' : name.slice(0, 2)) +
        '</span><span>' +
        title +
        '<small>' +
        tag +
        '</small></span>';
      b.setAttribute('aria-current', i === index);
      b.onclick = () => select(i);
      el('List').append(b);
    });
    const b = el('List').children[index];
    if (el('List').scrollWidth > el('List').clientWidth)
      el('List').scrollLeft = b.offsetLeft - el('List').offsetLeft - 10;
  }
  const timings = () =>
    readings[index][5].map((line) => (line.split(/\s+/).length * 60) / +el('Speed').value);
  const duration = () => timings().reduce((a, b) => a + b, 0);
  function showTime() {
    el('Wpm').textContent = el('Speed').value + ' wpm';
    el('Time').textContent = '~' + Math.round(duration()) + ' sec';
  }
  function stop() {
    cancelAnimationFrame(raf);
    raf = 0;
    elapsed = 0;
    active = -1;
    panel.classList.remove('guided');
    panel.scrollTop = 0;
    el('Start').textContent = '▶ Start guide';
    el('Line').style.width = '0';
    showTime();
  }
  function select(i) {
    if (mic.blocked()) return;
    index = i;
    stop();
    menu();
    mic.select();
    const [name, title, tag, speed, tip, lines] = readings[i];
    el('Speed').value = speed;
    el('Name').textContent = name + '  ⧉';
    el('Style').textContent = title;
    el('Direction').textContent = tip;
    el('Done').checked = recorded.has(i);
    const free = name === '08-Free';
    el('Tools').hidden = free;
    el('Copy').hidden = free;
    el('Status').textContent = free ? 'The microphone stops automatically after 30 seconds.' : note;
    el('Next').textContent = i === readings.length - 1 ? 'Back to 01' : 'Next take →';
    panel.replaceChildren(
      ...lines.map((line) => {
        const n = document.createElement('div');
        n.textContent = line;
        return n;
      }),
    );
    showTime();
  }
  function tick(now) {
    const time = (now - started) / 1000 - 3,
      total = duration();
    if (time >= total) {
      stop();
      el('Time').textContent = 'End of guide';
      el('Line').style.width = '100%';
      panel.scrollTop = panel.scrollHeight;
      el('Status').textContent = mic.capturing()
        ? 'The microphone is still recording. Press Stop when finished.'
        : 'Guide finished.';
      return;
    }
    el('Time').textContent =
      time < 0 ? 'Start in ' + Math.ceil(-time) : Math.ceil(total - time) + 's left';
    el('Line').style.width = Math.max(0, (time / total) * 100) + '%';
    if (time >= 0) {
      let sum = 0;
      const i = timings().findIndex((t) => (sum += t) > time);
      if (i !== active) {
        panel.classList.add('guided');
        active = i;
        [...panel.children].forEach((n, j) => n.classList.toggle('lit', i === j));
        const n = panel.children[i];
        const shift =
          n.getBoundingClientRect().top -
          panel.getBoundingClientRect().top -
          (panel.clientHeight - n.offsetHeight) * 0.43;
        panel.scrollBy({ top: shift, behavior: 'smooth' });
      }
    }
    raf = requestAnimationFrame(tick);
  }
  function play() {
    if (raf) {
      elapsed = performance.now() - started;
      cancelAnimationFrame(raf);
      raf = 0;
      el('Start').textContent = '▶ Resume';
      return;
    }
    if (!elapsed) {
      stop();
      el('Status').textContent = note;
    }
    started = performance.now() - elapsed;
    el('Start').textContent = 'Ⅱ Pause';
    raf = requestAnimationFrame(tick);
  }
  function focus(on) {
    document.body.classList.toggle('pmFocus', on);
    el('Focus').textContent = on ? 'Exit focus' : 'Focus';
    active = -1;
  }
  const visible = () => !document.getElementById('prompter').hidden;
  document.addEventListener('keydown', (e) => {
    if (!visible() || e.target.matches('input,textarea,select')) return;
    if (e.key === 'Escape') focus(false);
    if (
      readings[index][0] !== '08-Free' &&
      e.code === 'Space' &&
      !e.repeat &&
      !mic.blocked() &&
      !e.target.matches('button,a,audio')
    ) {
      e.preventDefault();
      play();
    }
  });
  const copy = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      el('Status').textContent = 'Copied.';
    } catch {
      prompt('Copy this text', text);
    }
  };
  el('Name').onclick = () => copy(readings[index][0]);
  el('Copy').onclick = () => copy(readings[index][5].join(' '));
  el('Help').onclick = () => (el('Notes').hidden = !el('Notes').hidden);
  el('Next').onclick = () => select((index + 1) % readings.length);
  el('Done').onchange = () => {
    if (el('Done').checked) recorded.add(index);
    else recorded.delete(index);
    try {
      localStorage.setItem('vcs-takes-v1', JSON.stringify([...recorded]));
    } catch {}
    menu();
  };
  el('Start').onclick = play;
  el('Reset').onclick = stop;
  el('Speed').oninput = stop;
  el('Focus').onclick = () => focus(!document.body.classList.contains('pmFocus'));
  for (const [button, delta] of [
    ['More', 0.1],
    ['Less', -0.1],
  ]) {
    el(button).onclick = () => {
      scale = Math.min(1.6, Math.max(0.7, scale + delta));
      board.style.setProperty('--pmScale', scale);
      active = -1;
    };
  }
  new MutationObserver(() => {
    if (!visible()) {
      mic.hide();
      stop();
      focus(false);
    } else if (!mic.blocked()) menu();
  }).observe(document.getElementById('prompter'), { attributes: true, attributeFilter: ['hidden'] });
  const mic = voiceRecorder({
    name: () => readings[index][0],
    stop,
    play,
    silence: () => {
      if (typeof halt === 'function') halt();
    },
    lock: (locked, busy) => {
      document
        .querySelectorAll('nav button,#pmList button,#pmNext,#pmDone')
        .forEach((b) => (b.disabled = locked));
      for (const key of ['Speed', 'Start', 'Reset']) el(key).disabled = busy;
      $('stopStudio').disabled = locked || !!state.active || !!state.setup?.busy;
    },
    done: () => {
      el('Done').checked = true;
      el('Done').onchange();
    },
    use: (take) => {
      const saved = state.refs.find((item) => item.id === take.id);
      if (!saved) {
        tell('This recording has been removed. Record a new take.');
        return;
      }
      const words = $('script').value;
      openRef({ ...saved });
      if (take.script === '08-Free') {
        $('script').value = words;
        $('transcript').focus();
        controls();
      }
    },
    store: async (file) => {
      const data = await request('/record', file);
      if (data.purpose === 'listening') state.checks = [data, ...(state.checks || [])];
      else {
        $('consent').checked = false;
        state.refs = [data, ...state.refs];
        ref = { ...data };
        job = null;
        blind = false;
        order = [];
        $('lang').value = 'en';
        if (data.script !== '08-Free') $('script').value = readings[6][5].join(' ');
        selected = new Set(keys);
      }
      return data;
    },
  });
  select(0);
}
attempt(async () => {
  readings = await request('/scripts.json');
  initPrompter();
  await refresh();
  const latest = state.jobs[0];
  if (latest && latest.created >= (state.refs[0]?.created || 0)) openJob(latest);
  else openRef(state.refs[0] ? { ...state.refs[0] } : null, false);
})();
