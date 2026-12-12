"""
Render the four prototype tiers side by side (assembled), with a small z-buffer rasterizer.
  python hardware/case/render.py                     -> hardware/case/render/spy_spotter_tiers.png
  python hardware/case/render.py --speaker 50 --speaker-depth 20 --sma -> ..._tiers_spk50_sma.png (speaker only on Pro/Sweep)
Needs cadquery, numpy, pillow. Screen text is illustrative.
"""
import sys
from pathlib import Path
import numpy as np
import cadquery as cq
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case as C

OUT = Path(__file__).resolve().parent / "render" / "spy_spotter_tiers.png"
CASE_COL = (0.30, 0.40, 0.52)
LED_COLS = [(1, 0.18, 0.15), (1, 0.7, 0.1), (0.2, 0.55, 1)]
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf"


WIN_FONTS = {"": "arial.ttf", "-Bold": "arialbd.ttf", "Mono-Bold": "consolab.ttf"}   # Windows fallback


def font(size, style=""):
    for path in (FONT.format(style), "C:/Windows/Fonts/" + WIN_FONTS.get(style, "arial.ttf")):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def tris(wp, tol=0.05):
    v, f = wp.val().tessellate(tol, 0.2)
    V = np.array([(p.x, p.y, p.z) for p in v])
    return V[np.array(f)]


def scene(tier, speaker=20.0, depth=9.0, sma=False):
    spk = speaker if tier in ("pro", "sweep") else 20.0
    p = C.build(tier, spk, depth, sma)
    lz = p["lid_z"]
    P = [(tris(p["base"]), CASE_COL, 0.25), (tris(p["lid"].translate((0, 0, lz))), CASE_COL, 0.25)]
    screen = None
    if sma:   # SMA bulkhead + swivel antenna folded up (as drawn in the original --sma render)
        face, along, az = C.SMA_SPOT[tier]
        sgn = 1 if face == "+X" else -1
        ax = sgn * (p["inner"][0] / 2 + C.WALL)
        gold, black = (0.85, 0.75, 0.35), (0.12, 0.12, 0.13)
        P.append((tris(cq.Workplane("YZ").circle(3.2).extrude(9).translate((ax if sgn > 0 else ax - 9, along, az))), gold, 0.8))
        P.append((tris(cq.Workplane("YZ").polygon(6, 9.2).extrude(2.5).translate((ax if sgn > 0 else ax - 2.5, along, az))), gold, 0.8))
        P.append((tris(cq.Workplane("XY").circle(4.2).extrude(48).translate((ax + sgn * 13, along, az - 4))), black, 0.3))
        P.append((tris(cq.Workplane("YZ").circle(4.2).extrude(9).translate((ax + (8 if sgn > 0 else -17), along, az))), black, 0.3))
    for f in p["lid_feats"]:
        if f["kind"] == "oled":
            x, y = f["pos"]
            P.append((tris(cq.Workplane("XY").box(22.7, 12.2, 0.5).translate((x, y, lz + 0.9))), (0.03, 0.04, 0.07), 0.6))
            screen = (x, y)
        if f["kind"] == "leds":
            for (x, y), c in zip(f["pos"], LED_COLS if len(f["pos"]) > 1 else [(0.2, 0.9, 0.3)]):
                P.append((tris(cq.Workplane("XY").circle(1.55).extrude(1.9).translate((x, y, lz + 0.12))), c, 0.9))
        if f["kind"] == "lens":
            x, y = f["pos"]
            import math
            for i in range(6):
                a = i * math.pi / 3
                P.append((tris(cq.Workplane("XY").circle(1.55).extrude(1.9)
                               .translate((x + C.LENS_LED_R * math.cos(a), y + C.LENS_LED_R * math.sin(a), lz + 0.12))), (0.75, 0.05, 0.05), 0.9))
        if f["kind"] == "ir":
            x, y = f["pos"]
            P.append((tris(cq.Workplane("XY").circle(2.45).extrude(1.9).translate((x, y, lz + 0.12))), (0.12, 0.05, 0.12), 0.9))
    return P, p, screen


def render(P, eye, tgt, W, H, fov):
    eye, tgt = np.array(eye, float), np.array(tgt, float)
    f = tgt - eye; f /= np.linalg.norm(f); r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r); u = np.cross(r, f)
    s = 1 / np.tan(np.radians(fov) / 2)
    L = np.array([-0.35, -0.6, 0.85]); L /= np.linalg.norm(L)
    img = np.ones((H, W, 3)); zb = np.full((H, W), np.inf)

    def proj(X):
        d = X - eye; z = d @ f
        return np.stack([W / 2 + s * (d @ r) / z * (H / 2), H / 2 - s * (d @ u) / z * (H / 2), z], -1)

    for T, col, spec in P:
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); n /= (np.linalg.norm(n, axis=1)[:, None] + 1e-12)
        Q = proj(T)
        vd = eye - T.mean(1); vd /= np.linalg.norm(vd, axis=1)[:, None]
        nn = np.where(((n * vd).sum(1) < 0)[:, None], -n, n)
        h = L + vd; h /= np.linalg.norm(h, axis=1)[:, None]
        cols = np.clip(np.outer(0.32 + 0.68 * np.clip(nn @ L, 0, 1), col) + (np.clip((nn * h).sum(1), 0, 1) ** 40 * spec)[:, None] * 0.6, 0, 1)
        for (a, b, c), cc in zip(Q, cols):
            x0, x1 = int(max(min(a[0], b[0], c[0]), 0)), int(min(max(a[0], b[0], c[0]) + 1, W))
            y0, y1 = int(max(min(a[1], b[1], c[1]), 0)), int(min(max(a[1], b[1], c[1]) + 1, H))
            if x0 >= x1 or y0 >= y1:
                continue
            xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-9:
                continue
            w0 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / den
            w1 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / den
            w2 = 1 - w0 - w1
            m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not m.any():
                continue
            z = w0 * a[2] + w1 * b[2] + w2 * c[2]
            sub = zb[y0:y1, x0:x1]; upd = m & (z < sub)
            sub[upd] = z[upd]; img[y0:y1, x0:x1][upd] = cc
    return img, proj


