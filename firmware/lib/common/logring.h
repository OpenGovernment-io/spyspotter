#pragma once
// The flash log on tiers without an SD card (Mini, Dongle): a ring of SEGS files of SEG_BYTES each, ~4 MB in
// the 4.9 MB LittleFS partition (partitions_c5_8mb.csv). Records go to CURRENT; once it reaches SEG_BYTES it
// becomes /log.0, the older ones move up by one and the oldest (/log.<SEGS-2>) is dropped, so a full log loses
// one eighth at a time and what is left is still one unbroken stretch of the hash chain (spy verify accepts a
// log that starts partway through). One DEVICE record is ~470 bytes: ~8,900 records, ~10 h with 150 devices
// around. Pure C++, no Arduino: the filesystem comes in as a template parameter. Host test: tools/test_logring.cpp.
#include <stddef.h>
#include <stdio.h>

namespace logring {

constexpr int SEGS = 8;                        // CURRENT + SEGS-1 older files
constexpr size_t SEG_BYTES = 512 * 1024;
constexpr const char* CURRENT = "/log.jsonl";

// k-th older file, 0 = the newest of them
inline const char* older(int k, char* out, size_t n) { snprintf(out, n, "/log.%d", k); return out; }

// After an append that left CURRENT at 'size' bytes: time to start a new file?
inline bool full(size_t size) { return size >= SEG_BYTES; }

// Drop the oldest file, move the others up by one, CURRENT becomes /log.0 (CURRENT is then gone).
// fs: bool exists(const char*), bool remove(const char*), bool rename(const char*, const char*).
template <class FS> void rotate(FS& fs) {
  char a[16], b[16];
  if (fs.exists(older(SEGS - 2, a, sizeof a))) fs.remove(a);
  for (int k = SEGS - 3; k >= 0; k--)
    if (fs.exists(older(k, a, sizeof a))) fs.rename(a, older(k + 1, b, sizeof b));
  if (fs.exists(CURRENT)) fs.rename(CURRENT, older(0, a, sizeof a));
}

// Every log file name, oldest first (some may not exist): the order 'dump' sends them in.
template <class F> void each(F f) {
  char a[16];
  for (int k = SEGS - 2; k >= 0; k--) f(older(k, a, sizeof a));
  f(CURRENT);
}

}  // namespace logring
