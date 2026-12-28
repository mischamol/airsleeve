"""Gedeelde kern: instellingenschema, opslag, audioapparaten en config-generator."""
import ctypes, json, os, re, tempfile

STATE = os.environ.get("AIRSLEEVE_STATE", "/var/lib/airsleeve")
RUN = os.environ.get("AIRSLEEVE_RUN", "/run/airsleeve")
LIB = os.path.dirname(os.path.abspath(__file__))
SETTINGS = f"{STATE}/settings.json"
IR_DIR = f"{STATE}/ir"
CONF = f"{RUN}/shairport-sync.conf"
BOOT_TXT = "/boot/firmware/airsleeve.txt"


class Invalid(ValueError):
    """Ongeldige invoer; de tekst is bedoeld voor de gebruiker."""


# ---- Schema -----------------------------------------------------------------
# conf: pad in shairport-sync.conf. Waarde None/"" = weglaten (shairport-standaard).
# kind bepaalt validatie en weergave; "yn"/"onoff" zijn schakelaars.
def S(key, group, label, kind, default, conf=None, **kw):
    return dict(key=key, group=group, label=label, kind=kind, default=default, conf=conf, **kw)


SCHEMA = [
    S("name", "airplay", "Naam in AirPlay", "str", "%H", "general.name", max=50,
      help="%H wordt vervangen door de hostnaam."),
    S("password", "airplay", "AirPlay-wachtwoord", "str", "", "general.password", max=64,
      help="Leeg laten voor geen wachtwoord."),
    S("service_type", "airplay", "Protocol", "enum", "auto", "general.service_type",
      options=[["auto", "Automatisch (AirPlay 2)"], ["airplay2", "Alleen AirPlay 2"], ["classic", "Klassiek (AirPlay 1)"]],
      help="Klassiek is nodig voor bijvoorbeeld Apple Music op Windows."),
    S("playback_mode", "airplay", "Kanalen", "enum", "stereo", "general.playback_mode",
      options=[["stereo", "Stereo"], ["mono", "Mono"], ["reverse stereo", "Links/rechts omgewisseld"],
               ["both left", "Beide links"], ["both right", "Beide rechts"]]),
    S("allow_session_interruption", "airplay", "Ander apparaat mag overnemen", "yn", False,
      "sessioncontrol.allow_session_interruption", help="Alleen voor klassiek AirPlay; AirPlay 2 staat dit altijd toe."),
    S("session_timeout", "airplay", "Sessie vrijgeven na", "int", 60, "sessioncontrol.session_timeout",
      min=5, max=600, unit="s"),

    S("volume_mode", "volume", "Volumeregeling", "enum", "software", None,
      options=[["software", "Software"], ["hardware", "Hardware (in de DAC)"], ["fixed", "Vast op 100%"]],
      help="Hardware gebruikt de regelaar van de DAC. Loudness werkt alleen met softwareregeling."),
    S("mixer_control", "volume", "Hardwareregelaar", "str", "", None, max=64),
    S("volume_control_profile", "volume", "Volumecurve", "enum", "standard", "general.volume_control_profile",
      options=[["standard", "Standaard"], ["flat", "Lineair in dB"], ["dasl_tapered", "Gelijkmatig (dasl)"]]),
    S("volume_range_db", "volume", "Volumebereik", "int", None, "general.volume_range_db", min=30, max=150, unit="dB",
      help="Leeg: volledig bereik van de regelaar."),
    S("volume_max_db", "volume", "Maximaal volume", "float", None, "general.volume_max_db", min=-96.0, max=24.0, step=0.5,
      unit="dB", help="Begrenst het hardste niveau. Leeg: geen grens."),
    S("volume_control_combined_hardware_priority", "volume", "Eerst hardware dempen", "yn", False,
      "general.volume_control_combined_hardware_priority"),
    S("default_airplay_volume", "volume", "Beginvolume", "float", -24.0, "general.default_airplay_volume",
      min=-30.0, max=0.0, step=0.5, unit="dB"),

    S("convolution_enabled", "dsp", "Convolutiefilter", "yn", False, "dsp.convolution_enabled", live=True),
    S("ir_files", "dsp", "Impulsresponsen", "irlist", [], None, live=True),
    S("convolution_gain", "dsp", "Versterking na filter", "float", -4.0, "dsp.convolution_gain", min=-60.0, max=18.0,
      step=0.5, unit="dB", live=True, help="Verlaag dit als je vervorming hoort."),
    S("convolution_max_length_in_seconds", "dsp", "Maximale filterlengte", "float", 1.0,
      "dsp.convolution_max_length_in_seconds", min=0.05, max=10.0, step=0.05, unit="s", live=True),
    S("convolution_thread_pool_size", "dsp", "Rekenthreads", "int", 2, "dsp.convolution_thread_pool_size", min=1, max=4),
    S("loudness_enabled", "dsp", "Loudness", "yn", False, "dsp.loudness_enabled", live=True),
    S("loudness_reference_volume_db", "dsp", "Referentieniveau", "float", -16.0, "dsp.loudness_reference_volume_db",
      min=-60.0, max=0.0, step=0.5, unit="dB", live=True,
      help="Onder dit volume worden lage tonen geleidelijk versterkt."),

    S("output_device", "output", "Uitgang", "str", "auto", None, max=128),
    S("output_rate", "output", "Samplerate", "enum", "auto", "alsa.output_rate", numeric=True,
      options=[["auto", "Automatisch"]] + [[str(r), f"{r/1000:g} kHz".replace(".", ",")] for r in (44100, 48000, 88200, 96000, 176400, 192000)]),
    S("output_format", "output", "Bitdiepte", "enum", "auto", "alsa.output_format",
      options=[["auto", "Automatisch"], ["S16_LE", "16 bit"], ["S24_LE", "24 bit"], ["S24_3LE", "24 bit (3 bytes)"], ["S32_LE", "32 bit"]]),
    S("output_channels", "output", "Aantal kanalen", "enum", "2", "alsa.output_channels", numeric=True,
      options=[["auto", "Automatisch"], ["2", "2 (stereo)"], ["6", "6 (5.1)"], ["8", "8 (7.1)"]]),
    S("disable_standby_mode", "output", "DAC wakker houden", "enum", "never", "alsa.disable_standby_mode",
      options=[["never", "Nooit"], ["auto", "Tijdens een sessie"], ["always", "Altijd"]],
      help="Voorkomt plopgeluiden bij DACs die in slaapstand gaan."),
    S("use_hardware_mute_if_available", "output", "Dempen in hardware", "yn", False, "alsa.use_hardware_mute_if_available"),

    S("interpolation", "sync", "Interpolatie", "enum", "auto", "general.interpolation",
      options=[["auto", "Automatisch"], ["soxr", "soxr (beste kwaliteit)"], ["vernier", "vernier (zuinig)"], ["basic", "basic"]]),
    S("audio_backend_latency_offset_in_seconds", "sync", "Vertragingscorrectie", "float", 0.0,
      "general.audio_backend_latency_offset_in_seconds", min=-1.0, max=1.0, step=0.005, unit="s",
      help="Negatief: geluid eerder afspelen, bijvoorbeeld bij een trage versterker."),
    S("drift_tolerance_in_seconds", "sync", "Toegestane afwijking", "float", 0.002, "general.drift_tolerance_in_seconds",
      min=0.0, max=0.1, step=0.001, unit="s"),
    S("resync_threshold_in_seconds", "sync", "Hersynchroniseren boven", "float", 0.05, "general.resync_threshold_in_seconds",
      min=0.0, max=1.0, step=0.01, unit="s"),
    S("audio_backend_buffer_desired_length_in_seconds", "sync", "Uitvoerbuffer", "float", 0.2,
      "general.audio_backend_buffer_desired_length_in_seconds", min=0.05, max=1.0, step=0.05, unit="s"),
    S("audio_decoded_buffer_desired_length_in_seconds", "sync", "Decodeerbuffer", "float", 1.0,
      "general.audio_decoded_buffer_desired_length_in_seconds", min=0.2, max=10.0, step=0.1, unit="s"),
    S("lossless_mode", "sync", "Lossless toestaan", "onoff", True, "general.lossless_mode"),
    S("airplay_2_44100_only_mode", "sync", "Alleen 44,1 kHz (AirPlay 2)", "onoff", False, "general.airplay_2_44100_only_mode"),
    S("use_mmap_if_available", "sync", "MMAP-uitvoer", "yn", False, "alsa.use_mmap_if_available"),
    S("period_size", "sync", "ALSA-periode", "int", None, "alsa.period_size", min=32, max=65536),
    S("buffer_size", "sync", "ALSA-buffer", "int", None, "alsa.buffer_size", min=128, max=1048576),
    S("log_verbosity", "sync", "Logniveau", "int", 0, "diagnostics.log_verbosity", min=0, max=3),
    S("statistics", "sync", "Statistieken in log", "yn", False, "diagnostics.statistics"),

    S("kiosk_enabled", "display", "Lokaal scherm gebruiken", "yn", True, scope="kiosk"),
    S("kiosk_output", "display", "Beeldscherm", "str", "auto", scope="kiosk", max=32),
    S("kiosk_rotation", "display", "Rotatie", "enum", "normal", scope="kiosk",
      options=[["normal", "0°"], ["90", "90°"], ["180", "180°"], ["270", "270°"]]),
    S("kiosk_scale", "display", "Schaal", "int", 150, scope="kiosk", min=75, max=300, step=5, unit="%"),
    S("kiosk_blank_minutes", "display", "Scherm uit na", "int", 10, scope="ui", min=0, max=240, unit="min",
      help="Bij geen aanraking én geen muziek. 0 = nooit."),
    S("kiosk_brightness", "display", "Helderheid", "int", 80, scope="ui", min=5, max=100, unit="%"),
]
BY_KEY = {s["key"]: s for s in SCHEMA}


