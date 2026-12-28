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
  e.append(...kids.flat().filter((x) => x !== null && x !== undefined && x !== false));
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
  system: ["M12 3v8M7.500 6a8 8 0 1 0 9 0"],
};
function icon(n) {
  const [d, f] = ICONS[n], s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS(s.namespaceURI, "path");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", f ? "i f" : "i"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", d); s.append(p);
  return s;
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
function ask(title, text, yes, extra) {
  return new Promise((res) => {
    const d = $("#dialog"); let ans = null;
    d.replaceChildren(h("form", { method: "dialog", onsubmit: () => (ans = extra ? extra.value : true) },
      h("h2", {}, title), text ? h("p", {}, text) : null, extra,
      h("div", { class: "btns" }, h("button", { type: "button", onclick: () => d.close() }, "Cancel"), h("button", { class: "primary" }, yes))));
    d.onclose = () => { oskHide(); $("#main").after(d); res(ans); };
    d.showModal();
  });
}
const time = (s) => (s = Math.max(0, Math.floor(s)), (s >= 3600 ? Math.floor(s / 3600) + ":" + String(Math.floor(s / 60) % 60).padStart(2, "0") : Math.floor(s / 60)) + ":" + String(s % 60).padStart(2, "0"));
const size = (b) => b > 1e9 ? (b / 1e9).toFixed(1) + " GB" : b > 1e6 ? Math.round(b / 1e6) + " MB" : Math.round(b / 1e3) + " kB";
const num = (v, unit) => String(v).replace("-", "−") + (unit ? (unit === "%" ? "%" : " " + unit) : "");

// ---- State ----
let P = { running: false }, recv = 0, conf = null, schema = null, tab = "player", ui = null, dragging = false, warned = false;

