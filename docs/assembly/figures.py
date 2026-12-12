"""
Figures for the assembly guides (docs/assembly/img/), generated from the pin plans so they can't drift:

  python docs/assembly/figures.py            # wiring diagrams + circuit diagrams

Wiring diagrams: one SVG per board. Signal wires are drawn; power pins on modules carry a coloured tag
(VBAT, 3V3, GND) instead of a wire. Pin order on the XIAO is the real one (USB-C at the top, seen from the
component side). Keep PLANS in step with firmware/src/scanner/pins.h and the top of firmware/src/bridge/main.cpp.

Circuit diagrams (power switch, buzzer, IR photodiode, lens finder, AD8318 power chain) are drawn by
the small Sch class below. No dependencies beyond Python.
"""
import itertools
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent / "img"

XIAO_LEFT = ["D0", "D1", "D2", "D3", "D4", "D5", "D6"]
XIAO_RIGHT = ["5V", "GND", "3V3", "D10", "D9", "D8", "D7"]
# FireBeetle 2 ESP32-C5-U (DFR1287), drawn like the XIAO: component side up, USB-C at the top. That is DFRobot's
# dimension drawing turned round, so its right-hand header (RX ... RST) is on the left here. Keys are unique;
# "#n" marks a second pin with the same printed name and is not drawn.
FB_LEFT = ["RST", "3V3", "NC#1", "GND", "NC#2", "SCK", "MO", "MI", "SCL#2", "SDA#2", "D9", "NC#3", "D6", "NC#4",
           "D3", "D2", "TX", "RX"]
FB_RIGHT = ["VIN", "3V3_C", "GND#2", "SCL", "SDA", "A4", "A3", "A2", "A1", "NC#5", "D13", "D12", "D11", "NC#6"]
BOARD_PINS = {"xiao": (XIAO_LEFT, XIAO_RIGHT), "fb": (FB_LEFT, FB_RIGHT)}
FB_NOTES = {"D3": "leave free: strapping pin", "D6": "leave free: strapping pin", "D9": "leave free: BOOT",
            "3V3_C": "don't use: off until IO0 turns it on", "D13": "onboard LED", "VIN": "leave free"}
KIND_COL = {"spi": "#d9730d", "i2c": "#2f6fd6", "uart": "#1f9d55", "i2s": "#8b46c9", "gpio": "#0f7d8c",
            "link": "#c0392b"}
NET_COL = {"VBAT": ("#c62828", "#fff"), "3V3": ("#ef6c00", "#fff"), "GND": ("#263238", "#fff"),
           "5V": ("#ad1457", "#fff")}

# board -> (title, {pin: [(module, module_pin, kind)]}, {module: [(pin, net or None, note)]})
# Module pin lists give every pin in order; net = power tag, None = driven by a board pin, "" = leave open.
LED = ("LEDs (3, chained)", [("DIN", None, ""), ("VCC", "3V3", ""), ("GND", "GND", "")], "DOUT -> next LED's DIN")
LED1 = ("LED", [("DIN", None, ""), ("VCC", "VBAT", ""), ("GND", "GND", "")], "")
BUZZER = ("Buzzer", [("+", None, ""), ("-", "GND", "")], "piezo or magnetic: see schematic")
BUTTON = ("Mute button", [("leg 1", None, ""), ("leg 2", "GND", "")], "")
SD = ("microSD module (3.3 V)", [("CS", None, ""), ("SCK", None, ""), ("MISO", None, ""), ("MOSI", None, ""),
                                 ("VCC", "3V3", ""), ("GND", "GND", "")], "")
OLED = ("OLED SSD1306", [("SDA", None, ""), ("SCL", None, ""), ("VCC", "3V3", ""), ("GND", "GND", "")], "I2C 0x3C")
GPS = ("GPS BE-180", [("RX", None, ""), ("TX", None, ""), ("VCC", "3V3", ""), ("GND", "GND", "")], "")
CC1101 = ("CC1101 (receive only)", [("CSN", None, ""), ("SCK", None, ""), ("SO", None, ""), ("SI", None, ""),
                                    ("VCC", "3V3", ""), ("GND", "GND", ""), ("GDO0/2", "", "open")], "3V3 only, never 5 V")
AMP = ("MAX98357A amp", [("BCLK", None, ""), ("LRC", None, ""), ("DIN", None, ""), ("VIN", "3V3", "from the scanner"),
                         ("GND", "GND", ""), ("GAIN, SD", "", "open")], "speaker on + / -")
ADS = ("ADS1115", [("SDA", None, ""), ("SCL", None, ""), ("VDD", "3V3", ""), ("GND", "GND", ""),
                   ("ADDR", "GND", ""), ("A0", "", "IR photodiode")], "A0: see IR schematic")
