#!/usr/bin/python3
"""Web GUI and API of AirSleeve. Talks to shairport-sync over D-Bus."""
import asyncio, base64, fcntl, hashlib, ipaddress, json, logging, os, re, socket, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backup, common as c
from aiohttp import ClientError, ClientSession, ClientTimeout, UnixConnector, web
from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus

log = logging.getLogger("airsleeve")
SPS, SPS_PATH = "org.gnome.ShairportSync", "/org/gnome/ShairportSync"
MPRIS, MPRIS_PATH = "org.mpris.MediaPlayer2.ShairportSync", "/org/mpris/MediaPlayer2"
RC, ARC, PLAYER = SPS + ".RemoteControl", SPS + ".AdvancedRemoteControl", "org.mpris.MediaPlayer2.Player"
PROPS = "org.freedesktop.DBus.Properties"
COMMANDS = {"play": "Play", "pause": "Pause", "playpause": "PlayPause", "next": "Next", "previous": "Previous", "stop": "Stop"}
ART_DIR = "/run/shairport-sync/art/"
UPDATE = "/run/airsleeve-update"
MEDIA = "/run/airsleeve-media/socket"
NAS = "/etc/airsleeve/nas.json"
PIPE = "/run/shairport-sync/metadata"


async def sh(*args, stdin=None, timeout=60):
    p = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.PIPE, env={**os.environ, "LC_ALL": "C.UTF-8"})
    try:
        out, err = await asyncio.wait_for(p.communicate((stdin or "").encode()), timeout)
    except asyncio.TimeoutError:
        p.kill()
        raise c.Invalid("The command took too long")
    return p.returncode, out.decode(errors="replace"), err.decode(errors="replace")


async def helper(verb, **data):
    rc, _, err = await sh("sudo", "-n", f"{c.LIB}/helper", verb, stdin=json.dumps(data), timeout=90)
    if rc:
        raise c.Invalid(err.strip() or "The command failed")


def plain(v):
    if isinstance(v, Variant):
        return plain(v.value)
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


OFF = {"running": False}


