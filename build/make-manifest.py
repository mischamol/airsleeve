#!/usr/bin/env python3
"""Creates an Imager manifest next to the image, so that Raspberry Pi Imager 2.x offers its settings (wifi, SSH, user).
   make-manifest.py IMAGE.img.xz [BASE_URL]   (without a URL it points to the local file)"""
import datetime, hashlib, json, lzma, pathlib, sys

p = pathlib.Path(sys.argv[1]).resolve()
h, n = hashlib.sha256(), 0
with lzma.open(p) as f:
    while b := f.read(1 << 22):
        h.update(b); n += len(b)
url = f"{sys.argv[2].rstrip('/')}/{p.name}" if len(sys.argv) > 2 else p.as_uri()
hx = hashlib.sha256(p.read_bytes()).hexdigest()
dev = lambda name, tag, desc: {"name": name, "tags": [tag], "icon": f"https://downloads.raspberrypi.com/imager/icons/RPi_{name[-1]}.png", "description": desc, "matching_type": "exclusive", "capabilities": []}
out = p.with_name("airsleeve.rpi-imager-manifest")
out.write_text(json.dumps({
    "imager": {"devices": [dev("Raspberry Pi 5", "pi5-64bit", "Pi 5, 500 and Compute Module 5"), dev("Raspberry Pi 4", "pi4-64bit", "Pi 4, 400 and Compute Module 4")]},
    "os_list": [{"name": "AirSleeve", "description": "AirPlay 2 player with web GUI and touchscreen support", "icon": "https://downloads.raspberrypi.com/raspios_armhf/Raspberry_Pi_OS_(32-bit).png", "url": url,
                 "extract_size": n, "extract_sha256": h.hexdigest(), "image_download_size": p.stat().st_size, "image_download_sha256": hx,
                 "release_date": datetime.date.today().isoformat(), "init_format": "cloudinit-rpi", "devices": ["pi5-64bit", "pi4-64bit"], "capabilities": []}]}, indent=1))
p.with_name(p.name + ".sha256").write_text(f"{hx}  {p.name}\n")
print(out)
