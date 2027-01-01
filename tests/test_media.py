"""Radio and files: playing order, paths, stations and audio quality. Requires aiohttp and dbus-fast, not ffmpeg."""
import asyncio, base64, os, sys, tempfile, unittest
T = os.path.realpath(tempfile.mkdtemp()); os.environ.update(AIRSLEEVE_STATE=T, AIRSLEEVE_RUN=T, AIRSLEEVE_MUSIC=T + "/music")
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv.pop(1) if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "../rootfs/usr/lib/airsleeve"))
import common as c, media, raop, scan, server, splash


class Media(unittest.TestCase):
    def setUp(self):
        os.makedirs(T + "/music/nas/B", exist_ok=True)
        for f in ("nas/10.mp3", "nas/2.flac", "nas/.hidden.mp3", "nas/a.txt", "nas/B/1.ogg"):
            open(f"{T}/music/{f}", "w").close()
        if not os.path.lexists(T + "/music/nas/out"):
            os.symlink("/etc", T + "/music/nas/out")

    def test_files(self):
        self.assertEqual(media.listing("nas")["files"], ["2.flac", "10.mp3"])
        self.assertEqual([os.path.relpath(p, T + "/music") for p in media.collect("nas")], ["nas/2.flac", "nas/10.mp3", "nas/B/1.ogg"])
        for bad in ("..", "../../etc", "/etc", "nas/out"):
            self.assertRaises(c.Invalid, media.listing, bad)

    def test_quality(self):
        self.assertEqual(media.quality("mp3", 320000), "MP3 · 320 kbps")
        self.assertEqual(media.quality("flac", 900000, 96000, 24), "FLAC · 24 bit · 96 kHz · Lossless")
        self.assertEqual(media.quality("pcm_s16le", 0, 44100, 16), "PCM · 16 bit · 44.1 kHz · Lossless")
        self.assertEqual(media.quality("aac"), "AAC")

    def test_station(self):
        self.assertEqual(media.station({"url": "https://a.example/x", "icon": "javascript:1"}), {"name": "a.example", "url": "https://a.example/x", "icon": "", "info": ""})
        for bad in ("file:///etc/passwd", "ftp://a", "http://", "http://a b", None):
            self.assertRaises(c.Invalid, media.station, {"url": bad})

    def test_order(self):
        async def run():
            p = media.Player()
            p.kind, p.queue = "files", list("abcde")
            p._arrange(3)
            self.assertEqual((p.at, p._following()), (3, 4))
            p.at = 4
            self.assertIsNone(p._following())
            p.loop = "All"; self.assertEqual(p._following(), 0)
            p.loop = "One"; self.assertEqual((p._following(), p._following(auto=False)), (4, 0))
            p.shuffle = True; p._arrange(2)
            self.assertEqual((p.order[0], sorted(p.order), p.at), (2, [0, 1, 2, 3, 4], 0))
        asyncio.run(run())

    def test_ogg_title(self):
        titles, r = [], object.__new__(media.Radio)
        r.on_title = titles.append
        tag = lambda s: len(s.encode()).to_bytes(4, "little") + s.encode()
        r._ogg(b"OggS" + tag("ARTIST=Zoë") + tag("title=Song") + b"rest")
        self.assertEqual(titles, ["Zoë - Song"])

    def test_airplay_bitrate(self):
        async def run():
            server.PIPE = T + "/pipe"
            os.mkfifo(server.PIPE)
            a = server.App(); task = asyncio.create_task(a.metadata_loop())
            await asyncio.sleep(0.1)
            item = lambda s: b'<item><type>73736e63</type><code>61627274</code><length>9</length>\n<data encoding="base64">\n' + base64.b64encode(s) + b"</data></item>\n"
            with open(server.PIPE, "wb", 0) as f:
                f.write(b"x" * 5000 + item(b"1/1/44100") + item(b"320000/441000/44100")[:90])
                await asyncio.sleep(0.05)
                f.write(item(b"320000/441000/44100")[90:])
                await asyncio.sleep(0.05)
                self.assertEqual(a.airplay_quality("AAC/44100/F24/2"), "AAC · 44.1 kHz · 256 kbps")
                self.assertEqual(a.airplay_quality("ALAC/44100/S16/2"), "ALAC · 44.1 kHz · Lossless")
                self.assertEqual(a.airplay_quality(""), "")
            task.cancel()
        asyncio.run(run())

    def test_albums(self):
        self.assertEqual(media.split_name(["Heart", "Little Queen"]), ("Little Queen", "Heart"))
        self.assertEqual(media.split_name(["Rock", "Heart", "Greatest Hits", "CD 2"]), ("Greatest Hits (CD 2)", "Heart"))
        self.assertEqual(media.split_name(["Heart - Little Queen"]), ("Little Queen", "Heart"))
        self.assertEqual(media.split_name(["Disc 1"]), ("Disc 1", ""))
        found = {rel: (songs, sig) for rel, songs, sig in scan.folders(T + "/music/nas")}
        self.assertEqual({k: v[0] for k, v in found.items()}, {"": ["2.flac", "10.mp3"], "B": ["1.ogg"]})
        with open(T + "/music/nas/B/cover.jpg", "w") as f:
            f.write("x")
        again = {rel: sig for rel, songs, sig in scan.folders(T + "/music/nas")}
        self.assertEqual((again[""] == found[""][1], again["B"] == found["B"][1]), (True, False))
        os.unlink(f.name)
        self.assertRaises(OSError, lambda: list(scan.folders(T + "/music/usb/gone")))

    def test_find_songs(self):
        songs = media.song_list([{"path": "nas/B/Post", "name": "Post", "artist": "Bj\u00f6rk", "songs": ["02 Hyperballad.mp3", "01_Army of Me.flac"]},
                                 {"path": "nas/C/Army", "name": "Army", "artist": "C", "songs": ["99 Luftballons.mp3"]}, {"path": "nas/old", "name": "old", "artist": ""}])
        find = lambda q: [s["title"] for s in media.find_songs(songs, q)["songs"]]
        self.assertEqual(find("ARMY"), ["Army of Me"])              # not every song of the album Army
        self.assertEqual(find("bjork hyper"), ["Hyperballad"])
        self.assertEqual((find("bjork"), find("mp3"), find("99 luft")), ([], [], ["Luftballons"]))
        self.assertEqual(media.find_songs(songs, "a", 1)["count"], 3)
        self.assertEqual(media.find_songs(songs, "army me")["songs"][0]["path"], "nas/B/Post/01_Army of Me.flac")

    def test_own_cover(self):
        media.OWN = T + "/own"
        o = media.Own()
        before = o.version()
        o.set("usb/A/B", b"picture")
        self.assertEqual((o.read("usb/A/B"), o.read("usb/A/C")), (b"picture", None))
        self.assertNotEqual(o.version(), before)
        self.assertTrue(media.Own().stamp("usb/A/B"))       # also after a restart
        o.set("usb/A/B", None)
        self.assertEqual((o.read("usb/A/B"), media.Own().stamp("usb/A/B")), (None, 0))

    def test_song(self):
        self.assertEqual(media.song("Heart - Barracuda"), ("Heart", "Barracuda"))
        self.assertEqual(media.song("The news"), ("", "The news"))
        self.assertEqual(media.song('title="Undertow",artist="Marlow",url="x"'), ("Marlow", "Undertow"))

    def test_radio_titles(self):
        got, r = [], media.Radio.__new__(media.Radio)
        r.on_title = lambda *a: got.append(a)
        for text in ("StreamTitle='It's a - Test';StreamUrl='http://x/a.jpg';", "StreamTitle='A - B';", "StreamUrl='x';"):
            r._title(text.encode())
        self.assertEqual(got, [("It's a - Test", "http://x/a.jpg"), ("A - B", "")])

    def test_cover_choice(self):
        x = lambda a, t: {"artistName": a, "trackName": t, "artworkUrl100": f"http://x/{a}/100x100bb.jpg"}
        found = [x("Somebody Else", "Barracuda"), x("Heart", "Barracuda II"), x("Heart", "Barracuda (Live)")]
        self.assertEqual(media.pick_cover(found, "Heart", "Barracuda"), "http://x/Heart/600x600bb.jpg")
        self.assertIsNone(media.pick_cover(found[:2], "Heart", "Barracuda"))

    def test_splash(self):
        for turn in ("normal", "90", "180", "270"):
            s = splash.Screen(8, 4, "start", 32, turn)
            s.px[0] = 1         # top left as you see it
            rows = s.panel()
            at = [(y, r.index(1)) for y, r in enumerate(rows) if 1 in r]
            self.assertEqual(at, {"normal": [(0, 0)], "90": [(7, 0)], "180": [(3, 7)], "270": [(0, 3)]}[turn])
        for w, h in ((720, 1280), (800, 480), (320, 240), (1920, 1080)):
            s = splash.Screen(w, h, "stop", 16)
            s.progress(1)
            self.assertEqual(len(s.px), w * h)


if __name__ == "__main__":
    unittest.main()
