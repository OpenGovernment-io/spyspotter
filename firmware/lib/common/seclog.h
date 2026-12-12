#pragma once
// Log protection (SSDF 1.2, firmware 0.7.0): the hash chain with signed anchors, and the sealed log.
// Formats and what they do and don't prove: tools/seclog.py (the reading side) and docs/DATA_FORMAT.md.
// Needs libsodium (ships with Arduino-ESP32; on a PC: libsodium-dev). No Arduino calls: host test
// tools/test_seclog.cpp checks it against the same fixed vectors as tools/tests/test_seclog.py.
#include <sodium.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace seclog {

constexpr size_t HASH_B64 = 45;             // 44 characters + NUL
constexpr size_t KEY_B64 = 45;
constexpr size_t SIG_B64 = 89;              // 88 characters + NUL

inline void b64(const uint8_t* in, size_t n, char* out, size_t cap) {
  sodium_bin2base64(out, cap, in, n, sodium_base64_VARIANT_ORIGINAL);
}
inline bool unb64(const char* in, uint8_t* out, size_t want) {
  size_t got = 0;
  return sodium_base642bin(out, want, in, strlen(in), nullptr, &got, nullptr, sodium_base64_VARIANT_ORIGINAL) == 0 && got == want;
}

// ---------------------------------------------------------------- hash chain
// chain.prev of the NEXT record = base64 SHA-256 of this record's line, exactly as written (no newline).
inline void lineHash(const char* line, size_t n, char out[HASH_B64]) {
  uint8_t h[crypto_hash_sha256_BYTES];
  crypto_hash_sha256(h, (const uint8_t*)line, n);
  b64(h, sizeof h, out, HASH_B64);
}

// The device's signing key: an Ed25519 seed (32 bytes, kept in NVS) expanded once at boot.
struct Signer { uint8_t pk[crypto_sign_PUBLICKEYBYTES]; uint8_t sk[crypto_sign_SECRETKEYBYTES]; bool ok = false; };
inline void signerFromSeed(Signer& s, const uint8_t seed[32]) { s.ok = crypto_sign_seed_keypair(s.pk, s.sk, seed) == 0; }

// Anchor: signs "SSDF-ANCHOR1|<device.id>|<seq>|<prev>". prev commits to every earlier record.
inline bool anchorSign(const Signer& s, const char* dev, uint32_t seq, const char* prev, char sig[SIG_B64], char key[KEY_B64]) {
  if (!s.ok) return false;
  char msg[160];
  int n = snprintf(msg, sizeof msg, "SSDF-ANCHOR1|%s|%lu|%s", dev, (unsigned long)seq, prev);
  if (n <= 0 || n >= (int)sizeof msg) return false;
  uint8_t raw[crypto_sign_BYTES];
  if (crypto_sign_detached(raw, nullptr, (const uint8_t*)msg, (size_t)n, s.sk) != 0) return false;
  b64(raw, sizeof raw, sig, SIG_B64); b64(s.pk, sizeof s.pk, key, KEY_B64);
  return true;
}

// ---------------------------------------------------------------- sealed log
// One ephemeral X25519 key pair per boot; the shared key with the owner's public key is kept, the
// ephemeral secret is wiped. So the device can add to its log but never read it back.
//   header   "#SEAL1 <base64 ephemeral public key>"
//   record   "#E <n> <base64 crypto_box(line)>"       nonce = n (8 bytes little-endian) + 16 zero bytes
struct Sealer { uint8_t k[crypto_box_BEFORENMBYTES]; uint64_t n = 0; bool on = false; char header[7 + KEY_B64]; };

inline bool sealStartWith(Sealer& s, const uint8_t ownerPk[32], uint8_t ephSk[32]) {
  uint8_t ephPk[crypto_box_PUBLICKEYBYTES];
  crypto_scalarmult_base(ephPk, ephSk);
  s.on = crypto_box_beforenm(s.k, ownerPk, ephSk) == 0;
  sodium_memzero(ephSk, 32);
  s.n = 0;
  memcpy(s.header, "#SEAL1 ", 7); b64(ephPk, sizeof ephPk, s.header + 7, KEY_B64);
  return s.on;
}
inline bool sealStart(Sealer& s, const uint8_t ownerPk[32]) {
  uint8_t sk[32]; randombytes_buf(sk, sizeof sk);
  return sealStartWith(s, ownerPk, sk);
}
// Room needed for a sealed line of 'len' characters, NUL included.
inline size_t sealedSize(size_t len) { return 3 + 20 + 1 + sodium_base64_ENCODED_LEN(len + crypto_box_MACBYTES, sodium_base64_VARIANT_ORIGINAL); }

// -> characters written (0 if it doesn't fit or sealing is off). 'work' must hold len + 16 bytes.
inline size_t sealLine(Sealer& s, const char* line, size_t len, char* out, size_t cap, uint8_t* work) {
  if (!s.on || sealedSize(len) > cap) return 0;
  uint8_t nonce[crypto_box_NONCEBYTES] = {0};
  for (int i = 0; i < 8; i++) nonce[i] = (uint8_t)(s.n >> (8 * i));
  if (crypto_box_easy_afternm(work, (const uint8_t*)line, len, nonce, s.k) != 0) return 0;
  int head = snprintf(out, cap, "#E %llu ", (unsigned long long)s.n);
  b64(work, len + crypto_box_MACBYTES, out + head, cap - head);
  s.n++;
  return strlen(out);
}

}  // namespace seclog
