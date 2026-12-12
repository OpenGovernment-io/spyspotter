#pragma once
// The Bluetooth phone link's two buffers (firmware/src/scanner/main.cpp, docs/assembly/dongle.md): pure C++, no
// Arduino, so tools/test_linkq.cpp runs it on a computer.
//
// Out: whole lines the device prints (records, "#ALERT", "#CFG" replies) waiting to go to the phone as
// notifications of at most one MTU each. A line that doesn't fit is dropped WHOLE (counted), never cut, so the
// phone never gets half a record glued to the next one. Bytes leave only after the notification went out
// (peek() + pop()), so a full Bluetooth buffer just means "try again in the next loop".
// In: bytes the phone writes, in pieces of any size, put back together into lines (same 2048 limit as USB).
#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace linkq {

template <size_t N> struct Out {
  char buf[N]; size_t head = 0, used = 0;       // ring: 'used' bytes from 'head'
  uint32_t dropped = 0;                          // lines that didn't fit
  size_t room() const { return N - used; }
  void clear() { head = used = 0; }
  // One line WITHOUT its '\n' (added here). False = no room: nothing was queued.
  bool push(const char* s, size_t n) {
    if (n + 1 > room()) { dropped++; return false; }
    for (size_t i = 0; i < n; i++) buf[(head + used + i) % N] = s[i];
    buf[(head + used + n) % N] = '\n'; used += n + 1;
    return true;
  }
  // Copies up to 'max' bytes from the front into 'out' (not removed). Returns how many.
  size_t peek(char* out, size_t max) const {
    size_t n = used < max ? used : max;
    for (size_t i = 0; i < n; i++) out[i] = buf[(head + i) % N];
    return n;
  }
  void pop(size_t n) { if (n > used) n = used; head = (head + n) % N; used -= n; if (!used) head = 0; }
};

// Collects one line of output at a time (what Print::write hands over, byte by byte) and pushes it when the
// '\n' comes. A line longer than L is dropped whole when it ends.
template <size_t L> struct LineAsm {
  char line[L]; size_t n = 0; bool over = false;
  template <class Q> void put(char c, Q& q, bool on) {
    if (c == '\r') return;
    if (c != '\n') { if (n < L) line[n++] = c; else over = true; return; }
    if (on) { if (over) q.dropped++; else q.push(line, n); }
    n = 0; over = false;
  }
};

// Bytes from the phone -> lines. feed() returns true when a whole line is ready in 'line' (no '\n', no '\r').
template <size_t L> struct In {
  char line[L + 1]; size_t n = 0; bool over = false; bool ready = false;
  bool feed(char c) {
    if (ready) { ready = false; n = 0; over = false; }
    if (c == '\r') return false;
    if (c != '\n') { if (n < L) line[n++] = c; else over = true; return false; }
    if (over) { n = 0; over = false; return false; }          // too long: thrown away, like USB's 2048 cap
    line[n] = 0; ready = true; return true;
  }
};

// The pairing PIN the phone types: six digits, no leading zero, so it never reads as a shorter number.
inline bool pinOk(uint32_t p) { return p >= 100000 && p <= 999999; }
// A PIN from any random 32-bit number (esp_random() on the board).
inline uint32_t pinFrom(uint32_t r) { return 100000 + r % 900000; }

}  // namespace linkq
