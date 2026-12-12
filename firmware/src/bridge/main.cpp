// Spy Spotter bridge: XIAO ESP32-C3 (Pro and Sweep tiers).
//
//  - Rayhunter link: joins the Rayhunter hotspot's Wi-Fi, polls /api/qmdl-manifest and
//    /api/analysis-report/live, forwards Low/Medium/High warnings (RH lines). Verify the row shape first:
//      curl http://192.168.1.1:8080/api/analysis-report/live | head      (see extractWarning())
//  - BLE scanning full-time (passive): signature match -> follow gate / weight threshold -> DET,<json> lines (partial SSDF);
//    every other device -> a DEVICE DET line, once per device per 10 min (lib/common/devlog.h).
//  - Audio alerts on the MAX98357A: WAV clips per category from LittleFS (docs/SOUNDS.md), else tone patterns.
//  - IR illuminator detection: photodiode on ADS1115 ch0.
//  - Sweep tier: AD8318 wideband RF power on ADS1115 ch1 (powered only in sweep mode), sweep button,
//    INMP441 near-ultrasonic detection, alert LEDs.
//
// RECEIVE-ONLY apart from joining Wi-Fi networks to poll Rayhunter and to upload logs (the owner's saved
// networks, found by listening for their beacons first).
// STATUS: compiles (Arduino-ESP32 3.3.12, NimBLE-Arduino 2.5.2); not yet run on hardware.

#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <NetworkClientSecure.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <Adafruit_ADS1X15.h>
#include <ESP_I2S.h>
#include <NimBLEDevice.h>
#include <LittleFS.h>
#include "tier.h"
#include "wav.h"
#include "protocol.h"
#include "signatures.h"
#include "anomaly.h"
#include "devlog.h"     // DEVICE: every other BLE device, once per 10 min
#include "sigbundle.h"   // signature updates arrive from the scanner (SIG, lines) and live in RAM only
#include "sigkey.h"
#include "seclog.h"      // base64 helpers
#include "upload.h"      // upload batches: sealed, and signed for a contributor account
#include "settings.h"    // settings arrive from the scanner (CFG,<json>) and are kept in this board's NVS
#if __has_include("secrets.h")
  #include "secrets.h"     // optional, old way: seeds the Rayhunter Wi-Fi if nothing was set up yet
#endif
#if defined(LEDS_ON_BRIDGE)
  #include <Adafruit_NeoPixel.h>
#endif

// ---- pins (docs/PROTOTYPES.md) ----
#define PIN_LINK_TX  D6   // GPIO21 -> scanner D1
#define PIN_LINK_RX  D7   // GPIO20 <- scanner D0
#define PIN_I2S_BCLK D1
#define PIN_I2S_WS   D2
#define PIN_I2S_DOUT D3   // amp DIN
#define PIN_I2C_SDA  D4
#define PIN_I2C_SCL  D5
#if defined(TIER_SWEEP)
  #define PIN_LEDS      D0
  #define PIN_RF_PWR    D8   // P-MOSFET gate: LOW = AD8318 + boost on. Idle HIGH (also keeps GPIO8 strap high)
  #define PIN_SWEEP_BTN D9   // the C3 BOOT pin: input with pull-up only
  #define PIN_I2S_DIN   D10  // INMP441 SD
#else
  #define PIN_VIB       D10  // Pro: optional coin vibration motor through an N-MOSFET (setting: vibrate)
#endif

HardwareSerial Link(1);
Adafruit_ADS1115 ads;
I2SClass i2s;
#if defined(LEDS_ON_BRIDGE)
Adafruit_NeoPixel leds(NUM_LEDS, PIN_LEDS, NEO_GRB + NEO_KHZ800);
#endif

const char* RH_BASE = "http://192.168.1.1:8080";
const uint32_t RH_POLL_MS = 20000;
static const int SAMPLE_RATE = 48000;

String currentRecording = "";
static void sendDet(JsonDocument& b);
uint32_t linesSeen = 0;
bool sweepMode = false;
bool adsOk = false;
bool i2sOk = false;

// Position from the scanner's GPS lines (degrees * 1e5), for the tracker gate. Written in loop(), read by
// the NimBLE task: guarded so the two halves always belong together.
static portMUX_TYPE gpsMux = portMUX_INITIALIZER_UNLOCKED;
static int32_t gpsLat = 0, gpsLon = 0; static uint32_t gpsAt = 0;
static bool fixNow(int32_t& lat, int32_t& lon) {
  portENTER_CRITICAL(&gpsMux);
  bool ok = gpsAt && millis() - gpsAt < 5000; lat = gpsLat; lon = gpsLon;
  portEXIT_CRITICAL(&gpsMux);
  return ok;
}

// Locate mode (scanner: LOC,<mac>): report how strongly this one BLE device is heard. Listening only.
static uint8_t locMac[6]; static volatile bool locOn = false, locNew = false; static volatile int8_t locRssi = 0;
#if defined(PIN_VIB)
static uint32_t vibOffAt = 0;
#endif

static cfg::Settings B;

// A signature bundle being received from the scanner, and the version in use (0 = built-in tables).
static uint8_t* sigRx = nullptr; static size_t sigRxSize = 0, sigRxOff = 0; static uint32_t sigVer = 0;
void send(const String& s) { Link.println(s); Serial.println(s); }

// ===================================================================== Rayhunter
String clean(const char* s) {
  String out = s ? s : "";
  out.replace(",", ";");
  out.replace("\n", " ");
  out.replace("\r", " ");
  return out.substring(0, 120);
}

bool ensureRayhunterWifi() {
  if (WiFi.status() == WL_CONNECTED) return true;
  if (!B.rhSsid[0]) return false;            // not set up: setup page -> Rayhunter hotspot
  WiFi.begin(B.rhSsid, B.rhPass);
  uint32_t t = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t < 10000) delay(250);
  return WiFi.status() == WL_CONNECTED;
}