ADS_SW = ("ADS1115", [("SDA", None, ""), ("SCL", None, ""), ("VDD", "3V3", ""), ("GND", "GND", ""),
                      ("ADDR", "GND", ""), ("A0", "", "IR photodiode"), ("A1", "", "AD8318 divider")], "A0, A1: see schematics")
MIC = ("INMP441 mic", [("SCK", None, ""), ("WS", None, ""), ("SD", None, ""), ("VDD", "3V3", ""), ("GND", "GND", ""),
                       ("L/R", "GND", "")], "")
TO_C3 = ("to bridge C3", [("C3 D7 (RX)", None, ""), ("C3 D6 (TX)", None, ""), ("C3 3V3", "3V3", "its power"),
                         ("GND", "GND", "")], "unplug its 3V3 to flash the C3")
TO_C5 = ("to scanner C5", [("C5 A4 (RX)", None, ""), ("C5 A3 (TX)", None, ""), ("C3 3V3 pin", "3V3", "from the scanner's 3V3"),
                         ("GND", "GND", "")], "no USB here while 3V3 is on")
FET = ("P-MOSFET gate", [("gate", None, "")], "AD8318 power: see schematic")
SWEEP_BTN = ("Sweep button", [("leg 1", None, ""), ("leg 2", "GND", "")], "D9 is BOOT: not held at power-on")


def mods(*defs):
    return {d[0]: d for d in defs}


PLANS = {
    "mini_c5": ("Mini: XIAO ESP32-C5", mods(LED1, BUZZER, (BUTTON[0] + " (optional)", BUTTON[1], "")),
                {"D0": [("Buzzer", "+", "gpio")], "D1": [("Mute button (optional)", "leg 1", "gpio")],
                 "D4": [("LED", "DIN", "gpio")]},
                {"D2": "leave free: strapping pin", "D3": "leave free: strapping pin"}),
    "logger_c5": ("Logger: FireBeetle 2 ESP32-C5-U", mods(BUZZER, BUTTON, LED, SD, OLED, GPS),
                  {"D2": [("Buzzer", "+", "gpio")], "A2": [("Mute button", "leg 1", "gpio")],
                   "D12": [("LEDs (3, chained)", "DIN", "gpio")], "D11": [("microSD module (3.3 V)", "CS", "spi")],
                   "SDA": [("OLED SSD1306", "SDA", "i2c")], "SCL": [("OLED SSD1306", "SCL", "i2c")],
                   "TX": [("GPS BE-180", "RX", "uart")], "RX": [("GPS BE-180", "TX", "uart")],
                   "SCK": [("microSD module (3.3 V)", "SCK", "spi")], "MI": [("microSD module (3.3 V)", "MISO", "spi")], "MO": [("microSD module (3.3 V)", "MOSI", "spi")]},
                  FB_NOTES, "fb"),
    "pro_c5": ("Pro scanner: FireBeetle 2 ESP32-C5-U", mods(TO_C3, LED, SD, OLED, GPS),
               {"A3": [("to bridge C3", "C3 D7 (RX)", "link")], "A4": [("to bridge C3", "C3 D6 (TX)", "link")],
                "D12": [("LEDs (3, chained)", "DIN", "gpio")], "D11": [("microSD module (3.3 V)", "CS", "spi")],
                "SDA": [("OLED SSD1306", "SDA", "i2c")], "SCL": [("OLED SSD1306", "SCL", "i2c")],
                "TX": [("GPS BE-180", "RX", "uart")], "RX": [("GPS BE-180", "TX", "uart")],
                "SCK": [("microSD module (3.3 V)", "SCK", "spi")], "MI": [("microSD module (3.3 V)", "MISO", "spi")], "MO": [("microSD module (3.3 V)", "MOSI", "spi")]},
               FB_NOTES, "fb"),
    "pro_c3": ("Pro bridge: XIAO ESP32-C3", mods(AMP, ADS, TO_C5),
               {"D1": [("MAX98357A amp", "BCLK", "i2s")], "D2": [("MAX98357A amp", "LRC", "i2s")],
                "D3": [("MAX98357A amp", "DIN", "i2s")], "D4": [("ADS1115", "SDA", "i2c")], "D5": [("ADS1115", "SCL", "i2c")],
                "D6": [("to scanner C5", "C5 A4 (RX)", "link")], "D7": [("to scanner C5", "C5 A3 (TX)", "link")]}),
    "sweep_c5": ("Sweep scanner: FireBeetle 2 ESP32-C5-U", mods(TO_C3, CC1101, SD, OLED, GPS),
                 {"A3": [("to bridge C3", "C3 D7 (RX)", "link")], "A4": [("to bridge C3", "C3 D6 (TX)", "link")],
                  "D2": [("CC1101 (receive only)", "CSN", "spi")], "D11": [("microSD module (3.3 V)", "CS", "spi")],
                  "SDA": [("OLED SSD1306", "SDA", "i2c")], "SCL": [("OLED SSD1306", "SCL", "i2c")],
                  "TX": [("GPS BE-180", "RX", "uart")], "RX": [("GPS BE-180", "TX", "uart")],
                  "SCK": [("microSD module (3.3 V)", "SCK", "spi"), ("CC1101 (receive only)", "SCK", "spi")],
                  "MI": [("microSD module (3.3 V)", "MISO", "spi"), ("CC1101 (receive only)", "SO", "spi")],
                  "MO": [("microSD module (3.3 V)", "MOSI", "spi"), ("CC1101 (receive only)", "SI", "spi")]},
                 FB_NOTES, "fb"),
    "sweep_c3": ("Sweep bridge: XIAO ESP32-C3", mods(LED, AMP, MIC, ADS_SW, TO_C5, FET, SWEEP_BTN),
                 {"D0": [("LEDs (3, chained)", "DIN", "gpio")],
                  "D1": [("MAX98357A amp", "BCLK", "i2s"), ("INMP441 mic", "SCK", "i2s")],
                  "D2": [("MAX98357A amp", "LRC", "i2s"), ("INMP441 mic", "WS", "i2s")],
                  "D3": [("MAX98357A amp", "DIN", "i2s")], "D4": [("ADS1115", "SDA", "i2c")], "D5": [("ADS1115", "SCL", "i2c")],
                  "D6": [("to scanner C5", "C5 A4 (RX)", "link")], "D7": [("to scanner C5", "C5 A3 (TX)", "link")],
                  "D8": [("P-MOSFET gate", "gate", "gpio")], "D9": [("Sweep button", "leg 1", "gpio")],
                  "D10": [("INMP441 mic", "SD", "i2s")]}),
}

