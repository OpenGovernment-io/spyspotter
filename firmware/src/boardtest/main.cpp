// Spy Spotter board test: bring-up check for a bare XIAO ESP32-C5, before anything is soldered to it.
//
//   cd firmware && pio run -e boardtest -t upload && pio device monitor -b 115200
//
// Runs once at boot (about 30 s) and again whenever a character arrives on the serial port. Each line is
// PASS, WARN, FAIL or INFO; the last line is the verdict. What it checks:
//   chip      model, revision, flash size, MAC, reset reason, strapping register
//   pins      D0-D10: each follows the internal pull-up and pull-down (nothing holds it), and no two are
//             joined (a solder bridge between header pins). A jumper wire between two pins shows up the same
//             way, so it doubles as a loopback test.
//   battery   the on-board battery divider reading (information only)
//   wifi      management frames heard per band, 2.4 GHz and 5 GHz, the same promiscuous receive the scanner uses
//   ble       passive scan: advertisements heard
//   802.15.4  the driver starts; frames heard on channels 11-26 (none is normal with no Zigbee / Thread nearby)
//   button    BOOT pressed within 10 s (skip it by waiting)
// The user LED blinks for the whole run: that is the LED check.
//
// RECEIVE ONLY, like the rest of the firmware (CLAUDE.md rule 1): no Wi-Fi scan (a scan sends probe
// requests), BLE scan is passive, and the 802.15.4 radio is put in promiscuous mode before its first
// receive (that is what switches the driver's automatic ACKs off). Never add a transmit here.
//
// It does not touch the filesystem, so flashing it over a Mini leaves the Mini's flash log alone.
// STATUS: compiles (Arduino-ESP32 3.3.12, NimBLE-Arduino 2.5.2); not yet run on hardware.

#include <Arduino.h>
#include <stdarg.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include <esp_mac.h>
#include <soc/gpio_reg.h>
#include <NimBLEDevice.h>
#if CONFIG_IEEE802154_ENABLED
  #include <esp_ieee802154.h>
#endif

// ===================================================================== reporting
static int fails = 0, warns = 0;

static void say(const char* level, const char* name, const char* fmt, ...) {
  char msg[200];
  va_list ap; va_start(ap, fmt); vsnprintf(msg, sizeof msg, fmt, ap); va_end(ap);
  if (!strcmp(level, "FAIL")) fails++;
  if (!strcmp(level, "WARN")) warns++;
  Serial.printf("%-4s %-9s %s\n", level, name, msg);
}

// Wait, blinking the user LED (either polarity blinks).
static void waitMs(uint32_t ms) {
  uint32_t t0 = millis();
  while (millis() - t0 < ms) { digitalWrite(LED_BUILTIN, (millis() / 100) & 1); delay(5); }
}

// ===================================================================== chip
static const char* resetName(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON: return "power-on";
    case ESP_RST_SW:      return "software";
    case ESP_RST_PANIC:   return "crash";
    case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT: case ESP_RST_WDT: return "watchdog";
    case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_USB:     return "USB";
    case ESP_RST_EXT:     return "reset pin";
    default:              return "other";
  }
}

static void testChip() {
  uint8_t m[6] = {0};
  esp_err_t e = esp_read_mac(m, ESP_MAC_WIFI_STA);
  say("INFO", "chip", "%s rev %d, %d core(s), %lu MHz", ESP.getChipModel(), (int)ESP.getChipRevision(),
      (int)ESP.getChipCores(), (unsigned long)ESP.getCpuFreqMHz());
  uint32_t flash = ESP.getFlashChipSize();
  say(flash >= 4u * 1024 * 1024 ? "PASS" : "FAIL", "flash", "%lu MB", (unsigned long)(flash / (1024 * 1024)));
  say("INFO", "memory", "%lu bytes of heap free, %lu bytes of PSRAM", (unsigned long)ESP.getFreeHeap(),
      (unsigned long)ESP.getPsramSize());
  if (e == ESP_OK) say("PASS", "mac", "%02X:%02X:%02X:%02X:%02X:%02X", m[0], m[1], m[2], m[3], m[4], m[5]);
  else say("FAIL", "mac", "could not read the factory MAC (%s)", esp_err_to_name(e));
  esp_reset_reason_t r = esp_reset_reason();
  say(r == ESP_RST_BROWNOUT || r == ESP_RST_PANIC ? "WARN" : "INFO", "reset", "last reset: %s", resetName(r));
  // The pin levels the chip latched at reset. Compare with the "boot:0x.." line of the ROM boot log.
  say("INFO", "straps", "strapping register 0x%lx", (unsigned long)REG_READ(GPIO_STRAP_REG));
}