// Returns current recording name, "" if idle, or "!" on error.
String fetchCurrentRecording() {
  HTTPClient http;
  http.setTimeout(5000);
  http.begin(String(RH_BASE) + "/api/qmdl-manifest");
  int code = http.GET();
  if (code != 200) { http.end(); return "!"; }

  // Only keep current_entry.name -- the entries list grows without bound.
  JsonDocument filter;
  filter["current_entry"]["name"] = true;
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, http.getStream(),
                                             DeserializationOption::Filter(filter));
  http.end();
  if (err) return "!";
  if (doc["current_entry"].isNull()) return "";
  return doc["current_entry"]["name"].as<String>();
}

// Look through one analysis row for a Low/Medium/High event.
bool extractWarning(JsonDocument& row, String& sev, String& msg) {
  JsonArray events = row["events"].as<JsonArray>();
  if (events.isNull()) return false;
  for (JsonVariant ev : events) {
    if (!ev.is<JsonObject>()) continue;
    const char* t = ev["event_type"] | "";
    if (!strcmp(t, "Low") || !strcmp(t, "Medium") || !strcmp(t, "High")) {
      sev = t; sev.toLowerCase();          // SSDF uses low|medium|high
      msg = clean(ev["message"] | "");
      return true;
    }
  }
  return false;
}

// Stream the live report line by line; process only rows past linesSeen.
bool pollLiveReport() {
  HTTPClient http;
  http.setTimeout(8000);
  http.begin(String(RH_BASE) + "/api/analysis-report/live");
  int code = http.GET();
  if (code != 200) { http.end(); return false; }

  WiFiClient* s = http.getStreamPtr();
  uint32_t lineNo = 0;
  String line;
  line.reserve(1024);
  uint32_t lastByte = millis();

  while (http.connected() || s->available()) {
    if (!s->available()) {
      if (millis() - lastByte > 3000) break;
      delay(5);
      continue;
    }
    char c = s->read();
    lastByte = millis();
    if (c != '\n') {
      if (line.length() < 4096) line += c;   // cap pathological lines
      continue;
    }
    lineNo++;
    // Line 1 is report metadata; skip it and anything already seen.
    if (lineNo > 1 && lineNo > linesSeen) {
      JsonDocument row;
      if (!deserializeJson(row, line)) {
        String sev, msg;
        if (extractWarning(row, sev, msg)) {
          JsonDocument b; b["sensor"] = "rayhunter"; b["category"] = "CELL_SITE_SIMULATOR";
          b["label"] = "Rayhunter warning"; b["confidence"]["tier"] = "sensor";
          b["confidence"]["severity"] = sev; b["detail"] = msg + " (recording " + currentRecording + ")";
          sendDet(b);
        }
      }
    }
    line = "";
  }
  http.end();
  if (lineNo > linesSeen) linesSeen = lineNo;
  return true;
}


// ===================================================================== BLE scanning
static sig::Follow follows[50]; static uint8_t followMac[50][6];
struct Seen { uint8_t mac[6]; uint16_t sid; uint32_t at; };
static Seen seen[48];
static bool cooled(const uint8_t* mac, uint16_t sid, uint32_t ms) {
  uint32_t now = millis(); int oldest = 0;
  for (int i = 0; i < 48; i++) {
    if (seen[i].sid == sid && !memcmp(seen[i].mac, mac, 6)) { if (now - seen[i].at < ms) return false; seen[i].at = now; return true; }
    if (seen[i].at < seen[oldest].at) oldest = i;
  }
  memcpy(seen[oldest].mac, mac, 6); seen[oldest].sid = sid; seen[oldest].at = now; return true;
}

// NimBLE callbacks run on the host task: queue the facts, build the DET JSON in loop()
static QueueHandle_t btQ;
static volatile uint32_t btDropped = 0;      // detections lost to a full btQ; written by the NimBLE task only
struct BtEvt {
  uint8_t mac[6]; int8_t rssi; uint16_t sid; uint8_t cat, weight; uint16_t total; uint8_t nHits;
  int32_t mfr; char name[32]; char svc[6][37]; uint8_t nSvc; uint16_t folHits, folMin; bool follow;
  bool randomAddr;                                 // BLE random (or random identity) address: target.addr_type
  bool folPos; uint16_t folMoved;                  // follow.moved_m (SSDF 1.2): only with a GPS fix
  bool device;                                     // category DEVICE (SSDF 1.5): no alert-worthy match
  bool hasHit;                                     // DEVICE only: sid/cat/weight hold the best (weak) hit
};
static devlog::Table<192> devTab;                  // touched only by the NimBLE task; ~2.3 KB
static anomaly::BleFlood bleFlood;                 // touched only by the NimBLE task
static volatile bool bleFloodHit = false; static volatile int8_t bleFloodRssi = 0;

// ===================================================================== DET lines (partial SSDF)
// The scanner adds the envelope (device, seq, time, location) and logs it. docs/DATA_FORMAT.md
static void sendDet(JsonDocument& b) {
  char line[proto::MAX_LINE - 8];
  size_t n = serializeJson(b, line, sizeof line);
  if (n >= sizeof line - 1) { b.remove("target"); serializeJson(b, line, sizeof line); }
  send(String("DET,") + line);
}
static void sensorDet(const char* sensor, const char* cat, const char* label, const char* detail) {
  JsonDocument b; b["sensor"] = sensor; b["category"] = cat; b["label"] = label;
  b["confidence"]["tier"] = "sensor"; if (detail) b["detail"] = detail;
  sendDet(b);
}
static void sendBt(const BtEvt& e) {
  JsonDocument b;
  b["sensor"] = "ble";
  const char* label = (!e.device || e.hasHit) ? sig::labelOf(e.sid) : nullptr;
  if (e.device) {                          // every other device: the scanner logs it and never alerts on it
    b["category"] = "DEVICE"; b["label"] = "Bluetooth device"; b["confidence"]["tier"] = "seen";
    if (e.hasHit) b["detail"] = String(e.cat == sig::CAT_TRACKER ? "tracker, not seen following you: " : "weak match: ") +
                                sig::CAT_NAMES[e.cat] + (label ? String(" (") + label + ")" : String(""));
  } else {
    b["category"] = sig::CAT_NAMES[e.cat];
    if (label) b["label"] = label;
    JsonObject c = b["confidence"].to<JsonObject>();
    c["weight"] = e.weight; c["total"] = e.total; c["tier"] = e.follow ? "follow" : sig::tierName(e.weight);
  }
  b["signal"]["rssi_dbm"] = e.rssi;
  JsonObject t = b["target"].to<JsonObject>();
  char m[18]; snprintf(m, sizeof m, "%02x:%02x:%02x:%02x:%02x:%02x", e.mac[0], e.mac[1], e.mac[2], e.mac[3], e.mac[4], e.mac[5]);
  t["mac"] = m; if (e.name[0]) t["name"] = e.name; if (e.mfr >= 0) t["mfr_id"] = e.mfr;
  t["addr_type"] = e.randomAddr ? "random" : "public";
  if (e.nSvc) { JsonArray a = t["services"].to<JsonArray>(); for (int i = 0; i < e.nSvc; i++) a.add(e.svc[i]); }
  if (!e.device || e.hasHit) { char sid[12]; snprintf(sid, sizeof sid, "sig%04u", e.sid);
                              b["signature"]["id"] = sid; b["signature"]["count"] = e.nHits; }
  if (e.follow) { b["follow"]["sightings"] = e.folHits; b["follow"]["minutes"] = e.folMin;
                  if (e.folPos) b["follow"]["moved_m"] = e.folMoved; }
  sendDet(b);
}

