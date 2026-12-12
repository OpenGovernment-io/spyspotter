// Host test for firmware/lib/common/hostfix.h (position and clock from the phone, tiers without GPS).
//   g++ -std=c++17 -I firmware/lib/common tools/test_hostfix.cpp -o /tmp/h && /tmp/h
#include "hostfix.h"
#include <cstring>
#include <cstdio>
#include <cmath>

static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

static bool isoIs(int64_t t, const char* want) {
  char b[21]; hostfix::iso(t, b);
  if (strcmp(b, want)) { printf("  iso(%lld) = %s, want %s\n", (long long)t, b, want); return false; }
  return true;
}

int main() {
  using namespace hostfix;

  // ---- dates
  CHECK(isoIs(0, "1970-01-01T00:00:00Z"));
  CHECK(isoIs(951782400, "2000-02-29T00:00:00Z"));            // leap day in a century year that is one
  CHECK(isoIs(1709251199, "2024-02-29T23:59:59Z"));
  CHECK(isoIs(1709251200, "2024-03-01T00:00:00Z"));
  CHECK(isoIs(1735689599, "2024-12-31T23:59:59Z"));
  CHECK(isoIs(1795010587, "2026-11-18T14:03:07Z"));
  CHECK(isoIs(4102444799LL, "2099-12-31T23:59:59Z"));

  // ---- nothing set
  State s;
  char b[21];
  CHECK(!position(s, 1000));
  CHECK(!timeNow(s, 1000, b));

  // ---- clock only
  In in; in.t = 1795010587;
  CHECK(set(s, in, 5000) == nullptr);
  CHECK(s.hasClock && !s.hasPos);
  CHECK(timeNow(s, 5000, b) && !strcmp(b, "2026-11-18T14:03:07Z"));
  CHECK(timeNow(s, 5999, b) && !strcmp(b, "2026-11-18T14:03:07Z"));
  CHECK(timeNow(s, 6000, b) && !strcmp(b, "2026-11-18T14:03:08Z"));
  CHECK(timeNow(s, 5000 + 90 * 60000, b) && !strcmp(b, "2026-11-18T15:33:07Z"));   // past the rebase point
  CHECK(timeNow(s, 5000 + 90 * 60000 + 2500, b) && !strcmp(b, "2026-11-18T15:33:09Z"));

  // ---- position, fresh then stale
  In p; p.pos = true; p.lat = 41.3072; p.lon = -72.920133; p.acc = 12.4; p.t = 1795010600;
  CHECK(set(s, p, 100000) == nullptr);
  CHECK(position(s, 100000));
  CHECK(position(s, 100000 + FRESH_MS));
  CHECK(!position(s, 100000 + FRESH_MS + 1));
  CHECK(std::fabs(s.lat - 41.3072) < 1e-9 && std::fabs(s.lon + 72.920133) < 1e-9 && std::fabs(s.acc - 12.4f) < 1e-3);
  CHECK(timeNow(s, 100000 + 60000, b) && !strcmp(b, "2026-11-18T14:04:20Z"));       // the clock outlives the position

  // ---- a message without a position clears it; the clock stays
  In t2; t2.t = 1795010700;
  CHECK(set(s, p, 200000) == nullptr && position(s, 200000));
  CHECK(set(s, t2, 201000) == nullptr);
  CHECK(!position(s, 201000) && s.hasClock);

  // ---- position without accuracy or time
  In bare; bare.pos = true; bare.lat = -33.9; bare.lon = 151.2;
  State n;
  CHECK(set(n, bare, 10) == nullptr && position(n, 10) && n.acc < 0 && !n.hasClock);

  // ---- refused, and nothing changes
  State keep = s;
  auto same = [&] { return s.hasPos == keep.hasPos && s.t0 == keep.t0 && s.t0At == keep.t0At && s.lat == keep.lat; };
  In bad = p; bad.lat = 91;                 CHECK(set(s, bad, 300000) != nullptr && same());
  bad = p; bad.lon = -180.5;                CHECK(set(s, bad, 300000) != nullptr && same());
  bad = p; bad.lat = std::nan("");          CHECK(set(s, bad, 300000) != nullptr && same());
  bad = p; bad.acc = 1e9;                   CHECK(set(s, bad, 300000) != nullptr && same());
  bad = p; bad.acc = std::nan("");          CHECK(set(s, bad, 300000) != nullptr && same());
  bad = p; bad.t = 12345;                   CHECK(set(s, bad, 300000) != nullptr && same());   // 1970: not a clock
  bad = p; bad.t = 1795010587000.0;         CHECK(set(s, bad, 300000) != nullptr && same());   // milliseconds
  bad = p; bad.t = std::nan("");            CHECK(set(s, bad, 300000) != nullptr && same());

  // ---- millis() wraps (49.7 days): fresh across the wrap, and the clock carries on
  State w; In wp = p; wp.t = 1795010587;
  CHECK(set(w, wp, 0xFFFFF000u) == nullptr);
  CHECK(position(w, 0x00000100u));                             // 4352 ms later
  CHECK(!position(w, 0x00010000u));                            // 69 s later
  CHECK(timeNow(w, 0xFFFFF000u + 5000u, b) && !strcmp(b, "2026-11-18T14:03:12Z"));
  State c; In ct; ct.t = 1795010587;
  CHECK(set(c, ct, 0) == nullptr);
  uint32_t now = 0; int64_t want = 1795010587;
  for (int h = 0; h < 24 * 60; h++) { now += 3600000u; want += 3600; CHECK(unixNow(c, now) == want); }   // 60 days, hourly

  printf("%d checks, %d failed\n", checks, fails);
  return fails ? 1 : 0;
}
