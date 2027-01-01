"use strict";
// Every session is a track. The wave is how much it wrote, minute by minute. When it becomes your turn the wave
// stops, and a yellow bar grows from that moment until you answer: its length is how long you have left it.
const $ = (id) => document.getElementById(id);
const YOURS = ["blocked", "error", "question", "stopped"];
const ja = (new URLSearchParams(location.search).get("lang") || navigator.language || "en").startsWith("ja");
const L = ja ? {
  none: "忘れてる事は、ない", wait: (n) => `${n}つ、返事を待ってる`, count: (r, b) => `${r} 本が作業中` + (b ? `、裏で ${b} 本` : ""),
  blocked: "許可を待ってる", error: "エラーで止まった", question: "", stopped: "途中で止まった", lost: "サーバーにつながらない。表示は古いまま。",
  cant: (k) => `${k} が読めない`, run: (n) => `作業中 ${n}`, turn: (n) => `待ち ${n}`, h: (n) => `${n}時間`, now: "今", dial: "時計", tracks: "一覧", wait0: "忘れてる事は\nない", wait1: "返事を待ってる", others: (b, d) => [b && `裏で動いてる ${b} 本`, d && `終わった ${d} 本`].filter(Boolean).join("、"), open: "Claude アプリで開く", term: "ターミナルで開く", jump: "いまの端末に出す", jumped: "出した。端末を見て", nojump: "出せなかった: ", copy: "入るコマンドをコピー", copied: "コピーした",
  tmux: "tmux の場所", clear: "片付いた", hour: "1 時間後に出す", tomorrow: "明日の朝に出す", back: "一覧に戻す", close: "閉じる", writing: "書いてる", stay: "全画面で出しっぱなし", today: (n) => `今日 ${n} トークン書いた`, more: (n) => `ほかに、もっと前に終わった会話が ${n} 本`, less: "前に終わった会話をしまう", d: "日", hr: "時間", m: "分",
} : {
  none: "Nothing forgotten", wait: (n) => n === 1 ? "1 is waiting for you" : `${n} are waiting for you`, count: (r, b) => `${r} working` + (b ? `, ${b} in the background` : ""),
  blocked: "Needs your permission", error: "Stopped on an error", question: "", stopped: "Stopped midway", lost: "Lost the server. What you see is old.",
  cant: (k) => `Cannot read ${k}`, run: (n) => `${n} working`, turn: (n) => `${n} waiting`, h: (n) => `${n}h`, now: "now", dial: "Dial", tracks: "Tracks", wait0: "nothing forgotten", wait1: "waiting for you", others: (b, d) => [b && `${b} in the background`, d && `${d} finished`].filter(Boolean).join(", "), open: "Open in the Claude app", term: "Open in iTerm2", jump: "Show in my terminal", jumped: "Done. Look at your terminal", nojump: "Could not: ", copy: "Copy the command", copied: "Copied",
  tmux: "tmux", clear: "Dealt with", hour: "Remind me in 1 hour", tomorrow: "Remind me tomorrow", back: "Put it back", close: "Close", writing: "writing", stay: "Full screen, stay awake", today: (n) => `${n} tokens written today`, more: (n) => `${n} more finished earlier`, less: "Hide the ones that finished earlier", d: "d", hr: "h", m: "m",
};
document.documentElement.lang = ja ? "ja" : "en";
let view = new URLSearchParams(location.search).get("view") || localStorage.getItem("view") || "dial", S = null, skew = 0, unfolded = false, called = "", hours = Number(localStorage.getItem("hours")) || 6, drawn = "", shown = null;
const still = matchMedia("(prefers-reduced-motion: reduce)");
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const ago = (s) => { const m = Math.max(0, Math.floor(s / 60)); return m < 60 ? `${m}${L.m}` : m < 1440 ? `${Math.floor(m / 60)}${L.hr}${String(m % 60).padStart(2, "0")}` : `${Math.floor(m / 1440)}${L.d}`; };
const clock = () => Date.now() / 1000 + skew;
const hue = (name) => { const i = S.accounts.findIndex((a) => a.name === name), c = S.accounts[i]; return c && /^#[0-9a-f]{6}$/i.test(c.color) ? c.color : `var(--a${Math.max(0, i) % 4})`; };

function render() {
  Dial.news(S.sessions);
  const mine = S.sessions.filter((s) => YOURS.includes(s.state)), n = (st) => S.sessions.filter((s) => s.state === st).length;
  $("answer").textContent = mine.length ? L.wait(mine.length) : L.none;
  document.title = mine.length ? `(${mine.length}) ${L.wait(mine.length)}` : L.none;
  const midnight = new Date(); midnight.setHours(0, 0, 0, 0);
  const wrote = S.sessions.reduce((a, s) => a + s.minutes.reduce((x, [m, v]) => x + (m * 60 >= midnight / 1000 ? v : 0), 0), 0);
  $("count").replaceChildren(L.count(n("running"), n("background")), el("br"), L.today(new Intl.NumberFormat(ja ? "ja" : "en", { notation: "compact", maximumFractionDigits: 1 }).format(wrote)));
  // Rebuild the rows only when something a person can see has changed, so focus and hover survive.
  const old = (s) => !YOURS.includes(s.state) && s.state !== "running" && S.now - s.since > hours * 3600, folded = unfolded ? [] : S.sessions.filter(old);
  const sig = JSON.stringify([hours, unfolded, S.sessions.map((s) => [s.key, s.state, s.title, s.question, s.tool, s.since]), S.accounts]);
  if (sig !== drawn) {
    drawn = sig;
    const focus = document.activeElement?.dataset?.key, list = $("tracks"); list.replaceChildren(); let last = null;
    for (const s of S.sessions) {
      if (folded.includes(s)) continue;
      const g = YOURS.includes(s.state) ? "yours" : s.state;
      if (last && g !== last) list.append(el("li", "gap"));
      last = g;
      const li = el("li"), b = el("button", `t ${g} ${s.state}`), name = el("span", "n"), w = el("span", "w"), sub = el("small"), acc = el("i", "", s.account);
      b.type = "button"; b.dataset.key = s.key; b.style.setProperty("--acc", hue(s.account));
      sub.append(acc, document.createTextNode(`  ${s.project}${s.host ? "  @" + s.host : ""}`));
      name.append(el("b", "", s.title), sub); b.append(name, w);
      if (g === "yours") { const h = el("span", "hold"); h.append(el("q", "", s.question || L[s.state]), el("em")); w.append(h); }
      if (s.state === "running") w.append(el("span", "now", s.tool || L.writing));
      b.onclick = () => openCard(s.key); li.append(b); list.append(li);
      if (s.key === focus) b.focus();
    }
    if (folded.length || unfolded) {
      const li = el("li"), b = el("button", "fold", unfolded ? L.less : L.more(folded.length)); b.type = "button"; b.dataset.key = "fold"; b.onclick = () => { unfolded = !unfolded; render(); }; li.append(b); list.append(li);
      if (focus === "fold") b.focus();
    }
  }
  $("h-n").textContent = mine.length; $("h-t").textContent = mine.length ? L.wait1 : L.wait0; $("hub").dataset.any = mine.length ? "1" : "0";
  const cs = JSON.stringify(S.sessions.map((s) => [s.key, s.state, s.title, s.question, s.tool, Math.floor((S.now - s.since) / 60)]));
  if (cs !== called) {
    called = cs; const focus = document.activeElement?.closest("#calls") && document.activeElement.dataset.key, ol = $("calls"); ol.replaceChildren();
    for (const s of S.sessions.filter((s) => YOURS.includes(s.state) || s.state === "running")) {
      const li = el("li"), yours = YOURS.includes(s.state), b = el("button", yours ? "yours" : ""), h = el("b"), sm = el("small"), where = [s.account, s.host && "@" + s.host].filter(Boolean).join(" ");
      b.type = "button"; b.dataset.key = s.key; b.style.setProperty("--acc", hue(s.account)); h.append(el("span", "", s.title), el("em", "", yours ? ago(S.now - s.since) : s.tool || L.writing));
      sm.append(yours ? el("i", "", where + "  ") : where, yours ? s.question || L[s.state] : ""); b.append(h, sm); b.onclick = () => openCard(s.key);
      b.onmouseenter = b.onfocus = () => Dial.heat(s.key); b.onmouseleave = b.onblur = () => Dial.heat(null); li.append(b); ol.append(li); if (focus === s.key) b.focus();
    }
    const rest = L.others(n("background"), n("done")); if (rest) ol.append(el("li", "rest", rest));
  }
  const box = $("accounts"); box.replaceChildren();
  for (const a of S.accounts) {
    const of = S.sessions.filter((s) => s.account === a.name), li = el("li"); li.style.setProperty("--acc", hue(a.name));
    li.append(el("strong", "", a.name), document.createTextNode(`  ${L.run(of.filter((s) => s.state === "running").length)}  ${L.turn(of.filter((s) => YOURS.includes(s.state)).length)}`));
    for (const m of S.meters.filter((m) => m.account === a.name)) {
      const t = el("meter"); t.max = 100; t.high = 85; t.optimum = 0; t.value = Number(m.percent) || 0;
      li.append(el("div", "", `${m.label} ${Math.round(Number(m.percent) || 0)}%`), t);
    }
    box.append(li);
  }
  const it = $("items"); it.replaceChildren(); const today = new Date().toLocaleDateString("sv");
  for (const i of S.items.slice(0, 12)) {
    const li = el("li", i.due && i.due < today ? "late" : ""), safe = /^https?:\/\//.test(i.url || ""), t = (i.due ? i.due.slice(5) + " " : "") + String(i.title || "").slice(0, 60);
    if (safe) { const a = el("a", "", t); a.href = i.url; a.target = "_blank"; a.rel = "noopener"; li.append(a); } else li.textContent = t;
    it.append(li);
  }
  const bad = Object.entries(S.errors).map(([k, v]) => `${L.cant(k)}: ${v}`).join("\n");
  $("problem").textContent = bad; $("problem").hidden = !bad;
  if (shown && $("card").open && !S.sessions.some((s) => s.key === shown)) $("card").close();
  fitRows();
}

// Everything should be on one screen. Your turn and running keep their height; the rest gives way.
function fitRows() {
  const rows = [...document.querySelectorAll(".t")]; if (!rows.length) return;
  const big = (r) => r.classList.contains("yours") || r.classList.contains("running"), heavy = rows.filter(big).length, light = rows.length - heavy;
  const room = innerHeight - $("tape").getBoundingClientRect().top - scrollY - 24 - 110 - 14 - ($("tracks").querySelector(".fold")?.offsetHeight || 0) - ($("problem").offsetHeight || 0) - document.querySelector("footer").offsetHeight - 42 - document.querySelectorAll(".gap").length * 14;
  const h = light ? Math.max(17, Math.min(46, Math.floor((room - heavy * 46) / light))) : 46;
  for (const r of rows) { const mini = !big(r); r.style.setProperty("--row", mini ? `${h}px` : "46px"); r.classList.toggle("thin", mini && h < 38); }
}
addEventListener("resize", () => { if (S) fitRows(); });

// All sessions poured into one river, on the same time axis as the tracks above.
function sea(x0, x1, now, v, ms) {
  const cv = $("sea"), dpr = Math.min(2, devicePixelRatio || 1), W = cv.clientWidth, H = cv.clientHeight, left = cv.getBoundingClientRect().left, t0 = $("tape").getBoundingClientRect().left;
  if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
  const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const a = x0 + t0 - left, span = x1 - x0, N = 160, mins = hours * 60, raw = [], order = S.accounts.map((c) => c.name);
  for (const s of [...S.sessions].sort((p, q) => order.indexOf(p.account) - order.indexOf(q.account) || (p.key < q.key ? -1 : 1))) {
    const b = new Float32Array(N + 1); let any = 0;
    for (const [m, n] of s.minutes) { const i = Math.round((1 - (now - m * 60 - 30) / 60 / mins) * N); if (i >= 0 && i <= N) { b[i] += n; any = 1; } }
    if (!any) continue;
    const y = new Float32Array(N + 1);      // a wide bell, so bursts become swells
    for (let i = 0; i <= N; i++) { let q = 0, w = 0; for (let k = -7; k <= 7; k++) { const j = i + k; if (j < 0 || j > N) continue; const z = Math.exp(-k * k / 14); q += b[j] * z; w += z; } y[i] = Math.sqrt(q / w); }
    raw.push({ s, y });
  }
  const sum = new Float32Array(N + 1); for (const r of raw) for (let i = 0; i <= N; i++) sum[i] += r.y[i];
  const top = Math.max(60, ...sum), k = H * .94 / top, base = sum.map((z) => (H - z * k) / 2); const seen = {};
  for (const { s, y } of raw) {
    const c = hue(s.account), color = c.startsWith("var") ? v(c.slice(4, -1)) : c, n = seen[s.account] = (seen[s.account] || 0) + 1, sway = (i) => still.matches ? 0 : Math.sin(ms / 1500 + i / 9) * 1.6;
    const P = (i, q) => [a + i / N * span, q + sway(i)];
    g.beginPath(); for (let i = 0; i <= N; i++) { const [x, q] = P(i, base[i]); i ? g.lineTo(x, q) : g.moveTo(x, q); }
    for (let i = N; i >= 0; i--) { const [x, q] = P(i, base[i] + y[i] * k); g.lineTo(x, q); }
    for (let i = 0; i <= N; i++) base[i] += y[i] * k;
    g.globalAlpha = YOURS.includes(s.state) ? .95 : .28 + .5 * ((n * 5) % 7) / 7; g.fillStyle = YOURS.includes(s.state) ? v("--hold") : color; g.fill();
  }
  g.globalAlpha = 1;
}

function paint(ms) {
  requestAnimationFrame(paint);
  if (!S || document.hidden || (still.matches && ms - (paint.at || -1e9) < 1000) || ms - (paint.at || 0) < (view === "dial" ? 15 : 33)) return;
  paint.at = ms;
  if (view === "dial") { const c0 = getComputedStyle(document.documentElement); return Dial.frame($("clockface"), $("clockback"), clock(), ms, (k) => c0.getPropertyValue(k).trim(), still.matches); }
  const cv = $("wave"), box = cv.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1), css = getComputedStyle(document.documentElement), v = (k) => css.getPropertyValue(k).trim();
  if (cv.width !== Math.round(box.width * dpr) || cv.height !== Math.round(box.height * dpr)) { cv.width = Math.round(box.width * dpr); cv.height = Math.round(box.height * dpr); }
  const g = cv.getContext("2d"), now = clock(); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, box.width, box.height);
  const first = document.querySelector(".t .w"); if (!first) return;
  const r0 = first.getBoundingClientRect(), x0 = r0.left - box.left, x1 = r0.right - box.left; sea(x0, x1, now, v, ms); const W = x1 - x0, px = W / (hours * 60), X = (t) => x1 - (now - t) / 60 * px;
  // hour lines
  g.font = `12px ${css.fontFamily}`; g.textAlign = "left"; g.strokeStyle = v("--line"); g.fillStyle = v("--faint"); g.lineWidth = 1;
  const step = hours <= 3 ? 1800 : hours <= 6 ? 3600 : hours <= 12 ? 7200 : 14400, off = new Date().getTimezoneOffset() * 60;
  for (let t = Math.ceil((now - hours * 3600 - off) / step) * step + off; t < now; t += step) {
    const x = Math.round(X(t)) + .5; g.globalAlpha = .55; g.beginPath(); g.moveTo(x, 18); g.lineTo(x, box.height); g.stroke(); g.globalAlpha = 1;
    if (x < x1 - 60 && step / 60 * px > 46) g.fillText(new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }), x + 5, 13);
  }
  const by = new Map(S.sessions.map((s) => [s.key, s])), cols = Math.max(1, Math.floor(W / 4)), cell = W / cols;
  for (const row of document.querySelectorAll(".t")) {
    const s = by.get(row.dataset.key); if (!s) continue;
    const r = row.querySelector(".w").getBoundingClientRect(), y0 = r.top - box.top, h = r.height, mid = y0 + h / 2, live = s.state === "running", mine = YOURS.includes(s.state), quiet = s.state === "quiet";
    g.fillStyle = v("--lane"); g.fillRect(x0, y0, W, h);
    const bins = new Float32Array(cols);
    for (const [m, n] of s.minutes) { const i = Math.floor((X(m * 60 + 30) - x0) / cell); if (i >= 0 && i < cols) bins[i] += n; }
    const c = getComputedStyle(row).getPropertyValue("--acc").trim(), color = c.startsWith("var") ? v(c.slice(4, -1)) : c;
    g.fillStyle = color; let peak = 400; for (const b of bins) peak = Math.max(peak, b);
    for (let i = 0; i < cols; i++) {
      if (!bins[i]) continue;
      let a = Math.sqrt(bins[i] / peak); const age = (cols - i) * cell;
      if (live && !still.matches && age < 90) a *= .72 + .28 * Math.sin(ms / 190 + i * 1.7);       // the newest part breathes
      const hh = Math.max(2, a * h * .92); g.globalAlpha = quiet ? .5 : live ? 1 : .62;
      g.fillRect(x0 + i * cell, mid - hh / 2, Math.max(1, cell - 1), hh);
    }
    g.globalAlpha = 1;
    if (mine) {
      const m0 = now - s.since;
      const from = Math.max(x0, Math.min(X(s.since), x1 - (m0 < 3600 ? 74 : 104))), hold = row.querySelector(".hold");
      g.fillStyle = v("--hold"); g.fillRect(from, y0, x1 - from, h);
      hold.style.width = `${x1 - from}px`; hold.classList.toggle("short", x1 - from < 420); hold.querySelector("em").textContent = ago(now - s.since);
    } else if (live) {
      const pulse = still.matches ? .8 : .55 + .45 * Math.sin(ms / 420), sweep = g.createLinearGradient(x1 - 130, 0, x1, 0);
      sweep.addColorStop(0, "transparent"); sweep.addColorStop(1, color); g.globalAlpha = .1 + .22 * pulse; g.fillStyle = sweep; g.fillRect(x1 - 130, y0, 130, h);
      g.globalAlpha = 1; g.fillStyle = color; g.fillRect(x1 - 3, y0, 3, h);
    } else if (s.state === "background") {
      g.strokeStyle = color; g.globalAlpha = .7; g.setLineDash([3, 7]); g.lineDashOffset = still.matches ? 0 : ms / 90; g.beginPath(); g.moveTo(Math.max(x0, X(s.since)), mid); g.lineTo(x1, mid); g.stroke(); g.setLineDash([]); g.globalAlpha = 1;
    }
  }
}

