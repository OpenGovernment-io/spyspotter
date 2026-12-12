// Host test for firmware/lib/common/blink.h (the Dongle's one-colour alert light).
//   g++ -std=c++17 -I firmware/lib/common tools/test_blink.cpp -o /tmp/b && /tmp/b
#include "blink.h"
#include <cstdio>

static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

using namespace blink;

// How many separate flashes start in [from, to), sampled every ms.
static int flashes(const State& s, uint32_t from, uint32_t to) {
  int n = 0; bool was = false;
  for (uint32_t i = 0; i < to - from; i++) { bool o = on(s, from + i); if (o && !was) n++; was = o; }
  return n;
}

int main() {
  // ---- categories
  CHECK(kindFor("FLOCK") == CAMERA); CHECK(kindFor("ALPR") == CAMERA); CHECK(kindFor("CELL_SITE_SIMULATOR") == CAMERA);
  CHECK(kindFor("TRACKER") == TRACKER); CHECK(kindFor("GLASSES") == TRACKER);
  CHECK(kindFor("BODYCAM") == POLICE); CHECK(kindFor("RADIO") == POLICE);
  CHECK(kindFor("NEW_DEVICE") == INFO); CHECK(kindFor("ROGUE_AP") == INFO); CHECK(kindFor("") == INFO);

  // ---- nothing: dark
  State s;
  CHECK(!on(s, 0)); CHECK(flashes(s, 0, 5000) == 0);

  // ---- one flash count per kind, in each 2 s cycle
  const uint32_t T = 100000;
  struct { Kind k; int n; } want[] = {{INFO, 1}, {TRACKER, 2}, {CAMERA, 3}, {POLICE, 8}};
  for (auto& w : want) {
    State a; show(a, w.k, T);
    Pattern p = pattern(w.k);
    CHECK(on(a, T));                                         // lights at once
    CHECK(flashes(a, T, T + p.period) == w.n);
    CHECK(flashes(a, T + p.period, T + 2 * p.period) == w.n);  // and repeats
    CHECK(p.n * (p.on + p.off) < p.period);                  // a visible pause between groups
  }

  // ---- active 30 s, then a pause, then a reminder every 10 s with the same count
  State c; show(c, CAMERA, T);
  CHECK(flashes(c, T + ACTIVE_MS - 2000, T + ACTIVE_MS) == 3);
  CHECK(flashes(c, T + ACTIVE_MS, T + ACTIVE_MS + REMIND_EVERY_MS) == 0);
  CHECK(flashes(c, T + ACTIVE_MS + REMIND_EVERY_MS, T + ACTIVE_MS + 2 * REMIND_EVERY_MS) == 3);
  CHECK(flashes(c, T + ACTIVE_MS + REMIND_MS - REMIND_EVERY_MS, T + ACTIVE_MS + REMIND_MS) == 3);
  CHECK(flashes(c, T + ACTIVE_MS + REMIND_MS, T + ACTIVE_MS + REMIND_MS + 3 * REMIND_EVERY_MS) == 0);   // then dark

  // ---- a less serious alert doesn't cut a more serious one short
  State m; show(m, POLICE, T); show(m, INFO, T + 5000);
  CHECK(m.active == POLICE);
  CHECK(flashes(m, T + 6000 + 200, T + 6000 + 200 + 1400) == 8);
  // ...but shows once that one's active phase is over, and the reminder stays the serious one
  show(m, INFO, T + ACTIVE_MS + 1000);
  CHECK(m.active == INFO); CHECK(m.remind == POLICE);
  uint32_t end = m.activeUntil;
  CHECK(flashes(m, end + REMIND_EVERY_MS, end + 2 * REMIND_EVERY_MS) == 4);   // police reminder: 4 quick ones
  // a more serious one takes over at once
  State u; show(u, INFO, T); show(u, TRACKER, T + 3000);
  CHECK(u.active == TRACKER); CHECK(flashes(u, T + 3000, T + 5000) == 2);

  // ---- same kind again: extends, keeps the rhythm
  State r; show(r, TRACKER, T); show(r, TRACKER, T + 20000);
  CHECK(r.activeAt == T); CHECK(r.activeUntil == T + 20000 + ACTIVE_MS);

  // ---- self-test: shown, never a reminder, doesn't replace an alert's reminder
  State t; show(t, OK, T);
  CHECK(on(t, T + 1000)); CHECK(!on(t, T + 1600)); CHECK(t.remind == NONE);
  CHECK(flashes(t, T + 1600, T + 120000) == 0);
  State f; show(f, FAIL, T);
  CHECK(flashes(f, T, T + 3000) == 15); CHECK(flashes(f, T + 3000, T + 60000) == 0);

  // ---- locate: pulses only, alerts hidden
  State l; show(l, CAMERA, T); l.locate = true;
  CHECK(!on(l, T)); pulse(l, T + 10); CHECK(on(l, T + 20)); CHECK(!on(l, T + 60));
  l.locate = false; CHECK(on(l, T + 2000));                 // back to the alert when locate stops

  // ---- millis() wrap
  State w; show(w, INFO, 0xFFFFFF00u);
  CHECK(on(w, 0xFFFFFF00u)); CHECK(flashes(w, 0xFFFFFF00u, 0xFFFFFF00u + 2000) == 1);
  CHECK(flashes(w, 0x00000100u, 0x00000100u + 2000) == 1);   // still active after the wrap

  clear(w); CHECK(!on(w, 0x200));

  printf("%d/%d checks passed\n", checks - fails, checks);
  return fails ? 1 : 0;
}
