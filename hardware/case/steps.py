"""
Labelled 3D views of each build stage, for the assembly guides (docs/assembly/img/<tier>_step_*.png):
  bay   - the base with what sits on its floor (Mini: battery with the C5 on top)
  shelf - the shelf in the base with the boards and modules in their holders
  lid   - the lid turned over, with the parts that hang under it
  python hardware/case/steps.py [--tier pro]
Parts are drawn as simple blocks at their nominal sizes (PARTS in case.py). Needs cadquery, numpy, pillow.
"""
import argparse, math, sys
from pathlib import Path
import numpy as np
import cadquery as cq
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case as C
import render as R

OUT = Path(__file__).resolve().parents[2] / "docs" / "assembly" / "img"
CASE = (0.62, 0.68, 0.74)
COL = {"xiao": (0.10, 0.22, 0.42), "fb": (0.08, 0.08, 0.10), "gps": (0.80, 0.70, 0.45), "sd": (0.45, 0.25, 0.60), "ads1115": (0.15, 0.40, 0.75),
       "amp": (0.50, 0.20, 0.55), "cc1101": (0.10, 0.50, 0.25), "mt3608": (0.15, 0.35, 0.70), "fet": (0.35, 0.55, 0.30),
       "ad8318": (0.20, 0.20, 0.22), "bat500": (0.75, 0.78, 0.82), "bat1000": (0.75, 0.78, 0.82), "oled": (0.05, 0.06, 0.09),
       "led": (0.95, 0.95, 0.92), "mic": (0.15, 0.30, 0.20), "spk": (0.25, 0.25, 0.27), "buzzer": (0.10, 0.10, 0.10),
       "pd": (0.12, 0.05, 0.15), "lens": (0.80, 0.08, 0.08)}
NAMES = {"xiao": "XIAO", "fb": "FireBeetle C5", "bat500": "LiPo 500 mAh", "bat1000": "LiPo 1000 mAh", "sd": "microSD module", "gps": "GPS (patch up)",
         "ads1115": "ADS1115", "amp": "amplifier", "cc1101": "CC1101", "mt3608": "MT3608", "fet": "MOSFET board",
         "ad8318": "AD8318", "oled": "OLED", "led": "LEDs", "mic": "INMP441 mic", "spk": "speaker", "buzzer": "buzzer",
         "pd": "IR photodiode", "lens": "lens-finder LEDs"}


