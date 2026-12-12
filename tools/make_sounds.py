#!/usr/bin/env python3
"""Build the bridge's alert clips (firmware/data/sounds/<CATEGORY>.wav), see docs/SOUNDS.md.

Each clip is a short earcon that says how urgent the alert is, followed by a spoken name:

    urgent   error tone     CELL_SITE_SIMULATOR, TRACKER, DEAUTH, SKIMMER, ROGUE_AP, BLE_FLOOD
    fixed    glass chime    FLOCK, ALPR, ACOUSTIC, CRIME_CENTER, ROADSIDE, CAMERA
    mobile   question tone  BODYCAM, POLICE_GEAR, RADIO, DRONE, GLASSES, FLEET
    sensor   rising tone    IR_ILLUMINATOR, RF_STRONG, SUBGHZ_TX, ULTRASONIC_BEACON
    other    bong           OTHER, HACKING_GEAR, NEW_DEVICE, DEFAULT (earcon only)
    map      soft pluck     NEAR: GPS says a mapped camera from sites.bin is close; the radio heard nothing

Sources, both free to share with the firmware:
  * earcons: Kenney "Interface Sounds" 1.0, CC0 (https://kenney.nl/assets/interface-sounds).
    Download kenney_interfaceSounds.zip from https://opengameart.org/content/interface-sounds and unzip it.
  * speech: generated locally with Kokoro-82M (Apache-2.0 weights, https://huggingface.co/hexgrad/Kokoro-82M),
    voice bm_george by default.
    `pip install kokoro soundfile` (pulls torch; the model downloads on first run). --no-voice skips it.

Optional animal earcons (--animals DIR, a folder holding the files below from Wikimedia Commons): geese for
FLOCK, a pig for the police categories (POLICE_GEAR, BODYCAM, RADIO). The loudest stretch of each recording
replaces the tier earcon; the spoken name still follows. Credits go into SOURCES.txt.
  * "Geese Honking (loud).ogg", U.S. Fish and Wildlife Service, public domain
  * "Mudchute pig 1.ogg", Secretlondon, CC BY-SA 3.0 (default; the pig clips inherit it)
  * --pig grunt: "Pig grunt - Erdie.ogg", erdie (freesound), CC BY 3.0: credit required (written to SOURCES.txt)
  * --pig squeal: "618483 foleyhaven piglet-squeal-01.flac", Foleyhaven (freesound), CC0
https://commons.wikimedia.org/wiki/File:<name> for each.

Output: mono 8-bit G.711 mu-law WAV (--encoding pcm16 for 16-bit PCM, for firmware 0.5.0 and older), 16 kHz,
peak -6 dBFS; the finished set is checked against the 896 KB filesystem.
Needs ffmpeg on PATH (decodes the OGG earcons).

    python tools/make_sounds.py --kenney path/to/kenney_interfaceSounds
    python tools/make_sounds.py --kenney DIR --only FLOCK,TRACKER --voice af_heart --fx cyber
"""
import argparse
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FS_BYTES = 896 * 1024
MAX_SECONDS = 2.4  # a guard only; the 896 KB filesystem is the real limit

EARCONS = {  # tier -> Kenney Interface Sounds file
    "urgent": "error_006.ogg",
    "fixed": "glass_001.ogg",
    "mobile": "question_002.ogg",
    "sensor": "maximize_006.ogg",
    "other": "bong_001.ogg",
    "map": "pluck_001.ogg",
}

