"""Keeps the logo of the start screen on top of the browser until the GUI is really there. Otherwise you see
black, white and empty pages while it loads. No program does this, so it talks to labwc in the Wayland protocol itself."""
import glob, json, mmap, os, select, socket, struct, time, urllib.request
import common as c, splash

OVERLAY, ALL_SIDES = 3, 15
SHOWN = "/run/airsleeve-kiosk/covered"


def text(s):
    b = s.encode() + b"\0"
    return struct.pack("I", len(b)) + b.ljust(-(-len(b) // 4) * 4, b"\0")


class Cover:
    def __init__(self, output, turned):
        self.output, self.turned = output, turned
        self.pictures = {}
        try:        # make the picture before there is anything to connect to
            w, h = map(int, c._read(f"{splash.SYS}/virtual_size").split(","))
            self.expected = (h, w) if turned else (w, h)
            self.picture(*self.expected)
        except ValueError:
            self.expected = None

    def picture(self, w, h):
        if (w, h) not in self.pictures:
            if self.turned and self.expected and (w, h) != self.expected:
                px = bytearray(struct.pack("I", splash.BG) * (w * h))       # still being turned
            else:
                s = splash.Screen(w, h, "start")
                s.progress(splash.FULL)
                px = bytearray(s.px.tobytes())
            px[3::4] = b"\xff" * (w * h)
            self.pictures[w, h] = px
        return self.pictures[w, h]

    # -- Protocol --
    def new(self):
        self.last += 1
        return self.last

    def send(self, obj, op, *args, fd=None):
        body = b"".join(a if isinstance(a, bytes) else struct.pack("I", a & 0xFFFFFFFF) for a in args)
        d = struct.pack("II", obj, (8 + len(body)) << 16 | op) + body
        if fd is None:
            self.sock.sendall(d)
        else:
            socket.send_fds(self.sock, [d], [fd])

    def bind(self, name, interface, version):
        n = self.new()
        self.send(self.registry, 0, name, text(interface), version, n)
        return n

    def events(self, timeout):
        """Handles what comes in; False if labwc is gone."""
        if not select.select([self.sock], [], [], timeout)[0]:
            return True
        d = self.sock.recv(65536)
        self.buf += d
        while len(self.buf) >= 8 and len(self.buf) >= (n := struct.unpack("II", self.buf[:8])[1] >> 16):
            obj, op = struct.unpack("II", self.buf[:8])
            self.event(obj, op & 0xFFFF, self.buf[8:n])
            self.buf = self.buf[n:]
        return bool(d)

    def event(self, obj, op, d):
        string = lambda at: d[at + 4:at + 3 + struct.unpack_from("I", d, at)[0]].decode()
        if obj == 1 and op == 0:
            raise OSError("labwc: " + string(8))
        if obj == self.registry and op == 0:
            name, interface = struct.unpack_from("I", d)[0], string(4)
            self.globals.append((name, interface, struct.unpack("I", d[-4:])[0]))
        elif obj == self.synced:
            self.synced = None
        elif obj in self.names and op == 4:
            self.names[obj] = string(0)
        elif obj == self.surface and op == 0:
            serial, w, h = struct.unpack("III", d)
            self.send(obj, 6, serial)
            self.show(w, h)
        elif obj == self.surface and op == 1:
            raise OSError("the screen is gone")

    def wait(self):
        self.synced = self.new()
        self.send(1, 0, self.synced)
        while self.synced:
            if not self.events(5):
                raise OSError("no answer")

    def show(self, w, h):
        px = self.picture(w, h)
        fd = os.memfd_create("cover")
        os.truncate(fd, len(px))
        with mmap.mmap(fd, len(px)) as m:
            m[:] = px
        pool, buffer = self.new(), self.new()
        self.send(self.shm, 0, pool, len(px), fd=fd)
        self.send(pool, 0, buffer, 0, w, h, w * 4, 0)      # with alpha: labwc keeps drawing the browser below it
        self.send(pool, 1)
        os.close(fd)
        self.send(self.area, 1, buffer, 0, 0)
        self.send(self.area, 2, 0, 0, w, h)
        self.send(self.area, 6)
        open(SHOWN, "w").close()

    def open(self, path):
        self.buf, self.last, self.globals, self.names, self.surface = b"", 1, [], {}, None
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(path)
        self.synced, self.registry = None, self.new()
        self.send(1, 1, self.registry)
        self.wait()
        ids = {i: self.bind(n, i, min(v, top)) for n, i, v in self.globals
               if (top := {"wl_compositor": 4, "wl_shm": 1, "zwlr_layer_shell_v1": 1}.get(i))}
        self.shm = ids["wl_shm"]
        for n, i, v in self.globals:
            if i == "wl_output" and v >= 4:
                self.names[self.bind(n, i, 4)] = ""
        self.wait()
        out = next((o for o, name in self.names.items() if name == self.output), 0)
        self.area, layer = self.new(), self.new()
        self.send(ids["wl_compositor"], 0, self.area)
        self.send(ids["zwlr_layer_shell_v1"], 0, layer, self.area, out, OVERLAY, text("cover"))
        self.surface = layer
        self.send(layer, 1, ALL_SIDES)
        self.send(layer, 2, -1)
        self.send(self.area, 6)


def ready(value=None):
    """Whether the browser shows the GUI; the page itself reports that."""
    req = urllib.request.Request("http://localhost/api/screen", None if value is None else json.dumps({"ready": value}).encode(),
                                 {"X-Requested-With": "airsleeve", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.load(r)["ready"]
    except (OSError, ValueError, KeyError):
        return False


def run(output, turned):
    cover, end = Cover(output, turned), time.monotonic() + 90
    ready(False)                # forget the previous browser
    while time.monotonic() < end:
        for p in glob.glob(os.environ["XDG_RUNTIME_DIR"] + "/wayland-?"):
            try:
                cover.open(p)
                break
            except OSError:     # left behind by a labwc that is gone
                pass
        else:
            time.sleep(0.01)
            continue
        break
    while time.monotonic() < end and not ready():
        if not cover.events(0.2):
            return
