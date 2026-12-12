// Spy Spotter scanner: XIAO ESP32-C5 (dual-band). Builds for every tier (docs/PROTOTYPES.md).
//
//  - Wi-Fi promiscuous sniffing on 2.4 + 5 GHz: management frames -> signature match (MAC/OUI, SSID),
//    deauth/disassoc bursts, Remote ID beacons.
//  - Single-board tiers (mini, dongle, logger) also scan BLE here (Wi-Fi/BLE coexistence time-shares the radio).
//  - Pro/Sweep: BLE, IR, RF and ultrasonic run on the C3 bridge, which sends DET,<json> lines.
//  - Baseline mode (a room check) also listens for Zigbee / Thread devices: the C5's 802.15.4 radio, in
//    slices taken from Wi-Fi and BLE (lib/common/ieee154.h). Promiscuous receive: no ACKs, nothing sent.
//  - Tiers without a GPS (mini, dongle) take position and clock from the phone or computer on the USB
//    cable while it sends them (lib/common/hostfix.h). The dongle is the bare board: nothing else to wire.
//  - Every detection is written as one SSDF 1.4 JSON line (docs/DATA_FORMAT.md) to SD (or flash on the
//    Mini and Dongle) and USB serial, then shown on LEDs / sound / screen. Lines are hash-chained with signed
//    anchors, and the file can be sealed to the owner's key (lib/common/seclog.h).
//
// RECEIVE-ONLY. This firmware never transmits frames, never deauths, never jams. Keep it that way.
// STATUS: compiles (Arduino-ESP32 3.3.12, NimBLE-Arduino 2.5.2); not yet run on hardware.

#include <Arduino.h>
#include <ArduinoJson.h>
#include <esp_wifi.h>
#include <esp_event.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include "tier.h"
#include "pins.h"
#include "protocol.h"
#include "signatures.h"
#include "settings.h"
#include "geo.h"
#include "sites.h"
#include "locate.h"
#include "blink.h"
#include "anomaly.h"
#include "baseline.h"
#include "seclog.h"
#include "sigbundle.h"
#include "sigkey.h"
#include "hostfix.h"
#include "devlog.h"
#include "logring.h"
#include "upload.h"
#include "sample.h"

#if HAS_LEDS || defined(LEDS_ON_SCANNER)
  #include <Adafruit_NeoPixel.h>
  Adafruit_NeoPixel leds(NUM_LEDS, PIN_LEDS, NEO_GRB + NEO_KHZ800);
  #define SCANNER_LEDS 1
#endif
#if HAS_OLED
  #include <Wire.h>
  #include <Adafruit_SSD1306.h>
  Adafruit_SSD1306 oled(128, 64, &Wire, -1);
#endif
#if HAS_GPS
  #include <TinyGPSPlus.h>
  HardwareSerial GpsSerial(1);
  TinyGPSPlus gps;
#endif
#if HAS_SD
  #include <SPI.h>
  #include <SD.h>
#endif
#if LOG_TO_FLASH
  #include <LittleFS.h>
#endif
#if HAS_LINK
  #define Link Serial0      // UART0 remapped to D0/D1; USB-CDC 'Serial' stays the console
#endif
#if SINGLE_BOARD
  #include <NimBLEDevice.h>
#endif
#if HAS_SUBGHZ
  #include <ELECHOUSE_CC1101_SRC_DRV.h>
#endif
#if HAS_BLE_LINK
  #include "linkq.h"
  #include <freertos/stream_buffer.h>
#endif
#if CONFIG_IEEE802154_ENABLED               // the C5 has the radio; the S3 Pro scanner does not
  #include <esp_ieee802154.h>
  #include "ieee154.h"
  #define HAS_154 1
#else
  #define HAS_154 0
#endif

// Everything the device prints for its host goes through Con: USB always, and on the Bluetooth link tiers also a
// paired phone (whole lines only, lib/common/linkq.h; bleTick() sends them). The flash-log 'dump' stays USB only.
#if HAS_BLE_LINK
static linkq::Out<12288> bleOut;           // lines waiting for the phone (~25 records)
static linkq::LineAsm<1600> bleAsm;        // the line being printed
static volatile bool bleReady = false;     // a phone is connected, paired with the PIN, and listening
#endif
class Console : public Print {
 public:
  size_t write(uint8_t c) override {
    Serial.write(c);
#if HAS_BLE_LINK
    bleAsm.put((char)c, bleOut, bleReady);
#endif
    return 1;
  }
  size_t write(const uint8_t* b, size_t n) override {
    Serial.write(b, n);
#if HAS_BLE_LINK
    for (size_t i = 0; i < n; i++) bleAsm.put((char)b[i], bleOut, bleReady);
#endif
    return n;
  }
};
static Console Con;

static cfg::Settings S;                    // user settings (NVS); set via setup page / spy setup / SD config.json
static const char* devId() { return S.name[0] ? S.name : "unnamed"; }   // never a hardware serial
static uint32_t seq = 0;
static String lastAlert = "Scanning...";
static String rhStatus = "--";
static bool muted = false;
[[maybe_unused]] static bool sweepMode = false;
[[maybe_unused]] static bool sdOk = false;
[[maybe_unused]] static uint32_t lastLinkMs = 0;
[[maybe_unused]] static bool zbSlice = false;   // the radio is on 802.15.4 right now (baseline mode): Wi-Fi and BLE wait
#if HAS_LINK
static void pushSettingsToBridge();
#endif

// Log protection (lib/common/seclog.h): chain.prev of the next record, the device's signing key, the sealer.
static char lastHash[seclog::HASH_B64] = "";
static seclog::Signer signer;
static seclog::Sealer sealer;

// The last device that raised an alert: what locate mode follows, and what "ignore this one" offers.
static uint8_t lastMac[6]; static bool lastMacSet = false, lastIsBle = false; static uint8_t lastCh = 0;
static void rememberTarget(const uint8_t* mac, bool ble, int ch) {
  memcpy(lastMac, mac, 6); lastMacSet = true; lastIsBle = ble; lastCh = ch > 0 ? ch : 0;
}

#if !HAS_GPS
static hostfix::State hostFix;             // position and clock from the phone / computer on USB ({"cmd":"fix"})
#endif

// Current position as degrees * 1e5, if the fix is fresh.
[[maybe_unused]] static bool fixNow(int32_t& lat, int32_t& lon) {
#if HAS_GPS
  if (gps.location.isValid() && gps.location.age() < 5000) {
    lat = geo::toE5(gps.location.lat()); lon = geo::toE5(gps.location.lng()); return true;
  }
#else
  if (hostfix::position(hostFix, millis())) { lat = geo::toE5(hostFix.lat); lon = geo::toE5(hostFix.lon); return true; }
#endif
  (void)lat; (void)lon;
  return false;
}

#ifdef HAS_USER_LED
static void userLed(bool on) { digitalWrite(PIN_USER_LED, on ? USER_LED_ON : !USER_LED_ON); }
// One colour: what an alert was is told by the number of flashes (lib/common/blink.h), driven from loop().
static blink::State blk;
static void userLedTick() {
  static int was = -1;
  int now = S.leds && blink::on(blk, millis());
  if (now != was) { userLed(now); was = now; }
}
#endif

// Lights switch themselves off again: self-test result, locate mode, and an alert's color after ALERT_LED_MS.
static const uint32_t ALERT_LED_MS = 30000;
static uint32_t ledOffAt = 0;
static void showLeds(uint32_t color, int count, uint32_t forMs) {
#ifdef SCANNER_LEDS
  if (S.leds) { for (int i = 0; i < NUM_LEDS; i++) leds.setPixelColor(i, i < count ? color : 0); leds.show(); }
#elif defined(LEDS_ON_BRIDGE)
  if (S.leds) Link.printf("LED,%u,%u,%u\n", count ? (unsigned)(color >> 16) & 255 : 0, count ? (unsigned)(color >> 8) & 255 : 0,
                          count ? (unsigned)color & 255 : 0);
#endif                                       // HAS_USER_LED: blink.h instead (self-test, locate, alert)
  (void)color; (void)count;
  ledOffAt = forMs ? millis() + forMs : 0;
}
static void ledTimeout() {
  if (ledOffAt && (int32_t)(millis() - ledOffAt) > 0) showLeds(0, 0, 0);
}

#if HAS_BUZZER
// 'vibrate' setting: the buzzer pin switches a coin motor (through a MOSFET) instead of driving a buzzer.
static void motorPulse(int ms) {
  noTone(PIN_BUZZER); pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, HIGH); delay(ms); digitalWrite(PIN_BUZZER, LOW);
}
#endif

// ===================================================================== SSDF records
static void macStr(const uint8_t* m, char* out) {
  sprintf(out, "%02x:%02x:%02x:%02x:%02x:%02x", m[0], m[1], m[2], m[3], m[4], m[5]);
}

// Fill the envelope every record shares: format version, device, seq, time, uptime, location.
static void envelope(JsonDocument& d) {
  d["ssdf"] = "1.5";
  JsonObject dev = d["device"].to<JsonObject>();
  dev["id"] = devId(); dev["tier"] = TIER_NAME; dev["firmware"] = FW_VERSION;
  d["seq"] = ++seq;
  d["time"] = nullptr;
#if HAS_GPS
  if (gps.date.isValid() && gps.time.isValid() && gps.date.year() > 2020) {
    char b[32];  // 20 chars + NUL for valid fixes; headroom silences -Wformat-truncation
    snprintf(b, sizeof b, "%04d-%02d-%02dT%02d:%02d:%02dZ", gps.date.year(), gps.date.month(), gps.date.day(),
             gps.time.hour(), gps.time.minute(), gps.time.second());
    d["time"] = b;
  }
#else
  { char b[21]; if (hostfix::timeNow(hostFix, millis(), b)) d["time"] = b; }   // the host's clock, once it has sent it
#endif
  d["uptime_s"] = millis() / 1000;
  d["location"] = nullptr;
#if HAS_GPS
  if (gps.location.isValid()) {
    JsonObject loc = d["location"].to<JsonObject>();
    loc["lat"] = serialized(String(gps.location.lat(), 6));
    loc["lon"] = serialized(String(gps.location.lng(), 6));
    if (gps.satellites.isValid()) loc["sats"] = gps.satellites.value();
    if (gps.hdop.isValid()) { loc["hdop"] = gps.hdop.hdop(); loc["accuracy_m"] = (int)(gps.hdop.hdop() * 2.5f + 0.5f); }
  }
#else
  if (hostfix::position(hostFix, millis())) {            // where the phone says we are, while it keeps saying so
    JsonObject loc = d["location"].to<JsonObject>();
    loc["lat"] = serialized(String(hostFix.lat, 6));
    loc["lon"] = serialized(String(hostFix.lon, 6));
    if (hostFix.acc >= 0) loc["accuracy_m"] = (int)(hostFix.acc + 0.5f);
    loc["source"] = "host";                              // SSDF 1.4: not this device's own GPS
  }
#endif
}

// One line into the log file, exactly as given.
static void logAppend(const char* text) {
#if HAS_SD
  if (File f = SD.open("/log.jsonl", FILE_APPEND)) { f.println(text); f.close(); }
#elif LOG_TO_FLASH
  // Ring of 8 x 512 KB files (lib/common/logring.h). Export over USB with the 'dump' command.
  for (int attempt = 0; attempt < 2; attempt++) {
    File f = LittleFS.open(logring::CURRENT, "a");
    size_t wrote = f ? f.println(text) : 0, sz = f ? f.size() : 0;
    if (f) f.close();
    if (wrote && !logring::full(sz)) return;
    logring::rotate(LittleFS);                // full, or the write failed (flash full): drop the oldest file
    if (sealer.on) if (File n = LittleFS.open(logring::CURRENT, "a")) { n.println(sealer.header); n.close(); }   // each file opens on its own
    if (wrote) return;                        // else try once more in the new file
  }
#else
  (void)text;
#endif
}
// seq.txt: the record counter, then the hash the next record links to. Both survive a power cut.
static void saveSeq() {
#if HAS_SD
  if (File f = SD.open("/seq.txt", FILE_WRITE)) { f.print(seq); f.print('\n'); f.print(lastHash); f.close(); }
#elif LOG_TO_FLASH
  if (File f = LittleFS.open("/seq.txt", "w")) { f.print(seq); f.print('\n'); f.print(lastHash); f.close(); }
#endif
}
template <class F> static void loadSeq(F& f) {
  seq = f.parseInt();
  f.readStringUntil('\n'); String h = f.readStringUntil('\n'); h.trim();
  if (h.length() == seclog::HASH_B64 - 1) strcpy(lastHash, h.c_str());
}

static void writeLine(const char* line) {
  Con.println(line);                     // USB: tools/spy.py live reads this (always plain)
  if (S.sealLog) {                          // sealed log: if sealing can't run, write NOTHING rather than plain text
    static char out[1500]; static uint8_t work[proto::MAX_LINE + 16];
    if (seclog::sealLine(sealer, line, strlen(line), out, sizeof out, work)) logAppend(out);
  } else logAppend(line);
  saveSeq();
}

// Start (or stop) sealing to match the settings. A new key pair per boot; the header says which.
static void startSealing() {
  if (!S.sealLog) { sealer.on = false; return; }
  uint8_t pk[32];
  if (!sealer.on && seclog::unb64(S.recipientPk, pk, 32) && seclog::sealStart(sealer, pk)) logAppend(sealer.header);
}

