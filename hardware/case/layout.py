"""
Plan-view layout diagrams (where each part goes), drawn from the same layout case.py prints.
  python hardware/case/layout.py                 -> hardware/case/render/<tier>_layout.png
  python hardware/case/layout.py --speaker 50 --speaker-depth 20 -> <tier>_layout_spk50.png (Pro, Sweep)
All three panels are seen from above (the lid panel as if looking down through the lid).
Needs pillow. No CadQuery needed.
"""
import argparse, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case as C

OUT = Path(__file__).resolve().parent / "render"
S, PAD = 9, 75          # px per mm, margin
PART, OBST, WALLC = (40, 90, 170), (200, 60, 50), (30, 30, 30)
FILL = {"floor": (225, 235, 250), "shelf": (225, 245, 230), "lid": (250, 240, 220)}
TITLE = {"floor": "Battery bay (floor)", "shelf": "Shelf", "lid": "Under the lid (seen from above)"}
NAMES = {"xiao": "XIAO", "fb": "FireBeetle", "bat500": "LiPo 500 mAh", "bat1000": "LiPo 1000 mAh", "sd": "microSD", "gps": "GPS",
         "ads1115": "ADS1115", "amp": "amp", "cc1101": "CC1101", "mt3608": "MT3608", "fet": "MOSFET",
         "ad8318": "AD8318", "oled": "OLED", "led": "LEDs", "mic": "mic", "spk": "speaker", "buzzer": "buzzer",
         "pd": "IR", "lens": "lens finder"}


def font(size, bold=False):
    for p in (f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf",
              f"C:/Windows/Fonts/arial{'bd' if bold else ''}.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.load_default()


def draw(tier, speaker=20.0, depth=9.0, out=None):
    L = C.resolve(tier, speaker, depth)
    ix, iy, iz = L["inner"]
    planes = ["floor", "shelf", "lid"] if L["ledge"] else ["floor", "lid"]
    pw, ph = int(ix * S) + 2 * PAD, int(iy * S) + 2 * PAD
    img = Image.new("RGB", (pw * len(planes), ph + 70), "white")
    d = ImageDraw.Draw(img)
    f, fb, fs = font(15), font(18, True), font(12)
    titles = dict(TITLE, floor="Floor: battery, C5 on top of it") if not L["ledge"] else TITLE
    for k, plane in enumerate(planes):
        ox = k * pw
        P = lambda x, y: (ox + PAD + (x + ix / 2) * S, 50 + PAD + (iy / 2 - y) * S)
        d.text((ox + PAD, 12), titles[plane], font=fb, fill=WALLC)
        d.rectangle([P(-ix / 2, iy / 2), P(ix / 2, -iy / 2)], outline=WALLC, width=3)
        shows = [it for it in L["items"] if it["plane"] == plane or (not L["ledge"] and plane == "floor" and it["plane"] == "shelf")]
        for o in L["obst"]:
            if o["name"] == "boss" or (o["name"] == "lens tube" and plane != "lid"):
                _, x, y, r = o["shape"]
                d.ellipse([P(x - r, y + r), P(x + r, y - r)], outline=OBST, width=2)
            if o["name"].endswith("switch body") and plane == ("shelf" if L["ledge"] else "floor"):
                _, x0, y0, x1, y1 = o["shape"]
                d.rectangle([P(x0, y1), P(x1, y0)], outline=OBST, width=2)
                d.text(P((x0 + x1) / 2, (y0 + y1) / 2), "switch", font=fs, fill=OBST, anchor="mm")
            if o["name"] == "wire slot" and plane == "shelf":
                _, x0, y0, x1, y1 = o["shape"]
                d.rectangle([P(x0, y1), P(x1, y0)], outline=OBST, width=2)
        if plane == "shelf":      # notches in the shelf edge at the switch (it drops past the pocket)
            for (x0, y0, x1, y1) in L["notches"]:
                y0, y1 = (y0, iy / 2) if y0 > 0 else (-iy / 2, y1)
                d.rectangle([P(x0, y1), P(x1, y0)], fill="white", outline=OBST, width=2)
        for it in shows:
            s = it["shape"]
            if s[0] == "rect":
                d.rectangle([P(s[1], s[4]), P(s[3], s[2])], fill=FILL[plane], outline=PART, width=2)
                c = ((s[1] + s[3]) / 2, (s[2] + s[4]) / 2)
            else:
                d.ellipse([P(s[1] - s[3], s[2] + s[3]), P(s[1] + s[3], s[2] - s[3])], fill=FILL[plane], outline=PART, width=2)
                c = (s[1], s[2])
            label = it["src"].get("label") or NAMES.get(it["part"], it["part"])
            if it["part"] == "led" and it.get("n", 1) == 1:
                label = "LED"
            if not L["ledge"] and it["plane"] == "floor":     # Mini: label the battery beside the board
                xi = next(j for j in L["items"] if j["part"] == "xiao")["shape"]
                c = ((xi[3] + s[3]) / 2, c[1])
            x, y = P(*c)
            d.text((x, y), label, font=f, fill=PART, anchor="mm")
        # wall openings (shown on the panel whose parts use them)
        for o in L["openings"]:
            on = {"usb": "shelf", "sd": "shelf", "switch": "shelf", "pswitch": "shelf", "button": "shelf",
                  "sma": "floor" if o.get("owner") else "shelf"}[o["kind"]]
            if not L["ledge"]:
                on = "floor"
            if on != plane:
                continue
            face, a = o["face"], o["along"]
            name = {"usb": "USB-C", "sd": "SD slot", "switch": "switch", "pswitch": "on/off", "button": "button",
                    "sma": "SMA" if o.get("owner") else "SMA (--sma)"}[o["kind"]]
            if o["kind"] == "button":
                name = o.get("label", name)
            w = {"usb": 12, "sd": 14, "switch": 11, "pswitch": C.PSW_HOLE, "button": 7, "sma": 6.5}[o["kind"]] / 2
            if face in ("-Y", "+Y"):
                y = -iy / 2 if face == "-Y" else iy / 2
                d.line([P(a - w, y), P(a + w, y)], fill=OBST, width=7)
                tx, ty = P(a, y)
                d.text((tx, ty + (14 if face == "-Y" else -14)), name, font=fs, fill=OBST, anchor="mm")
            else:
                x = -ix / 2 if face == "-X" else ix / 2
                d.line([P(x, a - w), P(x, a + w)], fill=OBST, width=7)
                tx, ty = P(x, a)
                d.text((tx + (-6 if face == "-X" else 6), ty), name, font=fs, fill=OBST,
                       anchor="rm" if face == "-X" else "lm")
        d.text((ox + PAD, ph + 40), f"{ix:g} x {iy:g} mm inside   red circles: screw bosses"
               + ("   small red boxes: wire holes" if plane == "shelf" and L["slots"] else "")
               + (", notch at the switch" if plane == "shelf" and L["notches"] else "")
               + ("" if plane == "lid" or not any(o['name'] == 'lens tube' for o in L['obst']) else ", lens tube"),
               font=fs, fill=(90, 90, 90))
    path = Path(out or OUT) / f"{tier}_layout{f'_spk{speaker:g}' if speaker > 20 else ''}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    print(path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", choices=list(C.TIERS))
    ap.add_argument("--speaker", type=float, default=20.0)
    ap.add_argument("--speaker-depth", type=float, default=9.0)
    a = ap.parse_args()
    for t in [a.tier] if a.tier else [t for t in C.TIERS if a.speaker <= 20 or t in ("pro", "sweep")]:
        draw(t, a.speaker, a.speaker_depth)
