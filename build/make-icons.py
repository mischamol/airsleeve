#!/usr/bin/env python3
"""Makes the bookmark icons and the pictures of the start and shutdown screen from logo.svg and icon.svg.
Only needed after changing the logo. Run it as root on an AirSleeve system, which has Chromium, ffmpeg and the font:
   make-icons.py rootfs/usr/lib/airsleeve/web"""
import functools, http.server, os, subprocess, sys, tempfile, threading

WEB = os.path.abspath(sys.argv[1])
BG = "#121110"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def shoot(html, w, h, out, *how):
    """Page to a picture without filters or transparency, which splash.py can read by itself."""
    page = f"{WEB}/_page.html"
    with open(page, "w") as f:
        f.write(f"<!DOCTYPE html><meta charset=utf-8><style>*{{margin:0;box-sizing:border-box}}html,body{{background:{BG};overflow:hidden}}"
                f"body{{font-family:Inter,sans-serif;color:#f4efe9}}img{{display:block}}</style>{html}")
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["chromium", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={t}/p",
                        "--force-device-scale-factor=1", "--window-size=1200,1200", "--virtual-time-budget=3000", f"--screenshot={t}/a.png",
                        "http://localhost:8123/_page.html"], check=True, stderr=subprocess.DEVNULL)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{t}/a.png", "-vf", f"crop={w}:{h}:0:0,format=rgb24", "-frames:v", "1",
                        *(how or ("-pred", "none")), out], check=True)
    os.unlink(page)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 8123), functools.partial(Quiet, directory=WEB))
threading.Thread(target=server.serve_forever, daemon=True).start()
for size, name in ((180, "apple-touch-icon"), (192, "icon-192"), (512, "icon-512")):
    pad = size // 12            # phones round the corners off
    shoot(f'<img src="icon.svg" style="width:{size}px;height:{size}px;padding:{pad}px">', size, size, f"{WEB}/{name}.png", "-pred", "mixed")
shoot('<img src="icon.svg" width=48 height=48>', 48, 48, f"{WEB}/favicon.ico")
for size in (300, 480, 640):
    line = size // 6
    text = "".join(f'<p style="height:{line}px;line-height:{line}px;font-size:{size // 15}px;text-align:center;width:{size}px">{t}</p>'
                   for t in ("Starting AirSleeve", "Shutting down", "Restarting"))
    shoot(f'<img src="logo.svg" width={size} height={size}>{text}', size, size + 3 * line, f"{WEB}/splash-{size}.png")