// NimBLE 2.x: 16-bit UUID value from its little-endian bytes
static inline uint16_t uuid16(const NimBLEUUID& u) { const uint8_t* v = u.getValue(); return v[0] | (v[1] << 8); }

class BleCb : public NimBLEScanCallbacks {
  void onResult(const NimBLEAdvertisedDevice* d) override {
    if (d->getRSSI() < sig::MIN_RSSI) return;
    uint8_t mac[6]; const uint8_t* a = d->getAddress().getVal();
    for (int i = 0; i < 6; i++) mac[i] = a[5 - i];
    if (locOn && !memcmp(mac, locMac, 6)) { locRssi = d->getRSSI(); locNew = true; }
    sig::BleAdv adv; adv.mac = mac;
    std::string name = d->getName(); adv.name = name.c_str();
    std::string md = d->getManufacturerData();
    if (md.size() >= 2) { adv.hasMfr = true; adv.mfrId = (uint8_t)md[0] | ((uint8_t)md[1] << 8);
                          adv.mfrData = (const uint8_t*)md.data(); adv.mfrLen = md.size(); }
    uint16_t u16[8]; size_t n16 = 0; std::string u128s[4]; const char* u128p[4]; size_t n128 = 0;
    for (int i = 0; i < d->getServiceUUIDCount(); i++) {
      NimBLEUUID u = d->getServiceUUID(i);
      if (u.bitSize() == 16 && n16 < 8) u16[n16++] = uuid16(u);
      else if (u.bitSize() == 128 && n128 < 4) { u128s[n128] = u.toString(); u128p[n128] = u128s[n128].c_str(); n128++; }
    }
    adv.uuid16 = u16; adv.n16 = n16; adv.uuid128 = u128p; adv.n128 = n128;
    std::string sd;
    if (d->getServiceDataCount() > 0 && d->getServiceDataUUID(0).bitSize() == 16) {
      sd = d->getServiceData(0); adv.svcDataUuid = uuid16(d->getServiceDataUUID(0));
      adv.svcData = (const uint8_t*)sd.data(); adv.svcLen = sd.size();
    }
    if ((d->getAddress().getType() & 1) &&
        anomaly::pairingAdvert(adv.hasMfr, adv.mfrId, adv.mfrData, adv.mfrLen, adv.svcLen > 0, adv.svcDataUuid) &&
        bleFlood.see(mac, millis())) { bleFloodRssi = d->getRSSI(); bleFloodHit = true; }
    sig::Hit hits[8];
    int n = sig::matchBle(adv, hits, 8);
    // What every event carries, alert or not
    auto fill = [&](BtEvt& e) {
      memcpy(e.mac, mac, 6); e.rssi = d->getRSSI(); e.mfr = adv.hasMfr ? adv.mfrId : -1;
      e.randomAddr = d->getAddress().getType() & 1;   // NimBLE: 0 public, 1 random, 2/3 public/random identity
      strncpy(e.name, name.c_str(), sizeof e.name - 1);
      for (size_t i = 0; i < n16 && e.nSvc < 6; i++) snprintf(e.svc[e.nSvc++], 37, "%04x", u16[i]);
      for (size_t i = 0; i < n128 && e.nSvc < 6; i++) strncpy(e.svc[e.nSvc++], u128p[i], 36);
    };
    // No alert-worthy match: a DEVICE record, at most once per device per 10 min (the scanner applies the
    // user's log mask). A full queue forgets it again, so the next advertisement retries.
    auto other = [&](const sig::Hit* h) {
      if (!devTab.due(mac, 1, millis())) return;
      BtEvt e{}; fill(e); e.device = true;
      if (h) { e.hasHit = true; e.sid = h->id; e.cat = h->cat; e.weight = h->weight; e.nHits = n; }
      if (xQueueSend(btQ, &e, 0) != pdTRUE) devTab.forget(mac, 1);
    };
    if (n <= 0) { other(nullptr); return; }
    int best = 0, total = 0;
    for (int i = 0; i < n; i++) { total += hits[i].weight; if (hits[i].weight > hits[best].weight) best = i; }
    const sig::Hit& h = hits[best];
    // (which categories are logged is the user's choice: the scanner applies it)
    sig::Follow* fol = nullptr;
    if (h.cat == sig::CAT_TRACKER) {
      int slot = -1, empty = -1;
      for (int i = 0; i < 50; i++) { if (!memcmp(followMac[i], mac, 6)) slot = i; if (follows[i].hits == 0 && empty < 0) empty = i; }
      if (slot < 0) { slot = empty >= 0 ? empty : (int)(esp_random() % 50); memcpy(followMac[slot], mac, 6); follows[slot] = {}; }
      int32_t la = 0, lo = 0; bool fix = fixNow(la, lo);   // with GPS the tag must also have moved with us
      if (!sig::followUpdate(follows[slot], millis(), fix, la, lo)) { other(&h); return; }
      fol = &follows[slot];
    } else if (sig::tierOf(h.weight) != sig::TIER_ALERT && total < 100) { other(&h); return; }
    if (!cooled(mac, h.id, h.cat == sig::CAT_TRACKER ? 600000 : 60000)) return;
    BtEvt e{}; fill(e); e.sid = h.id; e.cat = h.cat; e.weight = h.weight; e.total = total; e.nHits = n;
    if (h.cat == sig::CAT_TRACKER) { e.follow = true; e.folHits = fol->hits; e.folMin = (fol->last - fol->first) / 60000;
                                     e.folPos = fol->hasPos; e.folMoved = fol->movedM; }
    if (xQueueSend(btQ, &e, 0) != pdTRUE) btDropped = btDropped + 1;   // never block the BLE host task
  }
} bleCb;