# category -> (tier, spoken text or None). Wording stays factual: CELL_SITE_SIMULATOR only ever comes from a
# Rayhunter warning, so the clip says that rather than claiming a simulator was found.
CLIPS = {
    "CELL_SITE_SIMULATOR": ("urgent", "Rayhunter warning"),
    "TRACKER": ("urgent", "Tracker following"),
    "DEAUTH": ("urgent", "Wi-Fi attack"),
    "SKIMMER": ("urgent", "Card skimmer"),
    # "Suspicious", not "rogue": the same name open and secured, or a burst of made-up networks, is a reason
    # to look, not proof of an attack. NEW_DEVICE (baseline mode) is often just a visitor's phone: not urgent.
    "ROGUE_AP": ("urgent", "Suspicious Wi-Fi"),
    "BLE_FLOOD": ("urgent", "Bluetooth flood"),
    "FLOCK": ("fixed", "Flock camera"),
    "ALPR": ("fixed", "Plate reader"),
    "ACOUSTIC": ("fixed", "Gunshot sensor"),
    "CRIME_CENTER": ("fixed", "Crime center"),
    "ROADSIDE": ("fixed", "Roadside sensor"),
    "CAMERA": ("fixed", "Camera"),
    "BODYCAM": ("mobile", "Body cam"),
    "POLICE_GEAR": ("mobile", "Police"),
    "RADIO": ("mobile", "Police radio"),
    "DRONE": ("mobile", "Drone"),
    "GLASSES": ("mobile", "Smart glasses"),
    "FLEET": ("mobile", "Fleet vehicle"),
    "IR_ILLUMINATOR": ("sensor", "Infrared light"),
    "RF_STRONG": ("sensor", "Strong signal"),
    "SUBGHZ_TX": ("sensor", "Radio transmitter"),
    "ULTRASONIC_BEACON": ("sensor", "Ultrasonic beacon"),
    "HACKING_GEAR": ("other", "Hacking gear"),
    "NEW_DEVICE": ("other", "New device"),
    "OTHER": ("other", "Surveillance device"),
    # Not a category: the bridge plays NEAR.wav for a known-site alert (firmware 0.6.0+, SND,NEAR). Its own
    # tone, and "mapped", because nothing was detected: the map says a camera is here.
    "NEAR": ("map", "Mapped camera"),
    "DEFAULT": ("other", None),
}

# Clips that only newer firmware ever asks for (the alert did not exist before). The soundboard leaves them
# out of the 16-bit set for firmware 0.5.0 and older, which could not fit them and would never play them.
SINCE = {"NEAR": "0.6.0", "ROGUE_AP": "0.7.0", "BLE_FLOOD": "0.7.0", "NEW_DEVICE": "0.7.0"}


PIGS = {  # --pig choice -> (file, credit)
    "grunt": ("Pig grunt - Erdie.ogg", "Pig grunt - Erdie.ogg by erdie (freesound.org), CC BY 3.0 "
              "(https://creativecommons.org/licenses/by/3.0/), trimmed and resampled"),
    "squeal": ("618483 foleyhaven piglet-squeal-01.flac", "piglet-squeal-01 by Foleyhaven (freesound.org), CC0 1.0"),
    "oink": ("Mudchute pig 1.ogg", "Mudchute pig 1.ogg by Secretlondon (Wikimedia Commons), CC BY-SA 3.0 "
             "(https://creativecommons.org/licenses/by-sa/3.0/), trimmed and resampled; this clip is CC BY-SA 3.0"),
}
GEESE = ("Geese Honking (loud).ogg", "Geese Honking (loud).ogg, U.S. Fish and Wildlife Service, public domain")
ANIMAL_CATS = {"FLOCK": "geese", "POLICE_GEAR": "pig", "BODYCAM": "pig", "RADIO": "pig"}
ANIMAL_SECONDS = 0.7


def loudest(x, rate, seconds):
    """The `seconds`-long stretch of x with the most energy."""
    n = int(seconds * rate)
    if len(x) <= n:
        return x
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    i = int(np.argmax(c[n:] - c[:-n]))
    return x[i:i + n].copy()


