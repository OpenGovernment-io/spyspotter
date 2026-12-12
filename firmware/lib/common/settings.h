#pragma once
// User settings, stored in the board's flash (NVS) so one firmware file per tier works for everyone.
// Set them from the setup page (tools/setup), `spy setup`, or a config.json on the SD card.
// docs/SETUP.md documents every key. Host-testable: no Arduino types outside the ARDUINO block.
#include <ArduinoJson.h>
#include <string.h>
#include <stdint.h>
#include <stddef.h>

namespace cfg {

// Every SSDF category (docs/DATA_FORMAT.md), in a fixed order: bit i of a mask = CATS[i].
static const char* const CATS[] = {
  "FLOCK", "ALPR", "ACOUSTIC", "BODYCAM", "POLICE_GEAR", "RADIO", "CAMERA", "CRIME_CENTER", "ROADSIDE", "FLEET",
  "GLASSES", "TRACKER", "DRONE", "SKIMMER", "HACKING_GEAR", "OTHER",
  "DEAUTH", "CELL_SITE_SIMULATOR", "IR_ILLUMINATOR", "RF_STRONG", "SUBGHZ_TX", "ULTRASONIC_BEACON",
  "ROGUE_AP", "BLE_FLOOD", "NEW_DEVICE",   // SSDF 1.2 (firmware 0.7.0)
  "DEVICE"};   // SSDF 1.5 (firmware 0.11.0). Always add at the END: saved masks are bit positions
constexpr int NUM_CATS = sizeof(CATS) / sizeof(CATS[0]);
constexpr uint32_t ALL = (1UL << NUM_CATS) - 1;

inline int catIndex(const char* c) {
  if (!c) return -1;
  for (int i = 0; i < NUM_CATS; i++) if (!strcmp(CATS[i], c)) return i;
  return -1;
}
inline uint32_t catBit(const char* c) { int i = catIndex(c); return i < 0 ? 0 : (1UL << i); }
// HACKING_GEAR (Flipper etc.) and FLEET (vehicle telematics) are noisy and mostly not surveillance: off.
inline uint32_t defaultLog() { return ALL & ~catBit("HACKING_GEAR") & ~catBit("FLEET"); }
// DEVICE (every other device the radios hear, lib/common/devlog.h) is logged but never beeps by default:
// only the identified categories alert.
inline uint32_t defaultAlert() { return defaultLog() & ~catBit("DEVICE"); }


constexpr int MAX_NETS = 3;
constexpr int MAX_IGNORE = 16;   // "that one is mine": devices that never log or alert
struct Net { char ssid[33]; char pass[65]; };

struct Settings {
  char name[25];            // device.id in every record. "" = not set up yet
  uint8_t volume;           // 0-10; 0 = silent (buzzer tiers: 0 off, else on)
  uint8_t brightness;       // LED brightness 0-255
  uint32_t logMask;         // categories written to the log
  uint32_t alertMask;       // categories that beep/flash (subset of logMask in practice)
  // Pro / Sweep only (sent on to the bridge)
  char rhSsid[33]; char rhPass[65];
  Net upload[MAX_NETS];     // known Wi-Fi the bridge joins on its own (2.4 GHz) to upload
  char uploadUrl[97]; char uploadUser[33]; char uploadPass[65];
  char recipientPk[45];     // base64 X25519 public key from `spy keygen`
  // Added in BLOB_VERSION 2 (keep new fields at the END: load() migrates older, shorter blobs)
  uint8_t silent;           // 1 = no sound at all; lights and screen still show (keeps 'volume' for later)
  uint8_t leds;             // 0 = lights off (no alert colors either)
  uint8_t screen;           // 0 = OLED off (Logger, Pro, Sweep)
  uint32_t gpsBaud;         // GPS module baud; 0 = the firmware default (GPS_BAUD in pins.h)
  // Added in BLOB_VERSION 3 (firmware 0.6.0)
  uint8_t ignoreN;          // entries used in ignore[]
  uint8_t ignore[MAX_IGNORE][6];   // MACs to skip. Only works for devices with a fixed address (not AirTags)
  uint8_t vibrate;          // 1 = pulse the buzzer pin (Mini/Logger) or the bridge's motor pin (Pro) for a motor
  uint8_t sites;            // 1 = alert near known cameras from sites.bin on the SD card (GPS tiers)
  uint16_t siteRadius;      // meters, 50-1000
  // Added in BLOB_VERSION 4 (firmware 0.7.0)
  uint8_t sealLog;          // 1 = the log file is encrypted to recipientPk; the device can't read it back
  // Added in BLOB_VERSION 6 (firmware 0.12.0): contributing from the device (docs/CONTRIBUTE.md, lib/common/upload.h)
  char contribSeed[45];     // base64 Ed25519 seed = the anonymous contributor account. "" = not contributing
  char contribName[25];     // leaderboard name, "" = anon
  uint8_t contribListed;    // 1 = show on the leaderboard
  // Added in BLOB_VERSION 7 (firmware 0.13.0)
  uint8_t samples;          // 1 = extra position samples of fixed cameras while moving (lib/common/sample.h)
  // Added in BLOB_VERSION 8 (firmware 0.14.0): the Bluetooth phone link (iPhone; lib/common/linkq.h)
  uint8_t bluetooth;        // 1 = a paired phone can use the device over Bluetooth LE, as over USB
  uint32_t blePin;          // six-digit pairing PIN; 0 = none yet (the scanner picks one when the link goes on)
};
constexpr size_t V1_SIZE = offsetof(Settings, silent);   // the part every saved blob has
constexpr size_t V2_SIZE = offsetof(Settings, ignoreN);  // ... and every v2 blob
constexpr size_t V3_SIZE = offsetof(Settings, sealLog);  // ... and every v3 blob
// BLOB_VERSION 5 (firmware 0.11.0) adds no field, only the DEVICE category bit: a v4 blob is whole.
// Its log mask predates the category, so it gets DEVICE logging the way a new device does; its alert mask
// is left alone (no beep).
constexpr size_t V4_SIZE = offsetof(Settings, contribSeed);   // ... and every v4 and v5 blob
constexpr size_t V6_SIZE = offsetof(Settings, samples);       // ... and every v6 blob
constexpr size_t V7_SIZE = offsetof(Settings, bluetooth);     // ... and every v7 blob
// Samples cost log space, so they start off on the flash-log tiers (Mini, Dongle; SAMPLES_DEFAULT in tier.h):
// a few camera passes would push real alerts out of the ring. Host tests get 1.
#ifndef SAMPLES_DEFAULT
  #define SAMPLES_DEFAULT 1
#endif
inline void migrateMasks(Settings& s, uint8_t fromVersion) { if (fromVersion < 5) s.logMask |= catBit("DEVICE"); }

// "aa:bb:cc:dd:ee:ff" (or with '-', any case) -> 6 bytes. False if it is not a MAC.
inline bool parseMac(const char* x, uint8_t out[6]) {
  if (!x) return false;
  for (int i = 0; i < 6; i++) {
    int v = 0;
    for (int k = 0; k < 2; k++) {
      char c = *x++;
      int d = (c >= '0' && c <= '9') ? c - '0' : (c >= 'a' && c <= 'f') ? c - 'a' + 10 : (c >= 'A' && c <= 'F') ? c - 'A' + 10 : -1;
      if (d < 0) return false;
      v = v * 16 + d;
    }
    out[i] = (uint8_t)v;
    if (i < 5) { if (*x != ':' && *x != '-') return false; x++; }
  }
  return *x == 0;
}
inline void macText(const uint8_t m[6], char out[18]) {
  static const char H[] = "0123456789abcdef";
  for (int i = 0; i < 6; i++) { out[i * 3] = H[m[i] >> 4]; out[i * 3 + 1] = H[m[i] & 15]; out[i * 3 + 2] = i < 5 ? ':' : 0; }
}
inline bool ignored(const Settings& s, const uint8_t mac[6]) {
  for (int i = 0; i < s.ignoreN && i < MAX_IGNORE; i++) if (!memcmp(s.ignore[i], mac, 6)) return true;
  return false;
}

// GPS bauds a user may pick (BE-180 listings disagree: 9600 vs 38400).
static const uint32_t GPS_BAUDS[] = {4800, 9600, 19200, 38400, 57600, 115200};

inline void defaults(Settings& s) {
  memset(&s, 0, sizeof s);
  s.volume = 6; s.brightness = 40; s.leds = 1; s.screen = 1; s.sites = 1; s.siteRadius = 150; s.samples = SAMPLES_DEFAULT;
  s.logMask = defaultLog(); s.alertMask = defaultAlert(); s.contribListed = 1;
  strcpy(s.uploadUrl, "https://opengovernment.io/surveillance/dav/device/");
  strcpy(s.uploadUser, "device");
}

inline bool configured(const Settings& s) { return s.name[0] != 0; }

// ---------------------------------------------------------------- JSON
// Secrets are never echoed: they come back as "<key>_set": true/false.
inline void maskToJson(uint32_t m, JsonArray a) { for (int i = 0; i < NUM_CATS; i++) if (m & (1UL << i)) a.add(CATS[i]); }

inline void toJson(const Settings& s, JsonObject o, bool bridgePart) {
  o["name"] = s.name; o["volume"] = s.volume; o["brightness"] = s.brightness;
  maskToJson(s.logMask, o["log"].to<JsonArray>());
  maskToJson(s.alertMask, o["alert"].to<JsonArray>());
  o["silent"] = s.silent != 0; o["leds"] = s.leds != 0; o["screen"] = s.screen != 0; o["gps_baud"] = s.gpsBaud;
  o["vibrate"] = s.vibrate != 0; o["sites"] = s.sites != 0; o["site_radius"] = s.siteRadius;
  o["samples"] = s.samples != 0;
  // Bluetooth link: the PIN is shown so the setup page can tell the owner what to type on the phone. Whoever
  // reads it already holds the device on USB, or is on a link that this PIN let in.
  o["bluetooth"] = s.bluetooth != 0; o["ble_pin"] = s.blePin;
  o["seal_log"] = s.sealLog != 0; o["recipient_pk"] = s.recipientPk;   // a public key: every tier can seal its log
  JsonArray ig = o["ignore"].to<JsonArray>();
  for (int i = 0; i < s.ignoreN && i < MAX_IGNORE; i++) { char m[18]; macText(s.ignore[i], m); ig.add(m); }
  // The contributor account (every tier: sharing is chosen at setup; a Dongle's phone sends for it, a Pro's bridge
  // sends by itself). Its key is a secret like a password: only "is one set" goes out (the scanner adds
  // contrib_id, the account's public fingerprint).
  o["contrib_set"] = s.contribSeed[0] != 0; o["contrib_name"] = s.contribName; o["contrib_listed"] = s.contribListed != 0;
  if (!bridgePart) return;
  o["rayhunter_ssid"] = s.rhSsid; o["rayhunter_pass_set"] = s.rhPass[0] != 0;
  JsonArray u = o["upload_networks"].to<JsonArray>();
  for (int i = 0; i < MAX_NETS; i++) if (s.upload[i].ssid[0]) {
    JsonObject n = u.add<JsonObject>(); n["ssid"] = s.upload[i].ssid; n["pass_set"] = s.upload[i].pass[0] != 0; }
  o["upload_url"] = s.uploadUrl; o["upload_user"] = s.uploadUser; o["upload_pass_set"] = s.uploadPass[0] != 0;
}

// Full settings for the internal scanner->bridge link, secrets included (never sent over USB).
inline void toLinkJson(const Settings& s, JsonObject o) {
  o["volume"] = s.volume; o["brightness"] = s.brightness; o["name"] = s.name;
  o["silent"] = s.silent; o["leds"] = s.leds;
  o["rh_ssid"] = s.rhSsid; o["rh_pass"] = s.rhPass;
  JsonArray u = o["up"].to<JsonArray>();
  for (int i = 0; i < MAX_NETS; i++) if (s.upload[i].ssid[0]) { JsonArray n = u.add<JsonArray>(); n.add(s.upload[i].ssid); n.add(s.upload[i].pass); }
  o["url"] = s.uploadUrl; o["user"] = s.uploadUser; o["upass"] = s.uploadPass; o["pk"] = s.recipientPk;
  o["cseed"] = s.contribSeed; o["cname"] = s.contribName; o["clisted"] = s.contribListed;
}

inline void fromLinkJson(Settings& s, JsonObjectConst o) {
  auto cp = [](char* dst, size_t n, JsonVariantConst v) { if (v.is<const char*>()) { strncpy(dst, v.as<const char*>(), n - 1); dst[n - 1] = 0; } };
  if (o["volume"].is<int>()) s.volume = o["volume"];
  if (o["brightness"].is<int>()) s.brightness = o["brightness"];
  if (o["silent"].is<int>()) s.silent = o["silent"].as<int>() != 0;
  if (o["leds"].is<int>()) s.leds = o["leds"].as<int>() != 0;
  cp(s.name, sizeof s.name, o["name"]);
  cp(s.rhSsid, sizeof s.rhSsid, o["rh_ssid"]); cp(s.rhPass, sizeof s.rhPass, o["rh_pass"]);
  if (o["up"].is<JsonArrayConst>()) {
    memset(s.upload, 0, sizeof s.upload); int i = 0;
    for (JsonArrayConst n : o["up"].as<JsonArrayConst>()) { if (i >= MAX_NETS) break;
      cp(s.upload[i].ssid, sizeof s.upload[i].ssid, n[0]); cp(s.upload[i].pass, sizeof s.upload[i].pass, n[1]); i++; }
  }
  cp(s.uploadUrl, sizeof s.uploadUrl, o["url"]); cp(s.uploadUser, sizeof s.uploadUser, o["user"]);
  cp(s.uploadPass, sizeof s.uploadPass, o["upass"]); cp(s.recipientPk, sizeof s.recipientPk, o["pk"]);
  cp(s.contribSeed, sizeof s.contribSeed, o["cseed"]); cp(s.contribName, sizeof s.contribName, o["cname"]);
  if (o["clisted"].is<int>()) s.contribListed = o["clisted"].as<int>() != 0;
}

// Apply a partial update from the user. Only keys present are changed. Returns nullptr on success or an
// error message (and leaves 's' unchanged). A secret given as "" clears it; omit the key to keep it.
inline const char* apply(Settings& s, JsonObjectConst in) {
  Settings t = s;
  static char err[96];
  auto str = [&](const char* key, char* dst, size_t n, bool (*ok)(const char*)) -> bool {
    JsonVariantConst v = in[key];
    if (v.isNull()) return true;
    if (!v.is<const char*>()) { snprintf(err, sizeof err, "%s must be text", key); return false; }
    const char* x = v.as<const char*>();
    if (strlen(x) >= n) { snprintf(err, sizeof err, "%s is too long (max %u characters)", key, (unsigned)(n - 1)); return false; }
    if (ok && !ok(x)) { snprintf(err, sizeof err, "%s is not valid", key); return false; }
    strcpy(dst, x); return true;
  };
  auto nameOk = [](const char* x) -> bool {   // letters, digits, - and _ : it ends up in file names
    if (!*x) return false;
    for (; *x; x++) if (!((*x >= 'a' && *x <= 'z') || (*x >= 'A' && *x <= 'Z') || (*x >= '0' && *x <= '9') || *x == '-' || *x == '_')) return false;
    return true; };
  auto passOk = [](const char* x) -> bool { size_t n = strlen(x); return n == 0 || (n >= 8 && n <= 64); };
  auto urlOk = [](const char* x) -> bool { return !*x || !strncmp(x, "https://", 8) || !strncmp(x, "http://", 7); };
  auto pkOk = [](const char* x) -> bool {
    size_t n = strlen(x); if (n == 0) return true; if (n != 44 || x[43] != '=') return false;
    for (size_t i = 0; i < 43; i++) { char c = x[i];
      if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '+' || c == '/')) return false; }
    return true; };
  // Leaderboard name, as tools/contrib.py NAME_RE: 3-24 of letters, digits, space _ . - ; a letter or digit at
  // each end. "" = anon. (No quotes or backslashes can get in: upload.h writes it into JSON as it is.)
  auto boardNameOk = [](const char* x) -> bool {
    size_t n = strlen(x); if (n == 0) return true; if (n < 3) return false;
    auto alnum = [](char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9'); };
    if (!alnum(x[0]) || !alnum(x[n - 1])) return false;
    for (size_t i = 0; i < n; i++) if (!alnum(x[i]) && x[i] != ' ' && x[i] != '_' && x[i] != '.' && x[i] != '-') return false;
    return true; };

  if (!str("name", t.name, sizeof t.name, nameOk)) return err;
  for (const char* k : {"volume", "brightness"}) {
    JsonVariantConst v = in[k]; if (v.isNull()) continue;
    if (!v.is<int>()) { snprintf(err, sizeof err, "%s must be a number", k); return err; }
    int x = v.as<int>(), hi = !strcmp(k, "volume") ? 10 : 255;
    if (x < 0 || x > hi) { snprintf(err, sizeof err, "%s must be 0-%d", k, hi); return err; }
    if (!strcmp(k, "volume")) t.volume = x; else t.brightness = x;
  }
  for (const char* k : {"silent", "leds", "screen", "vibrate", "sites", "seal_log", "contrib_listed", "samples", "bluetooth"}) {
    JsonVariantConst v = in[k]; if (v.isNull()) continue;
    if (!v.is<bool>()) { snprintf(err, sizeof err, "%s must be true or false", k); return err; }
    uint8_t x = v.as<bool>() ? 1 : 0;
    if (!strcmp(k, "silent")) t.silent = x; else if (!strcmp(k, "leds")) t.leds = x;
    else if (!strcmp(k, "screen")) t.screen = x; else if (!strcmp(k, "vibrate")) t.vibrate = x;
    else if (!strcmp(k, "sites")) t.sites = x; else if (!strcmp(k, "seal_log")) t.sealLog = x;
    else if (!strcmp(k, "samples")) t.samples = x; else if (!strcmp(k, "bluetooth")) t.bluetooth = x;
    else t.contribListed = x;
  }
  if (!in["ble_pin"].isNull()) {                // 0 = pick a new one (the scanner does, and forgets paired phones)
    JsonVariantConst v = in["ble_pin"];
    if (!v.is<uint32_t>() || (v.as<uint32_t>() != 0 && (v.as<uint32_t>() < 100000 || v.as<uint32_t>() > 999999)))
      return "ble_pin must be six digits (100000-999999), or 0 for a new one";
    t.blePin = v.as<uint32_t>();
  }
  if (!in["site_radius"].isNull()) {
    JsonVariantConst v = in["site_radius"];
    if (!v.is<int>() || v.as<int>() < 50 || v.as<int>() > 1000) return "site_radius must be 50-1000 (meters)";
    t.siteRadius = (uint16_t)v.as<int>();
  }
  if (!in["ignore"].isNull()) {                 // the whole list, like upload_networks
    if (!in["ignore"].is<JsonArrayConst>()) return "ignore must be a list of MAC addresses";
    JsonArrayConst a = in["ignore"].as<JsonArrayConst>();
    if (a.size() > MAX_IGNORE) return "at most 16 ignored devices";
    memset(t.ignore, 0, sizeof t.ignore); t.ignoreN = 0;
    for (JsonVariantConst m : a) {
      uint8_t mac[6];
      if (!parseMac(m.as<const char*>(), mac)) return "ignore entries must look like aa:bb:cc:dd:ee:ff";
      bool dup = false;
      for (int i = 0; i < t.ignoreN; i++) if (!memcmp(t.ignore[i], mac, 6)) dup = true;
      if (!dup) memcpy(t.ignore[t.ignoreN++], mac, 6);
    }
  }
  if (!in["gps_baud"].isNull()) {
    JsonVariantConst v = in["gps_baud"];
    bool ok = v.is<long>() && v.as<long>() == 0;
    for (uint32_t b : GPS_BAUDS) if (v.is<long>() && v.as<long>() == (long)b) ok = true;
    if (!ok) return "gps_baud must be 0 (default), 4800, 9600, 19200, 38400, 57600 or 115200";
    t.gpsBaud = v.as<long>();
  }
  for (const char* k : {"log", "alert"}) {
    JsonVariantConst v = in[k]; if (v.isNull()) continue;
    if (!v.is<JsonArrayConst>()) { snprintf(err, sizeof err, "%s must be a list of categories", k); return err; }
    uint32_t m = 0;
    for (JsonVariantConst c : v.as<JsonArrayConst>()) {
      int i = catIndex(c.as<const char*>());
      if (i < 0) { snprintf(err, sizeof err, "unknown category %s", c.as<const char*>() ? c.as<const char*>() : "?"); return err; }
      m |= 1UL << i;
    }
    if (!strcmp(k, "log")) t.logMask = m; else t.alertMask = m;
  }
  if (!str("rayhunter_ssid", t.rhSsid, sizeof t.rhSsid, nullptr)) return err;
  if (!str("rayhunter_pass", t.rhPass, sizeof t.rhPass, passOk)) return err;
  if (!in["upload_networks"].isNull()) {
    if (!in["upload_networks"].is<JsonArrayConst>()) return "upload_networks must be a list";
    JsonArrayConst a = in["upload_networks"].as<JsonArrayConst>();
    if (a.size() > MAX_NETS) return "at most 3 upload networks";
    Net old[MAX_NETS]; memcpy(old, t.upload, sizeof old); memset(t.upload, 0, sizeof t.upload);
    int i = 0;
    for (JsonObjectConst n : a) {
      const char* ss = n["ssid"] | ""; if (!*ss) continue;
      if (strlen(ss) > 32) return "upload network name too long";
      for (int j = 0; j < i; j++) if (!strcmp(t.upload[j].ssid, ss)) return "upload network listed twice";
      strcpy(t.upload[i].ssid, ss);
      if (n["pass"].is<const char*>()) {
        const char* p = n["pass"]; size_t L = strlen(p);
        if (L && (L < 8 || L > 64)) return "upload network password must be 8-64 characters";
        strcpy(t.upload[i].pass, p);
      } else {                                  // keep the stored password for a network we already know
        for (auto& o : old) if (!strcmp(o.ssid, ss)) strcpy(t.upload[i].pass, o.pass);
      }
      i++;
    }
  }
  if (!str("upload_url", t.uploadUrl, sizeof t.uploadUrl, urlOk)) return err;
  if (!str("upload_user", t.uploadUser, sizeof t.uploadUser, nullptr)) return err;
  if (!str("upload_pass", t.uploadPass, sizeof t.uploadPass, nullptr)) return err;
  if (!str("recipient_pk", t.recipientPk, sizeof t.recipientPk, pkOk)) return err;
  // Never a half state: sealing without a key would mean logging in plain while the owner thinks it's sealed.
  if (t.sealLog && !t.recipientPk[0]) return "seal_log needs recipient_pk: your public key from spy keygen";
  // The contributor account: its key (same 44-character form as a public key), name and listing choice.
  if (!str("contrib_seed", t.contribSeed, sizeof t.contribSeed, pkOk)) return err;
  if (!str("contrib_name", t.contribName, sizeof t.contribName, boardNameOk)) return err;
  // A sealed log can't be read back by the device, and a plain copy of the finds next to it would undo the sealing.
  if (t.contribSeed[0] && t.sealLog) return "contributing from the device needs seal_log off (send a sealed log with the upload page instead)";
  s = t;
  return nullptr;
}

}  // namespace cfg