class App:
    def __init__(self):
        self.began = time.monotonic()
        self.screen_ready = False       # the GUI shows on the local screen
        self.settings = c.load()
        self.bus = None
        self.player = {"running": None}
        self.art = None          # (hash, mime, bytes)
        self.art_src = None
        self.clients = set()
        self.refresh_ev = asyncio.Event()
        self.lock = asyncio.Lock()
        self.devs = c.devices()
        self.active_device = None
        self.blanked = False
        self.boot_at_start = self._boot_snapshot()
        self.live_failed = None  # time of the last start, if a live change did not come through
        self.last_pending = None
        self.media = {"state": "Stopped"}   # radio and files, see media.py
        self.bitrate = 0
        self.media_art, self.local, self.http = None, False, None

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
                await asyncio.sleep(0.12)  # signals arrive in bursts
            except asyncio.TimeoutError:
                pass
            self.refresh_ev.clear()
            try:
                new = await self.read_player()
            except Exception as e:
                log.debug("player not reachable: %s", e)
                new = dict(OFF)
            if not new["running"] and time.monotonic() - self.began < 20:
                new = {"running": None}      # still starting
                asyncio.get_running_loop().call_later(3, self.refresh_ev.set)
            if new != self.player:
                if new.get("status") == "Playing" and self.player.get("status") != "Playing":
                    self.blank(False)
                self.player = new
                self.push("player", new)

    # -- Radio and files --
    async def ask_media(self, method, path, timeout=60, **kw):
        try:
            async with self.http.request(method, "http://media" + path, timeout=ClientTimeout(total=timeout), **kw) as r:
                d = await r.read() if r.content_type.startswith("image/") else await r.json() if r.content_type == "application/json" else None
                if r.status == 404:
                    raise web.HTTPNotFound()
                if r.status != 200:
                    raise c.Invalid(d["error"] if isinstance(d, dict) else "The command failed")
                return d
        except c.Invalid:
            raise
        except (ClientError, OSError, asyncio.TimeoutError, ValueError):
            raise c.Invalid("Radio and files are not available right now")

    async def media_loop(self):
        """Follows the media service; it answers as soon as something changes."""
        self.http = ClientSession(connector=UnixConnector(MEDIA))
        v = ""
        while True:
            try:
                m = await self.ask_media("GET", f"/wait?v={v}")
                if m["art"] != (self.media_art and self.media_art[0]):
                    data = await self.ask_media("GET", "/art") if m["art"] else None
                    self.media_art = data and (m["art"], "image/png" if data[:4] == b"\x89PNG" else "image/jpeg", data)
            except c.Invalid:
                m = {"state": "Stopped", "version": ""}
                await asyncio.sleep(2)
            v, old, self.media = m["version"], self.media, m
            if any(m.get(k) != old.get(k) for k in ("sources", "stations", "albums")):
                self.push("music", {})
            if m != old:
                self.refresh_ev.set()

    async def metadata_loop(self):
        """shairport-sync only reports the measured bitrate through its metadata pipe."""
        loop = asyncio.get_running_loop()
        while True:
            try:
                fd = os.open(PIPE, os.O_RDONLY | os.O_NONBLOCK)
                reader = asyncio.StreamReader()
                transport, _ = await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(fd, "rb", 0))
                buf = b""
                try:
                    while d := await reader.read(1 << 16):
                        buf += d
                        found = list(re.finditer(rb"<code>61627274</code>.*?base64\">\s*([A-Za-z0-9+/=]+)<", buf, re.S))     # 'abrt'
                        if found:
                            size, samples, rate = map(int, base64.b64decode(found[-1][1]).split(b"/"))
                            self.bitrate = size * 8 * rate / samples if samples else 0
                            self.refresh_ev.set()
                            buf = buf[found[-1].end():]
                        buf = buf[-400:]
                finally:
                    transport.close()
            except (OSError, ValueError) as e:
                log.debug("metadata: %s", e)
            self.bitrate = 0
            await asyncio.sleep(3)

    def airplay_quality(self, fmt):
        """'ALAC/44100/S16_LE/2' becomes 'ALAC · 44.1 kHz · Lossless'."""
        codec, _, rest = (fmt or "").partition("/")
        rate = rest.split("/")[0]
        if not rate.isdigit():
            return ""
        kind = "Lossless" if codec in ("ALAC", "PCM") else f"{round(self.bitrate / 1000)} kbps" if self.bitrate else ""
        return " · ".join(x for x in (codec, f"{int(rate) / 1000:g} kHz", kind) if x)

    def media_view(self, base):
        """Radio and files know their own titles; shairport-sync only sees a stream from this device."""
        m = self.media
        pos = m["position"] + (time.time() - m["at"] if m["state"] == "Playing" and m["length"] else 0)
        if m["volume"] is not None:
            base = {**base, "volume": 0 if m["volume"] < -30 else round((m["volume"] + 30) / 30 * 100), "muted": m["volume"] < -30}
        return {**base, "active": True, "status": m["state"], **{k: m[k] for k in ("title", "artist", "album", "length", "shuffle", "loop", "quality", "kind", "path")},
                "genre": "", "position": pos, "at": time.time(), "art": m["art"], "client": "", "stream": "Local", "source_format": ""}

    async def read_player(self):
        p = await self.read_airplay()
        # While radio or a file is paused, a phone may be playing.
        self.local = self.media["state"] == "Playing" or self.media["state"] == "Paused" and not (p.get("active"))
        return {**(self.media_view(p) if self.local else p), "error": self.media.get("error")}

    async def read_airplay(self):
        if not self.bus:
            return dict(OFF)
        base = await self.get_all(SPS, SPS_PATH, SPS)
        rc = await self.get_all(SPS, SPS_PATH, RC)
        arc = await self.get_all(SPS, SPS_PATH, ARC)
        mp = await self.get_all(MPRIS, MPRIS_PATH, PLAYER)
        meta = {**mp.get("Metadata", {}), **rc.get("Metadata", {})}
        active = bool(base.get("Active"))
        status = rc.get("PlayerState") if rc.get("PlayerState") in ("Playing", "Paused") else mp.get("PlaybackStatus", "Stopped")
        # Our own radio and files arrive from this device; see media_view for those.
        ours = str(rc.get("Client", "")).endswith("127.0.0.1")
        active = active and not ours
        has = not ours and (active or status in ("Playing", "Paused"))
        self.load_art(meta.get("mpris:artUrl") if has else None)
        vol = rc.get("AirplayVolume", -144.0)
        first = lambda k: ", ".join(x for x in meta.get(k, []) if x)
        length = meta.get("mpris:length", 0) / 1e6
        if not length:  # classic AirPlay sometimes only gives start/now/end in 44.1 kHz frames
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
            "quality": self.airplay_quality(base.get("SourceFormat")) if has else "",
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

    # -- Events to browsers --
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
        # The GUI is open: the AirPlay password can be set, but is never sent back.
        return {"values": {**self.settings, "password": ""}, "password_set": bool(self.settings["password"]), "warnings": warn,
                "pending": self.pending(), "version": c._read("/etc/airsleeve-release")}

    def applied_at(self):
        try:
            return os.stat(f"{c.RUN}/applied").st_mtime_ns
        except OSError:
            return None

    def applied(self):
        """What shairport-sync was last started with, see genconf."""
        try:
            return json.loads(c._read(f"{c.RUN}/applied"))
        except ValueError:
            return None

    def pending(self):
        """What still has to restart before all saved changes are in use. Nothing restarts without asking."""
        applied = self.applied()
        wanted = c.resolve_device(self.settings["output_device"], self.devs)
        try:
            kiosk = json.loads(c._read(f"{c.RUN}/kiosk.json"))
        except ValueError:
            kiosk = None
        return {
            "reboot": c.boot_state(c._read(c.BOOT_TXT) + "\n") != c.boot_state(self.boot_at_start + "\n")
                      or os.path.exists(f"{UPDATE}/reboot"),
            "airplay": bool(applied) and (applied["state"] != c.restart_state(self.settings) or self.live_failed == self.applied_at()
                                         or bool(wanted) and wanted["id"] != applied["device"])
                       or os.path.exists("/var/lib/airsleeve-update/staged/version"),
            "screen": kiosk is not None and kiosk != c.kiosk_state(self.settings)}

    # -- Audio --
    async def device_loop(self):
        """Follows plugging and unplugging; only reads procfs, so no SD card traffic."""
        while True:
            await asyncio.sleep(4)
            pending = self.pending()
            if pending != self.last_pending:
                self.last_pending = pending
                self.push_settings()
            devs = c.devices()
            ids = lambda l: [d["id"] for d in l]
            if ids(devs) == ids(self.devs):
                self.devs = devs
                continue
            used = (self.applied() or {}).get("device")
            after = c.resolve_device(self.settings["output_device"], devs)
            self.devs = devs
            self.push("devices", {})
            # Music that is still playing on another device is left alone; the GUI then asks for the restart.
            playing = self.player.get("status") == "Playing" and used in ids(devs)
            if (after or {}).get("id") != used and not playing:
                log.info("output changed to %s", after and after["id"])
                try:
                    await helper("restart-airplay")
                except c.Invalid as e:
                    log.warning("%s", e)

    def _boot_snapshot(self):
        """Remembers the boot configuration this session started with."""
        p = f"{c.RUN}/boot-config"
        if not os.path.exists(p):
            c.write_atomic(p, c._read(c.BOOT_TXT))
        return c._read(p)

    # -- Screen --
    def write_kiosk(self):
        c.write_atomic(f"{c.RUN}/kiosk.json", json.dumps(c.kiosk_state(self.settings)))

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
        raise c.Invalid("Invalid request")
    if not isinstance(d, dict):
        raise c.Invalid("Invalid request")
    return d