// ===================================================================== upload (Pro / Sweep: lib/common/upload.h)
// The bridge does the uploading. This board owns the SD card, so it remembers what has been sent (/up.txt)
// and hands the bridge lines when it asks (the UP,... lines in protocol.h). Two streams:
//   0 private      log.jsonl from the saved position, as written (sealed lines too), for the owner's server
//   1 contributor  /contrib.jsonl: a copy, without the hash chain, of each fixed-infrastructure record that has
//                  a position, made only while a contributor account is set and deleted once all of it is sent
#if HAS_LINK && HAS_SD
#define HAS_UPLOAD 1
static const char UP_STATE[] = "/up.txt", UP_QUEUE[] = "/contrib.jsonl", UP_LOG[] = "/log.jsonl";
static uint32_t upOff[2] = {0, 0};
static char upHdr[7 + seclog::KEY_B64] = "";       // the "#SEAL1 ..." line in force at upOff[0] (sealed logs)
static String upLast = "";                         // the bridge's last UP,DONE, for 'status'
struct UpTx { bool on = false, ended = false; uint8_t kind = 0; uint32_t pos = 0, lines = 0, crc = 0;
              size_t sent = 0, max = 0; char hdr[sizeof upHdr] = ""; };
static UpTx upTx;
static char upBuf[proto::MAX_UP_LINE];

static bool upOn(int k) {
  if (!sdOk || !(S.upload[0].ssid[0] || S.upload[1].ssid[0] || S.upload[2].ssid[0])) return false;
  return k ? S.contribSeed[0] != 0 : (S.recipientPk[0] && S.uploadUrl[0]);
}
static const char* upPath(int k) { return k ? UP_QUEUE : UP_LOG; }
static uint32_t upSize(int k) { File f = SD.open(upPath(k)); uint32_t n = f ? f.size() : 0; if (f) f.close(); return n; }
static void upSave() {
  if (File f = SD.open(UP_STATE, FILE_WRITE)) { f.printf("%lu\n%lu\n%s\n", (unsigned long)upOff[0], (unsigned long)upOff[1], upHdr); f.close(); }
}
static void upDropQueue() { if (sdOk && SD.exists(UP_QUEUE)) { SD.remove(UP_QUEUE); upOff[1] = 0; upSave(); } }
static void upLoad() {
  if (File f = SD.open(UP_STATE)) {
    upOff[0] = f.parseInt(); upOff[1] = f.parseInt(); f.readStringUntil('\n');
    String h = f.readStringUntil('\n'); h.trim(); f.close();
    if (h.startsWith("#SEAL1 ") && h.length() < sizeof upHdr) strcpy(upHdr, h.c_str());
  }
  if (!S.contribSeed[0]) upDropQueue();            // no account (any more): no copy of the finds stays on the card
}
// Bytes waiting. A file shorter than the saved position was replaced (card wiped, log deleted): start over.
static uint32_t upPending(int k) {
  if (!upOn(k)) return 0;
  uint32_t n = upSize(k);
  if (n < upOff[k]) { upOff[k] = 0; if (!k) upHdr[0] = 0; upSave(); }
  return n - upOff[k];
}
// The copy for the project, made as the record is logged. 'd' is not used again by the caller.
static void upQueue(JsonDocument& d, const char* cat) {
  if (!sdOk || !S.contribSeed[0] || !upl::isPublic(cat) || !d["location"].is<JsonObject>()) return;
  d.remove("chain");                               // it names the record before, which may be a private one
  size_t n = serializeJson(d, upBuf, sizeof upBuf);
  if (!n || n >= proto::MAX_LINE) return;
  if (File f = SD.open(UP_QUEUE, FILE_APPEND)) { f.write((const uint8_t*)upBuf, n); f.write('\n'); f.close(); }
}
// One line at 'pos' into upBuf. 1 = got it (n characters, the next line starts at 'next'), 0 = no whole line
// there yet, -1 = a line longer than anything this firmware writes: skipped.
static int upRead(const char* path, uint32_t pos, size_t& n, uint32_t& next) {
  File f = SD.open(path);
  if (!f || !f.seek(pos)) { if (f) f.close(); return 0; }
  int got = f.read((uint8_t*)upBuf, sizeof upBuf - 1), r = 0;
  if (got > 0) {
    char* nl = (char*)memchr(upBuf, '\n', got);
    if (nl) {
      n = nl - upBuf; next = pos + n + 1; r = 1;
      while (n && upBuf[n - 1] == '\r') n--;
      upBuf[n] = 0;
    } else if (got == (int)sizeof upBuf - 1) {
      uint32_t at = pos + got; int c;
      while ((c = f.read()) >= 0) { at++; if (c == '\n') { next = at; r = -1; break; } }
    }
  }
  f.close();
  return r;
}
static void upRec(const char* line, size_t n) {
  Link.print("UP,REC,"); Link.write((const uint8_t*)line, n); Link.write('\n');
  upTx.crc = upl::crc32(upTx.crc, (const uint8_t*)line, n); upTx.lines++; upTx.sent += n + 1;
}
static void upEnd(bool more) {
  Link.printf("UP,END,%c,%lu,%lu,%08lx,%d\n", upTx.kind ? 'C' : 'P', (unsigned long)upTx.pos, (unsigned long)upTx.lines,
              (unsigned long)upTx.crc, more ? 1 : 0);
  upTx.on = false; upTx.ended = true;
}
// Called every pass of loop(): one line per pass while the bridge is collecting a batch, so scanning goes on.
static void upTick() {
  static uint32_t lastHave = 0;
  if (!upTx.on) {
    if (millis() - lastHave >= 60000 && lastLinkMs) {
      lastHave = millis();
      uint32_t p = upPending(0), c = upPending(1);
      if (p || c) Link.printf("UP,HAVE,%lu,%lu\n", (unsigned long)p, (unsigned long)c);
    }
    return;
  }
  size_t n = 0; uint32_t next = 0;
  int r = upRead(upPath(upTx.kind), upTx.pos, n, next);
  if (r == 0) { upEnd(false); return; }
  if (r < 0 || n == 0) { upTx.pos = next; return; }
  if (upTx.kind) {                                 // the bridge puts these inside one JSON document: a torn line
    JsonDocument t;                                // (power cut) must not spoil the batch
    if (deserializeJson(t, (const char*)upBuf, n) || !t.is<JsonObject>()) { upTx.pos = next; return; }
  } else if (!strncmp(upBuf, "#SEAL1 ", 7) && n < sizeof upTx.hdr) strcpy(upTx.hdr, upBuf);
  if (upTx.lines && upTx.sent + n + 1 > upTx.max) { upEnd(true); return; }
  if (!upTx.kind && !upTx.lines && !strncmp(upBuf, "#E ", 3) && upTx.hdr[0]) upRec(upTx.hdr, strlen(upTx.hdr));   // a sealed line needs its key line
  upRec(upBuf, n); upTx.pos = next;
}
static void upLink(const String& l) {              // UP,... from the bridge
  if (l.startsWith("UP,NEED,")) {
    int k = l.charAt(8) == 'C' ? 1 : 0;
    upTx = UpTx(); upTx.kind = k;
    upPending(k);                                  // also resets a position past the end of a replaced file
    upTx.pos = upOff[k];
    if (!upOn(k)) { upEnd(false); return; }
    upTx.on = true; upTx.max = constrain(atol(l.c_str() + 10), 1024L, 32768L); strcpy(upTx.hdr, upHdr);
  } else if (l.startsWith("UP,ACK,")) {            // the server has it: this batch is never sent again
    int k = l.charAt(7) == 'C' ? 1 : 0; uint32_t token = strtoul(l.c_str() + 9, nullptr, 10);
    if (!upTx.ended || k != upTx.kind || token != upTx.pos) return;
    upTx.ended = false; upOff[k] = token;
    if (!k) strcpy(upHdr, upTx.hdr);
    else if (token >= upSize(1)) { SD.remove(UP_QUEUE); upOff[1] = 0; }
    upSave();
  } else if (l.startsWith("UP,DONE,")) { upLast = l.substring(8); upLast.trim(); }
}
#endif

// Envelope + body -> one JSON line. 'body' holds sensor/category/label/... (may come from the bridge).
// Returns false if the user turned this category's logging off (setup page: "Log").
static bool emitRecord(JsonDocument& body) {
  const char* cat = body["category"] | "OTHER";
  if (strcmp(cat, "STATUS") && !(S.logMask & cfg::catBit(cat))) return false;
  JsonDocument d;
  envelope(d);
  for (JsonPair kv : body.as<JsonObject>()) {
    const char* k = kv.key().c_str();
    if (strcmp(k, "ssdf") && strcmp(k, "device") && strcmp(k, "seq") && strcmp(k, "time") &&
        strcmp(k, "uptime_s") && strcmp(k, "location") && strcmp(k, "chain")) d[k] = kv.value();
  }
  // Tamper evidence: link to the previous record; an anchor record is also signed (lib/common/seclog.h).
  JsonObject ch = d["chain"].to<JsonObject>(); ch["prev"] = lastHash;
  if (!strcmp(cat, "STATUS") && !strcmp(body["label"] | "", "Log anchor")) {
    char sig[seclog::SIG_B64], key[seclog::KEY_B64];
    if (seclog::anchorSign(signer, devId(), seq, lastHash, sig, key)) { ch["key"] = key; ch["sig"] = sig; }
  }
  static char line[proto::MAX_LINE];         // static: only ever used from the main loop
  size_t n = serializeJson(d, line, sizeof line);
  if (n >= sizeof line - 1) { d.remove("target"); d["detail"] = "record truncated"; serializeJson(d, line, sizeof line); }
  seclog::lineHash(line, strlen(line), lastHash);
  writeLine(line);
#ifdef HAS_UPLOAD
  upQueue(d, cat);                           // a contributor's fixed-camera finds wait in their own file
#endif
  return true;
}

// ===================================================================== alerts
static uint32_t catColor(const char* cat) {
  if (!strcmp(cat, "FLOCK") || !strcmp(cat, "ALPR") || !strcmp(cat, "ACOUSTIC") || !strcmp(cat, "CRIME_CENTER") ||
      !strcmp(cat, "CELL_SITE_SIMULATOR")) return 0xFF0000;   // pure red: with green/blue mixed in it read as pink
  if (!strcmp(cat, "TRACKER") || !strcmp(cat, "SKIMMER") || !strcmp(cat, "GLASSES")) return 0xFFA000;  // amber
  if (!strcmp(cat, "BODYCAM") || !strcmp(cat, "POLICE_GEAR") || !strcmp(cat, "RADIO")) return 0xB000FF;  // purple
  return 0x2070FF;                                                                              // blue
}

// near = a known site from sites.bin is close (GPS), not something the radio heard: a different sound.
static void alert(const char* cat, const char* text, bool near = false) {
  lastAlert = text;
  if (!(S.alertMask & cfg::catBit(cat))) return;   // logged, but the user doesn't want a beep for this one
  Con.printf("#ALERT %s %s\n", near ? "NEAR" : cat, text);   // USB: the viewer's live feed and spy live show it
  uint32_t c = catColor(cat);
  [[maybe_unused]] const bool sound = !muted && !S.silent;   // muted = button toggle until reboot; silent = saved
#ifdef SCANNER_LEDS
  if (S.leds) { for (int i = 0; i < NUM_LEDS; i++) leds.setPixelColor(i, c); leds.show(); }
#elif defined(HAS_USER_LED)
  blink::show(blk, blink::kindFor(cat), millis());   // 1 / 2 / 3 flashes or a strobe, then a reminder
#endif
  (void)c;
#if HAS_LINK
  if (sound) Link.printf("SND,%s\n", near ? "NEAR" : cat);
  if (S.vibrate && !muted) Link.println(near ? "VIB,150" : "VIB,400");   // works in silent mode: that is the point
  #ifdef LEDS_ON_BRIDGE
  if (S.leds) Link.printf("LED,%u,%u,%u\n", (unsigned)(c >> 16) & 255, (unsigned)(c >> 8) & 255, (unsigned)c & 255);
  #endif
#endif
#if HAS_BUZZER
  if (S.vibrate) { if (!muted) { motorPulse(near ? 150 : 300); if (!near) { delay(120); motorPulse(300); } } }
  else if (sound && S.volume > 0) {
    if (near) tone(PIN_BUZZER, 900, 220);
    else { int f = !strcmp(cat, "TRACKER") ? 1800 : 2600; tone(PIN_BUZZER, f, 120); delay(160); tone(PIN_BUZZER, f, 120); }
  }
#endif
  ledOffAt = millis() + ALERT_LED_MS;        // then off again (ledTimeout): a light left on drains the battery
}

// Cooldown so a camera you are parked next to doesn't log every frame.
struct Seen { uint8_t mac[6]; uint16_t sid; uint32_t at; };
static Seen seen[64];
static bool cooled(const uint8_t* mac, uint16_t sid, uint32_t ms = 60000) {
  uint32_t now = millis(); int oldest = 0;
  for (int i = 0; i < 64; i++) {
    if (seen[i].sid == sid && !memcmp(seen[i].mac, mac, 6)) {
      if (now - seen[i].at < ms) return false;
      seen[i].at = now; return true;
    }
    if (seen[i].at < seen[oldest].at) oldest = i;
  }
  memcpy(seen[oldest].mac, mac, 6); seen[oldest].sid = sid; seen[oldest].at = now;
  return true;
}

// What one observation carried (Wi-Fi frame or BLE advertisement).
struct Obs {
  const char* sensor; const uint8_t* mac; int rssi; int channel;
  const char* ssid; const char* name; int mfrId;   // mfrId -1 = none
  const uint16_t* u16; size_t n16; const char* const* u128; size_t n128;
  const char* addrType;                            // BLE: "public" or "random" (target.addr_type); Wi-Fi: nullptr
  bool ap = false;                                 // Wi-Fi: an access point speaking (beacon / probe response)
  bool throwaway = false;                          // Wi-Fi: a phone's random probe address: never a DEVICE record
};

