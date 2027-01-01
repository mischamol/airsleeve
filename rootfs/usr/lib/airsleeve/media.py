#!/usr/bin/python3
"""Plays internet radio and local files through shairport-sync. A service of its own, so that updating
or restarting the GUI does not stop the music. The GUI talks to it over a socket in /run."""
import asyncio, hashlib, json, logging, os, random, re, signal, sys, time, unicodedata, urllib.parse
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c
import raop
from collections import OrderedDict
from aiohttp import ClientError, ClientSession, ClientTimeout, web

log = logging.getLogger("media")
RUN = os.environ.get("AIRSLEEVE_MEDIA", "/run/airsleeve-media")
ROOT = os.path.realpath(os.environ.get("AIRSLEEVE_MUSIC", "/run/airsleeve-music"))
OWN = f"{c.STATE}/covers"              # covers the user uploaded, by folder; a scan never touches them
LIBRARY = f"{c.STATE}/library"          # albums and covers, see scan.py
STATIONS, LOGOS, OPTIONS = f"{c.STATE}/radio.json", f"{c.STATE}/logos", f"{c.STATE}/music.json"
SECOND = raop.RATE * 4                       # bytes of PCM
AUDIO = {".mp3", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".aif", ".aiff", ".wma", ".ape", ".wv", ".dsf", ".dff", ".mpc"}
DIRECTORY = [f"https://{h}.api.radio-browser.info/json/stations/search" for h in ("all", "de1", "de2", "fi1")]
UA = {"User-Agent": "AirSleeve/1.0"}
LOSSLESS = re.compile(r"flac|alac|ape|wavpack|tta|pcm_|dsd|wmalossless|truehd|mlp")
CODECS = {"mp3float": "MP3", "wavpack": "WavPack", "vorbis": "Vorbis", "opus": "Opus", "wmav2": "WMA", "wmalossless": "WMA", "musepack8": "Musepack", "musepack7": "Musepack"}
natural = lambda s: [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", s)]


async def out_of(*args, limit=8 << 20, timeout=20, data=None):
    """Output of a command, or b'' if it fails."""
    p = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE if data else asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.DEVNULL, limit=limit)
    try:
        async def feed():
            try:
                p.stdin.write(data)
                await p.stdin.drain()
                p.stdin.close()
            except OSError:
                pass            # it did not want all of it

        async def everything():
            d = b""
            while len(d) < limit and (more := await p.stdout.read(1 << 16)):
                d += more
            return d
        feeding = data and asyncio.create_task(feed())
        d = await asyncio.wait_for(everything(), timeout)
        if feeding:
            feeding.cancel()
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


# As ffmpeg does it by itself, except that mono is not made 3 dB quieter. Channels that are not there do not count.
STEREO = "pan=stereo|" + "|".join(f"F{s}<F{s}+D{s}+0.707107FC+0.707107B{s}+0.707107S{s}" for s in "LR")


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
            "-af", STEREO + ",aresample=44100:resampler=soxr:dither_method=triangular", "-ac", "2", "-f", "s16be", "-",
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
        get = lambda k: (re.search(rf"{k}='(.*?)';(?:\s*\w+=|$)", text, re.S) or re.search(rf"{k}='(.*?)';", text, re.S) or ["", None])[1]
        if (title := get("StreamTitle")) is not None:
            self.on_title(title.strip(), (get("StreamUrl") or "").strip())


# ---- Player ----
def latency():
    """In frames. shairport-sync plays earlier by the offset it was started with, for example because a filter makes the sound later;
    send that much earlier, or it would be too late for the first of them."""
    try:
        offset = json.loads(c._read(f"{c.RUN}/applied")).get("offset", 0)
    except ValueError:
        offset = 0
    return raop.LATENCY + int(max(0, -offset) * raop.RATE)


