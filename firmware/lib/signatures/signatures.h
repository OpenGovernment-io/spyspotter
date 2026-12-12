// Signature matching. Pure C++: no Arduino/ESP-IDF calls, so it builds and is unit-tested on the host
// (tools/test_signatures.cpp). The tables are the ones compiled in (signatures_gen.h) unless a signed,
// newer signatures.bin was loaded (sigbundle.h) and handed to use().
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <ctype.h>
#include <math.h>
#include "signatures_gen.h"

namespace sig {

struct Hit { uint16_t id; uint8_t cat; uint8_t weight; };

// One set of signature tables: the built-in ones, or a loaded bundle's.
struct Tables {
  const MacSig* mac; uint16_t nMac;
  const StrSig* str; uint16_t nStr;
  const U16Sig* u16; uint16_t nU16;
  const U128Sig* u128; uint16_t nU128;
  const RangeSig* range; uint16_t nRange;
  const DataSig* mfr; uint16_t nMfr;
  const DataSig* svc; uint16_t nSvc;
  const Label* labels; uint16_t nLabels;     // sorted by id; null without SIG_WITH_LABELS
  uint32_t version;
};
namespace detail {
template <class T, size_t N> constexpr uint16_t count(const T (&)[N]) { return (uint16_t)N; }
inline const Tables*& slot() { static const Tables* p = nullptr; return p; }
}
inline const Tables& builtin() {
  static const Tables t = {
    MAC_SIGS, detail::count(MAC_SIGS), STR_SIGS, detail::count(STR_SIGS), U16_SIGS, detail::count(U16_SIGS),
    U128_SIGS, detail::count(U128_SIGS), RANGE_SIGS, detail::count(RANGE_SIGS),
    MFR_DATA_SIGS, detail::count(MFR_DATA_SIGS), SVC_DATA_SIGS, detail::count(SVC_DATA_SIGS),
#ifdef SIG_WITH_LABELS
    LABELS, detail::count(LABELS),
#else
    nullptr, 0,
#endif
    SIG_VERSION};
  return t;
}
// The tables in use. use(nullptr) goes back to the built-in ones. The caller keeps 't' alive; a matcher
// reads the pointer once per call, so swapping it while another task matches is safe as long as the old
// tables are not freed under it.
inline const Tables& tables() { const Tables* p = detail::slot(); return p ? *p : builtin(); }
inline void use(const Tables* t) { detail::slot() = t; }

enum Tier : uint8_t { TIER_WEAK = 0, TIER_LISTED = 1, TIER_ALERT = 2 };
inline Tier tierOf(uint8_t w) { return w >= 70 ? TIER_ALERT : (w >= 60 ? TIER_LISTED : TIER_WEAK); }

// What one BLE advertisement offers to the matcher. Any field may be empty.
struct BleAdv {
  const uint8_t* mac = nullptr;          // 6 bytes
  const char* name = nullptr;
  bool hasMfr = false; uint16_t mfrId = 0;
  const uint8_t* mfrData = nullptr; size_t mfrLen = 0;    // full mfr data incl. 2-byte company id
  const uint16_t* uuid16 = nullptr; size_t n16 = 0;
  const char* const* uuid128 = nullptr; size_t n128 = 0;  // lowercase, dashed
  uint16_t svcDataUuid = 0; const uint8_t* svcData = nullptr; size_t svcLen = 0;
};

namespace detail {
inline bool macPrefix(const uint8_t* mac, const MacSig& s) {
  for (uint8_t n = 0; n < s.nibbles; n++) {
    uint8_t a = (n & 1) ? (mac[n / 2] & 0x0f) : (mac[n / 2] >> 4);
    uint8_t b = (n & 1) ? (s.b[n / 2] & 0x0f) : (s.b[n / 2] >> 4);
    if (a != b) return false;
  }
  return true;
}
inline bool containsCI(const char* hay, const char* needle) {
  if (!hay || !needle || !*needle) return false;
  size_t nl = strlen(needle);
  for (const char* p = hay; *p; p++) {
    size_t i = 0;
    while (i < nl && p[i] && tolower((unsigned char)p[i]) == tolower((unsigned char)needle[i])) i++;
    if (i == nl) return true;
  }
  return false;
}
// needle as a whole word: no letter or digit right before or after it ("raven" in "Raven-01", not "Ravens").
inline bool wordCI(const char* hay, const char* needle) {
  if (!hay || !needle || !*needle) return false;
  size_t nl = strlen(needle);
  for (const char* p = hay; *p; p++) {
    if (p > hay && isalnum((unsigned char)p[-1])) continue;
    size_t i = 0;
    while (i < nl && p[i] && tolower((unsigned char)p[i]) == tolower((unsigned char)needle[i])) i++;
    if (i == nl && !isalnum((unsigned char)p[nl])) return true;
  }
  return false;
}
inline bool prefixCI(const char* s, const char* p) {
  if (!s || !p) return false;
  for (; *p; s++, p++) if (!*s || tolower((unsigned char)*s) != tolower((unsigned char)*p)) return false;
  return true;
}
inline bool equalsCI(const char* a, const char* b) {
  if (!a || !b) return false;
  for (; *a && *b; a++, b++) if (tolower((unsigned char)*a) != tolower((unsigned char)*b)) return false;
  return *a == *b;
}
inline bool has16(const BleAdv& a, uint16_t u) {
  for (size_t i = 0; i < a.n16; i++) if (a.uuid16[i] == u) return true;
  return false;
}
inline bool isStd(uint16_t u) {
  for (uint16_t s : STD_SERVICES) if (s == u) return true;
  return false;
}
inline int push(Hit* out, int n, int max, uint16_t id, uint8_t cat, uint8_t w) {
  for (int i = 0; i < n; i++) if (out[i].id == id) return n;
  if (n < max) out[n++] = Hit{id, cat, w};
  return n;
}
}  // namespace detail

// Wi-Fi frame: transmitter MAC (BSSID or probe source) + SSID (may be empty/null).
inline int matchWifi(const uint8_t* mac, const char* ssid, Hit* out, int max) {
  const Tables& T = tables();
  int n = 0;
  if (mac) for (uint16_t i = 0; i < T.nMac; i++) { const MacSig& s = T.mac[i]; if (detail::macPrefix(mac, s)) n = detail::push(out, n, max, s.id, s.cat, s.weight); }
  if (ssid && *ssid)
    for (uint16_t i = 0; i < T.nStr; i++) {
      const StrSig& s = T.str[i];
      bool m = (s.kind == SK_SSID_CONTAINS && detail::containsCI(ssid, s.s)) ||
               (s.kind == SK_SSID_PREFIX && detail::prefixCI(ssid, s.s)) ||
               (s.kind == SK_SSID_WORD && detail::wordCI(ssid, s.s));
      if (m) n = detail::push(out, n, max, s.id, s.cat, s.weight);
    }
  return n;
}

inline int matchBle(const BleAdv& a, Hit* out, int max) {
  const Tables& T = tables();
  int n = 0;
  if (a.mac) for (uint16_t i = 0; i < T.nMac; i++) { const MacSig& s = T.mac[i]; if (detail::macPrefix(a.mac, s)) n = detail::push(out, n, max, s.id, s.cat, s.weight); }
  if (a.name && *a.name)
    for (uint16_t i = 0; i < T.nStr; i++) {
      const StrSig& s = T.str[i];
      bool m = (s.kind == SK_NAME_CONTAINS && detail::containsCI(a.name, s.s)) ||
               (s.kind == SK_NAME_EXACT && detail::equalsCI(a.name, s.s));
      if (m) n = detail::push(out, n, max, s.id, s.cat, s.weight);
    }
  for (uint16_t i = 0; i < T.nU16; i++) {
    const U16Sig& s = T.u16[i];
    bool m = (s.kind == UK_MFR_ID) ? (a.hasMfr && a.mfrId == s.v) : detail::has16(a, s.v);
    if (m && s.and_uuid16 && !detail::has16(a, s.and_uuid16)) m = false;   // compound rule
    if (m) n = detail::push(out, n, max, s.id, s.cat, s.weight);
  }
  for (uint16_t k = 0; k < T.nU128; k++)
    for (size_t i = 0; i < a.n128; i++)
      if (detail::equalsCI(a.uuid128[i], T.u128[k].uuid)) n = detail::push(out, n, max, T.u128[k].id, T.u128[k].cat, T.u128[k].weight);
  for (uint16_t k = 0; k < T.nRange; k++)
    for (size_t i = 0; i < a.n16; i++) {
      const RangeSig& r = T.range[k];
      uint16_t u = a.uuid16[i];
      if (u >= r.lo && u <= r.hi && !detail::isStd(u)) n = detail::push(out, n, max, r.id, r.cat, r.weight);
    }
  if (a.mfrData && a.mfrLen >= 3) {
    uint16_t company = a.mfrData[0] | (a.mfrData[1] << 8);
    for (uint16_t i = 0; i < T.nMfr; i++) {
      const DataSig& s = T.mfr[i];
      if (company == s.key && s.offset < a.mfrLen && a.mfrData[s.offset] == s.byte)
        n = detail::push(out, n, max, s.id, s.cat, s.weight);
    }
  }
  if (a.svcData && a.svcLen)
    for (uint16_t i = 0; i < T.nSvc; i++) {
      const DataSig& s = T.svc[i];
      if (a.svcDataUuid == s.key && s.offset < a.svcLen && a.svcData[s.offset] == s.byte)
        n = detail::push(out, n, max, s.id, s.cat, s.weight);
    }
  return n;
}

// Tracker follow gate (Eye Spy rule): alert only after sustained presence.
// With GPS it must also have come along: seen at least FOLLOW_MIN_MOVE_M from where this run of sightings
// began (a neighbour's tag stays put; one in your bag does not). Without a fix at the start or now, the
// time rule alone decides, as before. Positions are degrees * 1e5.
struct Follow {
  uint32_t first = 0, last = 0; uint16_t hits = 0;
  int32_t lat0 = 0, lon0 = 0; bool hasPos = false;
  uint16_t movedM = 0;                        // farthest it has been seen from lat0/lon0, meters
};
inline uint16_t followDistM(int32_t lat1, int32_t lon1, int32_t lat2, int32_t lon2) {
  double dLat = (double)lat2 - lat1, dLon = (double)lon2 - lon1;
  dLon *= cos(((double)lat1 + lat2) / 2e5 * 0.017453292519943295);
  double m = sqrt(dLat * dLat + dLon * dLon) * 1.11319;
  return m > 65535 ? 65535 : (uint16_t)m;
}
inline bool followUpdate(Follow& f, uint32_t nowMs, bool fix = false, int32_t lat = 0, int32_t lon = 0) {
  if (f.hits == 0 || nowMs - f.last > FOLLOW_MAX_GAP_MS) { f.first = nowMs; f.hits = 0; f.hasPos = false; f.movedM = 0; }
  if (f.hits == 0 && fix) { f.lat0 = lat; f.lon0 = lon; f.hasPos = true; }
  f.last = nowMs; f.hits++;
  if (f.hasPos && fix) { uint16_t d = followDistM(f.lat0, f.lon0, lat, lon); if (d > f.movedM) f.movedM = d; }
  bool moved = !f.hasPos || !fix || f.movedM >= FOLLOW_MIN_MOVE_M;
  return f.hits >= FOLLOW_MIN_HITS && (nowMs - f.first) >= FOLLOW_MIN_MS && moved;
}

}  // namespace sig

#ifdef SIG_WITH_LABELS
namespace sig {
// Human-readable label for a signature id (labels are sorted by id). nullptr if unknown.
inline const char* labelOf(uint16_t id) {
  const Tables& T = tables();
  int lo = 0, hi = (int)T.nLabels - 1;
  while (lo <= hi) {
    int mid = (lo + hi) / 2;
    if (T.labels[mid].id == id) return T.labels[mid].text;
    if (T.labels[mid].id < id) lo = mid + 1; else hi = mid - 1;
  }
  return nullptr;
}
inline const char* tierName(uint8_t w) { return w >= 70 ? "alert" : (w >= 60 ? "listed" : "weak"); }
}  // namespace sig
#endif
