#!/usr/bin/python3
"""Logo on the local screen while the Raspberry Pi starts and shuts down.
  splash.py start   from early in the boot until the kiosk takes over
  splash.py ready   just before the kiosk stops: puts the picture behind it, for the moment it is gone
  splash.py stop    when the system really goes off; does nothing if only this service is stopped
  splash.py console gives the screen back to the login prompt
Draws in the framebuffer, because there is no desktop or browser yet. The text console is taken off the
screen, so that nothing else ever draws there. cover.py keeps the same picture on top of the
browser until that is ready."""
import array, glob, os, struct, subprocess, sys, time, zlib
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

FB, SYS = "/dev/fb0", "/sys/class/graphics/fb0"
BG, TRACK, ACCENT = 0x121110, 0x35312D, 0xF0A868
CAPTIONS = ("start", "stop", "restart")
SIZES = (300, 480, 640)
GOING = "/run/airsleeve-going"
FULL = 0.9                  # the browser is the last part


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


class Framebuffer:
    """The screen itself. Early in the boot the driver of the firmware is replaced by the real one, so this
    looks every time whether it is still the same."""

    def __init__(self, caption, turn):
        self.caption, self.turn, self.key, self.fd = caption, turn, None, None

    def find(self):
        text_console(False)     # a new driver brings the text console back
        try:
            key = os.path.realpath(SYS), os.stat(FB).st_ctime_ns, *(c._read(f"{SYS}/{f}") for f in ("name", "virtual_size", "bits_per_pixel", "stride"))
            if key == self.key:
                return True
            w, h = map(int, key[3].split(","))
            bits, self.stride = int(key[4]), int(key[5])
            if bits not in (16, 32):
                return False
            if self.turn in ("90", "270"):
                w, h = h, w
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            self.fd = os.open(FB, os.O_RDWR)
            self.screen, self.key = Screen(w, h, self.caption, bits, self.turn), key
            return True
        except (OSError, ValueError):
            self.key = None
            return False

    def draw(self, part):
        if not self.find():
            return False
        self.screen.progress(part)
        try:
            os.lseek(self.fd, 0, os.SEEK_SET)
            os.write(self.fd, b"".join(r.tobytes().ljust(self.stride, b"\0") for r in self.screen.panel()))
        except OSError:
            self.key = None
            return False
        return True


def text_console(on):
    """Takes the text console off the screen, or puts it back."""
    for d in glob.glob("/sys/class/vtconsole/vtcon*"):
        if "frame buffer" in c._read(f"{d}/name") and c._read(f"{d}/bind") != str(int(on)):
            try:
                with open(f"{d}/bind", "w") as f:
                    f.write(str(int(on)))
            except OSError as e:
                print("console:", e)


def states(*units):
    r = subprocess.run(["systemctl", "is-active", *units], stdout=subprocess.PIPE, text=True)
    return r.stdout.split()


def start(v):
    fb, began, part = Framebuffer("start", v["kiosk_rotation"]), time.monotonic(), 0.0
    while (t := time.monotonic() - began) < 90:
        *ready, kiosk = states("airsleeve-media", "shairport-sync", "airsleeve", "airsleeve-kiosk")
        part = min(FULL, max(part, 0.05 + 0.45 * t / (t + 6) + 0.13 * ready.count("active")))
        up = fb.draw(FULL if kiosk == "active" else part)
        if kiosk == "active" and (up or t > 30):
            return
        time.sleep(0.15 if up else 0.05)
    text_console(True)          # no kiosk: show the login prompt


def going():
    """What the system is doing: 'stop', 'restart' or None."""
    jobs = subprocess.run(["systemctl", "list-jobs", "--no-legend"], stdout=subprocess.PIPE, text=True).stdout
    return "restart" if "reboot.target" in jobs else "stop" if "poweroff.target" in jobs or "halt.target" in jobs else None


def ready(v):
    caption = going() or c._read(GOING)     # the helper says it in advance
    Framebuffer(caption or "start", v["kiosk_rotation"]).draw(0 if caption else FULL)
    # Closing one by one, first the browser and then labwc, would show a black screen in between.
    subprocess.run(["pkill", "-KILL", "-u", "kiosk", "-x", "labwc"])


def stop(v):
    if not (caption := going()):
        return
    fb, began = Framebuffer(caption, v["kiosk_rotation"]), time.monotonic()
    while (t := (time.monotonic() - began) / 1.5) < 1:
        fb.draw(t)
        time.sleep(0.04)
    fb.draw(1)                  # stays until the power goes off


if __name__ == "__main__":
    settings, does = c.load(), {"start": start, "ready": ready, "stop": stop, "console": lambda v: text_console(True)}
    if len(sys.argv) != 2 or sys.argv[1] not in does:
        sys.exit(__doc__)
    if settings["kiosk_enabled"] or sys.argv[1] == "console":
        does[sys.argv[1]](settings)
