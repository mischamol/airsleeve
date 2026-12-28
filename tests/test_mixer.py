"""Mixer output as given by a PCM5122 HAT (HiFiBerry DAC+, IQaudIO and similar). Requires aiohttp and dbus-fast."""
import os, sys, tempfile
T = tempfile.mkdtemp(); os.environ.update(AIRSLEEVE_STATE=T, AIRSLEEVE_RUN=T)
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "../rootfs/usr/lib/airsleeve"))
import server

m = server.parse_mixer("""Simple mixer control 'DSP Program',0
  Capabilities: enum
  Items: 'FIR interpolation with de-emphasis' 'Low latency IIR with de-emphasis' 'Ringing-less low latency FIR'
  Item0: 'Ringing-less low latency FIR'
Simple mixer control 'Analogue',0
  Capabilities: pvolume
  Playback channels: Front Left - Front Right
  Limits: Playback 0 - 1
  Mono:
  Front Left: Playback 1 [100%] [0.00dB]
  Front Right: Playback 1 [100%] [0.00dB]
Simple mixer control 'Auto Mute',0
  Capabilities: pswitch
  Playback channels: Front Left - Front Right
  Mono:
  Front Left: Playback [on]
  Front Right: Playback [on]
Simple mixer control 'Digital',0
  Capabilities: pvolume pswitch
  Playback channels: Front Left - Front Right
  Limits: Playback 0 - 207
  Mono:
  Front Left: Playback 165 [80%] [-21.00dB] [on]
  Front Right: Playback 165 [80%] [-21.00dB] [on]
""")
d = {x["name"]: x for x in m}
assert m[0]["id"] == "Digital,0" and m[0]["volume"] == {"percent": 80, "db": "-21.00"} and m[0]["switch"]
assert d["DSP Program"]["value"] == "Ringing-less low latency FIR" and len(d["DSP Program"]["enum"]) == 3
assert "volume" not in d["Auto Mute"] and d["Auto Mute"]["switch"]
assert "volume" in d["Analogue"]
print("mixer OK")
