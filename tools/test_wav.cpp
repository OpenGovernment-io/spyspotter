// Host tests for firmware/lib/common/wav.h (the bridge's WAV clip reader).
//   g++ -std=c++17 -I firmware/lib/common tools/test_wav.cpp -o /tmp/w && /tmp/w
#include "wav.h"
#include <cstdio>
#include <cstring>
#include <vector>

static int fails = 0, runs = 0;
#define CHECK(c) do { runs++; if (!(c)) { fails++; printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

typedef std::vector<uint8_t> Buf;
static void put16(Buf& b, uint16_t v) { b.push_back(v & 255); b.push_back(v >> 8); }
static void put32(Buf& b, uint32_t v) { for (int i = 0; i < 4; i++) b.push_back((v >> (8 * i)) & 255); }
static void tag(Buf& b, const char* t) { b.insert(b.end(), t, t + 4); }

// fmtTag 1 = PCM, 3 = float, 0xFFFE = extensible (sub-format subTag)
static Buf makeWav(uint16_t fmtTag, uint16_t ch, uint32_t rate, uint16_t bits, const Buf& samples,
                   bool listChunk = false, uint16_t subTag = 1, int32_t dataLenOverride = -1) {
  Buf fmt;
  put16(fmt, fmtTag); put16(fmt, ch); put32(fmt, rate); put32(fmt, rate * ch * bits / 8);
  put16(fmt, ch * bits / 8); put16(fmt, bits);
  if (fmtTag == 0xFFFE) { put16(fmt, 22); put16(fmt, bits); put32(fmt, 0); put16(fmt, subTag);
                          for (int i = 0; i < 14; i++) fmt.push_back(0); }
  Buf b; tag(b, "RIFF"); put32(b, 0); tag(b, "WAVE");
  if (listChunk) { tag(b, "LIST"); put32(b, 5); for (int i = 0; i < 5; i++) b.push_back('x'); b.push_back(0); }  // odd: padded
  tag(b, "fmt "); put32(b, fmt.size()); b.insert(b.end(), fmt.begin(), fmt.end());
  tag(b, "data"); put32(b, dataLenOverride >= 0 ? (uint32_t)dataLenOverride : samples.size());
  b.insert(b.end(), samples.begin(), samples.end());
  uint32_t riff = b.size() - 8; memcpy(&b[4], &riff, 4);
  return b;
}

static const char* parse(const Buf& b, wav::Info& w) {
  auto rd = [&](uint32_t pos, uint8_t* out, uint32_t n) -> uint32_t {
    if (pos >= b.size()) return 0;
    uint32_t k = n < b.size() - pos ? n : b.size() - pos; memcpy(out, &b[pos], k); return k;
  };
  return wav::parse(rd, b.size(), w);
}

