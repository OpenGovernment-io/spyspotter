// Host test for firmware/lib/common/geo.h, sites.h and locate.h (firmware 0.6.0).
// g++ -std=c++17 -Wall -Wextra -I firmware/lib/common tools/test_field.cpp -o /tmp/tf && /tmp/tf
#include <cstdio>
#include <cmath>
#include <vector>
#include "geo.h"
#include "sites.h"
#include "locate.h"
static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)
static bool near(float a, float b, float tol) { return fabsf(a - b) <= tol; }

// ---- an SSK1 file in memory (same layout tools/sites.py writes)
static std::vector<uint8_t> blob;
static void put32(int32_t v) { for (int i = 0; i < 4; i++) blob.push_back((uint8_t)((uint32_t)v >> (8 * i))); }
static void build(std::initializer_list<sites::Row> rows) {
  blob.assign({'S', 'S', 'K', '1'}); put32((int32_t)rows.size());
  for (const auto& r : rows) { put32(r.lat); put32(r.lon); blob.push_back(r.cat); }
}
static int reads = 0;
static bool rd(void*, uint32_t off, uint8_t* buf, uint32_t n) {
  reads++;
  if (off + n > blob.size()) return false;
  memcpy(buf, blob.data() + off, n); return true;
}

int main() {
  // ---------------------------------------------------------------- geo
  CHECK(geo::toE5(41.3) == 4130000 && geo::toE5(-72.92) == -7292000 && geo::toE5(0.000004) == 0);
  CHECK(near(geo::distM(4130000, -7292000, 4130100, -7292000), 111.3f, 0.2f));        // 100e-5 deg north
  CHECK(near(geo::distM(4130000, -7292000, 4130000, -7291900), 83.6f, 0.3f));         // 100e-5 deg east at 41.3 N
  CHECK(near(geo::distM(0, 17999990, 0, -17999990), 22.3f, 0.2f));                    // across the date line
  CHECK(geo::distM(4130000, -7292000, 4130000, -7292000) == 0);

  // ---------------------------------------------------------------- sites
  const sites::Row A{4130000, -7292000, 0}, D{4130000, -7280000, 1}, B{4130050, -7292000, 1}, C{4140000, -7292000, 2};
  build({A, D, B, C});                                                               // sorted by lat, then lon
  sites::File f;
  CHECK(sites::open(f, rd, nullptr, blob.size()) && f.count == 4);
  { sites::File g; CHECK(!sites::open(g, rd, nullptr, blob.size() - 1) && g.count == 0); }   // cut short
  { sites::File g; blob[0] = 'X'; CHECK(!sites::open(g, rd, nullptr, blob.size())); blob[0] = 'S'; }
  { sites::File g; CHECK(!sites::open(g, rd, nullptr, 3)); }
  sites::Row r;
  CHECK(sites::row(f, 2, r) && r.lat == B.lat && r.lon == B.lon && r.cat == 1);
  CHECK(!sites::row(f, 4, r));
  CHECK(sites::lowerBound(f, 4130050) == 2 && sites::lowerBound(f, 5000000) == 4 && sites::lowerBound(f, -9000000) == 0);

  sites::Armed arm; float d = 0;
  CHECK(sites::check(f, arm, 4130010, -7292000, 150, r, d) && r.lat == A.lat && r.lon == A.lon && near(d, 11.1f, 0.3f));
  CHECK(sites::check(f, arm, 4130010, -7292000, 150, r, d) && r.lat == B.lat && near(d, 44.5f, 0.3f));   // next nearest
  CHECK(!sites::check(f, arm, 4130010, -7292000, 150, r, d));                         // both announced: quiet
  CHECK(!sites::check(f, arm, 4130100, -7292000, 150, r, d));                         // still inside 2x radius
  CHECK(!sites::check(f, arm, 4130400, -7292000, 150, r, d) && arm.n == 0);           // 445 m away: re-armed
  CHECK(sites::check(f, arm, 4130000, -7292000, 150, r, d) && r.lat == A.lat && d < 1);   // second pass alerts again
  { sites::Armed a2; CHECK(sites::check(f, a2, 4130010, -7292000, 30, r, d) && r.lat == A.lat);
    CHECK(!sites::check(f, a2, 4130010, -7292000, 30, r, d)); }                       // B is 44 m away: outside 30 m
  { sites::Armed a2; CHECK(!sites::check(f, a2, 4135000, -7292000, 150, r, d)); }      // nothing near
  { sites::Armed a2; CHECK(sites::check(f, a2, 4130000, -7280010, 150, r, d) && r.cat == 1 && r.lon == D.lon); }   // same latitude, other town
  reads = 0; { sites::Armed a2; sites::check(f, a2, 4130010, -7292000, 150, r, d); } CHECK(reads < 12);   // a few seeks, not a scan
  { sites::File e; build({}); CHECK(sites::open(e, rd, nullptr, blob.size()) && e.count == 0);
    sites::Armed a2; CHECK(!sites::check(e, a2, 4130000, -7292000, 150, r, d)); }
  { sites::Armed a2; for (int i = 0; i < 13; i++) a2.add(i, i);
    CHECK(a2.n == sites::Armed::N && a2.has(12, 12) && !a2.has(0, 0) && a2.has(1, 1)); }   // full: the oldest goes

  // ---------------------------------------------------------------- locate
  CHECK(locate::closeness(-92) == 0 && locate::closeness(-120) == 0 && locate::closeness(-38) == 1 && locate::closeness(-10) == 1);
  CHECK(near(locate::closeness(-65), 0.5f, 0.01f));
  CHECK(locate::intervalMs(-92) == 1100 && locate::intervalMs(-38) == 80 && locate::pitchHz(-92) == 300 && locate::pitchHz(-38) == 3000);
  CHECK(locate::intervalMs(-50) < locate::intervalMs(-70) && locate::pitchHz(-50) > locate::pitchHz(-70));
  CHECK(locate::bars(-38, 3) == 3 && locate::bars(-92, 3) == 0 && locate::bars(-65, 3) == 2);
  locate::State s; locate::start(s, 1000); int hz = 0;
  CHECK(locate::lost(s, 1000) && !locate::expired(s, 1000 + locate::MAX_MS) && locate::expired(s, 1001 + locate::MAX_MS));
  CHECK(!locate::tick(s, 2000, hz) && locate::tick(s, 2500, hz) && hz == 200);        // nothing heard: slow low tick
  locate::feed(s, 5, 3000); CHECK(!s.has);                                           // not a signal strength
  locate::feed(s, -60, 3000); CHECK(s.has && s.ema == -60 && !locate::lost(s, 3000));
  locate::feed(s, -80, 3010); CHECK(near(s.ema, -66, 0.01f));                         // smoothed
  locate::feed(s, -38, 3020); locate::feed(s, -38, 3030); locate::feed(s, -38, 3040);
  CHECK(locate::tick(s, 3050, hz) && hz > 1500 && !locate::tick(s, 3060, hz));        // strong: fast, high ticks
  CHECK(!locate::lost(s, 3040 + locate::LOST_MS) && locate::lost(s, 3041 + locate::LOST_MS));

  printf(fails ? "%d FAILED\n" : "ALL PASSED\n", fails);
  return fails != 0;
}
