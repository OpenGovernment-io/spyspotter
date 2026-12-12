"""
Spy Spotter Dongle phone mount (CadQuery): a cradle for the cased Dongle on a flat plate that sticks to the back
of a phone or of its case. One printed part, no screws, fits any phone: nothing wraps around the phone.

  python hardware/case/dongle_mount.py            # -> hardware/case/stl/dongle_mount.stl + render/dongle_mount.png
  python hardware/case/dongle_mount.py --check    # sizes and checks only, no CadQuery needed
  python hardware/case/dongle_mount.py --gap 0.35 # looser around the case (default 0.25 mm a side)
  python hardware/case/dongle_mount.py --lip 0.5  # clips hook less far over the case (default 0.6 mm): easier in and out
  python hardware/case/dongle_mount.py --no-render

It holds the Dongle's case (dongle.py: 60 x 22.2 x 14.5 mm outside, the same for the screw, --snap and --slide
lids), lid facing out, so the light still shows through a clear lid:
  sides + above  one spring clip on each long side, CLIP_L long, with a lip over the case's top edge. Press the
                 case straight down: the lips' slopes spread the clips and they close over it. To take it out,
                 push one clip outward with a thumb and tip the case up. The clips bend about 0.7 % (PLA is fine;
                 the snap-fit lid's arms that broke in PLA bend 3.9 %).
  ends           a low rim around each corner. Both ends are open in the middle: the USB-C plug at one end, the
                 SMA connector and antenna at the other. The antenna's elbow can point away from the phone or
                 lie along its back.
  below          the plate. Stick it on with double-sided foam tape (3M VHB or similar) or hook-and-loop, to a
                 phone CASE rather than the bare phone if you can: tape on glass is hard to get off, and a plate
                 over a wireless-charging coil blocks charging. Put it low on the back, USB end towards the
                 phone's socket, with a short USB-C data cable or a U-shaped plug-to-plug adapter.

Print as modelled (plate down), no supports, PLA or PETG, never metal- or carbon-filled. The lips' undersides are
a 0.85 mm flat overhang: fine without support. NOT printed yet: GAP and LIP are first guesses.
Coordinates: origin at the case's centre, z = 0 on top of the plate (the case's underside), mm; USB end is -X.
"""
import argparse, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case as C    # noqa: E402
import dongle as D  # noqa: E402

GAP = 0.25                   # room around the printed case, each side and each end
PLATE_T = 1.6
PLATE_MARGIN = (1.0, 3.0)    # plate beyond the cradle, each end / each side (tape area)
PLATE_R = 4.0
CLIP_L, CLIP_T = 24.0, 1.6   # spring clips: length along the case, thickness
LIP = 0.6                    # how far a lip reaches over the case's top edge
LIP_UP, LIP_FLAT = 0.2, 0.4  # lip's underside above the case; upright face of the lip before its lead-in slope
RIM_H, RIM_T, WRAP = 5.0, 1.6, 8.0     # corner rims: height, thickness, length along each side
END_OPEN = 14.0              # open width in the middle of each end (USB plug overmold 12; SMA nut 9.6 across)
STRAIN_MAX = 0.01            # clip bend going in: PLA cracks near 2 %, less across its layers
OUT = Path(__file__).resolve().parent / "stl"
PLAN = Path(__file__).resolve().parent / "render"


def layout(gap=GAP, lip=LIP):
    """Every size, pure Python."""
    L = D.layout()
    ox, oy, oz = L["outer"]
    cx, cy = ox + 2 * (gap + RIM_T), oy + 2 * (gap + CLIP_T)        # the cradle's outside
    px = math.ceil(cx + 2 * PLATE_MARGIN[0])
    py = math.ceil(cy + 2 * PLATE_MARGIN[1])
    catch = oz + LIP_UP                                             # lip's underside
    top = catch + LIP_FLAT + gap + lip                              # 45-degree lead-in from the lip's tip to the wall
    return dict(case=(ox, oy, oz), gap=gap, lip=lip, plate=(px, py, PLATE_T), cradle=(cx, cy), catch=catch, top=top,
                size=(px, py, PLATE_T + top), strain=1.5 * CLIP_T * lip / catch ** 2,
                usb_z=C.FLOOR + L["usb_z"], sma_z=C.FLOOR + L["sma_z"],
                rim_flat=(oy / 2 - C.CORNER_R) - END_OPEN / 2)      # flat end face each rim stops the case with


def check(M):
    """List of problems (empty = OK)."""
    out = []
    ox, oy, oz = M["case"]
    if not 0.1 <= M["gap"] <= 0.5:
        out.append("--gap must be 0.1 to 0.5 mm: less and the case won't go in, more and it rattles")
    if not 0.3 <= M["lip"] <= 0.9:
        out.append("--lip must be 0.3 to 0.9 mm: less won't hold, more and the clips have to bend too far")
    if M["strain"] > STRAIN_MAX:
        out.append(f"clips bend {M['strain']:.1%} going in: too much for PLA (keep it under {STRAIN_MAX:.0%})")
    if CLIP_L / 2 + 1.0 > ox / 2 - WRAP:
        out.append("the clips run into the corner rims: they must stand free to bend")
    if M["rim_flat"] < 0.8:
        out.append("the end openings leave no flat rim to stop the case lengthwise")
    if M["usb_z"] - C.USB[1] / 2 < 0.5:
        out.append("the USB plug's overmold would sit on the plate")
    if M["sma_z"] - D.SMA_NUT[1] / 2 - 0.6 < 0.5:
        out.append("the SMA nut would sit on the plate")
    if END_OPEN < max(C.USB[0], D.SMA_NUT[1] + 1.5) + 1.0:
        out.append("the end openings are too narrow for the USB plug or the antenna")
    if M["plate"][1] - M["cradle"][1] < 4.0:
        out.append("the plate is hardly wider than the cradle: little tape area")
    return out


