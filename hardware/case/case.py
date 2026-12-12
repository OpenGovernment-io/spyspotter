"""
Spy Spotter case generator (CadQuery), one parametric design for all four prototype tiers.

  python hardware/case/case.py                 # all tiers -> hardware/case/stl/<tier>_{base,shelf,lid}.stl
  python hardware/case/case.py --tier pro      # one tier
  python hardware/case/case.py --check         # layout check only (every tier and option), no STLs
  python hardware/case/case.py --tier pro --speaker 50 --speaker-depth 20
      large speaker (21-50 mm, e.g. the XLY 4 ohm 3 W: 50 x 20), Pro/Sweep only: the case grows 20 mm in X
      (+1 mm per mm over 40) and the speaker takes the +X end of the lid. The case is as tall as the speaker
      needs to clear whatever sits under it (shelf parts, switch, button).
      MEASURE your speaker: D = frame/flange diameter, depth = frame face to back of magnet. -> *_spk<D>.stl
  python hardware/case/case.py --tier pro --parts my_parts.json --fit --out my_stl
      your measured sizes (the case page, tools/case/, writes this file), grown until the check passes
  add --sma (any tier): 6.5 mm hole for a U.FL -> SMA/RP-SMA bulkhead pigtail (external scanner antenna),
      clear of that tier's other parts. Only the base changes. -> <tier>_base[_spk<D>]_sma.stl

Every part has a printed holder (docs/ASSEMBLY.md "Mounting"): board cradles (XIAO; the FireBeetle 2
ESP32-C5-U scanner of the Logger, Pro and Sweep) with a back stop so a USB plug can't push the board in, a rim
for the GPS, corner brackets for modules, the battery and the OLED, rings for the speaker and buzzer, a tube
for the IR photodiode, a collar for the lens-finder LEDs, and on the Mini a pocket behind the slide switch.
Logger / Pro / Sweep have no slide switch: the battery plugs into the FireBeetle through a JST-PH switch cable,
whose in-line switch sits on the shelf against the wall with its button in a round hole (hot glue). Holders locate parts; a dab of hot glue or thin foam tape keeps them down.

Part sizes in PARTS are NOMINAL (datasheets / typical listings). MEASURE YOUR PARTS, edit PARTS, run
--check, then print. The check fails if any two parts, holders, bosses or openings collide.

Run from the repo root. Coordinates: origin at the interior centre, z = 0 at the interior floor, mm.
Print in PETG or PLA. Never metal- or carbon-filled filament: it blocks Wi-Fi, Bluetooth and GPS.
"""
import argparse, copy, math, sys
from pathlib import Path

WALL, FLOOR, LID_T = 2.0, 2.0, 2.0
CORNER_R = 3.0
LEDGE_W, SHELF_T, CLR = 1.5, 2.0, 0.4
BOSS_R, BOSS_IN, PILOT_D, SCREW_CLR = 2.5, 2.5, 1.8, 2.4   # M2 self-tapping; boss centre BOSS_IN from walls
USB = (12.0, 7.0)                                    # cutout fits a cable overmold
SMA_HOLE = 6.5               # 1/4-36 bulkhead thread; 8 mm hex nut + washer inside

G = 0.3          # gap between a part and a wall
GAP = 0.8        # minimum gap between two parts (holders between them are trimmed to fit)
H_T, H_CLR = 1.2, 0.3        # holder wall thickness, clearance around a part
PAD_H = 1.0      # XIAO support pads (and foam tape under parts that sit on the battery)
XIAO_PCB, USB_ABOVE_PCB = 1.2, 1.6

# Lens finder: sight tube floor -> lid, six 3 mm red LEDs in a collar under the lid
LENS_SIGHT_R, LENS_TUBE_R, LENS_LED_R, LENS_COLLAR_R, LENS_COLLAR_T = 3.0, 4.5, 6.5, 9.3, 3.0
# Slide switch SS12D00 mounted on its side: lever through a slot, body in a pocket on the wall (Mini)
SW_SLOT, SW_BODY, SW_POCKET_D = (5.0, 2.4), (8.8, 3.8), 2.5
SW_NOTCH = 7.0 + CLR         # shelf notch at the switch: clears the pocket and a fitted switch's pins
# In-line switch of a JST-PH switch cable (Adafruit 3064; Logger / Pro / Sweep): its button through a round
# hole in the wall, its body on the shelf against the wall (hot glue). GUESSED sizes, not measured:
# hole, body depth into the case, body length along the wall, body height. Measure yours (PARTS "pswitch").
PSW_HOLE = 8.0
# Photodiode (5 mm, e.g. SFH 203 FA): tube under the lid, flange rests on the tube end
PD_HOLE, PD_TUBE = 5.2, 5.5

# ---- parts: NOMINAL sizes, measure yours ----
# box parts: x, y (wall parts: x = depth into the case, y = width along the wall), h = height above the
# surface it sits on (shelf/floor) or below the lid. Round parts: d, h.
PARTS = {
    "xiao":    dict(box=(21.0, 17.8), h=6.5, hold="cradle"),   # XIAO C5 / C3 / S3; h incl. pads, USB-C, wires
    "fb":      dict(box=(60.5, 25.4), h=9.0, hold="cradle"),   # FireBeetle 2 ESP32-C5-U (DFR1287), 25.4 x 60 PCB
                                                       # (DFRobot drawing) + USB-C lip; h incl. pads, battery
                                                       # plug, U.FL plug and header wires: a GUESS, measure
    "pswitch": dict(box=(11.0, 26.0), h=12.0, hold="none"),  # switch cable's in-line switch: depth, length, height
    "gps":     dict(box=(18.5, 18.5), h=7.0, hold="rim"),      # Beitian BE-180 (listed 18 x 18 x 6)
    "sd":      dict(box=(20.0, 18.0), h=4.5, hold="corners"),  # mini microSD SPI module, card slot at the wall
    "ads1115": dict(box=(28.0, 17.5), h=4.0, hold="corners"),
    "amp":     dict(box=(19.5, 18.0), h=4.0, hold="corners"),  # MAX98357A breakout
    "cc1101":  dict(box=(30.0, 16.0), h=6.0, hold="corners"),  # bend a spring antenna flat along the board
    "mt3608":  dict(box=(36.5, 17.0), h=7.0, hold="corners"),
    "fet":     dict(box=(12.0, 9.0), h=4.0, hold="corners"),   # P-MOSFET + resistor on a scrap of perfboard
    "ad8318":  dict(box=(40.0, 25.0), h=8.0, hold="corners", conn_z=5.0),   # SMA jack at the wall end
    "bat500":  dict(box=(35.5, 30.5), h=5.0, hold="corners"),  # 503035
    "bat1000": dict(box=(50.5, 34.5), h=5.0, hold="corners"),  # 503450
    "oled":    dict(box=(27.5, 27.8), h=6.0, hold="corners", ofs=(0.0, 0.0)),  # SSD1306 0.96"; ofs = PCB
                                                       # centre minus visible-area centre (measure)
    "led":     dict(box=(10.0, 10.0), h=3.5, hold="corners"),  # WS2812 5050 breakout
    "mic":     dict(box=(14.0, 14.0), h=3.5, hold="corners"),  # INMP441, sound port at its centre
    "spk":     dict(d=20.0, h=5.0, hold="ring"),               # 20 mm 8 ohm speaker (--speaker for big ones)
    "buzzer":  dict(d=9.0, h=5.5, hold="ring"),
    "pd":      dict(d=5.0, h=PD_TUBE + 1.0, hold="tube"),
    "lens":    dict(d=2 * LENS_COLLAR_R, h=LENS_COLLAR_T + 3.0, hold="collar"),   # + LED legs, resistors
}

