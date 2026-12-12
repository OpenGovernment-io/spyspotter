#pragma once
// Position and clock from the host, for tiers without a GPS (Dongle, Mini): the phone or computer on the USB
// cable sends {"cmd":"fix","t":<unix seconds>,"lat":..,"lon":..,"acc":<meters>} every few seconds (the
// viewer page does). Records then carry time and location like a GPS tier's, with location.source "host"
// (SSDF 1.4), and the tracker gate can ask whether a tag moved with us.
//
// A position is used only while it is fresh: when the host stops sending (cable out, page asleep), records
// go back to "location": null instead of repeating a stale place. The clock keeps running once it is set.
// Pure C++ (host test: tools/test_hostfix.cpp).
#include <stdint.h>
#include <stdio.h>

namespace hostfix {

constexpr uint32_t FRESH_MS = 20000;        // the host resends every ~4 s; three misses and a bit
constexpr double MIN_T = 1700000000.0;      // 2023-11-14: anything earlier is not a set clock
constexpr double MAX_T = 4102444800.0;      // 2100-01-01
constexpr double MAX_ACC_M = 100000.0;

struct In {
  bool pos = false; double lat = 0, lon = 0;
  double acc = -1;                          // meters; < 0 = not given
  double t = 0;                             // unix seconds; 0 = not given
};

struct State {
  bool hasPos = false; double lat = 0, lon = 0; float acc = -1; uint32_t posAt = 0;
  bool hasClock = false; int64_t t0 = 0; uint32_t t0At = 0;   // unix time t0 was true at millis() == t0At
};

// Take one message. All or nothing: nullptr = taken, else why not (and nothing changed).
// A message without a position clears the stored one (the host stopped sharing it).
inline const char* set(State& s, const In& in, uint32_t nowMs) {
  if (in.t != 0 && !(in.t >= MIN_T && in.t <= MAX_T)) return "t must be the time now, in seconds since 1970";
  if (in.pos) {
    if (!(in.lat >= -90 && in.lat <= 90) || !(in.lon >= -180 && in.lon <= 180)) return "lat / lon out of range";
    if (in.acc >= 0 && !(in.acc <= MAX_ACC_M)) return "acc must be meters, 0-100000";
    if (in.acc != in.acc) return "acc must be meters, 0-100000";            // NaN
  }
  if (in.t != 0) { s.hasClock = true; s.t0 = (int64_t)in.t; s.t0At = nowMs; }
  s.hasPos = in.pos;
  if (in.pos) { s.lat = in.lat; s.lon = in.lon; s.acc = in.acc >= 0 ? (float)in.acc : -1; s.posAt = nowMs; }
  return nullptr;
}

inline bool position(const State& s, uint32_t nowMs) { return s.hasPos && (uint32_t)(nowMs - s.posAt) <= FRESH_MS; }

// Unix time now, or 0 without a clock. Moves the reference point forward as it goes, so the 49-day wrap of
// millis() never shows as long as this is called more often than that (the hourly log anchor does).
inline int64_t unixNow(State& s, uint32_t nowMs) {
  if (!s.hasClock) return 0;
  uint32_t el = nowMs - s.t0At;
  if (el >= 3600000UL) { uint32_t sec = el / 1000; s.t0 += sec; s.t0At += sec * 1000UL; el -= sec * 1000UL; }
  return s.t0 + el / 1000;
}

// "2026-11-18T14:03:07Z" (20 chars + NUL) from unix seconds.
inline void iso(int64_t t, char out[21]) {
  int64_t days = t / 86400; int rem = (int)(t % 86400);
  if (rem < 0) { rem += 86400; days--; }
  int64_t z = days + 719468;                               // days since 0000-03-01 (H. Hinnant, civil_from_days)
  int64_t era = (z >= 0 ? z : z - 146096) / 146097;
  unsigned doe = (unsigned)(z - era * 146097);
  unsigned yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  unsigned doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  unsigned mp = (5 * doy + 2) / 153;
  unsigned d = doy - (153 * mp + 2) / 5 + 1, m = mp < 10 ? mp + 3 : mp - 9;
  int64_t y = (int64_t)yoe + era * 400 + (m <= 2);
  unsigned yy = (unsigned)(y < 0 ? 0 : y % 10000), r = (unsigned)rem;       // the % keep every field provably in its width
  snprintf(out, 21, "%04u-%02u-%02uT%02u:%02u:%02uZ", yy, m % 100, d % 100, (r / 3600) % 24, (r / 60) % 60, r % 60);
}

inline bool timeNow(State& s, uint32_t nowMs, char out[21]) {
  int64_t t = unixNow(s, nowMs);
  if (!t) return false;
  iso(t, out);
  return true;
}

}  // namespace hostfix
