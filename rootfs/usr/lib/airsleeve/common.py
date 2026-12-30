"""Shared core: settings schema, storage, audio devices and config generator."""
import array, ctypes, hashlib, json, os, re, socket, tempfile

STATE = os.environ.get("AIRSLEEVE_STATE", "/var/lib/airsleeve")
RUN = os.environ.get("AIRSLEEVE_RUN", "/run/airsleeve")
LIB = os.path.dirname(os.path.abspath(__file__))
SETTINGS = f"{STATE}/settings.json"
IR_DIR = f"{STATE}/ir"
CONF = f"{RUN}/shairport-sync.conf"
BOOT_TXT = "/boot/firmware/airsleeve.txt"


class Invalid(ValueError):
    """Invalid input; the message is shown to the user."""


# ---- Schema -----------------------------------------------------------------
# conf: path in shairport-sync.conf. A value of None/"" is left out (shairport default).
# kind determines validation and display; "yn"/"onoff" are switches.
def S(key, group, label, kind, default, conf=None, **kw):
    return dict(key=key, group=group, label=label, kind=kind, default=default, conf=conf, **kw)


SCHEMA = [
    S("name", "airplay", "AirPlay name", "str", "%H", "general.name", max=50,
      help="%H is replaced by the hostname."),
    S("password", "airplay", "AirPlay password", "str", "", "general.password", max=64,
      help="Leave empty for no password."),
    S("service_type", "airplay", "Protocol", "enum", "auto", "general.service_type",
      options=[["auto", "Automatic (AirPlay 2)"], ["airplay2", "AirPlay 2 only"], ["classic", "Classic (AirPlay 1)"]],
      help="Classic is needed for Apple Music on Windows, for example."),
    S("playback_mode", "airplay", "Channels", "enum", "stereo", "general.playback_mode",
      options=[["stereo", "Stereo"], ["mono", "Mono"], ["reverse stereo", "Left/right swapped"],
               ["both left", "Both left"], ["both right", "Both right"]]),
    S("allow_session_interruption", "airplay", "Allow another device to take over", "yn", False,
      "sessioncontrol.allow_session_interruption", help="Classic AirPlay only; AirPlay 2 always allows this."),
    S("session_timeout", "airplay", "Release session after", "int", 60, "sessioncontrol.session_timeout",
      min=5, max=600, unit="s"),

    S("volume_mode", "volume", "Volume control", "enum", "software", None,
      options=[["software", "Software"], ["hardware", "Hardware (in the DAC)"], ["fixed", "Fixed at 100%"]],
      help="Hardware uses the DAC's own control. Loudness only works with software control."),
    S("mixer_control", "volume", "Hardware control", "str", "", None, max=64),
    S("volume_control_profile", "volume", "Volume curve", "enum", "standard", "general.volume_control_profile",
      options=[["standard", "Standard"], ["flat", "Linear in dB"], ["dasl_tapered", "Even (dasl)"]]),
    S("volume_range_db", "volume", "Volume range", "int", None, "general.volume_range_db", min=30, max=150, unit="dB",
      help="Empty: the control's full range."),
    S("volume_max_db", "volume", "Maximum volume", "float", None, "general.volume_max_db", min=-96.0, max=24.0, step=0.5,
      unit="dB", help="Caps the loudest level. Empty: no limit."),
    S("volume_control_combined_hardware_priority", "volume", "Attenuate in hardware first", "yn", False,
      "general.volume_control_combined_hardware_priority"),
    S("default_airplay_volume", "volume", "Initial volume", "float", -24.0, "general.default_airplay_volume",
      min=-30.0, max=0.0, step=0.5, unit="dB"),

    S("convolution_enabled", "dsp", "Convolution filter", "yn", False, "dsp.convolution_enabled", live=True),
    S("ir_files", "dsp", "Impulse responses", "irlist", [], None, live=True),
    S("convolution_gain", "dsp", "Gain after filter", "float", -4.0, "dsp.convolution_gain", min=-60.0, max=18.0,
      step=0.5, unit="dB", live=True, help="Lower this if you hear distortion."),
    S("ir_manual", "dsp", "Filter length and latency offset", "irmanual", {}, None, live=True),
    S("convolution_thread_pool_size", "dsp", "Processing threads", "int", 2, "dsp.convolution_thread_pool_size", min=1, max=4),
    S("loudness_enabled", "dsp", "Loudness", "yn", False, "dsp.loudness_enabled", live=True),
    S("loudness_reference_volume_db", "dsp", "Reference level", "float", -16.0, "dsp.loudness_reference_volume_db",
      min=-60.0, max=0.0, step=0.5, unit="dB", live=True,
      help="Below this volume, bass is gradually boosted."),

    S("output_device", "output", "Output", "str", "auto", None, max=128),
    S("output_rate", "output", "Sample rate", "enum", "auto", "alsa.output_rate", numeric=True,
      options=[["auto", "Automatic"]] + [[str(r), f"{r/1000:g} kHz"] for r in (44100, 48000, 88200, 96000, 176400, 192000)]),
    S("output_format", "output", "Bit depth", "enum", "auto", "alsa.output_format",
      options=[["auto", "Automatic"], ["S16_LE", "16 bit"], ["S24_LE", "24 bit"], ["S24_3LE", "24 bit (3 bytes)"], ["S32_LE", "32 bit"]]),
    S("output_channels", "output", "Number of channels", "enum", "2", "alsa.output_channels", numeric=True,
      options=[["auto", "Automatic"], ["2", "2 (stereo)"], ["6", "6 (5.1)"], ["8", "8 (7.1)"]]),
    S("disable_standby_mode", "output", "Keep DAC awake", "enum", "never", "alsa.disable_standby_mode",
      options=[["never", "Never"], ["auto", "During a session"], ["always", "Always"]],
      help="Prevents pops with DACs that go to sleep."),
    S("use_hardware_mute_if_available", "output", "Mute in hardware", "yn", False, "alsa.use_hardware_mute_if_available"),

    S("interpolation", "sync", "Interpolation", "enum", "auto", "general.interpolation",
      options=[["auto", "Automatic"], ["soxr", "soxr (best quality)"], ["vernier", "vernier (light on CPU)"], ["basic", "basic"]]),
    S("audio_backend_latency_offset_in_seconds", "sync", "Latency offset", "float", 0.0,
      "general.audio_backend_latency_offset_in_seconds", min=-1.0, max=1.0, step=0.005, unit="s",
      help="Negative: play sound earlier, for example with a slow amplifier."),
    S("drift_tolerance_in_seconds", "sync", "Drift tolerance", "float", 0.002, "general.drift_tolerance_in_seconds",
      min=0.0, max=0.1, step=0.001, unit="s"),
    S("resync_threshold_in_seconds", "sync", "Resync above", "float", 0.05, "general.resync_threshold_in_seconds",
      min=0.0, max=1.0, step=0.01, unit="s"),
    S("audio_backend_buffer_desired_length_in_seconds", "sync", "Output buffer", "float", 0.2,
      "general.audio_backend_buffer_desired_length_in_seconds", min=0.05, max=1.0, step=0.05, unit="s"),
    S("audio_decoded_buffer_desired_length_in_seconds", "sync", "Decode buffer", "float", 1.0,
      "general.audio_decoded_buffer_desired_length_in_seconds", min=0.2, max=10.0, step=0.1, unit="s"),
    S("lossless_mode", "sync", "Allow lossless", "onoff", True, "general.lossless_mode"),
    S("airplay_2_44100_only_mode", "sync", "44.1 kHz only (AirPlay 2)", "onoff", False, "general.airplay_2_44100_only_mode"),
    S("use_mmap_if_available", "sync", "MMAP output", "yn", False, "alsa.use_mmap_if_available"),
    S("period_size", "sync", "ALSA period", "int", None, "alsa.period_size", min=32, max=65536),
    S("buffer_size", "sync", "ALSA buffer", "int", None, "alsa.buffer_size", min=128, max=1048576),
    S("log_verbosity", "sync", "Log level", "int", 0, "diagnostics.log_verbosity", min=0, max=3),
    S("statistics", "sync", "Statistics in log", "yn", False, "diagnostics.statistics"),

    S("kiosk_enabled", "display", "Use local screen", "yn", True, scope="kiosk"),
    S("kiosk_output", "display", "Display", "str", "auto", scope="kiosk", max=32),
    S("kiosk_rotation", "display", "Rotation", "enum", "normal", scope="kiosk",
      options=[["normal", "0°"], ["90", "90°"], ["180", "180°"], ["270", "270°"]]),
    S("kiosk_scale", "display", "Scale", "int", 150, scope="kiosk", min=75, max=300, step=5, unit="%"),
    S("return_seconds", "display", "Return to Player after", "int", 10, scope="ui", min=0, max=300, step=5, unit="s",
      help="When something plays and nobody touches the screen. 0 = never."),
    S("return_everywhere", "display", "Also on other screens", "yn", False, scope="ui",
      help="Phones, computers and other browsers that show this page."),
    S("kiosk_blank_minutes", "display", "Turn screen off after", "int", 10, scope="ui", min=0, max=240, unit="min",
      help="When there is no touch and no music. 0 = never."),
    S("kiosk_brightness", "display", "Brightness", "int", 80, scope="ui", min=5, max=100, unit="%"),
]
BY_KEY = {s["key"]: s for s in SCHEMA}
IR_LIMITS = {"length": (0.05, 10.0), "offset": (-1.0, 1.0)}      # seconds; what shairport-sync accepts


