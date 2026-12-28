#!/usr/bin/python3
"""Web-GUI en API van AirSleeve. Praat via D-Bus met shairport-sync."""
import asyncio, hashlib, ipaddress, json, logging, os, re, socket, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c
from aiohttp import web
from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus

log = logging.getLogger("airsleeve")
SPS, SPS_PATH = "org.gnome.ShairportSync", "/org/gnome/ShairportSync"
MPRIS, MPRIS_PATH = "org.mpris.MediaPlayer2.ShairportSync", "/org/mpris/MediaPlayer2"
RC, ARC, PLAYER = SPS + ".RemoteControl", SPS + ".AdvancedRemoteControl", "org.mpris.MediaPlayer2.Player"
PROPS = "org.freedesktop.DBus.Properties"
COMMANDS = {"play": "Play", "pause": "Pause", "playpause": "PlayPause", "next": "Next", "previous": "Previous", "stop": "Stop"}
ART_DIR = "/run/shairport-sync/art/"


async def sh(*args, stdin=None, timeout=60):
    p = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.PIPE, env={**os.environ, "LC_ALL": "C.UTF-8"})
    try:
        out, err = await asyncio.wait_for(p.communicate((stdin or "").encode()), timeout)
    except asyncio.TimeoutError:
        p.kill()
        raise c.Invalid("Opdracht duurde te lang")
    return p.returncode, out.decode(errors="replace"), err.decode(errors="replace")


async def helper(verb, **data):
    rc, _, err = await sh("sudo", "-n", f"{c.LIB}/helper", verb, stdin=json.dumps(data), timeout=90)
    if rc:
        raise c.Invalid(err.strip() or "Opdracht mislukt")


def plain(v):
    if isinstance(v, Variant):
        return plain(v.value)
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


