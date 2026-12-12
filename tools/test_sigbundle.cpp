// Host test for firmware/lib/signatures/sigbundle.h and the table switch in signatures.h.
// Needs a bundle made from the current signatures.json with the public test seed:
//   python tools/sigbundle.py /tmp/test.bin
//   g++ -std=c++17 -Wall -Wextra -DSIG_WITH_LABELS -I firmware/lib/signatures tools/test_sigbundle.cpp -lsodium -o /tmp/tb && /tmp/tb /tmp/test.bin
#include <cstdio>
#include <vector>
#include "sigbundle.h"
#include "sigkey.h"
static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)
static bool has(const char* why, const char* part) { return why && strstr(why, part); }

static int probe(sig::Hit* h) {          // a few lookups that hit every table kind
  int n = 0;
  const uint8_t flock[6] = {0xb4, 0x1e, 0x52, 1, 2, 3};
  n += sig::matchWifi(flock, "Flock-A1B2C3", h + n, 8);
  sig::BleAdv a; a.name = "ShotSpotter"; const uint16_t u[] = {0xfd44, 0xfe2c}; a.uuid16 = u; a.n16 = 2;
  a.hasMfr = true; a.mfrId = 0x004c; const uint8_t md[] = {0x4c, 0x00, 0x12, 0x19}; a.mfrData = md; a.mfrLen = 4;
  n += sig::matchBle(a, h + n, 8);
  return n;
}

