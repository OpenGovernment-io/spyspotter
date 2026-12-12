// Host test for firmware/lib/common/settings.h.
// g++ -std=c++17 -I firmware/lib/common -I <ArduinoJson>/src tools/test_settings.cpp -o /tmp/ts && /tmp/ts
#include <cstdio>
#include <string>
#include "settings.h"
static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

static const char* applyStr(cfg::Settings& s, const char* json) {
  JsonDocument d; deserializeJson(d, json); return cfg::apply(s, d.as<JsonObjectConst>());
}
int main() {
  cfg::Settings s; cfg::defaults(s);
  CHECK(!cfg::configured(s));
  CHECK((s.logMask & cfg::catBit("HACKING_GEAR")) == 0 && (s.logMask & cfg::catBit("FLEET")) == 0);
  CHECK(s.logMask & cfg::catBit("FLOCK")); CHECK(s.alertMask & cfg::catBit("CELL_SITE_SIMULATOR"));
  CHECK(cfg::NUM_CATS == 26);
  // DEVICE (firmware 0.11.0): every other device is logged, but never alerts by default
  CHECK(cfg::CATS[25] && !strcmp(cfg::CATS[25], "DEVICE"));
  CHECK(s.logMask & cfg::catBit("DEVICE")); CHECK(!(s.alertMask & cfg::catBit("DEVICE")));
  CHECK(s.alertMask == (s.logMask & ~cfg::catBit("DEVICE")));
  { cfg::Settings o; cfg::defaults(o); o.logMask = cfg::catBit("FLOCK"); o.alertMask = cfg::catBit("FLOCK");
    cfg::migrateMasks(o, 4); CHECK(o.logMask == (cfg::catBit("FLOCK") | cfg::catBit("DEVICE"))); CHECK(o.alertMask == cfg::catBit("FLOCK"));
    o.logMask = cfg::catBit("FLOCK"); cfg::migrateMasks(o, 5); CHECK(o.logMask == cfg::catBit("FLOCK")); }   // a v5 choice stays
  // contributing from the device (BLOB_VERSION 6): v4 / v5 blobs end before the account
  CHECK(cfg::V4_SIZE > cfg::V3_SIZE && cfg::V4_SIZE < sizeof(cfg::Settings) && cfg::V4_SIZE == offsetof(cfg::Settings, contribSeed));
  { cfg::Settings d; cfg::defaults(d); CHECK(!d.contribSeed[0] && d.contribListed == 1);
    const char* seed = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=";
    CHECK(applyStr(d, R"({"contrib_seed":"tooshort"})") != nullptr && !d.contribSeed[0]);
    CHECK(applyStr(d, R"({"contrib_seed":"AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=","contrib_name":"Elm St watch","contrib_listed":false})") == nullptr);
    CHECK(!strcmp(d.contribSeed, seed) && !strcmp(d.contribName, "Elm St watch") && d.contribListed == 0);
    for (const char* bad : {R"({"contrib_name":"ab"})", R"({"contrib_name":"-abc"})", R"({"contrib_name":"abc."})", R"({"contrib_name":"a\"b c"})",
                            R"({"contrib_name":"this name is far too long to fit"})", R"({"contrib_listed":1})"})
      CHECK(applyStr(d, bad) != nullptr);
    CHECK(!strcmp(d.contribName, "Elm St watch"));
    CHECK(applyStr(d, R"({"contrib_name":""})") == nullptr && !d.contribName[0]);            // anon
    JsonDocument o; cfg::toJson(d, o.to<JsonObject>(), true); std::string j; serializeJson(o, j);
    CHECK(j.find(seed) == std::string::npos && o["contrib_set"] == true && o["contrib_listed"] == false);   // the key never goes out over USB
    JsonDocument l; cfg::toLinkJson(d, l.to<JsonObject>());
    cfg::Settings b; cfg::defaults(b); cfg::fromLinkJson(b, l.as<JsonObjectConst>());
    CHECK(!strcmp(b.contribSeed, seed) && b.contribListed == 0);                                 // ... but reaches the bridge
    // not together with a sealed log, whichever is asked for second
    CHECK(applyStr(d, R"({"seal_log":true,"recipient_pk":"q83vEjRWeJq83vEjRWeJq83vEjRWeJq83vEjRWeJq80="})") != nullptr && !d.sealLog);
    CHECK(applyStr(d, R"({"contrib_seed":""})") == nullptr && !d.contribSeed[0]);              // "" = stop contributing
    CHECK(applyStr(d, R"({"seal_log":true,"recipient_pk":"q83vEjRWeJq83vEjRWeJq83vEjRWeJq83vEjRWeJq80="})") == nullptr);
    CHECK(applyStr(d, R"({"contrib_seed":"AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="})") != nullptr && !d.contribSeed[0]);
    JsonDocument m; cfg::toJson(d, m.to<JsonObject>(), false); CHECK(m["contrib_set"] == false && !m["contrib_name"].isNull() && m["upload_url"].isNull()); }   // no bridge: the opt-in still shows (setup), the upload settings don't
  // pinpoint samples (BLOB_VERSION 7, firmware 0.13.0): the one new field, at the end
  CHECK(cfg::V6_SIZE == offsetof(cfg::Settings, samples) && cfg::V6_SIZE > cfg::V4_SIZE && cfg::V6_SIZE < sizeof(cfg::Settings));
  { cfg::Settings d; cfg::defaults(d); CHECK(d.samples == 1);                                  // host build = an SD tier
    CHECK(applyStr(d, R"({"samples":false})") == nullptr && !d.samples);
    CHECK(applyStr(d, R"({"samples":1})") != nullptr && !d.samples);                          // a bool, not a number
    JsonDocument o; cfg::toJson(d, o.to<JsonObject>(), false); CHECK(o["samples"] == false);
    JsonDocument l; cfg::toLinkJson(d, l.to<JsonObject>()); CHECK(l["samples"].isNull()); }   // scanner only
  // Bluetooth phone link (BLOB_VERSION 8, firmware 0.14.0): two fields at the end, off with no PIN by default
  CHECK(cfg::V7_SIZE == offsetof(cfg::Settings, bluetooth) && cfg::V7_SIZE > cfg::V6_SIZE && cfg::V7_SIZE < sizeof(cfg::Settings));
  { cfg::Settings d; cfg::defaults(d); CHECK(!d.bluetooth && d.blePin == 0);
    CHECK(applyStr(d, R"({"bluetooth":true,"ble_pin":123456})") == nullptr && d.bluetooth && d.blePin == 123456);
    for (const char* bad : {R"({"ble_pin":99999})", R"({"ble_pin":1000000})", R"({"ble_pin":-5})", R"({"ble_pin":"123456"})", R"({"bluetooth":1})"})
      CHECK(applyStr(d, bad) != nullptr && d.blePin == 123456 && d.bluetooth);
    CHECK(applyStr(d, R"({"ble_pin":0})") == nullptr && d.blePin == 0);                         // 0 = the scanner picks a new one
    JsonDocument o; cfg::toJson(d, o.to<JsonObject>(), false); CHECK(o["bluetooth"] == true && o["ble_pin"] == 0);
    JsonDocument l; cfg::toLinkJson(d, l.to<JsonObject>()); CHECK(l["bluetooth"].isNull() && l["ble_pin"].isNull()); }

  CHECK(applyStr(s, R"({"name":"det-01","volume":3,"brightness":80})") == nullptr);
  CHECK(cfg::configured(s) && !strcmp(s.name, "det-01") && s.volume == 3 && s.brightness == 80);
  CHECK(applyStr(s, R"({"name":"bad name!"})") != nullptr); CHECK(!strcmp(s.name, "det-01"));   // unchanged on error
  CHECK(applyStr(s, R"({"volume":11})") != nullptr); CHECK(s.volume == 3);
  CHECK(applyStr(s, R"({"name":"x","volume":99})") != nullptr); CHECK(!strcmp(s.name, "det-01")); // atomic
  CHECK(applyStr(s, R"({"alert":["FLOCK","TRACKER"]})") == nullptr);
  CHECK(s.alertMask == (cfg::catBit("FLOCK") | cfg::catBit("TRACKER")));
  CHECK(applyStr(s, R"({"log":["NOPE"]})") != nullptr);
  CHECK(applyStr(s, R"({"rayhunter_ssid":"orbic","rayhunter_pass":"short"})") != nullptr);
  CHECK(applyStr(s, R"({"rayhunter_ssid":"orbic","rayhunter_pass":"longenough1"})") == nullptr);
  CHECK(applyStr(s, R"({"upload_networks":[{"ssid":"home","pass":"homepass123"},{"ssid":"phone","pass":"phonepass1"}]})") == nullptr);
  CHECK(applyStr(s, R"({"upload_networks":[{"ssid":"phone"},{"ssid":"cafe","pass":""}]})") == nullptr);   // keep phone pass
  CHECK(!strcmp(s.upload[0].ssid, "phone") && !strcmp(s.upload[0].pass, "phonepass1"));
  CHECK(!strcmp(s.upload[1].ssid, "cafe") && s.upload[1].pass[0] == 0 && s.upload[2].ssid[0] == 0);
  CHECK(applyStr(s, R"({"upload_networks":[{"ssid":"a"},{"ssid":"b"},{"ssid":"c"},{"ssid":"d"}]})") != nullptr);   // max 3
  CHECK(applyStr(s, R"({"upload_networks":[{"ssid":"cafe"},{"ssid":"cafe","pass":"cafepass12"}]})") != nullptr);  // duplicate
  CHECK(applyStr(s, R"({"upload_networks":[{"ssid":"x","pass":"short"}]})") != nullptr);
  CHECK(!strcmp(s.upload[0].ssid, "phone") && !strcmp(s.upload[1].ssid, "cafe"));   // unchanged after errors
  CHECK(applyStr(s, R"({"recipient_pk":"abc"})") != nullptr);
  CHECK(applyStr(s, R"({"recipient_pk":"q83vEjRWeJq83vEjRWeJq83vEjRWeJq83vEjRWeJq80="})") == nullptr);
  CHECK(applyStr(s, R"({"upload_url":"ftp://x"})") != nullptr);

  // silent / lights / screen / GPS baud (BLOB_VERSION 2)
  { cfg::Settings d; cfg::defaults(d); CHECK(!d.silent && d.leds && d.screen && d.gpsBaud == 0); }
  CHECK(applyStr(s, R"({"silent":true,"leds":false,"screen":false,"gps_baud":9600})") == nullptr);
  CHECK(s.silent == 1 && s.leds == 0 && s.screen == 0 && s.gpsBaud == 9600);
  CHECK(applyStr(s, R"({"silent":1})") != nullptr); CHECK(s.silent == 1);       // must be a real boolean
  CHECK(applyStr(s, R"({"gps_baud":12345})") != nullptr); CHECK(s.gpsBaud == 9600);
  CHECK(applyStr(s, R"({"gps_baud":0,"leds":true})") == nullptr); CHECK(s.gpsBaud == 0 && s.leds == 1);
  CHECK(cfg::V1_SIZE < sizeof(cfg::Settings) && cfg::V1_SIZE == offsetof(cfg::Settings, silent));

  // ignore list / vibration / known sites (BLOB_VERSION 3)
  CHECK(cfg::V2_SIZE > cfg::V1_SIZE && cfg::V2_SIZE < sizeof(cfg::Settings) && cfg::V2_SIZE == offsetof(cfg::Settings, ignoreN));
  { cfg::Settings d; cfg::defaults(d); CHECK(d.ignoreN == 0 && !d.vibrate && d.sites && d.siteRadius == 150); }
  uint8_t m1[6] = {0xb4, 0x1e, 0x52, 0xaa, 0xbb, 0xcc}, m2[6] = {0, 0x11, 0x22, 0x33, 0x44, 0x55}, got[6];
  CHECK(cfg::parseMac("B4:1E:52:aa:bb:cc", got) && !memcmp(got, m1, 6));
  CHECK(cfg::parseMac("00-11-22-33-44-55", got) && !memcmp(got, m2, 6));
  CHECK(!cfg::parseMac("b4:1e:52:aa:bb", got) && !cfg::parseMac("b4:1e:52:aa:bb:cc:dd", got) &&
        !cfg::parseMac("b4:1e:52:aa:bb:zz", got) && !cfg::parseMac("", got) && !cfg::parseMac(nullptr, got));
  char mt[18]; cfg::macText(m1, mt); CHECK(!strcmp(mt, "b4:1e:52:aa:bb:cc"));
  CHECK(applyStr(s, R"({"ignore":["B4:1E:52:AA:BB:CC","00:11:22:33:44:55","b4:1e:52:aa:bb:cc"],"vibrate":true,"sites":false,"site_radius":300})") == nullptr);
  CHECK(s.ignoreN == 2 && cfg::ignored(s, m1) && cfg::ignored(s, m2));      // the duplicate is dropped
  CHECK(s.vibrate == 1 && s.sites == 0 && s.siteRadius == 300);
  uint8_t other[6] = {1, 2, 3, 4, 5, 6}; CHECK(!cfg::ignored(s, other));
  CHECK(applyStr(s, R"({"ignore":["nope"]})") != nullptr); CHECK(s.ignoreN == 2);              // unchanged on error
  CHECK(applyStr(s, R"({"ignore":"b4:1e:52:aa:bb:cc"})") != nullptr);
  CHECK(applyStr(s, R"({"site_radius":20})") != nullptr); CHECK(applyStr(s, R"({"site_radius":5000})") != nullptr);
  CHECK(applyStr(s, R"({"vibrate":1})") != nullptr); CHECK(s.siteRadius == 300 && s.vibrate == 1);
  { std::string big = "{\"ignore\":[";
    for (int i = 0; i < 17; i++) { char b[32]; snprintf(b, sizeof b, "%s\"00:00:00:00:00:%02x\"", i ? "," : "", i); big += b; }
    big += "]}"; CHECK(applyStr(s, big.c_str()) != nullptr); CHECK(s.ignoreN == 2); }           // at most 16
  CHECK(applyStr(s, R"({"ignore":["00:11:22:33:44:55"]})") == nullptr); CHECK(s.ignoreN == 1 && !cfg::ignored(s, m1));

  // sealed log (BLOB_VERSION 4): only together with a public key
  CHECK(cfg::V3_SIZE > cfg::V2_SIZE && cfg::V3_SIZE < sizeof(cfg::Settings) && cfg::V3_SIZE == offsetof(cfg::Settings, sealLog));
  { cfg::Settings d; cfg::defaults(d); CHECK(!d.sealLog);
    CHECK(applyStr(d, R"({"seal_log":true})") != nullptr && !d.sealLog);                       // no key yet
    CHECK(applyStr(d, R"({"seal_log":true,"recipient_pk":"q83vEjRWeJq83vEjRWeJq83vEjRWeJq83vEjRWeJq80="})") == nullptr && d.sealLog);
    CHECK(applyStr(d, R"({"recipient_pk":""})") != nullptr && d.recipientPk[0]);                // can't pull the key from under it
    CHECK(applyStr(d, R"({"seal_log":false,"recipient_pk":""})") == nullptr && !d.sealLog && !d.recipientPk[0]);
    JsonDocument o; cfg::toJson(d, o.to<JsonObject>(), false);
    CHECK(o["seal_log"] == false && o["recipient_pk"].is<const char*>()); }                     // Mini/Logger see the key too

  // USB view never contains secrets
  JsonDocument out; cfg::toJson(s, out.to<JsonObject>(), true);
  std::string j; serializeJson(out, j);
  CHECK(j.find("longenough1") == std::string::npos && j.find("phonepass1") == std::string::npos);
  CHECK(out["rayhunter_pass_set"] == true && out["upload_networks"][0]["pass_set"] == true);
  // link round trip carries everything to the bridge
  JsonDocument l; cfg::toLinkJson(s, l.to<JsonObject>());
  cfg::Settings b; cfg::defaults(b); cfg::fromLinkJson(b, l.as<JsonObjectConst>());
  CHECK(!strcmp(b.rhPass, "longenough1") && !strcmp(b.upload[0].pass, "phonepass1") && b.volume == 3 && !strcmp(b.name, "det-01"));
  CHECK(b.silent == 1 && b.leds == 1);        // the bridge plays sound / drives Sweep's lights
  CHECK(out["silent"] == true && out["screen"] == false && out["gps_baud"] == 0);
  CHECK(out["vibrate"] == true && out["sites"] == false && out["site_radius"] == 300);
  CHECK(out["ignore"].size() == 1 && !strcmp(out["ignore"][0] | "", "00:11:22:33:44:55"));
  std::string lj; serializeJson(l, lj); CHECK(lj.size() < 700);   // fits proto::MAX_LINE with "CFG,"
  printf(fails ? "%d FAILED\n" : "ALL PASSED\n", fails);
  return fails != 0;
}