function openCard(key) {
  const s = S.sessions.find((x) => x.key === key); if (!s) return; shown = key;
  $("c-title").textContent = s.title; $("c-ask").textContent = s.question || ""; $("c-ask").hidden = !s.question; $("c-tail").textContent = s.tail || "";
  $("c-meta").textContent = [s.account, s.host, s.cwd, s.tmux && `${L.tmux} ${s.tmux}`].filter(Boolean).join("  ");
  const acts = $("c-acts"); acts.replaceChildren(); const add = (t, fn, cls) => { const b = el("button", cls, t); b.type = "button"; b.onclick = fn; acts.append(b); return b; };
  const post = (path, body) => fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Did-I-Forget": "1" }, body: JSON.stringify(body) });
  const here = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname), cmd = (here && s.attach_here) || s.attach, mac = /Mac/.test(navigator.platform) && navigator.maxTouchPoints < 2;
  const link = (t, href, cls) => { const a = el("a", cls, t); a.href = href; if (href.startsWith("https:")) { a.target = "_blank"; a.rel = "noopener"; } acts.append(a); };
  if (cmd && mac) link(L.term, "iterm2:/command?c=" + encodeURIComponent(cmd), "go");
  if (cmd) { const b = add(L.jump, async () => { b.disabled = true; const r = await post("/api/jump", { key }).then((x) => x.json()).catch(() => ({ why: "?" })); b.disabled = false; b.textContent = r.ok ? L.jumped : L.nojump + r.why; }, mac ? "" : "go"); }
  if (/^https:\/\/claude\.ai\/code\/session_/.test(s.remote)) link(L.open, s.remote, cmd ? "" : "go");
  if (cmd) { const b = add(L.copy, async () => { await navigator.clipboard.writeText(cmd); b.textContent = L.copied; }); }
  const mark = async (at, until) => { await post("/api/mark", { key, at, until }); $("card").close(); load(); };
  const dawn = new Date(); dawn.setDate(dawn.getDate() + 1); dawn.setHours(8, 0, 0, 0);
  if (s.state === "quiet") add(L.back, () => mark(null, null));
  else if (s.state !== "running") { add(L.clear, () => mark(s.at, null)); add(L.hour, () => mark(s.at, clock() + 3600)); add(L.tomorrow, () => mark(s.at, dawn / 1000)); }
  add(L.close, () => $("card").close()); $("card").showModal(); $("c-tail").scrollTop = 1e6;
}