def validate(key, value):
    s = BY_KEY.get(key)
    if not s:
        raise Invalid(f"Unknown setting: {key}")
    k, label = s["kind"], s["label"]
    if value is None or (value == "" and k in ("int", "float")):
        if s["default"] is None:
            return None
        raise Invalid(f"{label}: value is missing")
    if k in ("yn", "onoff"):
        if not isinstance(value, bool):
            raise Invalid(f"{label}: expected on or off")
        return value
    if k in ("int", "float"):
        if isinstance(value, bool):
            raise Invalid(f"{label}: not a number")
        try:
            f = float(value)
        except (TypeError, ValueError):
            raise Invalid(f"{label}: not a number")
        if not s["min"] <= f <= s["max"]:  # also catches NaN
            raise Invalid(f"{label}: must be between {s['min']} and {s['max']}")
        return int(f) if k == "int" else f
    if k == "enum":
        if value not in [o[0] for o in s["options"]]:
            raise Invalid(f"{label}: invalid choice")
        return value
    if k == "irlist":
        if not isinstance(value, list) or len(value) > 16:
            raise Invalid(f"{label}: invalid list")
        for n in value:
            ir_path(n)
        return list(dict.fromkeys(value))
    if k == "irmanual":     # what the user set for a filter, instead of what was measured
        if not isinstance(value, dict) or len(value) > 64:
            raise Invalid(f"{label}: invalid list")
        out = {}
        for n, d in value.items():
            ir_path(n)
            if not isinstance(d, dict) or not d.keys() <= IR_LIMITS.keys():
                raise Invalid(f"{label}: invalid value")
            for what, x in d.items():
                low, high = IR_LIMITS[what]
                if isinstance(x, bool) or not isinstance(x, (int, float)) or not low <= x <= high:
                    raise Invalid(f"Filter {what}: must be between {low} and {high} seconds")
            if d:
                out[n] = {what: round(float(x), 4) for what, x in d.items()}
        return out
    if not isinstance(value, str) or len(value) > s["max"] or re.search(r"[\x00-\x1f\x7f]", value):
        raise Invalid(f"{label}: invalid text (at most {s['max']} characters)")
    if key == "name" and not value.strip():
        raise Invalid("AirPlay name cannot be empty")
    if key == "output_device" and not re.fullmatch(r"auto|[A-Za-z0-9_:=,.-]+", value):
        raise Invalid("Invalid audio device")
    if key == "kiosk_output" and not re.fullmatch(r"auto|[A-Za-z0-9-]+", value):
        raise Invalid("Invalid display")
    return value