#ifdef ARDUINO
#include <Preferences.h>
namespace cfg {
// One NVS blob: simple, atomic, and a version byte lets future firmware migrate it.
constexpr uint8_t BLOB_VERSION = 8;
inline void load(Settings& s) {
  defaults(s);
  Preferences p;
  if (!p.begin("spy", true)) return;
  uint8_t v = p.getUChar("v", 0); size_t n = p.getBytesLength("s");
  if (v == BLOB_VERSION && n == sizeof(Settings)) p.getBytes("s", &s, sizeof s);
  else if (v >= 1 && v < BLOB_VERSION) {        // older blob: keep its fields, new ones keep their defaults
    const size_t had = v == 1 ? V1_SIZE : v == 2 ? V2_SIZE : v == 3 ? V3_SIZE : v <= 5 ? V4_SIZE : v == 6 ? V6_SIZE : V7_SIZE;
    if (n >= had && n <= sizeof(Settings)) { Settings old; p.getBytes("s", &old, n); memcpy(&s, &old, had); migrateMasks(s, v); }
  }
  p.end();
}
inline bool save(const Settings& s) {
  Preferences p;
  if (!p.begin("spy", false)) return false;
  bool ok = p.putBytes("s", &s, sizeof s) == sizeof s && p.putUChar("v", BLOB_VERSION);
  p.end();
  return ok;
}
inline void erase() { Preferences p; if (p.begin("spy", false)) { p.clear(); p.end(); } }
}  // namespace cfg
#endif