class App:
    def __init__(self):
        self.settings = c.load()
        self.bus = None
        self.player = {"running": False}
        self.art = None          # (hash, mime, bytes)
        self.art_src = None
        self.clients = set()
        self.refresh_ev = asyncio.Event()
        self.lock = asyncio.Lock()
        self.devs = c.devices()
        self.active_device = None
        self.blanked = False
        self.boot_at_start = self._boot_snapshot()

    # -- D-Bus --
    async def call(self, dest, path, iface, member, sig="", body=()):
        r = await asyncio.wait_for(self.bus.call(Message(destination=dest, path=path, interface=iface, member=member,
                                                         signature=sig, body=list(body))), 5)
        if r.message_type == MessageType.ERROR:
            raise RuntimeError(f"{r.error_name}: {r.body}")
        return r.body

    async def get_all(self, dest, path, iface):
        return plain((await self.call(dest, path, PROPS, "GetAll", "s", [iface]))[0])

    async def set_prop(self, iface, name, sig, value):
        await self.call(SPS, SPS_PATH, PROPS, "Set", "ssv", [iface, name, Variant(sig, value)])

    async def dbus_loop(self):
        while True:
            try:
                self.bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
                self.bus.add_message_handler(self._on_message)
                D = "org.freedesktop.DBus"
                for rule in (f"type='signal',sender='{SPS}',interface='{PROPS}'",
                             f"type='signal',sender='{MPRIS}',interface='{PROPS}'",
                             f"type='signal',sender='{D}',member='NameOwnerChanged',arg0='{SPS}'"):
                    await self.call(D, "/org/freedesktop/DBus", D, "AddMatch", "s", [rule])
                self.refresh_ev.set()
                await self.bus.wait_for_disconnect()
            except Exception as e:
                log.warning("D-Bus: %s", e)
            self.bus = None
            await asyncio.sleep(3)

    def _on_message(self, m):
        if m.message_type == MessageType.SIGNAL:
            self.refresh_ev.set()

    async def refresh_loop(self):
        while True:
            timeout = 3 if self.clients and self.player.get("status") == "Playing" else 30
            try:
                await asyncio.wait_for(self.refresh_ev.wait(), timeout)
                await asyncio.sleep(0.12)  # signalen komen in groepjes
            except asyncio.TimeoutError:
                pass
            self.refresh_ev.clear()
            try:
                new = await self.read_player()
            except Exception as e:
                log.debug("speler niet bereikbaar: %s", e)
                new = {"running": False}
            if new != self.player:
                if new.get("status") == "Playing" and self.player.get("status") != "Playing":
                    self.blank(False)
                self.player = new
                self.push("player", new)

    async def read_player(self):
        if not self.bus:
            return {"running": False}
        base = await self.get_all(SPS, SPS_PATH, SPS)
        rc = await self.get_all(SPS, SPS_PATH, RC)
        arc = await self.get_all(SPS, SPS_PATH, ARC)
        mp = await self.get_all(MPRIS, MPRIS_PATH, PLAYER)
        meta = {**mp.get("Metadata", {}), **rc.get("Metadata", {})}
        active = bool(base.get("Active"))
        status = rc.get("PlayerState") if rc.get("PlayerState") in ("Playing", "Paused") else mp.get("PlaybackStatus", "Stopped")
        has = active or status in ("Playing", "Paused")
        self.load_art(meta.get("mpris:artUrl") if has else None)
        vol = rc.get("AirplayVolume", -144.0)
        first = lambda k: ", ".join(x for x in meta.get(k, []) if x)
        length = meta.get("mpris:length", 0) / 1e6
        if not length:  # klassiek AirPlay geeft soms alleen begin/nu/eind in frames van 44,1 kHz
            m = re.fullmatch(r"(\d+)/\d+/(\d+)", rc.get("ProgressString") or "")
            length = ((int(m[2]) - int(m[1])) % 2**32) / 44100 if m else 0
        return {
            "running": True, "active": active, "status": status if has else "Stopped",
            "title": meta.get("xesam:title", "") if has else "", "artist": first("xesam:artist") if has else "",
            "album": meta.get("xesam:album", "") if has else "", "genre": first("xesam:genre") if has else "",
            "length": length if has else 0,
            "position": max(0, mp.get("Position", 0) / 1e6) if has else 0, "at": time.time(),
            "art": self.art[0] if self.art else None,
            "volume": 0 if vol < -30 else round((vol + 30) / 30 * 100), "muted": vol < -30,
            "shuffle": arc.get("Shuffle"), "loop": arc.get("LoopStatus"),
            "client": rc.get("ClientName", "") if has else "", "stream": rc.get("StreamType", "") if has else "",
            "source_format": base.get("SourceFormat", "") if has else "", "output_format": base.get("OutputFormat", "") if has else "",
            "service_name": base.get("ServiceName", ""), "version": base.get("Version", ""),
        }

    def load_art(self, url):
        if url == self.art_src and (self.art or not url):
            return
        self.art_src, self.art = url, None
        if not url:
            return
        p = os.path.realpath(url.removeprefix("file://"))
        if not p.startswith(ART_DIR):
            return
        try:
            with open(p, "rb") as f:
                data = f.read(16 << 20)
        except OSError:
            return
        mime = "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png" if data[:4] == b"\x89PNG" else None
        if mime:
            self.art = (hashlib.sha1(data).hexdigest()[:16], mime, data)

    # -- Gebeurtenissen naar browsers --
    def push(self, kind, data):
        msg = f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()
        for q in list(self.clients):
            if q.full():
                self.clients.discard(q)
                q.get_nowait()
                q.put_nowait(None)
            else:
                q.put_nowait(msg)

    def push_settings(self):
        self.push("settings", self.settings_view())

    def settings_view(self):
        try:
            warn = c.check(self.settings, c.ir_list())
        except c.Invalid as e:
            warn = [{"text": str(e)}]
        # De GUI is open: het AirPlay-wachtwoord gaat er wel in, maar nooit meer uit.
        return {"values": {**self.settings, "password": ""}, "password_set": bool(self.settings["password"]), "warnings": warn}

    # -- Audio --
    async def device_loop(self):
        """Volgt in- en uitpluggen; leest alleen procfs, dus geen SD-verkeer."""
        while True:
            await asyncio.sleep(4)
            devs = c.devices()
            ids = lambda l: [d["id"] for d in l]
            if ids(devs) == ids(self.devs):
                self.devs = devs
                continue
            before = c.resolve_device(self.settings["output_device"], self.devs)
            after = c.resolve_device(self.settings["output_device"], devs)
            self.devs = devs
            self.push("devices", {})
            if (after or {}).get("id") != (before or {}).get("id"):
                log.info("uitgang gewijzigd naar %s", after and after["id"])
                try:
                    await helper("restart-airplay")
                except c.Invalid as e:
                    log.warning("%s", e)

    def _boot_snapshot(self):
        """Onthoudt de opstartconfiguratie waarmee deze sessie is gestart."""
        p = f"{c.RUN}/boot-config"
        if not os.path.exists(p):
            c.write_atomic(p, c._read(c.BOOT_TXT))
        return c._read(p)

    # -- Scherm --
    def write_kiosk(self):
        c.write_atomic(f"{c.RUN}/kiosk.json", json.dumps({k: v for k, v in self.settings.items() if k.startswith("kiosk_")}))

    def backlights(self):
        d = "/sys/class/backlight"
        return [f"{d}/{b}" for b in os.listdir(d)] if os.path.isdir(d) else []

    def _write(self, p, val):
        try:
            with open(p, "w") as f:
                f.write(str(val))
        except OSError as e:
            log.warning("%s: %s", p, e)

    def blank(self, on):
        if on == self.blanked:
            return
        self.blanked = on
        for b in self.backlights():
            self._write(b + "/bl_power", 4 if on else 0)
        self.push("blank", on)

    def brightness(self):
        for b in self.backlights():
            m = int(c._read(b + "/max_brightness") or 0)
            if m:
                self._write(b + "/brightness", max(1, round(m * self.settings["kiosk_brightness"] / 100)))


