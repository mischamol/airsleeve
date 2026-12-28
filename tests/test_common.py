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
