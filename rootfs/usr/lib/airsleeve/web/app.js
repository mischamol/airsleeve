const $ = (s) => document.querySelector(s);
const kiosk = new URLSearchParams(location.search).has("kiosk") || sessionStorage.kiosk === "1";
if (kiosk) sessionStorage.kiosk = "1";

// ---- Helpers ----
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && typeof v !== "string") e[k] = v;
    else if (v !== undefined && v !== null) e.setAttribute(k, v);
  }
  e.append(...kids.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false));
  return e;
}
const ICONS = {
  play: ["M7 4.500v15l12.500-7.500z", 1], pause: ["M7 4.500h3.500v15H7zM13.500 4.500H17v15h-3.500z", 1],
  next: ["M5 5v14l10-7zM16.500 5H19v14h-2.500z", 1], previous: ["M19 5v14L9 12zM5 5h2.500v14H5z", 1],
  shuffle: ["M3 7h3.500c4 0 6 10 10 10H21M3 17h3.500c1.500 0 2.700-1.400 3.800-3.100M13.200 9.500c1-1.500 2-2.500 3.300-2.500H21M18.500 4.500 21 7l-2.500 2.500M18.500 14.500 21 17l-2.500 2.500"],
  loop: ["M4 11V9.500A3.500 3.500 0 0 1 7.500 6H20M17.500 3.500 20 6l-2.500 2.500M20 13v1.500a3.500 3.500 0 0 1-3.500 3.500H4M6.500 20.500 4 18l2.500-2.500"],
  low: ["M4 9.500v5h3.500L12 18.500v-13L7.500 9.500z"], high: ["M3 9.500v5h3.500L11 18.500v-13L6.500 9.500zM15 9a4.500 4.500 0 0 1 0 6M17.700 6a8.500 8.500 0 0 1 0 12"],
  airplay: ["M6 17H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-1M12 14.500l5 6H7z"],
  note: ["M9 17.500V5.500l10-2v12M9 17.500a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM19 15.500a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0z"],
  output: ["M7 3h10a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM15 14.500a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM12 7h.01"],
  dsp: ["M6 4v7M6 15v5M12 4v2M12 10v10M18 4v9M18 17v3M4 13h4M10 8h4M16 15h4"],
  screen: ["M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zM9 20.500h6"],
  restart: ["M19.500 12a7.500 7.500 0 1 1-2.200-5.300L19.500 9M19.500 4v5h-5"],
  power: ["M12 3v8M7.500 6a8 8 0 1 0 9 0"],
  settings: ["M4 7h9M19 7h1M4 17h1M11 17h9M18.500 7a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM10.500 17a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0z"],
  network: ["M3 9.500a13 13 0 0 1 18 0M6.200 13a8.500 8.500 0 0 1 11.600 0M9.300 16.300a4 4 0 0 1 5.400 0M12 19.500h.01"],
  update: ["M12 4v11M7.500 10.500 12 15l4.500-4.500M5 20h14"], status: ["M12 11v5.500M12 7.500h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z"],
  music: ["M4 5v14M8.500 5v14M12.500 5.800l3-.8 4.500 13.500-3 1z"],
  radio: ["M5 9h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1zM7 9l10-5M11 14.500a2 2 0 1 1-4 0 2 2 0 0 1 4 0zM14 13h3M14 16h3"],
  folder: ["M4 6h5l2 2.500h8a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1z"],
  backup: ["M4 4h16v5H4zM6 9v11h12V9M12 12v5M9.500 14.500L12 17l2.500-2.500"],
  disk: ["M8 3h8v6H8zM6 9h12v9a3 3 0 0 1-3 3H9a3 3 0 0 1-3-3zM11 6h.01M13.500 6h.01"],
  star: ["M12 4l2.500 5.100 5.600.8-4 4 .9 5.600-5-2.600-5 2.600.9-5.600-4-4 5.600-.8z"], starred: ["M12 4l2.500 5.100 5.600.8-4 4 .9 5.600-5-2.600-5 2.600.9-5.600-4-4 5.600-.8z", 1],
  move: ["M12 3.500v17M3.500 12h17M9.500 6 12 3.500 14.500 6M9.500 18l2.500 2.500 2.500-2.500M6 9.500 3.500 12 6 14.500M18 9.500l2.500 2.500-2.500 2.500"],
  edit: ["M4 20l1-4.500L16.500 4l3.500 3.500L8.500 19zM14 6.500l3.500 3.500"], trash: ["M4.500 7h15M9.500 7V4.500h5V7M6.500 7l1 13h9l1-13M10 11v5.500M14 11v5.500"],
  back: ["M14.500 5l-7 7 7 7"], go: ["M9.500 5l7 7-7 7"],
};
function icon(n) {
  const [d, f] = ICONS[n], s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS(s.namespaceURI, "path");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", f ? "i f" : "i"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", d); s.append(p);
  return s;
}
const folderName = () => folder.split("/").filter((x) => x !== "usb").at(-1).replace(/^nas$/, "Network share");
// The names of the files show at once; the titles inside them follow when they have been read.
async function fillAlbum(at, list, title, by) {
  let songs; try { songs = await api("music/album?path=" + encodeURIComponent(at)); } catch { return; }
  const same = (k) => { const v = [...new Set(songs.map((s) => s[k] || ""))]; return v.length === 1 ? v[0] : null; };
  const artist = same("artist"), total = songs.reduce((a, s) => a + (s.length || 0), 0);
  if (same("album")) title.textContent = same("album");
  by.textContent = [artist ?? "Various artists", `${songs.length} song${songs.length === 1 ? "" : "s"}`, total ? Math.round(total / 60) + " min" : ""].filter(Boolean).join(" · ");
  for (const b of list.querySelectorAll(".song")) {
    const s = songs.find((x) => x.file === b.dataset.file);
    if (!s?.title) continue;
    b.children[1].replaceChildren(s.title, ...(artist === null && s.artist ? [h("small", {}, s.artist)] : []));
    b.children[2].textContent = s.length ? time(s.length) : "";
  }
}
let toastT;
function toast(msg, bad) {
  const t = $("#toast"); t.textContent = msg; t.className = bad ? "on bad" : "on";
  clearTimeout(toastT); toastT = setTimeout(() => (t.className = ""), bad ? 6000 : 2500);
}
async function api(path, method = "GET", data) {
  const form = data instanceof FormData;
  let r;
  try {
    r = await fetch("/api/" + path, { method, headers: { "X-Requested-With": "airsleeve", ...(data && !form ? { "Content-Type": "application/json" } : {}) }, body: form ? data : data && JSON.stringify(data) });
  } catch { throw new Error("No connection to the player"); }
  const text = await r.text();
  let j; try { j = JSON.parse(text); } catch { j = text; }
  if (!r.ok) throw new Error(j?.error || "Something went wrong (" + r.status + ")");
  return j;
}
const act = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };
function ask(title, text, yes, extra, no = "Cancel") {
  return new Promise((res) => {
    const d = $("#dialog"); let ans = null;
    d.replaceChildren(h("form", { method: "dialog", onsubmit: () => (ans = extra ? extra.value : true) },
      h("h2", {}, title), text ? h("p", {}, text) : null, extra,
      h("div", { class: "btns" }, h("button", { type: "button", onclick: () => d.close() }, no), h("button", { class: "primary" }, yes))));
    d.onclose = () => { oskHide(); $("#main").after(d); res(ans); };
    d.showModal();
  });
}
const time = (s) => (s = Math.max(0, Math.floor(s)), (s >= 3600 ? Math.floor(s / 3600) + ":" + String(Math.floor(s / 60) % 60).padStart(2, "0") : Math.floor(s / 60)) + ":" + String(s % 60).padStart(2, "0"));
const size = (b) => b > 1e9 ? (b / 1e9).toFixed(1) + " GB" : b > 1e6 ? Math.round(b / 1e6) + " MB" : Math.round(b / 1e3) + " kB";
const num = (v, unit) => String(v).replace("-", "−") + (unit ? (unit === "%" ? "%" : " " + unit) : "");

// ---- State ----
let P = { running: false }, recv = 0, conf = null, schema = null, tab = "player", ui = null, dragging = false, version = null;

function connect() {
  const es = new EventSource("/api/events");
  es.addEventListener("player", (e) => { const old = P.error; P = JSON.parse(e.data); if (P.error && old !== undefined && P.error.n !== old?.n) toast(P.error.text, true); recv = performance.now(); if (tab === "player") drawPlayer(); });
  es.addEventListener("settings", (e) => { conf = JSON.parse(e.data); version ??= conf.version; mark(); if (tab !== "player" && !editing()) render(); });
  es.addEventListener("devices", () => { if (tab === "settings/output" && !editing()) render(); });
  es.addEventListener("music", () => { if (/^(radio|files)/.test(tab) && tab !== "radio/search" && !editing() && !document.querySelector(".drag")) render(); });
  es.addEventListener("blank", (e) => { if (kiosk) $("#blank").hidden = !JSON.parse(e.data); });
  es.onerror = () => { if (P.running !== null) { P = { running: null }; if (tab === "player") drawPlayer(); } };
}
const editing = () => $("#dialog").open || document.activeElement?.matches?.("main input:not([type=checkbox]), main select");

