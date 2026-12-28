#!/usr/bin/python3
"""Plays internet radio and local files through shairport-sync. A service of its own, so that updating
or restarting the GUI does not stop the music. The GUI talks to it over a socket in /run."""
import asyncio, json, logging, os, random, re, signal, sys, time, urllib.parse
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c
import raop
from aiohttp import ClientError, ClientSession, ClientTimeout, web

log = logging.getLogger("media")
RUN = os.environ.get("AIRSLEEVE_MEDIA", "/run/airsleeve-media")
ROOT = os.path.realpath(os.environ.get("AIRSLEEVE_MUSIC", "/run/airsleeve-music"))
STATIONS = f"{c.STATE}/radio.json"
SECOND = raop.RATE * 4                       # bytes of PCM
AUDIO = {".mp3", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".aif", ".aiff", ".wma", ".ape", ".wv", ".dsf", ".dff", ".mpc"}
DIRECTORY = [f"https://{h}.api.radio-browser.info/json/stations/search" for h in ("all", "de1", "de2", "fi1")]
UA = {"User-Agent": "AirSleeve/1.0"}
LOSSLESS = re.compile(r"flac|alac|ape|wavpack|tta|pcm_|dsd|wmalossless|truehd|mlp")
CODECS = {"mp3float": "MP3", "wavpack": "WavPack", "vorbis": "Vorbis", "opus": "Opus", "wmav2": "WMA", "wmalossless": "WMA", "musepack8": "Musepack", "musepack7": "Musepack"}
natural = lambda s: [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", s)]


async def out_of(*args, limit=8 << 20, timeout=20):
    """Output of a command, or b'' if it fails."""
    p = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.DEVNULL, limit=limit)
    try:
        async def everything():
            d = b""
            while len(d) < limit and (more := await p.stdout.read(1 << 16)):
                d += more
            return d
        d = await asyncio.wait_for(everything(), timeout)
        return d if len(d) < limit else b""
    except asyncio.TimeoutError:
        return b""
    finally:
        if p.returncode is None:
            try:
                p.kill()
            except ProcessLookupError:
                pass
        await p.wait()


