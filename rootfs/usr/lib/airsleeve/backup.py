"""One zip file with everything the user set up, to download and to put back.

Passwords are left out: anyone on the network can download this file, and people store it anywhere.
Everything in a backup is checked again when it is put back, because the file may have been changed or damaged."""
import json, os, re, time, zipfile, zlib
import common as c

FORMAT = 1
PLAIN = {"radio.json": "stations", "music.json": "options"}
FOLDERS = {"ir": c.IR_NAME, "logos": re.compile(r"[0-9a-f]{16}\.jpg"), "covers": re.compile(r"[0-9a-f]{20}\.jpg")}
MOST_FILE, MOST_ALL = 32 << 20, 400 << 20


def write(path, extra):
    """extra: what is not in a file of ours, such as the HAT."""
    settings = {k: v for k, v in c.load().items() if k != "password" and v != c.BY_KEY[k]["default"]}
    about = {"airsleeve": FORMAT, "version": c._read("/etc/airsleeve-release"), "at": int(time.time()), "settings": settings, **extra}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("airsleeve.json", json.dumps(about, indent=1, ensure_ascii=False))
        for name in PLAIN:
            if os.path.exists(f"{c.STATE}/{name}"):
                z.write(f"{c.STATE}/{name}", name)
        for d, ok in FOLDERS.items():
            for f in sorted(os.listdir(f"{c.STATE}/{d}")) if os.path.isdir(f"{c.STATE}/{d}") else []:
                if ok.fullmatch(f):
                    z.write(f"{c.STATE}/{d}/{f}", f"{d}/{f}")


def read(path):
    """The checked contents: the description, and the files as {(folder, name): bytes}."""
    wrong = c.Invalid("This is not a backup of AirSleeve, or it is damaged")
    try:
        with zipfile.ZipFile(path) as z:
            infos = {i.filename: i for i in z.infolist() if not i.is_dir()}
            if len(infos) > 20000 or sum(i.file_size for i in infos.values()) > MOST_ALL or any(i.file_size > MOST_FILE for i in infos.values()):
                raise c.Invalid("This backup is too large")
            about = json.loads(z.read("airsleeve.json"))
            if not isinstance(about, dict) or not isinstance(about.get("settings"), dict) or not isinstance(about.get("airsleeve"), int):
                raise wrong
            if about["airsleeve"] > FORMAT:
                raise c.Invalid("This backup was made by a newer version. Update AirSleeve first.")
            files = {}
            for name in infos:
                d, slash, f = name.partition("/")
                if slash and d in FOLDERS and FOLDERS[d].fullmatch(f):
                    data = z.read(name)
                    if d == "ir" or data[:2] == b"\xff\xd8":
                        files[d, f] = data
            for name, key in PLAIN.items():
                about[key] = json.loads(z.read(name)) if name in infos else None
    except (zipfile.BadZipFile, KeyError, ValueError, OSError, EOFError, RuntimeError, NotImplementedError, zlib.error) as e:
        raise e if isinstance(e, c.Invalid) else wrong
    return about, files


def settings(about, now):
    """The settings of the backup, with the defaults for what it does not name. What this version does not know is skipped."""
    out = {s["key"]: s["default"] for s in c.SCHEMA}
    for k, v in about["settings"].items():
        try:
            out[k] = c.validate(k, v)
        except c.Invalid:
            pass
    return {**out, "password": now["password"]}


def put(d, name, data):
    """Returns whether the file is different from the one that was there. Nothing is written if it is the same."""
    p = f"{c.STATE}/{d}/{name}"
    try:
        with open(p, "rb") as f:
            if f.read() == data:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".new", "wb") as f:
        f.write(data)
    os.replace(p + ".new", p)
    return True