// target{} of a record from what the observation carried
static void obsTarget(JsonDocument& b, const Obs& o) {
  JsonObject t = b["target"].to<JsonObject>();
  char ms[18]; macStr(o.mac, ms); t["mac"] = ms;
  if (o.ssid && *o.ssid) t["ssid"] = o.ssid;
  if (o.name && *o.name) t["name"] = o.name;
  if (o.mfrId >= 0) t["mfr_id"] = o.mfrId;
  if (o.addrType) t["addr_type"] = o.addrType;
  if (o.n16 || o.n128) {
    JsonArray sv = t["services"].to<JsonArray>();
    char u[5];
    for (size_t i = 0; i < o.n16; i++) { snprintf(u, sizeof u, "%04x", o.u16[i]); sv.add(u); }
    for (size_t i = 0; i < o.n128; i++) sv.add(o.u128[i]);
  }
}

// Every other device the radios hear (category DEVICE, SSDF 1.5): no signature, or one that did not reach an
// alert (weak evidence, a tracker not seen following you, a category the user doesn't log). Logged at most
// once per device per 10 minutes (lib/common/devlog.h) and never alerts: only identified categories do.
// 'h' = the best signature hit, if there was one. Pro/Sweep: the bridge sends the BLE ones as DET lines.
static devlog::Table<256> devTab;            // ~3 KB
static void deviceRecord(const Obs& o, const sig::Hit* h, int n) {
  if (o.throwaway || !(S.logMask & cfg::catBit("DEVICE"))) return;
  const bool ble = !strcmp(o.sensor, "ble");
  if (!devTab.due(o.mac, ble ? 1 : 0, millis())) return;
  JsonDocument b;
  b["sensor"] = o.sensor; b["category"] = "DEVICE";
  b["label"] = ble ? "Bluetooth device" : o.ap ? "Wi-Fi access point" : "Wi-Fi device";
  b["confidence"]["tier"] = "seen";
  JsonObject sigo = b["signal"].to<JsonObject>();
  sigo["rssi_dbm"] = o.rssi;
  if (o.channel > 0) { sigo["channel"] = o.channel; sigo["band_ghz"] = o.channel > 14 ? 5 : 2.4; }
  obsTarget(b, o);
  if (h) {
    char sid[12]; snprintf(sid, sizeof sid, "sig%04u", h->id);
    JsonObject so = b["signature"].to<JsonObject>(); so["id"] = sid; so["count"] = n;
    const char* label = sig::labelOf(h->id);
    String d = String(h->cat == sig::CAT_TRACKER ? "tracker, not seen following you: " : "weak match: ") +
               sig::CAT_NAMES[h->cat] + (label ? String(" (") + label + ")" : String(""));
    b["detail"] = d;
  }
  emitRecord(b);
}

static sig::Follow follows[50]; static uint8_t followMac[50][6];

// Decide whether the signature hits for one device are worth a record, then log + alert.
// ===================================================================== pinpoint samples (lib/common/sample.h)
// Fixed infrastructure only (the categories export-public may publish): a moving device can't be located.
static bool fixedCat(const char* c) {
  return !strcmp(c, "FLOCK") || !strcmp(c, "ALPR") || !strcmp(c, "ACOUSTIC") || !strcmp(c, "CRIME_CENTER") || !strcmp(c, "ROADSIDE");
}
static sample::Gate sampler;
static uint32_t samplesLogged = 0;

// A small record between a camera's alerts, for spy pinpoint: where we were + how loud it was. Never alerts.
// SSDF 1.6 "sample": true; the envelope (emitRecord) adds time, location, seq and chain.
static void sampleRecord(const Obs& o, const sig::Hit& h) {
  JsonDocument b;
  b["sensor"] = o.sensor;
  b["category"] = sig::CAT_NAMES[h.cat];
  b["sample"] = true;
  JsonObject sigo = b["signal"].to<JsonObject>();
  sigo["rssi_dbm"] = o.rssi;
  if (o.channel > 0) { sigo["channel"] = o.channel; sigo["band_ghz"] = o.channel > 14 ? 5 : 2.4; }
  JsonObject t = b["target"].to<JsonObject>();
  char ms[18]; macStr(o.mac, ms); t["mac"] = ms;
  if (o.addrType) t["addr_type"] = o.addrType;
  char sid[12]; snprintf(sid, sizeof sid, "sig%04u", h.id);
  b["signature"].to<JsonObject>()["id"] = sid;
  if (emitRecord(b)) samplesLogged++;
}

static void handleHits(const Obs& o, sig::Hit* hits, int n) {
  if (o.rssi < sig::MIN_RSSI) return;
  if (cfg::ignored(S, o.mac)) return;       // "that one is mine" (settings: ignore)
  if (n <= 0) { deviceRecord(o, nullptr, 0); return; }
  int best = 0, total = 0;
  for (int i = 0; i < n; i++) { total += hits[i].weight; if (hits[i].weight > hits[best].weight) best = i; }
  const sig::Hit& h = hits[best];
  if (!(S.logMask & cfg::catBit(sig::CAT_NAMES[h.cat]))) { deviceRecord(o, &h, n); return; }   // HACKING_GEAR, FLEET off by default
  const char* tier = sig::tierName(h.weight);
  sig::Follow* fol = nullptr;
  if (h.cat == sig::CAT_TRACKER) {          // follow gate: only sustained presence alerts
    int slot = -1, empty = -1;
    for (int i = 0; i < 50; i++) { if (!memcmp(followMac[i], o.mac, 6)) slot = i; if (follows[i].hits == 0 && empty < 0) empty = i; }
    if (slot < 0) { slot = empty >= 0 ? empty : (int)(esp_random() % 50); memcpy(followMac[slot], o.mac, 6); follows[slot] = {}; }
    int32_t la = 0, lo = 0; bool fix = fixNow(la, lo);   // with GPS it must also have moved with us
    if (!sig::followUpdate(follows[slot], millis(), fix, la, lo)) { deviceRecord(o, &h, n); return; }
    fol = &follows[slot]; tier = "follow";
  } else if (sig::tierOf(h.weight) != sig::TIER_ALERT && total < 100) {
    deviceRecord(o, &h, n); return;         // weaker evidence must add up (e.g. two 'listed' hits)
  }
  const bool fixed = fixedCat(sig::CAT_NAMES[h.cat]);
  int32_t sLat = 0, sLon = 0; const bool sFix = fixed && fixNow(sLat, sLon);
  if (!cooled(o.mac, h.id, h.cat == sig::CAT_TRACKER ? 600000 : 60000)) {
    if (fixed && S.samples && sample::want(sampler, o.mac, h.id, millis(), sFix, sLat, sLon)) sampleRecord(o, h);
    return;
  }

  JsonDocument b;
  b["sensor"] = o.sensor;
  b["category"] = sig::CAT_NAMES[h.cat];
  const char* label = sig::labelOf(h.id);
  if (label) b["label"] = label;
  JsonObject conf = b["confidence"].to<JsonObject>();
  conf["weight"] = h.weight; conf["total"] = total; conf["tier"] = tier;
  JsonObject sigo = b["signal"].to<JsonObject>();
  sigo["rssi_dbm"] = o.rssi;
  if (o.channel > 0) { sigo["channel"] = o.channel; sigo["band_ghz"] = o.channel > 14 ? 5 : 2.4; }
  obsTarget(b, o);
  char sid[12]; snprintf(sid, sizeof sid, "sig%04u", h.id);
  JsonObject so = b["signature"].to<JsonObject>(); so["id"] = sid; so["count"] = n;
  if (fol) { JsonObject f = b["follow"].to<JsonObject>(); f["sightings"] = fol->hits;
             f["minutes"] = (int)((fol->last - fol->first) / 60000);
             if (fol->hasPos) f["moved_m"] = fol->movedM; }
  if (emitRecord(b)) {
    if (fixed) sample::logged(sampler, o.mac, h.id, millis(), sFix, sLat, sLon);   // samples start from here
    rememberTarget(o.mac, !strcmp(o.sensor, "ble"), o.channel);
    alert(sig::CAT_NAMES[h.cat], label ? label : sig::CAT_NAMES[h.cat]);
  }
}

// ===================================================================== locate mode (lib/common/locate.h)
// Follows the signal strength of the last device that alerted and ticks faster as it gets stronger.
// Receive-only: for a Wi-Fi target we stop hopping and also listen to its data frames; nothing is sent.
static locate::State loc; static bool locOn = false, locBle = false;
static uint8_t locMac[6];
static volatile bool locWifi = false;       // read by the sniffer callback; locMac is set before this goes true

static volatile bool baseOn = false;        // baseline mode also listens to data frames (below)
static void setSnifferFilter(bool withData) {
  wifi_promiscuous_filter_t flt = {.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT | ((withData || baseOn) ? WIFI_PROMIS_FILTER_MASK_DATA : 0)};
  esp_wifi_set_promiscuous_filter(&flt);
}
static void stopLocate() {
  if (!locOn) return;
  locOn = false; locWifi = false;
  setSnifferFilter(false);
#if HAS_LINK
  Link.println("LOC,OFF");
#endif
  showLeds(0, 0, 0);
#ifdef HAS_USER_LED
  blk.locate = false;
#endif
  lastAlert = "Scanning...";
}
// Which device: the one the host picked ({"cmd":"locate","mac":..,"ble":..,"ch":..}, the viewer's device list),
// else the last device that alerted. ch = its Wi-Fi channel (0 = unknown: stay on the current one).
static const char* startLocate(const uint8_t* pick = nullptr, bool pickBle = false, int pickCh = 0) {   // nullptr = started, else why not
  if (!pick && !lastMacSet) return "nothing to locate yet: it follows the last device that alerted";
  memcpy(locMac, pick ? pick : lastMac, 6); locBle = pick ? pickBle : lastIsBle;
  const int ch = pick ? pickCh : lastCh;
  locate::start(loc, millis()); locOn = true;
#ifdef HAS_USER_LED
  blk.locate = true;                        // the light only ticks with the signal now
#endif
  if (!locBle) {
    if (ch > 0) esp_wifi_set_channel(ch, WIFI_SECOND_CHAN_NONE);
    setSnifferFilter(true); locWifi = true;
  }
#if HAS_LINK
  else { char m[18]; macStr(locMac, m); Link.printf("LOC,%s\n", m); }   // BLE lives on the bridge
#endif
  lastAlert = "LOCATE...";
  return nullptr;
}
static void toggleLocate() {
  if (locOn) stopLocate();
  else if (startLocate()) lastAlert = "Nothing to locate";
}
static void locateTick() {
  if (!locOn) return;
  uint32_t now = millis();
  if (locate::expired(loc, now)) { stopLocate(); return; }
  int hz = 0;
  if (!locate::tick(loc, now, hz)) return;
  bool gone = locate::lost(loc, now);
  lastAlert = gone ? String("LOCATE: no signal") : String("LOCATE ") + (int)loc.ema + " dBm";
  showLeds(0x00C040, gone ? 0 : max(1, locate::bars(loc.ema, NUM_LEDS)), 2000);
#ifdef HAS_USER_LED
  if (!gone) blink::pulse(blk, now);        // a flash per tick: faster as the signal gets stronger
#endif
  [[maybe_unused]] const bool sound = !muted && !S.silent && S.volume > 0;
#if HAS_LINK
  if (sound) Link.printf("BEEP,%d,40\n", hz);
  if (S.vibrate && !muted) Link.println("VIB,30");
#endif
#if HAS_BUZZER
  if (S.vibrate) { if (!muted) motorPulse(30); }
  else if (sound) tone(PIN_BUZZER, hz, 40);
#endif
}

static bool sensorRecord(const char* sensor, const char* category, const char* label, int rssi, const char* detail) {
  JsonDocument b;
  b["sensor"] = sensor; b["category"] = category; b["label"] = label;
  b["confidence"]["tier"] = "sensor";
  if (rssi) b["signal"]["rssi_dbm"] = rssi;
  if (detail && *detail) b["detail"] = detail;
  return emitRecord(b);
}

// ===================================================================== Wi-Fi sniffing
// kind: 0 mgmt, 1 deauth, 2 remote id, 3 locate target. flags: 1 = network is secured, 2 = beacon/probe
// response (an access point speaking), 4 = probe request. bssid = address 3.
struct WifiEvt { uint8_t mac[6]; int8_t rssi; uint8_t ch; uint8_t kind; uint8_t flags; uint8_t bssid[6]; char ssid[33]; };
static QueueHandle_t wifiQ;

// Baseline mode: who is sending data, counted in the Wi-Fi task and collected by the main loop every 10 s.
struct Sta { uint8_t mac[6]; uint16_t frames; uint32_t bytes; int8_t rssi; uint8_t ch; };
static const int STA_N = 48;
static Sta staTab[STA_N];
static portMUX_TYPE staMux = portMUX_INITIALIZER_UNLOCKED;
static void staCount(const uint8_t* mac, uint16_t len, int8_t rssi, uint8_t ch) {
  portENTER_CRITICAL(&staMux);
  int slot = -1, empty = -1;
  for (int i = 0; i < STA_N; i++) {
    if (!staTab[i].frames) { if (empty < 0) empty = i; }
    else if (!memcmp(staTab[i].mac, mac, 6)) { slot = i; break; }
  }
  if (slot < 0 && empty >= 0) { slot = empty; memcpy(staTab[slot].mac, mac, 6); staTab[slot].rssi = -128; staTab[slot].bytes = 0; }
  if (slot >= 0) {
    Sta& s = staTab[slot];
    if (s.frames < 65535) s.frames++;
    s.bytes += len; if (rssi > s.rssi) s.rssi = rssi; s.ch = ch;
  }
  portEXIT_CRITICAL(&staMux);
}