// ---- Player ----
function drawPlayer() {
  const main = $("#main");
  if (!P.title && !P.artist && P.status !== "Playing" && P.status !== "Paused") {
    ui = null;
    const name = P.service_name || "AirSleeve";
    const [t, s] = P.running === null ? ["Connecting…", "Waiting for the player."]
      : P.running === false ? ["AirPlay is not running", "Check under Settings > Output that an audio device is selected."]
      : [name, "Ready to play. Choose this player in the AirPlay menu on your iPhone, iPad or Mac, or choose something under Radio or Files."];
    main.replaceChildren(h("div", { class: "idle" }, h("img", { src: "/static/logo.svg", alt: "" }), h("h1", {}, t), h("p", {}, s)));
    accent(null);
    return;
  }
  if (!ui || !main.contains(ui.root)) buildPlayer();
  const u = ui;
  if (u.artId !== P.art) {
    u.artId = P.art;
    if (P.art) {
      const img = h("img", { alt: "Album art", src: "/api/artwork?v=" + P.art });
      img.onload = () => accent(img);
      u.art.replaceChildren(img);
    } else { u.art.replaceChildren(icon("note")); accent(null); }
  }
  u.title.textContent = P.title || "Unknown track";
  u.artist.textContent = P.artist || "";
  u.album.textContent = [P.artist && P.album ? " · " : "", P.album || ""].join("");
  const playing = P.status === "Playing";
  u.play.replaceChildren(icon(playing ? "pause" : "play")); u.play.setAttribute("aria-label", playing ? "Pause" : "Play");
  const set = (b, v) => { b.style.visibility = v === "Not Available" || !v ? "hidden" : ""; b.setAttribute("aria-pressed", String(v !== "Off")); };
  set(u.shuffle, P.shuffle); set(u.loop, P.loop); u.loop.title = P.loop === "One" ? "Repeat track" : "Repeat";
  if (!dragging) { u.vol.value = P.volume; u.vol.style.setProperty("--p", P.volume + "%"); u.db.textContent = db(P.volume); }
  u.prog.hidden = !(P.length > 0);
  u.tech.textContent = [P.client, P.quality].filter(Boolean).join(" · ");
  tick();
}
// AirPlay volume runs from -30 to 0 dB; 0% is mute.
const db = (p) => (+p ? num(Math.round((+p * 0.3 - 30) * 2) / 2, "dB") : "Muted");
function buildPlayer() {
  const btn = (n, label, cls = "") => h("button", { class: "icon " + cls, "aria-label": label, onclick: act(() => api("player/" + (n === "play" ? "playpause" : n), "POST", {})) }, icon(n));
  const u = (ui = { artId: undefined, art: h("div", { class: "art" }), title: h("h1"), artist: h("b"), album: h("span"),
    shuffle: btn("shuffle", "Shuffle"), prev: btn("previous", "Previous", "mid"), play: btn("play", "Play", "big"), next: btn("next", "Next", "mid"), loop: btn("loop", "Repeat"),
    vol: h("input", { type: "range", min: "0", max: "100", "aria-label": "Volume" }), db: h("output"), fill: h("i"), t1: h("span"), t2: h("span"), tech: h("div", { class: "tech" }) });
  u.prog = h("div", {}, h("div", { class: "bar" }, u.fill), h("div", { class: "times" }, u.t1, u.t2));
  let last = 0, pend, rel;
  const send = act((v) => api("player/volume", "POST", { value: +v }));
  u.vol.oninput = () => {
    dragging = true; clearTimeout(rel); u.vol.style.setProperty("--p", u.vol.value + "%"); u.db.textContent = db(u.vol.value);
    clearTimeout(pend); const wait = Math.max(0, 120 - (performance.now() - last));
    pend = setTimeout(() => { last = performance.now(); send(u.vol.value); }, wait);
    rel = setTimeout(() => (dragging = false), 1200);
  };
  const volBtn = (ic, label, by) => h("button", { class: "icon", "aria-label": label, onclick: () => { u.vol.value = Math.max(0, Math.min(100, +u.vol.value + by)); u.vol.oninput(); } }, icon(ic));
  u.root = h("div", { class: "player" }, u.art, h("div", { class: "now" }, h("div", {}, u.title, h("div", { class: "sub" }, u.artist, u.album)),
    u.prog, h("div", { class: "ctl" }, u.shuffle, u.prev, u.play, u.next, u.loop), h("div", { class: "vol" }, volBtn("low", "Volume down", -5), u.vol, volBtn("high", "Volume up", 5), u.db), u.tech));
  $("#main").replaceChildren(u.root);
}
function tick() {
  if (!ui || !(P.length > 0)) return;
  const pos = Math.min(P.length, P.position + (P.status === "Playing" ? (performance.now() - recv) / 1000 : 0));
  ui.fill.style.width = (pos / P.length) * 100 + "%"; ui.t1.textContent = time(pos); ui.t2.textContent = "−" + time(P.length - pos);
}
setInterval(tick, 500);
// Accent colour from the album art: the most saturated common hue, light enough for contrast.
function accent(img) {
  const st = document.documentElement.style;
  if (!img) return st.removeProperty("--accent");
  const c = h("canvas", { width: 24, height: 24 }), x = c.getContext("2d", { willReadFrequently: true });
  x.drawImage(img, 0, 0, 24, 24);
  const d = x.getImageData(0, 0, 24, 24).data, bins = Array.from({ length: 12 }, () => [0, 0]);
  for (let i = 0; i < d.length; i += 4) {
    const [r, g, b] = [d[i], d[i + 1], d[i + 2]], mx = Math.max(r, g, b), mn = Math.min(r, g, b), k = mx - mn;
    if (mx < 40 || k < 30) continue;
    const hue = (60 * (mx === r ? (g - b) / k + 6 : mx === g ? (b - r) / k + 2 : (r - g) / k + 4)) % 360, w = k / mx;
    const n = bins[Math.floor(hue / 30) % 12]; n[0] += w; n[1] += w * hue;
  }
  const best = bins.reduce((a, b) => (b[0] > a[0] ? b : a));
  if (best[0] < 8) st.setProperty("--accent", "#d8cfc4"); else st.setProperty("--accent", `hsl(${Math.round(best[1] / best[0])} 78% 72%)`);
}

// ---- Settings: generic field from the schema ----
const save = act(async (patch) => {
  let r;
  try { conf = r = await api("settings", "PATCH", patch); mark(); toast("Saved"); } finally { render(); }
  await askRestart(r.needs);
});

// ---- Restarts: always a question, and a reminder on every page for as long as it is postponed ----
const RESTART = {
  reboot: { title: "Restart the Raspberry Pi now?", text: "Everything is saved, but some changes only take effect after a restart. The music stops, and it takes about a minute.", note: "Some changes take effect after the Raspberry Pi restarts.", busy: "Restarting…", path: "reboot" },
  airplay: { title: "Restart AirPlay now?", text: "Everything is saved, but some changes only take effect after AirPlay restarts. The music that is playing stops.", note: "Some changes take effect after AirPlay restarts.", busy: "Restarting AirPlay…", done: "AirPlay restarted", path: "restart-airplay" },
  screen: { title: "Restart the local screen now?", text: "Everything is saved, but some changes only take effect after the local screen restarts. The music keeps playing.", note: "Some changes take effect after the local screen restarts.", busy: "Restarting the local screen…", path: "restart-screen" },
};
// A restart of the Raspberry Pi covers the others.
const pending = (p = Object.keys(RESTART).filter((k) => conf?.pending[k])) => (p.includes("reboot") ? ["reboot"] : p);
async function askRestart(needs) {
  for (const k of pending(needs)) {
    const r = RESTART[k];
    if ($("#dialog").open || !(await ask(r.title, r.text, "Restart now", null, "Later"))) continue;
    await restart(r);
  }
}
async function restart(r) {
  if (r.path === "reboot" || r.path === "poweroff") goodbye(r.path);
  toast(r.busy);
  try { await api("system/" + r.path, "POST", {}); } catch (e) { $("#bye").hidden = true; throw e; }
  if (r.done) toast(r.done);
}
const restartRow = (title, text, path, busy, done) => h("div", { class: "row sw" }, h("div", {}, `Restart ${title}`, h("small", {}, text)),
  button("Restart", async () => { if (await ask(`Restart ${title}?`, text, "Restart")) await restart({ path, busy, done }); }));
// Over the page that is open. The choice itself is the confirmation.
function powerMenu() {
  const d = $("#dialog"); if (d.open) return;
  const go = (path, busy) => act(async () => { d.close(); await restart({ path, busy }); });
  d.replaceChildren(h("h2", {}, "Shutdown or restart?"), h("p", {}, "Always use Shutdown before you unplug the power. A restart takes about a minute."),
    h("div", { class: "choices" }, h("button", { class: "danger", onclick: go("poweroff", "Shutting down…") }, icon("power"), "Shutdown"),
      h("button", { onclick: go("reboot", "Restarting…") }, icon("restart"), "Restart"), h("button", { autofocus: true, onclick: () => d.close() }, "Cancel")));
  d.classList.add("power");
  d.onclose = () => d.classList.remove("power");
  d.showModal();
}
// Covers the page while the Raspberry Pi goes off, and loads it again once it is back.
function goodbye(path) {
  const off = path === "poweroff";
  $("#bye").replaceChildren(h("div", { class: "idle" }, h("img", { src: "/static/logo.svg", alt: "" }), h("h1", {}, off ? "Shutting down" : "Restarting"),
    h("p", {}, off ? "Wait until the green light on the Raspberry Pi stops blinking before you unplug it." : "This page comes back by itself in about a minute.")));
  $("#bye").hidden = false;
  if (off) return;
  let gone = false;
  setInterval(async () => {
    try { const r = await fetch("/api/player", { signal: AbortSignal.timeout(3000) }); if (r.ok && gone) { history.replaceState(null, "", "#player"); location.reload(); } } catch { gone = true; }
  }, 3000);
}
const reminders = () => pending().map((k) => h("div", { class: "warn" }, h("span", {}, RESTART[k].note), button("Restart…", () => askRestart([k]), "primary")));
function mark() { document.querySelectorAll("nav button").forEach((b, i) => b.classList.toggle("todo", TABS[i][0] === "settings" && pending().length > 0)); }