@web.middleware
async def guard(req, handler):
    """The GUI is open to the whole network, but not to arbitrary websites in the browser
    of someone in the house: check Host (DNS rebinding) and Origin (CSRF)."""
    host = req.host.rsplit(":", 1)[0].strip("[]").lower() if not req.host.endswith("]") else req.host.strip("[]")
    own = socket.gethostname().lower()
    try:
        ipaddress.ip_address(host.split("%")[0])
        good = True
    except ValueError:
        good = host == "localhost" or host.split(".")[0] == own or host.endswith(".local")
    if not good:
        return web.Response(status=403, text="Unknown hostname")
    if req.method not in ("GET", "HEAD"):
        origin = req.headers.get("Origin")
        if (origin and origin.split("://")[-1] != req.host) or req.headers.get("X-Requested-With") != "airsleeve":
            return web.Response(status=403, text="Request from another website refused")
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


@routes.get("/api/screen")
async def screen_ready(req):
    return ok({"ready": A.screen_ready})


@routes.post("/api/screen")
async def set_screen_ready(req):
    A.screen_ready = bool((await body(req)).get("ready"))
    return ok({"ready": A.screen_ready})


@routes.get("/{name:favicon.ico|apple-touch-icon.png|apple-touch-icon-precomposed.png}")
async def bookmark_icon(req):
    """Browsers look for these at fixed places, also without reading the page."""
    return web.FileResponse(f"{c.LIB}/web/" + req.match_info["name"].replace("-precomposed", ""))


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
    art = A.media_art if A.local else A.art
    if not art:
        raise web.HTTPNotFound()
    h, mime, data = art
    return web.Response(body=data, content_type=mime, headers={
        "Cache-Control": "private, max-age=3600" if req.query.get("v") == h else "no-store"})