# Placements. floor = battery bay (under the shelf), shelf = on the shelf (Mini: on the battery),
# lid = hanging under the lid. at=(x, y) centre, or wall=face + along for parts that use a wall opening.
# walls: ("switch" | "pswitch" | "button", face, along[, label[, z above the shelf top]]). slots: wire holes in the shelf
# (x, y, w, h); the 9 x 7 ones let the battery's JST-PH plug up to the switch cable.
LEDS3 = dict(p="led", n=3, rot=True)      # three WS2812 breakouts in a column
TIERS = {
    "mini": dict(
        inner=(45, 39, 14), ledge=None, deck=5.0,           # deck = top of the battery
        floor=[dict(p="bat500", at=(0, 0))],
        shelf=[dict(p="xiao", wall="-X", along=0, label="C5")],
        lid=[dict(p="led", at=(8, -9)), dict(p="buzzer", at=(8, 10))],
        walls=[("switch", "+Y", -8)], slots=[],
        note="C5 on foam tape on top of a 503035 500 mAh cell; a U under the lid is its back stop"),
    "logger": dict(
        inner=(81, 54, 25), ledge=7,
        floor=[dict(p="bat1000", at=(-4, 0))],
        shelf=[dict(p="fb", wall="-X", along=-8.5, label="C5"),
               dict(p="sd", wall="+Y", along=-14),
               dict(p="gps", at=(6, 15.5))],
        lid=[dict(p="oled", at=(-7, -9)),
             dict(LEDS3, at=(-29, -8)),
             dict(p="buzzer", at=(23, 16))],
        walls=[("pswitch", "+X", -8, "on/off switch"), ("button", "+X", 16, "mute button")], slots=[(25.5, -8, 9, 7)],
        note="FireBeetle C5 along the -X wall; battery bay below the shelf"),
    "pro": dict(
        inner=(84, 62, 28), ledge=7,
        floor=[dict(p="bat1000", at=(-12, -6)),
               dict(p="ads1115", at=(24, -13), rot=True)],
        shelf=[dict(p="fb", wall="-X", along=-11.8, label="scanner C5"),
               dict(p="xiao", wall="+X", along=-14, label="bridge C3"),
               dict(p="sd", wall="+Y", along=-26),
               dict(p="gps", at=(-6, 19.5))],
        lid=[dict(LEDS3, at=(-36.5, 7.5)),
             dict(p="pd", at=(-36, -20)),
             dict(p="oled", at=(-16.9, -12)),
             dict(p="lens", at=(30, 6)),
             dict(p="spk", at=(8.5, -15)),
             dict(p="amp", at=(8, 14), rot=True)],
        walls=[("pswitch", "+Y", 22, "on/off switch"), ("button", "-X", 14, "lens button", 10)], slots=[(22.5, -1, 3.5, 6), (22, 14, 9, 7)],
        note="FireBeetle C5 scanner along the -X wall, C3 bridge at the +X wall, ADS1115 in the bay beside the battery",
        big=dict(   # --speaker 40: +20 mm in X, speaker at the +X end of the lid
            floor=[dict(p="bat1000", at=(-30, 0), rot=True),
                   dict(p="ads1115", at=(14, -13), rot=True)],
            shelf=[dict(p="fb", wall="-X", along=-12, label="scanner C5"),
                   dict(p="xiao", wall="+X", along=-14, label="bridge C3"),
                   dict(p="amp", at=(16.3, 10.5)),
                   dict(p="sd", wall="+Y", along=36),
                   dict(p="gps", at=(-10, 21.3))],
            lid=[dict(LEDS3, at=(-46.5, 7.5)),
                 dict(p="pd", at=(-46, -20)),
                 dict(p="oled", at=(-26.9, -12)),
                 dict(p="lens", at=(-3, 7)),
                 dict(p="spk")],
            walls=[("pswitch", "+Y", -33, "on/off switch"), ("button", "-X", 14, "lens button", 10)], slots=[(14, -3, 4, 3), (-33, 12, 9, 7)])),
    "sweep": dict(
        inner=(92, 66, 30), ledge=10,
        floor=[dict(p="bat1000", at=(-28.2, 0), rot=True),
               dict(p="ad8318", wall="+X", along=0),
               dict(p="mt3608", at=(21.5, 22)),
               dict(p="ads1115", at=(17, -22.3)),
               dict(p="fet", at=(38.5, -22.5))],
        shelf=[dict(p="fb", wall="-X", along=-15, label="scanner C5"),
               dict(p="xiao", wall="+X", along=-16, label="bridge C3"),
               dict(p="sd", wall="+Y", along=-30),
               dict(p="gps", at=(-10, 22)),
               dict(p="cc1101", at=(30.6, 4.5))],
        lid=[dict(LEDS3, at=(-40, 11)),
             dict(p="pd", at=(-40, -22)),
             dict(p="oled", at=(-20.4, -17.1)),
             dict(p="amp", at=(30, 14)),
             dict(p="lens", at=(-2.4, 6)),
             dict(p="spk", at=(31, -17)),
             dict(p="mic", at=(11, -23))],
        walls=[("pswitch", "+Y", 16, "on/off switch"), ("button", "+X", 22, "sweep button"), ("button", "-X", 14, "lens button", 9)], slots=[(19.5, -6, 5, 3), (8, 15, 9, 7)],
        note="FireBeetle C5 along the -X wall; AD8318, MT3608, MOSFET and ADS1115 in the bay beside the battery",
        big=dict(   # --speaker 40: +20 mm in X, speaker at the +X end of the lid
            floor=[dict(p="bat1000", at=(-38.2, 0), rot=True),
                   dict(p="ad8318", wall="+X", along=0),
                   dict(p="mt3608", at=(11.5, 22)),
                   dict(p="ads1115", at=(7, -22.3)),
                   dict(p="fet", at=(28.5, -22.5))],
            shelf=[dict(p="fb", wall="-X", along=-15, label="scanner C5"),
                   dict(p="xiao", wall="+X", along=-16, label="bridge C3"),
                   dict(p="sd", wall="+Y", along=-40),
                   dict(p="gps", at=(-20, 22)),
                   dict(p="cc1101", at=(20.6, 4.5)),
                   dict(p="amp", at=(32, 22.5))],
            lid=[dict(LEDS3, at=(-50, 11)),
                 dict(p="pd", at=(-50, -22)),
                 dict(p="oled", at=(-30.4, -17.1)),
                 dict(p="lens", at=(-12.4, 6)),
                 dict(p="mic", at=(0, -22)),
                 dict(p="spk")],
            walls=[("pswitch", "+Y", 6, "on/off switch"), ("button", "+X", 22, "sweep button"), ("button", "-X", 14, "lens button", 9)], slots=[(9.5, -6, 5, 3), (-2, 15, 9, 7)])),
}
# Per-tier spot for the optional external scanner antenna (--sma): (face, along, z)
SMA_SPOT = {"mini": ("+X", 0, 8.8), "logger": ("-Y", 25, 15.0), "pro": ("-Y", 26, 22.0),
            "sweep": ("+Y", -8, 24.0)}