A: App = None
routes = web.RouteTableDef()


def ok(data=None):
    return web.json_response(data if data is not None else {"ok": True})


async def body(req):
    try:
        d = await req.json()
    except ValueError:
        raise c.Invalid("Ongeldige aanvraag")
    if not isinstance(d, dict):
        raise c.Invalid("Ongeldige aanvraag")
    return d


@web.middleware
async def guard(req, handler):
    """De GUI is open voor het hele netwerk, maar niet voor willekeurige websites in de browser
    van een huisgenoot: controleer Host (DNS-rebinding) en Origin (CSRF)."""
    host = req.host.rsplit(":", 1)[0].strip("[]").lower() if not req.host.endswith("]") else req.host.strip("[]")
    own = socket.gethostname().lower()
    try:
        ipaddress.ip_address(host.split("%")[0])
        good = True
    except ValueError:
        good = host == "localhost" or host.split(".")[0] == own or host.endswith(".local")
    if not good:
        return web.Response(status=403, text="Onbekende hostnaam")
    if req.method not in ("GET", "HEAD"):
        origin = req.headers.get("Origin")
        if (origin and origin.split("://")[-1] != req.host) or req.headers.get("X-Requested-With") != "airsleeve":
            return web.Response(status=403, text="Aanvraag van een andere website geweigerd")
    try:
        r = await handler(req)
    except c.Invalid as e:
        return web.json_response({"error": str(e)}, status=400)
    if not r.prepared:
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers.setdefault("Cache-Control", "no-cache")
    return r


@routes.get("/")
async def index(req):
    return web.FileResponse(f"{c.LIB}/web/index.html")


@routes.get("/api/events")
async def events(req):
    r = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    await r.prepare(req)
    q = asyncio.Queue(maxsize=50)
    A.clients.add(q)
    A.refresh_ev.set()
    try:
        for kind, d in (("player", A.player), ("settings", A.settings_view()), ("blank", A.blanked)):
            await r.write(f"event: {kind}\ndata: {json.dumps(d, ensure_ascii=False)}\n\n".encode())
        while True:
            try:
                m = await asyncio.wait_for(q.get(), 20)
            except asyncio.TimeoutError:
                m = b": ping\n\n"
            if m is None:
                break
            await r.write(m)
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        A.clients.discard(q)
    return r


@routes.get("/api/player")
async def player(req):
    return ok(A.player)


@routes.get("/api/artwork")
async def artwork(req):
    if not A.art:
        raise web.HTTPNotFound()
    h, mime, data = A.art
    return web.Response(body=data, content_type=mime, headers={
        "Cache-Control": "private, max-age=3600" if req.query.get("v") == h else "no-store"})


