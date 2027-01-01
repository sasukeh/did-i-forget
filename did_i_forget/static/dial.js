"use strict";
// A working clock whose face is your sessions. The last twelve hours go once round, so the hour hand is always "now".
// One ring per session. Light is what it wrote; an amber arc is how long it has been waiting for you.
const Dial = (() => {
  const TAU = Math.PI * 2, HALF = 43200, BINS = 720;
  let rings = [], sig = "", sparks = [], waves = [], sums = new Map(), states = new Map(), geo = null, hot = null;
  const angle = (t) => { const d = new Date(t * 1000); return ((d.getHours() % 12) * 3600 + d.getMinutes() * 60 + d.getSeconds() + (t % 1)) / HALF * TAU - Math.PI / 2; };
  const make = (w, h) => { const c = document.createElement("canvas"); c.width = Math.max(1, w); c.height = Math.max(1, h); return c; };
  const rgba = (hex, a) => `rgba(${parseInt(hex.slice(1, 3), 16)},${parseInt(hex.slice(3, 5), 16)},${parseInt(hex.slice(5, 7), 16)},${a})`;

  // Called after every poll: remembers what changed, so that the sparks are real events and not decoration.
  function news(sessions) {
    for (const s of sessions) {
      const n = s.minutes.reduce((a, m) => a + m[1], 0), before = sums.get(s.key), was = states.get(s.key);
      if (before !== undefined && n > before) { const r = rings.find((x) => x.s.key === s.key); if (r) r.burst = (r.burst || 0) + Math.min(150, 14 + Math.sqrt(n - before) * 3); }
      if (was && !YOURS.includes(was) && YOURS.includes(s.state)) waves.push({ key: s.key, at: performance.now() });
      sums.set(s.key, n); states.set(s.key, s.state);
    }
  }

  function layout(W, H, v) {
    const R = Math.min(W, H) / 2 * .9, inner = R * .37, list = S.sessions.filter((s) => YOURS.includes(s.state) || s.state === "running" || (s.minutes.length && s.minutes.at(-1)[0] * 60 > S.now - HALF));
    const pitch = Math.min(R * .085, (R - inner) / Math.max(1, list.length)), old = new Map(rings.map((r) => [r.s.key, r]));
    rings = list.map((s, i) => { const c = hue(s.account); return { s, r: R - pitch * (i + .5), color: c.startsWith("var") ? v(c.slice(4, -1)) : c, burst: old.get(s.key)?.burst || 0 }; });
    return { W, H, R, inner, pitch, cx: W / 2, cy: H / 2 };
  }

  // Two canvases: everything that changes by the minute sits still on the lower one, only moving light is on the upper one.
  function still_(g, now, v, dark) {
    const { R, pitch } = geo, a1 = angle(now); g.lineCap = "butt";
    g.strokeStyle = v("--line"); g.fillStyle = v("--faint"); g.textAlign = "center"; g.textBaseline = "middle"; g.font = `500 ${Math.max(11, R * .036)}px "DIN Alternate","Bahnschrift","Avenir Next",sans-serif`;
    for (let i = 0; i < 60; i++) {
      const a = i / 60 * TAU - Math.PI / 2, big = i % 5 === 0, q = R + 5, l = big ? R * .028 : R * .012;
      g.globalAlpha = big ? .95 : .45; g.lineWidth = big ? 2 : 1; g.beginPath(); g.moveTo(Math.cos(a) * q, Math.sin(a) * q); g.lineTo(Math.cos(a) * (q + l), Math.sin(a) * (q + l)); g.stroke();
      if (big) { g.globalAlpha = 1; g.fillText(String(i / 5 || 12), Math.cos(a) * (q + l + R * .038), Math.sin(a) * (q + l + R * .038)); }
    }
    for (const { s, r, color } of rings) {
      const mine = YOURS.includes(s.state), live = s.state === "running";
      g.globalAlpha = dark ? .2 : .35; g.strokeStyle = mine ? v("--hold") : color; g.lineWidth = 1; g.beginPath(); g.arc(0, 0, r, 0, TAU); g.stroke();
      const bins = new Float32Array(BINS); let peak = 400;
      for (const [m, n] of s.minutes) { const k = BINS - 1 - Math.floor((now - m * 60 - 30) / 60); if (k >= 0 && k < BINS) bins[k] += n; }
      for (const b of bins) peak = Math.max(peak, b);
      g.strokeStyle = color;
      for (let k = 0; k < BINS; k++) {
        if (!bins[k]) continue;
        const age = (BINS - 1 - k) / BINS, a = a1 - (BINS - k) / BINS * TAU, fade = (1 - age) ** 1.3;
        g.globalAlpha = (live ? .5 : .38) + (live ? .5 : .5) * fade; g.lineWidth = Math.max(2, (bins[k] / peak) ** .42 * pitch * .92);
        g.beginPath(); g.arc(0, 0, r, a, a + TAU / BINS * .78); g.stroke();
      }
    }
    g.globalAlpha = 1;
  }

  // Drawn after the bloom, so that two arcs side by side stay two.
  function arcs(g, now, v, dark) {
    const { pitch } = geo, a1 = angle(now);
    for (const { s, r } of rings) {
      if (!YOURS.includes(s.state)) continue;
      const a0 = a1 - Math.min(TAU, Math.max(.035, (now - s.since) / HALF * TAU)), k = g.getTransform().a;
      g.globalAlpha = .95; g.strokeStyle = v("--hold"); g.lineWidth = pitch * .8; if (dark) { g.shadowColor = rgba("#ffb52e", .75); g.shadowBlur = pitch * 1.5 * k; }
      g.beginPath(); g.arc(0, 0, r, a0, a1); g.stroke(); g.shadowBlur = 0;
    }
    g.globalAlpha = 1;
  }

  function frame(cv, back, now, ms, v, calm) {
    const dpr = Math.min(2, devicePixelRatio || 1), W = cv.clientWidth, H = cv.clientHeight, dark = !matchMedia("(prefers-color-scheme: light)").matches; if (!W || !H) return;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); back.width = cv.width; back.height = cv.height; sig = ""; }
    const key = [W, H, dark, Math.floor(now / 20), S.sessions.map((s) => s.key + s.state + s.since + (s.minutes.at(-1) || "")).join()].join("|");
    if (key !== sig) {
      sig = key; geo = layout(W, H, v); const g = back.getContext("2d"); g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, back.width, back.height); g.setTransform(dpr, 0, 0, dpr, geo.cx * dpr, geo.cy * dpr); still_(g, now, v, dark);
      if (dark) {       // bloom: the picture itself, small, blurred, and added back
        const glow = make(cv.width / 6, cv.height / 6), b = glow.getContext("2d"); b.filter = "blur(2.6px) saturate(1.3)"; b.drawImage(back, 0, 0, glow.width, glow.height);
        g.setTransform(1, 0, 0, 1, 0, 0); g.globalCompositeOperation = "lighter"; g.imageSmoothingQuality = "high"; for (const k of [1, .5]) { g.globalAlpha = k; g.drawImage(glow, 0, 0, cv.width, cv.height); } g.globalCompositeOperation = "source-over"; g.globalAlpha = 1;
      }
      g.setTransform(dpr, 0, 0, dpr, geo.cx * dpr, geo.cy * dpr); arcs(g, now, v, dark);
    }
    const { R, inner, pitch, cx, cy } = geo, g = cv.getContext("2d"), a1 = angle(now), hold = v("--hold"), add = dark ? "lighter" : "source-over"; g.lineCap = "butt";
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, cv.width, cv.height); g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
    g.setTransform(dpr, 0, 0, dpr, cx * dpr, cy * dpr); g.globalCompositeOperation = "source-over"; g.globalAlpha = 1;

    // the hand: a wedge of light that has just passed
    const sweep = g.createConicGradient(a1 - .55, 0, 0); sweep.addColorStop(0, rgba("#ffffff", 0)); sweep.addColorStop(.55 / TAU, dark ? "rgba(214,240,246,.15)" : "rgba(16,48,60,.11)"); sweep.addColorStop(.55 / TAU + .0005, rgba("#ffffff", 0));
    g.fillStyle = sweep; g.beginPath(); g.arc(0, 0, R + 4, a1 - .55, a1); g.arc(0, 0, inner, a1, a1 - .55, true); g.fill();
    g.strokeStyle = v("--ink"); g.lineWidth = 1.5; g.beginPath(); g.moveTo(Math.cos(a1) * inner, Math.sin(a1) * inner); g.lineTo(Math.cos(a1) * (R + 4), Math.sin(a1) * (R + 4)); g.stroke();

    for (const ring of rings) {
      const { s, r, color } = ring, mine = YOURS.includes(s.state), on = hot === s.key;
      if (mine) {
        const len = Math.min(TAU, Math.max(.035, (now - s.since) / HALF * TAU)), a0 = a1 - len, w = pitch * .8;
        if (!calm) { g.globalAlpha = .1 + .1 * Math.sin(ms / 900 + r); g.strokeStyle = "#fff"; g.lineWidth = w; g.beginPath(); g.arc(0, 0, r, a0, a1); g.stroke(); }
                if (!calm) { const p = a0 + ((ms / 5200 + r / 97) % 1) * len, q = Math.min(.5, len * .4); for (let i = 0; i < 9; i++) { const e = p - q * i / 9; if (e < a0 || e > a1) continue; g.globalAlpha = .5 * (1 - i / 9) ** 2; g.strokeStyle = "#fff"; g.lineWidth = w; g.beginPath(); g.arc(0, 0, r, Math.max(a0, e - q / 9), e); g.stroke(); } }
      } else if (s.state === "running") {
        const x = Math.cos(a1) * r, y = Math.sin(a1) * r, flick = calm ? 1 : .8 + .2 * Math.sin(ms / 110 + r), q = Math.min(pitch, R * .05) * (.85 + .25 * flick + Math.min(.9, ring.burst / 90));
        g.globalCompositeOperation = add;
        for (let i = 0; i < 26; i++) { g.globalAlpha = .5 * (1 - i / 26) ** 2 * flick; g.strokeStyle = color; g.lineWidth = pitch * .5 * (1 - i / 32); g.beginPath(); g.arc(0, 0, r, a1 - (i + 1) * .012, a1 - i * .012 + .002); g.stroke(); }
        const f = g.createRadialGradient(x, y, 0, x, y, q); f.addColorStop(0, dark ? "rgba(255,255,255,.95)" : color); f.addColorStop(.16, rgba(color, .85)); f.addColorStop(.5, rgba(color, .22)); f.addColorStop(1, rgba(color, 0)); g.globalAlpha = 1; g.fillStyle = f; g.beginPath(); g.arc(x, y, q, 0, TAU); g.fill();
        g.globalCompositeOperation = "source-over";
        if (!calm) {
          const due = Math.random() < .42 ? 1 : 0, n = due + Math.min(7, Math.ceil(ring.burst / 9)); ring.burst = Math.max(0, ring.burst - n);
          for (let i = 0; i < n && sparks.length < 900; i++) { const back = a1 - Math.PI / 2 + (Math.random() - .5) * 1.5, sp = (.25 + Math.random() ** 2 * 2.1) * R / 420; sparks.push({ x, y, vx: Math.cos(back) * sp, vy: Math.sin(back) * sp, life: 1, d: .005 + Math.random() * .013, color, z: .7 + Math.random() * 1.5 }); }
        }
      } else if (s.state === "background") {
        g.globalAlpha = .55; g.strokeStyle = color; g.lineWidth = 1.5; g.setLineDash([2, 9]); g.lineDashOffset = calm ? 0 : -ms / 70; g.beginPath(); g.arc(0, 0, r, a1 - Math.min(TAU, (now - s.since) / HALF * TAU), a1); g.stroke(); g.setLineDash([]);
      }
      if (on) { g.globalAlpha = .9; g.strokeStyle = v("--ink"); g.lineWidth = 1.5; for (const d of [-.5, .5]) { g.beginPath(); g.arc(0, 0, r + pitch * d, 0, TAU); g.stroke(); } }
    }
    g.globalCompositeOperation = add;
    sparks = sparks.filter((p) => (p.life -= p.d) > 0);
    for (const p of sparks) { p.x += p.vx; p.y += p.vy; p.vx *= .985; p.vy *= .985; g.globalAlpha = p.life ** 1.5; g.fillStyle = p.color; g.beginPath(); g.arc(p.x, p.y, p.z * (.5 + p.life * .6), 0, TAU); g.fill(); }
    waves = waves.filter((w) => ms - w.at < 2600);      // a session has just handed the ball to you
    for (const w of waves) { const ring = rings.find((x) => x.s.key === w.key), t = Math.max(0, (ms - w.at) / 2600); if (!ring) continue; g.globalAlpha = (1 - t) ** 2; g.strokeStyle = hold; g.lineWidth = 2 + 10 * (1 - t); g.beginPath(); g.arc(0, 0, ring.r + (R * 1.1 - ring.r) * t, 0, TAU); g.stroke(); }
    if (!calm) { const q = (now % 60) / 60 * TAU - Math.PI / 2; g.globalAlpha = .9; g.fillStyle = v("--ink"); g.beginPath(); g.arc(Math.cos(q) * (R + 5), Math.sin(q) * (R + 5), 2.4, 0, TAU); g.fill(); }
    g.globalCompositeOperation = "source-over"; g.globalAlpha = 1;
  }

  const at = (cv, e) => { if (!geo) return null; const b = cv.getBoundingClientRect(), d = Math.hypot(e.clientX - b.left - geo.cx, e.clientY - b.top - geo.cy); return rings.find((r) => Math.abs(r.r - d) <= geo.pitch / 2)?.s || null; };
  return { frame, news, at, heat: (k) => { hot = k; }, spark: (k, n) => { const r = rings.find((x) => x.s.key === k); if (r) r.burst = n; } };
})();