class Player:
    def __init__(self):
        self.state, self.kind = "Stopped", None
        self.session = self.src = self.next_src = None
        self.queue, self.order, self.at = [], [], 0      # paths, playing order, place in that order
        self.shuffle, self.loop = False, "Off"
        self.station, self.info, self.art, self.quality = None, {}, None, ""
        self.start_pos, self.start_frame, self.frames = 0.0, 0, 0
        self.heard = None       # last title and picture of the station
        self.latency = raop.LATENCY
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
        return max(0.0, self.start_pos + (self.frames - self.start_frame - self.latency) / raop.RATE)

    def view(self):
        i = self.info
        return {"version": self.version, "state": self.state, "kind": self.kind, "title": i.get("title", ""), "artist": i.get("artist", ""),
                "album": i.get("album", ""), "length": i.get("length", 0), "quality": self.quality or i.get("quality", ""), "position": self.position(), "at": time.time(),
                "art": self.art and self.art[0], "shuffle": ("On" if self.shuffle else "Off") if self.kind == "files" else "Not Available",
                "loop": self.loop if self.kind == "files" else "Not Available", "volume": self.volume, "error": self.error,
                "station": self.station and self.station["url"], "path": self.path(), "sources": self.sources, "stations": stations.version, "albums": index.version}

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

    def _title(self, text, image=""):
        """A new title in the radio stream; it belongs to sound that is still in the buffer."""
        if (text, image) == self.heard:
            return
        before, self.heard = self.heard, (text, image)
        station = self.station

        def show():
            if self.kind == "radio" and self.station is station and self.heard == (text, image):
                artist, title = song(text)
                self.info = {"title": title or station["name"], "artist": artist, "album": station["name"] if title and artist != station["name"] else ""}
                self.touch()
                # A picture that stays the same from song to song is a logo, not a cover.
                fixed = "logo" in image.lower() or bool(before and before[1] == image)
                if self.detail:
                    self.detail.cancel()
                self.detail = asyncio.create_task(self._song_art(artist, title, image, fixed))
        asyncio.get_running_loop().call_later((len(self.src.buf) / SECOND if self.src else 0) + self.latency / raop.RATE, show)

    async def _song_art(self, artist, title, image, fixed):
        """Cover of this song: sent by the station, or else looked up. Without one, the logo of the station."""
        logo = stations.logo(self.station["url"])
        self._show_art(logo)
        sent = image if re.search(r"^https?://\S+\.(jpe?g|png)(\?\S*)?$", image, re.I) else ""
        name = self.station["name"].casefold()
        data = await download(sent) if sent and not fixed else None
        if not data and options["covers"] and artist and title and artist.casefold() not in name and name not in artist.casefold():
            data = await find_cover(artist, title)
        if not data and sent and not logo:
            data = await download(sent)
        if data:
            self._show_art(data)

    def _show_art(self, data):
        if data != (self.art and self.art[1]):
            self.art = (f"m{time.time_ns():x}", data) if data and picture(data) else None
            self.touch()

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
            self.heard = None
            self.touch()
            data = stations.logo(self.station["url"]) or await to_logo(await download(self.station.get("icon")))
        else:
            path = self.queue[self.order[self.at]]
            self.info, self.art = {"title": os.path.splitext(os.path.basename(path))[0], "album": os.path.basename(os.path.dirname(path))}, None
            self.quality = ""
            self.touch()
            self.info = await tags(path) or self.info
            self.touch()
            data = own.read(folder_of(path)) or await cover(path)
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
            self._describe(self.latency / raop.RATE)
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
                await asyncio.sleep(self.latency / raop.RATE)       # let the last second be heard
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
                self.latency = latency()
                s = raop.Session(c.load()["password"], self._lost, self.latency)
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


async def download(url, most=4 << 20):
    """A picture from the internet, or None."""
    if not url:
        return None
    try:
        async with ClientSession(timeout=ClientTimeout(total=10), headers=UA) as http, http.get(url) as r:
            d = b""
            while r.status == 200 and len(d) < most and (more := await r.content.read(1 << 16)):
                d += more
            return d if 0 < len(d) < most else None
    except (ClientError, OSError, asyncio.TimeoutError, ValueError):
        return None