def load():
    """Saved values on top of the defaults; broken values fall back to the default."""
    out = {s["key"]: s["default"] for s in SCHEMA}
    try:
        with open(SETTINGS) as f:
            saved = json.load(f)
    except (FileNotFoundError, ValueError):
        return out
    for k, v in saved.items():
        try:
            out[k] = validate(k, v)
        except Invalid:
            pass
    return out


def write_atomic(path, text, mode=0o644):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def save(values):
    """Writes only values that differ from the default, and only when something really changed."""
    text = json.dumps({k: v for k, v in values.items() if v != BY_KEY[k]["default"]}, indent=1, ensure_ascii=False)
    try:
        with open(SETTINGS) as f:
            if f.read() == text:
                return False
    except FileNotFoundError:
        pass
    write_atomic(SETTINGS, text, 0o600)
    return True


def restart_state(v):
    """Fingerprint of everything shairport-sync only picks up when it restarts. genconf saves it at each start."""
    keep = {s["key"]: v[s["key"]] for s in SCHEMA if not s.get("live") and not s.get("scope")}
    keep["audio_backend_latency_offset_in_seconds"] = tuned(v)["total"]
    h = hashlib.sha256(json.dumps([keep, socket.gethostname() if "%H" in v["name"] else ""], sort_keys=True).encode())
    for f in ("common.py", "genconf"):
        with open(f"{LIB}/{f}", "rb") as src:
            h.update(src.read())
    return h.hexdigest()