def build(gap=GAP, lip=LIP):
    M = layout(gap, lip)
    ox, oy, oz = M["case"]
    px, py, _ = M["plate"]
    part = C.rbox(px, py, PLATE_T, PLATE_R).translate((0, 0, -PLATE_T))
    # corner rims: a ring around the case's outline, kept only near the four corners
    ring = C.rbox(ox + 2 * (gap + RIM_T), oy + 2 * (gap + RIM_T), RIM_H + 0.1, C.CORNER_R + gap + RIM_T)
    ring = ring.cut(C.rbox(ox + 2 * gap, oy + 2 * gap, RIM_H + 1, C.CORNER_R + gap)).translate((0, 0, -0.1))
    ring = ring.cut(C.bx(-(ox / 2 - WRAP), -py, ox / 2 - WRAP, py, -1, RIM_H + 1))
    ring = ring.cut(C.bx(-px, -END_OPEN / 2, px, END_OPEN / 2, -1, RIM_H + 1))
    part = part.union(ring)
    zc, zt = M["catch"], M["top"]
    for s in (-1, 1):                                    # clips: wall, flat catch, lead-in slope on top
        yi, yo, tip = s * (oy / 2 + gap), s * (oy / 2 + gap + CLIP_T), s * (oy / 2 - lip)
        prof = [(yi, -0.1), (yo, -0.1), (yo, zt), (yi, zt), (tip, zc + LIP_FLAT), (tip, zc), (yi, zc)]
        part = part.union(D._yz(prof, -CLIP_L / 2, CLIP_L / 2))
    return dict(mount=part, layout=M)


def export(outdir, gap=GAP, lip=LIP):
    import cadquery as cq
    p = build(gap, lip)
    outdir.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(p["mount"].translate((0, 0, PLATE_T)), str(outdir / "dongle_mount.stl"))   # plate on the bed
    return p


def render(p, path):
    """Two views with dongle_render's rasterizer: the mount alone, and on a phone's back with the Dongle in it."""
    import numpy as np
    import cadquery as cq
    from PIL import Image, ImageDraw
    import render as R
    import dongle_render as DR
    M = p["layout"]
    mount = p["mount"].translate((0, 0, -C.FLOOR))       # dongle_render's scene has z = 0 at the case's inside floor
    col = (0.93, 0.55, 0.15)
    zp = -C.FLOOR - PLATE_T                              # the phone's back
    phone = cq.Workplane("XY").box(150, 72, 8, centered=False).translate((-42, -36, zp - 8)).edges("|Z").fillet(8.0)
    views = [("The mount", [(R.tris(mount), col, 0.25)], (-80, -120, 105), (0, 0, 6)),
             ("On a phone's back, Dongle clipped in",
              DR.scene()[0] + [(R.tris(mount), col, 0.25), (DR.fine(R.tris(phone)), DR.PHONE_COL, 0.5)],
              (-150, -175, 150), (20, 0, 4))]
    ss, W, H = 3, 620, 460
    out = Image.new("RGB", (W * 2, H + 130), "white")
    d = ImageDraw.Draw(out)
    d.text((30, 20), "Spy Spotter Dongle: phone mount", font=R.font(30, "-Bold"), fill=(15, 15, 15))
    d.text((W * 2 - 30, 30), "sticks on with tape  ·  render, not a photo", font=R.font(20), fill=(90, 90, 90), anchor="ra")
    for i, (name, P, eye, tgt) in enumerate(views):
        img, _ = R.render(P, eye=eye, tgt=tgt, W=W * ss, H=H * ss, fov=30)
        out.paste(Image.fromarray((img * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS), (i * W, 60))
        d.text((i * W + 40, H + 60), name, font=R.font(24, "-Bold"), fill=(20, 20, 20))
    s = M["size"]
    d.text((40, H + 94), f"{s[0]:g} x {s[1]:g} x {s[2]:.1f} mm", font=R.font(19), fill=(70, 70, 70))
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)
    print(path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--gap", type=float, default=GAP, help="room around the case, mm a side (default 0.25)")
    ap.add_argument("--lip", type=float, default=LIP, help="how far the clips hook over the case, mm (default 0.6)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--check", action="store_true", help="check the sizes and exit")
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()
    M = layout(a.gap, a.lip)
    probs = check(M)
    s = M["size"]
    print(f"dongle mount  {s[0]:g} x {s[1]:g} x {s[2]:.2f} mm, clips bend {M['strain']:.2%}  "
          f"{'OK' if not probs else str(len(probs)) + ' problem(s)'}")
    for pr in probs:
        print("    " + pr)
    if a.check or probs:
        sys.exit(1 if probs else 0)
    p = export(Path(a.out), a.gap, a.lip)
    if Path(a.out) == OUT and not a.no_render:
        render(p, PLAN / "dongle_mount.png")
