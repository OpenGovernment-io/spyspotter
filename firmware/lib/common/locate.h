#pragma once
// Locate mode: turn the signal strength of ONE chosen device into a Geiger-style tick, so the user can
// walk toward it. Listening only: nothing is sent to the device. Pure C++ (host test: tools/test_field.cpp).
#include <stdint.h>

namespace locate {

constexpr int RSSI_FAR = -92, RSSI_NEAR = -38;      // dBm mapped onto the slowest / fastest tick
constexpr uint32_t LOST_MS = 5000;                  // no packet for this long = "no signal"
constexpr uint32_t MAX_MS = 120000;                 // locate mode ends by itself

struct State {
  float ema = 0; bool has = false;
  uint32_t lastSeen = 0, started = 0, lastTick = 0;
};

inline void start(State& s, uint32_t now) { s = State{}; s.started = now; s.lastTick = now; }

// One received packet from the target. Smoothed: single readings jump by 10 dB indoors.
inline void feed(State& s, int rssi, uint32_t now) {
  if (rssi > 0 || rssi < -127) return;
  s.ema = s.has ? s.ema * 0.7f + rssi * 0.3f : (float)rssi;
  s.has = true; s.lastSeen = now;
}

inline bool lost(const State& s, uint32_t now) { return !s.has || now - s.lastSeen > LOST_MS; }
inline bool expired(const State& s, uint32_t now) { return now - s.started > MAX_MS; }

// 0.0 (far) .. 1.0 (on top of it)
inline float closeness(float rssi) {
  float x = (rssi - RSSI_FAR) / (float)(RSSI_NEAR - RSSI_FAR);
  return x < 0 ? 0 : (x > 1 ? 1 : x);
}
inline int intervalMs(float rssi) { return 1100 - (int)(closeness(rssi) * 1020); }       // 1100 .. 80 ms
inline int pitchHz(float rssi) { return 300 + (int)(closeness(rssi) * 2700); }           // 300 .. 3000 Hz
inline int bars(float rssi, int max) { return (int)(closeness(rssi) * max + 0.5f); }

// Is a tick due? Returns true at most once per interval; while lost, a slow low tick every 1.5 s.
inline bool tick(State& s, uint32_t now, int& hz) {
  bool gone = lost(s, now);
  uint32_t every = gone ? 1500 : (uint32_t)intervalMs(s.ema);
  if (now - s.lastTick < every) return false;
  s.lastTick = now; hz = gone ? 200 : pitchHz(s.ema);
  return true;
}

}  // namespace locate
