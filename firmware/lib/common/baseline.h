#pragma once
// Baseline mode, for checking a room: learn every transmitter that is there for three minutes, then report
// ones that show up later (category NEW_DEVICE), and - experimental - camera-maker devices that keep
// sending a steady stream of data. Pure C++ (host test: tools/test_anomaly.cpp). Thresholds are first guesses.
#include <stdint.h>
#include <string.h>
#include "anomaly.h"

namespace baseline {

enum Mode : uint8_t { OFF = 0, LEARNING = 1, WATCHING = 2 };
constexpr uint32_t LEARN_MS = 180000;       // how long "what's normal here" is collected
constexpr int MIN_RSSI = -70;               // weaker than this is probably next door
constexpr int MIN_SIGHTINGS = 3;            // ... within PENDING_MS, before a new device is reported
constexpr uint32_t PENDING_MS = 60000;

// Addresses already known, as hashes. 1024 slots (4 KB); it stops taking more at 3/4 full.
struct Known {
  static const int N = 1024;
  uint32_t h[N]; uint16_t n = 0;
  Known() { memset(h, 0, sizeof h); }
  bool has(uint32_t x) const { for (int i = x % N, k = 0; k < N && h[i]; i = (i + 1) % N, k++) if (h[i] == x) return true; return false; }
  bool full() const { return n >= N * 3 / 4; }
  bool add(uint32_t x) {
    if (has(x)) return true;
    if (full()) return false;
    int i = x % N; while (h[i]) i = (i + 1) % N;
    h[i] = x; n++; return true;
  }
};

struct State {
  Mode mode = OFF; uint32_t started = 0;
  Known known;
  struct P { uint32_t h; uint8_t n; uint32_t first; } pend[16];
  State() { memset(pend, 0, sizeof pend); }
};

inline void start(State& s, uint32_t now) {   // cleared in place: a temporary State would be 4 KB of stack
  memset(s.known.h, 0, sizeof s.known.h); s.known.n = 0; memset(s.pend, 0, sizeof s.pend);
  s.mode = LEARNING; s.started = now;
}
inline void stop(State& s) { s.mode = OFF; }
// Call often: moves from learning to watching. Returns true at that moment.
inline bool tick(State& s, uint32_t now) {
  if (s.mode == LEARNING && now - s.started >= LEARN_MS) { s.mode = WATCHING; return true; }
  return false;
}
inline uint32_t learnLeftS(const State& s, uint32_t now) {
  return s.mode == LEARNING && now - s.started < LEARN_MS ? (LEARN_MS - (now - s.started) + 999) / 1000 : 0;
}

// One sighting of a transmitter. True when it should be reported as new (once per device).
// need: sightings wanted first. 802.15.4 passes 1: it is only listened to a fraction of the time.
inline bool see(State& s, const uint8_t mac[6], int rssi, uint32_t now, int need = MIN_SIGHTINGS) {
  if (s.mode == OFF) return false;
  uint32_t h = anomaly::fnv(mac, 6);
  if (s.mode == LEARNING) { s.known.add(h); return false; }
  if (rssi < MIN_RSSI || s.known.has(h)) return false;
  int slot = -1, oldest = 0;
  for (int i = 0; i < 16; i++) {
    if (s.pend[i].h == h) slot = i;
    if (s.pend[i].first < s.pend[oldest].first) oldest = i;
  }
  if (slot < 0 || now - s.pend[slot].first > PENDING_MS) {
    if (slot < 0) slot = oldest;
    s.pend[slot].h = h; s.pend[slot].n = 0; s.pend[slot].first = now | 1;
  }
  if (++s.pend[slot].n < need) return false;
  s.pend[slot] = {0, 0, 0};
  s.known.add(h);                             // report once
  return true;
}

// Experimental: a station that sends a lot, window after window, looks like a camera streaming.
// One call per station per counting window (the scanner uses 10 s). The scanner only asks about
// stations whose address block matches a CAMERA signature.
constexpr uint16_t STREAM_FRAMES = 40;       // uplink data frames heard in one window (we hop: ~3 % of airtime)
constexpr uint32_t STREAM_BYTES = 20000;
struct Streams {
  struct E { uint32_t h; uint32_t window; uint8_t run; } t[16];
  Streams() { memset(t, 0, sizeof t); }
  // True when this is the station's 2nd busy window in a row (then it starts over).
  bool see(const uint8_t mac[6], uint16_t frames, uint32_t bytes, uint32_t window) {
    uint32_t h = anomaly::fnv(mac, 6);
    int slot = -1, oldest = 0;
    for (int i = 0; i < 16; i++) { if (t[i].h == h) slot = i; if (t[i].window < t[oldest].window) oldest = i; }
    bool busy = frames >= STREAM_FRAMES && bytes >= STREAM_BYTES;
    if (slot < 0) { if (!busy) return false; slot = oldest; t[slot] = {h, window, 1}; return false; }
    E& e = t[slot];
    if (!busy || window != e.window + 1) { e.run = busy ? 1 : 0; e.window = window; return false; }
    e.window = window;
    if (++e.run < 2) return false;
    e.run = 0;
    return true;
  }
};

}  // namespace baseline