def decode(path, rate):
    """Any audio file -> mono float32 at `rate`, via ffmpeg."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
        check=True, capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32).copy()


def resample(x, src, dst):
    if src == dst:
        return x
    from scipy.signal import resample_poly
    g = np.gcd(src, dst)
    return resample_poly(x, dst // g, src // g).astype(np.float32)


def trim(x, rate, thresh=0.01, pad=0.02):
    idx = np.flatnonzero(np.abs(x) > thresh * max(np.abs(x).max(), 1e-9))
    if idx.size == 0:
        return x
    p = int(pad * rate)
    return x[max(idx[0] - p, 0):idx[-1] + p]


def fade(x, rate, ms=8):
    n = min(int(rate * ms / 1000), len(x) // 2)
    if n:
        ramp = np.linspace(0, 1, n, dtype=np.float32)
        x[:n] *= ramp
        x[-n:] *= ramp[::-1]
    return x


class Voice:
    def __init__(self, voice, speed):
        try:
            from kokoro import KPipeline
        except ImportError:
            sys.exit("kokoro not installed: pip install kokoro soundfile (or use --no-voice)")
        self.pipe = KPipeline(lang_code=voice[0], repo_id="hexgrad/Kokoro-82M")
        self.voice, self.speed = voice, speed

    def say(self, text, rate, speed=None):
        speed = speed or self.speed
        parts = [np.asarray(a, dtype=np.float32) for _, _, a in self.pipe(text, voice=self.voice, speed=speed)]
        return resample(np.concatenate(parts), 24000, rate)


def comb(x, rate, ms, feedback):
    """Feedback comb filter: the metallic ring of a voice in a tube."""
    from scipy.signal import lfilter
    d = max(int(rate * ms / 1000), 1)
    a = np.zeros(d + 1); a[0], a[d] = 1.0, -feedback
    return lfilter([1.0 - feedback], a, x).astype(np.float32)


def ring(x, rate, hz, mix):
    t = np.arange(len(x)) / rate
    return (x * (1 - mix + mix * np.sin(2 * np.pi * hz * t))).astype(np.float32)


def crush(x, hold, bits):
    """Sample-and-hold by `hold` samples, then quantize to `bits`: lo-fi digital grit."""
    y = np.repeat(x[::hold], hold)[: len(x)]
    q = 2 ** (bits - 1)
    return (np.round(y * q) / q).astype(np.float32)


def band(x, rate, lo, hi):
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(4, [lo, hi], btype="band", fs=rate, output="sos"), x).astype(np.float32)


def norm(x):
    return x / max(np.abs(x).max(), 1e-9)


# Voice effects, applied to the speech only (the earcon stays clean). All processing is our own, so the
# result keeps Kokoro's Apache-2.0 terms.
FX = {
    "none": lambda x, r: x,
    # robot: ring modulation at a low pitch (classic sci-fi robot) plus a short metallic comb
    "robot": lambda x, r: comb(ring(norm(x), r, 50, 0.8), r, 5, 0.5),
    # cyber: light comb + bit-crush, mixed with the dry voice so it stays clear on a small speaker
    "cyber": lambda x, r: 0.45 * norm(x) + 0.55 * norm(crush(comb(norm(x), r, 3, 0.45), 2, 6)),
    # radio: police-radio band (400-3000 Hz) with soft clipping
    "radio": lambda x, r: np.tanh(4 * norm(band(x, r, 400, 3000))).astype(np.float32),
    # glitch: cyber plus a stutter on the first syllable
    "glitch": lambda x, r: glitch(FX["cyber"](x, r), r),
}


def glitch(x, rate, ms=70, repeats=2):
    n = int(rate * ms / 1000)
    if len(x) < 3 * n:
        return x
    head = fade(x[:n].copy(), rate, 4)
    return np.concatenate([head] * repeats + [x]).astype(np.float32)


def mulaw_encode(x):
    """float -1..1 -> G.711 mu-law bytes: nearest decodable value, via ffmpeg's 14-bit lookup table, so the
    output is byte-identical to ffmpeg's pcm_mulaw (tools/sounds/sounds.js builds the same table)."""
    s = np.round(np.clip(x, -1, 1) * 32767).astype(np.int32)
    return _mulaw_table()[(s + 32768) >> 2]


def mulaw_decode(u):
    """The bridge's decoder (firmware/lib/common/wav.h), for one byte."""
    u = ~u & 0xFF
    t = ((u & 0x0F) << 3) + 0x84
    t <<= (u & 0x70) >> 4
    return (0x84 - t) if (u & 0x80) else (t - 0x84)