# ... and for the big-speaker layouts (Pro, Sweep), where the speaker takes the +X end. On the +-Y walls it
# moves -X with the parts for a speaker over 40 mm.
SMA_SPOT_BIG = {"pro": ("-Y", -3, 23.0), "sweep": ("+Y", -12.5, 24.0)}


# ===================================================================== layout (pure Python)
def _rect_gap(a, b):
    dx = max(a[0] - b[2], b[0] - a[2]); dy = max(a[1] - b[3], b[1] - a[3])
    if dx < 0 and dy < 0:
        return max(dx, dy)
    return math.hypot(max(dx, 0), max(dy, 0))


def gap2d(s, t):
    """Separation between two shapes ('rect', x0, y0, x1, y1) / ('circ', cx, cy, r); negative = overlap."""
    if s[0] == "rect" and t[0] == "rect":
        return _rect_gap(s[1:], t[1:])
    if s[0] == "circ" and t[0] == "circ":
        return math.hypot(s[1] - t[1], s[2] - t[2]) - s[3] - t[3]
    c, r = (s, t) if s[0] == "circ" else (t, s)
    x0, y0, x1, y1 = r[1:]
    dx = max(x0 - c[1], 0, c[1] - x1); dy = max(y0 - c[2], 0, c[2] - y1)
    if dx == 0 and dy == 0:
        return -c[3] - min(c[1] - x0, x1 - c[1], c[2] - y0, y1 - c[2])
    return math.hypot(dx, dy) - c[3]


def wall_rect(inner, face, along, depth, width):
    ix, iy, _ = inner
    if face == "-X":
        return (-ix / 2 + G, along - width / 2, -ix / 2 + G + depth, along + width / 2)
    if face == "+X":
        return (ix / 2 - G - depth, along - width / 2, ix / 2 - G, along + width / 2)
    if face == "-Y":
        return (along - width / 2, -iy / 2 + G, along + width / 2, -iy / 2 + G + depth)
    return (along - width / 2, iy / 2 - G - depth, along + width / 2, iy / 2 - G)


# Sizes a builder may override (the page in tools/case/ and --parts). pd and lens are printed features.
SIZED = [k for k in PARTS if k not in ("pd", "lens")]


def merged_parts(parts=None):
    """PARTS with overrides, e.g. {"gps": {"box": [25, 25], "h": 8}, "spk": {"d": 18}}. Raises ValueError."""
    P = copy.deepcopy(PARTS)
    for k, v in (parts or {}).items():
        if k not in SIZED:
            raise ValueError(f"unknown part {k!r} (sizable: {', '.join(SIZED)})")
        for key, val in v.items():
            if key not in P[k] or key not in ("box", "d", "h", "ofs"):
                raise ValueError(f"{k}: no size {key!r} (has {', '.join(x for x in ('box', 'd', 'h', 'ofs') if x in P[k])})")
            if key in ("box", "ofs"):
                val = tuple(float(x) for x in val)
                if len(val) != 2:
                    raise ValueError(f"{k}.{key} needs two numbers")
            else:
                val = float(val)
            lo, hi = (-15.0, 15.0) if key == "ofs" else (1.0, 120.0)
            if not all(lo <= x <= hi for x in (val if isinstance(val, tuple) else (val,))):
                raise ValueError(f"{k}.{key} = {val}: out of range {lo:g}..{hi:g} mm")
            P[k][key] = val
    return P


def _scale(t, sx, sy):
    """Spread a tier's placements by sx, sy (positions only; part sizes don't scale)."""
    ws = lambda face: sy if face in ("-X", "+X") else sx
    for plane in ("floor", "shelf", "lid"):
        for f in t[plane]:
            if "at" in f:
                f["at"] = (f["at"][0] * sx, f["at"][1] * sy)
            if "along" in f:
                f["along"] *= ws(f["wall"])
    t["walls"] = [(w[0], w[1], w[2] * ws(w[1])) + tuple(w[3:]) for w in t["walls"]]
    t["slots"] = [(x * sx, y * sy, w, h) for (x, y, w, h) in t["slots"]]


def _shift_x(t, d):
    """Move every placement d mm in X (positions on the +-Y walls too)."""
    for plane in ("floor", "shelf", "lid"):
        for f in t[plane]:
            if "at" in f:
                f["at"] = (f["at"][0] + d, f["at"][1])
            if "along" in f and f["wall"] in ("-Y", "+Y"):
                f["along"] += d
    t["walls"] = [(w[0], w[1], w[2] + d if w[1] in ("-Y", "+Y") else w[2]) + tuple(w[3:]) for w in t["walls"]]
    t["slots"] = [(x + d, y, w, h) for (x, y, w, h) in t["slots"]]