async function load() {
  try { const r = await fetch("/api/state", { cache: "no-store" }); if (!r.ok) throw 0; S = await r.json(); skew = S.now - Date.now() / 1000; render(); }
  catch { $("problem").textContent = L.lost; $("problem").hidden = false; }
}
for (const h of [3, 6, 12, 24]) {
  const b = el("button", "", L.h(h)); b.type = "button"; b.setAttribute("aria-pressed", h === hours);
  b.onclick = () => { hours = h; localStorage.setItem("hours", h); for (const x of $("span").children) x.setAttribute("aria-pressed", x === b); if (S) render(); };
  $("span").append(b);
}
function show(v) { view = v === "tracks" ? "tracks" : "dial"; document.documentElement.dataset.view = view; localStorage.setItem("view", view); for (const b of $("view").children) b.setAttribute("aria-pressed", b.dataset.v === view); drawn = ""; if (S) render(); }
for (const v of ["dial", "tracks"]) { const b = el("button", "", L[v]); b.type = "button"; b.dataset.v = v; b.onclick = () => show(v); $("view").append(b); }
show(view);
$("clockface").onclick = (e) => { const s = Dial.at($("clockface"), e); if (s) openCard(s.key); };
$("clockface").onmousemove = (e) => { const s = Dial.at($("clockface"), e); Dial.heat(s && s.key); $("clockface").title = s ? s.title : ""; }; $("clockface").onmouseleave = () => Dial.heat(null);
let lock = null;
const awake = async () => { try { if (document.fullscreenElement && !lock) { lock = await navigator.wakeLock.request("screen"); lock.onrelease = () => { lock = null; }; } else if (!document.fullscreenElement) lock?.release(); } catch { /* not supported: the page still works */ } };
$("stay").textContent = L.stay; $("stay").onclick = () => document.documentElement.requestFullscreen?.(); $("stay").hidden = !document.fullscreenEnabled;
document.addEventListener("fullscreenchange", () => { $("stay").hidden = !!document.fullscreenElement; awake(); }); document.addEventListener("visibilitychange", () => { if (!document.hidden) awake(); });
const tick = () => { $("clock").textContent = $("h-c").textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }); };
tick(); setInterval(tick, 5000); load(); setInterval(load, 3000); requestAnimationFrame(paint);
