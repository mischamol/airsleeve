#!/usr/bin/python3
"""Finds the albums on one disk or share, with their covers, and remembers them on the SD card.
  scan.py PLACE NAME ID
media.py starts this as a process of its own with the lowest priority, so that music and GUI never wait for it.
Folders that did not change keep the cover they have. Progress goes to stdout, one line of JSON at a time."""
import asyncio, hashlib, json, os, stat, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c, media

IMAGES = (".jpg", ".jpeg", ".png")


def say(**k):
    print(json.dumps(k), flush=True)


def folders(root):
    """Every folder with music: its path below root, its songs and a fingerprint of its music and pictures.
    A disk that fails halfway raises an error, because its albums must not be forgotten."""
    todo = [""]
    while todo:
        rel = todo.pop()
        dirs, songs, marks = [], [], []
        try:
            with os.scandir(os.path.join(root, rel)) as it:
                for e in it:
                    if e.name.startswith((".", "$", "@")) or e.name == "System Volume Information":
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name.isprintable():        # names that are not valid text cannot be opened in the GUI
                            dirs.append(os.path.join(rel, e.name))
                    elif media.is_audio(e.name) or e.name.lower().endswith(IMAGES):
                        s = e.stat()
                        if not stat.S_ISREG(s.st_mode):
                            continue
                        marks.append(f"{e.name}|{s.st_size}|{int(s.st_mtime)}")
                        if media.is_audio(e.name):
                            songs.append(e.name)
        except (PermissionError, FileNotFoundError):
            if not rel:
                raise
            continue
        todo += dirs
        if songs:
            yield rel, sorted(songs, key=media.natural), hashlib.sha1("\n".join([rel, *sorted(marks)]).encode("utf-8", "replace")).hexdigest()[:20]


async def main(place, name, ident):
    os.makedirs(f"{media.LIBRARY}/covers", exist_ok=True)
    root, old = media.inside(place), media.read_library(place)
    have = {a["id"]: a["cover"] for a in old["albums"]} if old else {}
    file = lambda i: f"{media.LIBRARY}/covers/{i}.jpg"
    albums, first, shown = [], {}, time.monotonic()
    for rel, songs, sig in folders(root):
        title, artist = media.split_name(rel.split("/")) if rel else (name, "")
        i = hashlib.sha1(f"{place}|{sig}".encode()).hexdigest()[:20]
        albums.append({"path": f"{place}/{rel}" if rel else place, "name": title, "artist": artist, "id": i, "cover": bool(have.get(i)) or os.path.exists(file(i)),
                       "songs": [s for s in songs if s.isprintable()]})
        first[i] = f"{root}/{rel}/{songs[0]}" if rel else f"{root}/{songs[0]}"
        if time.monotonic() - shown > 0.5:
            shown = time.monotonic()
            say(albums=len(albums))
    if place not in [p["path"] for p in media.places()]:
        raise OSError("the disk is gone")

    def save(complete):
        text = json.dumps({"path": place, "id": ident, "complete": complete, "at": int(time.time()), "albums": albums})
        c.write_atomic(media.library_file(place), text)
        say(saved=complete)

    todo = [a for a in albums if not a["cover"] or not os.path.exists(file(a["id"]))]
    save(not todo)
    if todo:
        done, busy = 0, asyncio.Semaphore(2)

        async def one(a):
            nonlocal done
            async with busy:
                data = await media.cover(first[a["id"]])
                data = data and media.picture(data) and await media.square(data, 320)
                a["cover"] = bool(data)
                if data:
                    with open(file(a["id"]) + ".new", "wb") as f:
                        f.write(data)
                    os.replace(file(a["id"]) + ".new", file(a["id"]))
                done += 1
                say(done=done, total=len(todo), id=a["id"], cover=a["cover"])
        for n in range(0, len(todo), 50):       # stop at once if the disk is taken out
            await asyncio.gather(*map(one, todo[n:n + 50]))
            if place not in [p["path"] for p in media.places()]:
                raise OSError("the disk is gone")
        save(True)
    # Covers that no album uses any more, on any disk
    used = {a["id"] for f in os.listdir(media.LIBRARY) if f.endswith(".json") for a in json.loads(c._read(f"{media.LIBRARY}/{f}") or '{"albums": []}')["albums"]}
    for f in os.listdir(f"{media.LIBRARY}/covers"):
        if f.split(".")[0] not in used:
            os.unlink(f"{media.LIBRARY}/covers/{f}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    os.setpriority(os.PRIO_PROCESS, 0, 19)
    try:
        asyncio.run(main(*sys.argv[1:]))
    except (OSError, c.Invalid) as ex:
        sys.exit(f"{sys.argv[1]}: {ex}")
