#pragma once
// Upload batches (firmware 0.12.0, Pro / Sweep bridge). Two kinds, both libsodium sealed boxes, so the server
// only ever holds ciphertext:
//
//   private       crypto_box_seal(owner_pk, log lines)            -> upload_url (/dav/device/), read by `spy pull`
//   contributor   crypto_box_seal(project_pk, "SSU1" | account_pk (32) | ed25519_sig("SSU1" | payload) (64) | payload)
//                 payload = {"v":1,"name":..,"listed":..,"client":..,"records":[...]}   -> /dav/contrib/,
//                 read by `spy pull --contrib`. Same bytes as tools/contrib.py and tools/upload/crypto.js.
//
// Both are built in place in one buffer, because the bridge has little memory to spare. Needs libsodium, no
// Arduino calls: host test tools/test_upload.cpp (its output is opened by tools/tests/test_upload_fw.py).
// The UART side of an upload (UP,... lines) is described in protocol.h.
#include <sodium.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace upl {

// Where contributor batches go, and whose key seals them. The key is tools/upload/project.json's public_key
// (tools/tests/test_upload_fw.py keeps the two equal): pinned in the firmware so a device never asks the
// server for it.
static const char CONTRIB_URL[] = "https://opengovernment.io/surveillance/dav/contrib/";
static const char PROJECT_PK_B64[] = "dAphxF2/ybBA3WIgSWJ2hb0RrhCmpE3MD3lUh6X2vW8=";

// The only categories a contributor's device sends: fixed infrastructure (CLAUDE.md rule 5, ssdf.PUBLIC_ALLOWED).
static const char* const PUBLIC_CATS[] = {"FLOCK", "ALPR", "ACOUSTIC", "CRIME_CENTER", "ROADSIDE"};
inline bool isPublic(const char* cat) {
  if (!cat) return false;
  for (const char* c : PUBLIC_CATS) if (!strcmp(c, cat)) return true;
  return false;
}

constexpr size_t SEAL = crypto_box_SEALBYTES;              // 48: ephemeral public key + MAC, in front
constexpr size_t CONTRIB_HEAD = 4 + 32 + 64;               // "SSU1", account public key, signature
constexpr size_t NAME_LEN = 37;                            // 32 hex + ".bin" + NUL

// CRC-32 (IEEE, the zlib one) over the lines of a session, so a line the UART dropped is noticed.
inline uint32_t crc32(uint32_t crc, const uint8_t* p, size_t n) {
  crc = ~crc;
  while (n--) { crc ^= *p++; for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u))); }
  return ~crc;
}

// A random file name, the form the contributor inbox insists on: nobody can guess or list another's batch.
inline void batchName(char out[NAME_LEN]) {
  uint8_t r[16]; randombytes_buf(r, sizeof r);
  sodium_bin2hex(out, 33, r, sizeof r);
  memcpy(out + 32, ".bin", 5);
}

// Account id as tools/contrib.py account_id(): lowercase base32 of the first 10 bytes of sha256(public key).
inline void accountId(const uint8_t pk[32], char out[17]) {
  static const char A[] = "abcdefghijklmnopqrstuvwxyz234567";
  uint8_t h[crypto_hash_sha256_BYTES];
  crypto_hash_sha256(h, pk, 32);
  for (int i = 0; i < 16; i++) {                           // 80 bits -> 16 characters of 5 bits
    int bit = i * 5, b = bit >> 3, sh = bit & 7;
    uint16_t w = (uint16_t)(h[b] << 8) | (b + 1 < 10 ? h[b + 1] : 0);
    out[i] = A[(w >> (11 - sh)) & 31];
  }
  out[16] = 0;
}
inline bool accountIdFromSeed(const uint8_t seed[32], char out[17]) {
  uint8_t pk[crypto_sign_PUBLICKEYBYTES], sk[crypto_sign_SECRETKEYBYTES];
  if (crypto_sign_seed_keypair(pk, sk, seed) != 0) return false;
  accountId(pk, out); sodium_memzero(sk, sizeof sk);
  return true;
}

// One batch being filled. The caller owns the buffer; text starts SEAL (private) or SEAL + CONTRIB_HEAD
// (contributor) bytes in, so sealing needs no second buffer.
struct Batch {
  uint8_t* buf = nullptr; size_t cap = 0, len = 0;         // len = bytes used, counted from buf
  int lines = 0; bool contrib = false;
};

