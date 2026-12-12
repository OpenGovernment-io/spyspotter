// Host test for firmware/lib/common/anomaly.h and baseline.h (firmware 0.7.0).
// g++ -std=c++17 -Wall -Wextra -I firmware/lib/common tools/test_anomaly.cpp -o /tmp/ta && /tmp/ta
#include <cstdio>
#include "anomaly.h"
#include "baseline.h"
static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

static void mac(uint8_t* m, uint8_t first, uint32_t n) { m[0] = first; m[1] = 0x11; m[2] = (uint8_t)(n >> 24); m[3] = (uint8_t)(n >> 16); m[4] = (uint8_t)(n >> 8); m[5] = (uint8_t)n; }

int main() {
  using namespace anomaly;
  uint8_t a[6], b[6], c[6];
  mac(a, 0x00, 1); mac(b, 0x00, 2); mac(c, 0x00, 3);
  CHECK(!localMac(a)); { uint8_t l[6]; mac(l, 0x02, 1); CHECK(localMac(l)); }
  CHECK(fnv(a, 6) != fnv(b, 6) && fnv(a, 6) != 0);

  // ---------------------------------------------------------------- Recent
  { static Recent r; CHECK(!r.seen(123456, 1000) && r.seen(123456, 2000) && !r.seen(654321, 2000));
    CHECK(r.seen(123456, 1000 + Recent::ROTATE_MS + 1));            // one rotation: still remembered
    r.seen(1, 2 * Recent::ROTATE_MS + 5000);                        // second rotation
    CHECK(r.seen(123456, 2 * Recent::ROTATE_MS + 5001));            // refreshed at the first rotation, so still there
    r.seen(1, 4 * Recent::ROTATE_MS); r.seen(1, 6 * Recent::ROTATE_MS);
    CHECK(!r.seen(654321, 6 * Recent::ROTATE_MS + 1)); }            // not seen for two rotations: forgotten

  // ---------------------------------------------------------------- evil twin
  { static Twins t; const uint8_t* open = nullptr;
    CHECK(!t.see("CoffeeShop", a, true, 1000, &open));              // the real one, secured
    CHECK(!t.see("CoffeeShop", a, true, 2000, &open));              // same AP again
    CHECK(!t.see("CoffeeShop", b, true, 3000, &open));              // a second AP, same security: a normal mesh
    CHECK(!t.see("Library", c, false, 3500, &open));                // another open network: nothing to do with it
    CHECK(t.see("CoffeeShop", c, false, 4000, &open) && open == c); // same name, open: flagged, and it's the open one
    CHECK(t.see("CoffeeShop", a, true, 5000, &open) && !memcmp(open, c, 6));   // seen from the secured side too
    CHECK(!t.see("", c, false, 5000, &open) && !t.see(nullptr, c, false, 5000, &open)); }
  { static Twins t; const uint8_t* open = nullptr;
    t.see("Home", a, true, 1000, &open);
    CHECK(!t.see("Home", b, false, 1000 + Twins::WITHIN_MS + 1, &open)); }   // a minute apart: not at the same time
  { static Twins t; const uint8_t* open = nullptr; uint8_t m[6];           // table full of other networks: no false hit
    for (uint32_t i = 0; i < 200; i++) { char s[12]; snprintf(s, sizeof s, "net%u", (unsigned)i); mac(m, 0, i);
      CHECK(!t.see(s, m, i & 1, 1000 + i, &open)); } }

  // ---------------------------------------------------------------- beacon flood
  { static BeaconFlood f; uint8_t m[6]; bool hit = false; uint32_t t0 = BeaconFlood::GRACE_MS + 1000;
    for (uint32_t i = 0; i < 100; i++) { mac(m, 0x02, i); if (f.see(m, 1000 + i)) hit = true; }
    CHECK(!hit);                                                    // just switched on: a busy street is all new
    for (uint32_t i = 0; i < 29; i++) { mac(m, 0x02, 1000 + i); CHECK(!f.see(m, t0 + i)); }
    mac(m, 0x02, 1029); CHECK(f.see(m, t0 + 30));                   // the 30th new made-up address in 2 s
    mac(m, 0x02, 1030); CHECK(!f.see(m, t0 + 31));                  // fires once per window
    hit = false;
    for (uint32_t i = 0; i < 30; i++) { mac(m, 0x02, 1000 + i); if (f.see(m, t0 + 5000 + i)) hit = true; }
    CHECK(!hit);                                                    // the same ones again are not new
    for (uint32_t i = 0; i < 200; i++) { mac(m, 0x00, 5000 + i); if (f.see(m, t0 + 9000 + i)) hit = true; }
    CHECK(!hit);                                                    // real (maker-assigned) addresses never count
    for (uint32_t i = 0; i < 60; i++) { mac(m, 0x02, 9000 + i); if (f.see(m, t0 + 20000 + i * 500)) hit = true; }
    CHECK(!hit); }                                                  // 2 new a second while driving: not a flood

  // ---------------------------------------------------------------- BLE flood
  { const uint8_t apple7[] = {0x4C, 0x00, 0x07, 0x19}, apple10[] = {0x4C, 0x00, 0x10, 0x05}, appleF[] = {0x4C, 0x00, 0x0F, 0x05},
                  swift[] = {0x06, 0x00, 0x03, 0x00}, ms1[] = {0x06, 0x00, 0x01, 0x09};
    CHECK(pairingAdvert(true, 0x004C, apple7, 4, false, 0) && pairingAdvert(true, 0x004C, appleF, 4, false, 0));
    CHECK(!pairingAdvert(true, 0x004C, apple10, 4, false, 0));      // "nearby info": every iPhone, all day
    CHECK(pairingAdvert(true, 0x0006, swift, 4, false, 0) && !pairingAdvert(true, 0x0006, ms1, 4, false, 0));
    CHECK(pairingAdvert(false, 0, nullptr, 0, true, 0xFE2C) && !pairingAdvert(false, 0, nullptr, 0, true, 0xFD6F));
    CHECK(!pairingAdvert(true, 0x004C, apple7, 2, false, 0));
    static BleFlood f; uint8_t m[6]; bool hit = false;
    for (uint32_t i = 0; i < 24; i++) { mac(m, 0xC0, i); CHECK(!f.see(m, 1000 + i * 10)); }
    mac(m, 0xC0, 24); CHECK(f.see(m, 1300));                        // 25 new addresses in 5 s
    for (uint32_t i = 0; i < 25; i++) { mac(m, 0xC0, i); if (f.see(m, 9000 + i)) hit = true; }
    CHECK(!hit);                                                    // same addresses: not new
    for (uint32_t i = 0; i < 40; i++) { mac(m, 0xC0, 500 + i); if (f.see(m, 20000 + i * 1000)) hit = true; }
    CHECK(!hit); }                                                  // one a second: a busy cafe, not a flood

  // ---------------------------------------------------------------- deauth, per network
  { static Deauths d; bool hit = false;
    for (int i = 0; i < 19; i++) CHECK(!d.see(a, 1000 + i * 10));
    for (int i = 0; i < 19; i++) CHECK(!d.see(b, 1000 + i * 10));   // 38 frames, but 19 per network
    CHECK(d.see(a, 1200) && !d.see(a, 1210));                       // the 20th for one network, once
    for (int i = 0; i < 40; i++) if (d.see(c, 5000 + i * 200)) hit = true;
    CHECK(!hit); }                                                  // 5 a second: ordinary disconnects

  // ---------------------------------------------------------------- baseline
  { using namespace baseline;
    static State s; uint8_t m[6], n1[6], n2[6]; mac(n1, 0x00, 9001); mac(n2, 0x00, 9002);
    CHECK(!see(s, n1, -40, 0));                                     // off: nothing
    start(s, 1000); CHECK(s.mode == LEARNING && learnLeftS(s, 1000) == 180 && learnLeftS(s, 1000 + 179500) == 1);
    for (uint32_t i = 0; i < 50; i++) { mac(m, 0x00, i); CHECK(!see(s, m, -80, 2000 + i)); }
    CHECK(s.known.n == 50 && !tick(s, 1000 + LEARN_MS - 1) && tick(s, 1000 + LEARN_MS) && s.mode == WATCHING && !tick(s, 1000 + LEARN_MS + 1));
    uint32_t t = 1000 + LEARN_MS + 1000;
    mac(m, 0x00, 7); for (int i = 0; i < 10; i++) CHECK(!see(s, m, -40, t + i));          // it was there before
    for (int i = 0; i < 10; i++) CHECK(!see(s, n1, -85, t + i));                          // new but faint: next door
    CHECK(!see(s, n2, -50, t) && !see(s, n2, -50, t + 1000) && see(s, n2, -50, t + 2000)); // new and close, 3 times
    CHECK(!see(s, n2, -50, t + 3000));                                                    // reported once
    CHECK(!see(s, n1, -50, t) && !see(s, n1, -50, t + PENDING_MS + 2) && !see(s, n1, -50, t + PENDING_MS + 3)
          && see(s, n1, -50, t + PENDING_MS + 4));                                        // a stale first sighting doesn't count
    stop(s); CHECK(!see(s, n1, -40, t + 99999));
    static Known k; for (uint32_t i = 1; i <= 2000; i++) k.add(i * 2654435761u);
    CHECK(k.full() && k.n == Known::N * 3 / 4 && k.has(1 * 2654435761u) && !k.add(77) && !k.has(77));
    static Streams st; uint8_t cam[6]; mac(cam, 0x00, 4242);
    CHECK(!st.see(cam, 50, 30000, 1) && st.see(cam, 60, 40000, 2));                       // busy two windows running
    CHECK(!st.see(cam, 60, 40000, 3) && st.see(cam, 60, 40000, 4));                       // then it starts over
    CHECK(!st.see(n1, 50, 30000, 1) && !st.see(n1, 5, 30000, 2) && !st.see(n1, 50, 30000, 3));   // a quiet window breaks it
    CHECK(!st.see(n2, 50, 30000, 1) && !st.see(n2, 50, 30000, 3));                        // a missed window breaks it
    CHECK(!st.see(a, 500, 1000, 1) && !st.see(a, 500, 1000, 2)); }                        // many tiny frames: not a stream

  printf(fails ? "%d FAILED\n" : "ALL PASSED\n", fails);
  return fails != 0;
}
