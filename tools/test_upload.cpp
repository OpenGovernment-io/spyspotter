// Host test for firmware/lib/common/upload.h: the batches the bridge uploads.
// g++ -std=c++17 -Wall -Wextra -I firmware/lib/common tools/test_upload.cpp -lsodium -o /tmp/tup && /tmp/tup [DIR]
// With DIR it also writes fw_private.bin, fw_contrib.bin and fw_contrib_anon.bin there, which
// tools/tests/test_upload_fw.py opens with the same code `spy pull` uses (PyNaCl): what the device sends is
// what the tools read. Keys are throwaway test keys: owner / project secret = bytes 32..63, account seed 0..31.
#include <cstdio>
#include <string>
#include <vector>
#include "upload.h"
static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

static void save(const char* dir, const char* name, const uint8_t* p, size_t n) {
  if (!dir) return;
  std::string path = std::string(dir) + "/" + name;
  FILE* f = fopen(path.c_str(), "wb");
  if (!f || fwrite(p, 1, n, f) != n) { printf("FAIL cannot write %s\n", path.c_str()); fails++; }
  if (f) fclose(f);
}

int main(int argc, char** argv) {
  if (sodium_init() < 0) { printf("sodium_init failed\n"); return 1; }
  const char* dir = argc > 1 ? argv[1] : nullptr;

  CHECK(upl::crc32(0, (const uint8_t*)"123456789", 9) == 0xCBF43926u);
  { uint32_t c = upl::crc32(0, (const uint8_t*)"1234", 4); CHECK(upl::crc32(c, (const uint8_t*)"56789", 5) == 0xCBF43926u); }   // runs on
  CHECK(upl::isPublic("FLOCK") && upl::isPublic("ROADSIDE") && !upl::isPublic("TRACKER") && !upl::isPublic("DEVICE") && !upl::isPublic(nullptr));

  char n1[upl::NAME_LEN], n2[upl::NAME_LEN];
  upl::batchName(n1); upl::batchName(n2);
  CHECK(strlen(n1) == 36 && !strcmp(n1 + 32, ".bin") && strcmp(n1, n2));
  for (int i = 0; i < 32; i++) CHECK((n1[i] >= '0' && n1[i] <= '9') || (n1[i] >= 'a' && n1[i] <= 'f'));

  uint8_t sk[32], pk[32], seed[32];
  for (int i = 0; i < 32; i++) { sk[i] = (uint8_t)(32 + i); seed[i] = (uint8_t)i; }
  crypto_scalarmult_base(pk, sk);
  char id[17]; CHECK(upl::accountIdFromSeed(seed, id));
  CHECK(std::string(id) == "kzdvvj2umnduyauf");

  const char* r1 = "{\"ssdf\":\"1.5\",\"device\":{\"id\":\"det-01\",\"tier\":\"pro\",\"firmware\":\"0.12.0\"},\"seq\":7,\"time\":\"2026-11-19T12:00:00Z\","
                   "\"location\":{\"lat\":41.3083,\"lon\":-72.9279},\"sensor\":\"wifi\",\"category\":\"FLOCK\",\"label\":\"Flock Safety camera\","
                   "\"confidence\":{\"tier\":\"high\",\"weight\":90},\"target\":{\"mac\":\"70:c9:4e:00:00:01\"}}";
  const char* r2 = "{\"ssdf\":\"1.5\",\"device\":{\"id\":\"det-01\",\"tier\":\"pro\",\"firmware\":\"0.12.0\"},\"seq\":8,\"time\":\"2026-11-19T12:01:00Z\","
                   "\"location\":{\"lat\":41.3090,\"lon\":-72.9281},\"sensor\":\"ble\",\"category\":\"ALPR\",\"label\":\"ALPR camera\","
                   "\"confidence\":{\"tier\":\"high\",\"weight\":80},\"target\":{\"mac\":\"aa:bb:cc:00:00:02\"}}";

  // ---- private: the lines, sealed in place
  {
    std::vector<uint8_t> buf(1024); upl::Batch b;
    upl::privateBegin(b, buf.data(), buf.size());
    CHECK(upl::privateFinish(b, pk) == 0);                               // nothing in it
    CHECK(upl::privateAdd(b, r1, strlen(r1)) && upl::privateAdd(b, "#SEAL1 abc", 10) && upl::privateAdd(b, r2, strlen(r2)));
    size_t before = b.len;
    CHECK(!upl::privateAdd(b, r1, 2000) && b.len == before && b.lines == 3);   // too big: refused, nothing changed
    size_t n = upl::privateFinish(b, pk);
    CHECK(n == before && n == upl::SEAL + strlen(r1) + 1 + 10 + 1 + strlen(r2) + 1);
    std::vector<uint8_t> out(n);
    CHECK(n && crypto_box_seal_open(out.data(), buf.data(), n, pk, sk) == 0);
    std::string text((const char*)out.data(), n - upl::SEAL);
    CHECK(text == std::string(r1) + "\n#SEAL1 abc\n" + r2 + "\n");
    save(dir, "fw_private.bin", buf.data(), n);
  }

  // ---- contributor: signed by the account, sealed to the project
  for (int anon = 0; anon < 2; anon++) {
    std::vector<uint8_t> buf(2048); upl::Batch b;
    CHECK(upl::contribBegin(b, buf.data(), buf.size(), anon ? "" : "Elm St watch", !anon, "spy-fw/0.12.0"));
    CHECK(!upl::contribAdd(b, "not json", 8) && !upl::contribAdd(b, "{", 1));
    CHECK(upl::contribAdd(b, r1, strlen(r1)) && upl::contribAdd(b, r2, strlen(r2)) && b.lines == 2);
    size_t n = upl::contribFinish(b, seed, pk);
    CHECK(n > upl::SEAL + upl::CONTRIB_HEAD);
    std::vector<uint8_t> out(n);
    CHECK(n && crypto_box_seal_open(out.data(), buf.data(), n, pk, sk) == 0);
    size_t plain = n - upl::SEAL, plen = plain - upl::CONTRIB_HEAD;
    CHECK(!memcmp(out.data(), "SSU1", 4));
    std::vector<uint8_t> signedPart(4 + plen);
    memcpy(signedPart.data(), "SSU1", 4); memcpy(signedPart.data() + 4, out.data() + upl::CONTRIB_HEAD, plen);
    CHECK(crypto_sign_verify_detached(out.data() + 36, signedPart.data(), signedPart.size(), out.data() + 4) == 0);
    char got[17]; upl::accountId(out.data() + 4, got); CHECK(!strcmp(got, id));
    std::string payload((const char*)out.data() + upl::CONTRIB_HEAD, plen);
    std::string want = std::string("{\"v\":1,\"name\":") + (anon ? "null" : "\"Elm St watch\"") + ",\"listed\":" + (anon ? "false" : "true") +
                       ",\"client\":\"spy-fw/0.12.0\",\"records\":[" + r1 + "," + r2 + "]}";
    CHECK(payload == want);
    save(dir, anon ? "fw_contrib_anon.bin" : "fw_contrib.bin", buf.data(), n);
  }

  // ---- limits
  {
    std::vector<uint8_t> buf(400); upl::Batch b;
    CHECK(!upl::contribBegin(b, buf.data(), 200, "", true, "x"));            // no room for the head
    CHECK(!upl::contribBegin(b, buf.data(), buf.size(), "a\"b", true, "x"));   // would break the JSON
    CHECK(!upl::contribAdd(b, r1, strlen(r1)));                               // never begun
    CHECK(upl::contribBegin(b, buf.data(), buf.size(), "", true, "x"));
    CHECK(!upl::contribAdd(b, r1, strlen(r1)) && b.lines == 0);               // doesn't fit: left for the next batch
    CHECK(upl::contribFinish(b, seed, pk) > 0);                               // an empty batch still closes cleanly
  }

  printf(fails ? "%d FAILED\n" : "upload.h: all checks passed\n", fails);
  return fails ? 1 : 0;
}