def kiosk_state(v):
    """What the local screen needs to know. Differs from kiosk.json when it has to restart."""
    with open(f"{LIB}/kiosk", "rb") as f:
        code = hashlib.sha256(f.read()).hexdigest()
    return {**{s["key"]: v[s["key"]] for s in SCHEMA if s.get("scope") == "kiosk"}, "code": code}


# ---- Impulse responses ------------------------------------------------------
IR_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.(wav|flac|aiff?|w64)", re.I)


def ir_path(name):
    if not isinstance(name, str) or not IR_NAME.fullmatch(name):
        raise Invalid("Invalid file name for an impulse response")
    return f"{IR_DIR}/{name}"


class _SFInfo(ctypes.Structure):
    _fields_ = [("frames", ctypes.c_int64), ("samplerate", ctypes.c_int), ("channels", ctypes.c_int),
                ("format", ctypes.c_int), ("sections", ctypes.c_int), ("seekable", ctypes.c_int)]


def sound_info(path):
    """Reads the file with libsndfile, the same library shairport-sync uses."""
    lib = ctypes.CDLL("libsndfile.so.1")
    lib.sf_open.restype = ctypes.c_void_p
    lib.sf_open.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(_SFInfo)]
    lib.sf_close.argtypes = [ctypes.c_void_p]
    i = _SFInfo()
    h = lib.sf_open(path.encode(), 0x10, ctypes.byref(i))
    if not h:
        return None
    lib.sf_close(h)
    return {"rate": i.samplerate, "channels": i.channels, "seconds": round(i.frames / max(i.samplerate, 1), 3)}


def _measure(path):
    """How much of a filter matters, and how much later it makes the sound: the place of its peak.
    A linear-phase filter has its peak halfway, a minimum-phase filter at the start."""
    lib = ctypes.CDLL("libsndfile.so.1")
    lib.sf_open.restype = ctypes.c_void_p
    lib.sf_open.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(_SFInfo)]
    lib.sf_close.argtypes = [ctypes.c_void_p]
    lib.sf_readf_float.restype = ctypes.c_int64
    lib.sf_readf_float.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int64]
    i = _SFInfo()
    h = lib.sf_open(path.encode(), 0x10, ctypes.byref(i))
    if not h:
        return None
    n = min(i.frames, int(i.samplerate * IR_LIMITS["length"][1]))
    buf = (ctypes.c_float * (n * i.channels))()
    n = lib.sf_readf_float(h, buf, n)
    lib.sf_close(h)
    samples = array.array("f", bytes(buf))
    return measure_samples([samples[c:n * i.channels:i.channels] for c in range(i.channels)], i.samplerate)


