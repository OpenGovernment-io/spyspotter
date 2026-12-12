// Host test for firmware/lib/common/sample.h (position samples of fixed cameras for spy pinpoint).
//   g++ -std=c++17 -I firmware/lib/common tools/test_sample.cpp -o /tmp/p && /tmp/p
#include "sample.h"
#include <cstdio>

static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

// About 1.11 m per E5 unit of latitude: north by m meters.
static int32_t north(int32_t lat, double m) { return lat + (int32_t)(m / geo::M_PER_E5 + 0.5); }

int main() {
  using namespace sample;
  const uint8_t cam[6] = {0xB4, 0x1E, 0x52, 1, 2, 3}, cam2[6] = {0xB4, 0x1E, 0x52, 9, 9, 9};
  const int32_t lat0 = 4130800, lon0 = -7292500;     // New Haven
  Gate g;

  // ---- no fix: never a sample
  logged(g, cam, 7, 0, false, 0, 0);
  CHECK(!want(g, cam, 7, 10000, false, 0, 0));

  // ---- first fix after a record logged without one: sampled (nothing to measure from)
  CHECK(want(g, cam, 7, 11000, true, lat0, lon0));

  // ---- the gate: gap and distance
  Gate h;
  logged(h, cam, 7, 0, true, lat0, lon0);
  CHECK(!want(h, cam, 7, 1000, true, north(lat0, 40), lon0));      // moved, but < GAP_MS
  CHECK(!want(h, cam, 7, 5000, true, north(lat0, 10), lon0));      // gap ok, only 10 m
  CHECK(want(h, cam, 7, 5000, true, north(lat0, 20), lon0));       // gap ok, 20 m
  CHECK(!want(h, cam, 7, 9000, true, north(lat0, 30), lon0));      // 10 m from the last SAMPLE
  CHECK(want(h, cam, 7, 9000, true, north(lat0, 40), lon0));
  CHECK(!want(h, cam, 7, 9500, true, north(lat0, 80), lon0));      // too soon again
  CHECK(want(h, cam2, 7, 1000, true, lat0, lon0));                 // no slot yet (record long ago): sampled
  CHECK(!want(h, cam2, 7, 2000, true, north(lat0, 50), lon0));     // and then the gate applies
  CHECK(find(h, cam, 8) == nullptr && find(h, cam, 7) != nullptr); // signature id is part of the key

  // ---- parked: never
  Gate p;
  logged(p, cam, 7, 0, true, lat0, lon0);
  int n = 0;
  for (uint32_t t = 1000; t < 600000; t += 1000) n += want(p, cam, 7, t, true, north(lat0, 3), lon0);
  CHECK(n == 0);

  // ---- a drive-by at 50 km/h (13.9 m/s), heard every 0.5 s over 300 m: ~10 samples, GAP_MS apart
  Gate d;
  logged(d, cam, 7, 0, true, lat0, lon0);
  n = 0; uint32_t lastT = 0; bool spaced = true;
  for (uint32_t t = 500; t <= 21500; t += 500) {
    if (want(d, cam, 7, t, true, north(lat0, 13.9 * t / 1000.0), lon0)) {
      if (lastT && t - lastT < GAP_MS) spaced = false;
      lastT = t; n++;
    }
  }
  CHECK(n >= 9 && n <= 11);
  CHECK(spaced);

  // ---- walking (1.4 m/s): the distance rules, ~one per 15 m
  Gate w;
  logged(w, cam, 7, 0, true, lat0, lon0);
  n = 0;
  for (uint32_t t = 1000; t <= 107000; t += 1000) n += want(w, cam, 7, t, true, north(lat0, 1.4 * t / 1000.0), lon0);
  CHECK(n >= 9 && n <= 10);                          // 150 m / 15 m

  // ---- crawling in traffic for an hour: capped per pass
  Gate c;
  logged(c, cam, 7, 0, true, lat0, lon0);
  n = 0;
  for (uint32_t t = 1000; t <= 3600000; t += 1000) n += want(c, cam, 7, t, true, north(lat0, 5.0 * t / 1000.0), lon0);
  CHECK(n == MAX_PER_PASS);
  // not heard for longer than PASS_END_MS: a new pass, the count starts again
  CHECK(want(c, cam, 7, 3600000 + PASS_END_MS + 1000, true, north(lat0, 30000), lon0));
  // a full record also restarts the count after a quiet spell
  Gate r;
  logged(r, cam, 7, 0, true, lat0, lon0);
  const uint32_t end = 3000 * (MAX_PER_PASS + 10);
  for (uint32_t t = 3000; t <= end; t += 3000) want(r, cam, 7, t, true, north(lat0, 20.0 * t / 3000.0), lon0);
  CHECK(r.s[0].n == MAX_PER_PASS);
  logged(r, cam, 7, end + PASS_END_MS + 1, true, lat0, lon0);
  CHECK(r.s[0].n == 0);

  // ---- slots: more devices than SLOTS reuse the one heard longest ago
  Gate s;
  for (int i = 0; i < SLOTS + 4; i++) {
    uint8_t m[6] = {1, 2, 3, 4, 5, (uint8_t)i};
    logged(s, m, 7, 1000 * i, true, lat0, lon0);
  }
  int used = 0; for (auto& x : s.s) used += x.used;
  CHECK(used == SLOTS);
  { uint8_t m0[6] = {1, 2, 3, 4, 5, 0}; CHECK(find(s, m0, 7) == nullptr); }     // oldest went first
  { uint8_t mL[6] = {1, 2, 3, 4, 5, (uint8_t)(SLOTS + 3)}; CHECK(find(s, mL, 7) != nullptr); }

  printf("%d/%d checks passed\n", checks - fails, checks);
  return fails ? 1 : 0;
}