function connect() {
  const es = new EventSource("/api/events");
  es.addEventListener("player", (e) => { P = JSON.parse(e.data); recv = performance.now(); if (tab === "player") drawPlayer(); });
  es.addEventListener("settings", (e) => { conf = JSON.parse(e.data); if (tab !== "player" && !editing()) render(); });
  es.addEventListener("devices", () => { if (tab === "output" && !editing()) render(); });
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
      : P.running === false ? ["AirPlay is not running", "Check under Output that an audio device is selected."]
      : [name, "Ready to play. Choose this player in the AirPlay menu on your iPhone, iPad or Mac."];
    main.replaceChildren(h("div", { class: "idle" }, icon("airplay"), h("h1", {}, t), h("p", {}, s)));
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
  u.tech.textContent = [P.client, fmt(P.source_format)].filter(Boolean).join(" · ");
  tick();
}
// AirPlay volume runs from -30 to 0 dB; 0% is mute.
const db = (p) => (+p ? num(Math.round((+p * 0.3 - 30) * 2) / 2, "dB") : "Muted");
const fmt = (s) => { const m = /^(\w+)\/(\d+)\/(\w+)/.exec(s || ""); return m ? `${m[1]} ${num(m[2] / 1000)} kHz` : ""; };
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
  u.root = h("div", { class: "player" }, u.art, h("div", { class: "now" }, h("div", {}, u.title, h("div", { class: "sub" }, u.artist, u.album)),
    u.prog, h("div", { class: "ctl" }, u.shuffle, u.prev, u.play, u.next, u.loop), h("div", { class: "vol" }, icon("low"), u.vol, icon("high"), u.db), u.tech));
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
  const restarts = Object.keys(patch).some((k) => { const s = schema.find((x) => x.key === k); return !s.live && !s.scope; });
  if (restarts && P.status === "Playing" && !warned) {
    if (!(await ask("Restart AirPlay?", "This change interrupts the music that is playing.", "Apply"))) return render();
    warned = true;
  }
  try {
    const r = await api("settings", "PATCH", patch);
    conf = r; toast(r.restarted ? "Saved, AirPlay restarted" : "Saved");
  } finally { render(); }
});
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
const pages = {
  async output() {
    const a = await api("audio"), v = conf.values, cur = a.active;
    if (!hatDraft) hatDraft = { hat: a.boot.hat, params: [...a.boot.params], onboard: a.boot.onboard };
    const hat = a.hats.find((x) => x.id === hatDraft.hat);
    const vendors = [...new Set(a.hats.map((x) => x.vendor))];
    const dirty = JSON.stringify(hatDraft) !== JSON.stringify(a.boot);
    const missing = v.output_device !== "auto" && !a.devices.some((d) => d.id === v.output_device);
    const eeprom = [a.eeprom.vendor, a.eeprom.product].filter(Boolean).join(" ");
    const hw = a.mixer.filter((m) => m.volume);
    const PN = { slave: "Pi as clock master (slave)", leds_off: "LEDs off", auto_mute: "Auto mute", mute_ext_ctl: "External mute control", auto_mute_amp: "Auto-mute amplifier", unmute_amp: "Amplifier always on", glb_mclk: "Global MCLK" };
    return [
      a.reboot_needed ? h("div", { class: "warn" }, h("span", {}, "Restart the Raspberry Pi to activate the selected HAT."), button("Restart now", () => power("reboot"), "primary")) : null,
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
        dirty ? h("div", { class: "btns" }, button("Save", async () => { const r = await api("audio/hat", "POST", hatDraft); hatDraft = null; toast(r.reboot_needed ? "Saved, restart needed" : "Saved"); render(); }, "primary"), button("Cancel", () => { hatDraft = null; render(); })) : null),
      card("Volume", fields("volume", ["mixer_control", "volume_control_combined_hardware_priority", ...(hw.length || v.volume_mode === "hardware" ? [] : ["volume_mode"])]),
        !hw.length && v.volume_mode !== "hardware" ? h("p", { class: "note" }, "This device has no hardware control; volume is handled in software.") : null,
        v.volume_mode === "hardware" ? [h("div", { class: "row" }, h("label", { for: "mixer" }, "Hardware control"), h("select", { id: "mixer", onchange: (e) => { e.target.blur(); save({ mixer_control: e.target.value }); } }, hw.map((m) => h("option", { value: m.id, selected: m.id === v.mixer_control }, m.name)))), field(schema.find((s) => s.key === "volume_control_combined_hardware_priority"))] : null),
      a.mixer.length ? more("Sound card settings", a.mixer.filter((m) => !(v.volume_mode === "hardware" && m.id === v.mixer_control)).map((m) => mixerRow(cur.card, m))) : null,
      more("Format", fields("output", ["output_device"])),
    ];
  },
  async dsp() {
    const irs = await api("ir"), v = conf.values, F = (k) => field(schema.find((s) => s.key === k));
    const file = h("input", { type: "file", accept: ".wav,.flac,.aif,.aiff,.w64", hidden: true, onchange: act(async (e) => {
      const f = new FormData(); f.append("file", e.target.files[0]); await api("ir", "POST", f); toast("Impulse response added"); render(); }) });
    return [...warnings(),
      card("Convolution", F("convolution_enabled"), irs.length ? null : h("p", { class: "note" }, "Add an impulse response, such as a room correction from REW. Use a separate file for each sample rate (44.1 and 48 kHz)."),
        irs.map((i) => { const on = v.ir_files.includes(i.name); return h("div", { class: "rng" }, pick(on, () => save({ ir_files: on ? v.ir_files.filter((n) => n !== i.name) : [...v.ir_files, i.name] }), i.name, `${num(i.rate / 1000)} kHz · ${i.channels === 1 ? "mono" : i.channels === 2 ? "stereo" : i.channels + " channels"} · ${num(i.seconds.toFixed(2))} s`, true),
          on ? null : button("Delete", async () => { if (await ask("Delete impulse response?", i.name, "Delete")) { await api("ir/" + encodeURIComponent(i.name), "DELETE"); render(); } })); }),
        kiosk ? h("p", { class: "note" }, "Add files from a computer or phone.") : h("div", { class: "btns" }, file, button("Add impulse response", () => file.click())),
        F("convolution_gain"), F("convolution_max_length_in_seconds"), F("convolution_thread_pool_size")),
      card("Loudness", v.volume_mode === "hardware" ? h("p", { class: "note" }, "Loudness only works with software volume. You are using hardware volume; change that under Output.") : [F("loudness_enabled"), F("loudness_reference_volume_db")])];
  },
  async screen() {
    const s = await api("system"), F = (k) => field(schema.find((x) => x.key === k));
    const out = schema.find((x) => x.key === "kiosk_output");
    const names = [...new Set(["auto", ...s.displays, conf.values.kiosk_output])];
    return [card("Local screen", F("kiosk_enabled"), h("p", { class: "note" }, s.displays.length ? "Connected: " + s.displays.join(", ") : "No screen connected."),
      field({ ...out, kind: "enum", options: names.map((n) => [n, n === "auto" ? "Automatic" : n]) }), F("kiosk_rotation"), F("kiosk_scale")),
      card("Power", s.backlight ? F("kiosk_brightness") : null, F("kiosk_blank_minutes"))];
  },
  async system() {
    const s = await api("system"), w = await api("wifi"), up = await api("update");
    const rows = { Model: s.model, Address: s.ips.map((i) => i.ip).join(", ") || "No network", "Shairport Sync": s.airplay || "Not running", Image: s.image,
      Temperature: s.temp && num(s.temp.toFixed(0), "°C"), Memory: `${size(s.mem_free)} free of ${size(s.mem_total)}`, Storage: `${size(s.disk_free)} free of ${size(s.disk_total)}`,
      "Uptime": s.uptime > 86400 ? Math.floor(s.uptime / 86400) + " days" : s.uptime > 3600 ? Math.floor(s.uptime / 3600) + " h" : Math.floor(s.uptime / 60) + " min", "Written since boot": s.written !== null && size(s.written) };
    const log = h("pre", { hidden: true });
    return [
      card("Power", h("div", { class: "btns" }, button("Restart", () => power("reboot")), button("Shut down", () => power("poweroff"), "danger"), button("Restart AirPlay", async () => { await api("system/restart-airplay", "POST", {}); toast("AirPlay restarted"); }))),
      card("AirPlay", fields("airplay")),
      card("Network", h("div", { class: "row" }, h("div", {}, h("label", { for: "host" }, "Hostname"), h("small", {}, `Available at http://${s.hostname}.local`)),
        h("input", { type: "text", id: "host", value: s.hostname, maxLength: 32, autocapitalize: "none", onkeydown: (e) => e.key === "Enter" && e.target.blur(), onchange: act(async (e) => { const n = e.target.value.trim().toLowerCase(); await api("system/hostname", "POST", { name: n }); toast(`Now available at http://${n}.local`); render(); }) })),
        w.present ? [w.networks.map((n) => pick(n.active, () => (n.active ? null : join(n)), n.ssid, n.active ? "Connected" : `${n.signal}% signal${n.secure ? "" : " · open"}`)),
          h("div", { class: "btns" }, button("Scan for networks", async () => { toast("Scanning…"); await api("wifi?scan=1"); render(); }),
            w.saved.map((c) => button(`Forget ${c.name}`, async () => { if (await ask("Forget network?", c.name, "Forget")) { await api("wifi/forget", "POST", { uuid: c.uuid }); render(); } })))] : h("p", { class: "note" }, "No wifi adapter found.")),
      card("Status", h("dl", {}, Object.entries(rows).filter(([, x]) => x).flatMap(([k, x]) => [h("dt", {}, k), h("dd", {}, x)]))),
      card("Updates", h("div", { class: "row" }, h("div", {}, "shairport-sync", h("small", {}, up.text || "Downloads, builds and installs the latest release.")),
        button(up.state === "running" ? "Updating…" : "Update", updateShairport))),
      more("Sync and diagnostics", fields("sync")),
      more("Log", h("div", { class: "btns" }, [["airplay", "AirPlay"], ["gui", "GUI"], ["kiosk", "Screen"], ["update", "Update"], ["", "All"]].map(([u, t]) => button(t, async () => { log.textContent = (await api("logs?unit=" + u)) || "Empty"; log.hidden = false; log.scrollTop = log.scrollHeight; }))), log),
    ];
  },
};
const sw = (label, on, fn, sub) => h("div", { class: "row sw" }, h("label", {}, label, sub ? h("small", {}, sub) : null), h("input", { type: "checkbox", class: "switch", role: "switch", "aria-label": label, checked: on, onchange: (e) => fn(e.target.checked) }));
function mixerRow(cardId, m) {
  const set = act(async (part, value) => { try { await api("audio/mixer", "POST", { card: cardId, id: m.id, part, value }); } finally { render(); } });
  return h("div", { class: "row" }, h("div", {}, m.name), h("div", { class: "rng" },
    m.volume ? slider("m-" + m.id, { min: 0, max: 100, unit: "%" }, m.volume.percent, (n) => set("volume", n)) : null,
    m.enum ? h("select", { "aria-label": m.name, onchange: (e) => { e.target.blur(); set("enum", e.target.value); } }, m.enum.map((o) => h("option", { value: o, selected: o === m.value }, o))) : null,
    "switch" in m ? h("input", { type: "checkbox", class: "switch", role: "switch", "aria-label": m.name, checked: m.switch, onchange: (e) => set("switch", e.target.checked) }) : null));
}
async function power(a) {
  const off = a === "poweroff";
  if (!(await ask(off ? "Shut down the Raspberry Pi?" : "Restart the Raspberry Pi?", off ? "After that, you can only turn it on with the power button or by reconnecting power." : "This takes about a minute.", off ? "Shut down" : "Restart"))) return;
  await api("system/" + a, "POST", {}); toast(off ? "Shutting down…" : "Restarting…");
}
async function updateShairport() {
  if ((await api("update")).state === "running") return toast("The update is still running");
  toast("Checking for updates…");
  const u = await api("update/check");
  if (!u.newer) return toast(`You already have the latest version (${u.installed})`);
  if (!(await ask(`Update to shairport-sync ${u.latest}?`, `You now have ${u.installed}. The new version is built on the Raspberry Pi, which can take a long time. Do not turn it off. Music keeps playing, but stops briefly at the end.`, "Update"))) return;
  await api("system/update-shairport", "POST", {}); toast("Update started"); setTimeout(render, 1500);
}
// Follow a running update while the System page is open.
let upText = "";
setInterval(async () => {
  if (tab !== "system" || document.hidden || editing()) return;
  try { const u = await api("update"); if (u.text !== upText) { upText = u.text; render(); } } catch { /* the player is restarting */ }
}, 4000);
async function join(n) {
  let pw = "";
  if (n.secure) { pw = await ask(`Connect to ${n.ssid}`, "", "Connect", h("input", { type: "password", autocomplete: "off", "aria-label": "Wifi password", placeholder: "Password" })); if (pw === null) return; }
  toast("Connecting…");
  try { await api("wifi/connect", "POST", { ssid: n.ssid, password: pw }); toast("Connected to " + n.ssid); } finally { render(); }
}