def validate(key, value):
    s = BY_KEY.get(key)
    if not s:
        raise Invalid(f"Onbekende instelling: {key}")
    k, label = s["kind"], s["label"]
    if value is None or (value == "" and k in ("int", "float")):
        if s["default"] is None:
            return None
        raise Invalid(f"{label}: waarde ontbreekt")
    if k in ("yn", "onoff"):
        if not isinstance(value, bool):
            raise Invalid(f"{label}: verwacht aan of uit")
        return value
    if k in ("int", "float"):
        if isinstance(value, bool):
            raise Invalid(f"{label}: geen getal")
        try:
            f = float(value)
        except (TypeError, ValueError):
            raise Invalid(f"{label}: geen getal")
        if not s["min"] <= f <= s["max"]:  # vangt ook NaN
            raise Invalid(f"{label}: moet tussen {s['min']} en {s['max']} liggen")
        return int(f) if k == "int" else f
    if k == "enum":
        if value not in [o[0] for o in s["options"]]:
            raise Invalid(f"{label}: ongeldige keuze")
        return value
    if k == "irlist":
        if not isinstance(value, list) or len(value) > 16:
            raise Invalid(f"{label}: ongeldige lijst")
        for n in value:
            ir_path(n)
        return list(dict.fromkeys(value))
    if not isinstance(value, str) or len(value) > s["max"] or re.search(r"[\x00-\x1f\x7f]", value):
        raise Invalid(f"{label}: ongeldige tekst (maximaal {s['max']} tekens)")
    if key == "name" and not value.strip():
        raise Invalid("Naam in AirPlay mag niet leeg zijn")
    if key == "output_device" and not re.fullmatch(r"auto|[A-Za-z0-9_:=,.-]+", value):
        raise Invalid("Ongeldig audioapparaat")
    if key == "kiosk_output" and not re.fullmatch(r"auto|[A-Za-z0-9-]+", value):
        raise Invalid("Ongeldig beeldscherm")
    return value