// ===================================================================== header pins
struct Pin { const char* name; uint8_t gpio; };
static const Pin PINS[] = {{"D0", D0}, {"D1", D1}, {"D2", D2}, {"D3", D3}, {"D4", D4}, {"D5", D5},
                           {"D6", D6}, {"D7", D7}, {"D8", D8}, {"D9", D9}, {"D10", D10}};
static const int NPINS = sizeof PINS / sizeof PINS[0];

static void testPins() {
  bool freePin[NPINS]; int nFree = 0;
  // 1. Does each pin follow the weak internal pulls? If not, something outside the chip holds it.
  for (int i = 0; i < NPINS; i++) {
    pinMode(PINS[i].gpio, INPUT_PULLUP);   delay(3); bool up = digitalRead(PINS[i].gpio);
    pinMode(PINS[i].gpio, INPUT_PULLDOWN); delay(3); bool down = digitalRead(PINS[i].gpio);
    pinMode(PINS[i].gpio, INPUT);
    freePin[i] = up && !down;
    if (freePin[i]) { nFree++; continue; }
    const char* what = up && down ? "held HIGH" : !up && !down ? "held LOW" : "does not follow the pulls";
    say("WARN", "pins", "%s (GPIO%d) is %s: a fault on a bare board, expected if a part is wired to it",
        PINS[i].name, (int)PINS[i].gpio, what);
  }
  // 2. Are two pins joined? Only pins that passed step 1 are driven, so nothing external is fought.
  int joined = 0;
  for (int i = 0; i < NPINS; i++) if (freePin[i]) pinMode(PINS[i].gpio, INPUT_PULLUP);
  for (int i = 0; i < NPINS; i++) {
    if (!freePin[i]) continue;
    pinMode(PINS[i].gpio, OUTPUT); digitalWrite(PINS[i].gpio, LOW); delay(3);
    for (int j = i + 1; j < NPINS; j++)
      if (freePin[j] && !digitalRead(PINS[j].gpio)) {
        joined++;
        say("FAIL", "pins", "%s and %s are connected (solder bridge, or a jumper wire)", PINS[i].name, PINS[j].name);
      }
    pinMode(PINS[i].gpio, INPUT_PULLUP);
  }
  for (int i = 0; i < NPINS; i++) pinMode(PINS[i].gpio, INPUT);
  if (nFree == NPINS && !joined) say("PASS", "pins", "D0-D10 all free and separate");
  else if (!joined) say("INFO", "pins", "%d of %d pins free, none of those joined", nFree, NPINS);
}

// ===================================================================== battery divider
// The board has a switched divider on the battery input. Its ratio and the enable polarity were not
// confirmed when this was written, so both states are printed as read, in millivolts at the pin.
static void testBattery() {
  pinMode(BAT_VOLT_PIN_EN, OUTPUT);
  digitalWrite(BAT_VOLT_PIN_EN, HIGH); delay(20); uint32_t hi = analogReadMilliVolts(BAT_VOLT_PIN);
  digitalWrite(BAT_VOLT_PIN_EN, LOW);  delay(20); uint32_t lo = analogReadMilliVolts(BAT_VOLT_PIN);
  pinMode(BAT_VOLT_PIN_EN, INPUT);
  say("INFO", "battery", "%lu mV at the pin with enable high, %lu mV with it low (no battery: near 0)",
      (unsigned long)hi, (unsigned long)lo);
}

// ===================================================================== Wi-Fi, both bands
static const uint8_t CH24[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13};
#if CONFIG_SOC_WIFI_SUPPORT_5G
static const uint8_t CH5[] = {36, 40, 44, 48, 52, 56, 60, 64, 100, 104, 108, 112, 116, 120, 124, 128, 132, 136, 140, 144, 149, 153, 157, 161, 165};
#endif

struct Band { uint32_t frames; int best; int channels; int refused; uint8_t bss[40][6]; int nBss; };
static Band bands[2];
static volatile int curBand = -1;            // -1: not counting
static volatile bool chHeard = false;