def measure_samples(channels, rate):
    power = [0.0] * len(channels[0])
    for ch in channels:
        power = [p + x * x for p, x in zip(power, ch)]
    total = sum(power)
    if not 0 < total < float("inf"):
        return {"length": round(max(len(power) / rate, 0.05), 4), "delay": 0.0}
    delay, last, rest = power.index(max(power)) / rate, len(power), 0.0
    while last > 1 and rest + power[last - 1] < total * 1e-8:        # what is left out is 80 dB below the filter itself
        last -= 1
        rest += power[last]
    return {"length": min(max(-(-last * 100 // rate) / 100, 0.05), IR_LIMITS["length"][1]), "delay": round(delay, 4) if delay >= 0.002 else 0.0}


_measured = None


def ir_list():
    """The filters with what was measured. That is done once for each file, when it is uploaded, and kept in filters.json."""
    global _measured
    saved = f"{STATE}/filters.json"
    if _measured is None:
        try:
            _measured = json.loads(_read(saved))
        except ValueError:
            _measured = {}
    out, new = [], {}
    for n in sorted(os.listdir(IR_DIR)) if os.path.isdir(IR_DIR) else []:
        if not IR_NAME.fullmatch(n):
            continue
        st = os.stat(ir_path(n))
        stamp, d = [st.st_size, st.st_mtime_ns], _measured.get(n)
        if not isinstance(d, dict) or d.get("stamp") != stamp:
            info = sound_info(ir_path(n))
            d = {"stamp": stamp, "info": info and {**info, **(_measure(ir_path(n)) or {})}}
        new[n] = d
        if d["info"]:
            out.append({"name": n, **d["info"]})
    if new != _measured:
        _measured = new
        if os.path.isdir(STATE) and os.stat(STATE).st_uid == os.geteuid():      # not as root, for genconf
            write_atomic(saved, json.dumps(new))
    return out


def in_use(v, irs):
    """The filters that can sound with these settings. As shairport-sync chooses: the first with the right rate and channels, or else a mono one."""
    if not v["convolution_enabled"]:
        return []
    chosen, found = {}, {i["name"]: i for i in irs}
    for i in sorted((found[n] for n in v["ir_files"] if n in found), key=lambda i: i["channels"] == 1):
        if v["output_rate"] in ("auto", str(i["rate"])):
            chosen.setdefault(i["rate"], i)
    return [chosen[r] for r in sorted(chosen)]


def tuned(v, irs=None):
    """The filter length and latency offset for shairport-sync, which has one of each: from the filters in use, unless set by hand.
    total also has the user's own offset, for example for a slow amplifier."""
    used = in_use(v, ir_list() if irs is None else irs) if v["convolution_enabled"] else []
    one = [{"length": i.get("length", 1.0), "offset": -i.get("delay", 0.0), **v["ir_manual"].get(i["name"], {})} for i in used]
    low, high = IR_LIMITS["offset"]
    offset = one[0]["offset"] if one else 0.0       # with several: that of the lowest rate, 44.1 kHz
    return {"length": max((o["length"] for o in one), default=1.0), "offset": offset, "each": [o["offset"] for o in one],
            "total": round(min(max(offset + v["audio_backend_latency_offset_in_seconds"], low), high), 4)}


# ---- Audio devices ----------------------------------------------------------
def _read(p):
    try:
        with open(p) as f:
            return f.read().strip("\0\n ")
    except OSError:
        return ""


def devices(root="/proc/asound"):
    out = []
    for line in _read(f"{root}/cards").splitlines():
        m = re.match(r"\s*(\d+) \[(\S+)\s*\]: (\S+) - (.*)", line)
        if not m:
            continue
        num, cid, driver, name = m.groups()
        d = f"{root}/card{num}"
        pcms = sorted(p for p in (os.listdir(d) if os.path.isdir(d) else []) if re.fullmatch(r"pcm\d+p", p))
        if not pcms:
            continue
        if "hdmi" in (cid + driver).lower():
            kind = "hdmi"
        elif os.path.exists(f"{d}/usbid"):
            kind = "usb"
        elif cid == "Headphones" or "bcm2835" in driver.lower():
            kind = "jack"
        elif driver == "Loopback":
            kind = "virtual"
        else:
            kind = "i2s"
        for p in pcms:
            dev = int(p[3:-1])
            out.append({
                "id": f"default:CARD={cid}" if kind == "hdmi" else f"hw:CARD={cid},DEV={dev}",
                "card": cid, "kind": kind,
                "name": {"hdmi": "HDMI " + (cid[-1] if cid[-1].isdigit() else ""), "jack": "Headphone jack"}
                        .get(kind, name).strip() + (f" ({dev})" if len(pcms) > 1 else ""),
                "busy": "closed" not in (_read(f"{d}/{p}/sub0/status") or "closed"),
            })
    return out


PREFERENCE = ["i2s", "usb", "jack", "hdmi", "virtual"]


def resolve_device(setting, devs):
    """Picks the device: the configured one, or for 'auto' HAT > USB > jack > HDMI."""
    if setting != "auto":
        return next((d for d in devs if d["id"] == setting), None)
    return min(devs, key=lambda d: PREFERENCE.index(d["kind"]), default=None)


# ---- Generator --------------------------------------------------------------
def _quote(s):
    # "${" starts variable substitution in shairport-sync, "$${" is the literal form.
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("${", "$${") + '"'


def generate(v, device):
    conf = {"general": {}, "sessioncontrol": {}, "alsa": {}, "dsp": {}, "metadata": {}, "diagnostics": {}}
    for s in SCHEMA:
        val = v[s["key"]]
        if not s["conf"] or val is None or val == "":
            continue
        sec, key = s["conf"].split(".")
        k = s["kind"]
        if k == "yn":
            t = '"yes"' if val else '"no"'
        elif k == "onoff":
            t = '"on"' if val else '"off"'
        elif k == "int":
            t = str(val)
        elif k == "float":
            t = f"{val:.6f}".rstrip("0")
            t += "0" if t.endswith(".") else ""
        elif s.get("numeric") and val != "auto":
            t = str(int(val))
        else:
            t = _quote(val)
        conf[sec][key] = t
    conf["alsa"]["output_device"] = _quote(device["id"])
    if v["volume_mode"] == "hardware" and v["mixer_control"]:
        name, _, idx = v["mixer_control"].rpartition(",")
        conf["alsa"]["mixer_control_name"] = _quote(name)
        conf["alsa"]["mixer_control_index"] = str(int(idx))
        conf["alsa"]["mixer_device"] = _quote(f"hw:CARD={device['card']}")
    elif v["volume_mode"] == "fixed":
        conf["general"]["ignore_volume_control"] = '"yes"'
    if v["output_channels"] == "2":     # let the sender make stereo: shairport-sync makes 5.1 and 7.1 7 to 10 dB quieter in the mix
        conf["general"]["six_channel_mode"] = conf["general"]["eight_channel_mode"] = '"off"'
    if v["ir_files"]:
        conf["dsp"]["convolution_ir_files"] = _quote(ir_setting(v))
    t = tuned(v)
    conf["dsp"]["convolution_max_length_in_seconds"] = f"{t['length']:.4f}"
    conf["general"]["audio_backend_latency_offset_in_seconds"] = f"{t['total']:.4f}"
    conf["metadata"] = {"enabled": '"yes"', "include_cover_art": '"yes"', "bitrate_stats_interval": "10.0",
                        "cover_art_cache_directory": '"/run/shairport-sync/art"',
                        "pipe_name": '"/run/shairport-sync/metadata"'}
    out = ["// Generated by AirSleeve. Changes made here will be lost."]
    for sec, items in conf.items():
        out += [f"{sec} =", "{"] + [f"  {k} = {t};" for k, t in items.items()] + ["};"]
    return "\n".join(out) + "\n"


def ir_setting(v):
    return ",".join(ir_path(n) for n in v["ir_files"])


def khz(r):
    return f"{r/1000:g} kHz"


def check(v, irs):
    """Hard conflicts (Invalid) and warnings about combinations of settings."""
    names = {i["name"] for i in irs}
    if v["convolution_enabled"]:
        if not v["ir_files"]:
            raise Invalid("Choose an impulse response before turning on the convolution filter.")
        missing = [n for n in v["ir_files"] if n not in names]
        if missing:
            raise Invalid("Missing impulse response: " + ", ".join(missing))
    if v["loudness_enabled"] and v["volume_mode"] == "hardware":
        raise Invalid("Loudness only works with software volume. Set the volume control to Software first.")
    if v["volume_mode"] == "hardware" and not re.fullmatch(r".+,\d+", v["mixer_control"]):
        raise Invalid("Choose one of the DAC's hardware controls, or use software volume.")
    warn = []
    if v["loudness_enabled"] and v["volume_mode"] == "fixed":
        warn.append({"text": "Loudness has no effect while the volume is fixed at 100%."})
    if v["convolution_enabled"]:
        ch = None if v["output_channels"] == "auto" else int(v["output_channels"])
        have = {i["rate"] for i in irs if i["name"] in v["ir_files"] and i["channels"] in (1, ch or 2)}
        want = {44100, 48000} if v["output_rate"] == "auto" else {int(v["output_rate"])}
        if want - have:
            rates = " or ".join(khz(r) for r in sorted(want - have))
            w = {"text": f"There is no matching impulse response for {rates}. The filter does nothing at that sample rate."}
            usable = sorted(r for r in have if str(r) in [o[0] for o in BY_KEY["output_rate"]["options"]])
            if usable:
                w["fix"] = {"output_rate": str(usable[-1])}
                w["fix_label"] = "Fix output at " + khz(usable[-1])
            warn.append(w)
        t, own = tuned(v, irs), v["audio_backend_latency_offset_in_seconds"]
        for i in in_use(v, irs):
            if v["ir_manual"].get(i["name"], {}).get("length", 10) <= i.get("delay", 0):
                warn.append({"text": f"The length you set for {i['name']} cuts off its main part, so you hear little or nothing. It needs more than {i['delay']:g} s."})
        if t["each"] and max(t["each"]) - min(t["each"]) > 0.005:
            low = khz(in_use(v, irs)[0]["rate"])
            warn.append({"text": f"Your filters differ in latency. The offset is that of the {low} filter, so at the other sample rate the sound is up to "
                                 f"{round((max(t['each']) - min(t['each'])) * 1000)} ms off.",
                         "fix": {"output_rate": str(in_use(v, irs)[0]["rate"])}, "fix_label": "Fix output at " + low})
        if t["offset"] < 0 and own <= t["offset"] / 2:
            warn.append({"text": f"The latency of the filter is now compensated automatically ({round(t['offset'] * 1000)} ms), on top of your own latency offset of "
                                 f"{round(own * 1000)} ms under Settings > AirPlay. If you set that for the filter, change it to 0.",
                         "fix": {"audio_backend_latency_offset_in_seconds": 0.0}, "fix_label": "Set my own offset to 0"})
        if t["offset"] + own < IR_LIMITS["offset"][0]:
            warn.append({"text": "This filter delays the sound by more than the second that can be compensated."})
    return warn


# ---- HATs and boot configuration --------------------------------------------
def hats():
    with open(f"{LIB}/hats.json") as f:
        return json.load(f)


def boot_text(hat_id, params, onboard):
    """Contents of airsleeve.txt, which config.txt loads through 'include'."""
    out = ["# Managed by AirSleeve (Settings > Output).", "dtoverlay="]
    if not onboard:
        out.append("dtparam=audio=off")
    if hat_id != "auto":
        hat = next((h for h in hats() if h["id"] == hat_id), None)
        if not hat:
            raise Invalid("Unknown HAT")
        bad = set(params) - set(hat.get("params", []))
        if bad:
            raise Invalid("Unknown HAT option")
        out += [f"# hat={hat_id}", "force_eeprom_read=0", ",".join([f"dtoverlay={hat['overlay']}", *params])]
    return "\n".join(out) + "\n"


def boot_state(text):
    hat = re.search(r"^# hat=(\S+)", text, re.M)
    ov = re.search(r"^dtoverlay=[^,\n]+((?:,[^\n,]+)*)$", text, re.M)
    return {"hat": hat[1] if hat else "auto",
            "params": [p for p in (ov[1].split(",") if ov else []) if p],
            "onboard": "dtparam=audio=off" not in text}
