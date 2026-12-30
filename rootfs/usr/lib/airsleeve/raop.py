"""A small AirPlay 1 sender. Plays PCM to shairport-sync on this same device, so that radio and files
go through the same volume, convolution and loudness as AirPlay does.

shairport-sync also accepts AirPlay 1 while AirPlay 2 is on. An AirPlay 2 sender cannot be used here:
it would need the PTP ports that nqptp already has."""
import asyncio, hashlib, random, re, socket, struct, time

RATE, FRAMES = 44100, 352           # 16 bit stereo, frames per packet
PACKET = FRAMES * 4
LATENCY = RATE                      # sound comes out one second after it was sent


class Refused(Exception):
    """shairport-sync cannot be reached or does not accept us; the message is shown to the user."""


def ntp(at=None):
    """Our own clock for shairport-sync to follow. Monotonic, so setting the time at boot does not disturb it."""
    t = time.monotonic_ns() if at is None else int(at * 1e9)
    return struct.pack(">II", t // 10**9 + 1, (t % 10**9 << 32) // 10**9)


class Session(asyncio.DatagramProtocol):
    """One connection. Calls on_lost when shairport-sync ends it, for example because a phone takes over."""

    def __init__(self, password, on_lost, latency=LATENCY):
        self.password, self.on_lost, self.latency = password, on_lost, latency
        self.seq, self.rtp = random.randrange(1 << 16), random.randrange(1 << 32)
        self.cseq, self.auth, self.closed, self.first = 0, None, False, True
        self.url = f"rtsp://127.0.0.1/{random.randrange(1 << 32)}"
        self.replies, self.writer, self.reading, self.udp = asyncio.Queue(), None, None, []
        self.sent, self.lock = {}, asyncio.Lock()

    # -- RTSP --
    async def open(self):
        for port in (7000, 5000):   # AirPlay 2 and classic
            try:
                reader, self.writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 3)
                break
            except (OSError, asyncio.TimeoutError):
                continue
        else:
            raise Refused("AirPlay is not running. Check under Settings > Output that an audio device is selected.")
        self.reading = asyncio.create_task(self._read(reader))
        loop = asyncio.get_running_loop()
        for _ in range(3):          # control, timing, audio
            t, _p = await loop.create_datagram_endpoint(lambda: self, local_addr=("127.0.0.1", 0))
            t.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 18)
            self.udp.append(t)
        control, timing = (t.get_extra_info("sockname")[1] for t in self.udp[:2])
        sdp = (f"v=0\r\no=iTunes {random.randrange(1 << 32)} 0 IN IP4 127.0.0.1\r\ns=iTunes\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\n"
               f"m=audio 0 RTP/AVP 96\r\na=rtpmap:96 L16/44100/2\r\n")
        try:
            await self.request("ANNOUNCE", {"Content-Type": "application/sdp"}, sdp)
            h = await self.request("SETUP", {"Transport": f"RTP/AVP/UDP;unicast;interleaved=0-1;mode=record;control_port={control};timing_port={timing}"})
            port = lambda n: int(re.search(rf"{n}=(\d+)", h["transport"])[1])
            self.control, self.audio = ("127.0.0.1", port("control_port")), ("127.0.0.1", port("server_port"))
            await self.request("RECORD", {"Range": "npt=0-", "RTP-Info": f"seq={self.seq};rtptime={self.rtp}"})
        except (KeyError, TypeError):
            raise Refused("AirPlay gave an unexpected answer")

    async def _read(self, reader):
        try:
            while True:
                head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
                h = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in head[1:] if l)}
                await reader.readexactly(int(h.get("content-length", 0)))
                self.replies.put_nowait((int(head[0].split()[1]), h))
        except (asyncio.IncompleteReadError, OSError, ValueError, IndexError):
            self.replies.put_nowait(None)
            if not self.closed:
                self.on_lost(self)

    async def request(self, *args):
        async with self.lock:       # answers come in the order of the requests
            return await self._request(*args)

    async def volume(self, db):
        """In AirPlay terms: -30 to 0, or -144 for silence."""
        await self.request("SET_PARAMETER", {"Content-Type": "text/parameters"}, f"volume: {db:.6f}\r\n")

    async def _request(self, method, headers=None, body="", again=True):
        self.cseq += 1
        h = {"CSeq": self.cseq, "User-Agent": "AirSleeve/1.0", "X-Apple-Client-Name": "AirSleeve", "Session": 1, **(headers or {})}
        if self.auth:
            md5 = lambda s: hashlib.md5(s.encode()).hexdigest()
            realm, nonce = self.auth
            answer = md5(f"{md5(f'iTunes:{realm}:{self.password}')}:{nonce}:{md5(f'{method}:{self.url}')}")
            h["Authorization"] = f'Digest username="iTunes", realm="{realm}", nonce="{nonce}", uri="{self.url}", response="{answer}"'
        if body:
            h["Content-Length"] = len(body)
        try:
            self.writer.write((f"{method} {self.url} RTSP/1.0\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n" + body).encode())
            reply = await asyncio.wait_for(self.replies.get(), 5)
        except (OSError, asyncio.TimeoutError):
            reply = None
        if not reply:
            raise Refused("AirPlay does not respond")
        code, rh = reply
        if code == 401 and again:
            get = lambda n: (re.search(rf'{n}="([^"]*)"', rh.get("www-authenticate", "")) or ["", ""])[1]
            self.auth = get("realm"), get("nonce")
            return await self._request(method, headers, body, again=False)
        if code == 401:
            raise Refused("The AirPlay password was changed. Restart AirPlay first.")
        if code != 200:
            raise Refused(f"AirPlay refused the music ({code}). Check that the protocol is not set to AirPlay 2 only.")
        return rh

    # -- UDP --
    def datagram_received(self, d, addr):
        if len(d) >= 32 and d[1] == 0xD2:     # shairport-sync asks for our time
            now = ntp()
            self.udp[1].sendto(b"\x80\xd3" + d[2:4] + bytes(4) + d[24:32] + now + ntp(), addr)
        elif len(d) >= 8 and d[1] == 0xD5:    # a lost packet
            seq, n = struct.unpack(">HH", d[4:8])
            for i in range(min(n, 64)):
                p = self.sent.get((seq + i) & 0xFFFF)
                if p:
                    self.udp[0].sendto(b"\x80\xd6\x00\x01" + p, addr)

    def sync(self, at):
        """Says that the next frame belongs to this moment, and is to be heard after our latency."""
        self.udp[0].sendto(bytes([0x90 if self.first else 0x80, 0xD4, 0, 4]) + struct.pack(">I", (self.rtp - self.latency) & 0xFFFFFFFF)
                           + ntp(at) + struct.pack(">I", self.rtp), self.control)

    def send(self, pcm):
        p = struct.pack(">BBHII", 0x80, 0xE0 if self.first else 0x60, self.seq, self.rtp, 0x41534C56) + pcm
        self.udp[2].sendto(p, self.audio)
        self.first = False
        self.sent[self.seq] = p
        self.sent.pop((self.seq - 256) & 0xFFFF, None)
        self.seq, self.rtp = (self.seq + 1) & 0xFFFF, (self.rtp + FRAMES) & 0xFFFFFFFF

    async def flush(self):
        """Drops what was sent but not heard yet."""
        await self.request("FLUSH", {"RTP-Info": f"seq={self.seq};rtptime={self.rtp}"})
        self.first = True

    async def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self.udp and self.writer and not self.writer.is_closing():
                await self.flush()
                await self.request("TEARDOWN")
        except Refused:
            pass
        for t in self.udp:
            t.close()
        if self.reading:
            self.reading.cancel()
        if self.writer:
            self.writer.close()