static void IRAM_ATTR sniffer(void* buf, wifi_promiscuous_pkt_type_t type) {
  auto* p = (wifi_promiscuous_pkt_t*)buf;
  const uint8_t* f = p->payload; uint16_t len = p->rx_ctrl.sig_len;
  if (locWifi && (type == WIFI_PKT_MGMT || type == WIFI_PKT_DATA) && len >= 16 && !memcmp(f + 10, locMac, 6)) {
    static uint32_t lastMs = 0;              // locate mode: signal strength of the target's own frames, 50/s at most
    uint32_t nowMs = (uint32_t)(esp_timer_get_time() / 1000);
    if (nowMs - lastMs >= 20) { lastMs = nowMs; WifiEvt le{}; le.kind = 3; le.rssi = p->rx_ctrl.rssi; xQueueSendFromISR(wifiQ, &le, nullptr); }
  }
  // Baseline mode: uplink data frames (to the access point, not from it) say which stations are active.
  if (baseOn && type == WIFI_PKT_DATA && len >= 24 && (f[1] & 0x03) == 0x01) staCount(f + 10, len, p->rx_ctrl.rssi, p->rx_ctrl.channel);
  if (type != WIFI_PKT_MGMT) return;
  if (len < 24) return;
  uint8_t subtype = (f[0] >> 4) & 0x0f;
  WifiEvt e{}; memcpy(e.mac, f + 10, 6); memcpy(e.bssid, f + 16, 6); e.rssi = p->rx_ctrl.rssi; e.ch = p->rx_ctrl.channel;
  if (subtype == 0x0c || subtype == 0x0a) { e.kind = 1; xQueueSendFromISR(wifiQ, &e, nullptr); return; }
  // body: beacon/probe-resp have 12 fixed bytes before IEs; probe-req has none
  int ie = (subtype == 0x08 || subtype == 0x05) ? 36 : (subtype == 0x04 ? 24 : -1);
  if (ie < 0) return;
  if (ie == 36 && len >= 36) e.flags = 2 | ((f[34] & 0x10) ? 1 : 0);   // capability bit 4 = Privacy (some encryption)
  else if (ie == 24) e.flags = 4;
  while (ie + 2 <= len) {
    uint8_t id = f[ie], l = f[ie + 1];
    if (ie + 2 + l > len) break;
    if (id == 0 && l <= 32) { memcpy(e.ssid, f + ie + 2, l); e.ssid[l] = 0; }
    // ASTM F3411 Remote ID in a beacon vendor IE: OUI FA:0B:BC, type 0x0D (opendroneid-core-c)
    if (id == 221 && l >= 4 && f[ie + 2] == 0xFA && f[ie + 3] == 0x0B && f[ie + 4] == 0xBC && f[ie + 5] == 0x0D) e.kind = 2;
    ie += 2 + l;
  }
  xQueueSendFromISR(wifiQ, &e, nullptr);
}

static const uint8_t CH24[] = {1, 6, 11, 2, 7, 12, 3, 8, 13, 4, 9, 5, 10};
#if CONFIG_SOC_WIFI_SUPPORT_5G
static const uint8_t CH5[] = {36, 40, 44, 48, 52, 56, 60, 64, 100, 104, 108, 112, 116, 120, 124, 128, 132, 136, 140, 144, 149, 153, 157, 161, 165};
#endif

static void startSniffer() {
  wifiQ = xQueueCreate(64, sizeof(WifiEvt));
  // The Wi-Fi driver posts an event on every channel change. Without the default event loop each post
  // fails and logs "wifi:failed to post WiFi event=43 ret=259" four times a second (seen on the first C5).
  esp_event_loop_create_default();           // ESP_ERR_INVALID_STATE if it already exists: fine
  wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
  esp_wifi_init(&cfg);
  esp_wifi_set_storage(WIFI_STORAGE_RAM);
  esp_wifi_set_mode(WIFI_MODE_NULL);
#if CONFIG_SOC_WIFI_SUPPORT_5G
  esp_wifi_set_band_mode(WIFI_BAND_MODE_AUTO);
#endif
  esp_wifi_start();
  wifi_promiscuous_filter_t flt = {.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT};
  esp_wifi_set_promiscuous_filter(&flt);
  esp_wifi_set_promiscuous_rx_cb(&sniffer);
  esp_wifi_set_promiscuous(true);
}

static void hopChannel() {
  static uint32_t last = 0; static uint16_t i = 0;
  if (locOn && !locBle) return;              // locating a Wi-Fi device: stay on its channel
  if (zbSlice) return;                       // 802.15.4 has the radio
  if (millis() - last < 250) return;
  last = millis();
#if CONFIG_SOC_WIFI_SUPPORT_5G
  const uint16_t n = sizeof CH24 + sizeof CH5;
  uint8_t ch = (i % n) < sizeof CH24 ? CH24[i % n] : CH5[(i % n) - sizeof CH24];
#else
  uint8_t ch = CH24[i % sizeof CH24];
#endif
  i++;
  esp_wifi_set_channel(ch, WIFI_SECOND_CHAN_NONE);
}

// ===================================================================== radio attacks + baseline mode
// lib/common/anomaly.h and baseline.h hold the logic (host-tested); this is the plumbing.
static anomaly::Twins twins; static anomaly::BeaconFlood beaconFlood; static anomaly::Deauths deauths;
#if SINGLE_BOARD
static anomaly::BleFlood bleFlood;
#endif
static baseline::State base; static baseline::Streams streams;
static const uint8_t ZERO_MAC[6] = {0};

static void rogueRecord(const char* label, const uint8_t* mac, const WifiEvt& e, const char* detail) {
  JsonDocument b; b["sensor"] = "wifi"; b["category"] = "ROGUE_AP"; b["label"] = label;
  b["confidence"]["tier"] = "sensor";
  JsonObject s = b["signal"].to<JsonObject>(); s["rssi_dbm"] = e.rssi; s["channel"] = e.ch; s["band_ghz"] = e.ch > 14 ? 5 : 2.4;
  if (mac) { char ms[18]; macStr(mac, ms); b["target"]["mac"] = ms; }
  if (e.ssid[0]) b["target"]["ssid"] = e.ssid;
  b["detail"] = detail;
  if (emitRecord(b)) alert("ROGUE_AP", label);
}

// One sighting of any transmitter while baseline mode is on.
static void baseSee(const uint8_t* mac, int rssi, const char* sensor, int ch, const char* addrType) {
  if (base.mode == baseline::OFF || cfg::ignored(S, mac) || !baseline::see(base, mac, rssi, millis())) return;
  JsonDocument b; b["sensor"] = sensor; b["category"] = "NEW_DEVICE"; b["label"] = "New device since the baseline";
  b["confidence"]["tier"] = "sensor";
  b["signal"]["rssi_dbm"] = rssi;
  if (ch > 0) { b["signal"]["channel"] = ch; b["signal"]["band_ghz"] = ch > 14 ? 5 : 2.4; }
  char ms[18]; macStr(mac, ms); b["target"]["mac"] = ms;
  if (addrType) b["target"]["addr_type"] = addrType;
  if (emitRecord(b)) { rememberTarget(mac, !strcmp(sensor, "ble"), ch); alert("NEW_DEVICE", "NEW DEVICE"); }   // locate mode can now find it
}

// ---------------------------------------------------------------- 802.15.4 (Zigbee / Thread), baseline mode only
// Smart-home sensors (motion, door, occupancy) mostly speak Zigbee or Thread, not Wi-Fi. The C5 can hear
// them, but on the same radio as Wi-Fi and BLE, and plain 802.15.4 receive has the lowest priority there.
// So only a room check listens for them, and it takes the radio outright: every EVERY_MS the Wi-Fi sniffer
// (and the BLE scan on one-board tiers) pause for SLICE_MS. Normal scanning is untouched.
// RECEIVE ONLY: esp_ieee802154_set_promiscuous(true) also switches the driver's automatic ACKs off (they
// are on by default, so it must be called before the first receive). Never call esp_ieee802154_transmit*.
// NOT run on hardware yet: whether pausing the sniffer is enough for the radio to be handed over is untested.
#if HAS_154
struct ZbEvt { uint8_t len; int8_t rssi; uint8_t ch; uint8_t data[64]; };   // 64 bytes hold every header we read
static QueueHandle_t zbQ;
static volatile uint32_t zbDropped = 0;     // written by the radio interrupt only
static uint32_t zbFrames = 0, zbSliceAt = 0;
static ieee154::Nodes zbNodes; static ieee154::Hopper zbHop;
static bool zbUp = false;

// The driver calls this from its interrupt for every frame (it replaces the driver's empty default).
extern "C" void IRAM_ATTR esp_ieee802154_receive_done(uint8_t* frame, esp_ieee802154_frame_info_t* info) {
  uint8_t n = frame[0] & 0x7f;               // PHY length: includes the 2-byte checksum, which is not in the buffer
  n = n >= 2 ? n - 2 : 0;
  if (zbQ && n >= 3) {
    ZbEvt e; e.len = n < sizeof e.data ? n : sizeof e.data;
    memcpy(e.data, frame + 1, e.len); e.rssi = info->rssi; e.ch = info->channel;
    if (xQueueSendFromISR(zbQ, &e, nullptr) != pdTRUE) zbDropped = zbDropped + 1;
  }
  esp_ieee802154_receive_handle_done(frame); // hand the buffer back, or the driver runs out of them
}

static void zbSliceEnd() {
  if (!zbSlice) return;
  esp_ieee802154_sleep();
  zbSlice = false;
  esp_wifi_set_promiscuous(true);
#if SINGLE_BOARD
  NimBLEDevice::getScan()->start(0, false, true);
#endif
}
static void zbSliceBegin() {
#if SINGLE_BOARD
  NimBLEDevice::getScan()->stop();
#endif
  esp_wifi_set_promiscuous(false);
  zbSlice = true; zbSliceAt = millis();
  esp_ieee802154_set_channel(zbHop.next());
  esp_ieee802154_receive();
}
static bool zbStart() {
  if (!zbQ) zbQ = xQueueCreate(24, sizeof(ZbEvt));
  if (!zbQ || esp_ieee802154_enable() != ESP_OK) return false;
  esp_ieee802154_set_promiscuous(true);      // every frame, and no ACKs: see above
  esp_ieee802154_set_coordinator(false);
  esp_ieee802154_set_rx_when_idle(true);     // keep listening after each frame
  xQueueReset(zbQ);
  zbNodes = ieee154::Nodes(); zbHop = ieee154::Hopper(); zbFrames = 0; zbDropped = 0;
  zbSliceAt = millis(); zbUp = true;
  return true;
}
static void zbStop() {
  if (!zbUp) return;
  zbSliceEnd();
  esp_ieee802154_disable();
  zbUp = false;
}
static void zbTick() {
  if (!zbUp) return;
  uint32_t now = millis();
  if (zbSlice) { if (now - zbSliceAt >= ieee154::SLICE_MS) zbSliceEnd(); }
  else if (!locOn && now - zbSliceAt >= ieee154::EVERY_MS) zbSliceBegin();   // locate mode keeps the radio
  ZbEvt e; ieee154::Frame f;
  while (xQueueReceive(zbQ, &e, 0) == pdTRUE) {
    zbFrames++;
    if (!ieee154::parse(e.data, e.len, f)) continue;
    zbHop.heard(e.ch);
    const ieee154::Node& nd = zbNodes.see(f, e.rssi, e.ch, now);
    uint8_t k[6]; ieee154::key(f, k);
    if (!baseline::see(base, k, e.rssi, now, 1)) continue;   // one sighting is enough: we listen a quarter of the time
    JsonDocument b; b["sensor"] = "ieee802154"; b["category"] = "NEW_DEVICE";
    b["label"] = nd.proto == ieee154::ZIGBEE ? "New Zigbee device since the baseline"
               : nd.proto == ieee154::THREAD ? "New Thread device since the baseline" : "New 802.15.4 device since the baseline";
    b["confidence"]["tier"] = "sensor";
    JsonObject s = b["signal"].to<JsonObject>(); s["rssi_dbm"] = e.rssi; s["channel"] = e.ch; s["band_ghz"] = 2.4;
    JsonObject t = b["target"].to<JsonObject>(); char h[24];
    if (nd.hasPan) { snprintf(h, sizeof h, "%04x", nd.pan); t["pan_id"] = h; }
    if (nd.hasShort) { snprintf(h, sizeof h, "%04x", nd.a16); t["short_addr"] = h; }
    if (nd.hasExt) { snprintf(h, sizeof h, "%02x:%02x:%02x:%02x:%02x:%02x:%02x:%02x", nd.ext[0], nd.ext[1], nd.ext[2], nd.ext[3],
                              nd.ext[4], nd.ext[5], nd.ext[6], nd.ext[7]); t["eui64"] = h; }
    if (const char* pn = ieee154::protoName(nd.proto)) t["proto"] = pn;
    b["detail"] = "first heard after the baseline was learned; a quiet device that was already here can show up late";
    if (emitRecord(b)) alert("NEW_DEVICE", "NEW DEVICE");
  }
}
#endif