def screen_text(im, proj, center, lz, ss, lines):
    w, h = 256, 128
    tex = Image.new("RGB", (w, h), (4, 8, 16)); d = ImageDraw.Draw(tex)
    for i, (t, c) in enumerate(lines):
        d.text((10, 6 + i * 30), t, font=font(20, "Mono-Bold"), fill=c)
    cx, cy = center; hw, hh = 11.2, 6.0; z = lz + 1.16
    pts = proj(np.array([[cx - hw, cy + hh, z], [cx + hw, cy + hh, z], [cx + hw, cy - hh, z], [cx - hw, cy - hh, z]]))[:, :2] / ss
    A, B = [], []
    for (X, Y), (x, y) in zip(pts, [(0, 0), (w, 0), (w, h), (0, h)]):
        A += [[X, Y, 1, 0, 0, 0, -x * X, -x * Y], [0, 0, 0, X, Y, 1, -y * X, -y * Y]]; B += [x, y]
    coef = np.linalg.solve(np.array(A, float), np.array(B, float))
    warped = tex.transform(im.size, Image.PERSPECTIVE, tuple(coef), Image.BICUBIC)
    mask = Image.new("L", im.size, 0); ImageDraw.Draw(mask).polygon([tuple(p) for p in pts], fill=255)
    im.paste(warped, (0, 0), mask)


TEXT = {
    "logger": [("FLOCK CAM  -64dB", (110, 200, 255)), ("AXON BODYCAM", (255, 190, 90)), ("GPS 8sat  log 213", (160, 160, 170))],
    "pro": [("FLOCK CAM  -62dB", (110, 200, 255)), ("TRACKERS   none", (110, 200, 255)), ("RAYHUNTER  OK", (140, 255, 150)), ("GPS 9sat  BAT 82%", (160, 160, 170))],
    "sweep": [("SWEEP 2.4G -41dBm", (255, 140, 120)), ("433MHz  quiet", (110, 200, 255)), ("RAYHUNTER  OK", (140, 255, 150)), ("GPS 9sat  BAT 74%", (160, 160, 170))],
}
INFO = {"mini": ("Mini", "~$21", "1 board, LED + buzzer"),
        "logger": ("Logger", "~$55", "+ GPS, screen, SD log"),
        "pro": ("Pro", "~$74 + Rayhunter", "+ 2nd board, speaker, IR,\n   lens finder, upload"),
        "sweep": ("Sweep", "~$121 + Rayhunter", "+ 1 MHz-8 GHz sweep,\n   sub-GHz, ultrasonic mic")}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--speaker", type=float, default=20.0)
    ap.add_argument("--speaker-depth", type=float, default=9.0)
    ap.add_argument("--sma", action="store_true")
    ap.add_argument("--skip", action="append", default=[], choices=list(C.TIERS),
                    help="leave a tier out of the lineup (the site's picture: --skip mini, the archived model)")
    a = ap.parse_args()
    tiers = [t for t in C.TIERS if t not in a.skip]
    ss, W, H = 3, 560, 560
    panels = []
    scenes = {tier: scene(tier, a.speaker, a.speaker_depth, a.sma) for tier in tiers}
    # same camera distance for every tier so sizes compare honestly; pulled back when the largest case
    # outgrows the 86 mm stock Sweep the default view was framed for (big-speaker cases)
    k = max(1.0, max(s[1]["outer"][0] for s in scenes.values()) / 86.0)
    for tier in tiers:
        P, p, scr = scenes[tier]
        img, proj = render(P, eye=(-110 * k, -160 * k, 150 * k), tgt=(0, 0, p["lid_z"] / 2), W=W * ss, H=H * ss, fov=30)
        im = Image.fromarray((img * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)
        if scr:
            screen_text(im, proj, scr, p["lid_z"], ss, TEXT[tier])
        panels.append((tier, im, p["outer"]))
    out = Image.new("RGB", (W * len(tiers), H + 150), "white"); d = ImageDraw.Draw(out)
    d.text((30, 20), "Spy Spotter prototype tiers (same scale)", font=font(30, "-Bold"), fill=(15, 15, 15))
    d.text((W * len(tiers) - 560, 30), "3D-printed PETG cases  ·  renders, not photos", font=font(20), fill=(90, 90, 90))
    for i, (tier, im, outer) in enumerate(panels):
        out.paste(im, (i * W, 60))
        name, price, desc = INFO[tier]
        x = i * W + 40; y = H + 30
        d.text((x, y), f"{name}  {price}", font=font(26, "-Bold"), fill=(20, 20, 20))
        d.text((x, y + 36), f"{outer[0]:.0f} x {outer[1]:.0f} x {outer[2]:.0f} mm", font=font(19), fill=(70, 70, 70))
        d.multiline_text((x, y + 62), desc, font=font(19), fill=(70, 70, 70), spacing=4)
    out_path = OUT.with_name(OUT.stem + (f"_spk{a.speaker:g}" if a.speaker > 20 else "") + ("_sma" if a.sma else "") +
                             "".join(f"_no{t}" for t in a.skip) + ".png")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path)
    print(out_path)


if __name__ == "__main__":
    main()
