'use strict';
// Convert mono floats at the browser's native sample rate to a PCM WAV.
function voiceWav(chunks, rate) {
  const count = chunks.reduce((n, c) => n + c.length, 0);
  const data = new DataView(new ArrayBuffer(44 + count * 2));
  const str = (off, v) => [...v].forEach((c, i) => data.setUint8(off + i, c.charCodeAt(0)));
  const u16 = (off, v) => data.setUint16(off, v, true),
    u32 = (off, v) => data.setUint32(off, v, true);
  str(0, 'RIFF');
  u32(4, 36 + 2 * count);
  str(8, 'WAVEfmt ');
  u32(16, 16);
  u16(20, 1);
  u16(22, 1);
  u32(24, rate);
  u32(28, rate * 2);
  u16(32, 2);
  u16(34, 16);
  str(36, 'data');
  u32(40, 2 * count);
  let pos = 44;
  for (const chunk of chunks)
    for (const x of chunk) {
      data.setInt16(pos, Math.round(Math.max(-1, Math.min(1, x)) * 32767), true);
      pos += 2;
    }
  return new Blob([data.buffer], { type: 'audio/wav' });
}

function voiceRecorder(host) {
  const el = (name) => document.getElementById('mic' + name);
  const btn = el('Record'),
    save = el('Save'),
    audio = el('Audio'),
    device = el('Device');
  const use = el('Use');
  const free = () => host.name() === '08-Free';
  let live = null,
    waiting = false,
    draft = null,
    saving = false,
    url = '',
    saved = false;
  let generation = 0;
  const note = (text, warning = false) => {
    el('Message').textContent = text;
    el('Message').classList.toggle('warning', warning);
  };
  const idle = () =>
    note(
      host.name() === '07-Real-Check'
        ? 'For listening only. This take stays separate from your voice references.'
        : free()
          ? 'Speak for 3–30 seconds after the countdown. Add the exact words on the Compare page.'
          : 'Recording starts after a three-second countdown. Press Stop when you finish.',
    );
  const clock = (seconds) =>
    (el('Clock').textContent = '0:' + String(Math.floor(seconds)).padStart(2, '0') + ' / 0:30');
  function update() {
    const busy = !!live || waiting || saving;
    host.lock(busy || !!draft, busy);
    el('Box').classList.toggle('live', !!live);
    const previewing = !!draft || !!saved;
    const invalid = !!draft && (draft.duration < 3 || draft.max < 0.001);
    btn.hidden = previewing;
    btn.disabled = saving;
    el('Action').textContent = waiting || (live && !live.started) ? 'Cancel' : live ? 'Stop' : 'Record';
    device.disabled = busy;
    el('Review').hidden = !url;
    el('Actions').hidden = !previewing;
    el('Discard').hidden = !draft;
    el('Discard').disabled = saving;
    el('Redo').disabled = saving;
    el('Redo').textContent = saved ? 'Record another' : 'Redo';
    save.hidden = !draft;
    save.disabled = saving || invalid;
    save.textContent = saving ? 'Saving…' : 'Save take';
    use.hidden = host.name() === '07-Real-Check';
    use.disabled = saving || invalid;
    use.textContent = saved ? 'Use in comparison →' : 'Save & compare →';
  }
  function resetPreview() {
    audio.pause();
    if (url) URL.revokeObjectURL(url);
    url = '';
    audio.removeAttribute('src');
    audio.load();
    draft = null;
    saved = false;
    el('File').removeAttribute('href');
    clock(0);
    idle();
    update();
  }
  function preview(file) {
    resetPreview();
    draft = file;
    url = URL.createObjectURL(file.blob);
    audio.src = url;
    el('File').href = url;
    el('File').download = file.name + '.wav';
    clock(file.duration);
    update();
    if (file.duration < 3) note('Too short for cloning. Record at least three seconds.', true);
    else if (file.max < 0.001) note('Almost silent. Check your microphone and try again.', true);
    else if (file.max > 0.998)
      note('The input peaked. Listen for distortion or move slightly farther away.', true);
    else
      note(
        'Review ' +
          file.name +
          ' · ' +
          file.duration.toFixed(1) +
          ' seconds. Save to keep it, or retake.',
      );
  }
  function release(run) {
    clearTimeout(run.timeout);
    clearInterval(run.countdown);
    run.stream?.getTracks().forEach((t) => t.stop());
    if (run.node?.port) {
      run.node.port.onmessage = null;
      run.node.port.close();
    }
    if (run.node) run.node.onaudioprocess = null;
    run.source?.disconnect();
    run.node?.disconnect();
    if (run.context?.state !== 'closed') run.context?.close().catch(() => {});
    el('Level').style.width = '0%';
  }
  function finish(message) {
    const run = live;
    ++generation;
    waiting = false;
    live = null;
    if (run) release(run);
    host.stop();
    update();
    if (run?.samples > 0) {
      preview({
        blob: voiceWav(run.chunks, run.rate),
        duration: run.samples / run.rate,
        max: run.max,
        name: run.name,
      });
    } else {
      clock(0);
      idle();
    }
    if (message) note(message, true);
  }
  function collect(run, samples) {
    if (live !== run) return;
    let peak = 0;
    for (const s of samples) peak = Math.max(peak, Math.abs(s));
    el('Level').style.width = Math.min(100, Math.sqrt(peak) * 130) + '%';
    el('Level').style.background = peak > 0.97 ? '#ff766e' : '#87e3bc';
    const now = performance.now();
    if (now < run.begin) return;
    if (!run.started) {
      run.started = true;
      clearInterval(run.countdown);
      update();
      note('Recording · Press Stop when you finish. The microphone stops at 30 seconds.');
    }
    const block = samples.slice(0, run.rate * 30 - run.samples);
    run.chunks.push(block);
    run.samples += block.length;
    run.max = Math.max(peak, run.max);
    const seconds = run.samples / run.rate;
    if (Math.floor(seconds) !== run.last) {
      clock(seconds);
      run.last = Math.floor(seconds);
    }
    if (run.samples >= run.rate * 30) finish();
  }
  async function enumerate() {
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const selected = device.value;
      const inputs = devices.filter(
        (d) => d.kind === 'audioinput' && d.label && d.deviceId && d.deviceId !== 'default',
      );
      device.replaceChildren(
        new Option('Default microphone', ''),
        ...inputs.map((d) => new Option(d.label, d.deviceId)),
      );
      if (inputs.some((d) => d.deviceId === selected)) device.value = selected;
    } catch {}
  }
  async function start() {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) {
      note(
        'This browser blocks microphone capture here. Open the private launch link in Chrome, Edge or Safari.',
        true,
      );
      return;
    }
    if (draft && !confirm('Discard this unsaved take and record again?')) return;
    resetPreview();
    host.stop();
    host.silence();
    const id = ++generation;
    waiting = true;
    update();
    note('Allow microphone access in your browser to continue.');
    const run = { name: host.name(), chunks: [], samples: 0, max: 0, started: false };
    try {
      run.context = new AudioContext();
      const resumed = run.context.resume().catch(() => {});
      run.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          ...(device.value ? { deviceId: { exact: device.value } } : {}),
          channelCount: { ideal: 1 },
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
        video: false,
      });
      if (id !== generation) {
        release(run);
        return;
      }
      await resumed;
      if (run.context.state !== 'running') throw Error('Audio context unavailable');
      const ctx = run.context;
      run.rate = ctx.sampleRate;
      run.source = ctx.createMediaStreamSource(run.stream);
      if (ctx.audioWorklet) {
        const src = '/capture.js';
        try {
          await ctx.audioWorklet.addModule(src);
          run.node = new AudioWorkletNode(ctx, 'voice-capture', {
            channelCount: 1,
            channelCountMode: 'explicit',
          });
          run.node.port.onmessage = (e) => collect(run, e.data);
        } catch {
          /* Some local-file browsers block worklet modules. */
        }
      }
      if (!run.node) {
        run.node = ctx.createScriptProcessor(1024, 1, 1);
        run.node.onaudioprocess = (e) => collect(run, e.inputBuffer.getChannelData(0));
      }
      if (id !== generation) {
        release(run);
        return;
      }
      enumerate();
      const track = run.stream.getAudioTracks()[0];
      track.onended = () => {
        if (live === run) finish('Microphone disconnected. Review any audio captured.');
      };
      waiting = false;
      live = run;
      run.source.connect(run.node);
      run.node.connect(ctx.destination);
      // Start buffering half a second before the first highlighted line.
      run.begin = performance.now() + (free() ? 3000 : 2500);
      run.timeout = setTimeout(() => {
        if (live === run) finish(run.samples ? null : 'No audio arrived. Check the input device.');
      }, 33500);
      if (!free()) host.play();
      update();
      const count = () =>
        note(
          'Get ready · ' +
            Math.max(1, Math.ceil((run.begin + (free() ? 0 : 500) - performance.now()) / 1000)) +
            ' · ' +
            (track.label || 'Microphone'),
        );
      count();
      run.countdown = setInterval(count, 200);
    } catch (e) {
      if (id !== generation) {
        release(run);
        return;
      }
      if (live !== run) release(run);
      finish(
        e.name === 'NotAllowedError'
          ? 'Microphone blocked. Allow it for this page in your browser and in your system’s microphone settings.'
          : 'Could not open the microphone. Check your computer input and try the default device in Safari or Chrome.',
      );
    }
  }
  btn.onclick = () => {
    if (waiting || live) finish();
    else start();
  };
  el('Discard').onclick = resetPreview;
  el('Redo').onclick = start;
  async function storeTake(compare) {
    if (saving) return;
    if (saved && compare) return host.use(saved);
    if (!draft || save.disabled) return;
    const take = draft;
    saving = true;
    audio.pause();
    update();
    try {
      saved = await host.store(new File([take.blob], take.name + '.wav', { type: 'audio/wav' }));
      draft = null;
      host.done();
      note(
        take.name === '07-Real-Check'
          ? 'Saved for listening only. Find it under Recordings.'
          : 'Saved locally. Use this take in Compare or record another.',
      );
    } catch (e) {
      note('Could not save. ' + e.message + ' Your preview is still available.', true);
    } finally {
      saving = false;
      update();
    }
    if (saved && compare) host.use(saved);
  }
  save.onclick = () => storeTake(false);
  use.onclick = () => storeTake(true);
  window.addEventListener('beforeunload', (e) => {
    if (draft || saving || live) {
      e.preventDefault();
      e.returnValue = '';
    }
  });
  window.addEventListener('pagehide', () => {
    if (live || waiting) finish();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && (live || waiting)) finish('Capture stopped because the tab was hidden.');
  });
  enumerate();
  return {
    select: resetPreview,
    blocked: () => !!(live || waiting || draft || saving),
    capturing: () => !!live,
    hide: () => {
      audio.pause();
      if (live || waiting) finish();
    },
  };
}