def resolve(tier, speaker=20.0, speaker_depth=9.0, sma=False, parts=None, grow=(0.0, 0.0, 0.0), _iz_min=0.0):
    """Place every part; returns the layout used by build() and check().
    parts: size overrides (merged_parts). The battery bay (ledge; Mini: the deck) is raised to fit the
    floor parts, and the interior with it. grow = (dx, dy, dz) mm added to the interior with every
    placement spread to match (fit() picks it); (0, 0, 0) with nominal parts is the stock case."""
    P = merged_parts(parts)
    t = copy.deepcopy(TIERS[tier])
    big = speaker > 20.0
    assert speaker <= 50.0, "speakers over 50 mm don't fit"
    if big:
        assert "big" in t, "--speaker applies to Pro and Sweep (tiers with a speaker)"
        t.update(t.pop("big"))
        extra = max(0.0, speaker - 40.0)      # the big layouts are drawn for 40 mm; wider ones push the rest -X
        if extra:
            _shift_x(t, -extra / 2)
    ix, iy, iz = t["inner"]
    ledge = t["ledge"]
    floor_h = max(P[f["p"]]["h"] for f in t["floor"])
    if ledge:
        new = max(ledge, math.ceil((floor_h + 1.5 + 0.3) * 2) / 2)   # clear of the 1.5 mm ledge ring too
        iz += new - ledge
        ledge = new
    else:
        iz += floor_h - t["deck"]
        t["deck"] = floor_h
    shelf_top = (ledge + SHELF_T) if ledge else t["deck"]
    shelf_dz = shelf_top - ((TIERS[tier]["ledge"] + SHELF_T) if TIERS[tier]["ledge"] else TIERS[tier]["deck"])
    if big:
        ix += 20.0 + extra
        iz = max(iz, _iz_min)             # raised (second pass) until the speaker clears what is under it
    dx, dy, dz = grow
    if dx or dy:
        _scale(t, (ix + dx) / ix, (iy + dy) / iy)
    ix, iy, iz = ix + dx, iy + dy, iz + dz
    if big:
        for f in t["lid"]:
            if f["p"] == "spk":
                f["at"] = (ix / 2 - speaker / 2 - H_CLR - H_T - G, 0.0)
    inner = (ix, iy, iz)
    board_z = shelf_top + PAD_H                       # XIAO underside (pads or foam tape)
    comp_z = board_z + XIAO_PCB + USB_ABOVE_PCB       # USB-C centreline
    sw_z = comp_z if not ledge else shelf_top + 5.6   # switch centre (pocket wedge clears the shelf)

    items, openings = [], []
    z_of = {"floor": lambda h: (0.0, h), "shelf": lambda h: (shelf_top, shelf_top + h), "lid": lambda h: (iz - h, iz)}
    for plane in ("floor", "shelf", "lid"):
        for i, f in enumerate(t[plane]):
            spec = P[f["p"]]
            name = f.get("label") or (f["p"] + (f" {i}" if sum(g["p"] == f["p"] for g in t[plane]) > 1 else ""))
            h = speaker_depth if (f["p"] == "spk" and big) else spec["h"]
            it = dict(name=name, part=f["p"], plane=plane, hold=spec["hold"], h=h, kind="part", src=f)
            if "d" in spec:
                d = speaker if (f["p"] == "spk" and big) else spec["d"]
                it.update(shape=("circ", *f["at"], d / 2), at=f["at"], d=d)
            else:
                bx, by = spec["box"]
                if f.get("rot"):
                    bx, by = by, bx
                n = f.get("n", 1)
                if n > 1 and f.get("rot"):                   # a column of n along y
                    bx, by = spec["box"][0], n * spec["box"][1] + (n - 1) * 1.0
                    n_col = True
                else:
                    n_col = False
                if "wall" in f:
                    r = wall_rect(inner, f["wall"], f["along"], spec["box"][0], spec["box"][1])
                    it.update(wall=f["wall"], along=f["along"])
                else:
                    cx, cy = f["at"]
                    if f["p"] == "oled":
                        cx, cy = cx + spec["ofs"][0], cy + spec["ofs"][1]
                    w = bx if n_col else n * bx + (n - 1) * 1.0
                    r = (cx - w / 2, cy - by / 2, cx + w / 2, cy + by / 2)
                    it.update(at=f["at"], n=n, col=n_col)
                it["shape"] = ("rect", *r)
            it["z0"], it["z1"] = z_of[plane](h)
            items.append(it)
            if "wall" in f:
                if f["p"] in ("xiao", "fb"):
                    openings.append(dict(kind="usb", face=f["wall"], along=f["along"], z=comp_z, owner=name))
                elif f["p"] == "sd":
                    openings.append(dict(kind="sd", face=f["wall"], along=f["along"], z=shelf_top + 3.6, owner=name))
                elif f["p"] == "ad8318":
                    openings.append(dict(kind="sma", face=f["wall"], along=f["along"], z=spec["conn_z"], owner=name))

    obst = []
    def ob(name, shape, z0, z1, owner=None, feat=None):
        obst.append(dict(name=name, shape=shape, z0=z0, z1=z1, kind="obst", owner=owner, feat=feat))

    for sx in (-1, 1):
        for sy in (-1, 1):
            ob("boss", ("circ", sx * (ix / 2 - BOSS_IN), sy * (iy / 2 - BOSS_IN), BOSS_R), 0, iz)
    lip_len = ix - 4 * BOSS_R - 4
    for sy in (-1, 1):
        y0 = sy * (iy / 2 - CLR) - (1.2 if sy > 0 else 0)
        ob("lid lip", ("rect", -lip_len / 2, y0, lip_len / 2, y0 + 1.2), iz - 1.5, iz)
    if ledge:
        for r in ((-ix / 2, -iy / 2, ix / 2, -iy / 2 + LEDGE_W), (-ix / 2, iy / 2 - LEDGE_W, ix / 2, iy / 2),
                  (-ix / 2, -iy / 2, -ix / 2 + LEDGE_W, iy / 2), (ix / 2 - LEDGE_W, -iy / 2, ix / 2, iy / 2)):
            ob("ledge", ("rect", *r), ledge - 1.5, ledge)
        for (x, y, w, h) in t["slots"]:
            ob("wire slot", ("rect", x - w / 2, y - h / 2, x + w / 2, y + h / 2), ledge, shelf_top + 0.5)
    lens = next((it for it in items if it["part"] == "lens"), None)
    if lens:
        ob("lens tube", ("circ", *lens["at"], LENS_TUBE_R), 0, iz - LENS_COLLAR_T, owner=lens["name"])
    notches = []
    for w in t["walls"]:
        kind, face, along = w[:3]
        label = w[3] if len(w) > 3 else kind
        feat = f"{label} ({face} wall)"
        if kind == "switch":
            assert face in ("-Y", "+Y"), "switch pockets are only on the long walls"
            hw = SW_BODY[0] / 2 + H_T
            hz = SW_BODY[1] / 2
            ob("switch pocket", ("rect", *wall_rect(inner, face, along, SW_POCKET_D - G, 2 * hw)),
               sw_z - hz - H_T - SW_POCKET_D, sw_z + hz, feat=feat)
            ob("switch pins", ("rect", *wall_rect(inner, face, along, 7.0 - G, 2 * hw)), sw_z - hz - H_T, sw_z + hz,
               feat=feat)
            openings.append(dict(kind="switch", face=face, along=along, z=sw_z, label=label))
            if ledge:   # the pocket (and a fitted switch) sit above the shelf: notch it so it drops past them
                notches.append(wall_rect(inner, face, along, SW_NOTCH, 2 * hw + 2 * CLR))
        elif kind == "pswitch":      # switch cable's in-line switch: body on the shelf, button through the wall
            dep, length = P["pswitch"]["box"]
            hz = P["pswitch"]["h"] / 2
            z = (shelf_top + 0.5 + hz) if ledge else comp_z
            ob(f"{label} body", ("rect", *wall_rect(inner, face, along, dep, length)), z - hz, z + hz, feat=feat)
            openings.append(dict(kind="pswitch", face=face, along=along, z=z, label=label))
        elif kind == "button":       # 7 mm panel button: nut at the wall, body + terminals behind it
            z = shelf_top + w[4] if len(w) > 4 else comp_z + 1.5     # optional height above the shelf
            ob(f"{label} nut", ("rect", *wall_rect(inner, face, along, 3.3 - G, 10.0)), z - 5, z + 5, feat=feat)
            ob(f"{label} body", ("rect", *wall_rect(inner, face, along, 12.0 - G, 7.2)), z - 3.6, z + 3.6, feat=feat)
            openings.append(dict(kind="button", face=face, along=along, z=z, label=label))
    smas = [o for o in openings if o["kind"] == "sma"]
    if sma:
        face, along, z = (SMA_SPOT_BIG if big and tier in SMA_SPOT_BIG else SMA_SPOT)[tier]
        if big and tier in SMA_SPOT_BIG and face in ("-Y", "+Y"):
            along -= extra / 2             # follows the parts a speaker over 40 mm pushes -X
        along *= (iy / (iy - dy)) if face in ("-X", "+X") else (ix / (ix - dx))
        z += shelf_dz                      # follows the shelf parts, not the lid
        smas.append(dict(kind="sma", face=face, along=along, z=z, owner=None))
        openings.append(smas[-1])
    for o in smas:   # nut + washer, then the pigtail body
        if o["owner"]:
            continue
        ob("SMA nut", ("rect", *wall_rect(inner, o["face"], o["along"], 3.3 - G, 9.6)), o["z"] - 4.8, o["z"] + 4.8, feat="SMA")
        ob("SMA body", ("rect", *wall_rect(inner, o["face"], o["along"], 11.0 - G, 7.0)), o["z"] - 3.5, o["z"] + 3.5, feat="SMA")
    xiao_mini = None
    if not ledge:   # Mini: back stop for the board hangs from the lid
        xiao_mini = next(it for it in items if it["part"] == "xiao")
        _, x0, y0, x1, y1 = xiao_mini["shape"]
        ob("board stop", ("rect", x1 + H_CLR, y0 - H_CLR - H_T, x1 + H_CLR + 1.5, y1 + H_CLR + H_T),
           t["deck"] + 0.4, iz, owner=xiao_mini["name"])

    if big:   # speaker hangs speaker_depth below the lid: the case is as tall as what sits under it needs
        spk = next(it for it in items if it["part"] == "spk")
        under = [o["z1"] + (0.5 if o["kind"] == "part" else 0.0) for o in items + obst
                 if o["plane" if o["kind"] == "part" else "name"] not in ("lid", "boss", "lid lip", "lens tube")
                 and gap2d(spk["shape"], o["shape"]) < (GAP if o["kind"] == "part" else G)]
        need = math.ceil((max(under, default=0.0) + speaker_depth) * 2 - 1e-6) / 2 - dz
        if need > iz - dz + 1e-6:
            return resolve(tier, speaker, speaker_depth, sma, parts, grow, need)
    return dict(tier=tier, inner=inner, ledge=ledge, shelf_top=shelf_top, board_z=board_z, comp_z=comp_z,
                items=items, obst=obst, openings=openings, slots=t["slots"], walls=t["walls"], notches=notches,
                note=t["note"],
                deck=t.get("deck"), big=big, speaker=speaker, grow=tuple(grow))


