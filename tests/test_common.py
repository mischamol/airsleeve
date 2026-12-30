import os, sys, tempfile, unittest, wave
T = tempfile.mkdtemp(); os.environ.update(AIRSLEEVE_STATE=T, AIRSLEEVE_RUN=T)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../rootfs/usr/lib/airsleeve"))
import common as c

DAC = {"id": "hw:CARD=sndrpihifiberry,DEV=0", "card": "sndrpihifiberry", "kind": "i2s"}


class Tests(unittest.TestCase):
    def v(self, **kw):
        return {**{s["key"]: s["default"] for s in c.SCHEMA}, **kw}

    def test_generate(self):
        t = c.generate(self.v(name='Living "room ${HOME}\\'), DAC)
        self.assertIn('name = "Living \\"room $${HOME}\\\\";', t)
        self.assertIn("convolution_gain = -4.0;", t)
        self.assertIn('output_rate = "auto";', t)
        self.assertIn("output_channels = 2;", t)
        self.assertIn('six_channel_mode = "off";', t)
        self.assertNotIn("six_channel_mode", c.generate(self.v(output_channels="6"), DAC))
        self.assertNotIn("volume_range_db", t)
        self.assertNotIn("run_this", t)

    def test_hardware_mixer(self):
        t = c.generate(self.v(volume_mode="hardware", mixer_control="Digital,0"), DAC)
        self.assertIn('mixer_control_name = "Digital";', t)
        self.assertIn('mixer_device = "hw:CARD=sndrpihifiberry";', t)

    def test_loudness_conflict(self):
        with self.assertRaises(c.Invalid):
            c.check(self.v(loudness_enabled=True, volume_mode="hardware", mixer_control="Digital,0"), [])

    def test_ir_coverage(self):
        irs = [{"name": "a.wav", "rate": 48000, "channels": 2}]
        w = c.check(self.v(convolution_enabled=True, ir_files=["a.wav"]), irs)
        self.assertEqual(w[0]["fix"], {"output_rate": "48000"})
        self.assertEqual(c.check(self.v(convolution_enabled=True, ir_files=["a.wav"], output_rate="48000"), irs), [])
        with self.assertRaises(c.Invalid):
            c.check(self.v(convolution_enabled=True), irs)

    def test_measure(self):
        rate, n = 1000, 4000
        for peak, delay in [(0, 0.0), (1, 0.0), (500, 0.5)]:
            ch = [0.0] * n
            ch[peak] = 1.0
            ch[peak + 700] = 0.001
            ch[-1] = 1e-7                       # noise that does not matter
            m = c.measure_samples([ch, ch], rate)
            self.assertEqual(m["delay"], delay)
            self.assertAlmostEqual(m["length"], (peak + 701) / rate, delta=0.011)
            self.assertGreaterEqual(m["length"] * rate, peak + 701)
        self.assertEqual(c.measure_samples([[0.0] * 1000], rate), {"length": 1.0, "delay": 0.0})

    def test_tuned(self):
        irs = [{"name": "a.wav", "rate": 44100, "channels": 2, "length": 0.4, "delay": 0.2}, {"name": "b.wav", "rate": 48000, "channels": 2, "length": 0.6, "delay": 0.0}]
        v = self.v(convolution_enabled=True, ir_files=["a.wav", "b.wav"])
        self.assertEqual((c.tuned(v, irs)["length"], c.tuned(v, irs)["total"]), (0.6, -0.2))
        self.assertTrue(any("differ in latency" in w["text"] for w in c.check(v, irs)))
        v["output_rate"] = "44100"
        self.assertEqual((c.tuned(v, irs)["length"], c.tuned(v, irs)["total"]), (0.4, -0.2))
        self.assertEqual(c.check(v, irs), [])
        v["ir_manual"] = {"a.wav": {"offset": -0.1}}
        v["audio_backend_latency_offset_in_seconds"] = 0.02
        self.assertEqual((c.tuned(v, irs)["length"], c.tuned(v, irs)["total"]), (0.4, -0.08))
        v["convolution_enabled"] = False
        self.assertEqual(c.tuned(v, irs)["total"], 0.02)

    def test_ir_manual(self):
        self.assertEqual(c.validate("ir_manual", {"a.wav": {"length": 1, "offset": -0.25}, "b.wav": {}}), {"a.wav": {"length": 1.0, "offset": -0.25}})
        for bad in ([], {"../x.wav": {}}, {"a.wav": {"length": 0}}, {"a.wav": {"offset": -2}}, {"a.wav": {"x": 1}}, {"a.wav": {"length": True}}, {"a.wav": {"length": float("nan")}}):
            with self.assertRaises(c.Invalid, msg=repr(bad)):
                c.validate("ir_manual", bad)

    def test_validate(self):
        for k, bad in [("name", "a\nb"), ("name", " "), ("convolution_gain", float("nan")), ("volume_mode", "x"), ("ir_files", ["../x.wav"]),
                       ("output_device", 'x"; y'), ("nope", 1), ("statistics", "yes"), ("session_timeout", True)]:
            with self.assertRaises(c.Invalid, msg=k):
                c.validate(k, bad)
        self.assertIsNone(c.validate("volume_max_db", None))

    def test_boot(self):
        t = c.boot_text("hifiberry-dacplus-pro-dac2-pro", ["leds_off"], False)
        self.assertIn("\ndtoverlay=hifiberry-dacplus-pro,leds_off\n", t)
        self.assertEqual(c.boot_state(t), {"hat": "hifiberry-dacplus-pro-dac2-pro", "params": ["leds_off"], "onboard": False})
        self.assertEqual(c.boot_state(c.boot_text("auto", [], True)), {"hat": "auto", "params": [], "onboard": True})
        for a in [("x", []), ("hifiberry-dacplus-pro-dac2-pro", ["leds_off\nkernel=x"])]:
            with self.assertRaises(c.Invalid):
                c.boot_text(*a, True)

    def test_save_only_on_change(self):
        self.assertTrue(c.save(self.v(name="X")))
        self.assertFalse(c.save(self.v(name="X")))
        self.assertEqual(c.load()["name"], "X")

    def test_devices(self):
        r = tempfile.mkdtemp()
        open(r + "/cards", "w").write(" 0 [vc4hdmi0       ]: vc4-hdmi - vc4-hdmi-0\n                      vc4-hdmi-0\n"
                                      " 1 [sndrpihifiberry]: RPi-simple - snd_rpi_hifiberry_dacplus\n                      x\n"
                                      " 2 [DAC            ]: USB-Audio - USB DAC\n                      x\n")
        for i in range(3):
            os.makedirs(f"{r}/card{i}/pcm0p/sub0")
        open(r + "/card2/usbid", "w").write("1:2")
        d = c.devices(r)
        self.assertEqual([x["kind"] for x in d], ["hdmi", "i2s", "usb"])
        self.assertEqual(c.resolve_device("auto", d)["id"], "hw:CARD=sndrpihifiberry,DEV=0")
        self.assertIsNone(c.resolve_device("hw:CARD=gone,DEV=0", d))


unittest.main()