def _mulaw_table():
    """ffmpeg's build_xlaw_table (libavcodec/pcm_tablegen.h) for mu-law: 14-bit linear -> code."""
    if not hasattr(_mulaw_table, "t"):
        t = np.zeros(16384, np.uint8)
        t[8192] = 0xFF
        j = 1
        for i in range(127):
            v = (mulaw_decode(i ^ 0xFF) + mulaw_decode((i + 1) ^ 0xFF) + 4) >> 3
            while j < v:
                t[8192 - j], t[8192 + j] = i ^ 0x7F, i ^ 0xFF
                j += 1
        while j < 8192:
            t[8192 - j], t[8192 + j] = 127 ^ 0x7F, 127 ^ 0xFF
            j += 1
        t[0] = t[1]
        _mulaw_table.t = t
    return _mulaw_table.t


WAV_HEADER = {"mulaw": 58, "pcm16": 44}      # bytes before the samples
WAV_BYTES_PER_SAMPLE = {"mulaw": 1, "pcm16": 2}


def write_wav(path, x, rate, encoding="mulaw"):
    """mulaw (default): 8-bit G.711, half the size; needs bridge firmware 0.5.1 or newer.
    pcm16: plays on any firmware."""
    if encoding == "pcm16":
        pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(pcm.tobytes())
        return
    import struct
    data = mulaw_encode(x).tobytes()
    fmt = struct.pack("<HHIIHHH", 7, 1, rate, rate, 1, 8, 0)          # WAVE_FORMAT_MULAW, mono, 8-bit, cbSize 0
    body = (b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
            + b"fact" + struct.pack("<II", 4, len(data))                 # non-PCM WAVs carry a sample count
            + b"data" + struct.pack("<I", len(data)) + data + (b"\0" if len(data) & 1 else b""))
    Path(path).write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


class Builder:
    """Renders clips for one voice/effect, with or without the animal earcons."""

    def __init__(self, kenney, rate, peak_db, animals=None, pig="oink"):
        if not shutil.which("ffmpeg"):
            sys.exit("ffmpeg not found on PATH")
        files = {p.name: p for p in Path(kenney).rglob("*.ogg")}
        missing = [f for f in EARCONS.values() if f not in files]
        if missing:
            sys.exit(f"not in {kenney}: {', '.join(missing)}")
        self.rate, self.peak = rate, 10 ** (peak_db / 20)
        self.earcon = {t: fade(trim(decode(files[f], rate), rate), rate) for t, f in EARCONS.items()}
        self.gap = np.zeros(int(0.06 * rate), dtype=np.float32)
        self.credits = ["Earcons: Kenney Interface Sounds 1.0 (www.kenney.nl), CC0 1.0."]
        self.animal = {}
        if animals:
            for kind, (fname, credit) in {"geese": GEESE, "pig": PIGS[pig]}.items():
                path = Path(animals) / fname
                if not path.exists():
                    sys.exit(f"missing {path} (https://commons.wikimedia.org/wiki/File:{fname.replace(' ', '_')})")
                self.animal[kind] = fade(trim(loudest(decode(path, rate), rate, ANIMAL_SECONDS), rate), rate)
                self.credits.append(
                    f"{kind} ({', '.join(c for c, k in ANIMAL_CATS.items() if k == kind)}): {credit}.")
        self.voices = {}
        self.speech = {}

    def say(self, voice, fx, speed, text):
        key = (voice, fx, speed, text)
        if key not in self.speech:
            if voice not in self.voices:
                self.voices[voice] = Voice(voice, speed)
            r = self.rate
            self.speech[key] = norm(fade(FX[fx](trim(self.voices[voice].say(text, r, speed), r), r), r))
        return self.speech[key]

    def clip(self, cat, voice=None, fx="none", speed=1.1, animals=False):
        """-> (samples, earcon name). voice None = earcon only."""
        tier, text = CLIPS[cat]
        kind = ANIMAL_CATS.get(cat) if animals else None
        parts = [norm(self.animal[kind] if kind else self.earcon[tier])]
        if voice and text:
            parts += [self.gap, self.say(voice, fx, speed, text)]
        x = np.concatenate(parts)
        if len(x) > MAX_SECONDS * self.rate:
            print(f"  {cat}: {len(x) / self.rate:.2f} s, cut to {MAX_SECONDS} s", file=sys.stderr)
            x = x[: int(MAX_SECONDS * self.rate)]
        return fade(x * self.peak, self.rate), kind or tier