def _problems(L):
    """[(message, shortfall mm)]; fit() minimises the summed shortfall."""
    ix, iy, iz = L["inner"]
    out = []
    allx = L["items"] + L["obst"]
    for it in L["items"]:
        s = it["shape"]
        if s[0] == "rect":
            x0, y0, x1, y1 = s[1:]
        else:
            x0, y0, x1, y1 = s[1] - s[3], s[2] - s[3], s[1] + s[3], s[2] + s[3]
        over = max(-ix / 2 + G - x0, x1 - ix / 2 + G, -iy / 2 + G - y0, y1 - iy / 2 + G)
        if over > 1e-6:
            out.append((f"{it['name']} ({it['plane']}) sticks out of the {ix:g} x {iy:g} interior", over))
        if it["plane"] != "lid" and it["z1"] > iz - 0.3:
            out.append((f"{it['name']} ({it['plane']}) is too tall for the {iz:g} mm interior", it["z1"] - iz + 0.3))
        if it["plane"] == "floor" and L["ledge"] and it["z1"] > L["ledge"] - 0.3:
            out.append((f"{it['name']} is {it['h']:g} mm tall: too tall for the {L['ledge']:g} mm battery bay",
                        it["z1"] - L["ledge"] + 0.3))
    for i, a in enumerate(L["items"]):
        for b in allx[i + 1:]:
            if b.get("owner") == a["name"] or a.get("owner") == b.get("name", "?"):
                continue
            part = b["kind"] == "part"
            zm = 0.5 if part and "floor" not in (a["plane"], b["plane"]) else 0.0
            if not (a["z0"] < b["z1"] + zm - 1e-6 and b["z0"] < a["z1"] + zm - 1e-6):
                continue
            g = gap2d(a["shape"], b["shape"])
            need = GAP if part else G
            if g < need - 1e-6:
                short = need - g
                if part and (a["plane"] == "lid") != (b["plane"] == "lid"):   # a taller case also separates them
                    lo, hi = (a, b) if b["plane"] == "lid" else (b, a)
                    short = min(short, lo["z1"] + zm - hi["z0"])
                out.append((f"{a['name']} ({a['plane']}) and {b['name']}"
                            f"{' (' + b['plane'] + ')' if part else ''}: gap {g:.1f} mm, need {need:g}", short))
    feats = [o for o in L["obst"] if o.get("feat")]
    for i, a in enumerate(feats):          # wall fittings against each other, the bosses and the lens tube
        others = [b for b in feats[i + 1:] if b["feat"] != a["feat"]]
        others += [b for b in L["obst"] if b["name"] in ("boss", "lens tube")]
        for b in others:
            if not (a["z0"] < b["z1"] - 1e-6 and b["z0"] < a["z1"] - 1e-6):
                continue
            g = gap2d(a["shape"], b["shape"])
            if g < G - 1e-6:
                out.append((f"{a['name']} and {b['name']}: gap {g:.1f} mm, need {G:g}", G - g))
    return out


def check(L):
    """List of layout problems (empty = OK)."""
    return [m for m, _ in _problems(L)]


def fit(tier, speaker=20.0, speaker_depth=9.0, sma=False, parts=None, step=1.0, limit=60.0):
    """Smallest growth (dx, dy, dz) that clears the layout check for these part sizes, found greedily in
    `step` mm increments (each step takes whichever axis removes the most shortfall, then the least volume).
    Returns (grow, problems left); problems are non-empty only if `limit` mm per axis wasn't enough."""
    g = [0.0, 0.0, 0.0]
    def score(gr):
        L = resolve(tier, speaker, speaker_depth, sma, parts, tuple(gr))
        ix, iy, iz = L["inner"]
        return sum(s for _, s in _problems(L)), ix * iy * iz
    cur = score(g)
    while cur[0] > 1e-6:
        best = None
        for ax in range(3):
            if g[ax] + step > limit + 1e-9:
                continue
            trial = list(g); trial[ax] += step
            sc = score(trial)
            if best is None or sc < best[0]:
                best = (sc, trial)
        if best is None:
            break
        cur, g = best
    return tuple(g), check(resolve(tier, speaker, speaker_depth, sma, parts, tuple(g)))


# ===================================================================== geometry (CadQuery)
def _cq():
    import cadquery as cq
    return cq


def rbox(x, y, z, r):
    cq = _cq()
    return cq.Workplane("XY").box(x, y, z, centered=(True, True, False)).edges("|Z").fillet(r)


def bx(x0, y0, x1, y1, z0, z1):
    cq = _cq()
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def cyl(x, y, r, z0, z1):
    cq = _cq()
    return cq.Workplane("XY").circle(r).extrude(z1 - z0).translate((x, y, z0))


def ring(x, y, r_in, r_out, z0, z1, gap_dir=None, gap_w=5.0):
    cq = _cq()
    s = cq.Workplane("XY").circle(r_out).circle(r_in).extrude(z1 - z0).translate((x, y, z0))
    if gap_dir is not None:      # opening for the wires, pointing towards gap_dir (radians)
        g = cq.Workplane("XY").box(r_out + 1, gap_w, z1 - z0 + 2, centered=(False, True, False))
        s = s.cut(g.rotate((0, 0, 0), (0, 0, 1), math.degrees(gap_dir)).translate((x, y, z0 - 1)))
    return s