@routes.post("/api/player/volume")
async def volume(req):
    try:
        p = float((await body(req)).get("value"))
    except (TypeError, ValueError):
        raise c.Invalid("Ongeldig volume")
    if not 0 <= p <= 100:
        raise c.Invalid("Ongeldig volume")
    db = -144.0 if p == 0 else -30.0 + p * 0.3
    await dbus_try(A.call(SPS, SPS_PATH, RC, "SetAirplayVolume", "d", [db]))
    A.refresh_ev.set()
    return ok()


async def dbus_try(coro):
    if not A.bus:
        coro.close()
        raise c.Invalid("AirPlay is niet actief")
    try:
        return await coro
    except (RuntimeError, asyncio.TimeoutError) as e:
        log.info("bediening: %s", e)
        raise c.Invalid("Het afspelende apparaat reageert niet op deze opdracht")


@routes.post("/api/player/{cmd}")
async def command(req):
    cmd = req.match_info["cmd"]
    if cmd in COMMANDS:
        await dbus_try(A.call(SPS, SPS_PATH, RC, COMMANDS[cmd]))
    elif cmd == "shuffle":
        await dbus_try(A.set_prop(ARC, "Shuffle", "s", "Off" if A.player.get("shuffle") == "On" else "On"))
    elif cmd == "loop":
        order = ["Off", "All", "One"]
        cur = A.player.get("loop")
        await dbus_try(A.set_prop(ARC, "LoopStatus", "s", order[(order.index(cur) + 1) % 3] if cur in order else "All"))
    elif cmd == "disconnect":
        await dbus_try(A.call(SPS, SPS_PATH, SPS, "DropSession"))
    else:
        raise web.HTTPNotFound()
    A.refresh_ev.set()
    return ok()


# ---- Instellingen ----
@routes.get("/api/settings")
async def get_settings(req):
    return ok({"schema": c.SCHEMA, **A.settings_view()})


LIVE = {"convolution_enabled": ("ConvolutionEnabled", "b"), "convolution_gain": ("ConvolutionGain", "d"),
        "convolution_max_length_in_seconds": ("ConvolutionMaximumLengthInSeconds", "d"),
        "loudness_enabled": ("LoudnessEnabled", "b"), "loudness_reference_volume_db": ("LoudnessThreshold", "d")}


@routes.patch("/api/settings")
async def patch_settings(req):
    d = await body(req)
    async with A.lock:
        new = dict(A.settings)
        for k, v in d.items():
            new[k] = c.validate(k, v)
        if new["volume_mode"] == "hardware" and not new["mixer_control"]:
            dev = c.resolve_device(new["output_device"], A.devs)
            new["mixer_control"] = next((m["id"] for m in await mixer(dev["card"]) if m.get("volume")), "") if dev else ""
        irs = c.ir_list()
        c.check(new, irs)
        changed = {k for k in new if new[k] != A.settings[k]}
        if not changed:
            return ok({"restarted": False, **A.settings_view()})
        c.save(new)
        A.settings = new
        restart = any(not c.BY_KEY[k].get("live") and not c.BY_KEY[k].get("scope") for k in changed)
        if not restart and any(c.BY_KEY[k].get("live") for k in changed):
            try:
                # Eerst bestanden en getallen, dan pas de schakelaars.
                if "ir_files" in changed:
                    await A.set_prop(SPS, "ConvolutionImpulseResponseFiles", "s", c.ir_setting(new))
                for k in sorted(changed & LIVE.keys(), key=lambda k: k.endswith("enabled")):
                    name, sig = LIVE[k]
                    await A.set_prop(SPS, name, sig, new[k])
            except Exception as e:
                log.info("live aanpassen lukte niet (%s), herstart", e)
                restart = True
        if restart:
            await helper("restart-airplay")
        if any(c.BY_KEY[k].get("scope") == "kiosk" for k in changed):
            A.write_kiosk()
            asyncio.get_running_loop().call_later(1, lambda: asyncio.ensure_future(quiet(helper("restart-kiosk"))))
        if "kiosk_brightness" in changed:
            A.brightness()
    A.push_settings()
    return ok({"restarted": restart, **A.settings_view()})


async def quiet(coro):
    try:
        await coro
    except Exception as e:
        log.warning("%s", e)


