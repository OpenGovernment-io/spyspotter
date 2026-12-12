// Host unit test for firmware/lib/signatures. Build & run:
//   g++ -std=c++17 -DSIG_WITH_LABELS -I firmware/lib/signatures tools/test_signatures.cpp -o /tmp/t && /tmp/t
#include <cstdio>
#include <cstdlib>
#include "signatures.h"
using namespace sig;
static int fails = 0;
#define CHECK(c, msg) do { if (!(c)) { printf("FAIL: %s\n", msg); fails++; } else printf("ok   %s\n", msg); } while (0)
static bool hasCat(Hit* h, int n, Cat c) { for (int i = 0; i < n; i++) if (h[i].cat == c) return true; return false; }

int main() {
  Hit h[16]; int n;
  uint8_t flock[6] = {0xb4, 0x1e, 0x52, 0x11, 0x22, 0x33};
  n = matchWifi(flock, "", h, 16);  CHECK(hasCat(h, n, CAT_FLOCK), "Flock registered OUI b4:1e:52 -> FLOCK");
  uint8_t fusus[6] = {0x84, 0xb3, 0x86, 0x5a, 0x00, 0x01};      // OUI-36 84:b3:86:5
  n = matchWifi(fusus, nullptr, h, 16); CHECK(hasCat(h, n, CAT_CRIME_CENTER), "Fusus OUI-36 prefix matches");
  uint8_t notfusus[6] = {0x84, 0xb3, 0x86, 0x4a, 0x00, 0x01};
  n = matchWifi(notfusus, nullptr, h, 16); CHECK(!hasCat(h, n, CAT_CRIME_CENTER), "OUI-36 prefix rejects neighbour block");
  n = matchWifi(nullptr, "Flock Camera net.", h, 16); CHECK(hasCat(h, n, CAT_FLOCK), "Flock hotspot SSID");
  n = matchWifi(nullptr, "test_flck", h, 16); CHECK(hasCat(h, n, CAT_FLOCK), "CVE-2025-59409 dev SSID 'flck'");
  // Whole-word keywords (import_signatures WORD_ONLY): a home network's name that only contains one is not a camera.
  n = matchWifi(nullptr, "Raven-0042", h, 16); CHECK(hasCat(h, n, CAT_FLOCK), "'raven' as a word -> FLOCK");
  n = matchWifi(nullptr, "FS Ext Battery", h, 16); CHECK(hasCat(h, n, CAT_FLOCK), "'FS Ext Battery' -> FLOCK");
  n = matchWifi(nullptr, "RavensFan5G", h, 16); CHECK(!hasCat(h, n, CAT_FLOCK), "'RavensFan5G' is not FLOCK");
  n = matchWifi(nullptr, "Craven Home", h, 16); CHECK(!hasCat(h, n, CAT_FLOCK), "'Craven Home' is not FLOCK");
  n = matchWifi(nullptr, "PenguinHouse", h, 16); CHECK(!hasCat(h, n, CAT_FLOCK), "'PenguinHouse' is not FLOCK");
  n = matchWifi(nullptr, "offs exterior", h, 16); CHECK(!hasCat(h, n, CAT_FLOCK), "'offs exterior' is not FLOCK");
  // Consumer-product prefixes (Espressif smart plugs, Samsung, Huawei) are weak alone, still count with a keyword.
  uint8_t plug[6] = {0xa4, 0xcf, 0x12, 0x01, 0x02, 0x03};
  n = matchWifi(plug, "SmartPlug-1234", h, 16); int best = 0, total = 0;
  for (int i = 0; i < n; i++) if (h[i].cat == CAT_FLOCK) { total += h[i].weight; if (h[i].weight > best) best = h[i].weight; }
  CHECK(best > 0 && best < 70 && total < 100, "Espressif prefix alone is weak Flock evidence (no alert)");
  n = matchWifi(plug, "Flock-A1B2", h, 16); total = 0;
  for (int i = 0; i < n; i++) if (h[i].cat == CAT_FLOCK) total += h[i].weight;
  CHECK(total >= 100, "Espressif prefix + Flock SSID still adds up to an alert");
  uint8_t randaddr[6] = {0x82, 0x6b, 0xf2, 0x10, 0x20, 0x30};   // locally administered: a phone's private address
  n = matchWifi(randaddr, nullptr, h, 16); CHECK(!hasCat(h, n, CAT_FLOCK), "made-up address 82:6b:f2 is not FLOCK");
  n = matchWifi(nullptr, "AB3-12345", h, 16); CHECK(hasCat(h, n, CAT_BODYCAM), "Axon Body 3 pairing SSID");
  uint8_t fw[6] = {0x00, 0x03, 0x7f, 0x50, 0x00, 0x01};
  n = matchWifi(fw, nullptr, h, 16); bool strong = false;
  for (int i = 0; i < n; i++) if (h[i].cat == CAT_FLOCK && h[i].weight >= 90) strong = true;
  CHECK(strong, "Flock factory-default MAC exact match is high weight");
  uint8_t fw2[6] = {0x00, 0x03, 0x7f, 0x50, 0x00, 0x02};
  n = matchWifi(fw2, nullptr, h, 16); strong = false;
  for (int i = 0; i < n; i++) if (h[i].weight >= 90) strong = true;
  CHECK(!strong, "near-miss of factory MAC is not high weight");

  { // Ray-Ban Meta needs BOTH Luxottica 0x0D53 and fd5f
    BleAdv a; a.hasMfr = true; a.mfrId = 0x0D53;
    n = matchBle(a, h, 16); CHECK(!hasCat(h, n, CAT_GLASSES), "Meta glasses: mfr id alone does not match");
    uint16_t u[] = {0xfd5f}; a.uuid16 = u; a.n16 = 1;
    n = matchBle(a, h, 16); CHECK(hasCat(h, n, CAT_GLASSES), "Meta glasses: mfr id + fd5f matches");
  }
  { // Raven range, but standard services excluded
    BleAdv a; uint16_t u[] = {0x3101}; a.uuid16 = u; a.n16 = 1;
    n = matchBle(a, h, 16); CHECK(hasCat(h, n, CAT_FLOCK), "Raven GPS service 0x3101 in range");
    uint16_t s[] = {0x180a, 0x1809}; a.uuid16 = s; a.n16 = 2;
    n = matchBle(a, h, 16); CHECK(n == 0, "standard SIG services never vendor evidence");
  }
  { // AirTag separated: Apple 0x004C, type 0x12 at offset 2; bare Apple does not match
    uint8_t md[] = {0x4c, 0x00, 0x12, 0x19, 0x00};
    BleAdv a; a.mfrData = md; a.mfrLen = sizeof md; a.hasMfr = true; a.mfrId = 0x004c;
    n = matchBle(a, h, 16); CHECK(hasCat(h, n, CAT_TRACKER), "AirTag (Find My type 0x12)");
    uint8_t iphone[] = {0x4c, 0x00, 0x10, 0x05, 0x00};
    a.mfrData = iphone; a.mfrLen = sizeof iphone;
    n = matchBle(a, h, 16); CHECK(!hasCat(h, n, CAT_TRACKER), "ordinary Apple device is not a tracker");
  }
  { // Google FMDN unwanted-tracking frame
    uint8_t sd[] = {0x41, 0x00}; BleAdv a; a.svcDataUuid = 0xfeaa; a.svcData = sd; a.svcLen = 2;
    n = matchBle(a, h, 16); CHECK(hasCat(h, n, CAT_TRACKER), "Google FMDN 0x41 frame");
    uint8_t eddy[] = {0x10, 0x00}; a.svcData = eddy;
    n = matchBle(a, h, 16); CHECK(!hasCat(h, n, CAT_TRACKER), "Eddystone on 0xFEAA is not a tracker");
  }
  { BleAdv a; a.name = "HC-05"; n = matchBle(a, h, 16); CHECK(hasCat(h, n, CAT_SKIMMER), "HC-05 skimmer module");
    a.name = "HC-05 speaker"; n = matchBle(a, h, 16); CHECK(!hasCat(h, n, CAT_SKIMMER), "skimmer names are exact-match only"); }
  { const char* u128[] = {"e8ccbb38-9532-46a8-9fe5-1814df172e6f"}; BleAdv a; a.uuid128 = u128; a.n128 = 1;
    n = matchBle(a, h, 16); CHECK(hasCat(h, n, CAT_FLOCK), "Flock Penguin battery 128-bit service"); }
  { Follow f; bool alert = false; uint32_t t = 0;
    for (int i = 0; i < 40; i++, t += 60000) alert = followUpdate(f, t);
    CHECK(alert, "tracker seen every minute for 40 min -> follow alert");
    Follow g; alert = false; t = 0;
    for (int i = 0; i < 40; i++, t += 400000) alert = followUpdate(g, t);
    CHECK(!alert, "gaps > 5 min reset the follow gate"); }
  { Follow f; bool alert = false; uint32_t t = 0;      // with GPS (firmware 0.6.0): it must also move with us
    for (int i = 0; i < 40; i++, t += 60000) alert = followUpdate(f, t, true, 4130000, -7292000);
    CHECK(!alert, "tracker that stays in one place with a GPS fix -> no alert (a neighbour's tag)");
    alert = followUpdate(f, t, true, 4130400, -7292000);
    CHECK(alert && f.movedM > 400, "... until it has come 300 m with us (here ~445 m)");
    alert = followUpdate(f, t + 60000, true, 4130000, -7292000);
    CHECK(alert, "having moved stays true when we return to the start");
    Follow g; alert = false; t = 0;
    for (int i = 0; i < 40; i++, t += 60000) alert = followUpdate(g, t, i > 0, 4130000, -7292000);
    CHECK(alert, "no fix at the first sighting -> the time rule alone decides");
    Follow h; alert = false; t = 0;
    for (int i = 0; i < 40; i++, t += 60000) alert = followUpdate(h, t, i < 20, 4130000, -7292000);
    CHECK(alert, "fix lost later -> the time rule alone decides");
    uint16_t d = followDistM(4130000, -7292000, 4130000, -7291600);
    CHECK(d > 325 && d < 345, "400e-5 degrees of longitude at 41.3 N is about 334 m");
    CHECK(FOLLOW_MIN_MOVE_M == 300, "movement threshold comes from the generated rules"); }
  printf("%s (%d failures)\n", fails ? "FAILED" : "ALL PASSED", fails);
  return fails ? 1 : 0;
}