def wall_cut(inner, face, along, z, w, h, r=1.0):
    cq = _cq()
    ix, iy, _ = inner
    if face in ("-X", "+X"):
        b = cq.Workplane("XY").box(WALL * 3, w, h).edges("|X").fillet(min(r, h / 2 - 0.01))
        return b.translate(((-1 if face == "-X" else 1) * (ix / 2 + WALL / 2), along, z))
    b = cq.Workplane("XY").box(w, WALL * 3, h).edges("|Y").fillet(min(r, h / 2 - 0.01))
    return b.translate((along, (-1 if face == "-Y" else 1) * (iy / 2 + WALL / 2), z))


def round_hole(inner, face, along, z, d):
    cq = _cq()
    ix, iy, _ = inner
    if face in ("-X", "+X"):
        ax = (1 if face == "+X" else -1) * (ix / 2 + WALL / 2)
        return cq.Workplane("YZ").circle(d / 2).extrude(WALL * 3).translate((ax - WALL * 1.5, along, z))
    ay = (1 if face == "+Y" else -1) * (iy / 2 + WALL / 2)
    return cq.Workplane("XZ").circle(d / 2).extrude(WALL * 3).translate((along, ay + WALL * 1.5, z))


def corners(r, z0, z1, leg=3.0):
    """Four L brackets around rect r (x0, y0, x1, y1), H_CLR outside it."""
    x0, y0, x1, y1 = r
    legx, legy = min(leg, (x1 - x0) / 2), min(leg, (y1 - y0) / 2)
    out = []
    for cx, sx in ((x0, -1), (x1, 1)):
        for cy, sy in ((y0, -1), (y1, 1)):
            ox, oy = cx + sx * H_CLR, cy + sy * H_CLR    # inner corner of the bracket
            out.append(_l_bracket(ox, oy, sx, sy, legx, legy, z0, z1))
    return out


def _l_bracket(ox, oy, sx, sy, legx, legy, z0, z1):
    xa, xb = sorted((ox, ox + sx * H_T)); ya, yb = sorted((oy - sy * legy, oy + sy * H_T))
    p1 = bx(xa, ya, xb, yb, z0, z1)                  # leg along y, outside the x edge
    xa, xb = sorted((ox - sx * legx, ox + sx * H_T)); ya, yb = sorted((oy, oy + sy * H_T))
    return p1.union(bx(xa, ya, xb, yb, z0, z1))      # leg along x, outside the y edge


def rim(r, z0, z1, gap_side, gap_w=6.0):
    x0, y0, x1, y1 = r
    a, b = H_CLR, H_CLR + H_T
    s = (bx(x0 - b, y0 - b, x1 + b, y0 - a, z0, z1).union(bx(x0 - b, y1 + a, x1 + b, y1 + b, z0, z1))
         .union(bx(x0 - b, y0 - b, x0 - a, y1 + b, z0, z1)).union(bx(x1 + a, y0 - b, x1 + b, y1 + b, z0, z1)))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    cut = {"-X": (x0 - b - 1, cy - gap_w / 2, x0, cy + gap_w / 2), "+X": (x1, cy - gap_w / 2, x1 + b + 1, cy + gap_w / 2),
           "-Y": (cx - gap_w / 2, y0 - b - 1, cx + gap_w / 2, y0), "+Y": (cx - gap_w / 2, y1, cx + gap_w / 2, y1 + b + 1)}[gap_side]
    return s.cut(bx(*cut, z0 - 1, z1 + 1))


def cradle(it, z0):
    """XIAO on a wall: 4 pads, a back stop opposite the USB end, short side tabs at the corners
    (kept short: the castellated pins start ~2.2 mm from each end)."""
    _, x0, y0, x1, y1 = it["shape"]
    face = it["wall"]
    top = z0 + PAD_H + XIAO_PCB + 1.0
    a, b, tab = H_CLR, H_CLR + H_T, 1.6
    pads = [bx(px, py, px + 3, py + 3, z0, z0 + PAD_H) for px in (x0, x1 - 3) for py in (y0, y1 - 3)]
    if face in ("-X", "+X"):
        back = x1 if face == "-X" else x0
        sgn = 1 if face == "-X" else -1
        stop = bx(min(back + sgn * a, back + sgn * (a + 1.5)), y0 - b, max(back + sgn * a, back + sgn * (a + 1.5)), y1 + b, z0, top)
        tabs = [bx(ex, yy0, ex + tab, yy1, z0, top) for ex in (x0, x1 - tab) for yy0, yy1 in ((y0 - b, y0 - a), (y1 + a, y1 + b))]
    else:
        back = y1 if face == "-Y" else y0
        sgn = 1 if face == "-Y" else -1
        stop = bx(x0 - b, min(back + sgn * a, back + sgn * (a + 1.5)), x1 + b, max(back + sgn * a, back + sgn * (a + 1.5)), z0, top)
        tabs = [bx(xx0, ey, xx1, ey + tab, z0, top) for ey in (y0, y1 - tab) for xx0, xx1 in ((x0 - b, x0 - a), (x1 + a, x1 + b))]
    return pads, [stop] + tabs


def holders(L, plane, z0, down=False):
    """(solids that are never trimmed, solids trimmed against other parts/bosses) for one plane."""
    keep, trim = [], []
    for it in L["items"]:
        if it["plane"] != plane:
            continue
        s, hold = it["shape"], it["hold"]
        def zz(h):
            return (z0 - h, z0) if down else (z0, z0 + h)
        if hold == "cradle":
            if plane == "shelf" and L["ledge"]:
                pads, rest = cradle(it, z0)
                keep += pads; trim += rest
        elif hold == "rim":
            cx = (s[1] + s[3]) / 2; cy = (s[2] + s[4]) / 2
            side = ("-X" if cx > 0 else "+X") if abs(cx) > abs(cy) else ("-Y" if cy > 0 else "+Y")
            trim.append(rim(s[1:], *zz(2.5), side))
        elif hold == "corners":
            h = {"oled": 3.0, "led": 2.5, "mic": 2.5, "amp": 2.5}.get(it["part"], 3.0 if plane == "floor" else 2.5)
            leg = 4.0 if it["part"] == "oled" else 3.0
            trim += corners(s[1:], *zz(h), leg)
        elif hold == "ring":
            x, y, r = s[1:]
            trim.append(ring(x, y, r + H_CLR, r + H_CLR + H_T, *zz(2.5 if it["part"] == "spk" else 3.0),
                             gap_dir=math.atan2(-y, -x)))
        elif hold == "tube":
            x, y, _ = s[1:]
            keep.append(ring(x, y, PD_HOLE / 2, PD_HOLE / 2 + 1.0, *zz(PD_TUBE)))
        elif hold == "collar":
            x, y, _ = s[1:]
            keep.append(cyl(x, y, LENS_COLLAR_R, *zz(LENS_COLLAR_T)))
    return keep, trim