static void statusRecord(const char* label, const String& detail) {
  JsonDocument b; b["sensor"] = "system"; b["category"] = "STATUS"; b["label"] = label;
  if (detail.length()) b["detail"] = detail;
  emitRecord(b);
}
static void stopBaseline() {
  if (base.mode == baseline::OFF) return;
#if HAS_154
  zbStop();
#endif
  baseline::stop(base); baseOn = false; setSnifferFilter(locWifi);
  statusRecord("Baseline stopped", "");
  lastAlert = "Scanning...";
}
static void startBaseline() {
  portENTER_CRITICAL(&staMux); memset(staTab, 0, sizeof staTab); portEXIT_CRITICAL(&staMux);
  baseline::start(base, millis()); baseOn = true; setSnifferFilter(locWifi);
#if HAS_154
  if (!zbStart()) Con.println("#WARN 802.15.4 radio did not start: Zigbee/Thread devices will not be seen");
#endif
  statusRecord("Baseline started", "learning what is here for 3 minutes");
  lastAlert = "BASELINE: learning";
}
static void baselineTick() {
  if (base.mode == baseline::OFF) return;
  uint32_t now = millis();
  if (baseline::tick(base, now)) {
    String d = String(base.known.n) + " devices" + (base.known.full() ? " (table full: expect extra reports)" : "");
#if HAS_154
    if (zbUp) d += String(", ") + zbNodes.count() + " of them Zigbee/Thread on " + zbNodes.networks() + " networks";
#endif
    statusRecord("Baseline learned", d);
    lastAlert = "BASELINE: watching";
  }
  static uint32_t last = 0, window = 0;
  if (now - last < 10000) return;
  last = now; window++;
  static Sta snap[STA_N];
  portENTER_CRITICAL(&staMux); memcpy(snap, staTab, sizeof snap); memset(staTab, 0, sizeof staTab); portEXIT_CRITICAL(&staMux);
  for (const Sta& s : snap) {
    if (!s.frames) continue;
    baseSee(s.mac, s.rssi, "wifi", s.ch, nullptr);
    // Experimental: a camera maker's device sending a steady stream. Two busy 10 s windows in a row.
    sig::Hit hits[8]; int n = sig::matchWifi(s.mac, "", hits, 8), cam = -1;
    for (int i = 0; i < n; i++) if (hits[i].cat == sig::CAT_CAMERA) cam = i;
    if (cam < 0 || cfg::ignored(S, s.mac) || !streams.see(s.mac, s.frames, s.bytes, window) || !cooled(s.mac, 0xFFF9, 600000)) continue;
    JsonDocument b; b["sensor"] = "wifi"; b["category"] = "CAMERA";
    const char* label = sig::labelOf(hits[cam].id); if (label) b["label"] = label;
    JsonObject c = b["confidence"].to<JsonObject>(); c["weight"] = hits[cam].weight; c["tier"] = "alert";
    JsonObject so = b["signal"].to<JsonObject>(); so["rssi_dbm"] = s.rssi; so["channel"] = s.ch; so["band_ghz"] = s.ch > 14 ? 5 : 2.4;
    char ms[18]; macStr(s.mac, ms); b["target"]["mac"] = ms;
    char sid[12]; snprintf(sid, sizeof sid, "sig%04u", hits[cam].id); b["signature"]["id"] = sid; b["signature"]["count"] = n;
    b["detail"] = "steady stream of data while in baseline mode (experimental: may be wrong)";
    if (emitRecord(b)) { rememberTarget(s.mac, false, s.ch); alert("CAMERA", label ? label : "CAMERA STREAMING"); }
  }
}

static void drainWifi() {
  WifiEvt e; sig::Hit hits[8];
  while (xQueueReceive(wifiQ, &e, 0) == pdTRUE) {
    if (e.kind == 3) { if (locOn) locate::feed(loc, e.rssi, millis()); continue; }
    if (e.kind == 1) {                       // deauth/disassoc burst: >= 20 in 2 s against ONE network
      if (deauths.see(e.bssid, millis()) && cooled(e.bssid, 0xFFFE, 60000)) {
        JsonDocument b; b["sensor"] = "wifi"; b["category"] = "DEAUTH"; b["label"] = "Deauthentication burst";
        b["confidence"]["tier"] = "sensor"; b["signal"]["rssi_dbm"] = e.rssi; b["signal"]["channel"] = e.ch;
        char ms[18]; macStr(e.bssid, ms); b["target"]["mac"] = ms;       // the network under attack
        b["detail"] = "20+ deauth/disassoc frames in 2 s for one network";
        if (emitRecord(b)) alert("DEAUTH", "DEAUTH ATTACK");
      }
      continue;
    }
    if (e.kind == 2) {
      if (cooled(e.mac, 0xFFFD)) {
        JsonDocument b; b["sensor"] = "wifi"; b["category"] = "DRONE"; b["label"] = "Drone Remote ID (Wi-Fi beacon)";
        b["confidence"]["tier"] = "alert"; b["signal"]["rssi_dbm"] = e.rssi; b["signal"]["channel"] = e.ch;
        char ms[18]; macStr(e.mac, ms); b["target"]["mac"] = ms;
        if (emitRecord(b)) alert("DRONE", "DRONE");
      }
      continue;
    }
    if (e.flags & 2) {                       // an access point speaking: evil twin, beacon flood
      const uint8_t* open = nullptr;
      if (twins.see(e.ssid, e.bssid, e.flags & 1, millis(), &open) && cooled(open, 0xFFFC, 600000))
        rogueRecord("Same network name, open and secured", open, e, "possible evil twin: one access point with this name has no password");
      if (beaconFlood.see(e.bssid, millis()) && cooled(ZERO_MAC, 0xFFFB, 60000))
        rogueRecord("Beacon flood", nullptr, e, "30+ new made-up access points in 2 s");
    }
    // Baseline: everything that transmits, except phones' throwaway probe addresses
    if (!((e.flags & 4) && anomaly::localMac(e.mac))) baseSee(e.mac, e.rssi, "wifi", e.ch, nullptr);
    int n = sig::matchWifi(e.mac, e.ssid, hits, 8);
    Obs o{"wifi", e.mac, e.rssi, e.ch, e.ssid, nullptr, -1, nullptr, 0, nullptr, 0, nullptr,
          (e.flags & 2) != 0, (e.flags & 4) && anomaly::localMac(e.mac)};
    handleHits(o, hits, n);
  }
}

// ===================================================================== BLE (single-board tiers)
#if SINGLE_BOARD
// NimBLE 2.x: 16-bit UUID value from its little-endian bytes
static inline uint16_t uuid16(const NimBLEUUID& u) { const uint8_t* v = u.getValue(); return v[0] | (v[1] << 8); }

// NimBLE calls onResult on its host task, but seen[], follows[], the log and the alert outputs belong to the
// main loop. So the callback only copies the advertisement into a BleEvt and queues it; drainBle() (main loop)
// runs the matcher and handleHits(). Same pattern as the Wi-Fi sniffer.
//
// Sizes: a legacy advertisement is at most 31 bytes in total, so a name of 31 chars, 31 bytes of manufacturer
// data and 29 of service data hold any of them whole (longer fields could only come from extended advertising
// and are cut). 128-bit UUIDs are kept as 16 raw bytes, not 37-char strings. That makes one event 186 bytes;
// 32 of them = about 6 KB of heap (the Wi-Fi queue is about 3 KB), and covers roughly a 300 ms stall of the main
// loop (buzzer alert, SD write) at 100 advertisements a second. When full, new ones are dropped and counted.
struct BleEvt {
  uint8_t mac[6]; int8_t rssi;
  uint8_t flags;                             // bit 0: random address, bit 1: has 16-bit-UUID service data
  uint8_t n16, n128, mfrLen, svcLen;
  uint16_t svcUuid; uint16_t u16[8];
  uint8_t u128[4][16];                       // NimBLE byte order (little-endian)
  char name[32]; uint8_t mfr[31]; uint8_t svc[29];
};
static_assert(sizeof(BleEvt) <= 192, "BleEvt grew: check the queue's RAM use");
static const int BLE_Q_LEN = 32;
static QueueHandle_t bleQ;
static volatile uint32_t bleDropped = 0;     // written by the NimBLE task only; 'status' reports it

class BleCb : public NimBLEScanCallbacks {
  void onResult(const NimBLEAdvertisedDevice* d) override {
    if (d->getRSSI() < sig::MIN_RSSI) return;                  // handleHits() would drop it anyway
    BleEvt e{};
    NimBLEAddress addr = d->getAddress(); const uint8_t* a = addr.getVal();
    for (int i = 0; i < 6; i++) e.mac[i] = a[5 - i];           // NimBLE stores little-endian
    e.rssi = d->getRSSI();
    // NimBLE address types: 0 public, 1 random, 2/3 public/random identity: the low bit says random
    if (addr.getType() & 1) e.flags |= 1;
    strncpy(e.name, d->getName().c_str(), sizeof e.name - 1);
    std::string md = d->getManufacturerData();
    if (md.size() >= 2) { e.mfrLen = min(md.size(), sizeof e.mfr); memcpy(e.mfr, md.data(), e.mfrLen); }
    for (int i = 0; i < d->getServiceUUIDCount(); i++) {
      NimBLEUUID u = d->getServiceUUID(i);
      if (u.bitSize() == 16 && e.n16 < 8) e.u16[e.n16++] = uuid16(u);
      else if (u.bitSize() == 128 && e.n128 < 4) memcpy(e.u128[e.n128++], u.getValue(), 16);
    }
    if (d->getServiceDataCount() > 0) {
      NimBLEUUID su = d->getServiceDataUUID(0);
      if (su.bitSize() == 16) { std::string sd = d->getServiceData(0); e.flags |= 2; e.svcUuid = uuid16(su);
                                e.svcLen = min(sd.size(), sizeof e.svc); memcpy(e.svc, sd.data(), e.svcLen); }
    }
    if (xQueueSend(bleQ, &e, 0) != pdTRUE) bleDropped = bleDropped + 1;   // never block the BLE host task
  }
} bleCb;

static void drainBle() {
  BleEvt e; sig::Hit hits[8];
  while (xQueueReceive(bleQ, &e, 0) == pdTRUE) {
    sig::BleAdv adv; adv.mac = e.mac; adv.name = e.name;
    int mfr = -1;
    if (e.mfrLen >= 2) { adv.hasMfr = true; adv.mfrId = e.mfr[0] | (e.mfr[1] << 8); mfr = adv.mfrId;
                         adv.mfrData = e.mfr; adv.mfrLen = e.mfrLen; }
    std::string u128s[4]; const char* u128p[4];
    for (int i = 0; i < e.n128; i++) { u128s[i] = NimBLEUUID(e.u128[i], 16).toString(); u128p[i] = u128s[i].c_str(); }
    adv.uuid16 = e.u16; adv.n16 = e.n16; adv.uuid128 = u128p; adv.n128 = e.n128;
    if (e.flags & 2) { adv.svcDataUuid = e.svcUuid; adv.svcData = e.svc; adv.svcLen = e.svcLen; }
    if (locOn && locBle && !memcmp(e.mac, locMac, 6)) locate::feed(loc, e.rssi, millis());
    if ((e.flags & 1) && anomaly::pairingAdvert(adv.hasMfr, adv.mfrId, e.mfr, e.mfrLen, e.flags & 2, e.svcUuid) &&
        bleFlood.see(e.mac, millis()) && cooled(ZERO_MAC, 0xFFFA, 60000) &&
        sensorRecord("ble", "BLE_FLOOD", "Bluetooth advertising flood", e.rssi, "25+ pairing pop-up adverts from new addresses in 5 s"))
      alert("BLE_FLOOD", "BLE FLOOD");
    if (!(e.flags & 1)) baseSee(e.mac, e.rssi, "ble", 0, "public");   // random addresses change: they'd all look new
    int n = sig::matchBle(adv, hits, 8);
    Obs o{"ble", e.mac, e.rssi, 0, nullptr, e.name, mfr, e.u16, e.n16, u128p, e.n128, (e.flags & 1) ? "random" : "public"};
    handleHits(o, hits, n);
  }
}

static void startBle() {
  bleQ = xQueueCreate(BLE_Q_LEN, sizeof(BleEvt));   // before the scan starts: the callback uses it
  NimBLEDevice::init("");
  NimBLEScan* s = NimBLEDevice::getScan();
  s->setScanCallbacks(&bleCb, true);       // want duplicates: the follow gate counts sightings
  s->setActiveScan(false);                 // passive: we never send scan requests
  s->setInterval(160); s->setWindow(80);   // ~50% duty, leaves airtime for Wi-Fi (coexistence)
  s->start(0, false, true);
}
#endif

#if HAS_BLE_LINK
// ===================================================================== Bluetooth phone link (iPhone)
// A web page on an iPhone can't reach USB, so a phone can use the device over Bluetooth LE instead, with the very
// same lines as USB (JSON commands in; records, "#ALERT", "#CFG" out). Off unless the owner turns it on
// (settings "bluetooth"). It is a link to the owner's phone, not a detection mode: the device's own BLE scan
// stays passive. Layout = the Nordic UART Service, which many gadgets use, so the advertisement says little: no
// name, only that service. Every use needs pairing with the six-digit PIN from the setup page (LE Secure
// Connections, passkey entry: the phone types it, nobody nearby can join without it); until a phone is paired,
// the device takes no command from it and sends it nothing. It still advertises while no phone is connected, so
// anyone scanning can see that something is there (its address is the board's own, fixed one).
static const char* NUS_SVC = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E";
static const char* NUS_RX  = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E";   // phone -> device (write)
static const char* NUS_TX  = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E";   // device -> phone (notify)
constexpr uint16_t NO_CONN = 0xFFFF;                 // BLE_HS_CONN_HANDLE_NONE
static NimBLEServer* bleSrv = nullptr;
static NimBLECharacteristic* bleTx = nullptr;
static StreamBufferHandle_t bleIn = nullptr;         // phone's bytes, NimBLE task -> main loop
static volatile uint16_t bleConn = NO_CONN, bleMtu = 23;
static volatile bool bleAuth = false, bleSub = false, bleDirty = false, bleKick = false;
static volatile uint32_t bleConnAt = 0;
static uint32_t blePinUsed = 0;                      // the PIN pairings were made with: a new one forgets them

class BleSrvCb : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer* s, NimBLEConnInfo& c) override {
    bleConn = c.getConnHandle(); bleAuth = false; bleSub = false; bleReady = false; bleConnAt = millis(); bleMtu = 23;
    NimBLEDevice::startSecurity(c.getConnHandle());  // pair (or use the saved pairing) at once: the phone asks for the PIN
    s->updateConnParams(c.getConnHandle(), 24, 48, 0, 400);   // 30-60 ms, 4 s timeout: light on the shared radio
  }
  void onDisconnect(NimBLEServer*, NimBLEConnInfo&, int) override {
    bleConn = NO_CONN; bleAuth = false; bleSub = false; bleReady = false;
  }
  void onMTUChange(uint16_t m, NimBLEConnInfo&) override { bleMtu = m; }
  uint32_t onPassKeyDisplay() override { return S.blePin; }
  void onAuthenticationComplete(NimBLEConnInfo& c) override {
    bleAuth = c.isEncrypted() && c.isAuthenticated();   // "Just Works" pairing is not enough: it needs the PIN
    if (!bleAuth) bleKick = true;
    bleReady = bleAuth && bleSub;
  }
};
class BleChrCb : public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic* ch, NimBLEConnInfo& c) override {
    if (!c.isEncrypted() || !c.isAuthenticated() || !bleIn) return;
    NimBLEAttValue v = ch->getValue();
    xStreamBufferSend(bleIn, v.data(), v.size(), 0);   // full (main loop far behind): the bytes are lost, like a bad line
  }
  void onSubscribe(NimBLECharacteristic*, NimBLEConnInfo&, uint16_t sub) override {
    bleSub = sub & 1; bleReady = bleAuth && bleSub;
  }
};
static BleSrvCb bleSrvCb; static BleChrCb bleChrCb;

