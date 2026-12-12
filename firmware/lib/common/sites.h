#pragma once
// Known-site proximity alerts: reads sites.bin (format SSK1, written by `spy sites`, tools/sites.py)
// straight from the SD card without loading it. Pure C++ (host test: tools/test_field.cpp).
//
//   header  "SSK1", uint32 count                         (little-endian)
//   rows    int32 lat*1e5, int32 lon*1e5, uint8 category  (9 bytes, sorted by lat then lon)
// category = index in cfg::CATS. The file is only ever read; nothing about a pass is written anywhere.
#include <stdint.h>
#include <string.h>
#include "geo.h"

namespace sites {

constexpr uint32_t HEAD = 8, ROW = 9;
constexpr int MAX_SCAN = 400;               // rows looked at per check: bounds SD reads in a dense city

struct Row { int32_t lat, lon; uint8_t cat; };

// read(ctx, offset, buf, n) -> true if exactly n bytes were read
typedef bool (*ReadFn)(void* ctx, uint32_t offset, uint8_t* buf, uint32_t n);
struct File { ReadFn read = nullptr; void* ctx = nullptr; uint32_t count = 0; };

inline int32_t le32(const uint8_t* b) { return (int32_t)((uint32_t)b[0] | ((uint32_t)b[1] << 8) | ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24)); }

// size = file size in bytes. False (count 0) if this is not a whole SSK1 file.
inline bool open(File& f, ReadFn read, void* ctx, uint32_t size) {
  f = File{};
  uint8_t h[HEAD];
  if (size < HEAD || !read(ctx, 0, h, HEAD) || memcmp(h, "SSK1", 4)) return false;
  uint32_t n = (uint32_t)le32(h + 4);
  if (n > (size - HEAD) / ROW || HEAD + n * ROW != size) return false;
  f.read = read; f.ctx = ctx; f.count = n;
  return true;
}

inline bool row(const File& f, uint32_t i, Row& r) {
  uint8_t b[ROW];
  if (i >= f.count || !f.read(f.ctx, HEAD + i * ROW, b, ROW)) return false;
  r.lat = le32(b); r.lon = le32(b + 4); r.cat = b[8];
  return true;
}

// Index of the first row with lat >= want (count if none).
inline uint32_t lowerBound(const File& f, int32_t want) {
  uint32_t lo = 0, hi = f.count;
  while (lo < hi) {
    uint32_t mid = lo + (hi - lo) / 2; Row r;
    if (!row(f, mid, r)) return f.count;
    if (r.lat < want) lo = mid + 1; else hi = mid;
  }
  return lo;
}

// Sites already announced on this approach. One is forgotten (re-armed) once we are more than twice the
// radius away from it, so a second pass later in the day alerts again but sitting at a light does not.
struct Armed {
  static const int N = 12;
  int32_t lat[N], lon[N]; uint8_t n = 0, next = 0;
  bool has(int32_t la, int32_t lo) const { for (int i = 0; i < n; i++) if (lat[i] == la && lon[i] == lo) return true; return false; }
  void add(int32_t la, int32_t lo) {
    if (n < N) { lat[n] = la; lon[n] = lo; n++; }
    else { lat[next] = la; lon[next] = lo; next = (next + 1) % N; }      // full: replace the oldest
  }
  void forgetFar(int32_t la, int32_t lo, float radiusM) {
    for (int i = 0; i < n;) {
      if (geo::distM(la, lo, lat[i], lon[i]) > 2 * radiusM) { lat[i] = lat[n - 1]; lon[i] = lon[n - 1]; n--; next = 0; }
      else i++;
    }
  }
};

// The nearest site within radiusM of (lat, lon) that has not been announced yet. On true, 'out' and 'distM'
// describe it and it is marked announced. Call about once a second with a valid fix.
inline bool check(const File& f, Armed& a, int32_t lat, int32_t lon, float radiusM, Row& out, float& distM) {
  a.forgetFar(lat, lon, radiusM);
  if (!f.count) return false;
  int32_t band = (int32_t)(radiusM / geo::M_PER_E5) + 1;
  bool found = false;
  int scanned = 0;
  for (uint32_t i = lowerBound(f, lat - band); i < f.count && scanned < MAX_SCAN; i++, scanned++) {
    Row r;
    if (!row(f, i, r) || r.lat > lat + band) break;
    float d = geo::distM(lat, lon, r.lat, r.lon);
    if (d > radiusM || a.has(r.lat, r.lon)) continue;
    if (!found || d < distM) { out = r; distM = d; found = true; }
  }
  if (found) a.add(out.lat, out.lon);
  return found;
}

}  // namespace sites