def speech_credit(voice, fx):
    if not voice:
        return None
    return f"Speech: Kokoro-82M (Apache-2.0), voice {voice}" + ("" if fx == "none" else f", effect {fx}") + \
        ", generated by tools/make_sounds.py."


# Voices offered on the soundboard page (tools/sounds/): key -> (Kokoro voice or None, effect, speed, label).
# Slower voices get a higher speed so every full set stays near the 896 KB filesystem.
SOUNDBOARD_VOICES = {
    "heart": ("af_heart", "none", 1.1, "US English, female"),
    "michael": ("am_michael", "none", 1.15, "US English, male"),
    "emma": ("bf_emma", "none", 1.2, "British English, female"),
    "george": ("bm_george", "none", 1.35, "British English, male (default)"),
    "cyber": ("af_heart", "cyber", 1.1, "Cyber: bit-crushed, metallic, still clear"),
    "robot": ("am_onyx", "robot", 1.2, "Robot: ring-modulated sci-fi voice"),
    "tones": (None, "none", 1.0, "No voice: sounds only, smallest"),
}
SOUNDBOARD_THEMES = {"standard": "Standard: tones", "animals": "Animals: geese for Flock, a pig for police"}


def write_mp3(path, x, rate, kbps=32):
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "-",
                    "-c:a", "libmp3lame", "-b:a", f"{kbps}k", str(path)], input=pcm, check=True)


def soundboard(b, out, only=None):
    """MP3 previews of every voice x theme + sounds.json for tools/sounds/. The page turns the chosen set back
    into 16-bit WAVs in the browser, so only small MP3s are kept in git.
    only = clips to (re)make; the others keep their files and their entries in sounds.json."""
    import json
    out.mkdir(parents=True, exist_ok=True)
    old = json.loads((out / "sounds.json").read_text()) if only else None
    manifest = {"rate": b.rate, "fs_bytes": FS_BYTES, "max_seconds": MAX_SECONDS,
                "themes": SOUNDBOARD_THEMES, "voices": {}, "categories": [], "credits": {}}
    for cat, (tier, text) in CLIPS.items():
        manifest["categories"].append({"cat": cat, "tier": tier, "text": text, "animal": ANIMAL_CATS.get(cat)})
        if cat in SINCE:
            manifest["categories"][-1]["since"] = SINCE[cat]
    manifest["credits"]["standard"] = b.credits[:1]
    manifest["credits"]["animals"] = b.credits
    for key, (voice, fx, speed, label) in SOUNDBOARD_VOICES.items():
        d = out / key
        d.mkdir(exist_ok=True)
        entry = {"label": label, "kokoro": voice, "fx": fx, "speed": speed, "credit": speech_credit(voice, fx), "clips": {}}
        made = 0
        for theme in SOUNDBOARD_THEMES:
            kept = old["voices"][key]["clips"].get(theme, {}) if old else {}
            for cat in CLIPS:
                if theme == "animals" and cat not in ANIMAL_CATS:
                    continue
                if only and cat not in only:
                    if cat in kept:
                        entry["clips"].setdefault(theme, {})[cat] = kept[cat]
                    continue
                made += 1
                x, _ = b.clip(cat, voice, fx, speed, animals=(theme == "animals"))
                name = f"{cat}.mp3" if theme == "standard" else f"{cat}.animals.mp3"
                write_mp3(d / name, x, b.rate)
                entry["clips"].setdefault(theme, {})[cat] = {"file": f"{key}/{name}", "samples": len(x)}
        manifest["voices"][key] = entry
        print(f"  {key}: {len(entry['clips']['standard'])} clips ({made} made now)")
    (out / "sounds.json").write_text(json.dumps(manifest, indent=1))
    print(f"soundboard -> {out}")


DEFAULT_VOICE = "bm_george"
BLOCK, BLOCK_BUDGET = 4096, 220              # LittleFS: whole blocks per file + 4, checked with littlefs-python


