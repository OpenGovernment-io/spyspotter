#pragma once
// Serial link between scanner (C5) and bridge (C3), Pro and Sweep tiers.
// 115200 8N1, one ASCII line per message.
//
// bridge -> scanner
//   DET,<json>                 a detection, as a partial SSDF 1.x record (docs/schema/ssdf-1.5.schema.json):
//                              sensor, category, label, confidence, signal, target, signature, follow, detail.
//                              The scanner adds ssdf, device, seq, time, uptime_s and location, then logs it.
//   RH,<OK|IDLE|DOWN|NOCFG>[,<rec>] Rayhunter status (~20 s); NOCFG = hotspot not set up
//   SWEEP,<ON|OFF>             sweep mode toggled by the button (Sweep tier)
//   RF,<dbm>                   live wideband reading during sweep, for the screen only (not logged)
//   UP,NEED,<P|C>,<max bytes>  upload: the bridge is on an upload network; send up to this much of the private
//                              log (P) or of the contributor queue (C). Answered with UP,REC lines and UP,END.
//   UP,ACK,<P|C>,<token>       the server has that batch: the scanner moves its saved position to <token>.
//                              No ACK (failed upload, lost line) = the same lines are sent again next time.
//   UP,DONE,<text>             how the upload round went, for the scanner's 'status' ("stored 2 batches", ...)
//   RSSI,<dbm>                 locate mode: the BLE target named by LOC was just heard (10 a second at most)
//   LOCBTN                     Sweep: long press on the sweep button = locate mode on/off
//   SIG,A,<offset> / SIG,OK,<version> / SIG,ERR,<why>   answers to a signature bundle (below)
//   ST,<json>                  the bridge's self-test, e.g. {"adc":true,"i2s":true}; sent after every CFG
//   DROP,<count>               BLE detections the bridge lost to a full queue since it booted; sent when the
//                              count changes (every 5 s at most). 'status' shows it as bridge_ble_dropped.
//
// scanner -> bridge
//   GPS,<lat>,<lon>,<unix_time>   current fix (bridge forwards to Rayhunter POST /api/gps, TODO)
//   SND,<CATEGORY>                play the alert for a category
//   LED,<r>,<g>,<b>               set alert LEDs (Sweep tier: LEDs live on the bridge)
//   LOC,<mac> / LOC,OFF           locate mode: report this BLE device's signal strength (RSSI lines)
//   BEEP,<hz>,<ms>                one locate tick on the speaker
//   SIG,BEGIN,<size>,<version>    a signed signatures.bin follows (lib/signatures/sigbundle.h); the bridge
//   SIG,D,<offset>,<base64>       acknowledges each piece with SIG,A,<next offset>, checks the signature at
//   SIG,RESET                     the end and keeps it in RAM. RESET = back to the built-in tables.
//   VIB,<ms>                      pulse the vibration motor (Pro: bridge D10), also in silent mode
//   GPS is also used by the bridge's tracker gate (the tag must move with you: signatures.h)
//   UP,HAVE,<P bytes>,<C bytes>   about once a minute while something is waiting to be uploaded (0 = that kind
//                                 has nothing, or is not set up). The bridge only looks for a network after this.
//   UP,REC,<line>                 one log line, exactly as stored (up to MAX_UP_LINE; sent with '\n' only)
//   UP,END,<P|C>,<token>,<lines>,<crc32 hex>,<more 0|1>   end of this batch. lines + CRC-32 (over the lines, no
//                                 newlines) let the bridge notice a line the UART lost; token = where the next
//                                 batch starts; more = 1 when the scanner stopped at <max bytes>.
//   CFG,<json>                    the bridge's settings (Rayhunter Wi-Fi, upload networks, volume...), sent at
//                                 boot, after every change, and when the bridge asks with CFG?. Secrets travel
//                                 only over this internal UART, never over USB. Format: cfg::toLinkJson().
//
// bridge -> scanner (also)
//   CFG?                          "send me my settings" (bridge booted after the scanner)

namespace proto {
constexpr unsigned long BAUD = 115200;
constexpr size_t MAX_LINE = 1024;
constexpr size_t MAX_UP_LINE = 1600;   // UP,REC: a sealed log line is longer than a record (seclog.h)
}
#define FW_VERSION "0.14.0"
// Where users set the device up (tools/setup, deployed by .github/workflows/firmware.yml).
#define SETUP_URL "https://opengovernment.io/surveillance/setup/"