// ---------------------------------------------------------------- private (the owner's own log)
inline void privateBegin(Batch& b, uint8_t* buf, size_t cap) { b = Batch(); b.buf = buf; b.cap = cap; b.len = SEAL; }
inline bool privateAdd(Batch& b, const char* line, size_t n) {
  if (!b.buf || b.len + n + 1 > b.cap) return false;
  memcpy(b.buf + b.len, line, n); b.buf[b.len + n] = '\n'; b.len += n + 1; b.lines++;
  return true;
}
// -> size of the sealed batch at buf[0], or 0.
inline size_t privateFinish(Batch& b, const uint8_t ownerPk[32]) {
  if (!b.buf || b.len <= SEAL) return 0;
  return crypto_box_seal(b.buf, b.buf + SEAL, b.len - SEAL, ownerPk) == 0 ? b.len : 0;
}

// ---------------------------------------------------------------- contributor (signed + sealed to the project)
// name: the leaderboard name or "" (anon). settings.h only lets [A-Za-z0-9 _.-] through, and 'client' is ours,
// so neither needs JSON escaping; anything else is refused here rather than written into the JSON.
inline bool plainText(const char* s) {
  for (; *s; s++) if (*s == '"' || *s == '\\' || (unsigned char)*s < 0x20 || (unsigned char)*s > 0x7e) return false;
  return true;
}
inline bool contribBegin(Batch& b, uint8_t* buf, size_t cap, const char* name, bool listed, const char* client) {
  b = Batch(); b.contrib = true;
  if (!name || !client || !plainText(name) || !plainText(client)) return false;
  const size_t at = SEAL + CONTRIB_HEAD;
  if (cap < at + 160) return false;
  int n = name[0]
    ? snprintf((char*)buf + at, cap - at, "{\"v\":1,\"name\":\"%s\",\"listed\":%s,\"client\":\"%s\",\"records\":[", name, listed ? "true" : "false", client)
    : snprintf((char*)buf + at, cap - at, "{\"v\":1,\"name\":null,\"listed\":%s,\"client\":\"%s\",\"records\":[", listed ? "true" : "false", client);
  if (n <= 0 || (size_t)n >= cap - at) return false;
  b.buf = buf; b.cap = cap; b.len = at + (size_t)n;
  return true;
}
// One SSDF record, already one line of JSON (the scanner checks that). Leaves room for the closing "]}".
inline bool contribAdd(Batch& b, const char* line, size_t n) {
  if (!b.buf || n < 2 || line[0] != '{' || line[n - 1] != '}') return false;
  if (b.len + n + 1 + 2 > b.cap) return false;
  if (b.lines) b.buf[b.len++] = ',';
  memcpy(b.buf + b.len, line, n); b.len += n; b.lines++;
  return true;
}
// -> size of the sealed batch at buf[0], or 0. The account's secret key is wiped before returning.
inline size_t contribFinish(Batch& b, const uint8_t seed[32], const uint8_t projectPk[32]) {
  if (!b.buf || !b.contrib || b.len + 2 > b.cap) return 0;
  b.buf[b.len++] = ']'; b.buf[b.len++] = '}';
  uint8_t* head = b.buf + SEAL;                            // "SSU1" | pk | sig | payload
  uint8_t* payload = head + CONTRIB_HEAD;
  size_t plen = b.len - SEAL - CONTRIB_HEAD;
  uint8_t pk[crypto_sign_PUBLICKEYBYTES], sk[crypto_sign_SECRETKEYBYTES], sig[crypto_sign_BYTES];
  if (crypto_sign_seed_keypair(pk, sk, seed) != 0) return 0;
  // The signature covers "SSU1" | payload, which must be one run of bytes: borrow the 4 bytes just before
  // the payload (the end of the signature's own slot, still empty) for the tag while signing.
  memcpy(payload - 4, "SSU1", 4);
  int bad = crypto_sign_detached(sig, nullptr, payload - 4, plen + 4, sk);
  sodium_memzero(sk, sizeof sk);
  if (bad) return 0;
  memcpy(head, "SSU1", 4); memcpy(head + 4, pk, 32); memcpy(head + 36, sig, 64);
  return crypto_box_seal(b.buf, head, b.len - SEAL, projectPk) == 0 ? b.len : 0;
}

}  // namespace upl
