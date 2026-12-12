// WAV clip reading for the bridge's audio alerts. Pure C++ (no Arduino), host-tested by tools/test_wav.cpp.
//
// Accepts uncompressed PCM: 8-bit unsigned, 16-bit or 24-bit signed; and 8-bit G.711 mu-law (format 7, half
// the size of 16-bit at about 13-bit quality: tools/make_sounds.py writes it). Mono or stereo (averaged to mono);
// any sample rate from 8 to 48 kHz (resampled to the I2S rate with linear interpolation). Also accepts
// WAVE_FORMAT_EXTENSIBLE when its sub-format is PCM or mu-law (ffmpeg writes that for 24-bit). Float, A-law,
// ADPCM, MP3-in-WAV and anything else are refused with a reason.
#pragma once
#include <stdint.h>
#include <stddef.h>

namespace wav {

struct Info {
  uint32_t rate = 0;        // samples per second
  uint16_t channels = 0;    // 1 or 2
  uint16_t bits = 0;        // 8, 16 or 24
  uint16_t format = 1;      // 1 = PCM, 7 = mu-law (always 8-bit)
  uint16_t frameBytes = 0;  // bytes per frame (all channels)
  uint32_t dataOffset = 0;  // file offset of the first sample
  uint32_t dataBytes = 0;   // length of the sample data (clipped to the file size by the caller's reader)
  uint32_t frames() const { return frameBytes ? dataBytes / frameBytes : 0; }
};

static inline uint16_t le16(const uint8_t* p) { return p[0] | (p[1] << 8); }
static inline uint32_t le32(const uint8_t* p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }

// read(pos, buf, n) -> bytes read. size = file length. Returns nullptr on success, else a reason.
template <class Read>
const char* parse(Read read, uint32_t size, Info& out) {
  uint8_t h[40];
  if (size < 12 || read(0, h, 12) != 12) return "too short";
  if (le32(h) != 0x46464952 /*RIFF*/ || le32(h + 8) != 0x45564157 /*WAVE*/) return "not a RIFF/WAVE file";
  bool haveFmt = false;
  uint32_t pos = 12;
  while (pos + 8 <= size) {
    if (read(pos, h, 8) != 8) return "truncated chunk header";
    uint32_t id = le32(h), len = le32(h + 4), body = pos + 8;
    if (id == 0x20746d66 /*"fmt "*/) {
      if (len < 16) return "fmt chunk too short";
      uint32_t n = len < sizeof h ? len : sizeof h;
      if (read(body, h, n) != n) return "truncated fmt chunk";
      uint16_t fmt = le16(h);
      if (fmt == 0xFFFE) {                                  // WAVE_FORMAT_EXTENSIBLE: sub-format GUID at +24
        if (n < 26) return "extensible fmt chunk too short";
        fmt = le16(h + 24);
      }
      if (fmt == 3) return "32-bit float WAV: export as 16-bit PCM";
      if (fmt != 1 && fmt != 7) return "compressed WAV: export as 16-bit PCM or mu-law";
      out.format = fmt;
      out.channels = le16(h + 2); out.rate = le32(h + 4); out.bits = le16(h + 14);
      if (out.channels < 1 || out.channels > 2) return "only mono or stereo";
      if (fmt == 7 && out.bits != 8) return "mu-law must be 8-bit";
      if (out.bits != 8 && out.bits != 16 && out.bits != 24) return "only 8, 16 or 24-bit samples";
      if (out.rate < 8000 || out.rate > 48000) return "sample rate must be 8-48 kHz";
      out.frameBytes = out.channels * out.bits / 8;
      haveFmt = true;
    } else if (id == 0x61746164 /*"data"*/) {
      if (!haveFmt) return "data before fmt chunk";
      out.dataOffset = body;
      out.dataBytes = len <= size - body ? len : size - body;   // tolerate a wrong length (streamed writers)
      if (out.frames() == 0) return "no samples";
      return nullptr;
    }
    pos = body + len + (len & 1);                           // chunks are word-aligned
  }
  return haveFmt ? "no data chunk" : "no fmt chunk";
}

// G.711 mu-law byte -> 16-bit sample (-32124..32124), the standard decoder (matches ffmpeg on all 256 codes).
static inline int16_t mulaw(uint8_t u) {
  u = ~u;
  int32_t t = (((int32_t)u & 0x0F) << 3) + 0x84;
  t <<= (u & 0x70) >> 4;
  return (int16_t)((u & 0x80) ? (0x84 - t) : (t - 0x84));
}

// One frame -> mono sample scaled to the full int32 range.
static inline int32_t frameToMono(const uint8_t* p, const Info& w) {
  int64_t sum = 0;
  for (int c = 0; c < w.channels; c++) {
    int32_t s;
    if (w.format == 7) s = (int32_t)mulaw(p[0]) << 16;
    else if (w.bits == 8) s = ((int32_t)p[0] - 128) << 24;
    else if (w.bits == 16) s = (int32_t)(int16_t)le16(p) << 16;
    else s = (int32_t)(((uint32_t)p[0] << 8) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 24));
    sum += s; p += w.bits / 8;
  }
  return (int32_t)(sum / w.channels);
}

// Linear-interpolating resampler, input rate -> output rate. push() each input sample in order; it calls
// out(sample) zero or more times. gainQ8 scales the output (256 = unity).
struct Resampler {
  uint32_t step;            // input samples per output sample, 16.16 fixed point
  uint32_t frac = 0;        // position between prev and the next sample, 16.16
  int32_t prev = 0;
  bool primed = false;
  int32_t gainQ8;
  Resampler(uint32_t inRate, uint32_t outRate, int32_t gainQ8_ = 256)
    : step((uint32_t)(((uint64_t)inRate << 16) / outRate)), gainQ8(gainQ8_) {}
  template <class Out>
  void push(int32_t s, Out out) {
    if (!primed) { prev = s; primed = true; return; }
    while (frac < 65536) {
      int64_t v = prev + (((int64_t)s - prev) * frac >> 16);
      out((int32_t)(v * gainQ8 >> 8));
      frac += step;
    }
    frac -= 65536;
    prev = s;
  }
};

}  // namespace wav