def trim_keepout(L, plane, zlo, zhi):
    """Solids holders on this plane must not enter: other parts (+clearance), bosses, lens tube."""
    out = []
    for it in L["items"]:
        if it["plane"] != plane:
            continue
        s = it["shape"]
        if s[0] == "rect":
            out.append(bx(s[1] - H_CLR, s[2] - H_CLR, s[3] + H_CLR, s[4] + H_CLR, zlo, zhi))
        else:
            out.append(cyl(s[1], s[2], s[3] + H_CLR, zlo, zhi))
    for o in L["obst"]:
        if o["name"] in ("boss", "lens tube"):
            out.append(cyl(o["shape"][1], o["shape"][2], o["shape"][3] + CLR, zlo, zhi))
    return out


def apply(body, keep, trim, keepout, clip):
    t = None
    for s in trim:
        t = s if t is None else t.union(s)
    if t is not None:
        for k in keepout:
            t = t.cut(k)
        t = t.intersect(clip)
        body = body.union(t)
    for s in keep:
        body = body.union(s)
    return body


def build(tier, speaker=20.0, speaker_depth=9.0, sma=False, parts=None, grow=(0.0, 0.0, 0.0)):
    cq = _cq()
    L = resolve(tier, speaker, speaker_depth, sma, parts, grow)
    ix, iy, iz = inner = L["inner"]
    ox, oy = ix + 2 * WALL, iy + 2 * WALL
    ledge, shelf_top = L["ledge"], L["shelf_top"]
    bosses = [o["shape"][1:3] for o in L["obst"] if o["name"] == "boss"]
    lens = next((it for it in L["items"] if it["part"] == "lens"), None)

    # ---------------- base
    base = rbox(ox, oy, iz + FLOOR, CORNER_R).translate((0, 0, -FLOOR))
    base = base.cut(rbox(ix, iy, iz + 1, CORNER_R - WALL + 0.5))
    if ledge:
        ring_ = (cq.Workplane("XY").box(ix, iy, 1.5, centered=(True, True, False))
                 .cut(cq.Workplane("XY").box(ix - 2 * LEDGE_W, iy - 2 * LEDGE_W, 1.5, centered=(True, True, False)))
                 .translate((0, 0, ledge - 1.5)))
        base = base.union(ring_)
    for (x, y) in bosses:
        base = base.union(cyl(x, y, BOSS_R, 0, iz))
        base = base.cut(cyl(x, y, PILOT_D / 2, iz - 9, iz + 1))
    k, tr = holders(L, "floor", 0.0)
    base = apply(base, k, tr, trim_keepout(L, "floor", -1, 20), bx(-ix / 2, -iy / 2, ix / 2, iy / 2, -0.5, iz))
    for o in L["openings"]:
        f, a, z = o["face"], o["along"], o["z"]
        if o["kind"] == "usb":
            base = base.cut(wall_cut(inner, f, a, z, *USB, 2.5))
        elif o["kind"] == "sd":
            base = base.cut(wall_cut(inner, f, a, z, 14, 4.0, 1.0))
        elif o["kind"] == "sma":
            base = base.cut(round_hole(inner, f, a, z, SMA_HOLE))
        elif o["kind"] == "button":       # 7 mm round hole for a panel button
            base = base.cut(round_hole(inner, f, a, z, 7.0))
        elif o["kind"] == "pswitch":      # round hole for the switch cable's button
            base = base.cut(round_hole(inner, f, a, z, PSW_HOLE))
        elif o["kind"] == "switch":       # lever slot + pocket (two end bars, a bottom bar on a 45 deg wedge)
            sgn = 1 if f == "+Y" else -1
            yw = sgn * iy / 2                       # inner wall face
            yi = yw - sgn * SW_POCKET_D
            ya, yb = sorted((yw, yi))
            hb, hz = SW_BODY[0] / 2, SW_BODY[1] / 2
            zb = z - hz - H_T
            pocket = (bx(a - hb - H_T, ya, a - hb, yb, zb, z + hz).union(bx(a + hb, ya, a + hb + H_T, yb, zb, z + hz))
                      .union(bx(a - hb - H_T, ya, a + hb + H_T, yb, zb, z - hz)))
            wedge = (cq.Workplane("YZ").polyline([(yw, zb), (yi, zb), (yw, zb - SW_POCKET_D)]).close()
                     .extrude(2 * (hb + H_T)).translate((a - hb - H_T, 0, 0)))
            base = base.union(pocket).union(wedge)
            base = base.cut(wall_cut(inner, f, a, z, *SW_SLOT, 0.8))
    if lens:   # sight tube floor -> just under the lid collar, open through the floor
        lx, ly = lens["at"]
        base = base.union(cyl(lx, ly, LENS_TUBE_R, 0, iz - LENS_COLLAR_T - 0.3))
        base = base.cut(cyl(lx, ly, LENS_SIGHT_R, -FLOOR - 1, iz))

    # ---------------- shelf
    shelf = None
    if ledge:
        shelf = rbox(ix - 2 * CLR, iy - 2 * CLR, SHELF_T, 1.0)
        for (x, y) in bosses:
            shelf = shelf.cut(cyl(x, y, BOSS_R + CLR, -1, SHELF_T + 1))
        if lens:
            shelf = shelf.cut(cyl(*lens["at"], LENS_TUBE_R + CLR, -1, SHELF_T + 1))
        for (x, y, w, h) in L["slots"]:
            shelf = shelf.cut(bx(x - w / 2, y - h / 2, x + w / 2, y + h / 2, -1, SHELF_T + 1))
        k, tr = holders(L, "shelf", SHELF_T)
        shelf = apply(shelf, k, tr, trim_keepout(L, "shelf", 0, 20),
                      bx(-ix / 2 + CLR, -iy / 2 + CLR, ix / 2 - CLR, iy / 2 - CLR, -1, 30))
        for (x0, y0, x1, y1) in L["notches"]:     # cut from the wall side, through any holder there too
            ya, yb = (y0, iy) if y0 > 0 else (-iy, y1)
            shelf = shelf.cut(bx(x0, ya, x1, yb, -1, 30))

    # ---------------- lid (z = 0 is the underside; parts hang below)
    lid = rbox(ox, oy, LID_T, CORNER_R)
    for (x, y) in bosses:
        lid = lid.cut(cyl(x, y, SCREW_CLR / 2, -1, LID_T + 1))
        lid = lid.cut(cyl(x, y, 2.1, LID_T - 1.0, LID_T + 1))
    lip_len = ix - 4 * BOSS_R - 4
    for sy in (-1, 1):
        lid = lid.union(cq.Workplane("XY").box(lip_len, 1.2, 1.5, centered=(True, True, False))
                        .translate((0, sy * (iy / 2 - 0.6 - CLR), -1.5)))
    k, tr = holders(L, "lid", 0.0, down=True)
    if not ledge:   # Mini board stop: a U hanging from the lid behind the board
        xi = next(it for it in L["items"] if it["part"] == "xiao")
        _, x0, y0, x1, y1 = xi["shape"]
        zb = -(iz - (L["deck"] + 0.4))
        a, b = H_CLR, H_CLR + H_T
        k += [bx(x1 + a, y0 - b, x1 + a + 1.5, y1 + b, zb, 0), bx(x1 - 2.0, y0 - b, x1 + a, y0 - a, zb, 0),
              bx(x1 - 2.0, y1 + a, x1 + a, y1 + b, zb, 0)]
    lid = apply(lid, k, tr, trim_keepout(L, "lid", -20, 0.5),
                bx(-ix / 2 + CLR, -iy / 2 + CLR, ix / 2 - CLR, iy / 2 - CLR, -30, LID_T))

    def holes(cx, cy, d, rings):
        nonlocal lid
        pts = [(0, 0)] + [(r * math.cos(i * 2 * math.pi / n), r * math.sin(i * 2 * math.pi / n)) for r, n in rings for i in range(n)]
        for dx, dy in pts:
            lid = lid.cut(cyl(cx + dx, cy + dy, d / 2, -30, LID_T + 1))

    lid_feats = []
    for it in L["items"]:
        if it["plane"] != "lid":
            continue
        p = it["part"]
        if p == "oled":
            x, y = it["at"]
            lid = lid.cut(cq.Workplane("XY").box(23, 12.5, LID_T * 3).edges("|Z").fillet(1.0).translate((x, y, LID_T / 2)))
            lid_feats.append(dict(kind="oled", pos=(x, y)))
        elif p == "led":
            _, x0, y0, x1, y1 = it["shape"]
            n = it["n"]
            if it["col"]:
                w = (y1 - y0 - (n - 1) * 1.0) / n
                pos = [((x0 + x1) / 2, y1 - w / 2 - i * (w + 1.0)) for i in range(n)]
            else:
                w = (x1 - x0 - (n - 1) * 1.0) / n
                pos = [(x0 + w / 2 + i * (w + 1.0), (y0 + y1) / 2) for i in range(n)]
            for (x, y) in pos:
                lid = lid.cut(cyl(x, y, 1.6, -1, LID_T + 1))
            lid_feats.append(dict(kind="leds", pos=pos))
        elif p == "spk":
            d = it["d"]
            rings = [(3.0, 6), (6.0, 12)] + [(3.0 * k2, 6 * k2) for k2 in range(3, int(d / 3 / 3.0) + 1)]
            holes(*it["at"], 1.6, rings)
            lid_feats.append(dict(kind="grille", pos=it["at"], d=d))
        elif p == "buzzer":
            holes(*it["at"], 1.4, [(2.5, 6)])
        elif p == "pd":       # window for the photodiode dome; IR-pass filter optional
            lid = lid.cut(cyl(*it["at"], PD_HOLE / 2, -1, LID_T + 1))
            lid_feats.append(dict(kind="ir", pos=it["at"]))
        elif p == "mic":
            holes(*it["at"], 1.0, [(1.6, 4)])
        elif p == "lens":     # sight hole + six 3.2 mm LED holes through lid and collar
            x, y = it["at"]
            lid = lid.cut(cyl(x, y, LENS_SIGHT_R, -LENS_COLLAR_T - 1, LID_T + 1))
            for i in range(6):
                a_ = i * math.pi / 3
                lid = lid.cut(cyl(x + LENS_LED_R * math.cos(a_), y + LENS_LED_R * math.sin(a_), 1.6, -LENS_COLLAR_T - 1, LID_T + 1))
            lid_feats.append(dict(kind="lens", pos=(x, y)))
    return dict(base=base, shelf=shelf, lid=lid, outer=(ox, oy, iz + FLOOR + LID_T), inner=inner,
                ledge=ledge, shelf_top=shelf_top, lid_z=iz, layout=L, lid_feats=lid_feats)


