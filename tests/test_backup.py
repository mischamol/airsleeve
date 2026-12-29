import json, os, shutil, sys, tempfile, unittest, zipfile
T = tempfile.mkdtemp(); os.environ.update(AIRSLEEVE_STATE=T + "/state", AIRSLEEVE_RUN=T)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../rootfs/usr/lib/airsleeve"))
import backup, common as c

COVER, JPEG = "a" * 20 + ".jpg", b"\xff\xd8 picture"


class Tests(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(c.STATE, ignore_errors=True)
        os.makedirs(c.STATE)
        c.save({**c.load(), "name": "Kitchen", "password": "secret", "ir_files": ["Room.wav"]})
        with open(c.STATE + "/radio.json", "w") as f:
            json.dump([{"name": "One", "url": "http://a/1"}], f)
        backup.put("covers", COVER, JPEG)
        backup.put("ir", "Room.wav", b"RIFF")

    def zip(self, **files):
        with zipfile.ZipFile(T + "/x.zip", "w") as z:
            for k, v in files.items():
                z.writestr(k.replace("__", "/").replace("_json", ".json"), v)
        return T + "/x.zip"

    def test_round_trip(self):
        backup.write(T + "/b.zip", {"hat": {"hat": "auto"}, "share": None})
        with zipfile.ZipFile(T + "/b.zip") as z:
            self.assertNotIn(b"secret", b"".join(z.read(n) for n in z.namelist()))
        about, files = backup.read(T + "/b.zip")
        self.assertEqual(files, {("covers", COVER): JPEG, ("ir", "Room.wav"): b"RIFF"})
        self.assertEqual((about["stations"][0]["name"], about["options"]), ("One", None))
        new = backup.settings(about, {"password": "mine"})
        self.assertEqual((new["name"], new["password"], new["ir_files"]), ("Kitchen", "mine", ["Room.wav"]))
        self.assertFalse(backup.put("covers", COVER, JPEG))     # nothing written when it is the same

    def test_wrong_files(self):
        with open(T + "/no.zip", "wb") as f:
            f.write(b"PK nonsense")
        for p in (T + "/no.zip", self.zip(other="x"), self.zip(airsleeve_json="[]"), self.zip(airsleeve_json='{"airsleeve": 99, "settings": {}}')):
            self.assertRaises(c.Invalid, backup.read, p)

    def test_only_known_names(self):
        ok = '{"airsleeve": 1, "settings": {"name": 5, "unknown": 1, "kiosk_scale": 125}}'
        with zipfile.ZipFile(T + "/x.zip", "w") as z:
            z.writestr("airsleeve.json", ok)
            for n in ("../../etc/passwd", "covers/../../x.jpg", "covers/" + "b" * 20 + ".jpg", "ir/.hidden.wav", "settings.json"):
                z.writestr(n, "not a picture")
        about, files = backup.read(T + "/x.zip")
        self.assertEqual(files, {})
        new = backup.settings(about, {"password": ""})
        self.assertEqual((new["name"], new["kiosk_scale"]), ("%H", 125))


if __name__ == "__main__":
    unittest.main()
