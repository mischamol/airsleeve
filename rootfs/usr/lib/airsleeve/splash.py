#!/usr/bin/python3
"""Logo on the local screen while the Raspberry Pi starts and shuts down.
  splash.py start   from early in the boot until the kiosk takes over
  splash.py stop    when the system really goes off; does nothing if only this service is stopped
Draws in the framebuffer, because there is no desktop or browser yet. kiosk uses the same picture as
background, so that the logo stays until the browser is there."""
import array, fcntl, os, struct, subprocess, sys, time, zlib
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

FB, SYS = "/dev/fb0", "/sys/class/graphics/fb0"
BG, TRACK, ACCENT = 0x121110, 0x35312D, 0xF0A868
CAPTIONS = ("start", "stop", "restart")
SIZES = (300, 480, 640)
KDSETMODE, KD_TEXT, KD_GRAPHICS = 0x4B3A, 0, 1
VT, KIOSK = 8, 7


def rgb565(p):
    return p >> 8 & 0xF800 | p >> 5 & 0x07E0 | p >> 3 & 0x1F


def picture(size, bits):
    """Pixels of web/splash-SIZE.png: the logo with the captions below it. The PNG has no filters or alpha,
    see build/make-icons.py, so zlib is all that is needed to read it."""
    with open(f"{c.LIB}/web/splash-{size}.png", "rb") as f:
        d = f.read()
    at, data = 8, b""
    while at < len(d):
        n, kind = struct.unpack(">I4s", d[at:at + 8])
        if kind == b"IHDR":
            w, h = struct.unpack(">II", d[at + 8:at + 16])
        elif kind == b"IDAT":
            data += d[at + 8:at + 8 + n]
        at += n + 12
    raw = zlib.decompress(data)
    rgb = b"".join(raw[y * (w * 3 + 1) + 1:(y + 1) * (w * 3 + 1)] for y in range(h))
    px = bytearray(w * h * 4)
    px[0::4], px[1::4], px[2::4] = rgb[2::3], rgb[1::3], rgb[0::3]
    out = array.array("I", bytes(px))
    return out if bits == 32 else array.array("H", map(rgb565, out))