def song(text):
    """Artist and title from what the station sends, usually 'Artist - Title'."""
    m = re.search(r'title="([^"]*)"', text)      # some networks send fields instead
    if m:
        a = re.search(r'artist="([^"]*)"', text)
        return a[1].strip() if a else "", m[1].strip()
    artist, dash, title = text.partition(" - ")
    return (artist.strip(), title.strip()) if dash else ("", text.strip())


plain = lambda s: re.sub(r"\W+", "", re.split(r"\s*[(\[]|\s+(?:feat|ft)\b", s, flags=re.I)[0].casefold())
covers = OrderedDict()


def pick_cover(found, artist, title):
    """The first result that really is this song, or None."""
    for x in found:
        a, t = plain(x.get("artistName", "")), plain(x.get("trackName", ""))
        if a and t and t == plain(title) and (a in plain(artist) or plain(artist) in a) and x.get("artworkUrl100"):
            return x["artworkUrl100"].replace("100x100", "600x600")


async def find_cover(artist, title):
    """Asks the public search of the iTunes Store, with only the artist and title."""
    key = plain(artist), plain(title)
    if not all(key):
        return None
    if key not in covers:
        try:
            async with ClientSession(timeout=ClientTimeout(total=8), headers=UA) as http, http.get(
                    "https://itunes.apple.com/search", params={"term": f"{artist} {title}", "media": "music", "entity": "song", "limit": "10"}) as r:
                if r.status != 200:
                    return None
                found = (await r.json(content_type=None)).get("results", [])
        except (ClientError, OSError, asyncio.TimeoutError, ValueError):
            return None
        covers[key] = await download(pick_cover(found, artist, title))
        while len(covers) > 30:
            covers.popitem(last=False)
    return covers[key]


KINDS = b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF"


async def to_logo(data):
    """Any picture as a JPEG of at most 400 pixels, on white if it is transparent. None if it is not a picture."""
    if not data or not data.startswith((*KINDS, b"\0\0\1\0")):
        return None
    return await out_of("ffmpeg", "-v", "quiet", "-protocol_whitelist", "pipe", *(["-f", "ico"] if data[:4] == b"\0\0\1\0" else []), "-i", "pipe:0", "-filter_complex",
                        "[0:v:0]scale='min(400,iw)':'min(400,ih)':force_original_aspect_ratio=decrease,format=rgba,split[a][b];"
                        "[a]drawbox=c=white:replace=1:t=fill[c];[c][b]overlay=format=auto,format=yuvj420p",
                        "-frames:v", "1", "-c:v", "mjpeg", "-q:v", "3", "-f", "image2pipe", "-", data=data) or None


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
        self.version = 0
        try:
            self.list = json.loads(c._read(STATIONS))
        except ValueError:
            self.list = []

    def save(self):
        c.write_atomic(STATIONS, json.dumps(self.list, indent=1, ensure_ascii=False), 0o644)
        self.changed()

    def changed(self):
        self.version += 1
        player.touch()

    @staticmethod
    def file(url):
        return f"{LOGOS}/{hashlib.sha1(url.encode()).hexdigest()[:16]}.jpg"

    def logo(self, url):
        try:
            with open(self.file(url), "rb") as f:
                return f.read()
        except OSError:
            return None

    def view(self):
        def stamp(url):
            try:
                return os.stat(self.file(url)).st_mtime_ns // 10**6
            except OSError:
                return 0
        return [{**s, "id": self.file(s["url"])[-20:-4], "logo": stamp(s["url"])} for s in self.list]

    def find(self, url):
        s = next((s for s in self.list if s["url"] == url), None)
        if not s:
            raise c.Invalid("This station is no longer in your list")
        return s

    def set_logo(self, url, data):
        p = self.file(url)
        if data:
            os.makedirs(LOGOS, exist_ok=True)
            with open(p + ".new", "wb") as f:
                f.write(data)
            os.replace(p + ".new", p)
        elif os.path.exists(p):
            os.unlink(p)
        self.changed()

    async def fetch_logos(self, which=None):
        """Gets logos that are not there yet; the card is only written when one is found."""
        for s in list(which or self.list):
            if s.get("icon") and not os.path.exists(self.file(s["url"])):
                data = await to_logo(await download(s["icon"]))
                if data and s in self.list:
                    self.set_logo(s["url"], data)