// A link that is on needs a PIN. Called before settings are saved, so the reply that turned it on shows the PIN.
static void bleEnsurePin() { if (S.bluetooth && !linkq::pinOk(S.blePin)) S.blePin = linkq::pinFrom(esp_random()); }

static void bleApply() {                             // after a settings change (deferred: the reply goes out first)
  bleDirty = false;
  if (S.bluetooth && !bleSrv) {
    bleIn = xStreamBufferCreate(4096, 1);
    NimBLEDevice::setDeviceName("Spy Spotter");      // shown in the phone's pairing prompt (read after connecting)
    NimBLEDevice::setSecurityAuth(true, true, true); // bond, MITM protection (PIN), LE Secure Connections
    NimBLEDevice::setSecurityIOCap(BLE_HS_IO_DISPLAY_ONLY);   // "displays" the PIN: the phone types it in
    NimBLEDevice::setMTU(247);
    bleSrv = NimBLEDevice::createServer();
    bleSrv->setCallbacks(&bleSrvCb);
    bleSrv->advertiseOnDisconnect(false);            // bleTick() decides (not while the link is off)
    NimBLEService* svc = bleSrv->createService(NUS_SVC);
    NimBLECharacteristic* rx = svc->createCharacteristic(NUS_RX,
        NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_NR | NIMBLE_PROPERTY::WRITE_ENC | NIMBLE_PROPERTY::WRITE_AUTHEN);
    rx->setCallbacks(&bleChrCb);
    bleTx = svc->createCharacteristic(NUS_TX, NIMBLE_PROPERTY::NOTIFY);
    bleTx->setCallbacks(&bleChrCb);
    bleSrv->start();                                 // starts the service too
    NimBLEAdvertising* a = NimBLEDevice::getAdvertising();
    a->addServiceUUID(NUS_SVC); a->enableScanResponse(false);
    a->setMinInterval(800); a->setMaxInterval(1000);   // 0.5-0.625 s: found within a few seconds, little airtime
  }
  if (S.bluetooth) NimBLEDevice::setSecurityPasskey(S.blePin);
  if (bleSrv && (!S.bluetooth || (blePinUsed && blePinUsed != S.blePin))) {   // off, or a new PIN: drop the phone
    NimBLEDevice::getAdvertising()->stop();
    if (bleConn != NO_CONN) bleSrv->disconnect(bleConn);
  }
  if (!S.bluetooth || (blePinUsed && blePinUsed != S.blePin)) NimBLEDevice::deleteAllBonds();   // pair again
  blePinUsed = S.bluetooth ? S.blePin : 0;
}

static void bleTick() {
  static uint32_t dirtyAt = 0;
  if (bleDirty) { if (!dirtyAt) dirtyAt = millis(); if (millis() - dirtyAt > 300) { dirtyAt = 0; bleApply(); } }
  if (!bleSrv) return;
  uint16_t c = bleConn;
  if (c != NO_CONN && (bleKick || (!bleAuth && millis() - bleConnAt > 60000))) {   // no PIN in a minute: let go
    bleKick = false; bleSrv->disconnect(c); return;
  }
  if (c == NO_CONN) {
    bleOut.clear();
    if (S.bluetooth && !NimBLEDevice::getAdvertising()->isAdvertising()) NimBLEDevice::getAdvertising()->start();
    return;
  }
  if (!bleReady) return;
  static char piece[244];
  size_t max = bleMtu > 3 ? bleMtu - 3 : 20; if (max > sizeof piece) max = sizeof piece;
  for (int i = 0; i < 8 && bleOut.used; i++) {       // a few per loop; a full Bluetooth buffer = next loop
    size_t n = bleOut.peek(piece, max);
    if (!bleTx->notify((const uint8_t*)piece, n, c)) break;
    bleOut.pop(n);
  }
}
#endif

// ===================================================================== link from the bridge
// ===================================================================== signature updates (lib/signatures/sigbundle.h)
// A signatures.bin on the SD card (Mini: in flash), or sent over USB, replaces the built-in tables if it is
// signed by the project's key (sigkey.h), fits this firmware and is newer. Pro/Sweep pass it on to the bridge.
static uint8_t* sigBlob = nullptr; static size_t sigLen = 0;     // the bundle in use: the tables point into it
static sigb::Loaded sigLoaded;
static uint8_t* sigUp = nullptr; static size_t sigUpSize = 0, sigUpOff = 0;   // a USB upload in progress
[[maybe_unused]] static String sigBridge = "";

#if HAS_LINK
// To the bridge, one piece per acknowledgement (it can be busy for seconds talking to Rayhunter):
//   SIG,BEGIN,<size>,<version>  ->  SIG,A,0 | SIG,OK,<version> (already has it) | SIG,ERR,<why>
//   SIG,D,<offset>,<base64>     ->  SIG,A,<next offset> | SIG,OK,<version> | SIG,ERR,<why>
static bool sigTxOn = false; static uint32_t sigTxAt = 0; static uint8_t sigTxTries = 0;
static void sigTxBegin() { Link.printf("SIG,BEGIN,%u,%lu\n", (unsigned)sigLen, (unsigned long)sigLoaded.t.version); sigTxAt = millis(); }
static void sigTxStart() { if (!sigBlob) return; sigTxOn = true; sigTxTries = 0; sigBridge = "sending"; sigTxBegin(); }
static void sigTxChunk(size_t off) {
  if (!sigTxOn || !sigBlob || off >= sigLen) return;
  size_t n = min((size_t)384, sigLen - off);
  char b64[sodium_base64_ENCODED_LEN(384, sodium_base64_VARIANT_ORIGINAL)];
  sodium_bin2base64(b64, sizeof b64, sigBlob + off, n, sodium_base64_VARIANT_ORIGINAL);
  Link.printf("SIG,D,%u,%s\n", (unsigned)off, b64); sigTxAt = millis();
}
static void sigTxTick() {
  if (!sigTxOn || millis() - sigTxAt < 4000) return;
  if (++sigTxTries < 3) sigTxBegin(); else { sigTxOn = false; sigBridge = "no answer from the bridge"; }
}
#endif

// Use this bundle from now on. nullptr = done (and 'blob' now belongs to us), else why not.
static const char* sigActivate(uint8_t* blob, size_t n) {
  const char* err = sigb::verify(blob, n, SIG_PUBKEY, sig::SIG_VERSION);
  sigb::Loaded l;
  if (!err) err = sigb::load(blob, n, l);
  if (err) return err;
  sig::use(nullptr);                         // matching only runs in the main loop: nothing is using the old tables
  sigb::release(sigLoaded); free(sigBlob);
  sigLoaded = l; sigBlob = blob; sigLen = n;
  sig::use(&sigLoaded.t);
  return nullptr;
}
static void sigDeactivate() { sig::use(nullptr); sigb::release(sigLoaded); free(sigBlob); sigBlob = nullptr; sigLen = 0; }

static bool sigFileWrite(const uint8_t* b, size_t n) {
#if HAS_SD
  if (!sdOk) return false;
  SD.remove("/signatures.bin");
  File f = SD.open("/signatures.bin", FILE_WRITE);
#else
  File f = LittleFS.open("/signatures.bin", "w");
#endif
  if (!f) return false;
  bool ok = f.write(b, n) == n; f.close();
  return ok;
}
static void sigFileRemove() {
#if HAS_SD
  if (sdOk) SD.remove("/signatures.bin");
#else
  LittleFS.remove("/signatures.bin");
#endif
}
static void loadSignatures() {              // at boot, once the crypto library is up
#if HAS_SD
  if (!sdOk || !SD.exists("/signatures.bin")) return;
  File f = SD.open("/signatures.bin");
#else
  if (!LittleFS.exists("/signatures.bin")) return;
  File f = LittleFS.open("/signatures.bin", "r");
#endif
  if (!f) return;
  size_t n = f.size(); uint8_t* b = (n >= 100 && n <= sigb::MAX_SIZE) ? (uint8_t*)malloc(n) : nullptr;
  const char* err = !b ? "wrong size, or no memory" : (f.read(b, n) == (int)n ? sigActivate(b, n) : "could not read it");
  f.close();
  if (err) { free(b); Con.printf("#WARN signatures.bin not used (%s): built-in signatures stay\n", err); }
}
static void sigInfo(JsonObject o) {
  const sig::Tables& t = sig::tables();
  o["version"] = t.version; o["bundle"] = sigBlob != nullptr; o["count"] = t.nLabels; o["built_in"] = sig::SIG_VERSION;
  o["updates"] = sigb::keyPinned(SIG_PUBKEY);          // false: this build takes no bundles
#if HAS_LINK
  if (sigBlob) o["bridge"] = sigBridge;
#endif
}

static JsonDocument selfTest;               // filled at boot and a few seconds later; 'status' reports it

#if HAS_LINK
static uint32_t bridgeDropped = 0;           // DROP,<count> from the bridge: BLE detections its queue lost

static void handleLink() {
  static String buf;
  while (Link.available()) {
    char c = Link.read();
    if (c != '\n') { if (buf.length() < proto::MAX_LINE) buf += c; continue; }
    String l = buf; buf = "";
    lastLinkMs = millis();
#ifdef HAS_UPLOAD
    if (l.startsWith("UP,")) { upLink(l); continue; }
#endif
    if (l.startsWith("CFG?")) { bridgeDropped = 0; pushSettingsToBridge(); sigTxStart(); continue; }   // bridge booted after us
    if (l.startsWith("SIG,A,")) { sigTxChunk(l.substring(6).toInt()); continue; }
    if (l.startsWith("SIG,OK,")) { sigTxOn = false; sigBridge = "version " + l.substring(7); sigBridge.trim(); continue; }
    if (l.startsWith("SIG,ERR,")) { sigTxOn = false; sigBridge = l.substring(8); sigBridge.trim(); continue; }
    if (l.startsWith("DET,")) {               // partial SSDF record from the bridge
      JsonDocument b;
      if (deserializeJson(b, l.c_str() + 4)) continue;
      const char* cat = b["category"] | "OTHER";
      const char* label = b["label"] | cat;
      uint8_t m[6]; bool hasMac = cfg::parseMac(b["target"]["mac"] | "", m);
      if (hasMac && cfg::ignored(S, m)) continue;
      if (!strcmp(cat, "DEVICE")) { emitRecord(b); continue; }   // every other device: logged, never an alert
      if (emitRecord(b)) { if (hasMac) rememberTarget(m, !strcmp(b["sensor"] | "", "ble"), 0); alert(cat, label); }
    } else if (l.startsWith("RSSI,")) {       // locate mode: the bridge heard the BLE target
      if (locOn && locBle) locate::feed(loc, l.substring(5).toInt(), millis());
    } else if (l.startsWith("LOCBTN")) {      // Sweep: long press on the bridge's button
      toggleLocate();
    } else if (l.startsWith("ST,")) {         // the bridge's part of the self-test
      JsonDocument t;
      if (!deserializeJson(t, l.c_str() + 3)) selfTest["bridge_parts"].set(t.as<JsonObjectConst>());
    } else if (l.startsWith("DROP,")) {
      bridgeDropped = strtoul(l.c_str() + 5, nullptr, 10);
    } else if (l.startsWith("RH,")) {
      String s = l.substring(3); int c2 = s.indexOf(','); rhStatus = c2 > 0 ? s.substring(0, c2) : s;
    } else if (l.startsWith("SWEEP,")) {
      sweepMode = l.endsWith("ON"); lastAlert = sweepMode ? "SWEEP MODE" : "Scanning...";
    } else if (l.startsWith("RF,")) {
      lastAlert = "RF " + l.substring(3) + " dBm";
    }
  }
}
#endif

// ===================================================================== sub-GHz sweep (Sweep tier)
#if HAS_SUBGHZ
static void subGhzSweep() {     // RECEIVE ONLY: set RX, read RSSI. Never call any Send function.
  static uint32_t last = 0;
  if (!sweepMode || millis() - last < 500) return;
  last = millis();
  static const float F[] = {315.0, 433.92, 868.3, 915.0};
  float bestF = 0; int best = -200;
  for (float f : F) { ELECHOUSE_cc1101.setMHZ(f); ELECHOUSE_cc1101.SetRx(); delay(5);
                      int r = ELECHOUSE_cc1101.getRssi(); if (r > best) { best = r; bestF = f; } }
  if (best > -60) {
    JsonDocument b; b["sensor"] = "subghz"; b["category"] = "SUBGHZ_TX"; b["label"] = "Sub-GHz transmitter nearby";
    b["confidence"]["tier"] = "sensor"; b["signal"]["rssi_dbm"] = best; b["signal"]["freq_mhz"] = bestF;
    emitRecord(b);
  }
  lastAlert = String("SUB ") + String(bestF, 0) + " " + best + "dBm";
}
#endif