class Screen:
    """A picture of w by h pixels, as you see it; 'turn' says how that lies on the panel."""

    def __init__(self, w, h, caption=None, bits=32, turn="normal"):
        self.w, self.h, self.bits, self.turn = w, h, bits, turn
        self.kind = "I" if bits == 32 else "H"
        self.color = (lambda p: p) if bits == 32 else rgb565
        self.px = array.array(self.kind, [self.color(BG)]) * (w * h)
        s = max((s for s in SIZES if s <= min(w, h) * 0.7), default=SIZES[0])
        if s > min(w, h):
            s = 0               # a tiny screen only gets the bar
        line, x, top = s // 6, (w - s) // 2, max(0, (h - s - s // 3) // 2)
        if s and top + s + line <= h:
            src = picture(s, bits)
            skip = (s + CAPTIONS.index(caption) * line) * s if caption else 0
            for y in range(s):
                self.px[(top + y) * w + x:(top + y) * w + x + s] = src[y * s:(y + 1) * s]
            for y in range(line if caption else 0):
                at = (top + s + y) * w + x
                self.px[at:at + s] = src[skip + y * s:skip + (y + 1) * s]
        self.bar = max(120, s * 2 // 3), max(4, s // 60), min(h - 12, top + s + line + s // 12)

    def progress(self, part):
        n, thick, top = self.bar
        done, x = int(n * min(1, max(0, part))), (self.w - n) // 2
        row = array.array(self.kind, [self.color(ACCENT)]) * done + array.array(self.kind, [self.color(TRACK)]) * (n - done)
        for y in range(top, top + thick):
            self.px[y * self.w + x:y * self.w + x + n] = row

    def panel(self):
        """Rows as the panel wants them."""
        w, h, px = self.w, self.h, self.px
        if self.turn == "180":
            px = px[::-1]
        if self.turn == "90":
            return [px[w - 1 - y::w] for y in range(w)]
        if self.turn == "270":
            return [px[(h - 1) * w + y::-w] for y in range(w)]
        return [px[y * w:(y + 1) * w] for y in range(h)]

    def png(self, path):
        """For the background of the kiosk; 32 bits only."""
        b = self.px.tobytes()
        rgb = bytearray(self.w * self.h * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = b[2::4], b[1::4], b[0::4]
        n = self.w * 3
        raw = b"".join(b"\0" + rgb[y * n:(y + 1) * n] for y in range(self.h))
        chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


class Framebuffer:
    def __init__(self, caption, turn):
        w, h = map(int, c._read(f"{SYS}/virtual_size").split(","))
        bits, self.stride = int(c._read(f"{SYS}/bits_per_pixel")), int(c._read(f"{SYS}/stride"))
        if bits not in (16, 32):
            sys.exit(f"{bits} bits per pixel is not supported")
        if turn in ("90", "270"):
            w, h = h, w
        self.screen, self.fd = Screen(w, h, caption, bits, turn), os.open(FB, os.O_RDWR)

    def draw(self, part):
        self.screen.progress(part)
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.write(self.fd, b"".join(r.tobytes().ljust(self.stride, b"\0") for r in self.screen.panel()))


def console(mode, vt=VT):
    """In graphics mode the kernel leaves the pixels alone."""
    try:
        fd = os.open(f"/dev/tty{vt}", os.O_RDWR | os.O_NOCTTY)
        fcntl.ioctl(fd, KDSETMODE, mode)
        os.close(fd)
    except OSError as e:
        print(f"tty{vt}: {e}")


def wait_for_screen(seconds):
    end = time.monotonic() + seconds
    while not (os.path.exists(FB) and c._read(f"{SYS}/stride")):
        if time.monotonic() > end:
            sys.exit(0)         # no screen connected
        time.sleep(0.1)


def show(vt):
    """Switches to a console. The kernel refuses to leave one that is in graphics mode."""
    now = c._read("/sys/class/tty/tty0/active").removeprefix("tty")
    if now != str(vt):
        console(KD_TEXT, now)
        subprocess.run(["timeout", "2", "chvt", str(vt)])
    console(KD_GRAPHICS, vt)


def states(*units):
    r = subprocess.run(["systemctl", "is-active", *units], stdout=subprocess.PIPE, text=True)
    return r.stdout.split()


def start(v):
    wait_for_screen(20)
    show(VT)
    fb, began, part = Framebuffer("start", v["kiosk_rotation"]), time.monotonic(), 0.0
    while time.monotonic() - began < 90:
        *ready, kiosk = states("airsleeve-media", "shairport-sync", "airsleeve", "airsleeve-kiosk")
        t = time.monotonic() - began
        part = max(part, 0.05 + 0.5 * t / (t + 6) + 0.13 * ready.count("active"))
        if kiosk in ("activating", "active"):
            show(KIOSK)         # its own console; without this it would wait for ours
            for _ in range(6):
                fb.draw(1)      # the switch cleared the screen
                time.sleep(0.1)
            return
        fb.draw(part)
        time.sleep(0.15)
    console(KD_TEXT)            # no kiosk: show the login prompt
    subprocess.run(["chvt", "1"])


def stop(v):
    jobs = subprocess.run(["systemctl", "list-jobs", "--no-legend"], stdout=subprocess.PIPE, text=True).stdout
    restart = "reboot.target" in jobs
    if not restart and "poweroff.target" not in jobs and "halt.target" not in jobs:
        return
    wait_for_screen(0)
    show(VT)
    fb, began = Framebuffer("restart" if restart else "stop", v["kiosk_rotation"]), time.monotonic()
    while (t := (time.monotonic() - began) / 1.5) < 1:
        fb.draw(t)
        time.sleep(0.04)
    fb.draw(1)                  # stays until the power goes off


if __name__ == "__main__":
    settings = c.load()
    if len(sys.argv) != 2 or sys.argv[1] not in ("start", "stop"):
        sys.exit(__doc__)
    if settings["kiosk_enabled"]:
        {"start": start, "stop": stop}[sys.argv[1]](settings)