def background(coro):
    t = asyncio.create_task(coro)
    running.add(t)
    t.add_done_callback(running.discard)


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
            raise c.Invalid("The station directory cannot be reached. Is the player connected to the internet?")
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
options = {"covers": True}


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
    return web.json_response({**await disk(listing, path), "own": bool(own.stamp(path)), "covers": own.version()})


@routes.get("/stations")
async def get_stations(req):
    return web.json_response(stations.view())


@routes.post("/stations")
async def add_station(req):
    s = station(await req.json())
    if len(stations.list) >= 200:
        raise c.Invalid("Your list is full")
    if all(x["url"] != s["url"] for x in stations.list):
        stations.list.append(s)
        stations.save()
        background(stations.fetch_logos([s]))
    return web.json_response(stations.view())


@routes.post("/stations/{action:remove|rename|order}")
async def edit_station(req):
    d, a = await req.json(), req.match_info["action"]
    if a == "order":
        place = {u: i for i, u in enumerate(d["urls"])}
        stations.list.sort(key=lambda s: place.get(s["url"], len(place)))
    elif a == "rename":
        name = str(d["name"]).strip()[:100]
        if not name:
            raise c.Invalid("Enter a name")
        stations.find(d["url"])["name"] = name
    else:
        stations.list.remove(stations.find(d["url"]))
        stations.set_logo(d["url"], None)
    stations.save()
    return web.json_response(stations.view())


@routes.post("/stations/logo")
async def set_logo(req):
    """The picture itself as body, or its address in 'from'. Neither: back to no logo."""
    url, source = stations.find(req.query["url"])["url"], req.query.get("from")
    data = await download(web_url(source)) if source else await req.read()
    if source and not data:
        raise c.Invalid("There is no picture at this address")
    logo = await to_logo(data)
    if data and not logo:
        raise c.Invalid("This is not a picture that can be used. Choose a JPEG, PNG, GIF or WebP file.")
    stations.set_logo(url, logo)
    return web.json_response(stations.view())


@routes.get("/stations/logo/{id:[0-9a-f]{16}}")
async def get_logo(req):
    p = f"{LOGOS}/{req.match_info['id']}.jpg"
    if not os.path.exists(p):
        raise web.HTTPNotFound()
    return web.FileResponse(p)


@routes.post("/restore")
async def restore(req):
    """From a backup. Logos and covers are already in place."""
    global own
    d = await req.json()
    if isinstance(d.get("stations"), list):
        new = []
        for s in d["stations"][:200]:
            try:
                s = station(s)
            except (c.Invalid, AttributeError, ValueError):
                continue
            if all(x["url"] != s["url"] for x in new):
                new.append(s)
        if new != stations.list:
            stations.list = new
            stations.save()
    if isinstance(d.get("options"), dict) and bool(d["options"].get("covers", True)) != options["covers"]:
        options["covers"] = not options["covers"]
        c.write_atomic(OPTIONS, json.dumps(options), 0o644)
    own = Own()
    small.clear()
    stations.changed()
    index.changed()
    background(stations.fetch_logos())
    return web.json_response({"ok": True})


@routes.get("/options")
async def get_options(req):
    return web.json_response(options)


@routes.post("/options")
async def set_options(req):
    options["covers"] = bool((await req.json())["covers"])
    c.write_atomic(OPTIONS, json.dumps(options), 0o644)
    return web.json_response(options)


async def square(data, size):
    return await out_of("ffmpeg", "-v", "quiet", "-protocol_whitelist", "pipe", "-i", "pipe:0", "-vf",
                        f"scale={size}:{size}:force_original_aspect_ratio=increase,crop={size}:{size},format=yuvj420p",
                        "-frames:v", "1", "-c:v", "mjpeg", "-q:v", "4", "-f", "image2pipe", "-", data=data)


