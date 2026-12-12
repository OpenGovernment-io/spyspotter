"""Write docs/examples/sample.jsonl: SYNTHETIC records shaped exactly like firmware 0.13.0 output on a Pro (SSDF 1.6),
hash chain and signed anchors included, except that the Flock records carry target.vendor as
`spy vendors -o` adds it. Not real detections. Used by the tests, the viewer demo and the docs.
The anchors are signed with a throwaway key made from a fixed seed (below): not a real device's key."""
import json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import seclog  # noqa: E402

SAMPLE_SEED = bytes(range(32))          # Ed25519 seed of the sample "device". Public on purpose.

FLOCK_VENDOR = {"name": "Flock Safety", "registry": "MA-L", "prefix": "b41e52", "db": "2026-11-14"}   # as spy vendors adds it
OUT = Path(__file__).resolve().parents[2] / "docs" / "examples" / "sample.jsonl"


def rec(seq, t, lat, lon, body):
    r = {"ssdf": "1.6", "device": {"id": "det-01", "tier": "pro", "firmware": "0.13.0"}, "seq": seq,
         "time": f"2026-10-0{t // 86400 + 1}T{(t // 3600) % 24:02d}:{(t // 60) % 60:02d}:{t % 60:02d}Z",
         "uptime_s": 100 + t % 86400, "location": {"lat": round(lat, 6), "lon": round(lon, 6), "sats": 9, "hdop": 1.1,
                                                   "accuracy_m": 3}}
    r.update(body)
    return r