// ===================================================================== display
static void drawStatus() {
  static uint32_t last = 0;
  if (millis() - last < 1000) return;
  last = millis();
#if HAS_OLED
  if (S.screen) {
  oled.clearDisplay(); oled.setTextColor(SSD1306_WHITE); oled.setTextSize(1);
  oled.setCursor(0, 0);  oled.print(lastAlert.substring(0, 21));
  oled.setCursor(0, 16);
  #if HAS_GPS
  oled.printf("GPS %d sat", gps.satellites.isValid() ? (int)gps.satellites.value() : 0);
  #endif
  oled.setCursor(0, 32);
  #if HAS_LINK
  oled.print("RAYHUNTER "); oled.print(rhStatus == "NOCFG" ? "SET UP" : rhStatus);
  #else
  oled.print(muted || S.silent ? "silent" : TIER_NAME);
  #endif
  oled.setCursor(0, 48); oled.printf("log #%lu", (unsigned long)seq);
  oled.display();
  }
#endif
#if HAS_LINK && HAS_GPS
  if (gps.location.isValid()) Link.printf("GPS,%.6f,%.6f,%lu\n", gps.location.lat(), gps.location.lng(), 0UL);
#endif
}

// ===================================================================== known sites (lib/common/sites.h)
// sites.bin on the SD card (spy sites): mapped cameras. Near one, the device says so even if the radio
// hears nothing. Alert only: no record is written, so a pass by a known camera never reaches any export.
#if HAS_SD && HAS_GPS
static File sitesFd; static sites::File sitesDb; static sites::Armed sitesArmed;
static bool sitesRead(void*, uint32_t off, uint8_t* buf, uint32_t n) { return sitesFd.seek(off) && sitesFd.read(buf, n) == (int)n; }
static uint32_t knownSites() { return sitesDb.count; }
static void openSites() {
  if (!sdOk || !SD.exists("/sites.bin")) return;
  sitesFd = SD.open("/sites.bin");
  if (sitesFd && !sites::open(sitesDb, sitesRead, nullptr, sitesFd.size())) {
    Con.println("#WARN sites.bin is not a valid sites file (make it with: spy sites)"); sitesFd.close();
  }
}
static void checkSites() {
  static uint32_t last = 0;
  if (!S.sites || !sitesDb.count || millis() - last < 1000) return;
  last = millis();
  int32_t la, lo; if (!fixNow(la, lo)) return;
  sites::Row r; float d = 0;
  if (!sites::check(sitesDb, sitesArmed, la, lo, S.siteRadius, r, d)) return;
  const char* cat = r.cat < cfg::NUM_CATS ? cfg::CATS[r.cat] : "OTHER";
  char t[28]; snprintf(t, sizeof t, "MAPPED %s %dm", cat, (int)d);
  alert(cat, t, true);
}
#endif

// ===================================================================== self-test
// Boot checks what answers straight away; a few seconds later the GPS and the bridge have had time to
// speak. One STATUS record carries the result, the screen and lights show it, 'status' reports it.
#if HAS_SD
static bool sdWriteTest() {
  File f = SD.open("/selftest.tmp", FILE_WRITE);
  if (!f) return false;
  f.print("ok"); f.close();
  f = SD.open("/selftest.tmp");
  bool ok = f && f.read() == 'o';
  if (f) f.close();
  SD.remove("/selftest.tmp");
  return ok;
}
#endif
static void selfTestReport() {
  static bool done = false;
  if (done || millis() < 6000) return;
  done = true;
#if HAS_GPS
  selfTest["gps"] = gps.charsProcessed() > 0;          // any bytes at all: wiring. (Wrong baud shows in 'status'.)
#endif
#if HAS_LINK
  selfTest["bridge"] = lastLinkMs != 0;
#endif
  String bad;
  for (JsonPair kv : selfTest.as<JsonObject>()) {
    if (kv.value().is<bool>() && !kv.value().as<bool>()) { bad += ' '; bad += kv.key().c_str(); }
    if (kv.value().is<JsonObject>())
      for (JsonPair bk : kv.value().as<JsonObject>())
        if (bk.value().is<bool>() && !bk.value().as<bool>()) { bad += " bridge-"; bad += bk.key().c_str(); }
  }
  selfTest["ok"] = bad.length() == 0;
  JsonDocument b; b["sensor"] = "system"; b["category"] = "STATUS"; b["label"] = "Self-test";
  b["detail"] = bad.length() ? "failed:" + bad : String("ok");
  emitRecord(b);
  if (bad.length()) { Con.println("#WARN self-test failed:" + bad); lastAlert = "CHECK:" + bad; }
  showLeds(bad.length() ? 0xFF0000 : 0x00C040, NUM_LEDS, 1500);
#ifdef HAS_USER_LED
  blink::show(blk, bad.length() ? blink::FAIL : blink::OK, millis());   // on 1.5 s, or 3 s of fast flashing
#endif
}

// ===================================================================== configuration (docs/SETUP.md)
// USB commands are one JSON object per line, e.g. {"cmd":"get"}; replies are one line "#CFG {...}".
// Lines starting with '#' are ignored by every SSDF reader, so a log capture never picks these up.

static void reply(JsonDocument& d) { Con.print("#CFG "); serializeJson(d, Con); Con.println(); }

#if HAS_LINK
static void pushSettingsToBridge() {        // secrets go over the internal UART only, never over USB
  JsonDocument d; cfg::toLinkJson(S, d.to<JsonObject>());
  Link.print("CFG,"); serializeJson(d, Link); Link.println();
}
#endif

#if HAS_GPS
static uint32_t gpsBaud() { return S.gpsBaud ? S.gpsBaud : GPS_BAUD; }

#if defined(PIN_BAT_ADC)
// Battery voltage through the board's divider (FireBeetle: IO1 = battery / 2). Under ~2.5 V at the pin's far
// side means no battery is plugged in (USB only). Uncalibrated: the ADC's own curve, +-~50 mV.
static int readBatteryMv() {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) sum += analogReadMilliVolts(PIN_BAT_ADC);
  return (int)(sum / 8) * BAT_DIVIDER;
}
#endif
#endif

// Settings as the USB side sees them, plus the contributor account's public id (never its key).
static void settingsJson(JsonObject o) {
  cfg::toJson(S, o, HAS_LINK);
  uint8_t seed[32]; char id[17];
  if (S.contribSeed[0] && seclog::unb64(S.contribSeed, seed, 32) && upl::accountIdFromSeed(seed, id)) o["contrib_id"] = id;
  sodium_memzero(seed, sizeof seed);
}

static void applySettingsLive() {
#ifdef HAS_UPLOAD
  if (!S.contribSeed[0]) upDropQueue();
#endif
#ifdef SCANNER_LEDS
  leds.setBrightness(S.brightness);
  if (!S.leds) leds.clear();
  leds.show();
#endif
#ifdef HAS_USER_LED
  if (!S.leds) { bool l = blk.locate; blink::clear(blk); blk.locate = l; }   // lights off: forget pending reminders
#endif
#if HAS_OLED
  oled.ssd1306_command(S.screen ? SSD1306_DISPLAYON : SSD1306_DISPLAYOFF);
#endif
#if HAS_GPS
  GpsSerial.updateBaudRate(gpsBaud());
#endif
#if HAS_LINK
  pushSettingsToBridge();
#endif
  startSealing();
}

// The device's own signing key (Ed25519 seed in its own NVS space, so "reset settings" keeps it), then
// sealing. Call once the radio is up: the random generator needs it.
static void initSecurity() {
  if (sodium_init() < 0) { Con.println("#WARN crypto did not start: no signed anchors, no sealing"); return; }
  Preferences p; uint8_t seed[32];
  if (p.begin("spykey", false)) {
    if (p.getBytesLength("seed") == 32) p.getBytes("seed", seed, 32);
    else { randombytes_buf(seed, sizeof seed); p.putBytes("seed", seed, 32); }
    p.end();
    seclog::signerFromSeed(signer, seed); sodium_memzero(seed, sizeof seed);
  }
  startSealing();
  if (S.sealLog) selfTest["seal"] = sealer.on;
}
static void logAnchor() { statusRecord("Log anchor", ""); }

