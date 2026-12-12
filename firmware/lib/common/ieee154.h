#pragma once
// IEEE 802.15.4 (Zigbee, Thread) heard passively: frame headers only, for baseline mode (SSDF 1.3,
// firmware 0.8.0). The payload of these networks is encrypted; the header still says which network
// (PAN ID) and which device sent the frame. Pure C++ (host test: tools/test_ieee154.cpp).
// Slice timing and the channel order are first guesses: not field-calibrated.
#include <stdint.h>
#include <stddef.h>
#include <string.h>

namespace ieee154 {

enum Proto : uint8_t { UNKNOWN = 0, ZIGBEE = 1, THREAD = 2 };   // a guess from the frame layout, never certain
inline const char* protoName(Proto p) { return p == ZIGBEE ? "zigbee" : p == THREAD ? "thread" : nullptr; }

// What one frame says about its sender. Addresses are in reading order (most significant byte first).
struct Frame {
  uint8_t type = 0;                 // 0 beacon, 1 data, 3 MAC command
  bool secured = false;             // link-layer security on (Thread does this; Zigbee encrypts one layer up)
  bool hasPan = false, hasShort = false, hasExt = false;
  uint16_t pan = 0, a16 = 0;        // network ID and the sender's 16-bit address in it
  uint8_t ext[8] = {0};             // the sender's 64-bit address, when the frame carries it
  Proto proto = UNKNOWN;
};

inline uint16_t le16(const uint8_t* p) { return (uint16_t)(p[0] | (p[1] << 8)); }
inline void rev8(const uint8_t* p, uint8_t* out) { for (int i = 0; i < 8; i++) out[i] = p[7 - i]; }

// p = the frame without its 2-byte checksum; n may be cut short (the scanner keeps the first 64 bytes).
// False for frames that name no sender (acknowledgements, beacon requests) and for anything malformed.
inline bool parse(const uint8_t* p, size_t n, Frame& f) {
  f = Frame();
  if (!p || n < 3) return false;
  const uint16_t fc = le16(p);
  f.type = fc & 7;
  if (f.type != 0 && f.type != 1 && f.type != 3) return false;
  f.secured = fc & 0x0008;
  const bool comp = fc & 0x0040;
  const int dm = (fc >> 10) & 3, ver = (fc >> 12) & 3, sm = (fc >> 14) & 3;
  if (dm == 1 || sm == 1 || ver == 3 || sm == 0) return false;
  size_t i = 2;
  if (!(ver == 2 && (fc & 0x0100))) i++;                       // sequence number (802.15.4-2015 can leave it out)
  bool dPan, sPan;
  if (ver < 2) {
    if (comp && dm == 0) return false;
    dPan = dm != 0; sPan = !comp;
  } else if (dm == 0) {                                        // 2015 rules (table 7-2), source always present here
    dPan = false; sPan = !comp;
  } else if (dm == 3 && sm == 3) {
    dPan = !comp; sPan = false;
  } else {
    dPan = true; sPan = !comp;
  }
  if (dPan) { if (i + 2 > n) return false; f.pan = le16(p + i); f.hasPan = true; i += 2; }
  i += dm == 2 ? 2 : dm == 3 ? 8 : 0;
  if (sPan) { if (i + 2 > n) return false; f.pan = le16(p + i); f.hasPan = true; i += 2; }
  if (sm == 2) {
    if (i + 2 > n) return false;
    f.a16 = le16(p + i); i += 2;
    if (f.a16 >= 0xFFFE) return false;                         // "no address yet" / broadcast: not a sender
    f.hasShort = true;
  } else {
    if (i + 8 > n) return false;
    rev8(p + i, f.ext); f.hasExt = true; i += 8;
  }
  if (f.secured) { if (f.type == 1) f.proto = THREAD; return true; }   // payload is ciphertext
  if (ver == 2 && (fc & 0x0200)) return true;                  // information elements first: no guess
  if (f.type == 0) {                                           // beacon: superframe, GTS, pending, then a protocol ID
    if (i + 3 > n) return true;
    size_t j = i + 3 + ((p[i + 2] & 7) ? 1 + 3 * (p[i + 2] & 7) : 0);
    if (j >= n) return true;
    j += 1 + 2 * (p[j] & 7) + 8 * ((p[j] >> 4) & 7);
    if (j + 2 > n) return true;
    if (p[j] == 0x00 && (p[j + 1] >> 4) == 2) f.proto = ZIGBEE;
    else if (p[j] == 0x03) f.proto = THREAD;
    return true;
  }
  if (f.type != 1 || i >= n) return true;
  // Zigbee network header: frame control (protocol version 2), destination, source, radius, sequence,
  // then the 64-bit addresses if flagged. It is sent in the clear even when the payload is encrypted.
  if (i + 8 <= n) {
    const uint16_t nfc = le16(p + i);
    if (((nfc >> 2) & 0x0F) == 2 && (nfc & 3) <= 1) {
      f.proto = ZIGBEE;
      size_t e = i + 8 + ((nfc & 0x0800) ? 8 : 0);
      // Only when this device ORIGINATED the frame: a relayed frame carries someone else's address.
      if ((nfc & 0x1000) && f.hasShort && le16(p + i + 4) == f.a16 && e + 8 <= n) { rev8(p + e, f.ext); f.hasExt = true; }
      return true;
    }
  }
  const uint8_t d = p[i];                                      // 6LoWPAN dispatch byte: what Thread sends
  if ((d & 0xE0) == 0x60 || (d & 0xC0) == 0x80 || (d & 0xF8) == 0xC0 || (d & 0xF8) == 0xE0) f.proto = THREAD;
  return true;
}

// Six bytes that stand for the sender, for tables keyed like a MAC address (baseline::see). A device is
// its network + 16-bit address when it has one, so frames with and without the 64-bit address agree.
inline void key(const Frame& f, uint8_t k[6]) {
  if (f.hasShort) { k[0] = 0x15; k[1] = 0x04; k[2] = f.pan >> 8; k[3] = (uint8_t)f.pan; k[4] = f.a16 >> 8; k[5] = (uint8_t)f.a16; }
  else for (int i = 0; i < 6; i++) k[i] = f.ext[i + 2] ^ (i < 2 ? f.ext[i] : 0);
}

// The devices heard lately: remembers a 64-bit address across the frames that leave it out.
struct Node {
  uint16_t pan, a16; uint8_t ext[8]; bool hasPan, hasShort, hasExt; Proto proto;
  int8_t rssi; uint8_t ch; uint16_t frames; uint32_t last;    // last == 0: free slot
};
struct Nodes {
  static const int N = 32;
  Node t[N];
  Nodes() { memset(t, 0, sizeof t); }
  Node& see(const Frame& f, int rssi, uint8_t ch, uint32_t now) {
    int slot = -1, oldest = 0;
    for (int i = 0; i < N; i++) {
      if (t[i].last < t[oldest].last) oldest = i;
      if (!t[i].last) continue;
      if (f.hasShort ? (t[i].hasShort && t[i].a16 == f.a16 && t[i].pan == f.pan)
                     : (!t[i].hasShort && t[i].hasExt && !memcmp(t[i].ext, f.ext, 8))) slot = i;
    }
    if (slot < 0) { slot = oldest; memset(&t[slot], 0, sizeof t[slot]); }
    Node& d = t[slot];
    d.pan = f.pan; d.hasPan = f.hasPan; d.a16 = f.a16; d.hasShort = f.hasShort;
    if (f.hasExt) { memcpy(d.ext, f.ext, 8); d.hasExt = true; }
    if (f.proto != UNKNOWN) d.proto = f.proto;
    d.rssi = (int8_t)rssi; d.ch = ch; if (d.frames < 65535) d.frames++;
    d.last = now | 1;
    return d;
  }
  int count() const { int n = 0; for (const Node& d : t) if (d.last) n++; return n; }
  int networks() const {                                       // different PAN IDs among them
    int n = 0;
    for (int i = 0; i < N; i++) {
      if (!t[i].last || !t[i].hasPan) continue;
      bool dup = false;
      for (int k = 0; k < i; k++) if (t[k].last && t[k].hasPan && t[k].pan == t[i].pan) dup = true;
      if (!dup) n++;
    }
    return n;
  }
};

// Which channel to listen on next. The radio is shared with Wi-Fi (and BLE on one-board tiers), so
// 802.15.4 only gets a slice now and then: one sweep of all 16 channels (the usual ones first), after
// that three slices in four go to channels where something was heard.
constexpr uint32_t SLICE_MS = 1000;         // one listening slice ...
constexpr uint32_t EVERY_MS = 4000;         // ... out of every this long
struct Hopper {
  uint16_t active = 0;                      // bit (channel - 11)
  uint8_t sweepAt = 0, activeAt = 0; uint32_t n = 0;
  void heard(uint8_t ch) { if (ch >= 11 && ch <= 26) active |= (uint16_t)(1u << (ch - 11)); }
  uint8_t next() {
    static const uint8_t ORDER[16] = {15, 20, 25, 11, 26, 14, 19, 24, 12, 13, 16, 17, 18, 21, 22, 23};
    const uint32_t k = n++;
    if (k < 16 || !active || k % 4 == 3) return ORDER[sweepAt++ % 16];
    for (int i = 0; i < 16; i++) {
      activeAt = (activeAt + 1) % 16;
      if (active & (1u << activeAt)) break;
    }
    return 11 + activeAt;
  }
};

}  // namespace ieee154