# ---- Audio ----
def parse_mixer(text):
    out = []
    for block in re.split(r"(?m)^(?=Simple mixer control )", text):
        m = re.match(r"Simple mixer control '(.*)',(\d+)", block)
        if not m:
            continue
        caps = (re.search(r"Capabilities: (.*)", block) or ["", ""])[1].split()
        ctl = {"id": f"{m[1]},{m[2]}", "name": m[1]}
        lim = re.search(r"Limits: .*?(-?\d+) - (-?\d+)", block)
        play = [x for x in caps if x in ("volume", "pvolume", "pvolume-joined", "volume-joined")]
        if play and lim:
            vals = re.findall(r"(?m)^  [^:\n]+:.*? (-?\d+) \[(\d+)%\](?: \[(-?[\d.]+)dB\])?", block)
            ctl["volume"] = {"percent": int(vals[0][1]) if vals else 0, "db": vals[0][2] if vals and vals[0][2] else None}
        if any(x.startswith(("pswitch", "switch")) for x in caps):
            ctl["switch"] = "[on]" in block
        if "enum" in caps:
            ctl["enum"] = re.findall(r"'([^']*)'", (re.search(r"Items: (.*)", block) or ["", ""])[1])
            ctl["value"] = (re.search(r"Item0: '(.*)'", block) or ["", ""])[1]
        if len(ctl) > 2:
            out.append(ctl)
    # 'Digital' (PCM51xx) en regelaars met dB-schaal zijn de beste keuze voor volume.
    return sorted(out, key=lambda x: (not x.get("volume"), x["name"] not in ("Digital", "Master", "PCM"),
                                      not (x.get("volume") or {}).get("db")))


async def mixer(card):
    rc, out, _ = await sh("amixer", "-c", card, "scontents")
    return parse_mixer(out) if rc == 0 else []


def card_param(d):
    if d.get("card") not in {x["card"] for x in A.devs}:
        raise c.Invalid("Onbekende geluidskaart")
    return d["card"]


@routes.get("/api/audio")
async def audio(req):
    A.devs = c.devices()
    cur = c.resolve_device(A.settings["output_device"], A.devs)
    boot = c._read(c.BOOT_TXT)
    dt = "/proc/device-tree"
    return ok({"devices": A.devs, "active": cur, "mixer": await mixer(cur["card"]) if cur else [],
               "hats": c.hats(), "boot": c.boot_state(boot + "\n"), "reboot_needed": boot != A.boot_at_start,
               "eeprom": {"vendor": c._read(f"{dt}/hat/vendor"), "product": c._read(f"{dt}/hat/product")},
               "model": c._read(f"{dt}/model")})


@routes.post("/api/audio/hat")
async def set_hat(req):
    d = await body(req)
    hat, params, onboard = d.get("hat"), d.get("params", []), d.get("onboard", True)
    if not isinstance(params, list) or not all(isinstance(p, str) for p in params):
        raise c.Invalid("Ongeldige HAT-opties")
    c.boot_text(hat, params, onboard)
    await helper("boot-config", hat=hat, params=params, onboard=bool(onboard))
    return ok({"reboot_needed": c._read(c.BOOT_TXT) != A.boot_at_start})


@routes.post("/api/audio/mixer")
async def set_mixer(req):
    d = await body(req)
    card = card_param(d)
    ctl = next((m for m in await mixer(card) if m["id"] == d.get("id")), None)
    if not ctl:
        raise c.Invalid("Onbekende regelaar")
    v = d.get("value")
    if d.get("part") == "volume" and "volume" in ctl and type(v) is int and 0 <= v <= 100:
        arg = f"{v}%"
    elif d.get("part") == "switch" and "switch" in ctl and isinstance(v, bool):
        arg = "on" if v else "off"
    elif d.get("part") == "enum" and v in ctl.get("enum", []):
        arg = v
    else:
        raise c.Invalid("Ongeldige waarde")
    name, idx = ctl["id"].rsplit(",", 1)
    rc, _, err = await sh("amixer", "-q", "-c", card, "sset", f"'{name}',{idx}", "--", arg)
    if rc:
        raise c.Invalid(err.strip() or "Instellen mislukt")
    global store_task
    if store_task:
        store_task.cancel()
    store_task = asyncio.get_running_loop().call_later(5, lambda: asyncio.ensure_future(quiet(helper("alsa-store"))))
    return ok({"mixer": await mixer(card)})