static void handleConfig(const char* line) {
  JsonDocument in, out;
  if (deserializeJson(in, line)) { out["ok"] = false; out["error"] = "not valid JSON"; reply(out); return; }
  const char* cmd = in["cmd"] | "";
  out["cmd"] = cmd;
  if (!strcmp(cmd, "hello")) {
    out["ok"] = true; out["product"] = "Spy Spotter"; out["board"] = "scanner"; out["tier"] = TIER_NAME;
    out["firmware"] = FW_VERSION; out["ssdf"] = "1.5"; out["configured"] = cfg::configured(S);
    if (signer.ok) { char k[seclog::KEY_B64]; seclog::b64(signer.pk, sizeof signer.pk, k, sizeof k); out["pubkey"] = k; }   // signs log anchors
    JsonObject has = out["has"].to<JsonObject>();
    has["gps"] = (bool)HAS_GPS; has["sd"] = (bool)HAS_SD; has["screen"] = (bool)HAS_OLED;
    has["bridge"] = (bool)HAS_LINK; has["rayhunter"] = (bool)HAS_RAYHUNTER; has["subghz"] = (bool)HAS_SUBGHZ;
    has["leds"] = true;                      // every tier (Sweep's are on the bridge)
    has["sites"] = (bool)(HAS_GPS && HAS_SD); has["locate"] = true; has["locate_pick"] = true; has["baseline"] = true; has["seal"] = true;
    has["sigs"] = sigb::keyPinned(SIG_PUBKEY);           // signature updates without reflashing
    has["ieee154"] = (bool)HAS_154;          // baseline mode also hears Zigbee / Thread
    has["bluetooth"] = (bool)HAS_BLE_LINK;   // a paired phone can use it over Bluetooth LE (settings "bluetooth")
    has["hostfix"] = !HAS_GPS;               // takes position and clock from the host: {"cmd":"fix"}
#ifdef HAS_UPLOAD
    has["upload"] = true;                    // the bridge uploads over the owner's Wi-Fi (private log, contributor finds)
#else
    has["upload"] = false;
#endif
#if defined(PIN_BAT_ADC)
    has["battery"] = true;                   // 'status' reports battery_mv
#else
    has["battery"] = false;
#endif
#if HAS_BUZZER || defined(TIER_PRO)
    has["vibrate"] = true;                   // buzzer pin (Mini, Logger) or the bridge's D10 (Pro)
#else
    has["vibrate"] = false;                  // Sweep: no free pin until the carrier board
#endif
#if defined(HAS_AUDIO)
    has["sound"] = "speaker";
#elif defined(HAS_BUZZER)
    has["sound"] = "buzzer";
#endif
#if HAS_GPS
    out["gps_default_baud"] = GPS_BAUD;
#endif
    JsonArray cats = out["categories"].to<JsonArray>(); for (auto c : cfg::CATS) cats.add(c);
  } else if (!strcmp(cmd, "get")) {
    out["ok"] = true; settingsJson(out["settings"].to<JsonObject>());
  } else if (!strcmp(cmd, "set")) {
    if (!in["settings"].is<JsonObjectConst>()) { out["ok"] = false; out["error"] = "missing settings"; reply(out); return; }
    const char* err = cfg::apply(S, in["settings"].as<JsonObjectConst>());
    if (err) { out["ok"] = false; out["error"] = err; reply(out); return; }
#if HAS_BLE_LINK
    bleEnsurePin(); bleDirty = true;
#endif
    if (!cfg::save(S)) { out["ok"] = false; out["error"] = "could not save to flash"; reply(out); return; }
    applySettingsLive();
    out["ok"] = true; settingsJson(out["settings"].to<JsonObject>());
  } else if (!strcmp(cmd, "status")) {
    out["ok"] = true; out["seq"] = seq; out["uptime_s"] = millis() / 1000; out["muted"] = muted;
#if defined(PIN_BAT_ADC)
    out["battery_mv"] = readBatteryMv();     // FireBeetle: ~3300-4200 on battery; low = none plugged in
#endif
#if HAS_GPS
    JsonObject g = out["gps"].to<JsonObject>();
    g["chars"] = gps.charsProcessed();       // 0 = no data from the GPS at all: check wiring / baud
    g["sats"] = gps.satellites.isValid() ? (int)gps.satellites.value() : 0; g["fix"] = gps.location.isValid();
    g["baud"] = gpsBaud(); g["good"] = gps.passedChecksum();   // bytes but no good sentence = wrong baud
#else
    JsonObject hf = out["host_fix"].to<JsonObject>();          // what the phone / computer has given us
    hf["position"] = hostfix::position(hostFix, millis()); hf["clock"] = hostFix.hasClock;
#endif
#if HAS_SD
    out["sd"] = sdOk;
#endif
#if HAS_LINK
    out["bridge"] = lastLinkMs && millis() - lastLinkMs < 60000; out["rayhunter"] = rhStatus;
    out["bridge_ble_dropped"] = bridgeDropped;   // BLE detections the bridge lost to a full queue
#endif
    out["samples"] = samplesLogged;         // pinpoint samples logged since boot (lib/common/sample.h)
#if SINGLE_BOARD
    out["ble_dropped"] = bleDropped;         // advertisements lost because the main loop fell behind
#endif
#if HAS_BLE_LINK
    { JsonObject bl = out["bluetooth"].to<JsonObject>();   // the phone link
      bl["on"] = S.bluetooth != 0; bl["connected"] = bleConn != NO_CONN; bl["paired"] = (bool)bleAuth; bl["dropped"] = bleOut.dropped; }
#endif
    out["last"] = lastAlert; out["locating"] = locOn;
    if (locOn) {                             // what locate mode is following, and how strong it is (null = no signal)
      char m[18]; macStr(locMac, m); out["locate_mac"] = m;
      uint32_t now = millis();
      if (locate::lost(loc, now)) out["locate_rssi"] = nullptr; else out["locate_rssi"] = (int)loc.ema;
      out["locate_left_s"] = (locate::MAX_MS - (now - loc.started)) / 1000;
    }
    if (lastMacSet) { char m[18]; macStr(lastMac, m); out["last_mac"] = m; }   // for "ignore this device"
    out["selftest"] = selfTest;
    sigInfo(out["signatures"].to<JsonObject>());
    out["baseline"] = base.mode == baseline::LEARNING ? "learning" : base.mode == baseline::WATCHING ? "watching" : "off";
    if (base.mode != baseline::OFF) { out["baseline_known"] = base.known.n; out["baseline_left_s"] = baseline::learnLeftS(base, millis()); }
#if HAS_154
    if (zbUp) { JsonObject z = out["ieee154"].to<JsonObject>(); z["frames"] = zbFrames; z["dropped"] = zbDropped;
                z["devices"] = zbNodes.count(); z["networks"] = zbNodes.networks(); }
#endif
    out["sealed"] = (bool)(S.sealLog && sealer.on);
#ifdef HAS_UPLOAD
    { JsonObject u = out["upload"].to<JsonObject>();     // bytes still to send, and how the last round went
      u["private_bytes"] = upPending(0); u["contrib_bytes"] = upPending(1); u["last"] = upLast; }
#endif
#if HAS_SD && HAS_GPS
    out["known_sites"] = knownSites();
#endif
  } else if (!strcmp(cmd, "sigs")) {        // signature update: op begin(size) / data(b64) ... / end, remove, info
    const char* op = in["op"] | "info"; const char* err = nullptr;
    if (!strcmp(op, "begin")) {
      size_t n = in["size"] | 0;
      free(sigUp); sigUp = nullptr; sigUpSize = sigUpOff = 0;
      if (!sigb::keyPinned(SIG_PUBKEY)) err = "this firmware has no signing key pinned, so it takes no signature updates";
      else if (n < 100 || n > sigb::MAX_SIZE) err = "that is not the size of a signature bundle";
      else if (!(sigUp = (uint8_t*)malloc(n))) err = "not enough memory";
      else sigUpSize = n;
    } else if (!strcmp(op, "data")) {
      const char* b64 = in["b64"] | ""; size_t got = 0;
      if (!sigUp) err = "send begin first";
      else if (sodium_base642bin(sigUp + sigUpOff, sigUpSize - sigUpOff, b64, strlen(b64), nullptr, &got, nullptr,
                                 sodium_base64_VARIANT_ORIGINAL) != 0) err = "bad data: more than announced, or not base64";
      else { sigUpOff += got; out["received"] = sigUpOff; }
    } else if (!strcmp(op, "end")) {
      if (!sigUp || sigUpOff != sigUpSize) err = "the upload is incomplete";
      else err = sigActivate(sigUp, sigUpSize);
      if (err) free(sigUp);
      else {
        if (!sigFileWrite(sigBlob, sigLen)) out["warning"] = "in use now, but it could not be saved: it will be gone after a restart";
#if HAS_LINK
        sigTxStart();
#endif
      }
      sigUp = nullptr; sigUpSize = sigUpOff = 0;
    } else if (!strcmp(op, "remove")) {     // back to the built-in signatures
      sigFileRemove(); sigDeactivate();
#if HAS_LINK
      Link.println("SIG,RESET");
#endif
    } else if (strcmp(op, "info")) err = "unknown op";
    out["ok"] = err == nullptr; if (err) out["error"] = err;
    sigInfo(out["signatures"].to<JsonObject>());
  } else if (!strcmp(cmd, "fix")) {         // the host's clock and position: {"cmd":"fix","t":unix,"lat":..,"lon":..,"acc":m}
#if HAS_GPS
    out["ok"] = false; out["error"] = "this model has its own GPS";
#else
    hostfix::In f;
    const char* err = nullptr;
    if (!in["t"].isNull()) {
      if (!in["t"].is<double>() || in["t"].as<double>() == 0) err = "t must be the time now, in seconds since 1970";
      else f.t = in["t"].as<double>();
    }
    if (!in["lat"].isNull() || !in["lon"].isNull()) {   // no lat/lon = "I stopped sharing": the stored position is dropped
      if (!in["lat"].is<double>() || !in["lon"].is<double>()) err = "lat and lon must both be numbers";
      else { f.pos = true; f.lat = in["lat"].as<double>(); f.lon = in["lon"].as<double>(); }
      if (in["acc"].is<double>()) f.acc = in["acc"].as<double>();
    }
    if (!err) err = hostfix::set(hostFix, f, millis());
    out["ok"] = err == nullptr; if (err) out["error"] = err;
    out["position"] = hostfix::position(hostFix, millis()); out["clock"] = hostFix.hasClock;
#endif
  } else if (!strcmp(cmd, "baseline")) {    // room check: learn what is here, then report what is new
    bool want = in["on"].is<bool>() ? in["on"].as<bool>() : base.mode == baseline::OFF;
    if (want && base.mode == baseline::OFF) startBaseline(); else if (!want) stopBaseline();
    out["ok"] = true; out["baseline"] = base.mode == baseline::OFF ? "off" : base.mode == baseline::LEARNING ? "learning" : "watching";
  } else if (!strcmp(cmd, "locate")) {      // {"cmd":"locate"} toggles; "on": true/false sets
    // "mac" (+ "ble": true for a Bluetooth device, "ch": Wi-Fi channel) picks the device instead of the last alert
    uint8_t pick[6]; const bool picked = in["mac"].is<const char*>();
    bool want = in["on"].is<bool>() ? in["on"].as<bool>() : picked || !locOn;
    const char* err = nullptr;
    if (picked && !cfg::parseMac(in["mac"] | "", pick)) err = "mac must look like aa:bb:cc:dd:ee:ff";
    else if (want && picked) { stopLocate(); err = startLocate(pick, in["ble"] | false, in["ch"] | 0); }   // a new pick replaces the old one
    else if (want && !locOn) err = startLocate(); else if (!want) stopLocate();
    out["ok"] = err == nullptr; if (err) out["error"] = err;
    out["locating"] = locOn;
  } else if (!strcmp(cmd, "test")) {        // play the alert for a category, ignoring the alert list
    const char* cat = in["category"] | "FLOCK";
    uint32_t keep = S.alertMask; S.alertMask = cfg::ALL; bool m = muted; muted = false;
    alert(cat, "Test alert"); S.alertMask = keep; muted = m;
    out["ok"] = true;
  } else if (!strcmp(cmd, "reset")) {
    cfg::erase(); cfg::defaults(S); applySettingsLive(); out["ok"] = true;
#if HAS_BLE_LINK
    bleDirty = true;                         // link off, paired phones forgotten
#endif
  } else if (!strcmp(cmd, "reboot")) {
    out["ok"] = true; reply(out); Serial.flush(); delay(200); ESP.restart();
  } else {
    out["ok"] = false; out["error"] = "unknown cmd";
  }
  reply(out);
}

#if HAS_SD
// A config.json on the card (same keys as {"cmd":"set"}) is applied at boot, then deleted so passwords
// don't sit on the card. The result goes to config-result.txt (no secrets).
static void sdConfig() {
  if (!sdOk || !SD.exists("/config.json")) return;
  File f = SD.open("/config.json"); JsonDocument d; DeserializationError e = deserializeJson(d, f); f.close();
  const char* err = e ? "config.json is not valid JSON" : cfg::apply(S, d.as<JsonObjectConst>());
  if (!err && !cfg::save(S)) err = "could not save to flash";
  SD.remove("/config.json");
  if (File r = SD.open("/config-result.txt", FILE_WRITE)) { r.println(err ? err : "Settings applied."); r.close(); }
  Con.printf("#SETUP config.json from SD card: %s\n", err ? err : "applied");
}
#endif

static void command(String cmd, bool usb) {
  cmd.trim();
  if (cmd.startsWith("{")) { handleConfig(cmd.c_str()); return; }
#if LOG_TO_FLASH
  if (cmd == "dump" && usb) {                // export the flash log over USB (tools/spy.py dump); not over Bluetooth
    Serial.println("#BEGIN-DUMP");
    logring::each([](const char* p) {        // oldest file first, in 1 KB pieces (up to ~4 MB)
      if (!LittleFS.exists(p)) return;
      File f = LittleFS.open(p, "r"); if (!f) return;
      static uint8_t piece[1024]; size_t sent = 0; int n;
      while ((n = f.read(piece, sizeof piece)) > 0) {
        Serial.write(piece, n);
        if ((sent += n) % (64 * 1024) == 0) delay(1);   // let the idle task run (task watchdog)
      }
      f.close();
    });
    Serial.println("#END-DUMP");
  }
#endif
  if (cmd == "mute") muted = !muted;
  if (cmd == "info") Con.printf("#INFO {\"ssdf\":\"1.4\",\"device\":\"%s\",\"tier\":\"%s\",\"firmware\":\"%s\",\"seq\":%lu}\n",
                                devId(), TIER_NAME, FW_VERSION, (unsigned long)seq);
}

static void serialCommands() {
  static String buf;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c != '\n') { if (buf.length() < 2048) buf += c; continue; }
    String cmd = buf; buf = ""; command(cmd, true);
  }
#if HAS_BLE_LINK
  static linkq::In<2048> in;
  char b[64]; size_t n;
  while (bleIn && (n = xStreamBufferReceive(bleIn, b, sizeof b, 0)) > 0)
    for (size_t i = 0; i < n; i++) if (in.feed(b[i])) command(String(in.line), false);
#endif
}

// Until a name is set: say where to set it up, every 15 s, and show it on the screen.
static void setupReminder() {
  static uint32_t last = 0;
  if (cfg::configured(S) || millis() - last < 15000) return;
  last = millis();
  Con.println("#SETUP Not set up yet. Open " SETUP_URL " in Chrome or Edge, or run: spy setup --port <port>");
  lastAlert = "SETUP NEEDED";
}

// ===================================================================== setup / loop
void setup() {
  Serial.begin(115200);
  cfg::load(S);
#ifdef SCANNER_LEDS
  leds.begin(); leds.setBrightness(S.brightness); leds.clear(); leds.show();
#endif
#ifdef HAS_USER_LED
  pinMode(PIN_USER_LED, OUTPUT); userLed(false);
#endif
#ifdef PIN_BUTTON
  pinMode(PIN_BUTTON, INPUT_PULLUP);
#endif
#if HAS_GPS
  GpsSerial.begin(gpsBaud(), SERIAL_8N1, PIN_GPS_RX, PIN_GPS_TX);
#endif
#if HAS_LINK
  Link.begin(proto::BAUD, SERIAL_8N1, PIN_LINK_RX, PIN_LINK_TX);
#endif
#if HAS_OLED
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  selfTest["screen"] = (bool)oled.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  if (!S.screen) oled.ssd1306_command(SSD1306_DISPLAYOFF);
#endif
#if HAS_SD
  SPI.begin(PIN_SPI_SCK, PIN_SPI_MISO, PIN_SPI_MOSI, PIN_SD_CS);
  sdOk = SD.begin(PIN_SD_CS);
  if (sdOk) { if (File f = SD.open("/seq.txt")) { loadSeq(f); f.close(); } sdConfig(); }
  #ifdef HAS_UPLOAD
  if (sdOk) upLoad();
  #endif
  else Con.println("#WARN SD card not found");
  selfTest["sd"] = sdOk && sdWriteTest();
  #if HAS_GPS
  openSites();
  #endif
#elif LOG_TO_FLASH
  selfTest["flash"] = LittleFS.begin(true);
  if (File f = LittleFS.open("/seq.txt", "r")) { loadSeq(f); f.close(); }
#endif
#if HAS_SUBGHZ
  ELECHOUSE_cc1101.setSpiPin(PIN_SPI_SCK, PIN_SPI_MISO, PIN_SPI_MOSI, PIN_CC1101_CS);
  if (ELECHOUSE_cc1101.getCC1101()) { ELECHOUSE_cc1101.Init(); ELECHOUSE_cc1101.SetRx(); selfTest["subghz"] = true; }
  else { Con.println("#WARN CC1101 not found"); selfTest["subghz"] = false; }
#endif
  startSniffer();
#if SINGLE_BOARD
  startBle();
#endif
#if HAS_BLE_LINK
  if (S.bluetooth && !linkq::pinOk(S.blePin)) { bleEnsurePin(); cfg::save(S); }
  if (S.bluetooth) bleApply();
#endif
  initSecurity();                            // before the first record: it is chained, and sealed if asked
  loadSignatures();                          // a newer signed signatures.bin replaces the built-in tables
#if HAS_LINK
  sigTxStart();
#endif
  JsonDocument b; b["sensor"] = "system"; b["category"] = "STATUS"; b["label"] = "Boot";
  b["detail"] = "Spy Spotter scanner up. Receive-only.";
  emitRecord(b);
  logAnchor();                               // signs everything logged before this boot
#if HAS_LINK
  pushSettingsToBridge();
#endif
}

void loop() {
#if HAS_GPS
  while (GpsSerial.available()) gps.encode(GpsSerial.read());
#endif
  hopChannel();
  drainWifi();
#if SINGLE_BOARD
  drainBle();
#endif
#if HAS_LINK
  handleLink();
#endif
#if HAS_SUBGHZ
  subGhzSweep();
#endif
#ifdef PIN_BUTTON
  static uint32_t down = 0;
  if (digitalRead(PIN_BUTTON) == LOW) { if (!down) down = millis(); }
  else if (down) {                           // long press: mute until reboot. Short press: locate mode on/off
    uint32_t held = millis() - down; down = 0;
    if (held > 800) muted = !muted; else if (held > 40) toggleLocate();
  }
#endif
#if HAS_SD && HAS_GPS
  checkSites();
#endif
  locateTick();
  baselineTick();
#if HAS_LINK
  sigTxTick();
#endif
#ifdef HAS_UPLOAD
  upTick();
#endif
#if HAS_154
  zbTick();
#endif
  static uint32_t lastAnchor = 0;
  if (millis() - lastAnchor > 3600000UL) { lastAnchor = millis(); logAnchor(); }   // hourly
  selfTestReport();
  ledTimeout();
#ifdef HAS_USER_LED
  userLedTick();
#endif
  serialCommands();
#if HAS_BLE_LINK
  bleTick();
#endif
  setupReminder();
  drawStatus();
  delay(2);
}
