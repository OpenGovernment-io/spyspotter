// Host test for firmware/lib/common/linkq.h (the Bluetooth phone link's buffers).
//   g++ -std=c++17 -I firmware/lib/common tools/test_linkq.cpp -o /tmp/q && /tmp/q
#include <cstdio>
#include <string>
#include "linkq.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

// Drain like the firmware: pieces of 'mtu' bytes, put back together on the phone.
template <size_t N> static std::string drain(linkq::Out<N>& q, size_t mtu) {
  std::string got; char p[512];
  while (size_t n = q.peek(p, mtu)) { got.append(p, n); q.pop(n); }
  return got;
}

int main() {
  { linkq::Out<64> q;                                       // lines come out whole, in order, with their '\n'
    CHECK(q.push("hello", 5) && q.push("{\"a\":1}", 7));
    CHECK(drain(q, 3) == "hello\n{\"a\":1}\n" && q.used == 0 && q.dropped == 0); }
  { linkq::Out<16> q;                                       // a line that doesn't fit is dropped whole
    CHECK(q.push("0123456789", 10));
    CHECK(!q.push("abcdef", 6) && q.dropped == 1 && q.used == 11);
    CHECK(q.push("abcd", 4) && q.used == 16 && q.room() == 0);
    CHECK(drain(q, 5) == "0123456789\nabcd\n"); }
  { linkq::Out<10> q; std::string all, got;                 // wraps around the ring many times
    for (int i = 0; i < 100; i++) {
      std::string l = std::to_string(i * 7);
      CHECK(q.push(l.c_str(), l.size())); all += l + "\n";
      char p[4]; size_t n = q.peek(p, 3); got.append(p, n); q.pop(n);
      got += drain(q, 2);
    }
    CHECK(got == all); }
  { linkq::Out<32> q; char p[8];                            // nothing leaves until pop(): a failed notify resends
    q.push("abcdef", 6); CHECK(q.peek(p, 4) == 4 && q.peek(p, 4) == 4 && q.used == 7);
    q.pop(4); CHECK(q.peek(p, 8) == 3 && std::string(p, 3) == "ef\n"); }
  { linkq::Out<64> q; linkq::LineAsm<8> a;                  // Print-style bytes -> whole lines, only while on
    for (char c : std::string("ab\r\nlong-line-here\ncd\n")) a.put(c, q, true);
    CHECK(drain(q, 64) == "ab\ncd\n" && q.dropped == 1);
    for (char c : std::string("off\n")) a.put(c, q, false);
    CHECK(q.used == 0 && q.dropped == 1);
    for (char c : std::string("on\n")) a.put(c, q, true);
    CHECK(drain(q, 64) == "on\n"); }
  { linkq::In<8> in; std::string got;                       // phone writes in any pieces
    for (char c : std::string("{\"cmd\"\r\n:1}\nwaytoolongline\nok\n")) if (in.feed(c)) got += std::string(in.line) + "|";
    CHECK(got == "{\"cmd\"|:1}|ok|"); }
  CHECK(linkq::pinOk(100000) && linkq::pinOk(999999) && !linkq::pinOk(99999) && !linkq::pinOk(1000000) && !linkq::pinOk(0));
  for (uint32_t r : {0u, 1u, 899999u, 900000u, 0xFFFFFFFFu}) CHECK(linkq::pinOk(linkq::pinFrom(r)));
  printf(fails ? "%d FAILED\n" : "linkq: all passed\n", fails);
  return fails ? 1 : 0;
}