@routes.post("/api/player/volume")
async def volume(req):
    try:
        p = float((await body(req)).get("value"))
    except (TypeError, ValueError):
        raise c.Invalid("Invalid volume")
    if not 0 <= p <= 100:
        raise c.Invalid("Invalid volume")
    db = -144.0 if p == 0 else -30.0 + p * 0.3
    if A.local:     # shairport-sync would ask the sender to do it, and that is us
        await A.ask_media("POST", "/volume", json={"db": db})
    else:
        await dbus_try(A.call(SPS, SPS_PATH, RC, "SetAirplayVolume", "d", [db]))
    A.refresh_ev.set()
    return ok()


async def dbus_try(coro):
    if not A.bus:
        coro.close()
        raise c.Invalid("AirPlay is not running")
    try:
        return await coro
    except (RuntimeError, asyncio.TimeoutError) as e:
        log.info("control: %s", e)
        raise c.Invalid("The playing device does not respond to this command")


@routes.post("/api/player/{cmd}")
async def command(req):
    cmd = req.match_info["cmd"]
    if A.local and (cmd in COMMANDS or cmd in ("shuffle", "loop")):
        await A.ask_media("POST", f"/command/{cmd}")
    elif cmd in COMMANDS:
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


# ---- Radio and files; the media service checks the input ----
@routes.post("/api/music/play")
async def music_play(req):
    return ok(await A.ask_media("POST", "/play", json=await body(req)))


@routes.get("/api/music/stations")
async def music_stations(req):
    return ok(await A.ask_media("GET", "/stations"))


@routes.post("/api/music/stations")
async def music_add(req):
    return ok(await A.ask_media("POST", "/stations", json=await body(req)))


@routes.post("/api/music/stations/{action:remove|rename|order}")
async def music_edit(req):
    return ok(await A.ask_media("POST", "/stations/" + req.match_info["action"], json=await body(req)))


@routes.post("/api/music/stations/logo")
async def music_set_logo(req):
    return ok(await A.ask_media("POST", "/stations/logo", params={k: req.query[k] for k in ("url", "from") if k in req.query}, data=await upload(req)))


@routes.post("/api/music/cover")
async def music_set_cover(req):
    return ok(await A.ask_media("POST", "/cover", params={"path": req.query["path"]}, data=await upload(req)))


async def upload(req):
    """The picture in a form, or nothing."""
    data = b""
    if req.content_type == "multipart/form-data":
        part = await (await req.multipart()).next()
        while part and len(data) <= 10 << 20 and (more := await part.read_chunk(1 << 16)):
            data += more
        if len(data) > 10 << 20:
            raise c.Invalid("The picture is too large (10 MB at most)")
    return data


@routes.get("/api/music/{what:options|album|albums}")
async def music_get(req):
    return ok(await A.ask_media("GET", "/" + req.match_info["what"], params=dict(req.query)))


@routes.post("/api/music/albums/scan")
async def music_scan(req):
    return ok(await A.ask_media("POST", "/albums/scan"))


@routes.post("/api/music/options")
async def music_options(req):
    return ok(await A.ask_media("POST", "/options", json=await body(req)))


