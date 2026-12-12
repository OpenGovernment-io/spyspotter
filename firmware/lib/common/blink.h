#pragma once
// Flash patterns for a single-colour light (the Dongle's onboard LED): pure C++, no Arduino.
// Host test: tools/test_blink.cpp.
//
// One colour can't say "red = camera", so the number of flashes does:
//   1 flash   anything else (rogue AP, flood, new device in baseline mode, ...)
//   2 flashes tracker, skimmer, camera glasses (something on or near you)
//   3 flashes fixed surveillance (Flock, ALPR, acoustic, crime center, cell-site simulator)
//   strobe    bodycam, police gear, police radio (people nearby)
// For ACTIVE_MS after an alert the pattern repeats every ~2 s. Then, for REMIND_MS more, the same count
// flashes once every REMIND_EVERY_MS, so a glance at the board later still says something happened, and
// what. The reminder shows the most serious kind seen; a less serious alert never cuts a more serious
// one's active phase short. Locate mode: only short pulses (one per tick, faster when closer).
#include <cstdint>
#include <cstring>

namespace blink {

enum Kind : uint8_t { NONE = 0, INFO, CAMERA, TRACKER, POLICE, OK, FAIL };

static const uint32_t ACTIVE_MS = 30000;
static const uint32_t REMIND_MS = 10UL * 60 * 1000;
static const uint32_t REMIND_EVERY_MS = 10000;

// Higher = more serious. OK / FAIL (self-test) are shown at once but never become a reminder.
inline int rank(Kind k) {
  switch (k) { case INFO: return 1; case CAMERA: return 2; case TRACKER: return 3; case POLICE: return 4;
               case OK: case FAIL: return 5; default: return 0; }
}

inline Kind kindFor(const char* cat) {
  static const char* const cams[] = {"FLOCK", "ALPR", "ACOUSTIC", "CRIME_CENTER", "CELL_SITE_SIMULATOR", "ROADSIDE"};
  static const char* const near[] = {"TRACKER", "SKIMMER", "GLASSES"};
  static const char* const pol[]  = {"BODYCAM", "POLICE_GEAR", "RADIO"};
  for (const char* c : pol)  if (!strcmp(cat, c)) return POLICE;
  for (const char* c : near) if (!strcmp(cat, c)) return TRACKER;
  for (const char* c : cams) if (!strcmp(cat, c)) return CAMERA;
  return INFO;
}

struct Pattern { uint8_t n; uint16_t on, off; uint16_t period; };
inline Pattern pattern(Kind k) {
  switch (k) {
    case INFO:    return {1, 250, 250, 2000};
    case TRACKER: return {2, 200, 200, 2000};
    case CAMERA:  return {3, 100, 150, 2000};
    case POLICE:  return {8, 50, 60, 1400};
    case OK:      return {1, 1500, 0, 60000};
    case FAIL:    return {15, 100, 100, 60000};
    default:      return {0, 0, 0, 1};
  }
}
// The reminder: the same count, shorter flashes.
inline Pattern reminder(Kind k) {
  if (k == POLICE) return {4, 50, 60, 0};
  return {pattern(k).n, 70, 180, 0};
}

// Is the light on 'ms' into a pattern that started at 0?
inline bool lit(const Pattern& p, uint32_t ms) {
  uint32_t step = (uint32_t)p.on + p.off;
  if (!p.n || !p.on || ms >= p.n * step) return false;
  return ms % step < p.on;
}

struct State {
  Kind active = NONE; uint32_t activeAt = 0, activeUntil = 0;
  Kind remind = NONE; uint32_t remindUntil = 0;
  uint32_t pulseUntil = 0; bool pulsing = false;
  bool locate = false;                 // locate mode: pulses only
};

inline bool before(uint32_t now, uint32_t t) { return (int32_t)(now - t) < 0; }

// An alert (or a self-test result) to show.
inline void show(State& s, Kind k, uint32_t now) {
  if (k == NONE) return;
  bool selfTest = (k == OK || k == FAIL);
  bool activeLive = s.active != NONE && before(now, s.activeUntil);
  if (!activeLive || rank(k) >= rank(s.active)) {
    if (!(activeLive && s.active == k)) s.activeAt = now;   // same kind again: keep the rhythm, extend it
    s.active = k;
    s.activeUntil = now + (k == OK ? 1500 : k == FAIL ? 3000 : ACTIVE_MS);
  }
  if (selfTest) return;
  bool remindLive = s.remind != NONE && before(now, s.remindUntil);
  if (!remindLive || rank(k) >= rank(s.remind)) s.remind = k;
  s.remindUntil = now + ACTIVE_MS + REMIND_MS;
}

// Locate mode: one short flash per tick.
inline void pulse(State& s, uint32_t now, uint32_t ms = 40) { s.pulseUntil = now + ms; s.pulsing = true; }

// Forget everything (lights switched off in the settings).
inline void clear(State& s) { s = State(); }

inline bool on(const State& s, uint32_t now) {
  if (s.pulsing && before(now, s.pulseUntil)) return true;
  if (s.locate) return false;
  if (s.active != NONE && before(now, s.activeUntil)) {
    Pattern p = pattern(s.active);
    return lit(p, (now - s.activeAt) % p.period);
  }
  if (s.remind != NONE && before(now, s.remindUntil)) {
    uint32_t since = now - s.activeUntil;         // reminders count from the end of the active phase
    if (since < REMIND_EVERY_MS) return false;    // a pause first, so the two phases don't run together
    return lit(reminder(s.remind), since % REMIND_EVERY_MS);
  }
  return false;
}

}  // namespace blink