PP, MP = 30, 22          # board pin pitch, module pin pitch
TAG = 80                 # room for power tags beside module pins
BW, LANE = 150, 13       # board width, lane spacing
MW = 190                 # module box width


def wiring_svg(key):
    title, modules, conns, *rest = PLANS[key]
    pin_notes = rest[0] if rest else {}
    board = rest[1] if len(rest) > 1 else "xiao"
    LEFT, RIGHT = BOARD_PINS[board]
    side_of_pin = {p: "L" for p in LEFT} | {p: "R" for p in RIGHT}
    pin_y0 = 115
    pin_y = {p: pin_y0 + i * PP for i, p in enumerate(LEFT)} | {p: pin_y0 + i * PP for i, p in enumerate(RIGHT)}

    # module side = the side most of its pins are on (ties: side of its first pin)
    first, votes = {}, {}
    for p in LEFT + RIGHT:
        for m, _, _ in conns.get(p, []):
            first.setdefault(m, p)
            votes.setdefault(m, {"L": 0, "R": 0})[side_of_pin[p]] += 1
    side_of_mod = {m: (max("LR", key=lambda k: votes[m][k]) if votes[m]["L"] != votes[m]["R"] else side_of_pin[first[m]])
                   for m in first}
    sides = {"L": [], "R": []}
    for m, p in sorted(first.items(), key=lambda kv: min(pin_y[q] for q, ts in conns.items() for t in ts
                                                          if t[0] == kv[0] and side_of_pin[q] == side_of_mod[kv[0]])
                       if any(side_of_pin[q] == side_of_mod[kv[0]] for q, ts in conns.items() for t in ts if t[0] == kv[0])
                       else pin_y[kv[1]]):
        sides[side_of_mod[m]].append(m)

    # wires per side (a wire can branch to several module pins)
    wires = []
    for p, targets in conns.items():
        wires.append(dict(pin=p, side=side_of_pin[p], targets=targets, kind=targets[0][2]))

    # module placement: stacked per side, centred roughly on their pins
    n_lanes = {s: sum(1 for w in wires if w["side"] == s) + sum(1 for w in wires if any(
        side_of_mod[t[0]] != w["side"] for t in w["targets"]) and w["side"] != s) for s in "LR"}
    lane_w = {s: max(3, n_lanes[s]) * LANE + 50 for s in "LR"}
    bx = 20 + MW + TAG + lane_w["L"]
    ex = bx + BW + lane_w["R"] + TAG                 # x of right modules' left edge
    mod_box, mod_pin = {}, {}
    for s in "LR":
        y = 66
        for m in sides[s]:
            name, pins, note = modules[m]
            ys = [pin_y[p] for p, ts in conns.items() for t in ts if t[0] == m and side_of_pin[p] == s] or [pin_y0]
            h = 34 + len(pins) * MP + (16 if note else 0)
            top = max(y, min(ys) - 45)
            x0 = 20 if s == "L" else ex
            mod_box[m] = (x0, top, MW, h, name, note)
            for i, (pn, net, pnote) in enumerate(pins):
                mod_pin[(m, pn)] = (x0 + (MW if s == "L" else 0), top + 34 + i * MP + MP / 2, net, pnote)
            y = top + h + 18
    bottom_mods = max([b[1] + b[3] for b in mod_box.values()] + [0])
    by0, by1 = 75, pin_y0 + max(len(LEFT), len(RIGHT)) * PP - 10 + (25 if board == "fb" else 0)
    H = max(bottom_mods, by1 + 60 + 14 * len([1 for w in wires])) + 50

    # lanes: brute-force the order with the fewest crossings, per side
    def segments(w, lane_x, cross_y):
        bxp = bx if w["side"] == "L" else bx + BW
        y0 = pin_y[w["pin"]]
        segs = [((bxp, y0), (lane_x, y0))]
        for m, mp, _ in w["targets"]:
            px, py, _, _ = mod_pin[(m, mp)]
            if (px < bx) == (w["side"] == "L"):
                segs += [((lane_x, y0), (lane_x, py)), ((lane_x, py), (px, py))]
            else:                                   # crossover under the board
                ox = cross_lane[id(w)]
                segs += [((lane_x, y0), (lane_x, cross_y)), ((lane_x, cross_y), (ox, cross_y)),
                         ((ox, cross_y), (ox, py)), ((ox, py), (px, py))]
        return segs

    cross = [w for w in wires if any((mod_pin[(t[0], t[1])][0] < bx) != (w["side"] == "L") for t in w["targets"])]
    cross_lane = {}
    for i, w in enumerate(cross):
        far = "R" if w["side"] == "L" else "L"
        cross_lane[id(w)] = (bx + BW + 20 + (len([x for x in wires if x["side"] == "R"]) + i) * LANE) if far == "R" \
            else (bx - 20 - (len([x for x in wires if x["side"] == "L"]) + i) * LANE)
    cross_y = {id(w): by1 + 34 + i * 14 for i, w in enumerate(cross)}

    def crossings(segs_a, segs_b):
        c = 0
        for (a1, a2) in segs_a:
            for (b1, b2) in segs_b:
                ah, bh = a1[1] == a2[1], b1[1] == b2[1]
                if ah == bh:
                    continue
                h_, v_ = ((a1, a2), (b1, b2)) if ah else ((b1, b2), (a1, a2))
                x0, x1 = sorted((h_[0][0], h_[1][0])); y0, y1 = sorted((v_[0][1], v_[1][1]))
                if x0 < v_[0][0] < x1 and y0 < h_[0][1] < y1:
                    c += 1
        return c

    lane_x = {}
    for s in "LR":
        ws = [w for w in wires if w["side"] == s]
        xs = [(bx - 20 - i * LANE) if s == "L" else (bx + BW + 20 + i * LANE) for i in range(len(ws))]
        best = None
        perms = itertools.permutations(range(len(ws))) if len(ws) <= 7 else [tuple(range(len(ws)))]
        for perm in perms:
            segs = [segments(w, xs[perm[i]], cross_y.get(id(w), 0)) for i, w in enumerate(ws)]
            c = sum(crossings(segs[i], segs[j]) for i in range(len(ws)) for j in range(i + 1, len(ws)))
            if best is None or c < best[0]:
                best = (c, perm)
                if c == 0:
                    break
        for i, w in enumerate(ws):
            lane_x[id(w)] = xs[best[1][i]]

    W = (ex + MW + 20) if sides["R"] else (bx + BW + 40)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}" '
         f'font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="13">',
         f'<rect width="100%" height="100%" fill="#ffffff"/>',
         f'<text x="20" y="28" font-size="17" font-weight="700" fill="#17222c">{escape(title)}</text>']
    # board
    o.append(f'<rect x="{bx + BW / 2 - 22}" y="{by0 - 14}" width="44" height="20" rx="4" fill="#b0bec5" stroke="#455a64"/>')
    o.append(f'<text x="{bx + BW / 2}" y="{by0 - 0}" text-anchor="middle" font-size="10" fill="#263238">USB-C</text>')
    o.append(f'<rect x="{bx}" y="{by0}" width="{BW}" height="{by1 - by0 + 20}" rx="8" fill="#1d3557" stroke="#0b1c30"/>')
    o.append(f'<text x="{bx + BW / 2}" y="{by1 - 4}" text-anchor="middle" fill="#ffffff" font-weight="600">'
             f'{escape(title.split(": ")[1].replace("XIAO ", "XIAO "))}</text>')
    o.append(f'<text x="{bx + BW / 2}" y="{by1 + 12}" text-anchor="middle" fill="#cfd8dc" font-size="10">component side up</text>')
    for p, y in pin_y.items():
        left = p in LEFT
        x = bx if left else bx + BW
        used = p in conns
        o.append(f'<circle cx="{x}" cy="{y}" r="5" fill="{"#ffd54f" if used else "#78909c"}" stroke="#0b1c30"/>')
        o.append(f'<text x="{x + (12 if left else -12)}" y="{y + 4}" text-anchor="{"start" if left else "end"}" '
                 f'fill="#ffffff" font-weight="600">{escape(p.split("#")[0])}</text>')
        if p in pin_notes:          # e.g. strapping pins to leave unconnected
            o.append(f'<text x="{x + (-12 if left else 12)}" y="{y + 4}" text-anchor="{"end" if left else "start"}" '
                     f'fill="#b71c1c" font-size="11" font-style="italic">{escape(pin_notes[p])}</text>')
    if board == "fb":
        o.append(f'<text x="20" y="46" fill="#455a64" font-size="12">'
                 f'Battery: plugs into the board\'s socket through the switch cable. Every module, light and the bridge '
                 f'run from the always-on 3V3 (see the power schematic).</text>')
    elif key.endswith("_c3"):
        o.append(f'<text x="20" y="46" fill="#455a64" font-size="12">'
                 f'Power: the C3\'s 3V3 pin is fed from the scanner\'s always-on 3V3; its BAT pads stay empty '
                 f'(see the power schematic).</text>')
    else:
        o.append(f'<text x="20" y="46" fill="#455a64" font-size="12">'
                 f'BAT+ / BAT- pads on the underside go to switched VBAT / GND (see the power schematic).</text>')
    # wires
    for w in wires:
        col = KIND_COL[w["kind"]]
        lx = lane_x[id(w)]
        segs = segments(w, lx, cross_y.get(id(w), 0))
        pts = []
        for a, b in segs:
            o.append(f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" stroke="{col}" stroke-width="2.4" stroke-linecap="round"/>')
        if len(w["targets"]) > 1:
            ys = sorted(mod_pin[(m, mp)][1] for m, mp, _ in w["targets"])
            for y in ys[:-1]:
                o.append(f'<circle cx="{lx}" cy="{y}" r="4" fill="{col}"/>')
    # modules
    for m, (x0, top, mw, h, name, note) in mod_box.items():
        s = "L" if x0 < bx else "R"
        o.append(f'<rect x="{x0}" y="{top}" width="{mw}" height="{h}" rx="6" fill="#f4f7f9" stroke="#90a4ae"/>')
        o.append(f'<text x="{x0 + 10}" y="{top + 21}" font-weight="700" fill="#17222c">{escape(m)}</text>')
        if note:
            o.append(f'<text x="{x0 + 10}" y="{top + h - 8}" font-size="11" fill="#546e7a">{escape(note)}</text>')
    for (m, pn), (px, py, net, pnote) in mod_pin.items():
        s = "L" if px <= bx else "R"
        inner = px - 10 if s == "L" else px + 10
        o.append(f'<circle cx="{px}" cy="{py}" r="4" fill="#ffffff" stroke="#455a64"/>')
        o.append(f'<text x="{inner}" y="{py + 4}" text-anchor="{"end" if s == "L" else "start"}" fill="#17222c">{escape(pn)}</text>')
        tag = net or (pnote if net == "" else None)
        if net:
            bg, fg = NET_COL[net]
            tw = 8 * len(net) + 12
            tx = px + 8 if s == "L" else px - 8 - tw
            o.append(f'<line x1="{px}" y1="{py}" x2="{tx + (0 if s == "L" else tw)}" y2="{py}" stroke="{bg}" stroke-width="2"/>')
            o.append(f'<rect x="{tx}" y="{py - 9}" width="{tw}" height="18" rx="9" fill="{bg}"/>')
            o.append(f'<text x="{tx + tw / 2}" y="{py + 4}" text-anchor="middle" fill="{fg}" font-size="11" font-weight="700">{net}</text>')
            if pnote:
                o.append(f'<text x="{tx + (tw + 6 if s == "L" else -6)}" y="{py + 4}" text-anchor="{"start" if s == "L" else "end"}" '
                         f'font-size="11" fill="#b71c1c">{escape(pnote)}</text>')
        elif net == "" and pnote:
            o.append(f'<text x="{px + (10 if s == "L" else -10)}" y="{py + 4}" text-anchor="{"start" if s == "L" else "end"}" '
                     f'font-size="11" fill="#546e7a" font-style="italic">{escape(pnote)}</text>')
    # legend
    ly = H - 16
    lx = 20
    for k, lab in (("spi", "SPI"), ("i2c", "I2C"), ("uart", "GPS serial"), ("i2s", "I2S audio"), ("link", "board link"), ("gpio", "other")):
        if any(w["kind"] == k for w in wires):
            o.append(f'<line x1="{lx}" y1="{ly - 4}" x2="{lx + 22}" y2="{ly - 4}" stroke="{KIND_COL[k]}" stroke-width="3"/>')
            o.append(f'<text x="{lx + 28}" y="{ly}" font-size="12" fill="#37474f">{lab}</text>')
            lx += 40 + 7.5 * len(lab)
    o.append("</svg>")
    return "\n".join(o)


# ===================================================================== small circuit diagrams
INK, MUTED = "#17222c", "#546e7a"


class Sch:
    """Tiny fixed-coordinate schematic writer: proper symbols for R, diode, LED, photodiode, switch,
    battery, ground and rails; transistors and modules as labelled boxes with named pins."""

    def __init__(self, w, h, title):
        self.w, self.h = w, h
        self.o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
                  f'font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="13" fill="none" stroke-linecap="round">',
                  f'<rect width="100%" height="100%" fill="#ffffff" stroke="none"/>',
                  f'<text x="16" y="24" font-size="15" font-weight="700" fill="{INK}" stroke="none">{escape(title)}</text>']

    def line(self, *pts, col=INK, w=2):
        self.o.append(f'<polyline points="{" ".join(f"{x},{y}" for x, y in pts)}" stroke="{col}" stroke-width="{w}"/>')

    def text(self, x, y, s, anchor="start", size=13, col=INK, bold=False):
        for i, part in enumerate(s.split("\n")):
            self.o.append(f'<text x="{x}" y="{y + i * (size + 3)}" text-anchor="{anchor}" font-size="{size}" '
                          f'fill="{col}" stroke="none"{" font-weight=\"700\"" if bold else ""}>{escape(part)}</text>')

    def dot(self, x, y, open_=False, label=None, side="left"):
        self.o.append(f'<circle cx="{x}" cy="{y}" r="{4.5 if open_ else 3.5}" fill="{"#fff" if open_ else INK}" stroke="{INK}" stroke-width="2"/>')
        if label:
            self.text(x + (-10 if side == "left" else 10), y + 4, label, "end" if side == "left" else "start", bold=True)

    def res(self, x1, y1, x2, y2, label="", side="right"):
        vert = x1 == x2
        L = abs((y2 - y1) if vert else (x2 - x1)); s = 1 if (y2 > y1 if vert else x2 > x1) else -1
        lead, z = (L - 36) / 2, 7
        pts = []
        for i, t in enumerate([0, lead] + [lead + 3 + 6 * k for k in range(6)] + [L - lead, L]):
            off = 0 if i in (0, 1, 8, 9) else (z if i % 2 else -z)
            pts.append((x1 + off, y1 + s * t) if vert else (x1 + s * t, y1 + off))
        self.line(*pts)
        if label:
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            if vert:
                self.text(mx + (14 if side == "right" else -14), my + 4, label, "start" if side == "right" else "end")
            else:
                self.text(mx, my - 14, label, "middle")

    def diode(self, x, y1, y2, label="", side="right", kind="diode"):
        """Vertical diode from y1 to y2; current flows y1 -> y2 (cathode bar at y2)."""
        s = 1 if y2 > y1 else -1
        m = (y1 + y2) / 2
        self.line((x, y1), (x, m - s * 9)); self.line((x, m + s * 9), (x, y2))
        self.o.append(f'<polygon points="{x - 9},{m - s * 9} {x + 9},{m - s * 9} {x},{m + s * 9}" fill="{INK}" stroke="{INK}" stroke-width="1.5"/>')
        self.line((x - 10, m + s * 9), (x + 10, m + s * 9))
        if kind in ("led", "photo"):       # arrows out (LED) or in (photodiode)
            for dy in (-6, 4):
                a, b = ((x + 12, m + dy), (x + 24, m + dy - 10)) if kind == "led" else ((x + 26, m + dy - 12), (x + 13, m + dy - 1))
                self.line(a, b, w=1.5)
                self.o.append(f'<circle cx="{b[0]}" cy="{b[1]}" r="2" fill="{INK}" stroke="none"/>')
        if label:
            self.text(x + (30 if side == "right" else -16), m + 4, label, "start" if side == "right" else "end")

    def gnd(self, x, y):
        self.line((x, y), (x, y + 8)); self.line((x - 11, y + 8), (x + 11, y + 8))
        self.line((x - 7, y + 12), (x + 7, y + 12)); self.line((x - 3, y + 16), (x + 3, y + 16))

    def rail(self, x, y, label):
        self.line((x - 12, y), (x + 12, y)); self.text(x, y - 7, label, "middle", bold=True)

    def box(self, x, y, w, h, title, pins=(), fill="#f4f7f9"):
        """pins: (name, side, offset) -> returns {name: (x, y)} of pin ends."""
        self.o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="{fill}" stroke="#78909c" stroke-width="1.5"/>')
        self.text(x + w / 2, y + h / 2 + 4 - 8 * (title.count("\n")), title, "middle", bold=True)
        ends = {}
        for name, side, off in pins:
            px, py = {"L": (x, y + off), "R": (x + w, y + off), "T": (x + off, y), "B": (x + off, y + h)}[side]
            ends[name] = (px, py)
            dx, dy = {"L": (8, 4), "R": (-8, 4), "T": (0, 14), "B": (0, -6)}[side]
            self.text(px + dx, py + dy, name, {"L": "start", "R": "end", "T": "middle", "B": "middle"}[side], size=11, col=MUTED)
        return ends

    def save(self, name):
        self.o.append("</svg>")
        (OUT / f"{name}.svg").write_text("\n".join(self.o), encoding="utf-8")
        print(OUT / f"{name}.svg")