def fs_blocks(sizes):
    return sum(-(-s // (BLOCK - 8)) for s in sizes) + 4


def default_speed(voice, fx):
    """The soundboard's speed for this voice, so a script build matches what the page plays."""
    for kokoro, vfx, speed, _ in SOUNDBOARD_VOICES.values():
        if kokoro == voice and vfx == fx:
            return speed
    for kokoro, _, speed, _ in SOUNDBOARD_VOICES.values():
        if kokoro == voice:
            return speed
    return 1.1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kenney", required=True, type=Path, help="unzipped Kenney Interface Sounds folder")
    ap.add_argument("--out", type=Path, default=ROOT / "firmware" / "data" / "sounds")
    ap.add_argument("--rate", type=int, default=16000)
    ap.add_argument("--voice", default=DEFAULT_VOICE, help="Kokoro voice (bm_george, af_heart, am_michael, ...)")
    ap.add_argument("--speed", type=float, help="speech speed (default: the soundboard's for that voice)")
    ap.add_argument("--fx", choices=list(FX), default="none", help="voice effect (robot, cyber, radio, glitch)")
    ap.add_argument("--peak-db", type=float, default=-6.0, help="peak level in dBFS (beeps are about -12)")
    ap.add_argument("--encoding", choices=["mulaw", "pcm16"], default="mulaw",
                    help="mulaw: half the size, needs firmware 0.5.1+; pcm16: any firmware")
    ap.add_argument("--no-voice", action="store_true", help="earcons only, no Kokoro")
    ap.add_argument("--only", help="comma-separated categories to build (others in --out are kept)")
    ap.add_argument("--animals", type=Path, help="folder with the geese/pig recordings (see the docstring)")
    ap.add_argument("--pig", choices=sorted(PIGS), default="oink")
    ap.add_argument("--soundboard", type=Path, metavar="DIR",
                    help="instead: MP3 previews of every voice and theme for the soundboard page "
                         "(tools/sounds/clips); needs --animals. With --only, just those clips are remade")
    a = ap.parse_args()

    b = Builder(a.kenney, a.rate, a.peak_db, a.animals, a.pig)
    if a.soundboard:
        if not a.animals:
            sys.exit("--soundboard needs --animals")
        only = a.only.split(",") if a.only else None
        if only and [c for c in only if c not in CLIPS]:
            sys.exit(f"unknown categories: {', '.join(c for c in only if c not in CLIPS)}")
        return soundboard(b, a.soundboard, only)

    cats = a.only.split(",") if a.only else list(CLIPS)
    unknown = [c for c in cats if c not in CLIPS]
    if unknown:
        sys.exit(f"unknown categories: {', '.join(unknown)}")
    voice = None if a.no_voice else a.voice
    speed = a.speed or default_speed(a.voice, a.fx)

    a.out.mkdir(parents=True, exist_ok=True)
    if not a.only:      # a full build is the whole set: drop clips of categories left out
        for old in a.out.glob("*.wav"):
            if old.stem in CLIPS and old.stem not in cats:
                old.unlink()
                print(f"removed {old.name} (not in this set)")
    for cat in cats:
        x, kind = b.clip(cat, voice, a.fx, speed, animals=bool(a.animals))
        path = a.out / f"{cat}.wav"
        write_wav(path, x, a.rate, a.encoding)
        print(f"{path.name:24s} {len(x) / a.rate:4.2f} s {path.stat().st_size // 1024:4d} KB  {kind:6s} "
              f"{CLIPS[cat][1] or ''}")

    credits = b.credits + [c for c in [speech_credit(voice, a.fx)] if c]
    (a.out / "SOURCES.txt").write_text("\n".join(credits) + "\n")
    sizes = [f.stat().st_size for f in a.out.iterdir() if f.is_file()]
    blocks = fs_blocks(sizes)
    print(f"{a.out}: {sum(sizes) // 1024} KB, {blocks} of {FS_BYTES // BLOCK} filesystem blocks (budget {BLOCK_BUDGET})")
    if blocks > BLOCK_BUDGET:
        sys.exit("too big for the bridge filesystem: leave out categories with --only (FLEET and HACKING_GEAR are "
                 "off on the device by default)" + ("" if a.encoding == "mulaw" else ", or use --encoding mulaw"))


if __name__ == "__main__":
    main()