@routes.get("/api/music/{what:cover|logo}")
async def music_picture(req):
    if req.match_info["what"] == "cover" and "id" in req.query:     # of an album; does not have to wait for anything
        p = f"{c.STATE}/library/covers/{re.sub(r'[^0-9a-f]', '', req.query['id'])}.jpg"
        if not os.path.exists(p):
            raise web.HTTPNotFound()
        return web.FileResponse(p, headers={"Cache-Control": "max-age=31536000, immutable"})
    logo = req.match_info["what"] == "logo"
    data = await A.ask_media("GET", "/stations/logo/" + re.sub(r"[^0-9a-f]", "", req.query.get("id", "")) if logo else "/cover", params={} if logo else dict(req.query))
    return web.Response(body=data, content_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@routes.get("/api/music/search")
async def music_search(req):
    return ok(await A.ask_media("GET", "/search", params={"q": req.query.get("q", "")}))


@routes.get("/api/music/browse")
async def music_browse(req):
    path, problem = req.query.get("path", ""), None
    try:
        nas = json.loads(c._read(NAS))
    except ValueError:
        nas = None
    if nas and (not path or path.split("/")[0] == "nas"):
        try:
            await helper("nas-mount")
        except c.Invalid as e:
            problem = str(e)
            if path:
                raise
    return ok({**await A.ask_media("GET", "/browse", params={"path": path}), "problem": problem, "nas": nas and f"{nas['server']}/{nas['share']}"})


@routes.get("/api/share")
async def share(req):
    try:
        return ok(json.loads(c._read(NAS)))     # without the password, which only root can read
    except ValueError:
        return ok({"server": "", "share": "", "user": ""})


@routes.post("/api/share/{action}")
async def set_share(req):
    if req.match_info["action"] == "save":
        d = await body(req)
        await helper("nas-save", **{k: str(d.get(k) or "") for k in ("server", "share", "user", "password")})
    elif req.match_info["action"] == "forget":
        await helper("nas-forget")
    else:
        raise web.HTTPNotFound()
    A.push("music", {})
    return ok()


# ---- Settings ----
@routes.get("/api/settings")
async def get_settings(req):
    return ok({"schema": c.SCHEMA, **A.settings_view()})


LIVE = {"convolution_enabled": ("ConvolutionEnabled", "b"), "convolution_gain": ("ConvolutionGain", "d"),
        "loudness_enabled": ("LoudnessEnabled", "b"), "loudness_reference_volume_db": ("LoudnessThreshold", "d")}


@routes.patch("/api/settings")
async def patch_settings(req):
    return ok(await change(await body(req)))


async def change(d):
    async with A.lock:
        new = dict(A.settings)
        for k, v in d.items():
            new[k] = c.validate(k, v)
        if new["volume_mode"] == "hardware" and not new["mixer_control"]:
            dev = c.resolve_device(new["output_device"], A.devs)
            new["mixer_control"] = next((m["id"] for m in await mixer(dev["card"]) if m.get("volume")), "") if dev else ""
        irs = c.ir_list()
        c.check(new, irs)
        was, now = c.tuned(A.settings, irs), c.tuned(new, irs)
        changed = {k for k in new if new[k] != A.settings[k]}
        if not changed:
            return {"needs": [], **A.settings_view()}
        c.save(new)
        A.settings = new
        restart = any(not c.BY_KEY[k].get("live") and not c.BY_KEY[k].get("scope") for k in changed)
        if not restart and any(c.BY_KEY[k].get("live") for k in changed):
            try:
                # Files and numbers first, then the switches.
                if "ir_files" in changed:
                    await A.set_prop(SPS, "ConvolutionImpulseResponseFiles", "s", c.ir_setting(new))
                if now["length"] != was["length"]:
                    await A.set_prop(SPS, "ConvolutionMaximumLengthInSeconds", "d", now["length"])
                for k in sorted(changed & LIVE.keys(), key=lambda k: k.endswith("enabled")):
                    name, sig = LIVE[k]
                    await A.set_prop(SPS, name, sig, new[k])
            except Exception as e:
                log.info("live change failed: %s", e)
                A.live_failed = A.applied_at()
                restart = True
        restart = restart or now["total"] != was["total"]       # shairport-sync only reads the offset when it starts
        screen = any(c.BY_KEY[k].get("scope") == "kiosk" for k in changed)
        if "kiosk_brightness" in changed:
            A.brightness()
    A.push_settings()
    view = A.settings_view()
    return {"needs": needs(airplay=restart, screen=screen), **view}


def needs(**touched):
    """The restarts that the change just made asks for."""
    pending = A.pending()
    return [k for k in touched if touched[k] and pending[k]]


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
    # 'Digital' (PCM51xx) and controls with a dB scale are the best choice for volume.
    return sorted(out, key=lambda x: (not x.get("volume"), x["name"] not in ("Digital", "Master", "PCM"),
                                      not (x.get("volume") or {}).get("db")))


async def mixer(card):
    rc, out, _ = await sh("amixer", "-c", card, "scontents")
    return parse_mixer(out) if rc == 0 else []


def card_param(d):
    if d.get("card") not in {x["card"] for x in A.devs}:
        raise c.Invalid("Unknown sound card")
    return d["card"]


@routes.get("/api/audio")
async def audio(req):
    A.devs = c.devices()
    cur = c.resolve_device(A.settings["output_device"], A.devs)
    boot = c._read(c.BOOT_TXT)
    dt = "/proc/device-tree"
    return ok({"devices": A.devs, "active": cur, "mixer": await mixer(cur["card"]) if cur else [],
               "hats": c.hats(), "boot": c.boot_state(boot + "\n"),
               "eeprom": {"vendor": c._read(f"{dt}/hat/vendor"), "product": c._read(f"{dt}/hat/product")},
               "model": c._read(f"{dt}/model")})


@routes.post("/api/audio/hat")
async def set_hat(req):
    d = await body(req)
    hat, params, onboard = d.get("hat"), d.get("params", []), d.get("onboard", True)
    if not isinstance(params, list) or not all(isinstance(p, str) for p in params):
        raise c.Invalid("Invalid HAT options")
    c.boot_text(hat, params, onboard)
    await helper("boot-config", hat=hat, params=params, onboard=bool(onboard))
    A.push_settings()
    return ok({"needs": needs(reboot=True)})


@routes.post("/api/audio/mixer")
async def set_mixer(req):
    d = await body(req)
    card = card_param(d)
    ctl = next((m for m in await mixer(card) if m["id"] == d.get("id")), None)
    if not ctl:
        raise c.Invalid("Unknown control")
    v = d.get("value")
    if d.get("part") == "volume" and "volume" in ctl and type(v) is int and 0 <= v <= 100:
        arg = f"{v}%"
    elif d.get("part") == "switch" and "switch" in ctl and isinstance(v, bool):
        arg = "on" if v else "off"
    elif d.get("part") == "enum" and v in ctl.get("enum", []):
        arg = v
    else:
        raise c.Invalid("Invalid value")
    name, idx = ctl["id"].rsplit(",", 1)
    rc, _, err = await sh("amixer", "-q", "-c", card, "sset", f"'{name}',{idx}", "--", arg)
    if rc:
        raise c.Invalid(err.strip() or "Could not apply the setting")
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
        raise c.Invalid("Invalid channel")
    dev = c.resolve_device(A.settings["output_device"], c.devices())
    if not dev:
        raise c.Invalid("No audio output found")
    if A.player.get("status") == "Playing" or dev["busy"]:
        raise c.Invalid("The output is in use. Stop the music first.")
    path = f"{c.RUN}/test-{side}.wav"
    if not os.path.exists(path):
        make_tone(path, side)
    rc, _, err = await sh("aplay", "-q", "-D", dev["id"].replace("hw:", "plughw:", 1), path, timeout=10)
    if rc:
        raise c.Invalid("Playback failed: " + (err.strip().splitlines() or ["unknown error"])[-1])
    return ok()


def make_tone(path, side):
    import array, math, wave
    n, rate = 48000, 48000
    a = array.array("h")
    for i in range(n):
        env = min(1, i / 2400, (n - i) / 2400)
        s = int(3200 * env * math.sin(2 * math.pi * 440 * i / rate))  # about -20 dBFS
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
        raise c.Invalid("No file received")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(part.filename)).lstrip("._-")
    path = c.ir_path(stem)
    if os.path.exists(path):
        raise c.Invalid("An impulse response with this name already exists")
    tmp = f"{c.RUN}/upload-{os.urandom(4).hex()}"
    size = 0
    try:
        with open(tmp, "wb") as f:
            while chunk := await part.read_chunk(65536):
                size += len(chunk)
                if size > 32 << 20:
                    raise c.Invalid("File is too large (32 MB maximum)")
                f.write(chunk)
        if not c.sound_info(tmp):
            raise c.Invalid("This is not a readable audio file (use WAV, FLAC or AIFF)")
        os.makedirs(c.IR_DIR, exist_ok=True)
        with open(tmp, "rb") as src, open(path, "wb") as dst:
            dst.write(src.read())
        os.chmod(path, 0o644)
        await asyncio.to_thread(c.ir_list)      # measures it
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return ok(c.ir_list())