store_task = None


@routes.post("/api/audio/test")
async def test_tone(req):
    side = (await body(req)).get("side")
    if side not in ("left", "right"):
        raise c.Invalid("Ongeldig kanaal")
    dev = c.resolve_device(A.settings["output_device"], c.devices())
    if not dev:
        raise c.Invalid("Geen audio-uitgang gevonden")
    if A.player.get("status") == "Playing" or dev["busy"]:
        raise c.Invalid("De uitgang is in gebruik. Stop eerst de muziek.")
    path = f"{c.RUN}/test-{side}.wav"
    if not os.path.exists(path):
        make_tone(path, side)
    rc, _, err = await sh("aplay", "-q", "-D", dev["id"].replace("hw:", "plughw:", 1), path, timeout=10)
    if rc:
        raise c.Invalid("Afspelen mislukt: " + (err.strip().splitlines() or ["onbekende fout"])[-1])
    return ok()


def make_tone(path, side):
    import array, math, wave
    n, rate = 48000, 48000
    a = array.array("h")
    for i in range(n):
        env = min(1, i / 2400, (n - i) / 2400)
        s = int(3200 * env * math.sin(2 * math.pi * 440 * i / rate))  # circa -20 dBFS
        a.extend((s, 0) if side == "left" else (0, s))
    with wave.open(path, "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(rate), w.writeframes(a.tobytes())


@routes.get("/api/ir")
async def get_ir(req):
    return ok(c.ir_list())


@routes.post("/api/ir")
async def add_ir(req):
    part = await (await req.multipart()).next()
    if not part or part.name != "file" or not part.filename:
        raise c.Invalid("Geen bestand ontvangen")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(part.filename)).lstrip("._-")
    path = c.ir_path(stem)
    if os.path.exists(path):
        raise c.Invalid("Er bestaat al een impulsrespons met deze naam")
    tmp = f"{c.RUN}/upload-{os.urandom(4).hex()}"
    size = 0
    try:
        with open(tmp, "wb") as f:
            while chunk := await part.read_chunk(65536):
                size += len(chunk)
                if size > 32 << 20:
                    raise c.Invalid("Bestand is te groot (maximaal 32 MB)")
                f.write(chunk)
        if not c.sound_info(tmp):
            raise c.Invalid("Dit is geen leesbaar audiobestand (gebruik WAV, FLAC of AIFF)")
        os.makedirs(c.IR_DIR, exist_ok=True)
        with open(tmp, "rb") as src, open(path, "wb") as dst:
            dst.write(src.read())
        os.chmod(path, 0o644)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return ok(c.ir_list())


@routes.delete("/api/ir/{name}")
async def del_ir(req):
    name = req.match_info["name"]
    if name in A.settings["ir_files"]:
        raise c.Invalid("Deze impulsrespons is nog in gebruik")
    try:
        os.unlink(c.ir_path(name))
    except FileNotFoundError:
        pass
    return ok(c.ir_list())


# ---- Systeem ----
@routes.get("/api/system")
async def system(req):
    mem = dict(re.findall(r"(\w+):\s+(\d+)", c._read("/proc/meminfo")))
    st = os.statvfs("/")
    disk = next((d for d in ("mmcblk0", "nvme0n1", "sda", "vda") if os.path.exists(f"/sys/block/{d}/stat")), None)
    up = float(c._read("/proc/uptime").split()[0])
    written = int(c._read(f"/sys/block/{disk}/stat").split()[6]) * 512 if disk else None
    _, ip, _ = await sh("ip", "-j", "-4", "addr", "show", "scope", "global")
    outs = [o for o in sorted(os.listdir("/sys/class/drm")) if re.match(r"card\d+-", o)
            and c._read(f"/sys/class/drm/{o}/status") == "connected"] if os.path.isdir("/sys/class/drm") else []
    return ok({
        "model": c._read("/proc/device-tree/model") or "Onbekend", "hostname": socket.gethostname(), "uptime": up,
        "temp": int(c._read("/sys/class/thermal/thermal_zone0/temp") or 0) / 1000 or None,
        "load": os.getloadavg()[0], "mem_total": int(mem["MemTotal"]) * 1024, "mem_free": int(mem["MemAvailable"]) * 1024,
        "disk_total": st.f_blocks * st.f_frsize, "disk_free": st.f_bavail * st.f_frsize, "written": written,
        "ips": [{"if": i["ifname"], "ip": a["local"]} for i in json.loads(ip or "[]") for a in i["addr_info"]],
        "airplay": A.player.get("version", ""), "running": A.player.get("running"),
        "image": c._read("/etc/airsleeve-release"),
        "displays": [re.sub(r"^card\d+-", "", o) for o in outs], "backlight": bool(A.backlights())})