def main():
    out, seq = [], 0
    def add(t, lat, lon, body):
        nonlocal seq
        seq += 1
        out.append(rec(seq, t, lat, lon, body))
    lat0, lon0 = 41.3000, -72.9200
    add(13 * 3600, lat0, lon0, {"sensor": "system", "category": "STATUS", "label": "Boot",
                               "detail": "Spy Spotter scanner up. Receive-only."})
    add(13 * 3600 + 1, lat0, lon0, {"sensor": "system", "category": "STATUS", "label": "Log anchor"})
    for day in (0, 1):                                   # same drive two days running
        for i in range(40):
            t = day * 86400 + 13 * 3600 + 60 + i * 30
            lat, lon = lat0 + i * 0.0004, lon0 + 0.0003 * math.sin(i / 5)
            add(t, lat, lon, {"sensor": "system", "category": "STATUS", "label": "Track"})
            if 18 <= i <= 21:                            # passing a Flock camera
                add(t + 5, lat, lon, {"sensor": "wifi", "category": "FLOCK",
                    "label": "Flock camera (Wi-Fi OUI)",
                    "confidence": {"weight": 90, "total": 160, "tier": "alert"},
                    "signal": {"rssi_dbm": -60 - abs(i - 19) * 6, "channel": 6, "band_ghz": 2.4},
                    "target": {"mac": "b4:1e:52:aa:bb:cc", "ssid": "Flock-A1B2C3",
                               "vendor": FLOCK_VENDOR},
                    "signature": {"id": "sig0012", "count": 2}})
                if day == 0 and i < 21:                  # 1.6: position samples between the alerts (sample.h)
                    for k in (1, 2):
                        add(t + 5 + k * 10, lat + k * 0.00013, lon, {"sensor": "wifi", "category": "FLOCK", "sample": True,
                            "signal": {"rssi_dbm": -63 - abs(i + k / 3 - 19) * 6, "channel": 6, "band_ghz": 2.4},
                            "target": {"mac": "b4:1e:52:aa:bb:cc", "vendor": FLOCK_VENDOR}, "signature": {"id": "sig0012"}})
            if day == 0 and i == 30:
                add(t + 3, lat, lon, {"sensor": "ble", "category": "ACOUSTIC", "label": "SoundThinking ShotSpotter sensor",
                    "confidence": {"weight": 80, "total": 80, "tier": "alert"}, "signal": {"rssi_dbm": -71},
                    "target": {"mac": "c0:ff:ee:12:34:56", "name": "ShotSpotter", "addr_type": "random"},
                    "signature": {"id": "sig0140", "count": 1}})
    add(14 * 3600, lat0 + 0.016, lon0, {"sensor": "ble", "category": "TRACKER", "label": "Apple AirTag (separated)",
        "confidence": {"weight": 70, "total": 70, "tier": "follow"}, "signal": {"rssi_dbm": -58},
        "target": {"mac": "d2:11:22:33:44:55", "mfr_id": 76, "addr_type": "random", "services": ["fd44"]},
        "signature": {"id": "sig0201", "count": 1}, "follow": {"sightings": 14, "minutes": 32, "moved_m": 1780}})
    add(14 * 3600 + 30, lat0 + 0.016, lon0, {"sensor": "rayhunter", "category": "CELL_SITE_SIMULATOR",
        "label": "Rayhunter warning", "confidence": {"tier": "sensor", "severity": "medium"},
        "detail": "Connection redirect to 2G (recording 1760000000)"})
    add(14 * 3600 + 60, lat0 + 0.016, lon0, {"sensor": "wifi", "category": "DEAUTH", "label": "Deauthentication burst",
        "confidence": {"tier": "sensor"}, "signal": {"rssi_dbm": -49}, "detail": "20+ deauth/disassoc frames in 2 s"})
    add(14 * 3600 + 90, lat0 + 0.016, lon0, {"sensor": "wifi", "category": "ROGUE_AP",
        "label": "Same network name, open and secured", "confidence": {"tier": "sensor"},
        "signal": {"rssi_dbm": -52, "channel": 6, "band_ghz": 2.4},
        "target": {"mac": "0a:de:ad:be:ef:01", "ssid": "CoffeeShop"}, "detail": "possible evil twin"})
    add(14 * 3600 + 100, lat0 + 0.016, lon0, {"sensor": "ieee802154", "category": "NEW_DEVICE",
        "label": "New Zigbee device since the baseline", "confidence": {"tier": "sensor"},
        "signal": {"rssi_dbm": -57, "channel": 15, "band_ghz": 2.4},
        "target": {"pan_id": "1a62", "short_addr": "4f3c", "eui64": "00:15:8d:00:01:23:45:67", "proto": "zigbee"},
        "detail": "first heard after the baseline was learned; a quiet device that was already here can show up late"})
    # DEVICE (1.5): every other device heard, once per device per 10 min; locally administered example addresses
    add(14 * 3600 + 105, lat0 + 0.016, lon0, {"sensor": "ble", "category": "DEVICE", "label": "Bluetooth device",
        "confidence": {"tier": "seen"}, "signal": {"rssi_dbm": -63},
        "target": {"mac": "f6:12:34:56:78:9a", "name": "Example Buds", "mfr_id": 117, "addr_type": "random"}})
    add(14 * 3600 + 106, lat0 + 0.016, lon0, {"sensor": "ble", "category": "DEVICE", "label": "Bluetooth device",
        "confidence": {"tier": "seen"}, "signal": {"rssi_dbm": -71},
        "target": {"mac": "c3:44:55:66:77:88", "mfr_id": 76, "addr_type": "random", "services": ["fd44"]},
        "signature": {"id": "sig0201", "count": 1}, "detail": "tracker, not seen following you: TRACKER"})
    add(14 * 3600 + 107, lat0 + 0.016, lon0, {"sensor": "wifi", "category": "DEVICE", "label": "Wi-Fi access point",
        "confidence": {"tier": "seen"}, "signal": {"rssi_dbm": -58, "channel": 36, "band_ghz": 5},
        "target": {"mac": "0a:11:22:33:44:55", "ssid": "ExampleHome"}})
    add(14 * 3600 + 120, lat0 + 0.016, lon0, {"sensor": "system", "category": "STATUS", "label": "Log anchor"})
    from nacl.signing import SigningKey
    OUT.write_text("".join(l + "\n" for l in seclog.chain_records(out, SigningKey(SAMPLE_SEED))), encoding="utf-8")
    print(f"{len(out)} synthetic records -> {OUT}")


if __name__ == "__main__":
    main()