// Runs on the Wi-Fi task. Management frames only (the filter below).
static void sniff(void* buf, wifi_promiscuous_pkt_type_t type) {
  int b = curBand;
  if (b < 0 || type != WIFI_PKT_MGMT) return;
  const wifi_promiscuous_pkt_t* p = (const wifi_promiscuous_pkt_t*)buf;
  Band& B = bands[b];
  B.frames++; chHeard = true;
  if (p->rx_ctrl.rssi > B.best) B.best = p->rx_ctrl.rssi;
  if (p->rx_ctrl.sig_len < 24 || p->payload[0] != 0x80) return;      // beacons: count the access points
  const uint8_t* bssid = p->payload + 16;
  for (int i = 0; i < B.nBss; i++) if (!memcmp(B.bss[i], bssid, 6)) return;
  if (B.nBss < 40) memcpy(B.bss[B.nBss++], bssid, 6);
}

static void listenBand(int b, const uint8_t* chans, int n) {
  for (int i = 0; i < n; i++) {
    if (esp_wifi_set_channel(chans[i], WIFI_SECOND_CHAN_NONE) != ESP_OK) { bands[b].refused++; continue; }
    chHeard = false; curBand = b;
    waitMs(220);                             // two beacon intervals
    curBand = -1;
    if (chHeard) bands[b].channels++;
  }
}

static void reportBand(int b, const char* name, int nChans, bool warnOnly) {
  const Band& B = bands[b];
  if (B.refused) say("WARN", name, "the driver refused %d of %d channels (regulatory default?)", B.refused, nChans);
  if (B.frames)
    say("PASS", name, "%lu frames, %d%s access points, on %d of %d channels, strongest %d dBm",
        (unsigned long)B.frames, B.nBss, B.nBss == 40 ? "+" : "", B.channels, nChans, B.best);
  else if (warnOnly)
    say("WARN", name, "nothing heard: no 5 GHz network nearby, or the antenna is the stock 2.4 GHz one");
  else
    say("FAIL", name, "nothing heard: check the antenna is clipped on (or there is no Wi-Fi in range)");
}

static void testWifi() {
  memset(bands, 0, sizeof bands); bands[0].best = bands[1].best = -127;
  WiFi.persistent(false);
  if (!WiFi.mode(WIFI_STA)) { say("FAIL", "wifi", "the Wi-Fi driver did not start"); return; }
  WiFi.setAutoReconnect(false);              // station mode, never connected: nothing is sent
#if CONFIG_SOC_WIFI_SUPPORT_5G
  esp_err_t be = esp_wifi_set_band_mode(WIFI_BAND_MODE_AUTO);
  if (be != ESP_OK) say("FAIL", "wifi", "could not enable both bands (%s)", esp_err_to_name(be));
#endif
  wifi_promiscuous_filter_t flt = {.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT};
  esp_wifi_set_promiscuous_filter(&flt);
  esp_wifi_set_promiscuous_rx_cb(&sniff);
  esp_err_t e = esp_wifi_set_promiscuous(true);
  if (e != ESP_OK) { say("FAIL", "wifi", "could not start listening (%s)", esp_err_to_name(e)); WiFi.mode(WIFI_OFF); return; }
  listenBand(0, CH24, sizeof CH24);
#if CONFIG_SOC_WIFI_SUPPORT_5G
  listenBand(1, CH5, sizeof CH5);
#endif
  esp_wifi_set_promiscuous(false);
  WiFi.mode(WIFI_OFF);                       // radio free for the next tests
  reportBand(0, "wifi-2.4", sizeof CH24, false);
#if CONFIG_SOC_WIFI_SUPPORT_5G
  reportBand(1, "wifi-5", sizeof CH5, true);
#else
  say("INFO", "wifi-5", "this chip has no 5 GHz radio");
#endif
}

// ===================================================================== BLE, passive
static volatile uint32_t bleAdverts = 0;
static volatile int bleBest = -127;
static uint8_t bleSeen[64][6]; static volatile int nBleSeen = 0;

class BleCb : public NimBLEScanCallbacks {
  void onResult(const NimBLEAdvertisedDevice* d) override {
    bleAdverts = bleAdverts + 1;
    if (d->getRSSI() > bleBest) bleBest = d->getRSSI();
    const uint8_t* a = d->getAddress().getVal();
    int n = nBleSeen;
    for (int i = 0; i < n; i++) if (!memcmp(bleSeen[i], a, 6)) return;
    if (n < 64) { memcpy(bleSeen[n], a, 6); nBleSeen = n + 1; }
  }
};
static BleCb bleCb;