# Covers while browsing folders, and large ones; only in RAM
small, busy = OrderedDict(), asyncio.Semaphore(2)


def first_song(rel, depth=2):
    """A song to take the cover of this folder from; if it only has folders, from one of those."""
    l = listing(rel)
    if l["files"]:
        return f"{inside(rel)}/{l['files'][0]}"
    for d in l["dirs"][:3] if depth else []:
        if p := first_song(f"{rel}/{d}", depth - 1):
            return p


@routes.get("/cover")
async def folder_cover(req):
    rel = req.query["path"]
    if data := own.read(rel):
        return web.Response(body=data, content_type="image/jpeg")
    size = 800 if req.query.get("big") else 320
    if (rel, size) not in small:
        async with busy:
            song_file = await disk(first_song, rel)
            data = (own.read(folder_of(song_file)) or await cover(song_file)) if song_file else None
            small[rel, size] = data and picture(data) and await square(data, size)
        while len(small) > 200:
            small.popitem(last=False)
    if not small[rel, size]:
        raise web.HTTPNotFound()
    return web.Response(body=small[rel, size], content_type="image/jpeg")


@routes.post("/cover")
async def set_cover(req):
    """The picture as body. No body: back to the cover of the files."""
    rel, data = req.query["path"], await req.read()
    if not (await disk(listing, rel))["files"]:
        raise c.Invalid("There is no music in this folder")
    if data:
        data = data.startswith(KINDS) and await square(data, 800)
        if not data:
            raise c.Invalid("This is not a picture that can be used. Choose a JPEG, PNG, GIF or WebP file.")
    own.set(rel, data)
    small.clear()
    path = player.view().get("path")
    if player.kind == "files" and path and os.path.dirname(path) == rel:
        art = data or await cover(inside(path))
        player.art = (f"m{time.time_ns():x}", art) if art and picture(art) else None
    index.changed()
    return web.json_response({"ok": True})


@routes.get("/album")
async def album(req):
    """Titles of the songs in a folder, in the order of the files."""
    rel, limit = req.query["path"], asyncio.Semaphore(3)
    files = (await disk(listing, rel))["files"][:200]

    async def one(f):
        async with limit:
            return {"file": f, **(await tags(f"{inside(rel)}/{f}") or {})}
    key = rel, tuple(files)
    if key not in albums:
        albums[key] = await asyncio.gather(*map(one, files))
        while len(albums) > 30:
            albums.popitem(last=False)
    return web.json_response(albums[key])


albums = OrderedDict()


def split_name(parts):
    """Album and artist from the folders below the disk or share: usually Artist/Album."""
    if len(parts) > 1 and (m := re.fullmatch(r"(?:cd|dis[ck])[ ._-]*(\d+)\b.*", parts[-1], re.I)):
        name, artist = split_name(parts[:-1])
        return f"{name} (CD {int(m[1])})", artist
    if len(parts) > 1:
        return parts[-1], parts[-2]
    artist, dash, name = parts[0].partition(" - ")
    return (name, artist) if dash else (parts[0], "")


def fold(s):
    """For searching: without capitals and accents, so that bjork finds Björk."""
    return "".join(x for x in unicodedata.normalize("NFKD", s) if not unicodedata.combining(x)).casefold()


def song_list(found):
    """All songs in the remembered albums, by title, with the text to search in."""
    out = []
    for a in found:
        about = fold(f"{a['artist']} {a['name']}")
        for f in a.get("songs", []):
            name = os.path.splitext(f)[0]
            title = re.sub(r"^\d{1,3}[ ._-]+(?=\S)", "", name)      # without the track number
            out.append((fold(name), about, {"path": f"{a['path']}/{f}", "title": title, "artist": a["artist"], "album": a["name"]}))
    return sorted(out, key=lambda x: (natural(x[2]["title"]), natural(x[2]["artist"])))