void startBle() {
  btQ = xQueueCreate(16, sizeof(BtEvt));   // 16 (was 8): DEVICE events share it; ~4.6 KB
  NimBLEDevice::init("");
  NimBLEScan* s = NimBLEDevice::getScan();
  s->setScanCallbacks(&bleCb, true);
  s->setActiveScan(false);                 // passive only
  s->setInterval(100); s->setWindow(90);   // near-continuous; Wi-Fi (Rayhunter polling) is light
  s->start(0, false, true);
}

// ===================================================================== audio
// Recorded clips: /sounds/<CATEGORY>.wav in LittleFS (e.g. /sounds/TRACKER.wav), else /sounds/DEFAULT.wav,
// else the built-in tone pattern. Format and upload: docs/SOUNDS.md (parser: lib/common/wav.h).
static bool fsOk = false;
static const uint32_t CLIP_MAX_MS = 5000;   // playback blocks the loop (BLE queue, link): cut long clips short

static bool playClip(const String& cat) {
  if (!fsOk) return false;
  String path = "/sounds/" + cat + ".wav";
  if (!LittleFS.exists(path)) { path = "/sounds/DEFAULT.wav"; if (!LittleFS.exists(path)) return false; }
  File f = LittleFS.open(path, "r");
  if (!f) return false;
  wav::Info w;
  auto rd = [&](uint32_t pos, uint8_t* buf, uint32_t n) -> uint32_t { return f.seek(pos) ? f.read(buf, n) : 0; };
  if (const char* err = wav::parse(rd, f.size(), w)) {
    Serial.printf("%s: %s (playing the tone instead)\n", path.c_str(), err);
    f.close(); return false;
  }
  f.seek(w.dataOffset);
  wav::Resampler rs(w.rate, SAMPLE_RATE, B.volume * 256 / 10);   // volume 0-10 from settings
  int32_t out[256]; int k = 0;
  auto emit = [&](int32_t s) { out[k++] = s; if (k == 256) { i2s.write((uint8_t*)out, sizeof out); k = 0; } };
  uint32_t left = min<uint32_t>(w.frames(), (uint64_t)w.rate * CLIP_MAX_MS / 1000);
  uint8_t in[510];                                        // whole frames for 1-2 channels x 1-3 bytes
  const uint32_t perRead = sizeof in / w.frameBytes;
  while (left) {
    uint32_t want = min(left, perRead);
    uint32_t got = f.read(in, want * w.frameBytes) / w.frameBytes;
    if (!got) break;
    for (uint32_t i = 0; i < got; i++) rs.push(wav::frameToMono(in + i * w.frameBytes, w), emit);
    left -= got;
  }
  if (k) i2s.write((uint8_t*)out, k * 4);
  f.close();
  return true;
}

static void listClips() {
  if (!fsOk) { Serial.println("No sound filesystem: tones only"); return; }
  File d = LittleFS.open("/sounds");
  int n = 0;
  if (d && d.isDirectory())
    for (File f = d.openNextFile(); f; f = d.openNextFile()) { Serial.printf("Sound clip: %s (%u bytes)\n", f.name(), (unsigned)f.size()); n++; }
  if (!n) Serial.println("No clips in /sounds: tones only");
}

// Built-in tone patterns: (freq Hz, ms) pairs, 0 Hz = silence.
static void tone_(int hz, int ms) {
  const double amp = 0.25 * B.volume / 10.0;  // volume 0-10 from settings
  const int n = SAMPLE_RATE * ms / 1000; int32_t buf[256]; int k = 0;
  for (int i = 0; i < n; i++) {
    int32_t v = hz ? (int32_t)(amp * 2147483647.0 * sin(2 * PI * hz * i / SAMPLE_RATE)) : 0;
    buf[k++] = v;
    if (k == 256) { i2s.write((uint8_t*)buf, sizeof buf); k = 0; }
  }
  if (k) i2s.write((uint8_t*)buf, k * 4);
}
void playAlert(const String& cat) {
  if (B.volume == 0 || B.silent) return;
  if (playClip(cat)) return;
  if (cat == "TRACKER" || cat == "GLASSES" || cat == "SKIMMER") { tone_(1400, 150); tone_(0, 80); tone_(1400, 150); tone_(0, 80); tone_(1400, 150); }
  else if (cat == "CELL_SITE_SIMULATOR" || cat == "OTHER") { tone_(900, 400); tone_(0, 100); tone_(700, 400); }
  else if (cat == "FLOCK" || cat == "ALPR" || cat == "ACOUSTIC") { tone_(2400, 120); tone_(0, 60); tone_(2900, 160); }
  else { tone_(2000, 120); tone_(0, 60); tone_(2000, 120); }
}