def block(x0, y0, x1, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def part_solids(it, z_base, sign, L):
    """Blocks for one part; sign=+1 builds up from z_base, -1 hangs down from it."""
    s, p = it["shape"], it["part"]
    out = []
    def zz(a, b):
        return (z_base + a, z_base + b) if sign > 0 else (z_base - b, z_base - a)
    if s[0] == "circ":
        x, y, r = s[1:]
        if p == "lens":
            for i in range(6):
                a = i * math.pi / 3
                out.append((cq.Workplane("XY").circle(1.5).extrude(5).translate((x + C.LENS_LED_R * math.cos(a), y + C.LENS_LED_R * math.sin(a), zz(0, 5)[0])), COL[p]))
        else:
            h = min(it["h"], 6.0)
            out.append((cq.Workplane("XY").circle(r).extrude(h).translate((x, y, zz(0, h)[0])), COL[p]))
        return out
    x0, y0, x1, y1 = s[1:]
    if p in ("xiao", "fb"):
        b = C.PAD_H
        out.append((block(x0, y0, x1, y1, *zz(b, b + 1.2)), COL[p]))
        face = it.get("wall")
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if face in ("-X", "+X"):            # USB-C at the wall end, shield can in the middle
            ux = x0 if face == "-X" else x1 - 7.5
            out.append((block(ux - (1 if face == "-X" else -1), cy - 4.5, ux + 7.5 - (1 if face == "-X" else -1), cy + 4.5, *zz(b + 1.2, b + 4.4)), (0.78, 0.80, 0.82)))
        elif face in ("-Y", "+Y"):
            uy = y0 if face == "-Y" else y1 - 7.5
            out.append((block(cx - 4.5, uy - (1 if face == "-Y" else -1), cx + 4.5, uy + 7.5 - (1 if face == "-Y" else -1), *zz(b + 1.2, b + 4.4)), (0.78, 0.80, 0.82)))
        out.append((block(cx - 6, cy - 5, cx + 6, cy + 5, *zz(b + 1.2, b + 3.2)), (0.70, 0.72, 0.74)))
        return out
    h = it["h"]
    if p == "led" and it.get("n", 1) > 1:   # separate breakouts, each with its LED
        n = it["n"]
        col_ = it.get("col")
        L_ = (y1 - y0 if col_ else x1 - x0)
        w = (L_ - (n - 1) * 1.0) / n
        for k in range(n):
            a = k * (w + 1.0)
            r = (x0, y0 + a, x1, y0 + a + w) if col_ else (x0 + a, y0, x0 + a + w, y1)
            out.append((block(*r, *zz(0, 1.6)), (0.95, 0.95, 0.92)))
            cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            out.append((block(cx - 2.5, cy - 2.5, cx + 2.5, cy + 2.5, *zz(1.6, 3.0)), (0.98, 0.98, 1.0)))
        return out
    if p in ("bat500", "bat1000", "ad8318", "oled", "led", "mic"):
        h = min(h, 5.0) if p.startswith("bat") or p == "ad8318" else min(h, 3.0)
    out.append((block(x0, y0, x1, y1, *zz(0, min(h, 4.0) if p not in ("gps",) else 4.5)), COL[p]))
    if p == "gps":                          # ceramic patch on top
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        out.append((block(cx - 7.5, cy - 7.5, cx + 7.5, cy + 7.5, *zz(4.5, 6.5)), (0.90, 0.86, 0.72)))
    if p == "led" and it.get("n", 1) > 1:   # show the separate breakouts
        pass
    return out


def label_positions(items, W):
    """Put labels in left/right columns, at least 24 px apart, keeping screen order."""
    for i in items:
        i["side"] = "L" if i["sx"] < W / 2 else "R"
    for i in items:   # a leader that would run across another part's marker goes to the other side instead
        if any(j is not i and j["side"] == i["side"] and abs(j["sy"] - i["sy"]) < 14 and
               ((i["side"] == "L" and j["sx"] < i["sx"]) or (i["side"] == "R" and j["sx"] > i["sx"])) for j in items):
            i["side"] = "R" if i["side"] == "L" else "L"
    res = []
    for side in ("L", "R"):
        grp = sorted([i for i in items if i["side"] == side], key=lambda i: i["sy"])
        y = -1e9
        for i in grp:
            y = max(i["sy"], y + 26)
            res.append((i, side, y))
    return res


def scene(tier, stage, speaker=20.0, depth=9.0):
    p = C.build(tier, speaker, depth)
    L = p["layout"]
    ix, iy, iz = L["inner"]
    P, labelled = [], []
    if stage in ("bay", "shelf"):
        P.append((R.tris(p["base"]), CASE, 0.15))
    if stage == "bay":
        for it in L["items"]:
            if it["plane"] == "floor" or (not L["ledge"] and it["plane"] == "shelf"):
                z0 = 0.0 if it["plane"] == "floor" else L["deck"] + 0.0
                for sol, col in part_solids(it, z0, +1, L):
                    P.append((R.tris(sol), col, 0.3))
                labelled.append((it, z0 + 6))
        tgt_z = 4
    elif stage == "shelf":
        P.append((R.tris(p["shelf"].translate((0, 0, L["ledge"]))), (0.82, 0.86, 0.90), 0.15))
        for it in L["items"]:
            if it["plane"] == "shelf":
                for sol, col in part_solids(it, L["shelf_top"], +1, L):
                    P.append((R.tris(sol), col, 0.3))
                labelled.append((it, L["shelf_top"] + 6))
        tgt_z = L["shelf_top"]
    else:   # lid turned over: underside up. Mirror y so it reads as the part in your hand.
        lid = p["lid"]
        sols = [(lid, CASE)]
        for it in L["items"]:
            if it["plane"] == "lid":
                sols += part_solids(it, 0.0, -1, L)
                labelled.append((it, None))
        for sol, col in sols:
            P.append((R.tris(sol.rotate((0, 0, 0), (1, 0, 0), 180)), col, 0.25 if col == CASE else 0.3))
        tgt_z = 0
    span = max(ix, iy)
    eye = (-0.55 * span, -1.25 * span, 1.65 * span)
    ss, W, H = 2, 1100, 760
    img, proj = R.render(P, eye=eye, tgt=(0, 0, tgt_z), W=W * ss, H=H * ss, fov=34)
    im = Image.fromarray((img * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    f = R.font(19, "-Bold")
    pts = []
    for it, z in labelled:
        s = it["shape"]
        cx, cy = ((s[1] + s[3]) / 2, (s[2] + s[4]) / 2) if s[0] == "rect" else (s[1], s[2])
        if z is None:          # lid: flipped about X
            pt = np.array([[cx, -cy, min(it["h"], 5.0) + 0.5]])
        else:
            pt = np.array([[cx, cy, z]])
        sx, sy, _ = proj(pt)[0] / np.array([ss, ss, 1])
        name = it["src"].get("label") or NAMES.get(it["part"], it["part"])
        if it["part"] == "led" and it.get("n", 1) == 1:
            name = "LED"
        pts.append(dict(sx=sx, sy=sy, name=name))
    for i, side, y in label_positions(pts, W):
        tw = d.textlength(i["name"], font=f)
        lx = 24 if side == "L" else W - 24 - tw
        ax = lx + tw + 8 if side == "L" else lx - 8
        d.line([(ax, y), (i["sx"], i["sy"])], fill=(30, 40, 50), width=2)
        d.ellipse([i["sx"] - 4, i["sy"] - 4, i["sx"] + 4, i["sy"] + 4], fill=(200, 50, 40))
        d.rectangle([lx - 6, y - 14, lx + tw + 6, y + 12], fill=(255, 255, 255), outline=(30, 40, 50))
        d.text((lx, y - 12), i["name"], font=f, fill=(20, 25, 30))
    caption = {"bay": "Battery bay (base)" if L["ledge"] else "Base: battery on the floor, C5 on top",
               "shelf": "Shelf, set in the base", "lid": "Lid turned over (underside up)"}[stage]
    d.text((24, 18), caption, font=R.font(24, "-Bold"), fill=(20, 25, 30))
    d.text((24, 50), "-X is to the left, -Y towards you" if stage != "lid" else "turned over towards you: what was +Y is now nearest you",
           font=R.font(16), fill=(90, 100, 110))
    path = OUT / f"{tier}_step_{stage}{f'_spk{speaker:g}' if speaker > 20 else ''}.png"
    OUT.mkdir(parents=True, exist_ok=True)
    im.save(path, optimize=True)
    print(path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", choices=list(C.TIERS))
    a = ap.parse_args()
    GUIDE_SPEAKER = {"pro": (50.0, 20.0), "sweep": (50.0, 20.0)}   # the guides build the XLY 50 x 20 mm speaker case (*_spk50)
    for t in [a.tier] if a.tier else list(C.TIERS):
        spk, depth = GUIDE_SPEAKER.get(t, (20.0, 9.0))
        for st in (["bay", "lid"] if t == "mini" else ["bay", "shelf", "lid"]):
            scene(t, st, spk, depth)
