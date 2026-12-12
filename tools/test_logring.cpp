// Host test for firmware/lib/common/logring.h (the Mini/Dongle flash log ring).
// g++ -std=c++17 -Wall -Wextra -I firmware/lib/common tools/test_logring.cpp -o /tmp/tlr && /tmp/tlr
#include "logring.h"
#include <cstdio>
#include <map>
#include <string>
#include <vector>

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

struct FakeFS {                                   // file name -> contents
  std::map<std::string, std::string> files;
  bool exists(const char* p) { return files.count(p) > 0; }
  bool remove(const char* p) { return files.erase(p) > 0; }
  bool rename(const char* a, const char* b) {
    auto it = files.find(a); if (it == files.end()) return false;
    files[b] = it->second; files.erase(a); return true;
  }
  void append(const std::string& line) {        // what logAppend() does
    std::string& f = files[logring::CURRENT]; f += line + "\n";
    if (logring::full(f.size())) rotate();
  }
  void rotate() { logring::rotate(*this); }
  std::string dump() {                          // what the 'dump' command sends
    std::string out;
    logring::each([&](const char* p) { if (exists(p)) out += files[p]; });
    return out;
  }
};

static std::vector<int> seqs(const std::string& s) {
  std::vector<int> v; size_t i = 0;
  while (i < s.size()) { size_t j = s.find('\n', i); v.push_back(std::stoi(s.substr(i, j - i))); i = j + 1; }
  return v;
}

int main() {
  char b[16];
  CHECK(std::string(logring::older(0, b, sizeof b)) == "/log.0");
  CHECK(std::string(logring::older(6, b, sizeof b)) == "/log.6");
  CHECK(!logring::full(logring::SEG_BYTES - 1) && logring::full(logring::SEG_BYTES));
  CHECK(logring::SEGS * logring::SEG_BYTES <= 0x4E0000 - 512 * 1024);   // fits the partition with room to spare

  {  // order: oldest first, CURRENT last
    std::vector<std::string> names;
    logring::each([&](const char* p) { names.push_back(p); });
    CHECK(names.size() == (size_t)logring::SEGS);
    CHECK(names.front() == "/log.6" && names[5] == "/log.1" && names[6] == "/log.0" && names.back() == "/log.jsonl");
  }
  {  // rotation on an empty or part-filled ring: nothing lost, nothing out of order
    FakeFS fs; fs.rotate(); CHECK(fs.files.empty());
    fs.files["/log.jsonl"] = "1\n"; fs.rotate();
    CHECK(fs.files.size() == 1 && fs.files["/log.0"] == "1\n");
    fs.files["/log.jsonl"] = "2\n"; fs.rotate();
    CHECK(fs.files["/log.1"] == "1\n" && fs.files["/log.0"] == "2\n" && !fs.exists("/log.jsonl"));
    CHECK(fs.dump() == "1\n2\n");
  }
  {  // a long run: at most SEGS files, the newest records kept, one unbroken stretch, oldest dropped
    FakeFS fs;
    const std::string pad(460, 'x');           // ~470-byte records, like a DEVICE record
    const int N = 30000;                       // ~3.4 times what the ring holds
    for (int i = 0; i < N; i++) fs.append(std::to_string(i) + " " + pad);
    CHECK(fs.files.size() <= (size_t)logring::SEGS);
    size_t total = 0; for (auto& f : fs.files) { total += f.second.size(); CHECK(f.second.size() <= logring::SEG_BYTES + 600); }
    CHECK(total <= logring::SEGS * (logring::SEG_BYTES + 600));
    std::string d = fs.dump();
    std::vector<int> v = seqs(d);
    CHECK(!v.empty() && v.back() == N - 1);
    bool consecutive = true; for (size_t i = 1; i < v.size(); i++) if (v[i] != v[i - 1] + 1) consecutive = false;
    CHECK(consecutive);
    CHECK(v.size() > 7u * logring::SEG_BYTES / 470);   // more than 7 full files' worth survives
    printf("ring keeps %zu of %d records (%zu bytes)\n", v.size(), N, total);
  }
  if (fails) { printf("%d FAILED\n", fails); return 1; }
  printf("logring: all tests passed\n");
  return 0;
}