def load():
    """Opgeslagen waarden over de standaarden heen; kapotte waarden vallen terug op standaard."""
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
    """Schrijft alleen afwijkingen van de standaard, en alleen als er echt iets wijzigt."""
    text = json.dumps({k: v for k, v in values.items() if v != BY_KEY[k]["default"]}, indent=1, ensure_ascii=False)
    try:
        with open(SETTINGS) as f:
            if f.read() == text:
                return False
    except FileNotFoundError:
        pass
    write_atomic(SETTINGS, text, 0o600)
    return True


# ---- Impulsresponsen --------------------------------------------------------
IR_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.(wav|flac|aiff?|w64)", re.I)


def ir_path(name):
    if not isinstance(name, str) or not IR_NAME.fullmatch(name):
        raise Invalid("Ongeldige bestandsnaam voor impulsrespons")
    return f"{IR_DIR}/{name}"


class _SFInfo(ctypes.Structure):
    _fields_ = [("frames", ctypes.c_int64), ("samplerate", ctypes.c_int), ("channels", ctypes.c_int),
                ("format", ctypes.c_int), ("sections", ctypes.c_int), ("seekable", ctypes.c_int)]


def sound_info(path):
    """Leest het bestand met libsndfile, dezelfde bibliotheek die shairport-sync gebruikt."""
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


def ir_list():
    out = []
    for n in sorted(os.listdir(IR_DIR)) if os.path.isdir(IR_DIR) else []:
        if IR_NAME.fullmatch(n):
            info = sound_info(ir_path(n))
            if info:
                out.append({"name": n, **info})
    return out


# ---- Audioapparaten ---------------------------------------------------------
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
                "name": {"hdmi": "HDMI " + (cid[-1] if cid[-1].isdigit() else ""), "jack": "Hoofdtelefoonuitgang"}
                        .get(kind, name).strip() + (f" ({dev})" if len(pcms) > 1 else ""),
                "busy": "closed" not in (_read(f"{d}/{p}/sub0/status") or "closed"),
            })
    return out