function field(s) {
  const v = conf.values[s.key], id = "f-" + s.key;
  const label = h("div", {}, h("label", { for: id }, s.label), s.help ? h("small", {}, s.help) : null);
  let ctl, cls = "row";
  if (s.kind === "yn" || s.kind === "onoff") {
    cls += " sw"; ctl = h("input", { type: "checkbox", class: "switch", role: "switch", id, checked: v, onchange: (e) => save({ [s.key]: e.target.checked }) });
  } else if (s.kind === "enum") {
    ctl = h("select", { id, onchange: (e) => { e.target.blur(); save({ [s.key]: e.target.value }); } }, s.options.map(([o, t]) => h("option", { value: o, selected: o === v }, t)));
  } else if ((s.kind === "int" || s.kind === "float") && s.default !== null && (s.max - s.min) / (s.step || 1) <= 400) {
    ctl = slider(id, s, v, (n) => save({ [s.key]: n }));
  } else {
    const n = s.kind !== "str";
    ctl = h("input", { id, type: s.key === "password" ? "password" : n ? "number" : "text", autocomplete: "off", value: v ?? "", maxLength: s.max && !n ? s.max : 20,
      placeholder: s.key === "password" && conf.password_set ? "Set" : n && s.default === null ? "Automatic" : "", ...(n ? { min: String(s.min), max: String(s.max), step: String(s.step || 1) } : {}),
      onkeydown: (e) => e.key === "Enter" && e.target.blur(),
      onchange: (e) => save({ [s.key]: n ? (e.target.value === "" ? null : +e.target.value) : e.target.value }) });
    if (s.key === "password" && conf.password_set) ctl = h("div", { class: "rng" }, ctl, h("button", { onclick: () => save({ password: "" }) }, "Clear"));
  }
  return h("div", { class: cls }, label, ctl);
}
function slider(id, s, v, done) {
  const out = h("output", {}, num(v, s.unit)), pc = (x) => ((x - s.min) / (s.max - s.min)) * 100 + "%";
  const r = h("input", { type: "range", id, min: String(s.min), max: String(s.max), step: String(s.step || 1),
    oninput: (e) => { out.textContent = num(+e.target.value, s.unit); r.style.setProperty("--p", pc(+e.target.value)); },
    onchange: (e) => { e.target.blur(); done(+e.target.value); } });
  r.value = v; r.style.setProperty("--p", pc(v));
  return h("div", { class: "rng" }, r, out);
}
const fields = (group, skip = []) => schema.filter((s) => s.group === group && !skip.includes(s.key)).map(field);
const card = (title, ...kids) => h("section", { class: "card" }, title ? h("h2", {}, title) : null, ...kids);
const more = (title, ...kids) => { const d = h("details", { class: "card", open: more.open.has(title), ontoggle: () => (d.open ? more.open.add(title) : more.open.delete(title)) }, h("summary", {}, title), ...kids); return d; };
more.open = new Set();
const pick = (on, fn, label, sub, multi) => h("button", { class: "pick", role: multi ? "checkbox" : "radio", "aria-checked": String(on), onclick: fn }, h("span", {}, label, sub ? h("small", {}, sub) : null), h("i", { class: multi ? "dot sq" : "dot" }));
const warnings = () => conf.warnings.map((w) => h("div", { class: "warn" }, h("span", {}, w.text), w.fix ? h("button", { onclick: () => save(w.fix) }, w.fix_label) : null));
const button = (t, fn, cls = "") => h("button", { class: cls, onclick: act(fn) }, t);

// ---- Pages ----
const KIND = { i2s: "HAT or I2S DAC", usb: "USB", hdmi: "HDMI", jack: "3.5 mm", virtual: "Virtual" };
let hatDraft = null;
let folder = "", found = null, query = "";
const play = act(async (what) => { await api("music/play", "POST", what); go("player"); });
const entry = (ic, label, sub, fn, extra, on) => h("div", { class: "entry" }, h("button", { class: "pick", onclick: fn, ...(on ? { "aria-current": "true" } : {}) }, icon(ic), h("span", {}, label, sub ? h("small", {}, sub) : null)), extra);
const starButton = (s, mine) => h("button", { class: "icon", "aria-label": mine ? `Remove ${s.name} from your stations` : `Add ${s.name} to your stations`, "aria-pressed": String(mine), onclick: act(async () => {
  await api("music/stations" + (mine ? "/remove" : ""), "POST", s); toast(mine ? "Removed" : "Added to your stations"); await render(); }) }, icon(mine ? "starred" : "star"));

// Covers in a grid. Without a picture: the first letters of the name, on a colour that belongs to that name.
const initials = (name) => name.split(/[^\p{L}\p{N}]+/u).filter(Boolean).slice(0, 2).map((w) => [...w][0].toUpperCase()).join("") || "?";
function picture(src, name, ic, cls = "") {
  const hue = [...name].reduce((a, ch) => (a * 31 + ch.codePointAt(0)) % 360, 7);
  const e = h("span", { class: "pic " + cls }, ic ? icon(ic) : h("b", {}, initials(name)));
  if (!ic) e.style.background = `linear-gradient(145deg, hsl(${hue} 38% 40%), hsl(${(hue + 40) % 360} 42% 24%))`;
  if (src) { const img = h("img", { alt: "", loading: "lazy", decoding: "async", src }); img.onerror = () => img.remove(); e.append(img); }
  return e;
}
const tile = (pic, name, sub, fn, on) => h("button", { class: "tile", onclick: fn, ...(on ? { "aria-current": "true" } : {}) }, pic, h("span", {}, name, sub ? h("small", {}, sub) : null));
const logoOf = (s, cls) => picture(s.logo ? `/api/music/logo?id=${s.id}&v=${s.logo}` : null, s.name, null, "logo " + (cls || ""));