// ===================================================================== IR illuminator (ADS1115 ch0)
// ALPR and security cameras flood the scene with 850/940 nm light at night. Track a slow baseline; a
// sustained jump well above it (or pulsing) at night is reported. Thresholds need field calibration.
void checkIr() {
  static uint32_t last = 0; static float base = -1; static uint32_t lastAlertMs = 0;
  if (!adsOk || millis() - last < 50) return;
  last = millis();
  float v = ads.computeVolts(ads.readADC_SingleEnded(0));
  if (base < 0) base = v;
  base = base * 0.995f + v * 0.005f;                 // ~10 s time constant
  if (v > base + 0.15f && v > 2.0f * base && millis() - lastAlertMs > 60000) {
    lastAlertMs = millis();
    char d[48]; snprintf(d, sizeof d, "photodiode %.3f V vs baseline %.3f V", v, base);
    sensorDet("ir", "IR_ILLUMINATOR", "Infrared illuminator", d);
  }
}

#if defined(TIER_SWEEP)
// ===================================================================== RF sweep (AD8318 on ADS1115 ch1)
// AD8318: VOUT falls ~25 mV per dB, intercept ~+20 dBm (datasheet, nominal). VOUT reaches ~4.9 V, so it
// goes through a divider (DIV) before the ADS1115. Calibrate SLOPE/INTERCEPT against a known source.
const float DIV = 0.5f, SLOPE_V_PER_DB = -0.025f, INTERCEPT_DBM = 20.0f;
void sweepTask() {
  static uint32_t last = 0, btnDown = 0;
  bool pressed = digitalRead(PIN_SWEEP_BTN) == LOW;
  if (pressed && !btnDown) btnDown = millis();
  if (!pressed && btnDown) {
    uint32_t held = millis() - btnDown;
    if (held > 800) send("LOCBTN");              // long press: locate mode on/off (the scanner runs it)
    else if (held > 50) {
      sweepMode = !sweepMode;
      digitalWrite(PIN_RF_PWR, sweepMode ? LOW : HIGH);
      send(sweepMode ? "SWEEP,ON" : "SWEEP,OFF");
    }
    btnDown = 0;
  }
  if (!sweepMode || !adsOk || millis() - last < 250) return;
  last = millis();
  float vout = ads.computeVolts(ads.readADC_SingleEnded(1)) / DIV;
  int dbm = (int)lroundf(INTERCEPT_DBM + vout / SLOPE_V_PER_DB);
  send(String("RF,") + dbm);                       // screen only, not logged
  static uint32_t lastRfLog = 0;
  if (dbm > -25 && millis() - lastRfLog > 30000) {   // strong nearby emitter: log once per 30 s
    lastRfLog = millis();
    JsonDocument b; b["sensor"] = "rf"; b["category"] = "RF_STRONG"; b["label"] = "Strong RF source (sweep)";
    b["confidence"]["tier"] = "sensor"; b["signal"]["level"] = dbm; b["detail"] = "AD8318 broadband 1 MHz-8 GHz";
    sendDet(b);
  }
  int pitch = constrain(map(dbm, -65, -10, 300, 3000), 300, 3000);  // geiger-style pitch while sweeping
  tone_(pitch, 40);
}

// ===================================================================== near-ultrasonic beacons (INMP441)
// Goertzel energy at 18.0-20.0 kHz vs a 12-14 kHz reference band. Only checked when not playing audio.
static float goertzel(const int32_t* x, int n, float f) {
  float w = 2 * PI * f / SAMPLE_RATE, c = 2 * cosf(w), s1 = 0, s2 = 0;
  for (int i = 0; i < n; i++) { float s = (x[i] >> 8) + c * s1 - s2; s2 = s1; s1 = s; }
  return s1 * s1 + s2 * s2 - c * s1 * s2;
}
void checkUltrasonic() {
  static uint32_t last = 0, lastAlertMs = 0;
  if (millis() - last < 500) return;
  last = millis();
  static int32_t buf[960];
  size_t got = i2s.readBytes((char*)buf, sizeof buf) / 4;
  if (got < 480) return;
  float ref = 0; for (float f : {12000.f, 13000.f, 14000.f}) ref += goertzel(buf, got, f);
  ref = ref / 3 + 1;
  float bestE = 0, bestF = 0;
  for (float f = 18000; f <= 20000; f += 250) { float e = goertzel(buf, got, f); if (e > bestE) { bestE = e; bestF = f; } }
  float snr = 10 * log10f(bestE / ref);
  if (snr > 20 && millis() - lastAlertMs > 60000) { lastAlertMs = millis(); 
    JsonDocument b; b["sensor"] = "ultrasonic"; b["category"] = "ULTRASONIC_BEACON"; b["label"] = "Near-ultrasonic beacon";
    b["confidence"]["tier"] = "sensor"; b["signal"]["freq_mhz"] = bestF / 1e6; b["signal"]["level"] = serialized(String(snr, 1));
    b["detail"] = "SNR dB vs 12-14 kHz reference"; sendDet(b); }
}
#endif

// ===================================================================== upload (lib/common/upload.h, protocol.h)
// When the scanner says something is waiting (UP,HAVE) the bridge listens for one of the owner's upload
// networks (passive scan: no probe requests, so the saved network names are never broadcast), joins it, and
// uploads in batches: the private log sealed to the owner's key, and / or a contributor's fixed-camera finds,
// signed by the account and sealed to the project's key. Each batch is asked for (UP,NEED), checked against
// the scanner's line count and CRC, PUT to the WebDAV server and only then acknowledged, so a failure at any
// point just means the same lines go again next time. Rayhunter is not polled while this runs (60 s at most,
// then at least 2 minutes back on the hotspot); its warnings are kept by the hotspot and read afterwards.
void handleLink();
static const uint32_t UP_EVERY_MS = 15UL * 60000, UP_RETRY_MS = 2UL * 60000, UP_BUDGET_MS = 60000;
static const size_t UP_BATCH = 12 * 1024;                  // log text per batch (the C3 also needs room for TLS)
static const size_t UP_CAP = upl::SEAL + upl::CONTRIB_HEAD + 256 + UP_BATCH + proto::MAX_UP_LINE + 8;
static uint32_t upHave[2] = {0, 0}, upHaveAt = 0, upLastTry = 0, upWait = 0;
struct UpRx { bool on = false, done = false, bad = false, more = false; char kind = 'P'; upl::Batch b;
              uint32_t lines = 0, crc = 0, token = 0, at = 0; };
static UpRx upRx;

