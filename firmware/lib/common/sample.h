#pragma once
// Position samples of fixed cameras for `spy pinpoint` (tools/pinpoint.py). Pure C++ (host test:
// tools/test_sample.cpp).
//
// An alert record is cooled down for 60 s per device, so one drive-by past a camera logs 1-3 records:
// too few for the path-loss fit, which needs 4+ spread over 30 m+. While we move past a FIXED device
// (FLOCK, ALPR, ACOUSTIC, CRIME_CENTER, ROADSIDE) with a position fix, the scanner logs a small extra
// record (position + signal strength + MAC, `"sample": true`) when:
//   * at least GAP_MS since that device's last record or sample, and
//   * we have moved at least MOVE_M since then, and
//   * fewer than MAX_PER_PASS samples so far in this pass (a pass ends after PASS_END_MS without hearing it).
// Parked next to a camera = no movement = no samples. Samples never alert. Receive-only: nothing is sent.
#include <stdint.h>
#include <string.h>
#include "geo.h"

namespace sample {

// Chosen from simulated single passes through pinpoint.py (2026-11-18, synthetic only): at 50 km/h a 3 s gap
// left the fit 100+ m off in half the runs, 2 s halved the error. MOVE_M rules at walking speed.
constexpr uint32_t GAP_MS = 2000;           // ~28 m apart at 50 km/h, the fit's grid is 10 m
constexpr float MOVE_M = 15.0f;             // less than this adds nothing but log lines
// Only a safety bound: MOVE_M already limits samples to one per 15 m of road. A low cap is harmful: it
// runs out on the faint, far samples before the close approach that carries the position (seen in the sim).
constexpr uint8_t MAX_PER_PASS = 64;
constexpr uint32_t PASS_END_MS = 300000;    // 5 min without hearing it: next time is a new pass
constexpr int SLOTS = 16;                   // devices sampled at once (a street with many cameras)

struct Slot { uint8_t mac[6]; uint16_t sid; bool used; uint8_t n; uint32_t at, heard; int32_t lat, lon; };
struct Gate { Slot s[SLOTS] = {}; };

inline Slot* find(Gate& g, const uint8_t* mac, uint16_t sid) {
  for (auto& x : g.s) if (x.used && x.sid == sid && !memcmp(x.mac, mac, 6)) return &x;
  return nullptr;
}

inline Slot* claim(Gate& g, const uint8_t* mac, uint16_t sid, uint32_t now) {
  Slot* pick = nullptr;
  for (auto& x : g.s) {
    if (!x.used) { pick = &x; break; }
    if (!pick || now - x.heard > now - pick->heard) pick = &x;   // else: the one heard longest ago
  }
  *pick = {}; memcpy(pick->mac, mac, 6); pick->sid = sid; pick->used = true;
  return pick;
}

// A full record of this device was just logged at (lat, lon) (fix = false: no position): the next
// sample counts its gap and distance from here. Starts a new pass if this one had ended.
inline void logged(Gate& g, const uint8_t* mac, uint16_t sid, uint32_t now, bool fix, int32_t lat, int32_t lon) {
  Slot* x = find(g, mac, sid);
  if (!x) x = claim(g, mac, sid, now);
  else if (now - x->heard > PASS_END_MS) x->n = 0;
  x->at = now; x->heard = now;
  if (fix) { x->lat = lat; x->lon = lon; } else { x->lat = x->lon = 0; }
}

// The device was heard again, inside its cooldown. True = log a sample now (the slot is updated).
inline bool want(Gate& g, const uint8_t* mac, uint16_t sid, uint32_t now, bool fix, int32_t lat, int32_t lon) {
  Slot* x = find(g, mac, sid);
  if (!x) {                                 // its record was logged long ago and the slot reused
    if (!fix) return false;
    x = claim(g, mac, sid, now);
    x->at = now; x->heard = now; x->lat = lat; x->lon = lon; x->n = 1;
    return true;
  }
  if (now - x->heard > PASS_END_MS) x->n = 0;
  x->heard = now;
  if (!fix || x->n >= MAX_PER_PASS || now - x->at < GAP_MS) return false;
  bool hadPos = x->lat || x->lon;
  if (hadPos && geo::distM(x->lat, x->lon, lat, lon) < MOVE_M) return false;
  x->at = now; x->lat = lat; x->lon = lon; x->n++;
  return true;
}

}  // namespace sample
