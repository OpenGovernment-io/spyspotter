#pragma once
// Radio attacks seen passively (SSDF 1.2 categories ROGUE_AP, BLE_FLOOD, plus per-network DEAUTH counting).
// Pure C++ (host test: tools/test_anomaly.cpp). Every threshold here is a first guess: not field-calibrated.
#include <stdint.h>
#include <string.h>

namespace anomaly {

inline uint32_t fnv(const uint8_t* p, size_t n) {
  uint32_t h = 2166136261u;
  for (size_t i = 0; i < n; i++) { h ^= p[i]; h *= 16777619u; }
  return h ? h : 1;
}
inline bool localMac(const uint8_t* m) { return (m[0] & 0x02) != 0; }   // locally administered = made up, not a maker's

// "Have I seen this recently?" for thousands of addresses in 512 bytes: two bit sets, the older one dropped
// every ROTATE_MS, so an address is remembered for 10-20 minutes.
struct Recent {
  static const uint32_t ROTATE_MS = 600000;
  uint8_t cur[256], old[256]; uint32_t rotated = 0;
  Recent() { memset(cur, 0, sizeof cur); memset(old, 0, sizeof old); }
  // true if it was already there; either way it is there now
  bool seen(uint32_t h, uint32_t now) {
    if (now - rotated > ROTATE_MS) { memcpy(old, cur, sizeof cur); memset(cur, 0, sizeof cur); rotated = now; }
    uint16_t a = h & 2047, b = (h >> 11) & 2047;
    bool was = ((cur[a >> 3] | old[a >> 3]) >> (a & 7) & 1) && ((cur[b >> 3] | old[b >> 3]) >> (b & 7) & 1);
    cur[a >> 3] |= 1 << (a & 7); cur[b >> 3] |= 1 << (b & 7);
    return was;
  }
};

// ---------------------------------------------------------------- evil twin
// The same network name announced by two access points, one open and one secured, within a minute. A real
// network keeps one security setting across its access points; a copy that drops the password is the classic
// way to get devices to join the wrong one.
struct Twins {
  static const int N = 48; static const uint32_t WITHIN_MS = 60000;
  struct Ap { uint32_t ssid; uint8_t bssid[6]; uint8_t secure; uint32_t at; } t[N];
  Twins() { memset(t, 0, sizeof t); }
  // One beacon or probe response. True on a conflict; openBssid then points at the OPEN access point's address.
  bool see(const char* ssid, const uint8_t* bssid, bool secure, uint32_t now, const uint8_t** openBssid) {
    if (!ssid || !*ssid) return false;                      // hidden network name: nothing to compare
    uint32_t h = fnv((const uint8_t*)ssid, strlen(ssid));
    int same = -1, oldest = 0; bool conflict = false;
    for (int i = 0; i < N; i++) {
      if (t[i].at < t[oldest].at) oldest = i;
      if (!t[i].at || t[i].ssid != h) continue;
      if (!memcmp(t[i].bssid, bssid, 6)) { same = i; continue; }
      if ((t[i].secure != 0) != secure && now - t[i].at < WITHIN_MS) {
        conflict = true; *openBssid = secure ? t[i].bssid : bssid;
      }
    }
    Ap& e = t[same >= 0 ? same : oldest];
    e.ssid = h; memcpy(e.bssid, bssid, 6); e.secure = secure; e.at = now | 1;
    return conflict;
  }
};

// ---------------------------------------------------------------- beacon flood
// Beacon-spam tools announce hundreds of made-up networks from made-up (locally administered) addresses.
// Counts NEW locally administered access points; real ones with such addresses exist but arrive slowly.
struct BeaconFlood {
  static const int LIMIT = 30; static const uint32_t WINDOW_MS = 2000, GRACE_MS = 90000;
  Recent r; uint32_t win = 0; uint16_t n = 0;
  // True once, when the LIMIT-th new one inside a window arrives.
  bool see(const uint8_t* bssid, uint32_t now) {
    if (!localMac(bssid)) return false;
    bool was = r.seen(fnv(bssid, 6), now);
    if (was || now < GRACE_MS) return false;                // just switched on: everything is new
    if (now - win > WINDOW_MS) { win = now; n = 0; }
    return ++n == LIMIT;
  }
};

// ---------------------------------------------------------------- BLE advertising flood
// "BLE spam" tools imitate pairing pop-ups (Apple proximity pairing / nearby action, Microsoft Swift Pair,
// Google Fast Pair) from a new random address every few milliseconds.
inline bool pairingAdvert(bool hasMfr, uint16_t mfrId, const uint8_t* mfr, size_t mfrLen, bool hasSvc, uint16_t svcUuid) {
  if (hasMfr && mfr && mfrLen >= 3) {
    if (mfrId == 0x004C && (mfr[2] == 0x07 || mfr[2] == 0x0F)) return true;
    if (mfrId == 0x0006 && mfr[2] == 0x03) return true;
  }
  return hasSvc && svcUuid == 0xFE2C;
}
struct BleFlood {
  static const int LIMIT = 25; static const uint32_t WINDOW_MS = 5000;
  Recent r; uint32_t win = 0; uint16_t n = 0;
  // One pairing advertisement from a random address. True once, on the LIMIT-th new address in a window.
  bool see(const uint8_t* mac, uint32_t now) {
    if (r.seen(fnv(mac, 6), now)) return false;
    if (now - win > WINDOW_MS) { win = now; n = 0; }
    return ++n == LIMIT;
  }
};

// ---------------------------------------------------------------- deauthentication, per network
struct Deauths {
  static const int N = 8, LIMIT = 20; static const uint32_t WINDOW_MS = 2000;
  struct E { uint8_t bssid[6]; uint32_t win; uint16_t n; } t[N];
  Deauths() { memset(t, 0, sizeof t); }
  // One deauth/disassoc frame for this network. True once, on the LIMIT-th inside a window.
  bool see(const uint8_t* bssid, uint32_t now) {
    int slot = -1, oldest = 0;
    for (int i = 0; i < N; i++) {
      if (t[i].win && !memcmp(t[i].bssid, bssid, 6)) slot = i;
      if (t[i].win < t[oldest].win) oldest = i;
    }
    if (slot < 0) { slot = oldest; memcpy(t[slot].bssid, bssid, 6); t[slot].win = now | 1; t[slot].n = 0; }
    E& e = t[slot];
    if (now - e.win > WINDOW_MS) { e.win = now | 1; e.n = 0; }
    return ++e.n == LIMIT;
  }
};

}  // namespace anomaly