static void upLine(String& l) {                // a UP,... line from the scanner
  while (l.endsWith("\r")) l.remove(l.length() - 1);
  if (l.startsWith("UP,HAVE,")) {
    int c = l.indexOf(',', 8);
    upHave[0] = strtoul(l.c_str() + 8, nullptr, 10); upHave[1] = c > 0 ? strtoul(l.c_str() + c + 1, nullptr, 10) : 0;
    upHaveAt = millis() | 1;
  } else if (l.startsWith("UP,REC,") && upRx.on && !upRx.done) {
    const char* x = l.c_str() + 7; size_t n = l.length() - 7;
    upRx.at = millis(); upRx.lines++; upRx.crc = upl::crc32(upRx.crc, (const uint8_t*)x, n);
    if (!(upRx.kind == 'P' ? upl::privateAdd(upRx.b, x, n) : upl::contribAdd(upRx.b, x, n))) upRx.bad = true;
  } else if (l.startsWith("UP,END,") && upRx.on && !upRx.done) {
    // UP,END,<kind>,<token>,<lines>,<crc hex>,<more>
    char kind = l.charAt(7); char* e = nullptr;
    uint32_t token = strtoul(l.c_str() + 9, &e, 10);
    uint32_t lines = e && *e == ',' ? strtoul(e + 1, &e, 10) : 0xFFFFFFFFu;
    uint32_t crc = e && *e == ',' ? strtoul(e + 1, &e, 16) : 0;
    upRx.more = e && *e == ',' && e[1] == '1';
    upRx.token = token;
    if (kind != upRx.kind || lines != upRx.lines || crc != upRx.crc) upRx.bad = true;   // a line went missing on the way
    upRx.done = true;
  }
}

// Ask the scanner for one batch and collect it. The link is served here so the lines don't pile up.
static bool upFetch(char kind, uint8_t* buf) {
  upRx = UpRx(); upRx.kind = kind;
  if (kind == 'P') upl::privateBegin(upRx.b, buf, UP_CAP);
  else if (!upl::contribBegin(upRx.b, buf, UP_CAP, B.contribName, B.contribListed != 0, "spy-fw/" FW_VERSION)) return false;
  upRx.on = true; upRx.at = millis();
  Link.printf("UP,NEED,%c,%u\n", kind, (unsigned)UP_BATCH);
  while (!upRx.done && millis() - upRx.at < 5000) { handleLink(); delay(1); }
  upRx.on = false;
  return upRx.done && !upRx.bad;
}

// PUT one sealed batch under a random name. -> HTTP status (negative: no connection).
static int upPut(const char* base, const char* user, const char* pass, uint8_t* data, size_t n) {
  char name[upl::NAME_LEN]; upl::batchName(name);
  String url = base; if (!url.endsWith("/")) url += '/'; url += name;
  HTTPClient http; http.setConnectTimeout(10000); http.setTimeout(15000); http.setReuse(false);
  NetworkClientSecure tls; NetworkClient plain;
  tls.useBuiltinCACertBundle();                // the usual root certificates, built into the Arduino core
  if (!(url.startsWith("https://") ? http.begin(tls, url) : http.begin(plain, url))) return -1;
  if (user && user[0]) http.setAuthorization(user, pass);
  http.addHeader("Content-Type", "application/octet-stream");
  int code = http.sendRequest("PUT", data, n);
  http.end();
  return code;
}

// Which of the owner's upload networks is in range? Passive: listens for beacons, sends nothing.
static int upNetwork() {
  int n = WiFi.scanNetworks(false, false, true, 120);
  int found = -1;
  for (int k = 0; k < cfg::MAX_NETS && found < 0; k++) {
    if (!B.upload[k].ssid[0]) continue;
    for (int i = 0; i < n; i++) if (WiFi.SSID(i) == B.upload[k].ssid) { found = k; break; }
  }
  WiFi.scanDelete();
  return found;
}

static void uploadTick() {
  if (!upHaveAt || millis() - upHaveAt > 180000) return;        // nothing waiting (or the scanner went quiet)
  if (upLastTry && millis() - upLastTry < upWait) return;
  if (sweepMode) return;                                        // our own Wi-Fi traffic would show up in the RF sweep
  upLastTry = millis() | 1; upWait = UP_EVERY_MS;
  uint8_t ownerPk[32], projectPk[32], seed[32] = {0};
  bool want[2] = { upHave[0] && B.uploadUrl[0] && seclog::unb64(B.recipientPk, ownerPk, 32),
                   upHave[1] && seclog::unb64(B.contribSeed, seed, 32) && seclog::unb64(upl::PROJECT_PK_B64, projectPk, 32) };
  int net = (want[0] || want[1]) ? upNetwork() : -1;            // not near one: try again in 15 minutes
  uint8_t* buf = net >= 0 ? (uint8_t*)malloc(UP_CAP) : nullptr;
  if (!buf) { if (net >= 0) send("UP,DONE,no memory for a batch"); sodium_memzero(seed, sizeof seed); return; }
  WiFi.disconnect(); delay(100);                                // leave the Rayhunter hotspot for a moment
  WiFi.begin(B.upload[net].ssid, B.upload[net].pass[0] ? B.upload[net].pass : nullptr);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 12000) { handleLink(); delay(50); }
  String note; int stored[2] = {0, 0}; bool more = false;
  if (WiFi.status() != WL_CONNECTED) note = String("could not join ") + B.upload[net].ssid;
  else for (int k = 0; k < 2 && !note.length(); k++) {
    if (!want[k]) continue;
    const char kind = k ? 'C' : 'P';
    for (;;) {
      if (millis() - t0 > UP_BUDGET_MS) { more = true; break; }
      BtEvt e; while (xQueueReceive(btQ, &e, 0) == pdTRUE) sendBt(e);   // keep BLE detections flowing
      if (!upFetch(kind, buf)) { note = String(k ? "contributor" : "private") + ": the batch did not arrive whole"; break; }
      if (upRx.b.lines) {
        size_t n = k ? upl::contribFinish(upRx.b, seed, projectPk) : upl::privateFinish(upRx.b, ownerPk);
        int code = n ? (k ? upPut(upl::CONTRIB_URL, nullptr, nullptr, buf, n) : upPut(B.uploadUrl, B.uploadUser, B.uploadPass, buf, n)) : 0;
        if (code != 200 && code != 201 && code != 204) {
          note = String(k ? "contributor" : "private") + (n ? ": the server answered " + String(code) : String(": could not seal the batch"));
          break;
        }
        stored[k]++;
      }
      send(String("UP,ACK,") + kind + "," + upRx.token);        // stored (or nothing in it worth sending): move on
      if (!upRx.more) { upHave[k] = 0; break; }
    }
  }
  WiFi.disconnect();                                            // the next Rayhunter poll rejoins the hotspot
  free(buf); sodium_memzero(seed, sizeof seed);
  if (more || note.length()) upWait = UP_RETRY_MS;
  String done = String("UP,DONE,stored ") + stored[0] + " private + " + stored[1] + " contributor batch(es) over " + clean(B.upload[net].ssid);
  if (note.length()) done += "; " + note; else if (more) done += "; more to send";
  send(done);
}