def export(tier, outdir, speaker=20.0, speaker_depth=9.0, sma=False, parts=None, grow=(0.0, 0.0, 0.0)):
    cq = _cq()
    p = build(tier, speaker, speaker_depth, sma, parts, grow)
    sfx = (f"_spk{speaker:g}" if speaker > 20 else "") + ("_custom" if parts or any(grow) else "")
    outdir.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(p["base"].translate((0, 0, FLOOR)), str(outdir / f"{tier}_base{sfx}{'_sma' if sma else ''}.stl"))
    if p["shelf"] is not None:
        cq.exporters.export(p["shelf"], str(outdir / f"{tier}_shelf{sfx}.stl"))
    cq.exporters.export(p["lid"].rotate((0, 0, 0), (1, 0, 0), 180).translate((0, 0, LID_T)),
                        str(outdir / f"{tier}_lid{sfx}.stl"))      # print face-down
    print(f"{tier:7s}{sfx}{' +sma' if sma else ''} outer {p['outer'][0]:g} x {p['outer'][1]:g} x {p['outer'][2]:g} mm")
    return p


BIG_SPEAKERS = ((40.0, 9.0), (50.0, 20.0))   # (diameter, depth) checked by --check; 50 x 20 = ready-made STLs


def check_all():
    bad = 0
    for tier in TIERS:
        for spk, depth in (((20.0, 9.0),) + (BIG_SPEAKERS if tier in ("pro", "sweep") else ())):
            for sma in (False, True):
                probs = check(resolve(tier, spk, depth, sma))
                tag = f"{tier}{f' --speaker {spk:g} --speaker-depth {depth:g}' if spk > 20 else ''}{' --sma' if sma else ''}"
                print(f"{tag:28s} {'OK' if not probs else str(len(probs)) + ' problem(s)'}")
                for pr in probs:
                    print("    " + pr)
                bad += len(probs)
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", choices=list(TIERS), help="default: all")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "stl"))
    ap.add_argument("--speaker", type=float, default=20.0, help="speaker outer diameter, mm (20, or 21-50 for Pro/Sweep)")
    ap.add_argument("--speaker-depth", type=float, default=9.0, help="large speaker depth, mm")
    ap.add_argument("--sma", action="store_true", help="hole for an external scanner antenna (SMA bulkhead)")
    ap.add_argument("--check", action="store_true", help="check every tier's layout and exit")
    ap.add_argument("--force", action="store_true", help="write STLs even if the layout check fails")
    ap.add_argument("--parts", help='JSON file of measured sizes, e.g. {"parts": {"gps": {"box": [25, 25], "h": 8}}} '
                                    "(the case page's download); output files get a _custom suffix")
    ap.add_argument("--fit", action="store_true", help="grow the case until the layout check passes")
    a = ap.parse_args()
    if a.check:
        sys.exit(1 if check_all() else 0)
    parts = None
    if a.parts:
        import json
        j = json.loads(Path(a.parts).read_text(encoding="utf-8"))
        parts = j.get("parts", j)
        merged_parts(parts)       # validate before building anything
    tiers = [a.tier] if a.tier else [t for t in TIERS if a.speaker <= 20 or t in ("pro", "sweep")]
    for t in tiers:
        grow = (0.0, 0.0, 0.0)
        if a.fit:
            grow, _ = fit(t, a.speaker, a.speaker_depth, a.sma, parts)
            print(f"{t}: interior grown by {grow[0]:g} x {grow[1]:g} x {grow[2]:g} mm")
        probs = check(resolve(t, a.speaker, a.speaker_depth, a.sma, parts, grow))
        if probs:
            print(f"{t}: layout problems:\n  " + "\n  ".join(probs))
            if not a.force:
                sys.exit("Fix PARTS/TIERS (or pass --fit or --force). Run --check to see every tier.")
        export(t, Path(a.out), a.speaker, a.speaker_depth, a.sma, parts, grow)