@routes.post("/api/system/{action}")
async def system_action(req):
    a = req.match_info["action"]
    if a in ("reboot", "poweroff"):
        asyncio.get_running_loop().call_later(1, lambda: asyncio.ensure_future(quiet(helper(a))))
    elif a in ("restart-airplay", "restart-kiosk"):
        await helper(a)
    elif a == "hostname":
        await helper("hostname", name=str((await body(req)).get("name", "")))
        await helper("restart-airplay")
    else:
        raise web.HTTPNotFound()
    return ok()


@routes.get("/api/logs")
async def logs(req):
    unit = {"airplay": "shairport-sync", "gui": "airsleeve", "kiosk": "airsleeve-kiosk"}.get(req.query.get("unit"))
    args = ["-u", unit] if unit else []
    _, out, _ = await sh("journalctl", "-b", "-n", "200", "--no-pager", "-o", "short", *args)
    return web.Response(text=out)


def nm_split(line):
    return [x.replace("\\:", ":").replace("\\\\", "\\") for x in re.split(r"(?<!\\):", line)]


@routes.get("/api/wifi")
async def wifi(req):
    if req.query.get("scan"):
        await quiet(helper("wifi-scan"))
        await asyncio.sleep(3)
    _, dev, _ = await sh("nmcli", "-t", "-f", "TYPE,STATE", "device")
    present = any(l.startswith("wifi:") for l in dev.splitlines())
    nets, saved = {}, []
    if present:
        _, out, _ = await sh("nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "no")
        for l in out.splitlines():
            f = nm_split(l)
            if len(f) == 4 and f[1] and (f[1] not in nets or f[0] == "*" or int(f[2]) > nets[f[1]]["signal"]):
                nets[f[1]] = {"ssid": f[1], "active": f[0] == "*" or nets.get(f[1], {}).get("active", False),
                              "signal": int(f[2]), "secure": bool(f[3] and f[3] != "--")}
        _, out, _ = await sh("nmcli", "-t", "-f", "UUID,TYPE,NAME", "connection", "show")
        saved = [{"uuid": f[0], "name": f[2]} for f in map(nm_split, out.splitlines()) if len(f) == 3 and "wireless" in f[1]]
    return ok({"present": present, "networks": sorted(nets.values(), key=lambda n: (-n["active"], -n["signal"])), "saved": saved})


@routes.post("/api/wifi/connect")
async def wifi_connect(req):
    d = await body(req)
    await helper("wifi-connect", ssid=d.get("ssid", ""), password=d.get("password", ""), country=d.get("country", "NL"))
    return ok()


@routes.post("/api/wifi/forget")
async def wifi_forget(req):
    await helper("wifi-forget", uuid=(await body(req)).get("uuid", ""))
    return ok()


@routes.post("/api/display/{state}")
async def display(req):
    A.blank(req.match_info["state"] == "off")
    return ok()


async def start(app):
    global A
    A = App()
    A.write_kiosk()
    A.brightness()
    app["tasks"] = [asyncio.create_task(t) for t in (A.dbus_loop(), A.refresh_loop(), A.device_loop())]


async def stop(app):
    A.blank(False)
    for q in list(A.clients):
        q.put_nowait(None)
    for t in app["tasks"]:
        t.cancel()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    app = web.Application(middlewares=[guard], client_max_size=34 << 20)
    app.add_routes(routes)
    app.router.add_static("/static/", f"{c.LIB}/web")
    app.on_startup.append(start)
    app.on_shutdown.append(stop)
    web.run_app(app, port=int(os.environ.get("PORT", "80")), access_log=None, shutdown_timeout=3)