async def disk(fn, *a):
    """File access in a thread: a sleeping disk or network share must not hold up the music."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *a), 20)
    except asyncio.TimeoutError:
        raise c.Invalid("The disk or network share does not respond")
    except PermissionError:
        raise c.Invalid("No permission to read this folder")
    except OSError:
        raise c.Invalid("This folder or file is no longer available")


def quality(codec, bitrate=0, rate=0, bits=0):
    """Such as 'MP3 · 320 kbps' or 'FLAC · 24 bit · 96 kHz · Lossless'."""
    if not codec:
        return ""
    name = "PCM" if codec.startswith("pcm_") else "DSD" if codec.startswith("dsd") else CODECS.get(codec, codec.upper())
    if LOSSLESS.search(codec):
        return " · ".join(x for x in (name, f"{bits} bit" if bits else "", f"{rate / 1000:g} kHz" if rate else "", "Lossless") if x)
    return " · ".join(x for x in (name, f"{round(bitrate / 1000)} kbps" if bitrate else "") if x)


def picture(data):
    return "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png" if data[:4] == b"\x89PNG" else None


# ---- Sources: each one fills a buffer with PCM ----
running = set()


class Source:
    """Decodes with ffmpeg to 44.1 kHz, 16 bit, which is what AirPlay 1 carries."""
    live, ahead, decoded = False, 10 * SECOND, 0

    def __init__(self):
        self.buf, self.done, self.proc, self.room = bytearray(), False, None, asyncio.Event()
        self.failed = False
        self.task = asyncio.create_task(self._run())
        running.add(self.task)      # asyncio itself does not hold on to tasks
        self.task.add_done_callback(running.discard)

    async def _run(self):
        try:
            await self.fill()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("%s: %s", type(e).__name__, e)
            self.failed = True
        finally:
            self.done = True

    async def decode(self, *source, stdin=False):
        """Returns the number of bytes decoded."""
        self.proc = p = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "fatal", *([] if stdin else ["-nostdin"]), *source, "-vn", "-sn", "-dn", "-map", "0:a:0",
            "-af", "aresample=44100:resampler=soxr:dither_method=triangular", "-ac", "2", "-f", "s16be", "-",
            stdin=asyncio.subprocess.PIPE if stdin else asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=None)
        n = 0
        try:
            while d := await p.stdout.read(1 << 16):
                self.buf += d
                n += len(d)
                self.decoded = n
                while len(self.buf) >= self.ahead:
                    self.room.clear()
                    await self.room.wait()
        finally:
            self.kill()
            await p.wait()
        return n

    def kill(self):
        if self.proc and self.proc.returncode is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass

    def take(self, n):
        d = bytes(self.buf[:n])
        del self.buf[:n]
        if len(self.buf) < self.ahead:
            self.room.set()
        return d

    def close(self):
        self.task.cancel()
        self.kill()


class File(Source):
    def __init__(self, path, start=0.0):
        self.path, self.start = path, start
        super().__init__()

    async def fill(self):
        n = await self.decode("-protocol_whitelist", "file", *(["-ss", str(self.start)] if self.start else []), "-i", "file:" + self.path)
        self.failed = not n and not self.start


class Radio(Source):
    live = True

    def __init__(self, url, on_title, on_quality):
        self.url, self.on_title, self.on_quality, self.ogg = url, on_title, on_quality, False
        super().__init__()

    async def fill(self):
        """Stays with the station: reconnects when the stream drops."""
        misses, heard = 0, False
        while misses < (20 if heard else 2):
            try:
                n = await self.once(self.url)
            except (ClientError, OSError, asyncio.TimeoutError, ValueError) as e:
                log.info("radio: %s", e or type(e).__name__)
                n = 0
            heard = heard or n > 0
            misses = 0 if n > 20 * SECOND else misses + 1
            await asyncio.sleep(min(misses, 5))
        self.failed = True

    async def once(self, url, depth=0):
        hls = False
        async with ClientSession(timeout=ClientTimeout(total=None, connect=10, sock_read=20), headers=UA) as http:
            async with http.get(url, headers={"Icy-MetaData": "1"}) as r:
                if r.status != 200:
                    raise ValueError(f"the station answered {r.status}")
                kind = r.content_type.lower()
                if "mpegurl" in kind or "scpls" in kind or re.search(r"\.(m3u8?|pls)$", r.url.path):
                    raw = b""
                    while len(raw) < 1 << 16 and (more := await r.content.read(1 << 16)):
                        raw += more
                    text = raw.decode("utf-8", "replace")
                    hls = "#EXT-X" in text
                    if not hls:
                        m = re.search(r"(?mi)^(?:File\d+=)?\s*(https?://\S+)", text)
                        if not m or depth > 3:
                            raise ValueError("no stream in this playlist")
                        return await self.once(m[1], depth + 1)
                    url = str(r.url)
                else:
                    every = int(r.headers.get("icy-metaint", 0) or 0)
                    codec = next((v for k, v in (("mpeg", "mp3"), ("mp3", "mp3"), ("aac", "aac"), ("mp4", "aac"), ("flac", "flac"), ("opus", "opus")) if k in kind), "")
                    if "ogg" in kind:   # may hold anything
                        self.ogg, codec = True, "ogg"
                    br = re.match(r"\d+", r.headers.get("icy-br", ""))
                    self.on_quality("" if self.ogg else quality(codec, int(br[0]) * 1000 if br else 0))
                    feed = asyncio.create_task(self._feed(r.content, every, "" if br and not self.ogg else codec))
                    try:
                        return await self.decode("-protocol_whitelist", "pipe", "-i", "pipe:0", stdin=True)
                    finally:
                        feed.cancel()
        d = await probe("-protocol_whitelist", "http,https,tls,tcp,crypto", "-user_agent", UA["User-Agent"], url)
        self.on_quality(d.get("quality", "") if d else "")
        return await self.decode("-protocol_whitelist", "http,https,tls,tcp,crypto", "-user_agent", UA["User-Agent"], "-i", url)

    async def _feed(self, content, every, measure):
        """Passes the stream on to ffmpeg, without the titles that are mixed in.
        If the station does not say its bitrate, it is measured from size and duration."""
        size = 0

        def passed(d):
            nonlocal size, measure
            size += len(d)
            if self.ogg:
                self._ogg(d)
            if measure == "ogg":
                measure = next((c for mark, c in ((b"\x7fFLAC", "flac"), (b"OpusHead", "opus"), (b"\x01vorbis", "vorbis")) if mark in d), measure)
                if measure == "flac":
                    self.on_quality(quality(measure))
                    measure = ""
            if measure and self.decoded > 15 * SECOND:
                rate = size * 8 / (self.decoded / SECOND)
                near = min((32, 48, 64, 96, 112, 128, 160, 192, 224, 256, 320), key=lambda x: abs(x * 1000 - rate))
                self.on_quality(quality(measure, near * 1000 if abs(near * 1000 - rate) < near * 120 else rate))
                measure = ""
        while not self.proc or self.proc.returncode is not None:
            await asyncio.sleep(0.02)
        w = self.proc.stdin
        try:
            while True:
                if every:
                    left = every
                    while left:
                        d = await content.read(min(left, 1 << 14))
                        if not d:
                            return
                        left -= len(d)
                        passed(d)
                        w.write(d)
                    await w.drain()
                    n = (await content.readexactly(1))[0] * 16
                    if n:
                        self._title(await content.readexactly(n))
                else:
                    d = await content.read(1 << 14)
                    if not d:
                        return
                    passed(d)
                    w.write(d)
                    await w.drain()
        except (OSError, ClientError, asyncio.IncompleteReadError, asyncio.TimeoutError):
            pass
        finally:
            w.close()

    def _ogg(self, d):
        """Ogg has the titles in the stream itself, at the start of every song."""
        t = {}
        for key in (b"ARTIST=", b"TITLE="):
            m = re.search(rb"(?s)(....)(?i:" + key + b")", d)
            n = int.from_bytes(m[1], "little") if m else 0
            if len(key) < n < 1000:
                t[key] = d[m.end():m.end() + n - len(key)].decode("utf-8", "replace").strip()
        if t.get(b"TITLE="):
            self.on_title(" - ".join(filter(None, (t.get(b"ARTIST="), t[b"TITLE="]))))

    def _title(self, raw):
        raw = raw.rstrip(b"\0")
        try:
            text = raw.decode()
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")
        m = re.search(r"StreamTitle='(.*?)';(?:\s*\w+=|$)", text, re.S) or re.search(r"StreamTitle='(.*?)';", text, re.S)
        if m:
            self.on_title(m[1].strip())


# ---- Player ----
class Player:
    def __init__(self):
        self.state, self.kind = "Stopped", None
        self.session = self.src = self.next_src = None
        self.queue, self.order, self.at = [], [], 0      # paths, playing order, place in that order
        self.shuffle, self.loop = False, "Off"
        self.station, self.info, self.art, self.quality = None, {}, None, ""
        self.start_pos, self.start_frame, self.frames = 0.0, 0, 0
        self.volume = None      # set while paused, for when it goes on
        self.error, self.version, self.changed = None, 0, asyncio.Event()
        self.task, self.lock, self.bad, self.detail = None, asyncio.Lock(), 0, None
        self.sources = []

    # -- State for the GUI --
    def touch(self):
        self.version += 1
        self.changed.set()
        self.changed = asyncio.Event()

    def say(self, text):
        log.info("%s", text)
        self.error = {"n": time.time_ns(), "text": text}

    def position(self):
        if self.kind != "files":
            return 0
        if self.state != "Playing":
            return self.start_pos
        return max(0.0, self.start_pos + (self.frames - self.start_frame - raop.LATENCY) / raop.RATE)

    def view(self):
        i = self.info
        return {"version": self.version, "state": self.state, "kind": self.kind, "title": i.get("title", ""), "artist": i.get("artist", ""),
                "album": i.get("album", ""), "length": i.get("length", 0), "quality": self.quality or i.get("quality", ""), "position": self.position(), "at": time.time(),
                "art": self.art and self.art[0], "shuffle": ("On" if self.shuffle else "Off") if self.kind == "files" else "Not Available",
                "loop": self.loop if self.kind == "files" else "Not Available", "volume": self.volume, "error": self.error,
                "station": self.station and self.station["url"], "path": self.path(), "sources": self.sources, "stations": len(stations.list)}

    def path(self):
        return os.path.relpath(self.queue[self.order[self.at]], ROOT) if self.kind == "files" and self.queue else None

    # -- What plays --
    def _open(self, start=0.0):
        if self.kind == "radio":
            return Radio(self.station["url"], self._title, self._quality)
        return File(self.queue[self.order[self.at]], start)

    def _quality(self, text):
        if self.kind == "radio" and text != self.quality:
            self.quality = text
            self.touch()

    def _title(self, text):
        """A new title in the radio stream; it belongs to sound that is still in the buffer."""
        def show():
            if self.kind == "radio":
                artist, dash, title = text.partition(" - ")
                self.info = {"title": (title if dash else text) or self.station["name"], "artist": artist if dash else "", "album": self.station["name"] if text and artist != self.station["name"] else ""}
                self.touch()
        asyncio.get_running_loop().call_later((len(self.src.buf) / SECOND if self.src else 0) + raop.LATENCY / raop.RATE, show)

    def _describe(self, delay=0.0):
        """Looks up title and cover in the background."""
        if self.detail:
            self.detail.cancel()
        self.detail = asyncio.create_task(self._details(delay))

    async def _details(self, delay):
        if delay:
            await asyncio.sleep(delay)
        if self.kind == "radio":
            self.info, self.art, self.quality = {"title": self.station["name"]}, None, ""
            self.touch()
            data = await icon(self.station.get("icon"))
        else:
            path = self.queue[self.order[self.at]]
            self.info, self.art = {"title": os.path.splitext(os.path.basename(path))[0], "album": os.path.basename(os.path.dirname(path))}, None
            self.quality = ""
            self.touch()
            self.info = await tags(path) or self.info
            self.touch()
            data = await cover(path)
        if data and picture(data):
            self.art = (f"m{time.time_ns():x}", data)
            self.touch()

    def _following(self, auto=True):
        """The next place in the order, or None at the end."""
        if auto and self.loop == "One":
            return self.at
        if self.at + 1 < len(self.order):
            return self.at + 1
        return 0 if self.loop != "Off" or not auto and len(self.order) > 1 else None

    def _take(self):
        """One packet of sound. Files follow each other without a gap."""
        need, out = raop.PACKET, b""
        while len(out) < need:
            out += self.src.take(need - len(out))
            if len(out) == need or not self.src.done:
                break
            if self.kind == "radio":
                raise EOFError
            if self.src.failed:
                self.bad += 1
                if self.bad >= min(3, len(self.queue)):
                    self.say("This music cannot be played. Is the disk or network share still connected?")
                    raise EOFError
            elif self.frames - self.start_frame > raop.RATE:
                self.bad = 0
            n = self._following()
            if n is None:
                raise EOFError
            self.src.close()
            self.at = n
            self.src, self.next_src = self.next_src or self._open(), None
            self.start_pos, self.start_frame = 0.0, self.frames + len(out) // 4
            self._describe(raop.LATENCY / raop.RATE)
        return out

    def _preload(self):
        if self.kind == "files" and self.src.done and not self.next_src and len(self.src.buf) < 5 * SECOND:
            n = self._following()
            if n is not None:
                self.next_src = File(self.queue[self.order[n]])

    async def _play(self):
        """Sends sound at the speed at which it is heard, for as long as there is any."""
        s, waiting, begin, count, synced = self.session, True, time.monotonic(), 0, 0.0
        try:
            while True:
                now = time.monotonic()
                if now - begin - count * raop.FRAMES / raop.RATE > raop.LATENCY / raop.RATE * 0.7:   # the system stood still
                    begin, count, synced = now, 0, 0.0
                due = int((now - begin) * raop.RATE / raop.FRAMES) + 1
                while count < due:
                    if waiting and (self.src.done or len(self.src.buf) > (2 if self.src.live else 0.3) * SECOND):
                        waiting = False
                    if now - synced >= 1:
                        s.sync(begin + count * raop.FRAMES / raop.RATE)     # exact, or the speed would waver
                        synced = now
                    pcm = b"" if waiting else self._take()
                    if len(pcm) < raop.PACKET:
                        waiting = waiting or not self.src.done
                        self.start_frame += raop.FRAMES - len(pcm) // 4      # silence does not count
                        pcm += bytes(raop.PACKET - len(pcm))
                    s.send(pcm)
                    self.frames += raop.FRAMES
                    count += 1
                self._preload()
                await asyncio.sleep(0.03)
        except EOFError:
            if self.kind == "radio":
                self.say("The station cannot be reached")
            else:
                await asyncio.sleep(raop.LATENCY / raop.RATE)       # let the last second be heard
        except Exception:
            log.exception("playing stopped")
        self.task = None
        await self.halt("Stopped")

    # -- Commands; one at a time --
    async def halt(self, state, pos=0.0):
        if self.task:
            self.task.cancel()
            self.task = None
        s, self.session = self.session, None
        for x in (self.src, self.next_src):
            if x:
                x.close()
        self.src = self.next_src = None
        self.state, self.start_pos = state, pos
        if state == "Stopped":
            if self.detail:
                self.detail.cancel()
            self.kind, self.info, self.art, self.station, self.quality, self.volume = None, {}, None, None, "", None
        self.touch()
        if s:
            await s.close()

    def _lost(self, session):
        if session is self.session:
            log.info("AirPlay was taken over or restarted")
            asyncio.ensure_future(self.halt("Paused", self.position()))

    async def begin(self, pos=0.0):
        """Starts at the current place in the queue, or on the station."""
        if self.task:
            self.task.cancel()
            self.task = None
        for x in (self.src, self.next_src):
            if x:
                x.close()
        self.next_src = None
        self.src = self._open(pos)
        try:
            if self.session:
                await self.session.flush()
            else:
                s = raop.Session(c.load()["password"], self._lost)
                try:
                    await s.open()
                except raop.Refused:
                    await s.close()
                    raise
                self.session = s
                if self.volume is not None:
                    await s.volume(self.volume)
                    self.volume = None
        except raop.Refused as e:
            await self.halt("Paused", pos)
            raise c.Invalid(str(e))
        self.state, self.start_pos, self.start_frame, self.error = "Playing", pos, self.frames, None
        self.touch()
        self.task = asyncio.create_task(self._play())

    async def set_volume(self, db):
        async with self.lock:
            if self.session:
                await self.session.volume(db)
            else:
                self.volume = db
                self.touch()

    async def radio(self, station):
        async with self.lock:
            self.kind, self.station, self.queue = "radio", station, []
            self._describe()
            await self.begin()

    async def files(self, paths, at, shuffle):
        async with self.lock:
            self.kind, self.station, self.queue, self.shuffle, self.bad = "files", None, paths, shuffle, 0
            self._arrange(at)
            self._describe()
            await self.begin()

    def _arrange(self, current):
        """Playing order with the current file kept playing. None: any file may be first."""
        self.order = list(range(len(self.queue)))
        if self.shuffle:
            random.shuffle(self.order)
            if current is not None:
                self.order.remove(current)
                self.order.insert(0, current)
            self.at = 0
        else:
            self.at = current or 0

    async def step(self, by):
        if self.kind == "radio":
            l = stations.list
            here = next((i for i, s in enumerate(l) if s["url"] == self.station["url"]), None)
            if not l or here is not None and len(l) == 1:
                raise c.Invalid("There is no other station in your list")
            self.station = l[((here if here is not None else -1 if by > 0 else 0) + by) % len(l)]
        elif by < 0 and (self.position() > 3 or self.at == 0):
            pass                    # back to the start of this file
        elif by > 0:
            n = self._following(auto=False)
            if n is None:
                return await self.halt("Stopped")
            self.at = n
        else:
            self.at -= 1
        self.bad = 0
        self._describe()
        await self.begin()

    async def command(self, cmd):
        async with self.lock:
            if not self.kind:
                raise c.Invalid("Nothing is playing")
            if cmd == "playpause":
                cmd = "pause" if self.state == "Playing" else "play"
            if cmd == "play" and self.state != "Playing":
                await self.begin(self.start_pos)
            elif cmd == "pause" and self.state == "Playing":
                await self.halt("Paused", self.position())
            elif cmd == "stop":
                await self.halt("Stopped")
            elif cmd in ("next", "previous"):
                await self.step(1 if cmd == "next" else -1)
            elif cmd == "shuffle" and self.kind == "files":
                self.shuffle = not self.shuffle
                self._arrange(self.order[self.at])
                self._drop_next()
            elif cmd == "loop" and self.kind == "files":
                self.loop = {"Off": "All", "All": "One", "One": "Off"}[self.loop]
                self._drop_next()

    def _drop_next(self):
        if self.next_src:
            self.next_src.close()
            self.next_src = None
        self.touch()


# ---- Titles and covers ----
async def probe(*source):
    """What ffprobe knows about the first audio stream, or None."""
    try:
        d = json.loads(await out_of("ffprobe", "-v", "quiet", "-of", "json", "-show_format", "-show_streams", "-select_streams", "a:0", *source))
        f, s = d["format"], d["streams"][0]
    except (ValueError, KeyError, IndexError):
        return None
    num = lambda v: int(v) if str(v or "").isdigit() else 0
    t = {k.lower(): v for part in (s, f) for k, v in part.get("tags", {}).items()}
    return {"tags": t, "length": float(f.get("duration") or 0), "quality": quality(
        s.get("codec_name", ""), num(s.get("bit_rate")) or num(s.get("tags", {}).get("variant_bitrate")) or num(f.get("bit_rate")),
        num(s.get("sample_rate")), num(s.get("bits_per_raw_sample")) or num(s.get("bits_per_sample")))}


async def tags(path):
    d = await probe("-protocol_whitelist", "file", "file:" + path)
    if not d:
        return None
    t = d["tags"]
    return {"title": t.get("title") or os.path.splitext(os.path.basename(path))[0], "artist": t.get("artist") or t.get("album_artist", ""),
            "album": t.get("album", ""), "length": d["length"], "quality": d["quality"]}


async def cover(path):
    def beside():
        d = os.path.dirname(path)
        names = {n.lower(): n for n in os.listdir(d)}
        for base in ("cover", "folder", "front", "albumart"):
            for ext in (".jpg", ".jpeg", ".png"):
                if base + ext in names:
                    with open(f"{d}/{names[base + ext]}", "rb") as f:
                        return f.read(8 << 20)
    try:
        data = await disk(beside)
    except c.Invalid:
        data = None
    return data or await out_of("ffmpeg", "-nostdin", "-v", "quiet", "-protocol_whitelist", "file,pipe", "-i", "file:" + path, "-an", "-map", "0:v:0",
                                "-c:v", "copy", "-frames:v", "1", "-f", "image2pipe", "-")


async def icon(url):
    if not url:
        return None
    try:
        async with ClientSession(timeout=ClientTimeout(total=10), headers=UA) as http, http.get(url) as r:
            d = b""
            while r.status == 200 and len(d) < 1 << 20 and (more := await r.content.read(1 << 16)):
                d += more
            return d
    except (ClientError, OSError, asyncio.TimeoutError, ValueError):
        return None


# ---- Files ----
def inside(rel):
    p = os.path.realpath(os.path.join(ROOT, rel))
    if p != ROOT and not p.startswith(ROOT + "/"):
        raise c.Invalid("Unknown folder")
    return p


def places():
    """Connected USB disks and the network share. Only reads /run and /proc, so it can be done often."""
    with open("/proc/self/mounts") as f:
        on = {l.split()[1].encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace") for l in f}
    out = [{"path": f"usb/{n}", "name": n, "kind": "usb"} for n in sorted(os.listdir(f"{ROOT}/usb"), key=natural) if f"{ROOT}/usb/{n}" in on] \
        if os.path.isdir(f"{ROOT}/usb") else []
    if f"{ROOT}/nas" in on:
        out.append({"path": "nas", "name": "Network share", "kind": "nas"})
    return out


def is_audio(name):
    return not name.startswith(".") and os.path.splitext(name)[1].lower() in AUDIO


def listing(rel):
    dirs, files = [], []
    with os.scandir(inside(rel)) as it:
        for e in it:
            if e.name.startswith((".", "$")) or e.name == "System Volume Information":
                continue
            if e.is_dir():
                dirs.append(e.name)
            elif is_audio(e.name):
                files.append(e.name)
    return {"dirs": sorted(dirs, key=natural), "files": sorted(files, key=natural)}


def collect(rel, most=5000):
    """All music in a folder and the folders below it."""
    out = []
    for d, dirs, files in os.walk(inside(rel)):
        dirs[:] = sorted((x for x in dirs if not x.startswith((".", "$"))), key=natural)
        out += [f"{d}/{f}" for f in sorted(filter(is_audio, files), key=natural)]
        if len(out) >= most:
            break
    return out[:most]


# ---- Radio stations ----
def web_url(u):
    if not isinstance(u, str) or len(u) > 1000 or urllib.parse.urlsplit(u).scheme not in ("http", "https") or not urllib.parse.urlsplit(u).hostname \
            or re.search(r"[\s\x00-\x1f]", u):
        raise c.Invalid("Enter an address that starts with http:// or https://")
    return u


def station(d):
    name = str(d.get("name") or "").strip()[:100]
    url = web_url(d.get("url"))
    try:
        ico = web_url(d.get("icon"))
    except c.Invalid:
        ico = ""
    return {"name": name or urllib.parse.urlsplit(url).hostname, "url": url, "icon": ico, "info": str(d.get("info") or "")[:100]}


class Stations:
    def __init__(self):
        try:
            self.list = json.loads(c._read(STATIONS))
        except ValueError:
            self.list = []

    def save(self):
        c.write_atomic(STATIONS, json.dumps(self.list, indent=1, ensure_ascii=False), 0o644)
        player.touch()


async def search(q):
    params = {"name": q, "limit": "40", "hidebroken": "true", "order": "clickcount", "reverse": "true"}
    async with ClientSession(timeout=ClientTimeout(total=8), headers=UA) as http:
        for url in DIRECTORY:
            try:
                async with http.get(url, params=params) as r:
                    if r.status == 200:
                        found = await r.json(content_type=None)
                        break
            except (ClientError, OSError, asyncio.TimeoutError, ValueError) as e:
                log.info("station list: %s", e or type(e).__name__)
        else:
            raise c.Invalid("The list of stations cannot be reached. Is the player connected to the internet?")
    out, seen = [], set()
    for s in found:
        url = s.get("url_resolved") or s.get("url")
        if url in seen:
            continue
        seen.add(url)
        rate = f"{s['bitrate']} kbps" if s.get("bitrate") else ""
        codec = s.get("codec") if s.get("codec") != "UNKNOWN" else ""
        try:
            out.append(station({"name": s.get("name"), "url": url, "icon": s.get("favicon"), "info": " · ".join(x for x in (s.get("country"), codec, rate) if x)}))
        except (c.Invalid, ValueError):
            continue
    return out


# ---- API on the socket ----
routes = web.RouteTableDef()
player: Player = None
stations: Stations = None


@web.middleware
async def errors(req, handler):
    try:
        return await handler(req)
    except c.Invalid as e:
        return web.json_response({"error": str(e)}, status=400)
    except (KeyError, TypeError, ValueError):
        return web.json_response({"error": "Invalid request"}, status=400)


@routes.get("/wait")
async def wait(req):
    """Answers as soon as something is different from version v."""
    if req.query.get("v") == str(player.version):
        try:
            await asyncio.wait_for(player.changed.wait(), 25)
        except asyncio.TimeoutError:
            pass
    return web.json_response(player.view())


@routes.get("/art")
async def art(req):
    if not player.art:
        raise web.HTTPNotFound()
    return web.Response(body=player.art[1], content_type=picture(player.art[1]))


@routes.post("/play")
async def play(req):
    d = await req.json()
    if d.get("kind") == "radio":
        await player.radio(station(d))
    else:
        path = inside(d["path"])
        if d.get("folder"):
            paths, at = await disk(collect, d["path"]), None
        else:
            folder = os.path.dirname(path)
            paths = [f"{folder}/{f}" for f in (await disk(listing, os.path.relpath(folder, ROOT)))["files"]]
            at = paths.index(path) if path in paths else None
        if not paths or at is None and not d.get("folder"):
            raise c.Invalid("There is no music in this folder")
        await player.files(paths, at, bool(d.get("shuffle")))
    return web.json_response({"ok": True})


@routes.post("/command/{cmd}")
async def command(req):
    await player.command(req.match_info["cmd"])
    return web.json_response({"ok": True})


@routes.post("/volume")
async def volume(req):
    db = float((await req.json())["db"])
    try:
        await player.set_volume(-144.0 if db < -30 else min(0.0, db))
    except raop.Refused as e:
        raise c.Invalid(str(e))
    return web.json_response({"ok": True})


@routes.get("/browse")
async def browse(req):
    path = req.query.get("path", "")
    if not path:
        return web.json_response({"places": places()})
    return web.json_response(await disk(listing, path))


@routes.get("/stations")
async def get_stations(req):
    return web.json_response(stations.list)


@routes.post("/stations")
async def add_station(req):
    s = station(await req.json())
    if len(stations.list) >= 200:
        raise c.Invalid("Your list is full")
    if all(x["url"] != s["url"] for x in stations.list):
        stations.list.append(s)
        stations.save()
    return web.json_response(stations.list)


@routes.post("/stations/remove")
async def remove_station(req):
    url = (await req.json())["url"]
    stations.list = [s for s in stations.list if s["url"] != url]
    stations.save()
    return web.json_response(stations.list)


@routes.get("/search")
async def find(req):
    q = req.query.get("q", "").strip()[:100]
    if len(q) < 2:
        raise c.Invalid("Enter at least two letters")
    return web.json_response(await search(q))


async def watch():
    """Follows disks, and restarts with new code after an update once nothing is playing."""
    stamp = lambda: [os.stat(f"{c.LIB}/{f}").st_mtime_ns for f in ("media.py", "raop.py", "common.py")]
    began = stamp()
    while True:
        await asyncio.sleep(3)
        now = places()
        if now != player.sources:
            player.sources = now
            player.touch()
        if not player.kind and stamp() != began:
            log.info("updated, restarting")
            os.kill(os.getpid(), signal.SIGTERM)
            return


async def start(app):
    global player, stations
    stations, player = Stations(), Player()
    player.sources = places()
    app["watch"] = asyncio.create_task(watch())


async def stop(app):
    app["watch"].cancel()
    player.changed.set()
    await player.halt("Stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    app = web.Application(middlewares=[errors])
    app.add_routes(routes)
    app.on_startup.append(start)
    app.on_shutdown.append(stop)
    web.run_app(app, path=f"{RUN}/socket", access_log=None, shutdown_timeout=1, print=None)