static void testBle() {
  static bool up = false;
  bleAdverts = 0; bleBest = -127; nBleSeen = 0;
  if (!up) {
    if (!NimBLEDevice::init("")) { say("FAIL", "ble", "the BLE stack did not start"); return; }
    up = true;
  }
  NimBLEScan* s = NimBLEDevice::getScan();
  s->setScanCallbacks(&bleCb, true);         // true: report repeats too
  s->setActiveScan(false);                   // passive: no scan requests are sent
  s->setInterval(100); s->setWindow(100);
  if (!s->start(0, false, true)) { say("FAIL", "ble", "the scan did not start"); return; }
  waitMs(5000);
  s->stop();
  if (bleAdverts)
    say("PASS", "ble", "%lu advertisements from %d%s devices, strongest %d dBm", (unsigned long)bleAdverts,
        (int)nBleSeen, nBleSeen == 64 ? "+" : "", (int)bleBest);
  else
    say("WARN", "ble", "nothing heard in 5 s: unusual indoors, check the antenna");
}

// ===================================================================== 802.15.4 (Zigbee / Thread)
#if CONFIG_IEEE802154_ENABLED
static volatile uint32_t zbFrames = 0;
static volatile int zbBest = -127;

// The driver calls this from its interrupt for every frame (it replaces the driver's empty default).
extern "C" void IRAM_ATTR esp_ieee802154_receive_done(uint8_t* frame, esp_ieee802154_frame_info_t* info) {
  zbFrames = zbFrames + 1;
  if (info->rssi > zbBest) zbBest = info->rssi;
  esp_ieee802154_receive_handle_done(frame); // hand the buffer back, or the driver runs out of them
}

static void test154() {
  zbFrames = 0; zbBest = -127;
  esp_err_t e = esp_ieee802154_enable();
  if (e != ESP_OK) { say("FAIL", "802.15.4", "the driver did not start (%s)", esp_err_to_name(e)); return; }
  esp_ieee802154_set_promiscuous(true);      // FIRST: every frame, and no automatic ACKs
  esp_ieee802154_set_coordinator(false);
  esp_ieee802154_set_rx_when_idle(true);
  int refused = 0;
  for (uint8_t ch = 11; ch <= 26; ch++) {
    if (esp_ieee802154_set_channel(ch) != ESP_OK || esp_ieee802154_receive() != ESP_OK) { refused++; continue; }
    waitMs(400);
  }
  esp_ieee802154_sleep();
  esp_ieee802154_disable();
  if (refused) say("FAIL", "802.15.4", "receive did not start on %d of 16 channels", refused);
  else if (zbFrames) say("PASS", "802.15.4", "%lu frames, strongest %d dBm", (unsigned long)zbFrames, (int)zbBest);
  else say("PASS", "802.15.4", "driver runs; no frames heard (normal with no Zigbee / Thread device nearby)");
}
#else
static void test154() { say("INFO", "802.15.4", "this chip has no 802.15.4 radio"); }
#endif

// ===================================================================== BOOT button
static void testButton() {
  pinMode(BOOT_PIN, INPUT_PULLUP);
  Serial.println("     button    press the BOOT button now (10 s) ...");
  uint32_t t0 = millis();
  while (millis() - t0 < 10000) {
    digitalWrite(LED_BUILTIN, (millis() / 40) & 1);                  // fast blink while waiting
    if (!digitalRead(BOOT_PIN)) { say("PASS", "button", "BOOT pressed"); return; }
    delay(5);
  }
  say("WARN", "button", "BOOT not pressed (skipped)");
}

// ===================================================================== run
static void runAll() {
  fails = warns = 0;
  Serial.println();
  Serial.println("=== Spy Spotter board test (receive-only) ===");
  testChip();
  testPins();
  testBattery();
  Serial.println("     radios    listening: Wi-Fi 8 s, BLE 5 s, 802.15.4 7 s ...");
  testWifi();
  testBle();
  test154();
  testButton();
  digitalWrite(LED_BUILTIN, LOW);
  if (fails) Serial.printf("=== FAILED: %d failure(s), %d warning(s) ===\n", fails, warns);
  else if (warns) Serial.printf("=== OK with %d warning(s): read them ===\n", warns);
  else Serial.println("=== ALL PASSED ===");
  Serial.println("Send any character to run again.");
}

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);
  uint32_t t0 = millis();
  while (!Serial && millis() - t0 < 4000) delay(10);                 // give the USB port time to open
  delay(300);
  runAll();
}

void loop() {
  if (!Serial.available()) { delay(20); return; }
  delay(50);
  while (Serial.available()) Serial.read();
  runAll();
}