// Changing the order: drag a tile by its handle. The page scrolls along at the edges.
function draggable(grid, done) {
  grid.addEventListener("pointerdown", (e) => {
    const t = e.target.closest(".grip")?.closest(".tile");
    if (!t) return;
    e.preventDefault(); grid.setPointerCapture(e.pointerId); t.classList.add("drag");
    let x = e.clientX, y = e.clientY;
    const main = $("#main"), place = () => {
      const over = document.elementsFromPoint(x, y).map((o) => o.closest?.(".tile")).find((o) => o && o !== t && o.parentNode === grid);
      if (!over) return;
      const all = [...grid.children];
      all.indexOf(over) > all.indexOf(t) ? over.after(t) : over.before(t);
    };
    const scroll = setInterval(() => { const r = main.getBoundingClientRect(), d = y < r.top + 70 ? -12 : y > r.bottom - 70 ? 12 : 0; if (d) { main.scrollTop += d; place(); } }, 16);
    const move = (m) => { x = m.clientX; y = m.clientY; place(); };
    const end = () => { clearInterval(scroll); t.classList.remove("drag"); grid.removeEventListener("pointermove", move); grid.removeEventListener("pointerup", end); grid.removeEventListener("pointercancel", end); done([...grid.children]); };
    grid.addEventListener("pointermove", move); grid.addEventListener("pointerup", end); grid.addEventListener("pointercancel", end);
  });
}
let arranging = false, stationUrl = "";
const when = (s) => new Date(s * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
let scan = null;
const scanText = () => scan.total ? `${scan.place}: cover ${scan.done} of ${scan.total}` : `${scan.place || "Looking for music"}: ${scan.count || 0} album${scan.count === 1 ? "" : "s"}`;
setInterval(async () => {
  if (!["files", "settings/music"].includes(tab) || !scan?.scanning || document.hidden) return;
  try {
    const s = await api("music/albums?status=1"); scan = { ...scan, ...s };
    if (tab === "settings/music") showScan(); // not render(): that would empty the fields of the share
    else if (!s.scanning && !editing()) await render(); else if ($("#count")) $("#count").textContent = scanText();
  } catch { /* the service is restarting */ }
}, 1000);
function showScan() {
  const b = $("#scan"); if (!b) return;
  b.disabled = !!scan.scanning; b.textContent = scan.scanning ? "Scanning…" : "Scan for changes";
  $("#count").textContent = scan.scanning ? scanText() : scan.problem || (scan.at ? `Last scan: ${when(scan.at)}` : "Not scanned yet");
}
const plain = (s) => s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase(); // bjork finds Björk
let fromList = false, fromTab = "files", wanted = "", listTop = 0;
const openFolder = (p, list = false) => { const y = tab === "files" ? $("#main").scrollTop : listTop; if (tab !== "files/folder") fromTab = tab; fromList = list; folder = p; $("#main").dataset.tab = ""; if (tab === "files/folder") render(); else go("files/folder"); listTop = y; };
const pages = {
  async radio() {
    // An update leaves the music service on the old version for as long as it plays.
    const [st, opt] = await Promise.all([api("music/stations"), api("music/options").catch(() => null)]);
    if (!st.length) arranging = false;
    const playing = (s) => P.kind === "radio" && [P.title, P.artist, P.album].includes(s.name);
    const grid = h("div", { class: "grid" }, st.map((s) => {
      const t = tile(logoOf(s), s.name, "", () => (arranging ? ((stationUrl = s.url), go("radio/station")) : play({ kind: "radio", ...s })), !arranging && playing(s));
      t.dataset.url = s.url;
      if (arranging) t.firstChild.append(h("i", { class: "grip", title: "Drag to change the order" }, icon("move")));
      return t;
    }));
    if (arranging) draggable(grid, act(async (tiles) => { const urls = tiles.map((t) => t.dataset.url); if (urls.join() !== st.map((s) => s.url).join()) await api("music/stations/order", "POST", { urls }); await render(); }));
    return [h("section", {}, h("div", { class: "bar2" }, st.length && opt ? button(arranging ? "Done" : "Edit", () => { arranging = !arranging; render(); }, arranging ? "primary" : "") : null, arranging ? null : button("Find a station", () => go("radio/search"))),
        arranging ? h("p", { class: "note" }, "Drag a station by its handle to move it. Choose a station to change its name or logo, or to remove it.") : null,
        st.length ? grid : h("p", { class: "note" }, "You have no stations yet."), opt ? null : h("p", { class: "note" }, "An update is installed. Editing stations is possible once the music has stopped."))];
  },
  // Every album on the disks and the share, sorted by artist.
  async files() {
    const [b, all] = await Promise.all([api("music/browse"), api("music/albums").catch(() => null)]);
    const list = all ? all.albums : [], url = (a) => a.own ? `/api/music/cover?path=${encodeURIComponent(a.path)}&v=${a.own}` : a.cover === undefined ? "/api/music/cover?path=" + encodeURIComponent(a.path) : a.cover ? "/api/music/cover?id=" + a.cover : null, count = h("span", { class: "note", id: "count" });
    scan = all;
    const tiles = list.map((a) => [plain(`${a.artist} ${a.name}`), tile(picture(url(a), a.name, "note"), a.name, a.artist, () => openFolder(a.path, true), P.kind === "files" && P.path?.slice(0, P.path.lastIndexOf("/")) === a.path)]);
    const grid = h("div", { class: "grid" + (list.length > 150 ? " many" : "") }, tiles.map((t) => t[1]));
    const filter = () => {
      const w = plain(wanted).split(/\s+/).filter(Boolean); let n = 0;
      for (const [text, t] of tiles) { t.hidden = !w.every((x) => text.includes(x)); n += !t.hidden; }
      grid.hidden = !n;
      count.textContent = all?.scanning ? scanText() : w.length ? `${n} of ${list.length} album${list.length === 1 ? "" : "s"}` : `${list.length} album${list.length === 1 ? "" : "s"}` + (all?.at ? `, scanned ${when(all.at)}` : "");
    };
    const songs = h("div", { id: "songs" }); let asked = 0, later;
    const findSongs = async () => {
      const n = ++asked, q = wanted.trim(); let r = null;
      if (q.length > 1) try { r = await api("music/songs?q=" + encodeURIComponent(q)); } catch { /* still the version before an update */ }
      if (n !== asked) return;
      songs.replaceChildren(...(r?.count ? [card(`${r.count} song${r.count === 1 ? "" : "s"}`, r.songs.map((s) => h("button", { class: "pick song", onclick: () => play({ kind: "files", path: s.path }), ...(P.kind === "files" && P.path === s.path ? { "aria-current": "true" } : {}) },
        h("span", {}, s.title, h("small", {}, [s.artist, s.album].filter(Boolean).join(" · "))))), r.count > r.songs.length ? h("p", { class: "note" }, `These are the first ${r.songs.length}. Type more to find fewer songs.`) : null)] : r && grid.hidden ? [h("p", { class: "note" }, "No albums or songs found.")] : []));
    };
    const q = h("input", { type: "search", "aria-label": "Search albums and songs", placeholder: "Search music", value: wanted, autocomplete: "off", maxLength: 60,
      onkeydown: (e) => e.key === "Enter" && e.target.blur(), oninput: (e) => { wanted = e.target.value; filter(); clearTimeout(later); later = setTimeout(findSongs, 200); } });
    filter(); await findSongs();
    return [b.problem ? h("p", { class: "note" }, b.problem) : null, all ? null : h("p", { class: "note" }, "An update is installed. Your albums show here once the music has stopped."),
      b.places.length && all ? h("div", { class: "bar2" }, list.length ? q : null, count) : null,
      all?.problem ? h("p", { class: "note" }, all.problem) : null,
      list.length ? grid : null, songs,
      all && b.places.length && !list.length && !all.scanning ? h("p", { class: "note" }, "There is no music on the connected disk or share.") : null,
      b.places.length || b.problem ? null : h("p", { class: "note" }, "Connect a USB disk, or add a network share under Settings > Radio and files. Your albums then show here.")];
  },
  async "radio/station"() {
    const st = await api("music/stations"), i = st.findIndex((x) => x.url === stationUrl), s = st[i];
    if (!s) { go("radio"); return []; }
    const file = h("input", { type: "file", accept: "image/jpeg,image/png,image/gif,image/webp", hidden: true, onchange: act(async (e) => {
      const f = new FormData(); f.append("file", e.target.files[0]); await api("music/stations/logo?url=" + encodeURIComponent(s.url), "POST", f); toast("Logo added"); render(); }) });
    const from = h("input", { type: "text", id: "st-logo", maxLength: 1000, autocomplete: "off", autocapitalize: "none", placeholder: "https://" });
    const move = (d) => act(async () => { const urls = st.map((x) => x.url); urls.splice(i + d, 0, ...urls.splice(i, 1)); await api("music/stations/order", "POST", { urls }); await render(); });
    return [h("div", { class: "album" }, logoOf(s), h("div", {}, h("h2", {}, s.name), h("p", { class: "note" }, s.info), h("p", { class: "note" }, `Station ${i + 1} of ${st.length}`),
        h("div", { class: "btns" }, h("button", { disabled: i === 0, onclick: move(-1) }, "Move forward"), h("button", { disabled: i === st.length - 1, onclick: move(1) }, "Move back")))),
      card("Name", h("div", { class: "row full" }, h("input", { type: "text", "aria-label": "Name", value: s.name, maxLength: 100, autocomplete: "off", onkeydown: (e) => e.key === "Enter" && e.target.blur(), onchange: act(async (e) => { await api("music/stations/rename", "POST", { url: s.url, name: e.target.value }); toast("Saved"); render(); }) }))),
      card("Logo", kiosk ? h("p", { class: "note" }, "Choose a picture from a computer or phone, or enter its address here.") : h("div", { class: "btns" }, file, button("Choose a picture", () => file.click(), "primary"), s.logo ? button("Remove logo", async () => { await api("music/stations/logo?url=" + encodeURIComponent(s.url), "POST", {}); render(); }) : null),
        h("div", { class: "row" }, h("div", {}, h("label", { for: "st-logo" }, "Picture address")), h("div", { class: "rng" }, from, button("Get", async () => { toast("Getting the picture…"); await api(`music/stations/logo?url=${encodeURIComponent(s.url)}&from=${encodeURIComponent(from.value.trim())}`, "POST", {}); toast("Logo added"); render(); })))),
      h("div", { class: "btns" }, button("Remove station", async () => { if (await ask("Remove station?", s.name, "Remove")) { await api("music/stations/remove", "POST", { url: s.url }); go("radio"); } }, "danger"))];
  },
  async "radio/search"() {
    const st = await api("music/stations"), mine = (s) => st.some((x) => x.url === s.url);
    const q = h("input", { type: "text", "aria-label": "Name of the station", placeholder: "Name of the station", value: query, autocomplete: "off", maxLength: 100 });
    const name = h("input", { type: "text", id: "st-name", maxLength: 100, autocomplete: "off" }), url = h("input", { type: "text", id: "st-url", maxLength: 1000, autocomplete: "off", autocapitalize: "none", placeholder: "https://" });
    return [h("form", { class: "rng", onsubmit: act(async (e) => { e.preventDefault(); query = q.value; q.blur(); toast("Searching…"); found = await api("music/search?q=" + encodeURIComponent(query)); await render(); }) }, q, h("button", { class: "primary" }, "Search")),
      found ? card("", found.length ? found.map((s) => entry("radio", s.name, s.info, () => play({ kind: "radio", ...s }), starButton(s, mine(s)))) : h("p", { class: "note" }, "No stations found.")) : null,
      more("Add by address", h("div", { class: "row" }, h("label", { for: "st-name" }, "Name"), name), h("div", { class: "row" }, h("div", {}, h("label", { for: "st-url" }, "Address"), h("small", {}, "Of the stream or its playlist.")), url),
        h("div", { class: "btns" }, button("Add", async () => { await api("music/stations", "POST", { name: name.value, url: url.value.trim() }); toast("Added"); go("radio"); }, "primary"))),
      h("p", { class: "note" }, "Searching uses the public list of radio-browser.info.")];
  },
  async "files/folder"() {
    let b; try { b = await api("music/browse?path=" + encodeURIComponent(folder)); } catch (e) { return [h("p", { class: "note" }, e.message)]; }
    const at = folder, name = folderName(), song = (f, i) => h("button", { class: "pick song", "data-file": f, onclick: () => play({ kind: "files", path: at + "/" + f }), ...(P.kind === "files" && P.path === at + "/" + f ? { "aria-current": "true" } : {}) },
      h("i", {}, String(i + 1)), h("span", {}, f.replace(/\.[^.]+$/, "").replace(/^\d{1,3}[ ._-]+(?=\S)/, "")), h("small", {}));
    if (!b.dirs.length && !b.files.length) return [h("p", { class: "note" }, "There is no music in this folder.")];
    const url = (p, big) => "/api/music/cover?path=" + encodeURIComponent(p) + "&v=" + b.covers + (big ? "&big=1" : "");
    const setCover = async (f, done) => { await api("music/cover?path=" + encodeURIComponent(at), "POST", f); toast(done); $("#main").dataset.tab = ""; await render(); };
    const file = h("input", { type: "file", accept: "image/jpeg,image/png,image/gif,image/webp", hidden: true, onchange: act(async (e) => { const f = new FormData(); f.append("file", e.target.files[0]); toast("Adding the cover…"); await setCover(f, "Cover added"); }) });
    const change = h("div", { class: "btns" }, kiosk ? null : [file, button(b.own ? "Change cover" : "Choose a cover", () => file.click())], b.own ? button("Remove my cover", async () => { if (await ask("Remove your cover?", "The cover in the music files is shown again, if there is one.", "Remove")) await setCover({}, "Cover removed"); }) : null);
    const list = b.files.length ? card("", b.files.map(song)) : null, by = h("p", { class: "note" });
    const title = h("h2", {}, name);
    if (list) fillAlbum(at, list, title, by);
    return [b.dirs.length ? h("div", { class: "btns" }, button("Play all", () => play({ kind: "files", path: at, folder: true }), "primary"), button("Shuffle", () => play({ kind: "files", path: at, folder: true, shuffle: true }))) : null,
      b.dirs.length ? h("div", { class: "grid" }, b.dirs.map((d) => tile(picture(url(at + "/" + d), d, "folder"), d, "", () => openFolder(at + "/" + d)))) : null,
      list && !b.dirs.length ? h("div", { class: "album" }, picture(url(at, true), name, "note"), h("div", {}, title, by, change)) : null, list, list && b.dirs.length ? change : null];
  },
  async "settings/music"() {
    const [s, opt, st, b] = await Promise.all([api("share"), api("music/options").catch(() => null), api("music/albums?status=1").catch(() => null), api("music/browse").catch(() => null)]), F = (id, label, help, value, type = "text") => h("div", { class: "row" }, h("div", {}, h("label", { for: id }, label), help ? h("small", {}, help) : null),
      h("input", { type, id, value, maxLength: 200, autocomplete: "off", autocapitalize: "none", ...(type === "password" && s.user ? { placeholder: "Set" } : {}) }));
    scan = st;
    setTimeout(() => scan && showScan());
    return [opt && st ? null : h("p", { class: "note" }, "An update is installed. The settings for radio and albums show here once the music has stopped."),
      opt ? card("Radio", sw("Look up covers for radio", opt.covers, act(async (on) => { await api("music/options", "POST", { covers: on }); }), "If a station does not send the cover of a song, artist and title are looked up in the iTunes Store.")) : null,
      st ? card("Albums", b?.places.length ? h("div", { class: "row sw" }, h("div", {}, "Disks and network share", h("small", { id: "count" })), h("button", { id: "scan", onclick: act(async () => { await api("music/albums/scan", "POST", {}); scan = { ...scan, scanning: true, total: 0, count: 0, place: "" }; showScan(); }) }))
        : h("p", { class: "note" }, "Connect a USB disk, or add a network share below.")) : null,
      b?.places.length ? card("Folders", b.places.map((p) => entry(p.kind === "usb" ? "disk" : "network", p.name, p.kind === "usb" ? "USB" : b.nas, () => openFolder(p.path)))) : null,
      card("Network share", F("nas-server", "Server", "Name or IP address, such as nas.local", s.server), F("nas-share", "Share", "Such as music, or music/albums", s.share),
      F("nas-user", "Username", "Leave empty if none is needed.", s.user), F("nas-password", "Password", "", "", "password"),
      h("div", { class: "btns" }, button("Connect", async () => { toast("Connecting…"); const v = (k) => $("#nas-" + k).value; await api("share/save", "POST", { server: v("server").trim(), share: v("share").trim(), user: v("user").trim(), password: v("password") }); toast("Connected"); go("files"); }, "primary"),
        s.server ? button("Remove", async () => { if (await ask("Remove the network share?", "Your files stay where they are.", "Remove")) { await api("share/forget", "POST", {}); render(); } }) : null)),
      h("p", { class: "note" }, "Music on your NAS or computer, through Windows file sharing (SMB). AirSleeve only reads your files and never changes them. Use a read-only account.")];
  },
  async settings() {
    const v = await api("system");
    return [h("section", { class: "card list" }, SUBS.filter((x) => x[0].startsWith("settings/")).map(([id, label, ic, text]) => h("button", { class: "pick", onclick: () => go(id) }, icon(ic),
      h("span", {}, label, h("small", {}, id === "settings/network" ? `http://${v.hostname}.local` : id === "settings/status" ? v.image : text)), icon("go"))))];
  },
  async "settings/output"() {
    const a = await api("audio"), v = conf.values, cur = a.active;
    if (!hatDraft) hatDraft = { hat: a.boot.hat, params: [...a.boot.params], onboard: a.boot.onboard };
    const hat = a.hats.find((x) => x.id === hatDraft.hat);
    const vendors = [...new Set(a.hats.map((x) => x.vendor))];
    const dirty = JSON.stringify(hatDraft) !== JSON.stringify(a.boot);
    const missing = v.output_device !== "auto" && !a.devices.some((d) => d.id === v.output_device);
    const eeprom = [a.eeprom.vendor, a.eeprom.product].filter(Boolean).join(" ");
    const hw = a.mixer.filter((m) => m.volume);
    const PN = { slave: "Raspberry Pi as clock master", leds_off: "LEDs off", auto_mute: "Auto-mute", mute_ext_ctl: "External mute control", auto_mute_amp: "Auto-mute amplifier", unmute_amp: "Amplifier always on", glb_mclk: "Global MCLK" };
    return [
      ...warnings(),
      card("Audio output", h("div", { role: "radiogroup", "aria-label": "Audio output" },
        pick(v.output_device === "auto", () => save({ output_device: "auto", mixer_control: "", ...(v.volume_mode === "hardware" ? { volume_mode: "software" } : {}) }), "Automatic", cur ? "Now: " + cur.name : "No device found"),
        a.devices.map((d) => pick(v.output_device === d.id, () => save({ output_device: d.id, mixer_control: "", ...(v.volume_mode === "hardware" ? { volume_mode: "software" } : {}) }), d.name, KIND[d.kind])),
        missing ? pick(true, () => {}, v.output_device, "Not connected") : null),
        h("div", { class: "btns" }, button("Test left", () => api("audio/test", "POST", { side: "left" })), button("Test right", () => api("audio/test", "POST", { side: "right" })))),
      card("HAT", h("div", { class: "row" }, h("div", {}, h("label", { for: "hat" }, "Type"), h("small", {}, eeprom ? "Detected: " + eeprom : "No HAT detected via EEPROM. Choose the type if one is fitted.")),
        h("select", { id: "hat", onchange: (e) => { e.target.blur(); hatDraft.hat = e.target.value; hatDraft.params = []; render(); } }, h("option", { value: "auto", selected: hatDraft.hat === "auto" }, "Automatic (EEPROM)"),
          vendors.map((n) => h("optgroup", { label: n }, a.hats.filter((x) => x.vendor === n).map((x) => h("option", { value: x.id, selected: x.id === hatDraft.hat }, `${n} ${x.name}`)))))),
        hat?.note ? h("p", { class: "note" }, hat.note) : null,
        (hat?.params || []).map((p) => sw(PN[p] || p, hatDraft.params.includes(p), (on) => { hatDraft.params = hat.params.filter((q) => (q === p ? on : hatDraft.params.includes(q))); render(); })),
        sw("Built-in headphone jack", hatDraft.onboard, (on) => { hatDraft.onboard = on; render(); }, "Pi 4 only. Turning it off can prevent conflicts with a HAT."),
        dirty ? h("div", { class: "btns", id: "unsaved" }, button("Save", async () => { const r = await api("audio/hat", "POST", hatDraft); hatDraft = null; toast("Saved"); await render(); await askRestart(r.needs); }, "primary"), button("Cancel", () => { hatDraft = null; render(); })) : null),
      card("Volume", fields("volume", ["mixer_control", "volume_control_combined_hardware_priority", ...(hw.length || v.volume_mode === "hardware" ? [] : ["volume_mode"])]),
        !hw.length && v.volume_mode !== "hardware" ? h("p", { class: "note" }, "This device has no hardware control; volume is handled in software.") : null,
        v.volume_mode === "hardware" ? [h("div", { class: "row" }, h("label", { for: "mixer" }, "Hardware control"), h("select", { id: "mixer", onchange: (e) => { e.target.blur(); save({ mixer_control: e.target.value }); } }, hw.map((m) => h("option", { value: m.id, selected: m.id === v.mixer_control }, m.name)))), field(schema.find((s) => s.key === "volume_control_combined_hardware_priority"))] : null),
      a.mixer.length ? more("Sound card settings", a.mixer.filter((m) => !(v.volume_mode === "hardware" && m.id === v.mixer_control)).map((m) => mixerRow(cur.card, m))) : null,
      more("Format", fields("output", ["output_device"])),
    ];
  },
  async dsp() {
    const irs = await api("ir"), v = conf.values, F = (k) => field(schema.find((s) => s.key === k));
    // shairport-sync uses the first file with the right rate and channels, or else a mono one: show only what it really uses
    const clash = (a, b) => a.rate === b.rate && (a.channels === b.channels || a.channels === 1 || b.channels === 1), used = [];
    for (const i of v.ir_files.map((n) => irs.find((x) => x.name === n)).filter(Boolean).sort((a, b) => (a.channels === 1) - (b.channels === 1))) if (!used.some((x) => clash(x, i))) used.push(i);
    const file = h("input", { type: "file", accept: ".wav,.flac,.aif,.aiff,.w64", hidden: true, onchange: act(async (e) => {
      const f = new FormData(); f.append("file", e.target.files[0]); const now = await api("ir", "POST", f); now.filter((x) => !irs.some((y) => y.name === x.name)).forEach((x) => irOpen.add(x.rate)); toast("Filter added"); render(); }) });
    const fixed = v.output_rate === "auto" ? 0 : +v.output_rate;
    // A menu for each sample rate: the filter in use, and under it all filters for that rate
    const choose = (rate, i) => { const left = used.filter((x) => x.rate !== rate).concat(i || []).map((x) => x.name); irOpen.delete(rate); return save({ ir_files: left, ...(left.length ? {} : { convolution_enabled: false }) }); };
    const line = (i, on) => h("div", { class: "rng ir" }, pick(on, () => choose(i.rate, i), i.name, `${i.channels === 1 ? "Mono" : i.channels === 2 ? "Stereo" : i.channels + " channels"} · ${num(i.seconds.toFixed(2))}\u00a0s${v.ir_manual[i.name] ? " · adjusted by you" : ""}`),
      h("button", { class: "icon", title: "Edit", "aria-label": `Edit ${i.name}`, onclick: () => { const y = $("#main").scrollTop; irName = i.name; go("dsp/filter"); listTop = y; } }, icon("edit")),
      h("button", { class: "icon", title: on ? "In use: choose another filter first" : "Delete", "aria-label": `Delete ${i.name}`, disabled: on, onclick: act(async () => { if (await ask("Delete filter?", i.name, "Delete")) { if (v.ir_files.includes(i.name)) await save({ ir_files: used.map((x) => x.name) }); await api("ir/" + encodeURIComponent(i.name), "DELETE"); render(); } }) }, icon("trash")));
    const menu = (rate) => {
      const list = irs.filter((i) => i.rate === rate), cur = used.filter((i) => i.rate === rate), khz = `${num(rate / 1000)} kHz`;
      const d = h("details", { class: "menu", open: irOpen.has(rate), ontoggle: () => (d.open ? irOpen.add(rate) : irOpen.delete(rate)) },
        h("summary", {}, h("span", {}, `Filter for ${khz}`, fixed && fixed !== rate ? h("small", {}, `Not used: the output is fixed at ${num(fixed / 1000)} kHz.`) : null),
          h("span", { class: "value" }, h("span", {}, cur.map((i) => i.name).join(", ") || "No filter"), icon("go"))),
        h("div", { class: "options" }, list.length ? [h("div", { class: "rng ir" }, pick(!cur.length, () => choose(rate), "No filter")), list.map((i) => line(i, cur.includes(i)))] : h("p", { class: "note" }, `You have no filters for ${khz} yet.`)));
      return d;
    };
    return [...warnings(),
      card("Convolution", F("convolution_enabled"), h("p", { class: "note" }, irs.length ? "Choose a filter for each sample rate. AirSleeve uses the one that matches what is playing." : "Add an impulse response as a filter, such as a room correction from REW. Use a separate file for each sample rate (44.1 and 48 kHz)."),
        [...new Set([44100, 48000, ...irs.map((i) => i.rate)])].sort((a, b) => a - b).map(menu),
        kiosk ? h("p", { class: "note" }, "Add filters from a computer or phone.") : h("div", { class: "btns" }, file, button("Add a filter", () => file.click())),
        F("convolution_gain"), F("convolution_thread_pool_size")),
      card("Loudness", v.volume_mode === "hardware" ? h("p", { class: "note" }, "Loudness only works with software volume. You are using hardware volume; change that under Settings > Output.") : [F("loudness_enabled"), F("loudness_reference_volume_db")])];
  },
  async "dsp/filter"() {
    const v = conf.values, i = (await api("ir")).find((x) => x.name === irName);
    if (!i) return [h("p", { class: "note" }, "This filter is no longer there.")];
    // Measured when the file was added; what the user fills in goes first
    const mine = v.ir_manual[i.name] || {}, set = (d) => { const all = { ...v.ir_manual, [i.name]: d }; if (!Object.keys(d).length) delete all[i.name]; return save({ ir_manual: all }); };
    const line = (key, label, help, auto, unit, scale, min, max, step) => h("div", { class: "row" }, h("div", {}, h("label", { for: "ir-" + key }, label), h("small", {}, key in mine ? `Set by you. Measured: ${num(auto, unit)}.` : help)),
      h("div", { class: "rng" }, h("input", { type: "number", id: "ir-" + key, value: String(+((mine[key] ?? auto / scale) * scale).toFixed(2)), min: String(min), max: String(max), step: String(step), onkeydown: (e) => e.key === "Enter" && e.target.blur(),
        onchange: (e) => { const { [key]: _, ...rest } = mine; return set(e.target.value === "" ? rest : { ...rest, [key]: +e.target.value / scale }); } }), h("span", { class: "note" }, unit),
        key in mine ? button("Automatic", () => { const { [key]: _, ...rest } = mine; return set(rest); }) : null));
    const c = card(i.name, line("length", "Filter length", "Automatic: the part of the file that matters.", i.length, "s", 1, 0.05, 10, 0.01),
      line("offset", "Latency offset", i.delay ? "Automatic: this filter delays the sound, so playback starts earlier." : "Automatic: this filter does not delay the sound.", -Math.round(i.delay * 1e4) / 10 || 0, "ms", 1000, -1000, 1000, 0.1),
      h("p", { class: "note" }, "AirSleeve looks for the highest peak in the filter. The time from the start of the file to that peak is the delay, and AirPlay starts exactly that much earlier. ",
        i.delay ? `In this filter the peak is at ${num(Math.round(i.delay * 1e4) / 10, "ms")}.` : "In this filter the peak is within 2 ms of the start, so nothing needs to be corrected."));
    c.classList.add("tune");
    return [...warnings(), c];
  },
  async "settings/display"() {
    const s = await api("system"), F = (k) => field(schema.find((x) => x.key === k));
    const out = schema.find((x) => x.key === "kiosk_output");
    const names = [...new Set(["auto", ...s.displays, conf.values.kiosk_output])];
    return [card("Local screen", F("kiosk_enabled"), h("p", { class: "note" }, s.displays.length ? "Connected: " + s.displays.join(", ") : "No screen connected."),
      field({ ...out, kind: "enum", options: names.map((n) => [n, n === "auto" ? "Automatic" : n]) }), F("kiosk_rotation"), F("kiosk_scale"),
      s.backlight ? F("kiosk_brightness") : null, F("kiosk_blank_minutes"),
      conf.values.kiosk_enabled ? restartRow("the local screen", "The music keeps playing.", "restart-screen", "Restarting the local screen…") : null),
      card("Player", F("return_seconds"), F("return_everywhere"))];
  },
  async "settings/airplay"() {
    return [card("AirPlay", fields("airplay"), restartRow("AirPlay", "The music that is playing stops.", "restart-airplay", "Restarting AirPlay…", "AirPlay restarted")), more("Sync and diagnostics", fields("sync"))];
  },
  async "settings/network"() {
    const [s, w] = await Promise.all([api("system"), api("wifi")]);
    return [card("Hostname", h("div", { class: "row" }, h("div", {}, h("label", { for: "host" }, "Hostname"), h("small", {}, `Available at http://${s.hostname}.local`)),
      h("input", { type: "text", id: "host", value: s.hostname, maxLength: 32, autocapitalize: "none", onkeydown: (e) => e.key === "Enter" && e.target.blur(), onchange: act(async (e) => { const n = e.target.value.trim().toLowerCase(); const r = await api("system/hostname", "POST", { name: n }); toast(`Now available at http://${n}.local`); render(); await askRestart(r.needs); }) }))),
    card("Wi-Fi", w.present ? [w.networks.map((n) => pick(n.active, () => (n.active ? null : join(n)), n.ssid, n.active ? "Connected" : `${n.signal}% signal${n.secure ? "" : " · open"}`)),
      h("div", { class: "btns" }, button("Scan for networks", async () => { toast("Scanning…"); await api("wifi?scan=1"); render(); }),
        w.saved.map((c) => button(`Forget ${c.name}`, async () => { if (await ask("Forget network?", c.name, "Forget")) { await api("wifi/forget", "POST", { uuid: c.uuid }); render(); } })))] : h("p", { class: "note" }, "No Wi-Fi adapter found."))];
  },
  async "settings/updates"() {
    const u = await api("update"), busy = working(u), found = u.steps.filter((s) => s.available).length;
    const steps = u.steps.length ? u.steps : [["Raspberry Pi OS", "All system packages"], ["AirSleeve", "This interface and its settings"], ["shairport-sync", "The AirPlay receiver, built from source"]].map(([name, text]) => ({ name, text }));
    upShown = JSON.stringify(u);
    if (busy) sessionStorage.updating = "1";
    return [card("Updates", h("ol", { class: "steps" }, steps.map((s) => h("li", { class: s.state || "" }, h("div", {}, s.name,
        h("small", {}, s.state === "waiting" ? "Waiting." : s.text), s.state === "running" && u.state === "running" ? h("div", { class: "bar", role: "progressbar", "aria-valuenow": String(Math.round((s.progress || 0) * 100)) }, Object.assign(h("i"), { style: `width:${(s.progress || 0) * 100}%` })) : null),
        h("span", {}, s.state === "running" && u.state === "running" ? Math.round((s.progress || 0) * 100) + "%" : { running: "Busy", available: "New", current: "Up to date", done: "Updated", failed: "Failed" }[s.state] || "")))),
      h("div", { class: "btns" }, busy ? h("button", { disabled: true }, u.state === "checking" ? "Checking…" : "Updating…")
        : found ? [button(found === 1 ? "Update " + u.steps.find((s) => s.available).name : `Install ${found} updates`, () => update(u), "primary"), button("Check again", () => startUpdate("check"))] : button("Check for updates", () => startUpdate("check"), "primary"))),
      u.log?.length && u.state !== "checking" ? card(busy || !u.log_at ? "Output" : `Output of the last update, ${when(u.log_at)}`, term(busy ? u.log.slice(-14) : u.log)) : null,
      h("p", { class: "note" }, "Only parts with a new version are updated, in this order. Building shairport-sync can take a long time. Music keeps playing, and nothing restarts until you choose to.")];
  },
  async "settings/backup"() {
    const file = h("input", { type: "file", accept: ".zip,application/zip", hidden: true, onchange: act(async (e) => {
      const f = e.target.files[0]; e.target.value = "";
      if (!f || !(await ask("Restore this backup?", `${f.name}. Your settings and radio stations are replaced by those in the backup. Covers, logos and filters are added; the ones you have now stay.`, "Restore"))) return;
      const d = new FormData(); d.append("file", f); toast("Restoring the backup…");
      const r = await api("backup", "POST", d); restored = r.notes; toast("Backup restored"); await render(); await askRestart(r.needs); }) });
    return [restored.length ? card("Still to do", restored.map((n) => h("p", { class: "note" }, n))) : null,
      kiosk ? h("p", { class: "note" }, "Open this page on a computer or phone to download or restore a backup.") : card("Backup",
        h("p", { class: "note" }, "One file with your settings, HAT, radio stations and their order, logos, your own covers and convolution filters."),
        h("div", { class: "btns" }, button("Download backup", () => { toast("Making the backup…"); const a = h("a", { href: "/api/backup", download: "" }); document.body.append(a); a.click(); a.remove(); }, "primary"), file, button("Restore a backup", () => file.click()))),
      h("p", { class: "note" }, "Not included: passwords, Wi-Fi, the hostname, the DAC levels and your music. The album list is rebuilt by scanning.")];
  },
  async "settings/status"() {
    const s = await api("system");
    const rows = { Model: s.model, Address: s.ips.map((i) => i.ip).join(", ") || "No network", "Shairport Sync": s.airplay || "Not running", Image: s.image,
      Temperature: s.temp && num(s.temp.toFixed(0), "°C"), Memory: `${size(s.mem_free)} free of ${size(s.mem_total)}`, Storage: `${size(s.disk_free)} free of ${size(s.disk_total)}`,
      "Uptime": s.uptime > 86400 ? Math.floor(s.uptime / 86400) + " days" : s.uptime > 3600 ? Math.floor(s.uptime / 3600) + " h" : Math.floor(s.uptime / 60) + " min", "Written since boot": s.written !== null && size(s.written) };
    const log = h("pre", { hidden: true });
    return [card("Status", h("dl", {}, Object.entries(rows).filter(([, x]) => x).flatMap(([k, x]) => [h("dt", {}, k), h("dd", {}, x)]))),
      card("Log", h("div", { class: "btns" }, [["airplay", "AirPlay"], ["gui", "GUI"], ["kiosk", "Display"], ["music", "Music"], ["update", "Update"], ["", "All"]].map(([u, t]) => button(t, async () => { log.textContent = (await api("logs?unit=" + u)) || "Empty"; log.hidden = false; log.scrollTop = log.scrollHeight; }))), log)];
  },
};
let restored = [];      // what is left to do after putting back a backup
const sw = (label, on, fn, sub) => h("div", { class: "row sw" }, h("label", {}, label, sub ? h("small", {}, sub) : null), h("input", { type: "checkbox", class: "switch", role: "switch", "aria-label": label, checked: on, onchange: (e) => fn(e.target.checked) }));
function mixerRow(cardId, m) {
  const set = act(async (part, value) => { try { await api("audio/mixer", "POST", { card: cardId, id: m.id, part, value }); } finally { render(); } });
  return h("div", { class: "row" }, h("div", {}, m.name), h("div", { class: "rng" },
    m.volume ? slider("m-" + m.id, { min: 0, max: 100, unit: "%" }, m.volume.percent, (n) => set("volume", n)) : null,
    m.enum ? h("select", { "aria-label": m.name, onchange: (e) => { e.target.blur(); set("enum", e.target.value); } }, m.enum.map((o) => h("option", { value: o, selected: o === m.value }, o))) : null,
    "switch" in m ? h("input", { type: "checkbox", class: "switch", role: "switch", "aria-label": m.name, checked: m.switch, onchange: (e) => set("switch", e.target.checked) }) : null));
}
const working = (u) => u.state === "checking" || u.state === "running";
function term(lines) {
  const e = h("pre", { class: "term", tabindex: "0", "aria-label": "Output of the update" }, lines.join("\n"));
  setTimeout(() => { e.scrollTop = e.scrollHeight; });
  return e;
}
async function startUpdate(mode) { await api("update/" + mode, "POST", {}); sessionStorage.updating = "1"; await render(); }
async function update(u) {
  const list = u.steps.filter((s) => s.available).map((s) => s.name).join(", ");
  if (await ask("Update now?", `${list}. This can take a long time. Do not turn off the Raspberry Pi. Music keeps playing, and nothing restarts until you choose to.`, "Update")) await startUpdate("install");
}
// Follows a running update, and loads the new interface once AirSleeve itself has been updated.
let upShown = "";
setInterval(async () => {
  if (document.hidden || editing()) return;
  if (version && conf.version !== version) return location.reload();
  if (tab !== "settings/updates" && !sessionStorage.updating) return;
  try {
    const u = await api("update");
    if (tab === "settings/updates" && JSON.stringify(u) !== upShown) await render();
    if (sessionStorage.updating && !working(u)) {
      delete sessionStorage.updating;
      if (u.steps.some((s) => s.state === "done")) await askRestart(u.needs);
    }
  } catch { /* the player is restarting */ }
}, 1200);
async function join(n) {
  let pw = "";
  if (n.secure) { pw = await ask(`Connect to ${n.ssid}`, "", "Connect", h("input", { type: "password", autocomplete: "off", "aria-label": "Wi-Fi password", placeholder: "Password" })); if (pw === null) return; }
  toast("Connecting…");
  try { await api("wifi/connect", "POST", { ssid: n.ssid, password: pw }); toast("Connected to " + n.ssid); } finally { render(); }
}

// ---- Navigation ----
const TABS = [["player", "Player", "note"], ["radio", "Radio", "radio"], ["files", "Files", "music"], ["dsp", "Sound", "dsp"], ["settings", "Settings", "settings"], ["power", "Shutdown", "power"]];
const SUBS = [["settings/output", "Output", "output", "Audio device, HAT and volume"], ["settings/airplay", "AirPlay", "airplay", "Name, password and protocol"],
  ["settings/music", "Radio and files", "music", "Radio covers, album scan and network share"],
  ["settings/display", "Display", "screen", "Local screen, scaling and sleep"], ["settings/network", "Network", "network", ""],
  ["settings/backup", "Backup", "backup", "Download or restore your settings"],
  ["settings/updates", "Updates", "update", "Raspberry Pi OS, AirSleeve and shairport-sync"], ["settings/status", "Status and log", "status", ""], ["radio/search", "Find a station"], ["radio/station", "Edit station"], ["files/folder", "Files"], ["dsp/filter", "Filter settings"]];
const isPage = (t) => t === "player" || Object.hasOwn(pages, t);
let irName = "", irOpen = new Set();     // the filter on that page
let seq = 0;
const render = act(async () => {
  document.querySelectorAll("nav button").forEach((b, i) => (TABS[i][0] === tab.split("/")[0] ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
  if (tab === "player") return drawPlayer();
  const n = ++seq, t = tab;
  if (!schema) { const r = await api("settings"); schema = r.schema; conf = r; version ??= r.version; mark(); }
  const kids = await pages[t]();
  if (n !== seq || t !== tab) return;
  const m = $("#main"), y = m.dataset.tab === t ? m.scrollTop : 0;
  m.dataset.tab = t;
  const sub = SUBS.find((x) => x[0] === t);
  m.replaceChildren(h("div", { class: ["radio", "files", "files/folder"].includes(t) ? "page broad" : "page" }, sub ? h("div", { class: "head" }, h("button", { class: "icon", "aria-label": "Back", onclick: up }, icon("back")), h("h1", {}, t === "files/folder" ? folderName() : sub[1])) : h("h1", {}, TABS.find((x) => x[0] === t)[1]), ...reminders(), ...kids.flat(Infinity).filter(Boolean)));
  const list = t === "files" || t === "dsp";
  m.scrollTop = y || (list ? listTop : 0);
  if (list) listTop = 0;
});
function up() {
  const at = folder.split("/");
  if (tab === "files/folder" && !fromList && at.length > (at[0] === "usb" ? 2 : 1)) { folder = at.slice(0, -1).join("/"); $("#main").dataset.tab = ""; return render(); }
  const y = listTop; go(tab === "files/folder" ? fromTab : tab.split("/")[0]); listTop = y;
}
function go(t) { listTop = 0; if (t === "files/folder" && !folder) t = "files"; if (t === "radio/station" && !stationUrl) t = "radio"; if (t === "dsp/filter" && !irName) t = "dsp"; if (!t.startsWith("radio")) arranging = false; tab = t; seq++; hatDraft = null; oskHide(); if (t === "player") { $("#main").dataset.tab = ""; } history.replaceState(null, "", "#" + t); render(); }
$("#nav").append(...TABS.map(([id, label, ic]) => h("button", id === "power" ? { onclick: powerMenu, "aria-haspopup": "dialog" } : { onclick: () => go(id) }, icon(ic), label)));
addEventListener("hashchange", () => { const t = location.hash.slice(1); if (t !== tab && isPage(t)) go(t); });

// ---- Back to the player while something plays, on the local screen and, if chosen, in every browser ----
let idle = performance.now(), choosing = false; // last touch; a file is being chosen
for (const ev of ["pointerdown", "pointermove", "keydown", "wheel", "scroll"]) addEventListener(ev, () => { idle = performance.now(); }, { passive: true, capture: true });
addEventListener("click", (e) => { if (e.target.matches?.("input[type=file]")) choosing = true; }, true);
for (const ev of ["change", "cancel", "pointerdown", "keydown"]) addEventListener(ev, () => { choosing = false; idle = performance.now(); }, true);
// Something typed or chosen that is not saved yet, or an open list: that gets more time.
const unsaved = () => !$("#osk").hidden || $("#unsaved") || document.activeElement?.matches("main select") || [...document.querySelectorAll("main input[type=text], main input[type=password]")].some((i) => i.value !== i.defaultValue);
setInterval(() => {
  const sec = (performance.now() - idle) / 1000, back = conf?.values.return_seconds ?? 10;
  if (sec >= 30 && $("#dialog").classList.contains("power")) $("#dialog").close(); // left open
  if (back && (kiosk || conf?.values.return_everywhere) && P.status === "Playing" && tab !== "player" && !$("#dialog").open && !choosing && !sessionStorage.updating && sec >= (unsaved() ? Math.max(back, 120) : back)) go("player");
}, 1000);

// ---- Local screen: keyboard and sleep ----
let oskTarget, shift = false, sym = false;
const TYPED = "input:is([type=text], [type=search], [type=password], [type=number])";
function oskHide() { $("#osk").hidden = true; document.body.classList.remove("osk"); }
if (kiosk) {
  document.body.classList.add("touch", "kiosk");
  // The logo of the start screen lies on top until this says that the player is really on the screen.
  (async () => {
    if (document.readyState !== "complete") await new Promise((r) => addEventListener("load", r));
    await document.fonts.ready;
    for (let i = 0; i < 150 && P.running == null; i++) await new Promise((r) => setTimeout(r, 100));
    await Promise.all([...document.images].map((i) => i.decode().catch(() => {})));
    for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame);
    for (let i = 0; i < 20; i++) try { await api("screen", "POST", { ready: true }); break; } catch { await new Promise((r) => setTimeout(r, 500)); }
  })();
  addEventListener("contextmenu", (e) => e.preventDefault());
  const L = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"], Y = ["1234567890", "!@#$%^&*()", "-_=+[]{}/\\", ";:'\",.<>?|~`"];
  const type = (k) => { if (oskTarget) { put(oskTarget, k); oskTarget.dispatchEvent(new Event("input", { bubbles: true })); } };
  const put = (t, k) => {
    if (t.type === "number") { t.value = k === "⌫" ? t.value.slice(0, -1) : t.value + k; return; }
    const [a, b] = [t.selectionStart, t.selectionEnd];
    if (k === "⌫") t.setRangeText("", a === b ? Math.max(0, a - 1) : a, b, "end");
    else if (!(t.maxLength > 0 && t.value.length >= t.maxLength)) t.setRangeText(k, a, b, "end");
  };
  const draw = () => {
    const key = (t, fn, cls = "") => h("button", { type: "button", class: cls, onpointerdown: (e) => { e.preventDefault(); fn(); } }, t);
    const numeric = oskTarget?.type === "number";
    const rows = numeric ? ["123", "456", "789", "-0."] : sym ? Y : L;
    $("#osk").replaceChildren(...rows.map((r, i) => h("div", {}, i === 3 && !numeric && !sym ? key("⇧", () => { shift = !shift; draw(); }, "w") : null,
      [...r].map((k) => { const c = shift && !sym ? k.toUpperCase() : k; return key(c, () => { type(c); if (shift) { shift = false; draw(); } }); }), i === 3 ? key("⌫", () => type("⌫"), "w") : null)),
      h("div", {}, numeric ? null : key(sym ? "abc" : "#+=", () => { sym = !sym; draw(); }, "w"), numeric ? null : key("space", () => type(" "), "sp"),
        key("Done", () => { const t = oskTarget; t.dispatchEvent(new Event("change", { bubbles: true })); if (t.form) t.form.requestSubmit(); t.blur(); }, "w primary")));
  };
  // A touch only becomes a click when the finger lifts. If the keyboard or the black screen has gone by then, the click
  // would land on whatever was below it, such as Shutdown. So a touch that closes one of those does nothing else, except on search results.
  let used = false;
  const belongs = (t) => t.closest("form, dialog")?.contains(oskTarget) || t.closest(tab === "radio/search" ? ".entry" : ".tile, .song"); // its buttons, and what was found
  addEventListener("pointerdown", (e) => {
    const osk = $("#osk");
    used = !$("#blank").hidden || (!osk.hidden && (osk.contains(e.target) || !(e.target.matches(TYPED) || belongs(e.target))));
  }, true);
  addEventListener("keydown", () => { used = false; }, true);
  for (const ev of ["mousedown", "mouseup", "click"]) addEventListener(ev, (e) => {
    if (!used || !e.isTrusted) return;
    e.preventDefault(); e.stopPropagation();
    if (ev === "click" && !$("#osk").hidden && !$("#osk").contains(e.target)) oskTarget.blur(); // beside the keyboard: close it
  }, true);
  $("#osk").addEventListener("pointerdown", (e) => e.preventDefault()); // between two keys: keep the keyboard open
  addEventListener("focusin", (e) => {
    if (!e.target.matches(TYPED)) return;
    oskTarget = e.target; shift = sym = false; draw();
    // Everything outside a modal dialog is inert, so the keyboard moves into it.
    (e.target.closest("dialog") || document.body).append($("#osk"));
    $("#osk").hidden = false; document.body.style.setProperty("--osk", $("#osk").offsetHeight + "px"); document.body.classList.add("osk"); setTimeout(() => e.target.scrollIntoView({ block: "center" }), 50);
  });
  addEventListener("focusout", () => setTimeout(() => { if (!document.activeElement?.matches(TYPED)) oskHide(); }, 0));
  // Not Date.now(): without a clock battery the time jumps ahead once the Pi is online, and the screen would go off at once
  let quiet = performance.now(); // last touch or music
  const wake = () => { quiet = performance.now(); };
  for (const ev of ["pointerdown", "pointermove", "keydown"]) addEventListener(ev, wake, { passive: true });
  $("#blank").addEventListener("pointerdown", (e) => { e.preventDefault(); wake(); $("#blank").hidden = true; api("display/on", "POST", {}).catch(() => {}); });
  setInterval(() => {
    const lim = conf?.values.kiosk_blank_minutes ?? 10;
    if (P.status === "Playing") { quiet = performance.now(); return; }
    if (lim && (performance.now() - quiet) / 60000 >= lim && $("#blank").hidden) { $("#blank").hidden = false; api("display/off", "POST", {}).catch(() => {}); }
  }, 1000);
}
const start = location.hash.slice(1);
if (isPage(start)) tab = ["files/folder", "radio/station", "dsp/filter"].includes(start) ? start.split("/")[0] : start;
render(); connect();