// ===================================================================== link from the scanner
void handleLink() {
  static String buf;
  while (Link.available()) {
    char c = Link.read();
    if (c != '\n') { if (buf.length() < proto::MAX_UP_LINE) buf += c; continue; }
    String l = buf; buf = "";
    if (l.startsWith("UP,")) { upLine(l); continue; }
    if (l.startsWith("CFG,")) {                // settings from the scanner (setup page / spy setup)
      JsonDocument d;
      if (deserializeJson(d, l.c_str() + 4)) continue;
      char oldSsid[33], oldPass[65]; strcpy(oldSsid, B.rhSsid); strcpy(oldPass, B.rhPass);
      cfg::fromLinkJson(B, d.as<JsonObjectConst>());
      cfg::save(B);
#if defined(LEDS_ON_BRIDGE)
      leds.setBrightness(B.brightness);
      if (!B.leds) leds.clear();
      leds.show();
#endif
      if (strcmp(oldSsid, B.rhSsid) || strcmp(oldPass, B.rhPass)) WiFi.disconnect();   // reconnect with new details
      send(String("ST,{\"adc\":") + (adsOk ? "true" : "false") + ",\"i2s\":" + (i2sOk ? "true" : "false") + "}");   // self-test
    }
    else if (l.startsWith("SIG,BEGIN,")) {     // a signed signatures.bin, piece by piece (protocol.h)
      int c = l.indexOf(',', 10);
      size_t n = c > 0 ? l.substring(10, c).toInt() : 0; uint32_t v = c > 0 ? strtoul(l.c_str() + c + 1, nullptr, 10) : 0;
      free(sigRx); sigRx = nullptr; sigRxSize = sigRxOff = 0;
      if (sigVer && v == sigVer) send(String("SIG,OK,") + v);              // already using it
      else if (n < 100 || n > sigb::MAX_SIZE || !(sigRx = (uint8_t*)malloc(n))) send("SIG,ERR,bridge: wrong size or no memory");
      else { sigRxSize = n; send("SIG,A,0"); }
    }
    else if (l.startsWith("SIG,D,")) {
      int c = l.indexOf(',', 6); size_t got = 0;
      if (!sigRx || c < 0) { send("SIG,ERR,bridge: no upload in progress"); continue; }
      String b64 = l.substring(c + 1); b64.trim();
      if ((size_t)l.substring(6, c).toInt() == sigRxOff &&
          sodium_base642bin(sigRx + sigRxOff, sigRxSize - sigRxOff, b64.c_str(), b64.length(), nullptr, &got, nullptr,
                            sodium_base64_VARIANT_ORIGINAL) == 0) sigRxOff += got;
      if (sigRxOff < sigRxSize) { send(String("SIG,A,") + (unsigned)sigRxOff); continue; }   // next (or the same again)
      const char* err = sigb::verify(sigRx, sigRxSize, SIG_PUBKEY, sig::SIG_VERSION);
      sigb::Loaded l2;
      if (!err) err = sigb::load(sigRx, sigRxSize, l2);
      if (err) { free(sigRx); send(String("SIG,ERR,bridge: ") + err); }
      else {
        // The BLE task may be in the middle of a match with the tables in use, so those are never freed:
        // an update leaks the old set (about 15 KB), which only happens when a new bundle arrives.
        sigb::Loaded* keep = new sigb::Loaded(l2);
        sig::use(&keep->t); sigVer = keep->t.version;
        send(String("SIG,OK,") + sigVer);
      }
      sigRx = nullptr; sigRxSize = sigRxOff = 0;
    }
    else if (l.startsWith("SIG,RESET")) { sig::use(nullptr); sigVer = 0; }   // back to the built-in tables
    else if (l.startsWith("SND,")) playAlert(l.substring(4));
    else if (l.startsWith("BEEP,")) {          // one locate tick
      int c = l.indexOf(',', 5);
      if (c > 0 && B.volume && !B.silent) tone_(constrain(l.substring(5, c).toInt(), 100, 4000), constrain(l.substring(c + 1).toInt(), 10, 200));
    }
    else if (l.startsWith("LOC,")) {
      uint8_t m[6];
      if (cfg::parseMac(l.c_str() + 4, m)) { locOn = false; memcpy(locMac, m, 6); locNew = false; locOn = true; }
      else locOn = false;                        // LOC,OFF
    }
    else if (l.startsWith("GPS,")) {           // also for Rayhunter's POST /api/gps one day (TODO below)
      int c = l.indexOf(',', 4), c2 = l.indexOf(',', c + 1);
      if (c > 0) {
        int32_t la = (int32_t)lround(l.substring(4, c).toDouble() * 1e5);
        int32_t lo = (int32_t)lround((c2 > 0 ? l.substring(c + 1, c2) : l.substring(c + 1)).toDouble() * 1e5);
        portENTER_CRITICAL(&gpsMux); gpsLat = la; gpsLon = lo; gpsAt = millis() | 1; portEXIT_CRITICAL(&gpsMux);
      }
    }
#if defined(PIN_VIB)
    else if (l.startsWith("VIB,")) { digitalWrite(PIN_VIB, HIGH); vibOffAt = (millis() + constrain(l.substring(4).toInt(), 10, 1000)) | 1; }
#endif
#if defined(LEDS_ON_BRIDGE)
    else if (l.startsWith("LED,") && B.leds) {
      int a = l.indexOf(',', 4), b = l.indexOf(',', a + 1);
      uint32_t col = leds.Color(l.substring(4, a).toInt(), l.substring(a + 1, b).toInt(), l.substring(b + 1).toInt());
      for (int i = 0; i < NUM_LEDS; i++) leds.setPixelColor(i, col);
      leds.show();
    }
#endif
    // GPS,<lat>,<lon>,<t>: forward to Rayhunter POST /api/gps (needs gps_mode = Api). TODO: confirm body format.
  }
}

