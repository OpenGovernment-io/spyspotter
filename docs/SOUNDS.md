# Sound clips (Pro and Sweep)

The Pro and Sweep bridge (XIAO ESP32-C3 + MAX98357A) can play a recorded WAV clip for each alert category
in place of the built-in beeps. Mini and Logger use a piezo buzzer and can only beep.

Status: builds, and the WAV reader has host tests (`tools/test_wav.cpp`). Clips have not yet been played
on real hardware.

## Which file plays

When an alert comes in, the bridge looks in its flash filesystem in this order:

1. `/sounds/<CATEGORY>.wav`, e.g. `/sounds/FLOCK.wav`
2. `/sounds/DEFAULT.wav`
3. the built-in tone pattern for that category

Names are case-sensitive and must match the category exactly. Signature categories: `FLOCK`, `ALPR`,
`ACOUSTIC`, `BODYCAM`, `POLICE_GEAR`, `RADIO`, `CAMERA`, `CRIME_CENTER`, `ROADSIDE`, `FLEET`, `GLASSES`,
`TRACKER`, `DRONE`, `SKIMMER`, `HACKING_GEAR`, `OTHER`. Sensor categories: `DEAUTH`, `CELL_SITE_SIMULATOR`,
`IR_ILLUMINATOR`, `RF_STRONG`, `SUBGHZ_TX`, `ULTRASONIC_BEACON`, `ROGUE_AP`, `BLE_FLOOD`, `NEW_DEVICE`
(see [DATA_FORMAT.md](DATA_FORMAT.md)).
`/sounds/NEAR.wav`, if present, plays when GPS says a known camera from `sites.bin` is close (firmware
0.6.0); without it that alert uses `DEFAULT.wav` or the beeps. `make_sounds.py` and the soundboard make it:
a soft pluck and "Mapped camera", unlike any detection clip, because nothing was detected.

You only need files for the categories you care about. The rest fall back to `DEFAULT.wav` or the beeps.

Volume still comes from the `volume` setting (0-10, 0 = silent), and the alert mask still decides which
categories make a sound at all. The RF sweep's geiger clicks are always tones.

## Format

| | Accepted | Recommended |
|---|---|---|
| Encoding | uncompressed PCM WAV, or 8-bit G.711 mu-law WAV (firmware 0.5.1+); plain or WAVE_FORMAT_EXTENSIBLE | mu-law |
| Bit depth | PCM: 8-bit unsigned, 16 or 24-bit signed. Mu-law: 8-bit | mu-law 8-bit, or 16-bit PCM |
| Channels | mono or stereo (mixed to mono) | mono |
| Sample rate | 8 000 - 48 000 Hz (resampled to 48 kHz) | 16 000 or 22 050 Hz |
| Length | up to 5 s are played, anything longer is cut off | 0.5 - 2 s |

