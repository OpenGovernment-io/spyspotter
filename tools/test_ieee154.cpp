// Host test for firmware/lib/common/ieee154.h (firmware 0.8.0) and the one-sighting option of baseline::see.
// g++ -std=c++17 -Wall -Wextra -I firmware/lib/common tools/test_ieee154.cpp -o /tmp/t154 && /tmp/t154
#include <cstdio>
#include <vector>
#include "ieee154.h"
#include "baseline.h"
static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

using namespace ieee154;
typedef std::vector<uint8_t> V;
static bool P(const V& v, Frame& f) { return parse(v.data(), v.size(), f); }
static const uint8_t EXT_AIR[8] = {0x88, 0x77, 0x66, 0x55, 0x44, 0x33, 0x22, 0x11};   // as sent: low byte first
static const uint8_t EXT[8] = {0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88};       // as read
static V cat(V a, const V& b) { a.insert(a.end(), b.begin(), b.end()); return a; }
static V ext() { return V(EXT_AIR, EXT_AIR + 8); }

int main() {
  Frame f;
  // MAC header used by Zigbee: data, ack request, PAN compression, short addresses. PAN 0x1a62, 0x0000 <- 0x4f3c
  const V mac = {0x61, 0x88, 0x2a, 0x62, 0x1a, 0x00, 0x00, 0x3c, 0x4f};

  // ---------------------------------------------------------------- Zigbee
  // network data frame that this device originated, with its 64-bit address
  V z = cat(cat(mac, {0x08, 0x10, 0x00, 0x00, 0x3c, 0x4f, 0x1e, 0x07}), ext());
  CHECK(P(z, f) && f.type == 1 && !f.secured && f.hasPan && f.pan == 0x1a62 && f.hasShort && f.a16 == 0x4f3c);
  CHECK(f.proto == ZIGBEE && f.hasExt && !memcmp(f.ext, EXT, 8));
  // link status (network command, encrypted payload flag, broadcast): same address rules
  V ls = cat(cat({0x41, 0x88, 0x10, 0x62, 0x1a, 0xff, 0xff, 0x3c, 0x4f}, {0x09, 0x12, 0xfc, 0xff, 0x3c, 0x4f, 0x01, 0x55}), ext());
  CHECK(P(ls, f) && f.proto == ZIGBEE && f.hasExt && !memcmp(f.ext, EXT, 8));
  // destination 64-bit address present too: the source one comes after it
  V both = cat(cat(cat(mac, {0x08, 0x18, 0x00, 0x00, 0x3c, 0x4f, 0x1e, 0x07}), V(8, 0xAA)), ext());
  CHECK(P(both, f) && f.hasExt && !memcmp(f.ext, EXT, 8));
  // relayed: the network source (0x9999) is not the transmitter, so the 64-bit address is not this device's
  V relay = cat(cat(mac, {0x08, 0x10, 0x00, 0x00, 0x99, 0x99, 0x1e, 0x07}), ext());
  CHECK(P(relay, f) && f.proto == ZIGBEE && !f.hasExt && f.a16 == 0x4f3c);
  // cut short before the 64-bit address ends (the scanner keeps 64 bytes): still a Zigbee device, no address
  V cut(z.begin(), z.end() - 3);
  CHECK(P(cut, f) && f.proto == ZIGBEE && !f.hasExt);
  // no 64-bit address flagged
  CHECK(P(cat(mac, {0x08, 0x00, 0x00, 0x00, 0x3c, 0x4f, 0x1e, 0x07, 0x01, 0x02}), f) && f.proto == ZIGBEE && !f.hasExt);
  // beacon: no destination, source PAN + short address, then protocol ID 0 and stack profile 2
  CHECK(P({0x00, 0x80, 0x31, 0x62, 0x1a, 0x00, 0x00, 0xff, 0xcf, 0x00, 0x00, 0x00, 0x22, 0x84}, f) &&
        f.type == 0 && f.pan == 0x1a62 && f.a16 == 0 && f.hasShort && f.proto == ZIGBEE);

  // ---------------------------------------------------------------- Thread
  // secured data frame (2006 version), short addresses: payload is ciphertext
  CHECK(P({0x69, 0x98, 0x07, 0xce, 0xfa, 0x00, 0x04, 0x00, 0x7c, 0x0d, 0x01, 0x02, 0x03}, f) &&
        f.secured && f.proto == THREAD && f.pan == 0xface && f.a16 == 0x7c00 && !f.hasExt);
  // MLE advertisement: 64-bit source, broadcast, 6LoWPAN IPHC payload
  V mle = cat(cat({0x41, 0xc8, 0x09, 0xce, 0xfa, 0xff, 0xff}, ext()), {0x7f, 0x3b, 0x01});
  CHECK(P(mle, f) && f.proto == THREAD && f.hasExt && !f.hasShort && !memcmp(f.ext, EXT, 8) && f.pan == 0xface);
  // Thread beacon: protocol ID 3
  CHECK(P({0x00, 0x80, 0x31, 0xce, 0xfa, 0x00, 0x7c, 0xff, 0x0f, 0x00, 0x00, 0x03, 0x91}, f) && f.proto == THREAD);
  // 802.15.4-2015 frame, both 64-bit addresses, PAN compression: no PAN ID in the frame at all
  V v2 = cat(cat({0x49, 0xec, 0x05}, V(8, 0xBB)), ext());
  CHECK(P(v2, f) && !f.hasPan && f.hasExt && !memcmp(f.ext, EXT, 8) && f.proto == THREAD);
  // 2015, sequence number left out, destination PAN + short, source short
  CHECK(P({0x41, 0xa9, 0xce, 0xfa, 0x00, 0x04, 0x00, 0x7c, 0x7f, 0x33}, f) && f.pan == 0xface && f.a16 == 0x7c00 && f.proto == THREAD);

  // ---------------------------------------------------------------- not a sender / malformed
  CHECK(!P({0x02, 0x00, 0x31}, f));                                     // acknowledgement
  CHECK(!P({0x03, 0x08, 0x31, 0xff, 0xff, 0xff, 0xff, 0x07}, f));       // beacon request: no source
  CHECK(!P({0x61, 0x88, 0x2a, 0x62, 0x1a, 0x00, 0x00, 0x3c}, f));       // source address cut off
  CHECK(!P({0x61, 0x88, 0x2a, 0x62, 0x1a, 0x00, 0x00, 0xfe, 0xff}, f)); // source 0xfffe: no short address
  CHECK(!P({0x61, 0x84, 0x2a, 0x62, 0x1a, 0x00, 0x00, 0x3c, 0x4f}, f)); // reserved address mode
  CHECK(!P({0x61, 0xb8, 0x2a, 0x62, 0x1a, 0x00, 0x00, 0x3c, 0x4f}, f)); // reserved frame version
  CHECK(!P({0x41, 0x80, 0x2a, 0x3c, 0x4f}, f));                         // 2006: PAN compression with no destination
  CHECK(!P({0x61, 0x88}, f) && !parse(nullptr, 9, f));
  CHECK(P(cat(mac, {0x55}), f) && f.proto == UNKNOWN);                  // some other 802.15.4 network
  CHECK(P({0x63, 0x88, 0x2a, 0x62, 0x1a, 0x00, 0x00, 0x3c, 0x4f, 0x04}, f) && f.type == 3 && f.proto == UNKNOWN);   // MAC command

  // ---------------------------------------------------------------- key
  { uint8_t k1[6], k2[6], k3[6];
    P(z, f); key(f, k1); P(relay, f); key(f, k2);                       // same device, with and without the long address
    CHECK(!memcmp(k1, k2, 6));
    P({0x61, 0x88, 0x2a, 0x63, 0x1a, 0x00, 0x00, 0x3c, 0x4f, 0x55}, f); key(f, k3);
    CHECK(memcmp(k1, k3, 6));                                           // same short address on another network
    P(mle, f); key(f, k3); CHECK(memcmp(k1, k3, 6)); }

  // ---------------------------------------------------------------- Nodes
  { static Nodes t; CHECK(t.count() == 0 && t.networks() == 0);
    P(relay, f); Node& a = t.see(f, -60, 15, 1000); CHECK(!a.hasExt && a.frames == 1 && a.proto == ZIGBEE);
    P(z, f); Node& b = t.see(f, -55, 15, 2000); CHECK(&a == &b && b.hasExt && b.frames == 2 && b.rssi == -55);
    P(cat(mac, {0x55}), f); Node& c = t.see(f, -50, 15, 3000);          // a frame that says less: nothing is forgotten
    CHECK(&c == &a && c.hasExt && c.proto == ZIGBEE && !memcmp(c.ext, EXT, 8));
    P(mle, f); t.see(f, -70, 25, 4000); t.see(f, -70, 25, 5000);
    CHECK(t.count() == 2 && t.networks() == 2);
    for (int i = 0; i < 40; i++) {                                      // more devices than slots: the oldest go
      V m = {0x61, 0x88, 0x2a, 0x62, 0x1a, 0x00, 0x00, (uint8_t)i, 0x10, 0x55};
      P(m, f); t.see(f, -60, 15, 10000 + i);
    }
    CHECK(t.count() == Nodes::N && t.networks() == 1); }

  // ---------------------------------------------------------------- Hopper
  { Hopper h; uint16_t seen = 0;
    for (int i = 0; i < 16; i++) { uint8_t c = h.next(); CHECK(c >= 11 && c <= 26); seen |= 1u << (c - 11); }
    CHECK(seen == 0xFFFF);                                              // the first sweep covers every channel
    Hopper q; CHECK(q.next() == 15); CHECK(q.next() == 20); CHECK(q.next() == 25); CHECK(q.next() == 11);   // usual ones first
    seen = 0;
    for (int i = 0; i < 16; i++) { uint8_t c = h.next(); seen |= 1u << (c - 11); }
    CHECK(seen == 0xFFFF);                                              // nothing heard: keeps sweeping
    h.heard(15); h.heard(25); h.heard(9); h.heard(27);
    CHECK(h.active == ((1u << 4) | (1u << 14)));
    int on = 0; uint16_t rest = 0;
    for (int i = 0; i < 64; i++) { uint8_t c = h.next(); if (c == 15 || c == 25) on++; rest |= 1u << (c - 11); }
    CHECK(on >= 48);                                                    // three in four on the busy channels
    CHECK(rest == 0xFFFF); }                                            // and the sweep still gets everywhere

  // ---------------------------------------------------------------- baseline::see with one sighting
  { static baseline::State s; uint8_t k[6], k2[6];
    P(z, f); key(f, k); P(mle, f); key(f, k2);
    baseline::start(s, 0);
    CHECK(!baseline::see(s, k, -50, 1000, 1));                          // learning: remembered, not reported
    baseline::tick(s, baseline::LEARN_MS);
    CHECK(!baseline::see(s, k, -50, baseline::LEARN_MS + 10, 1));       // known
    CHECK(!baseline::see(s, k2, -80, baseline::LEARN_MS + 20, 1));      // too weak: probably next door
    CHECK(baseline::see(s, k2, -60, baseline::LEARN_MS + 30, 1));       // new, on the first good sighting
    CHECK(!baseline::see(s, k2, -60, baseline::LEARN_MS + 40, 1));      // once
    uint8_t w[6] = {0, 1, 2, 3, 4, 5};
    CHECK(!baseline::see(s, w, -60, baseline::LEARN_MS + 50));          // the default still wants three
    CHECK(!baseline::see(s, w, -60, baseline::LEARN_MS + 60) && baseline::see(s, w, -60, baseline::LEARN_MS + 70)); }

  printf(fails ? "%d FAILED\n" : "ieee154: all passed\n", fails);
  return fails != 0;
}