// ===================================================================== setup / loop
// The bridge's USB port isn't the setup port: point people at the scanner's.
static void usbCommands() {
  static String buf;
  while (Serial.available()) {
    char c = Serial.read();
    if (c != '\n') { if (buf.length() < 512) buf += c; continue; }
    String l = buf; buf = ""; l.trim();
    if (!l.startsWith("{")) continue;
    JsonDocument out; out["ok"] = true; out["product"] = "Spy Spotter"; out["board"] = "bridge"; out["tier"] = TIER_NAME;
    out["firmware"] = FW_VERSION; out["configured"] = B.rhSsid[0] != 0;
    out["bt_dropped"] = btDropped;
    out["message"] = "This is the bridge board. Settings are made on the scanner board: plug its USB port in instead.";
    Serial.print("#CFG "); serializeJson(out, Serial); Serial.println();
  }
}

void setup() {
  Serial.begin(115200);
  cfg::load(B);
  if (sodium_init() < 0) Serial.println("crypto did not start: signature updates will be refused");
#if defined(RH_WIFI_SSID)
  if (!B.rhSsid[0] && strncmp(RH_WIFI_SSID, "YOUR_", 5)) { strncpy(B.rhSsid, RH_WIFI_SSID, 32); strncpy(B.rhPass, RH_WIFI_PASS, 64); }   // legacy secrets.h
#endif
  Link.setRxBufferSize(4096);                  // upload batches arrive while the busy parts of loop() aren't reading
  Link.begin(proto::BAUD, SERIAL_8N1, PIN_LINK_RX, PIN_LINK_TX);
  Link.println("CFG?");                        // ask the scanner for current settings
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  adsOk = ads.begin();
  if (adsOk) ads.setDataRate(RATE_ADS1115_860SPS); else Serial.println("ADS1115 not found");
#if defined(TIER_SWEEP)
  pinMode(PIN_RF_PWR, OUTPUT); digitalWrite(PIN_RF_PWR, HIGH);
  pinMode(PIN_SWEEP_BTN, INPUT_PULLUP);
  i2s.setPins(PIN_I2S_BCLK, PIN_I2S_WS, PIN_I2S_DOUT, PIN_I2S_DIN);
  leds.begin(); leds.setBrightness(B.brightness); leds.clear(); leds.show();
#else
  i2s.setPins(PIN_I2S_BCLK, PIN_I2S_WS, PIN_I2S_DOUT);
  pinMode(PIN_VIB, OUTPUT); digitalWrite(PIN_VIB, LOW);
#endif
  i2sOk = i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO);
  if (!i2sOk) Serial.println("I2S init failed");
  fsOk = LittleFS.begin(false);                // don't format: an empty partition just means tones
  listClips();
  WiFi.mode(WIFI_STA);
  startBle();
  Serial.printf("Spy Spotter %s bridge up.\n", TIER_NAME);
}

void loop() {
  static uint32_t lastPoll = 0;
  BtEvt e;
  while (xQueueReceive(btQ, &e, 0) == pdTRUE) sendBt(e);
  static uint32_t lastFlood = 0;
  if (bleFloodHit) {                             // BLE spam (pairing pop-ups from ever-new addresses)
    bleFloodHit = false;
    if (!lastFlood || millis() - lastFlood > 60000) {
      lastFlood = millis() | 1;
      JsonDocument b; b["sensor"] = "ble"; b["category"] = "BLE_FLOOD"; b["label"] = "Bluetooth advertising flood";
      b["confidence"]["tier"] = "sensor"; b["signal"]["rssi_dbm"] = (int)bleFloodRssi;
      b["detail"] = "25+ pairing pop-up adverts from new addresses in 5 s"; sendDet(b);
    }
  }
  static uint32_t dropSent = 0, lastDrop = 0;    // tell the scanner when detections were lost (its 'status' shows it)
  if (btDropped != dropSent && millis() - lastDrop >= 5000) { lastDrop = millis(); dropSent = btDropped; send(String("DROP,") + dropSent); }
  static uint32_t lastRssi = 0;
  if (locNew && millis() - lastRssi >= 100) { lastRssi = millis(); locNew = false; send(String("RSSI,") + (int)locRssi); }
#if defined(PIN_VIB)
  if (vibOffAt && (int32_t)(millis() - vibOffAt) > 0) { digitalWrite(PIN_VIB, LOW); vibOffAt = 0; }
#endif
  handleLink();
  usbCommands();
  checkIr();
  uploadTick();
#if defined(TIER_SWEEP)
  sweepTask();
  if (!sweepMode) checkUltrasonic();
#endif
  if (millis() - lastPoll >= RH_POLL_MS || lastPoll == 0) {
    lastPoll = millis();
    if (!B.rhSsid[0]) { send("RH,NOCFG"); return; }   // shown as "set up Rayhunter" on the screen
    if (!ensureRayhunterWifi()) { send("RH,DOWN"); return; }
    String rec = fetchCurrentRecording();
    if (rec == "!") send("RH,DOWN");
    else if (rec == "") send("RH,IDLE");
    else {
      if (rec != currentRecording) { currentRecording = rec; linesSeen = 0; }
      send(pollLiveReport() ? "RH,OK," + currentRecording : String("RH,DOWN"));
    }
  }
  delay(2);
}
