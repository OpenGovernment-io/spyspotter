#pragma once
// signatures.bin: signature tables a device can take without reflashing (format SSG1: tools/sigbundle.py).
// A bundle is used only if it is signed by the project's pinned key (sigkey.h), made for this firmware's
// category list, and newer than the tables it would replace. Otherwise the built-in tables stay.
// Needs libsodium for the signature check; no Arduino calls (host test: tools/test_sigbundle.cpp).
#include <sodium.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "signatures.h"

namespace sigb {

constexpr size_t HEAD = 16, COUNTS = 20, SIGLEN = 64, MAX_SIZE = 64 * 1024;
constexpr uint16_t NCATS = sizeof(sig::CAT_NAMES) / sizeof(sig::CAT_NAMES[0]);

inline uint16_t rd16(const uint8_t* p) { return (uint16_t)(p[0] | (p[1] << 8)); }
inline uint32_t rd32(const uint8_t* p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }

inline bool keyPinned(const uint8_t pk[32]) { for (int i = 0; i < 32; i++) if (pk[i]) return true; return false; }
inline uint32_t versionOf(const uint8_t* b, size_t n) { return n >= HEAD ? rd32(b + 8) : 0; }

// Is this a bundle we may use? nullptr = yes, else the reason. Call before load().
inline const char* verify(const uint8_t* b, size_t n, const uint8_t pk[32], uint32_t newerThan) {
  if (!keyPinned(pk)) return "this firmware has no signing key pinned, so it takes no signature updates";
  if (n < HEAD + COUNTS + SIGLEN || n > MAX_SIZE || memcmp(b, "SSG1", 4) || rd16(b + 4) != 1) return "not a signature bundle";
  if (rd32(b + 12) != n - HEAD - SIGLEN) return "the file is cut short or has extra bytes";
  if (crypto_sign_verify_detached(b + n - SIGLEN, b, n - SIGLEN, pk) != 0) return "the signature is not the project's";
  if (rd16(b + 6) != NCATS) return "made for a firmware with a different category list: update the firmware";
  if (rd32(b + 8) <= newerThan) return "not newer than the signatures already in use";
  return nullptr;
}

// Tables built from a bundle. They point into the bundle's bytes (strings), so keep those alive too.
struct Loaded { sig::Tables t{}; void* mem = nullptr; };
inline void release(Loaded& l) { free(l.mem); l.mem = nullptr; l.t = sig::Tables{}; }

// Build tables from a verified bundle. Every offset and index is still checked: nullptr = ok, else why not.
inline const char* load(const uint8_t* b, size_t n, Loaded& out) {
  if (n < HEAD + COUNTS + SIGLEN) return "not a signature bundle";
  const uint8_t* body = b + HEAD; const size_t blen = n - HEAD - SIGLEN;
  uint16_t c[8]; for (int i = 0; i < 8; i++) c[i] = rd16(body + 2 * i);
  const uint32_t plen = rd32(body + 16);
  static const uint8_t ROW[8] = {11, 9, 9, 8, 8, 8, 8, 6};
  size_t rows = 0; for (int i = 0; i < 8; i++) rows += (size_t)c[i] * ROW[i];
  if (COUNTS + rows + plen != blen || (plen && body[blen - 1] != 0)) return "tables do not fit the file";
  const char* pool = (const char*)body + COUNTS + rows;
  const uint8_t* p = body + COUNTS;

  auto up8 = [](size_t x) { return (x + 7) & ~(size_t)7; };
  const size_t szMac = up8(c[0] * sizeof(sig::MacSig)), szStr = up8(c[1] * sizeof(sig::StrSig)), szU16 = up8(c[2] * sizeof(sig::U16Sig)),
               szU128 = up8(c[3] * sizeof(sig::U128Sig)), szRange = up8(c[4] * sizeof(sig::RangeSig)),
               szMfr = up8(c[5] * sizeof(sig::DataSig)), szSvc = up8(c[6] * sizeof(sig::DataSig)), szLab = up8(c[7] * sizeof(sig::Label));
  uint8_t* mem = (uint8_t*)calloc(1, szMac + szStr + szU16 + szU128 + szRange + szMfr + szSvc + szLab + 8);
  if (!mem) return "not enough memory";
  auto* mac = (sig::MacSig*)mem; auto* str = (sig::StrSig*)(mem + szMac); auto* u16 = (sig::U16Sig*)((uint8_t*)str + szStr);
  auto* u128 = (sig::U128Sig*)((uint8_t*)u16 + szU16); auto* range = (sig::RangeSig*)((uint8_t*)u128 + szU128);
  auto* mfr = (sig::DataSig*)((uint8_t*)range + szRange); auto* svc = (sig::DataSig*)((uint8_t*)mfr + szMfr);
  auto* lab = (sig::Label*)((uint8_t*)svc + szSvc);
  const char* err = nullptr;                 // the first problem found is the one reported
  auto text = [&](uint32_t off) -> const char* { if (off >= plen) { if (!err) err = "a text offset points outside the file"; return ""; } return pool + off; };
  auto cat = [&](uint8_t x) -> uint8_t { if (x >= NCATS && !err) err = "a row names an unknown category"; return x; };

  for (uint16_t i = 0; i < c[0]; i++, p += 11) { memcpy(mac[i].b, p, 6); mac[i].nibbles = p[6]; mac[i].cat = cat(p[7]); mac[i].weight = p[8]; mac[i].id = rd16(p + 9);
                                                 if ((p[6] == 0 || p[6] > 12) && !err) err = "a MAC prefix has an impossible length"; }
  for (uint16_t i = 0; i < c[1]; i++, p += 9) { str[i].s = text(rd32(p)); str[i].kind = p[4]; str[i].cat = cat(p[5]); str[i].weight = p[6]; str[i].id = rd16(p + 7);
                                                if ((p[4] > sig::SK_SSID_WORD || !*str[i].s) && !err) err = "a text rule is not valid"; }
  for (uint16_t i = 0; i < c[2]; i++, p += 9) { u16[i].v = rd16(p); u16[i].kind = p[2]; u16[i].cat = cat(p[3]); u16[i].weight = p[4]; u16[i].id = rd16(p + 5);
                                                u16[i].and_uuid16 = rd16(p + 7); if (p[2] > sig::UK_UUID16 && !err) err = "a 16-bit rule is not valid"; }
  for (uint16_t i = 0; i < c[3]; i++, p += 8) { u128[i].uuid = text(rd32(p)); u128[i].cat = cat(p[4]); u128[i].weight = p[5]; u128[i].id = rd16(p + 6); }
  for (uint16_t i = 0; i < c[4]; i++, p += 8) { range[i].lo = rd16(p); range[i].hi = rd16(p + 2); range[i].cat = cat(p[4]); range[i].weight = p[5]; range[i].id = rd16(p + 6); }
  for (int k = 0; k < 2; k++) { sig::DataSig* d = k ? svc : mfr;
    for (uint16_t i = 0; i < c[5 + k]; i++, p += 8) { d[i].key = rd16(p); d[i].offset = p[2]; d[i].byte = p[3]; d[i].cat = cat(p[4]); d[i].weight = p[5]; d[i].id = rd16(p + 6); } }
  for (uint16_t i = 0; i < c[7]; i++, p += 6) { lab[i].id = rd16(p); lab[i].text = text(rd32(p + 2));
                                                if (i && lab[i].id <= lab[i - 1].id && !err) err = "labels are not in order"; }
  if (err) { free(mem); return err; }
  out.mem = mem;
  out.t = sig::Tables{mac, c[0], str, c[1], u16, c[2], u128, c[3], range, c[4], mfr, c[5], svc, c[6], lab, c[7], rd32(b + 8)};
  return nullptr;
}

}  // namespace sigb