PREFERENCE = ["i2s", "usb", "jack", "hdmi", "virtual"]


def resolve_device(setting, devs):
    """Kiest het apparaat: het ingestelde, of bij 'auto' HAT > USB > jack > HDMI."""
    if setting != "auto":
        return next((d for d in devs if d["id"] == setting), None)
    return min(devs, key=lambda d: PREFERENCE.index(d["kind"]), default=None)


# ---- Generator --------------------------------------------------------------
def _quote(s):
    # "${" start variabelesubstitutie in shairport-sync, "$${" is de letterlijke vorm.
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
    if v["ir_files"]:
        conf["dsp"]["convolution_ir_files"] = _quote(ir_setting(v))
    conf["metadata"] = {"enabled": '"yes"', "include_cover_art": '"yes"',
                        "cover_art_cache_directory": '"/run/shairport-sync/art"',
                        "pipe_name": '"/run/shairport-sync/metadata"'}
    out = ["// Automatisch gemaakt door AirSleeve. Wijzigingen hier gaan verloren."]
    for sec, items in conf.items():
        out += [f"{sec} =", "{"] + [f"  {k} = {t};" for k, t in items.items()] + ["};"]
    return "\n".join(out) + "\n"


def ir_setting(v):
    return ",".join(ir_path(n) for n in v["ir_files"])


def khz(r):
    return f"{r/1000:g} kHz".replace(".", ",")


def check(v, irs):
    """Harde conflicten (Invalid) en waarschuwingen over combinaties van instellingen."""
    names = {i["name"] for i in irs}
    if v["convolution_enabled"]:
        if not v["ir_files"]:
            raise Invalid("Kies eerst een impulsrespons voordat je het convolutiefilter aanzet.")
        missing = [n for n in v["ir_files"] if n not in names]
        if missing:
            raise Invalid("Impulsrespons ontbreekt: " + ", ".join(missing))
    if v["loudness_enabled"] and v["volume_mode"] == "hardware":
        raise Invalid("Loudness werkt alleen met softwarevolume. Zet de volumeregeling eerst op Software.")
    if v["volume_mode"] == "hardware" and not re.fullmatch(r".+,\d+", v["mixer_control"]):
        raise Invalid("Kies een hardwareregelaar van de DAC, of gebruik softwarevolume.")
    warn = []
    if v["loudness_enabled"] and v["volume_mode"] == "fixed":
        warn.append({"text": "Loudness heeft geen effect zolang het volume vast op 100% staat."})
    if v["convolution_enabled"]:
        ch = None if v["output_channels"] == "auto" else int(v["output_channels"])
        have = {i["rate"] for i in irs if i["name"] in v["ir_files"] and i["channels"] in (1, ch or 2)}
        want = {44100, 48000} if v["output_rate"] == "auto" else {int(v["output_rate"])}
        if want - have:
            rates = " en ".join(khz(r) for r in sorted(want - have))
            w = {"text": f"Er is geen passende impulsrespons voor {rates}. Op die samplerate werkt het filter niet."}
            usable = sorted(r for r in have if str(r) in [o[0] for o in BY_KEY["output_rate"]["options"]])
            if usable:
                w["fix"] = {"output_rate": str(usable[-1])}
                w["fix_label"] = "Uitgang vastzetten op " + khz(usable[-1])
            warn.append(w)
    return warn


# ---- HATs en opstartconfiguratie --------------------------------------------
def hats():
    with open(f"{LIB}/hats.json") as f:
        return json.load(f)


def boot_text(hat_id, params, onboard):
    """Inhoud van airsleeve.txt, dat via 'include' in config.txt wordt geladen."""
    out = ["# Beheerd door AirSleeve (Instellingen > Uitgang).", "dtoverlay="]
    if not onboard:
        out.append("dtparam=audio=off")
    if hat_id != "auto":
        hat = next((h for h in hats() if h["id"] == hat_id), None)
        if not hat:
            raise Invalid("Onbekende HAT")
        bad = set(params) - set(hat.get("params", []))
        if bad:
            raise Invalid("Onbekende HAT-optie")
        out += [f"# hat={hat_id}", "force_eeprom_read=0", ",".join([f"dtoverlay={hat['overlay']}", *params])]
    return "\n".join(out) + "\n"


def boot_state(text):
    hat = re.search(r"^# hat=(\S+)", text, re.M)
    ov = re.search(r"^dtoverlay=[^,\n]+((?:,[^\n,]+)*)$", text, re.M)
    return {"hat": hat[1] if hat else "auto",
            "params": [p for p in (ov[1].split(",") if ov else []) if p],
            "onboard": "dtparam=audio=off" not in text}