@routes.delete("/api/ir/{name}")
async def del_ir(req):
    name = req.match_info["name"]
    if name in A.settings["ir_files"]:
        raise c.Invalid("This impulse response is still in use")
    try:
        os.unlink(c.ir_path(name))
    except FileNotFoundError:
        pass
    if name in A.settings["ir_manual"]:
        await change({"ir_manual": {k: v for k, v in A.settings["ir_manual"].items() if k != name}})
    return ok(c.ir_list())


# ---- Backup ----
@routes.get("/api/backup")
async def get_backup(req):
    try:
        nas = json.loads(c._read(NAS))      # has no password
    except ValueError:
        nas = None
    tmp = f"/tmp/airsleeve-{os.urandom(4).hex()}.zip"
    try:
        await asyncio.to_thread(backup.write, tmp, {"hat": c.boot_state(c._read(c.BOOT_TXT) + "\n"), "share": nas})
        r = web.StreamResponse(headers={"Content-Type": "application/zip", "Content-Length": str(os.path.getsize(tmp)), "Cache-Control": "no-store",
                                        "Content-Disposition": f'attachment; filename="airsleeve-{socket.gethostname()}-{time.strftime("%Y-%m-%d")}.zip"'})
        await r.prepare(req)
        with open(tmp, "rb") as f:
            while d := f.read(1 << 18):
                await r.write(d)
        return r
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