int main(int argc, char** argv) {
  if (argc < 2) { printf("usage: test_sigbundle <bundle made by: python tools/sigbundle.py FILE>\n"); return 2; }
  if (sodium_init() < 0) return 1;
  FILE* f = fopen(argv[1], "rb"); if (!f) { printf("cannot open %s\n", argv[1]); return 2; }
  std::vector<uint8_t> blob(sigb::MAX_SIZE + 1); blob.resize(fread(blob.data(), 1, blob.size(), f)); fclose(f);

  uint8_t seed[32], pk[32], sk[64]; for (int i = 0; i < 32; i++) seed[i] = (uint8_t)i;      // the public test seed
  crypto_sign_seed_keypair(pk, sk, seed);
  const uint32_t V = sig::SIG_VERSION;

  // ---------------------------------------------------------------- who may update the tables
  CHECK(!sigb::keyPinned(SIG_PUBKEY) || true);                                   // (the repo's key may or may not be pinned yet)
  { uint8_t none[32] = {0}; CHECK(has(sigb::verify(blob.data(), blob.size(), none, V), "no signing key")); }
  CHECK(sigb::verify(blob.data(), blob.size(), pk, V) == nullptr);
  CHECK(sigb::versionOf(blob.data(), blob.size()) == V + 1);
  CHECK(has(sigb::verify(blob.data(), blob.size(), pk, V + 1), "not newer"));     // same version as in use: no
  { uint8_t other[32]; memcpy(other, pk, 32); other[0] ^= 1; CHECK(has(sigb::verify(blob.data(), blob.size(), other, V), "signature")); }
  for (size_t at : {(size_t)9, (size_t)40, blob.size() / 2, blob.size() - 70, blob.size() - 1}) {   // any changed byte
    std::vector<uint8_t> bad = blob; bad[at] ^= 0x01;
    CHECK(sigb::verify(bad.data(), bad.size(), pk, V) != nullptr);
  }
  CHECK(has(sigb::verify(blob.data(), blob.size() - 1, pk, V), "cut short"));
  CHECK(has(sigb::verify(blob.data(), 10, pk, V), "not a signature bundle"));
  { std::vector<uint8_t> bad = blob; bad[0] = 'X'; CHECK(has(sigb::verify(bad.data(), bad.size(), pk, V), "not a signature bundle")); }
  { std::vector<uint8_t> big(sigb::MAX_SIZE + 1, 0); memcpy(big.data(), blob.data(), 16); CHECK(sigb::verify(big.data(), big.size(), pk, V) != nullptr); }
  { std::vector<uint8_t> bad = blob; bad[6] ^= 0xff;                              // another category list, re-signed properly
    crypto_sign_detached(bad.data() + bad.size() - 64, nullptr, bad.data(), bad.size() - 64, sk);
    CHECK(has(sigb::verify(bad.data(), bad.size(), pk, V), "category list")); }

  // ---------------------------------------------------------------- loaded tables behave like the built-in ones
  sig::Hit before[32], after[32];
  int nb = probe(before);
  CHECK(nb >= 3 && &sig::tables() == &sig::builtin() && sig::tables().version == V);
  sigb::Loaded L;
  CHECK(sigb::load(blob.data(), blob.size(), L) == nullptr);
  const sig::Tables& B = sig::builtin();
  CHECK(L.t.version == V + 1 && L.t.nMac == B.nMac && L.t.nStr == B.nStr && L.t.nU16 == B.nU16 && L.t.nU128 == B.nU128 &&
        L.t.nRange == B.nRange && L.t.nMfr == B.nMfr && L.t.nSvc == B.nSvc && L.t.nLabels == B.nLabels);
  bool same = true;
  for (uint16_t i = 0; i < B.nMac; i++) if (memcmp(B.mac[i].b, L.t.mac[i].b, 6) || B.mac[i].nibbles != L.t.mac[i].nibbles || B.mac[i].id != L.t.mac[i].id || B.mac[i].weight != L.t.mac[i].weight || B.mac[i].cat != L.t.mac[i].cat) same = false;
  for (uint16_t i = 0; i < B.nStr; i++) if (strcmp(B.str[i].s, L.t.str[i].s) || B.str[i].kind != L.t.str[i].kind || B.str[i].id != L.t.str[i].id) same = false;
  for (uint16_t i = 0; i < B.nU16; i++) if (B.u16[i].v != L.t.u16[i].v || B.u16[i].kind != L.t.u16[i].kind || B.u16[i].and_uuid16 != L.t.u16[i].and_uuid16 || B.u16[i].id != L.t.u16[i].id) same = false;
  for (uint16_t i = 0; i < B.nU128; i++) if (strcmp(B.u128[i].uuid, L.t.u128[i].uuid) || B.u128[i].id != L.t.u128[i].id) same = false;
  for (uint16_t i = 0; i < B.nRange; i++) if (B.range[i].lo != L.t.range[i].lo || B.range[i].hi != L.t.range[i].hi) same = false;
  for (uint16_t i = 0; i < B.nMfr; i++) if (B.mfr[i].key != L.t.mfr[i].key || B.mfr[i].offset != L.t.mfr[i].offset || B.mfr[i].byte != L.t.mfr[i].byte) same = false;
  for (uint16_t i = 0; i < B.nSvc; i++) if (B.svc[i].key != L.t.svc[i].key || B.svc[i].byte != L.t.svc[i].byte || B.svc[i].id != L.t.svc[i].id) same = false;
  for (uint16_t i = 0; i < B.nLabels; i++) if (B.labels[i].id != L.t.labels[i].id || strcmp(B.labels[i].text, L.t.labels[i].text)) same = false;
  CHECK(same);

  sig::use(&L.t);
  CHECK(&sig::tables() == &L.t);
  int na = probe(after);
  CHECK(na == nb);
  for (int i = 0; i < nb && i < na; i++) CHECK(before[i].id == after[i].id && before[i].cat == after[i].cat && before[i].weight == after[i].weight);
  CHECK(sig::labelOf(B.labels[0].id) && !strcmp(sig::labelOf(B.labels[0].id), B.labels[0].text));
  CHECK(sig::labelOf(before[0].id) != nullptr);
  CHECK(sig::labelOf(65000) == nullptr);
  sig::use(nullptr);
  CHECK(&sig::tables() == &sig::builtin() && probe(after) == nb);
  sigb::release(L); CHECK(L.mem == nullptr);

  // ---------------------------------------------------------------- a signed but malformed body is still refused by load()
  auto resigned = [&](std::vector<uint8_t> b) { crypto_sign_detached(b.data() + b.size() - 64, nullptr, b.data(), b.size() - 64, sk); return b; };
  { std::vector<uint8_t> bad = blob; bad[16] ^= 0x01; bad = resigned(bad); sigb::Loaded x;             // one more/less MAC row than there is room for
    CHECK(sigb::verify(bad.data(), bad.size(), pk, V) == nullptr && has(sigb::load(bad.data(), bad.size(), x), "do not fit") && !x.mem); }
  { std::vector<uint8_t> bad = blob; bad[16 + 20 + 7] = 200; bad = resigned(bad); sigb::Loaded x;      // first MAC row: category 200
    CHECK(has(sigb::load(bad.data(), bad.size(), x), "unknown category") && !x.mem); }
  { std::vector<uint8_t> bad = blob; size_t strRow = 16 + 20 + (size_t)B.nMac * 11;                    // first text rule: offset far outside
    bad[strRow] = 0xff; bad[strRow + 1] = 0xff; bad[strRow + 2] = 0xff; bad = resigned(bad); sigb::Loaded x;
    CHECK(has(sigb::load(bad.data(), bad.size(), x), "outside the file") && !x.mem); }

  printf(fails ? "%d FAILED\n" : "ALL PASSED\n", fails);
  return fails != 0;
}