Not accepted: MP3, AAC, OGG, FLAC, ADPCM WAV, A-law WAV, 32-bit float WAV. Firmware 0.5.0 and older also
refuse mu-law: use `--encoding pcm16` with `make_sounds.py`, or tick the old-firmware box on the soundboard. Renaming an MP3 to `.wav` doesn't work.
A rejected file is reported on the bridge's serial port, e.g. `/sounds/FLOCK.wav: 32-bit float WAV: export
as 16-bit PCM (playing the tone instead)`.

Keep clips short. While a clip plays the bridge doesn't do anything else: BLE results queue up (8 at most),
and on Sweep the ultrasonic check waits.

**Loudness:** at volume 10 a clip plays at the level it was recorded, and at volume 5 at half that. The
built-in beeps peak at a quarter of full scale (about -12 dBFS) at volume 10, so normalize clips to about
-12 dBFS if you want them about as loud as the beeps, or up to -3 dBFS for louder. Speech is much clearer on
the 50 mm XLY speaker (`--speaker 50` case) than on the small stock one.

**Space:** the bridge filesystem is 896 KB. At 16 kHz mono, mu-law uses 16 KB per second and 16-bit PCM
uses 32 KB, so the space holds about 50 s or 25 s of audio in total.

**Mu-law** stores each sample in 8 bits on a logarithmic scale. That gives about 13-bit quality (37 dB SNR on
the stock set, against 25 dB for plain 8-bit PCM) at half the size of 16-bit PCM. The bridge decodes it with
the standard G.711 decoder (`mulaw()` in `firmware/lib/common/wav.h`, the same output as ffmpeg's). To make
mu-law clips yourself, use `ffmpeg -i in.wav -ac 1 -ar 16000 -c:a pcm_mulaw OUT.wav`, or `make_sounds.py`,
whose output is byte-identical to ffmpeg's.

## Soundboard: listen first

Use the soundboard at https://opengovernment.io/surveillance/sounds/ to hear every clip in each
theme and voice before you choose. Tick the categories you want, check the fit meter against the 896 KB, and
download `sounds.zip`. The zip unpacks to `sounds/*.wav` and `SOURCES.txt`, ready for `firmware/data/`. The
page builds the zip in your browser from its MP3 previews, so the WAVs are slightly lossy. That is fine for
the small speaker. For full quality, run `make_sounds.py` yourself with the same choice:

| Page voice | Script options |
|---|---|
| George (default) | none, or `--voice bm_george --speed 1.35` |
| Heart | `--voice af_heart` |
| Michael | `--voice am_michael --speed 1.15` |
| Emma | `--voice bf_emma --speed 1.2` |
| Cyber | `--voice af_heart --fx cyber` |
| Robot | `--voice am_onyx --fx robot --speed 1.2` |
| No voice | `--no-voice` |

Add `--animals DIR` for the Animals theme. When you leave out `--speed`, the script uses the page's speed for
that voice. Every voice's full set fits as mu-law, with room to spare. As 16-bit PCM, for firmware 0.5.0 and
older, Emma, George and Robot fit only without `FLEET` and `HACKING_GEAR`. Both are off on the device by
default. The page's fit
rule (whole 4 KB blocks per file plus 4, at most 220 of the 224 blocks) was checked against littlefs-python,
the same library that builds the image.

## Ready-made set

`tools/make_sounds.py` builds a clip for every category plus `DEFAULT.wav`: a short earcon that says how
urgent the alert is, then the category's name spoken by the George voice (`bm_george`). Clips are written as
8-bit mu-law WAVs, which need firmware 0.5.1 or newer; pass `--encoding pcm16` for older firmware. A full build
also deletes clips left over in `--out` from earlier builds for categories not in the set. After building, the
script checks the set against the filesystem and stops if it is too big. With `--animals` the set is about
427 KB, 123 of 224 blocks. As 16-bit PCM it would be about 850 KB, which is too big unless you leave out two
categories with `--only`.

| Earcon | Categories |
|---|---|
| error tone (urgent) | `CELL_SITE_SIMULATOR` ("Rayhunter warning"), `TRACKER`, `DEAUTH`, `SKIMMER`, `ROGUE_AP` ("Suspicious Wi-Fi"), `BLE_FLOOD` |
| glass chime (fixed) | `FLOCK`, `ALPR`, `ACOUSTIC`, `CRIME_CENTER`, `ROADSIDE`, `CAMERA` |
| question tone (mobile) | `BODYCAM`, `POLICE_GEAR`, `RADIO`, `DRONE`, `GLASSES`, `FLEET` |
| rising tone (sensor) | `IR_ILLUMINATOR`, `RF_STRONG`, `SUBGHZ_TX`, `ULTRASONIC_BEACON` |
| bong | `HACKING_GEAR`, `OTHER`, `NEW_DEVICE`, `DEFAULT` (bong only) |
| soft pluck (map) | `NEAR`: a known camera from `sites.bin` is close (GPS); not a category |

Both sources are free to redistribute with the firmware. The earcons are from Kenney's
[Interface Sounds](https://kenney.nl/assets/interface-sounds) (CC0). The speech is generated on your PC by
[Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0 weights).

```bash
pip install kokoro soundfile        # pulls torch; the ~330 MB model downloads on first run
python tools/make_sounds.py --kenney path/to/kenney_interfaceSounds   # unzipped kenney_interfaceSounds.zip
```

The zip is on [OpenGameArt](https://opengameart.org/content/interface-sounds). Other options:
- `--voice af_heart` (or any Kokoro voice; see the soundboard table above)
- `--only FLOCK,TRACKER` to build only some categories
- `--no-voice` for earcons only, without Kokoro
- `--peak-db -3` to make the clips louder
- `--encoding pcm16` for bridges on firmware 0.5.0 or older (twice the size)

To change the wording or the earcon for a category, edit `CLIPS` in the script.

**Animal earcons (optional):** `--animals DIR` swaps two earcons for animal sounds. `FLOCK` gets geese
honking, and `POLICE_GEAR`, `BODYCAM` and `RADIO` get a pig. The spoken name still follows. Put these files from Wikimedia Commons (`https://commons.wikimedia.org/wiki/File:<name>`)
in DIR:

| File | Credit | License |
|---|---|---|
| `Geese Honking (loud).ogg` | U.S. Fish and Wildlife Service | public domain |
| `Mudchute pig 1.ogg` (default, oink) | Secretlondon | CC BY-SA 3.0, the pig clips inherit it |
| `Pig grunt - Erdie.ogg` (`--pig grunt`) | erdie, freesound.org | CC BY 3.0, credit required |
| `618483 foleyhaven piglet-squeal-01.flac` (`--pig squeal`) | Foleyhaven, freesound.org | CC0 |

The script writes the needed credits to `sounds/SOURCES.txt`, which is flashed with the clips. Keep that file
with the clips if you share them.

Avoid Pixabay, Mixkit, Zapsplat and the Sonniss GDC bundles. Their licenses forbid passing the sound files
on by themselves, and flashing or sharing `data/` does exactly that. The same goes for most Piper TTS voices,
which are licensed for non-commercial use only.

## Making clips

With ffmpeg (any input format):

```bash
ffmpeg -i flock-voice.mp3 -ac 1 -ar 22050 -sample_fmt s16 -af loudnorm=I=-20:TP=-3 -t 2 FLOCK.wav
```

In Audacity: Tracks > Mix > Mix Stereo Down to Mono, set the project rate to 22050 Hz, then File > Export >
Export as WAV, choosing "Signed 16-bit PCM".

Only use recordings you made yourself or have the rights to: the clips are flashed to the device, and if
you share firmware images or the `data/` folder you share the clips too.

## Uploading

Put the files in `firmware/data/sounds/` (create the folder), plug in the **bridge's** USB port, then:

```bash
cd firmware && py -3.12 -m platformio run -e pro_bridge -t uploadfs
```

Use `sweep_bridge` for the Sweep tier. This replaces everything in the bridge's filesystem with the
contents of `data/`. Settings live in NVS and are not touched. The scanner envs refuse `uploadfs`
(`firmware/scripts/no_uploadfs.py`) because on a Mini or Logger it would erase the detection log.

At boot the bridge lists what it found on its serial port (115200 baud):

```
Sound clip: FLOCK.wav (44144 bytes)
Sound clip: TRACKER.wav (30914 bytes)
```

or `No clips in /sounds: tones only`. To hear one, use **Play a test alert** on the setup page (on the
scanner's USB port) or send `{"cmd":"test","category":"FLOCK"}`.

Reinstalling firmware from the setup page keeps the clips, unless you let it erase the device first. In
that case, run `uploadfs` again.