@routes.post("/api/backup")
async def put_backup(req):
    part = await (await req.multipart()).next()
    if not part or not part.filename:
        raise c.Invalid("No file received")
    tmp, size = f"/tmp/airsleeve-{os.urandom(4).hex()}.zip", 0
    try:
        with open(tmp, "wb") as f:
            while chunk := await part.read_chunk(1 << 16):
                size += len(chunk)
                if size > 200 << 20:
                    raise c.Invalid("This backup is too large")
                f.write(chunk)
        about, files = await asyncio.to_thread(backup.read, tmp)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    await A.ask_media("GET", "/options")        # not reachable: stop before anything has changed
    notes, new = [], backup.settings(about, A.settings)
    filters = [f for (d, f), data in files.items() if d == "ir" and await asyncio.to_thread(backup.put, d, f, data)]
    known = {i["name"] for i in await asyncio.to_thread(c.ir_list)}
    for f in set(filters) - known:      # not sound
        os.unlink(c.ir_path(f))
    new["ir_files"] = [n for n in new["ir_files"] if n in known]
    if not new["ir_files"]:
        new["convolution_enabled"] = False
    done = await change(new)
    if set(filters) & set(new["ir_files"]):     # a file with the same name but other contents
        await quiet(A.set_prop(SPS, "ConvolutionImpulseResponseFiles", "s", c.ir_setting(new)))
    for (d, f), data in files.items():
        if d != "ir":
            await asyncio.to_thread(backup.put, d, f, data)
    await A.ask_media("POST", "/restore", json={"stations": about["stations"], "options": about["options"]})
    ask = list(done["needs"])
    hat = about.get("hat")
    if isinstance(hat, dict) and hat != c.boot_state(c._read(c.BOOT_TXT) + "\n"):
        try:
            c.boot_text(hat["hat"], hat["params"], hat["onboard"])
            await helper("boot-config", hat=hat["hat"], params=hat["params"], onboard=bool(hat["onboard"]))
            ask += needs(reboot=True)
        except (c.Invalid, KeyError, TypeError):
            notes.append("The HAT could not be set. Choose it under Settings > Output.")
    share = about.get("share")
    try:
        now = json.loads(c._read(NAS))
    except ValueError:
        now = None
    if isinstance(share, dict) and share != now:
        where = f"{share.get('server')}/{share.get('share')}"
        if share.get("user") or now:
            notes.append(f"Network share {where}: connect it again under Settings > Radio and files{', with its password' if share.get('user') else ''}.")
        else:
            try:
                await helper("nas-save", **{k: str(share.get(k) or "") for k in ("server", "share", "user")}, password="")
            except c.Invalid as e:
                notes.append(f"Network share {where}: {e}")
    if not A.settings["password"]:
        notes.append("If you used an AirPlay password, set it again under Settings > AirPlay.")
    A.push_settings()
    return ok({"needs": ask, "notes": notes})