def schematics():
    # ---- power (Logger, Pro, Sweep: battery plugs into the FireBeetle)
    s = Sch(760, 300, "Power: Logger, Pro, Sweep")
    bx, top, bot = 70, 80, 250
    s.line((bx, top), (bx, 132)); s.line((bx - 18, 132), (bx + 18, 132), w=3); s.line((bx - 10, 142), (bx + 10, 142), w=3)
    s.line((bx, 142), (bx, bot)); s.text(bx - 26, 130, "LiPo\n3.7 V", "end"); s.text(bx + 24, 128, "+", size=12, col=MUTED)
    s.text(bx + 10, top - 26, "JST-PH 2.0 plug (check + / - first)", size=11, col="#b71c1c")
    s.line((bx, top), (150, top)); s.dot(150, top)
    s.line((150, top), (186, top - 16)); s.dot(192, top); s.text(171, top + 26, "switch cable\n(Adafruit 3064)", "middle", size=11, col=MUTED)
    s.line((192, top), (250, top))
    s.line((bx, bot), (250, bot))
    f = s.box(250, top - 30, 200, bot - top + 60, "FireBeetle 2\nESP32-C5-U\n(scanner)\n\ncharger + 3.3 V\nregulator on the board",
              [("BAT +", "L", 30), ("BAT -", "L", bot - top + 30), ("3V3 (always on)", "R", 50), ("GND", "R", bot - top + 30)])
    s.line(f["3V3 (always on)"], (520, top + 20)); s.dot(520, top + 20)
    s.text(528, top + 4, "3V3 rail", bold=True)
    s.text(528, top + 24, "every module's VCC / VDD\nLED VCC, buzzer (Logger)\nbridge C3 3V3 pin, on a jumper\n"
                          "    plug (Pro, Sweep)\namp VIN, lens finder,\nP-MOSFET source (Sweep)", size=12)
    s.line(f["GND"], (700, bot)); s.dot(520, bot); s.gnd(700, bot)
    s.text(528, bot - 8, "GND: every module, both boards", size=12)
    s.text(16, 292, "Charge through the scanner's USB-C. Never plug USB into the bridge while its 3V3 jumper is on.",
           size=12, col="#b71c1c")
    s.save("power")

    # ---- power (Mini: battery soldered to the XIAO's pads)
    s = Sch(640, 230, "Power: Mini")
    bx, top, bot = 70, 70, 190
    s.line((bx, top), (bx, 112)); s.line((bx - 18, 112), (bx + 18, 112), w=3); s.line((bx - 10, 122), (bx + 10, 122), w=3)
    s.line((bx, 122), (bx, bot)); s.text(bx - 26, 110, "LiPo\n3.7 V", "end"); s.text(bx + 24, 108, "+", size=12, col=MUTED)
    s.line((bx, top), (150, top)); s.dot(150, top)
    s.line((150, top), (186, top - 16)); s.dot(192, top); s.text(171, top + 26, "slide switch", "middle", col=MUTED)
    s.line((192, top), (300, top)); s.dot(300, top)
    s.text(306, top - 10, "VBAT (switched)", bold=True)
    s.line((300, top), (300, 110), (330, 110))
    s.text(338, 106, "BAT+ pad on the XIAO (underside)\nLED VCC", size=12)
    s.line((bx, bot), (560, bot)); s.dot(300, bot); s.gnd(560, bot)
    s.text(306, bot - 8, "GND: BAT- pad, the LED, the buzzer", size=12)
    s.save("power_mini")

    # ---- buzzer: piezo or magnetic (Mini, Logger)
    s = Sch(760, 300, "Buzzer: measure it first")
    s.text(16, 60, "Piezo (reads open circuit)", col=MUTED, bold=True)
    s.dot(110, 120, True, "buzzer pin"); s.res(110, 120, 200, 120, "100 Ω")
    s.box(200, 105, 70, 30, "piezo"); s.line((270, 120), (300, 120), (300, 150)); s.gnd(300, 150)
    s.text(380, 60, "Magnetic (reads 16-42 Ω)", col=MUTED, bold=True)
    s.rail(560, 80, "3V3 (Logger) / VBAT (Mini)"); s.line((560, 80), (560, 100)); s.dot(560, 100)
    s.box(530, 100, 60, 48, "buzzer"); s.line((560, 148), (560, 170)); s.dot(560, 170)
    s.line((560, 100), (630, 100)); s.diode(630, 170, 100, "1N4148", "right"); s.line((630, 170), (560, 170))
    q = s.box(490, 190, 140, 72, "NPN 2N3904", [("C", "T", 70), ("B", "L", 36), ("E", "B", 70)])
    s.line((560, 170), q["C"]); s.gnd(*q["E"])
    s.dot(410, 226, True, "buzzer pin"); s.res(410, 226, q["B"][0], 226, "1 k")
    s.save("buzzer")

    # ---- IR photodiode (Pro, Sweep)
    s = Sch(520, 300, "IR photodiode: Pro, Sweep")
    s.rail(150, 60, "3V3"); s.line((150, 60), (150, 75))
    s.diode(150, 150, 75, "IR photodiode\ncathode (short leg) up", "right", kind="photo")
    s.line((150, 150), (150, 165)); s.dot(150, 165); s.line((150, 165), (100, 165)); s.dot(100, 165, True, "ADS1115 A0")
    s.res(150, 165, 150, 250, "470 k\n1 M if it barely moves at night,\n100 k if it sits near 3.3 V by day")
    s.gnd(150, 250)
    s.save("ir_photodiode")

    # ---- lens finder (Pro, Sweep)
    s = Sch(720, 280, "Lens finder: Pro, Sweep (no GPIO)")
    s.rail(70, 56, "3V3 (scanner)"); s.line((70, 56), (70, 80)); s.dot(70, 80)
    s.line((70, 80), (90, 66)); s.dot(96, 80); s.line((80, 60), (86, 60)); s.text(96, 104, "button", col=MUTED)
    s.line((96, 80), (560, 80))
    for i in range(6):
        x = 160 + i * 80
        s.dot(x, 80); s.res(x, 80, x, 160, "220 Ω\n(150 Ω if dim)" if i == 0 else "", "left")
        s.diode(x, 165, 225, "red 3 mm" if i == 5 else "", "right", kind="led"); s.line((x, 160), (x, 165))
        s.gnd(x, 225)
    s.save("lens_finder")

    # ---- AD8318 power and output (Sweep)
    s = Sch(900, 350, "RF detector power and output: Sweep")
    s.rail(150, 58, "3V3 (scanner)"); s.line((150, 58), (150, 90)); s.dot(150, 90)
    f = s.box(110, 108, 130, 72, "AO3407\nP-MOSFET", [("S", "T", 40), ("G", "L", 32), ("D", "B", 40)])
    s.line((150, 90), f["S"])
    s.line((150, 90), (70, 90)); s.res(70, 90, 70, 140, "100 k", "left"); s.line((70, 140), f["G"]); s.dot(70, 140)
    s.text(158, 200, "(AO3401 also works)", size=11, col=MUTED)
    s.line((70, 140), (40, 140)); s.dot(40, 140, True)
    s.text(40, 168, "bridge C3 D8\nHIGH = off", "middle", size=12, bold=True)
    s.line(f["D"], (150, 215), (240, 215))
    m = s.box(240, 185, 160, 60, "MT3608\nset to 5.0 V", [("IN", "L", 30), ("OUT", "R", 30), ("GND", "B", 80)])
    s.line(m["OUT"], (450, 215)); s.gnd(*m["GND"])
    a = s.box(450, 185, 150, 60, "AD8318", [("VCC", "L", 30), ("VOUT", "R", 30), ("GND", "B", 75), ("RF IN", "T", 75)])
    s.gnd(*a["GND"]); s.line(a["RF IN"], (525, 150))
    s.line((525, 150), (525, 120)); s.line((510, 105), (525, 120), (540, 105), (510, 105))
    s.text(548, 118, "wideband antenna (SMA, +X wall)", size=12)
    s.line(a["VOUT"], (680, 215)); s.dot(680, 215)
    s.res(680, 215, 680, 260, "10 k"); s.dot(680, 260); s.line((680, 260), (740, 260)); s.dot(740, 260, True, "ADS1115 A1", "right")
    s.res(680, 260, 680, 305, "10 k", "left"); s.gnd(680, 305)
    s.text(16, 314, "Bench-test the MOSFET: MT3608 output ~0 V with D8 HIGH (gate = source = 3.3 V), and 5.0 V with D8 LOW\n"
                    "and the AD8318 connected. Set the MT3608 to 5.0 V before connecting the AD8318.", size=12, col="#b71c1c")
    s.save("ad8318_power")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for key in PLANS:
        (OUT / f"wiring_{key}.svg").write_text(wiring_svg(key), encoding="utf-8")
        print(OUT / f"wiring_{key}.svg")
    schematics()