def find_songs(songs, q, most=100):
    """Every word must be in the title, artist or album, and at least one in the title: albums are found separately."""
    words = fold(q).split()
    hits = [s for name, about, s in songs if all(w in name or w in about for w in words) and any(w in name for w in words)]
    return {"count": len(hits), "songs": hits[:most]}


def library_file(place):
    return f"{LIBRARY}/{hashlib.sha1(place.encode()).hexdigest()[:16]}.json"


def read_library(place):
    """What scan.py remembered of this disk or share."""
    try:
        d = json.loads(c._read(library_file(place)))
        return d if isinstance(d["albums"], list) else None
    except (ValueError, KeyError, TypeError):
        return None


def identity(place):
    """Tells disks with the same name apart, and shares."""
    if place == "nas":
        with open("/proc/self/mounts") as f:
            return next((l.split()[0] for l in f if l.split()[1] == f"{ROOT}/nas"), "")
    return str(os.statvfs(inside(place)).f_blocks)


def folder_of(path):
    return os.path.relpath(os.path.dirname(path), ROOT)


class Own:
    """Covers the user chose. The disks are read-only, so these are on the SD card."""

    def __init__(self):
        try:
            self.stamps = {f[:-4]: os.stat(f"{OWN}/{f}").st_mtime_ns // 10**6 for f in os.listdir(OWN) if f.endswith(".jpg")}
        except OSError:
            self.stamps = {}

    @staticmethod
    def key(rel):
        return hashlib.sha1(rel.encode("utf-8", "replace")).hexdigest()[:20]

    def stamp(self, rel):
        return self.stamps.get(self.key(rel), 0)

    def version(self):
        """Different after every change, so that browsers get the new pictures."""
        return f"{len(self.stamps)}-{max(self.stamps.values(), default=0)}"

    def read(self, rel):
        if self.stamp(rel):
            try:
                with open(f"{OWN}/{self.key(rel)}.jpg", "rb") as f:
                    return f.read()
            except OSError:
                pass

    def set(self, rel, data):
        p = f"{OWN}/{self.key(rel)}.jpg"
        if data:
            os.makedirs(OWN, exist_ok=True)
            with open(p + ".new", "wb") as f:
                f.write(data)
            os.replace(p + ".new", p)
            self.stamps[self.key(rel)] = time.time_ns() // 10**6
        else:
            if os.path.exists(p):
                os.unlink(p)
            self.stamps.pop(self.key(rel), None)


own = Own()


class Index:
    """The albums on the connected disks and the share. They are remembered on the SD card; scan.py only runs for
    a disk that is new, when a scan was cut off, or when the user asks for it."""

    def __init__(self):
        self.version, self.found, self.want, self.task, self.sorted = 0, {}, [], None, (None, [])
        self.songs = None, []
        self.state, self.shown, self.problem = {}, 0.0, ""

    def view(self, brief=False):
        out = {"scanning": bool(self.task and not self.task.done()), **self.state, "problem": self.problem,
               "at": min((d["at"] for d in self.found.values()), default=0)}
        if not brief:
            if self.sorted[0] != self.version:
                every = [a for d in self.found.values() for a in d["albums"]]
                every.sort(key=lambda a: (natural(a["artist"] or a["name"]), natural(a["name"])))
                self.sorted = self.version, [{**{k: a[k] for k in ("path", "name", "artist")}, "cover": a["cover"] and a["id"], "own": own.stamp(a["path"])} for a in every]
            out["albums"] = self.sorted[1]
        return out

    async def search(self, q):
        """In a thread, because a large collection takes a moment and the music must not wait."""
        if self.songs[0] != self.version:
            version, found = self.version, [a for d in self.found.values() for a in d["albums"]]
            self.songs = version, await asyncio.to_thread(song_list, found)
        return await asyncio.to_thread(find_songs, self.songs[1], q)

    def changed(self):
        self.version += 1
        self.shown = time.monotonic()
        player.touch()

    async def follow(self):
        """After disks were connected or taken out."""
        now = [p["path"] for p in player.sources]
        self.found = {k: v for k, v in self.found.items() if k in now}
        for p in now:
            if p not in self.found:
                d = await asyncio.to_thread(read_library, p)
                try:
                    same = d and d["id"] == await disk(identity, p)
                except c.Invalid:
                    same = d
                if same:
                    self.found[p] = d
                if not same or not d["complete"] or any("songs" not in a for a in d["albums"]):     # remembered by an older version
                    self.scan([p])
        self.changed()

    def scan(self, which):
        self.want += [p for p in which if p not in self.want]
        if self.want and (not self.task or self.task.done()):
            self.problem = ""
            self.task = asyncio.create_task(self._run())

    async def _run(self):
        while self.want:
            path = self.want.pop(0)
            place = next((p for p in player.sources if p["path"] == path), None)
            if place:
                self.state = {"place": place["name"], "count": 0, "done": 0, "total": 0}
                try:
                    if not await self._scan(path, place["name"]):
                        self.problem = f"Scanning {place['name']} did not finish. Your earlier albums were kept."
                except (OSError, c.Invalid) as e:
                    log.warning("scan: %s", e)
        self.state = {}
        asyncio.get_running_loop().call_soon(self.changed)

    async def _scan(self, path, name):
        p = await asyncio.create_subprocess_exec("ionice", "-c", "3", f"{c.LIB}/scan.py", path, name, await disk(identity, path),
                                                 stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE)
        albums = {}
        async for line in p.stdout:
            m = json.loads(line)
            if "albums" in m:
                self.state["count"] = m["albums"]
            elif "saved" in m:
                if d := await asyncio.to_thread(read_library, path):
                    self.found[path], albums = d, {a["id"]: a for a in d["albums"]}
                    self.state["count"] = len(albums)
                    self.changed()
            elif "done" in m:
                self.state.update(done=m["done"], total=m["total"])
                if m["id"] in albums:
                    albums[m["id"]]["cover"] = m["cover"]
                if time.monotonic() - self.shown > 6:
                    self.changed()
        return await p.wait() == 0


index = Index()


@routes.get("/albums")
async def get_albums(req):
    return web.json_response(index.view(bool(req.query.get("status"))))


@routes.get("/songs")
async def get_songs(req):
    q = req.query.get("q", "").strip()[:100]
    return web.json_response(await index.search(q) if q else {"count": 0, "songs": []})


@routes.post("/albums/scan")
async def scan_albums(req):
    index.scan([p["path"] for p in player.sources])
    return web.json_response(index.view(True))


@routes.get("/search")
async def find(req):
    q = req.query.get("q", "").strip()[:100]
    if len(q) < 2:
        raise c.Invalid("Enter at least two letters")
    return web.json_response(await search(q))


async def watch():
    """Follows disks, and restarts with new code after an update once nothing is playing."""
    stamp = lambda: [os.stat(f"{c.LIB}/{f}").st_mtime_ns for f in ("media.py", "raop.py", "common.py", "scan.py")]
    began = stamp()
    while True:
        await asyncio.sleep(3)
        now = places()
        if now != player.sources:
            player.sources = now
            small.clear(), albums.clear()      # another disk may have the same name
            background(index.follow())
            player.touch()
        if not player.kind and stamp() != began:
            log.info("updated, restarting")
            os.kill(os.getpid(), signal.SIGTERM)
            return


async def start(app):
    global player, stations
    stations, player = Stations(), Player()
    player.sources = places()
    try:
        options.update(json.loads(c._read(OPTIONS)))
    except ValueError:
        pass
    background(stations.fetch_logos())
    background(index.follow())
    app["watch"] = asyncio.create_task(watch())


async def stop(app):
    app["watch"].cancel()
    player.changed.set()
    await player.halt("Stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    app = web.Application(middlewares=[errors], client_max_size=12 << 20)
    app.add_routes(routes)
    app.on_startup.append(start)
    app.on_shutdown.append(stop)
    web.run_app(app, path=f"{RUN}/socket", access_log=None, shutdown_timeout=1, print=None)
