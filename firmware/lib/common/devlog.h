#pragma once
// Every device the radios hear, not only signature matches: category DEVICE (SSDF 1.5, firmware 0.11.0).
// A device that is in range for an hour would otherwise be logged for every frame, so each one gets at most
// one DEVICE record per EVERY_MS. The table remembers the last N devices logged (address + sensor); when it
// is full the one logged longest ago makes room, so in a crowd of more than N devices some are logged again
// sooner. Pure C++, no Arduino: tools/test_devlog.cpp.
#include <stdint.h>
#include <string.h>

namespace devlog {

constexpr uint32_t EVERY_MS = 600000;      // 10 min, the same as a tracker's cooldown

// sensor: a small number per radio (0 Wi-Fi, 1 BLE), so a Wi-Fi and a BLE address that happen to be equal
// stay apart.
template <int N> struct Table {
  uint8_t mac[N][6]; uint8_t sensor[N]; uint32_t at[N]; bool used[N];
  Table() { clear(); }
  void clear() { memset(used, 0, sizeof used); }

  // true = log this device now (and it is remembered as logged at 'now'); false = logged less than 'every'
  // ago. Wrap-safe: millis() wraps after 49 days.
  bool due(const uint8_t* m, uint8_t s, uint32_t now, uint32_t every = EVERY_MS) {
    int free = -1, oldest = -1;
    for (int i = 0; i < N; i++) {
      if (!used[i]) { if (free < 0) free = i; continue; }
      if (sensor[i] == s && !memcmp(mac[i], m, 6)) {
        if (now - at[i] < every) return false;
        at[i] = now; return true;
      }
      if (oldest < 0 || now - at[i] > now - at[oldest]) oldest = i;
    }
    int k = free >= 0 ? free : oldest;
    memcpy(mac[k], m, 6); sensor[k] = s; at[k] = now; used[k] = true;
    return true;
  }
  // Undo a due() that could not be acted on (e.g. a full queue), so the device is tried again next time.
  void forget(const uint8_t* m, uint8_t s) {
    for (int i = 0; i < N; i++) if (used[i] && sensor[i] == s && !memcmp(mac[i], m, 6)) used[i] = false;
  }
  int count() const { int n = 0; for (int i = 0; i < N; i++) n += used[i]; return n; }
};

}  // namespace devlog