# ---- System ----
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
        "model": c._read("/proc/device-tree/model") or "Unknown", "hostname": socket.gethostname(), "uptime": up,
        "temp": int(c._read("/sys/class/thermal/thermal_zone0/temp") or 0) / 1000 or None,
        "load": os.getloadavg()[0], "mem_total": int(mem["MemTotal"]) * 1024, "mem_free": int(mem["MemAvailable"]) * 1024,
        "disk_total": st.f_blocks * st.f_frsize, "disk_free": st.f_bavail * st.f_frsize, "written": written,
        "ips": [{"if": i["ifname"], "ip": a["local"]} for i in json.loads(ip or "[]") for a in i["addr_info"]],
        "airplay": A.player.get("version", ""), "running": A.player.get("running"),
        "image": c._read("/etc/airsleeve-release"),
        "displays": [re.sub(r"^card\d+-", "", o) for o in outs], "backlight": bool(A.backlights())})


def update_busy():
    """The update script holds this lock for as long as it runs."""
    try:
        with open(f"{UPDATE}/lock") as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


@routes.get("/api/update")
async def get_update(req):
    busy = update_busy()
    try:
        st = json.loads(c._read(f"{UPDATE}/status.json"))
    except ValueError:
        st = {"state": "idle", "steps": []}
    if st["state"] in ("checking", "running") and not busy:
        st["state"] = "failed"
        for s in st["steps"]:
            if s["state"] == "running":
                s.update(state="failed", text="This step was interrupted.")
    if not st.get("log"):       # the last update stays readable, also after a check or a restart
        try:
            st.update(json.loads(c._read("/var/lib/airsleeve-update/last.json")))
        except ValueError:
            pass
    return ok({**st, "needs": [k for k, v in A.pending().items() if v]})


@routes.post("/api/update/{action}")
async def start_update(req):
    a = req.match_info["action"]
    if a not in ("check", "install"):
        raise web.HTTPNotFound()
    if update_busy():
        raise c.Invalid("An update is already running")
    await helper(f"update-{a}")
    for _ in range(25):  # until the script has started, so that the next status is the new one
        if update_busy():
            break
        await asyncio.sleep(0.2)
    return ok()


@routes.post("/api/system/{action}")
async def system_action(req):
    a = req.match_info["action"]
    if a in ("reboot", "poweroff"):
        if update_busy():
            raise c.Invalid("An update is running. Wait until it has finished.")
        asyncio.get_running_loop().call_later(1, lambda: asyncio.ensure_future(quiet(helper(a))))
    elif a == "restart-airplay":
        try:
            await helper(a)
        finally:
            A.push_settings()
    elif a == "restart-screen":
        A.write_kiosk()
        A.push_settings()
        asyncio.get_running_loop().call_later(1, lambda: asyncio.ensure_future(quiet(helper("restart-kiosk"))))
    elif a == "hostname":
        await helper("hostname", name=str((await body(req)).get("name", "")))
        A.push_settings()
        return ok({"needs": needs(airplay=True)})
    else:
        raise web.HTTPNotFound()
    return ok()


@routes.get("/api/logs")
async def logs(req):
    unit = {"airplay": "shairport-sync", "gui": "airsleeve", "kiosk": "airsleeve-kiosk", "music": "airsleeve-media", "update": "airsleeve-update@*"}.get(req.query.get("unit"))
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
    await helper("wifi-connect", ssid=d.get("ssid", ""), password=d.get("password", ""), country=d.get("country", ""))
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
    await asyncio.to_thread(c.ir_list)      # after an update: measures the filters that are there
    if not os.path.exists(f"{c.RUN}/kiosk.json"):  # keep it when only this server restarts: the screen still uses it
        A.write_kiosk()
    A.brightness()
    app["tasks"] = [asyncio.create_task(t) for t in (A.dbus_loop(), A.media_loop(), A.metadata_loop(), A.refresh_loop(), A.device_loop())]


async def stop(app):
    A.blank(False)
    for q in list(A.clients):
        q.put_nowait(None)
    for t in app["tasks"]:
        t.cancel()
    if A.http:
        await A.http.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    app = web.Application(middlewares=[guard], client_max_size=34 << 20)
    app.add_routes(routes)
    app.router.add_static("/static/", f"{c.LIB}/web")
    app.on_startup.append(start)
    app.on_shutdown.append(stop)
    web.run_app(app, port=int(os.environ.get("PORT", "80")), access_log=None, shutdown_timeout=3)
