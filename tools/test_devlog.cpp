// Host test for firmware/lib/common/devlog.h (DEVICE records: one per device per 10 minutes).
// g++ -std=c++17 -Wall -Wextra -I firmware/lib/common tools/test_devlog.cpp -o /tmp/tdev && /tmp/tdev
#include "devlog.h"
#include <cstdio>

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

int main() {
  const uint8_t a[6] = {1, 2, 3, 4, 5, 6}, b[6] = {1, 2, 3, 4, 5, 7};
  {
    devlog::Table<4> t;
    CHECK(t.due(a, 1, 1000));                         // first sighting: log it
    CHECK(!t.due(a, 1, 2000));                        // again within 10 min: no
    CHECK(!t.due(a, 1, 1000 + devlog::EVERY_MS - 1));
    CHECK(t.due(a, 1, 1000 + devlog::EVERY_MS));      // 10 min later: once more
    CHECK(t.due(a, 0, 3000));                         // same address on the other radio: its own entry
    CHECK(t.due(b, 1, 3000));
    CHECK(t.count() == 3);
  }
  {
    devlog::Table<4> t;                               // forget(): tried again at once
    CHECK(t.due(a, 1, 10)); t.forget(a, 1); CHECK(t.due(a, 1, 20)); CHECK(!t.due(a, 1, 30));
  }
  {
    devlog::Table<3> t;                               // full: the one logged longest ago makes room
    uint8_t m[5][6] = {};
    for (int i = 0; i < 5; i++) m[i][5] = (uint8_t)i;
    CHECK(t.due(m[0], 1, 100)); CHECK(t.due(m[1], 1, 200)); CHECK(t.due(m[2], 1, 300));
    CHECK(t.due(m[3], 1, 400));                       // evicts m[0]
    CHECK(t.count() == 3);
    CHECK(!t.due(m[1], 1, 500)); CHECK(!t.due(m[2], 1, 500)); CHECK(!t.due(m[3], 1, 500));
    CHECK(t.due(m[0], 1, 600));                       // m[0] was forgotten: logged again (evicts m[1])
    CHECK(t.due(m[1], 1, 700));
  }
  {
    devlog::Table<2> t;                               // millis() wrap
    CHECK(t.due(a, 1, 0xFFFFFF00u)); CHECK(!t.due(a, 1, 0x100u));
    CHECK(t.due(a, 1, 0xFFFFFF00u + devlog::EVERY_MS));
  }
  printf(fails ? "%d FAILED\n" : "devlog: all passed\n", fails);
  return fails ? 1 : 0;
}
