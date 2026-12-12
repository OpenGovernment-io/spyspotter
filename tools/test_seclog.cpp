// Host test for firmware/lib/common/seclog.h against the same fixed vectors as tools/tests/test_seclog.py
// (which makes them with PyNaCl): what the device writes is what the tools read.
// g++ -std=c++17 -Wall -Wextra -I firmware/lib/common tools/test_seclog.cpp -lsodium -o /tmp/tl && /tmp/tl
#include <cstdio>
#include <string>
#include "seclog.h"
static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

int main() {
  if (sodium_init() < 0) { printf("sodium_init failed\n"); return 1; }
  const char* line = "{\"a\":1}";

  char h[seclog::HASH_B64]; seclog::lineHash(line, strlen(line), h);
  CHECK(std::string(h) == "AVq9f1zFei3ZS3WQ8ErYCEJzkF7jPsXOvq5iJ2qX+GI=");

  uint8_t seed[32]; for (int i = 0; i < 32; i++) seed[i] = (uint8_t)i;        // the sample device's throwaway key
  seclog::Signer s; seclog::signerFromSeed(s, seed);
  char sig[seclog::SIG_B64], key[seclog::KEY_B64];
  CHECK(seclog::anchorSign(s, "det-01", 7, "", sig, key));
  CHECK(std::string(key) == "A6EHv/POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg=");
  CHECK(std::string(sig) == "Bss5Y2Sq0zHQgW4cCHNkkX9LVrWv3PiKV+CZ3YZvMJZtiEuIqSHv67elK/Zsq8eYmzfCw3QaQV+aSbXAfg0XCg==");
  { seclog::Signer none; CHECK(!seclog::anchorSign(none, "det-01", 7, "", sig, key)); }
  { char sig2[seclog::SIG_B64]; CHECK(seclog::anchorSign(s, "det-01", 8, "", sig2, key) && std::string(sig2) != sig); }   // seq is signed

  uint8_t ownerSk[32], ephSk[32], ownerPk[32];
  for (int i = 0; i < 32; i++) { ownerSk[i] = (uint8_t)(32 + i); ephSk[i] = (uint8_t)(64 + i); }
  crypto_scalarmult_base(ownerPk, ownerSk);
  char pkB64[seclog::KEY_B64]; seclog::b64(ownerPk, 32, pkB64, sizeof pkB64);
  CHECK(std::string(pkB64) == "NYBy1jZYgNGu6jKa35EhODhR7SGijjt16WXQ0s0WYlQ=");
  uint8_t back[32]; CHECK(seclog::unb64(pkB64, back, 32) && !memcmp(back, ownerPk, 32));
  CHECK(!seclog::unb64("abc", back, 32) && !seclog::unb64("", back, 32));

  seclog::Sealer z;
  CHECK(seclog::sealStartWith(z, ownerPk, ephSk));
  CHECK(std::string(z.header) == "#SEAL1 eaYx7t4b+cmPEgMs3q3Q56B5OY/HhriMyEbsia+FpRo=");
  { bool wiped = true; for (int i = 0; i < 32; i++) if (ephSk[i]) wiped = false; CHECK(wiped); }   // the device can't reopen its log
  char out[256]; uint8_t work[64];
  size_t n = seclog::sealLine(z, line, strlen(line), out, sizeof out, work);
  CHECK(n == strlen(out) && std::string(out) == "#E 0 6aTtjIwNxuZOodp96Vf0aryzYdgaPsE=");
  n = seclog::sealLine(z, line, strlen(line), out, sizeof out, work);
  CHECK(n && std::string(out).rfind("#E 1 ", 0) == 0 && std::string(out) != "#E 1 6aTtjIwNxuZOodp96Vf0aryzYdgaPsE=");   // new nonce
  CHECK(seclog::sealLine(z, line, strlen(line), out, 10, work) == 0);          // too small: nothing written
  { seclog::Sealer off; CHECK(seclog::sealLine(off, line, strlen(line), out, sizeof out, work) == 0); }
  CHECK(seclog::sealedSize(1024) <= 1420);                                     // the scanner's buffer is 1500

  printf(fails ? "%d FAILED\n" : "ALL PASSED\n", fails);
  return fails != 0;
}