// ---- Navigation ----
const TABS = [["player", "Player", "note"], ["output", "Output", "output"], ["dsp", "Sound", "dsp"], ["screen", "Screen", "screen"], ["system", "System", "system"]];
let seq = 0;
const render = act(async () => {
  document.querySelectorAll("nav button").forEach((b, i) => (TABS[i][0] === tab ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
  if (tab === "player") return drawPlayer();
  const n = ++seq, t = tab;
  if (!schema) { const r = await api("settings"); schema = r.schema; conf = r; }
  const kids = await pages[t]();
  if (n !== seq || t !== tab) return;
  const m = $("#main"), y = m.dataset.tab === t ? m.scrollTop : 0;
  m.dataset.tab = t;
  m.replaceChildren(h("div", { class: "page" }, h("h1", {}, TABS.find((x) => x[0] === t)[1]), ...kids.flat().filter(Boolean)));
  m.scrollTop = y;
});
function go(t) { tab = t; seq++; hatDraft = null; oskHide(); if (t === "player") { $("#main").dataset.tab = ""; } history.replaceState(null, "", "#" + t); render(); }
$("#nav").append(...TABS.map(([id, label, ic]) => h("button", { onclick: () => go(id) }, icon(ic), label)));

// ---- Local screen: keyboard, sleep, back to player ----
let oskTarget, shift = false, sym = false;
function oskHide() { $("#osk").hidden = true; document.body.classList.remove("osk"); }
if (kiosk) {
  document.body.classList.add("touch", "kiosk");
  addEventListener("pointermove", (e) => document.body.classList.toggle("touch", e.pointerType !== "mouse"));
  addEventListener("contextmenu", (e) => e.preventDefault());
  const L = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"], Y = ["1234567890", "!@#$%^&*()", "-_=+[]{}/\\", ";:'\",.<>?|~`"];
  const type = (k) => {
    const t = oskTarget; if (!t) return;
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
  addEventListener("focusin", (e) => {
    if (!e.target.matches("input[type=text],input[type=password],input[type=number]")) return;
    oskTarget = e.target; shift = sym = false; draw();
    // Everything outside a modal dialog is inert, so the keyboard moves into it.
    (e.target.closest("dialog") || document.body).append($("#osk"));
    $("#osk").hidden = false; document.body.style.setProperty("--osk", $("#osk").offsetHeight + "px"); document.body.classList.add("osk"); setTimeout(() => e.target.scrollIntoView({ block: "center" }), 50);
  });
  addEventListener("focusout", () => setTimeout(() => { if (!document.activeElement?.matches("input[type=text],input[type=password],input[type=number]")) oskHide(); }, 0));
  let idle = Date.now(), quiet = idle; // last touch; last touch or music
  const wake = () => { idle = quiet = Date.now(); };
  for (const ev of ["pointerdown", "pointermove", "keydown"]) addEventListener(ev, wake, { passive: true });
  $("#blank").addEventListener("pointerdown", (e) => { e.preventDefault(); wake(); $("#blank").hidden = true; api("display/on", "POST", {}).catch(() => {}); });
  setInterval(() => {
    const min = (Date.now() - idle) / 60000, lim = conf?.values.kiosk_blank_minutes ?? 10;
    if (P.status === "Playing") { if (min > 1.5 && tab !== "player" && !$("#dialog").open) go("player"); quiet = Date.now(); return; }
    if (lim && (Date.now() - quiet) / 60000 >= lim && $("#blank").hidden) { $("#blank").hidden = false; api("display/off", "POST", {}).catch(() => {}); }
  }, 5000);
}
const start = location.hash.slice(1);
if (TABS.some((t) => t[0] === start)) tab = start;
render(); connect();