int main() {
  wav::Info w;
  Buf s16; for (int16_t v : {0, 1000, -1000, 32767, -32768}) put16(s16, (uint16_t)v);

  // 16-bit mono PCM
  Buf a = makeWav(1, 1, 22050, 16, s16);
  CHECK(parse(a, w) == nullptr);
  CHECK(w.rate == 22050 && w.channels == 1 && w.bits == 16 && w.frames() == 5 && w.dataOffset == 44);
  CHECK(wav::frameToMono(&a[w.dataOffset + 2], w) == 1000 << 16);
  CHECK(wav::frameToMono(&a[w.dataOffset + 8], w) == INT32_MIN);

  // LIST chunk with odd length before fmt: skipped with padding
  Buf l = makeWav(1, 1, 16000, 16, s16, true);
  CHECK(parse(l, w) == nullptr && w.dataOffset == 44 + 14 && w.frames() == 5);

  // stereo 16-bit averages channels
  Buf st; put16(st, 2000); put16(st, (uint16_t)-1000);
  Buf b = makeWav(1, 2, 44100, 16, st);
  CHECK(parse(b, w) == nullptr && w.frameBytes == 4 && w.frames() == 1);
  CHECK(wav::frameToMono(&b[w.dataOffset], w) == 500 << 16);

  // 8-bit unsigned
  Buf u8 = {128, 255, 0};
  Buf c = makeWav(1, 1, 8000, 8, u8);
  CHECK(parse(c, w) == nullptr);
  CHECK(wav::frameToMono(&c[w.dataOffset], w) == 0);
  CHECK(wav::frameToMono(&c[w.dataOffset + 1], w) == 127 << 24);
  CHECK(wav::frameToMono(&c[w.dataOffset + 2], w) == INT32_MIN);

  // 24-bit via WAVE_FORMAT_EXTENSIBLE (what ffmpeg writes)
  Buf s24 = {0x00, 0x00, 0x80, 0x01, 0x00, 0x00};   // -8388608, 1
  Buf d = makeWav(0xFFFE, 1, 48000, 24, s24);
  CHECK(parse(d, w) == nullptr && w.bits == 24 && w.frames() == 2);
  CHECK(wav::frameToMono(&d[w.dataOffset], w) == INT32_MIN);
  CHECK(wav::frameToMono(&d[w.dataOffset + 3], w) == 256);

  // 8-bit mu-law (format 7, what tools/make_sounds.py writes). Expected values are ffmpeg's decoder output.
  {
    Buf mu = {0xFF, 0x7F, 0x80, 0x00, 0x9C, 0x1C, 0xEF};
    Buf f = makeWav(7, 1, 16000, 8, mu);
    CHECK(parse(f, w) == nullptr && w.format == 7 && w.frameBytes == 1 && w.frames() == 7);
    const int16_t want[] = {0, 0, 32124, -32124, 9852, -9852, 132};
    for (int i = 0; i < 7; i++) CHECK(wav::frameToMono(&f[w.dataOffset + i], w) == (int32_t)want[i] << 16);
    // every code decodes symmetrically: code c and c^0x80 are negatives of each other
    bool sym = true;
    for (int c = 0; c < 128; c++) if (wav::mulaw((uint8_t)c) != -wav::mulaw((uint8_t)(c | 0x80))) sym = false;
    CHECK(sym);
    // a "fact" chunk between fmt and data (non-PCM writers add one) is skipped
    Buf g = f;
    size_t at = 12 + 8 + 16;                       // after RIFF header and the 16-byte fmt chunk
    Buf fact = {'f', 'a', 'c', 't', 4, 0, 0, 0, 7, 0, 0, 0};
    g.insert(g.begin() + at, fact.begin(), fact.end());
    uint32_t riff = g.size() - 8; memcpy(&g[4], &riff, 4);
    CHECK(parse(g, w) == nullptr && w.format == 7 && w.frames() == 7 && w.dataOffset == 44 + 12);
    CHECK(wav::frameToMono(&g[w.dataOffset + 2], w) == 32124 << 16);
    // stereo mu-law averages, extensible mu-law accepted, 16-bit "mu-law" refused
    Buf ms = {0x80, 0x00};
    Buf h = makeWav(7, 2, 16000, 8, ms);
    CHECK(parse(h, w) == nullptr && w.frameBytes == 2 && wav::frameToMono(&h[w.dataOffset], w) == 0);
    CHECK(parse(makeWav(0xFFFE, 1, 16000, 8, mu, false, 7), w) == nullptr && w.format == 7);
    CHECK(parse(makeWav(7, 1, 16000, 16, s16), w) != nullptr);
  }

  // refusals
  CHECK(parse(makeWav(6, 1, 8000, 8, u8), w) != nullptr);                        // A-law
  CHECK(parse(makeWav(3, 1, 22050, 32, s16), w) != nullptr);                     // float
  CHECK(parse(makeWav(0xFFFE, 1, 22050, 32, s16, false, 3), w) != nullptr);      // extensible float
  CHECK(parse(makeWav(2, 1, 22050, 4, s16), w) != nullptr);                      // ADPCM
  CHECK(parse(makeWav(1, 6, 22050, 16, s16), w) != nullptr);                     // 5.1
  CHECK(parse(makeWav(1, 1, 96000, 16, s16), w) != nullptr);                     // too fast
  CHECK(parse(makeWav(1, 1, 22050, 16, Buf{}), w) != nullptr);                   // no samples
  Buf junk = {'I', 'D', '3', 4, 0, 0, 0, 0, 0, 0, 0, 0, 0};                      // an MP3 renamed .wav
  CHECK(parse(junk, w) != nullptr);
  Buf trunc(a.begin(), a.begin() + 30);                                          // cut inside fmt
  CHECK(parse(trunc, w) != nullptr);

  // data length larger than the file (streamed writers put 0xFFFFFFFF): clipped to what's there
  Buf e = makeWav(1, 1, 22050, 16, s16, false, 1, -2 /* = 0xFFFFFFFE */);
  CHECK(parse(e, w) == nullptr && w.frames() == 5);

  // resampler: 24 kHz -> 48 kHz doubles the count and interpolates midpoints
  {
    wav::Resampler r(24000, 48000);
    std::vector<int32_t> out;
    for (int32_t v : {0, 1000, 2000, 3000}) r.push(v, [&](int32_t s) { out.push_back(s); });
    CHECK(out.size() == 6);
    CHECK(out.size() == 6 && out[0] == 0 && out[1] == 500 && out[2] == 1000 && out[3] == 1500 && out[5] == 2500);
  }
  // 22.05 kHz -> 48 kHz: about 48000/22050 outputs per input, half gain
  {
    wav::Resampler r(22050, 48000, 128);
    size_t n = 0; int32_t mx = 0;
    for (int i = 0; i < 22050; i++) r.push(1 << 20, [&](int32_t s) { n++; if (s > mx) mx = s; });
    CHECK(n >= 47990 && n <= 48010);
    CHECK(mx == 1 << 19);
  }
  // 48 kHz -> 48 kHz passes samples through (one sample late)
  {
    wav::Resampler r(48000, 48000);
    std::vector<int32_t> out;
    for (int32_t v : {5, -7, 9}) r.push(v, [&](int32_t s) { out.push_back(s); });
    CHECK(out.size() == 2 && out[0] == 5 && out[1] == -7);
  }
  // full-scale swing doesn't overflow: MAX -> MIN falls monotonically. The 16.16 step is 65536/3 rounded
  // down (21845), so three steps reach 65535 < 65536 and a 4th output (about MIN) comes before the next input.
  {
    wav::Resampler r(16000, 48000);
    std::vector<int32_t> out;
    for (int32_t v : {INT32_MAX, INT32_MIN}) r.push(v, [&](int32_t s) { out.push_back(s); });
    bool mono = (out.size() == 3 || out.size() == 4) && out[0] == INT32_MAX && out.back() < -2000000000;
    for (size_t i = 1; i < out.size(); i++) if (out[i] >= out[i - 1]) mono = false;
    CHECK(mono);
  }

  printf("%d/%d wav checks passed\n", runs - fails, runs);
  return fails ? 1 : 0;
}
