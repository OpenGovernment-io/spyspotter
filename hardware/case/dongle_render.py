"""
3D render of the Dongle's optional case (hardware/case/dongle.py), with the same rasterizer as render.py.
  python hardware/case/dongle_render.py        -> hardware/case/render/dongle.png (+ a copy for the guide,
                                                   docs/assembly/img/dongle_case.png)
                                                and render/dongle_snap.png (+ docs/assembly/img/dongle_snap.png)
                                                and render/dongle_slide.png (+ docs/assembly/img/dongle_slide.png)
                                                and render/dongle_parts.png (+ docs/assembly/img/dongle_parts.png)
  python hardware/case/dongle_render.py parts  -> only that one (also: case, snap, slide)
Two panels each: the closed case on a USB-C cable with its SMA antenna, and the case opened (lid set down
beside it) with the board inside. dongle_parts.png is the quick start's picture: phone, USB-C cable, Dongle and
antenna, apart and plugged together, with labels. Parts are simple blocks at nominal sizes (the phone is a
generic slab). Needs cadquery, numpy, pillow.
"""
import sys
from pathlib import Path
import numpy as np
import cadquery as cq
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case as C          # noqa: E402
import dongle as D        # noqa: E402
import render as R        # noqa: E402

OUT = Path(__file__).resolve().parent / "render" / "dongle.png"
GUIDE_IMG = Path(__file__).resolve().parents[2] / "docs" / "assembly" / "img" / "dongle_case.png"
SNAP_OUT = OUT.with_name("dongle_snap.png")
SNAP_IMG = GUIDE_IMG.with_name("dongle_snap.png")
SLIDE_OUT = OUT.with_name("dongle_slide.png")
SLIDE_IMG = GUIDE_IMG.with_name("dongle_slide.png")
PARTS_OUT = OUT.with_name("dongle_parts.png")
PARTS_IMG = GUIDE_IMG.with_name("dongle_parts.png")
PCB, CAN, METAL = (0.10, 0.22, 0.42), (0.72, 0.74, 0.76), (0.80, 0.82, 0.85)
ANT, BLACK, GOLD, PLUG = (0.55, 0.40, 0.18), (0.12, 0.12, 0.13), (0.85, 0.75, 0.35), (0.22, 0.22, 0.24)


def blk(x0, y0, x1, y1, z0, z1):
    return R.tris(cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0)))


def board(L, dz=0.0):
    """The XIAO ESP32-C5 on its rails: PCB, USB-C socket at the -X end, shield can, U.FL, BOOT/RESET."""
    x0, y0, x1, y1 = L["board"]
    zb, zt = L["board_z"] + dz, L["pcb_top"] + dz
    P = [(blk(x0, y0, x1, y1, zb, zt), PCB, 0.3),
         (blk(x0 - 0.6, -4.5, x0 + 7.0, 4.5, zt, zt + 3.2), METAL, 0.9),            # USB-C socket
         (blk(x0 + 8.5, -5.5, x0 + 19.5, 5.5, zt, zt + 1.8), CAN, 0.8),             # shield can
         (blk(x1 - 2.6, 5.0, x1 - 0.6, 7.0, zt, zt + 1.2), GOLD, 0.8)]             # U.FL
    for y in (-6.5, 6.5):                                                          # BOOT, RESET
        P.append((blk(x0 + 2.0, y - 1.5, x0 + 5.0, y + 1.5, zt, zt + 1.0), (0.85, 0.85, 0.85), 0.4))
    return P


def scene(open_=False, cable=True, snap=False, ant=0.0):
    """snap: False (screws), True or "snap", "slide", or "set" (sliding lid set down, not yet pushed home).
    ant: the antenna drawn this far off its connector (unscrewed)."""
    slide = snap in ("slide", "set")
    p = D.build(snap=snap is True or snap == "snap", slide=slide)
    L = p["layout"]
    ix, iy, iz = L["inner"]
    lid = p["lid"].translate((D.SLIDE if snap == "set" else 0, 0, iz))
    if open_:                                                # lid set down beside the base, underside up
        lid = p["lid"].rotate((0, 0, 0), (1, 0, 0), 180).translate((0, iy + 2 * C.WALL + 8.0, C.LID_T - C.FLOOR))
    P = [(R.tris(p["base"]), R.CASE_COL, 0.25), (R.tris(lid), R.CASE_COL, 0.25)]
    if open_:
        P += board(L)
        c = L["coil"]                                        # the pigtail's coiled cable on the floor
        P.append((blk(c[0] + 2, c[1] + 2, c[2] - 2, c[3] - 2, 0.0, 1.2), BLACK, 0.2))
    fx = -ix / 2 - C.WALL
    if cable:                                                # USB-C plug overmold and cable out of the front
        uz = L["usb_z"]
        P.append((blk(fx - 14.0, -5.5, fx, 5.5, uz - 3.0, uz + 3.0), PLUG, 0.3))
        P.append((R.tris(cq.Workplane("YZ").circle(1.9).extrude(30).translate((fx - 44.0, 0, uz))), BLACK, 0.2))
    # bulkhead + swivel antenna folded up, as render.py
    ax, az = ix / 2 + C.WALL, L["sma_z"]
    P.append((R.tris(cq.Workplane("YZ").circle(3.2).extrude(9).translate((ax, 0, az))), GOLD, 0.8))
    P.append((R.tris(cq.Workplane("YZ").polygon(6, 9.2).extrude(2.5).translate((ax, 0, az))), GOLD, 0.8))
    P.append((R.tris(cq.Workplane("XY").circle(4.2).extrude(48).translate((ax + 13 + ant, 0, az - 4))), BLACK, 0.3))
    P.append((R.tris(cq.Workplane("YZ").circle(4.2).extrude(9).translate((ax + 8 + ant, 0, az))), BLACK, 0.3))
    return P, L


# ---- the quick start's picture: everything that plugs together ---------------------------------------------------
PHONE = (150.0, 72.0, 8.0)       # a generic phone, lying screen up beside the Dongle, its USB-C socket level with it
PHONE_Y = 62.0                   # its centreline; the cable makes a U from the Dongle (y = 0) to it
PLUG_L, APART = 14.0, 22.0       # USB-C plug overmold; how far the loose parts are drawn from their sockets
SCREEN_KEY = (0.05, 0.90, 0.40)  # flat colour the screen is rendered in, then swapped for the drawn screen
PHONE_COL, SCREEN_BG = (0.16, 0.17, 0.19), (14, 20, 30)


def tube(pts, r, n=14):
    """Triangles of a round cable along a flat (constant z) path."""
    pts = np.array(pts, float)
    t = np.gradient(pts, axis=0)
    t /= np.linalg.norm(t, axis=1)[:, None]
    side = np.cross(t, [0, 0, 1.0])
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    ring = pts[:, None, :] + r * (np.cos(a)[None, :, None] * side[:, None, :] + np.sin(a)[None, :, None] * np.array([0, 0, 1.0]))
    T = []
    for i in range(len(pts) - 1):
        for j in range(n):
            k = (j + 1) % n
            T += [(ring[i, j], ring[i + 1, j], ring[i + 1, k]), (ring[i, j], ring[i + 1, k], ring[i, k])]
    return np.array(T)


def fine(T, edge=6.0):
    """Split triangles until no side is longer than edge. render.py's depth is exact only at the corners, so two
    big faces close together (the phone's top and its screen) would show through each other."""
    out, todo = [], [np.array(t, float) for t in T]
    while todo:
        t = todo.pop()
        ln = [np.linalg.norm(t[(i + 1) % 3] - t[i]) for i in range(3)]
        i = int(np.argmax(ln))
        if ln[i] <= edge:
            out.append(t)
            continue
        a, b, c = t[i], t[(i + 1) % 3], t[(i + 2) % 3]
        m = (a + b) / 2
        todo += [np.array([a, m, c]), np.array([m, b, c])]
    return np.array(out)


def kit(apart):
    """Phone, cable, Dongle (closed case) and antenna. apart: cable and antenna pulled off their sockets.
    Returns the triangles and the points the labels and arrows hang on."""
    d = APART if apart else 0.0
    P, L = scene(cable=False, ant=d)
    ix, iy, iz = L["inner"]
    fx, uz = -ix / 2 - C.WALL, L["usb_z"]
    ax, az = ix / 2 + C.WALL, L["sma_z"]
    px, py, pz = PHONE
    z0 = uz - pz / 2                                         # phone's underside: its socket is level with the Dongle's
    body = cq.Workplane("XY").box(px, py, pz, centered=False).translate((fx, PHONE_Y - py / 2, z0)).edges("|Z").fillet(8.0)
    P.append((fine(R.tris(body)), PHONE_COL, 0.5))
    sc = (fx + 5.0, PHONE_Y - py / 2 + 3.0, fx + px - 5.0, PHONE_Y + py / 2 - 3.0, z0 + pz + 0.3)
    P.append((fine([[(sc[0], sc[1], sc[4]), (sc[2], sc[1], sc[4]), (sc[2], sc[3], sc[4])],
                        [(sc[0], sc[1], sc[4]), (sc[2], sc[3], sc[4]), (sc[0], sc[3], sc[4])]]), SCREEN_KEY, 0.0))
    x1 = fx - d                                              # the plugs' tips
    for y in (0.0, PHONE_Y):                                 # metal tip (only seen when apart) and overmold
        P.append((blk(x1 - 1.0, y - 4.1, x1 + 6.0, y + 4.1, uz - 1.2, uz + 1.2), METAL, 0.9))
        P.append((blk(x1 - PLUG_L, y - 5.5, x1, y + 5.5, uz - 3.0, uz + 3.0), PLUG, 0.3))
    xs, rad = x1 - PLUG_L - 6.0, PHONE_Y / 2
    a = np.linspace(0, np.pi, 40)
    path = [(x1 - PLUG_L + 1, 0, uz)] + [(xs - rad * np.sin(t), rad - rad * np.cos(t), uz) for t in a] + [(x1 - PLUG_L + 1, PHONE_Y, uz)]
    P.append((tube(path, 1.9), BLACK, 0.2))
    spots = dict(dongle=(0, 0, iz + C.LID_T), antenna=(ax + 13 + d, 0, az + 30), cable=(xs - rad, rad, uz),
                 phone=(fx + px * 0.55, PHONE_Y, z0 + pz), screen=sc,
                 gaps=[((x1 + 6.0, 0, uz), (fx, 0, uz)), ((x1 + 6.0, PHONE_Y, uz), (fx, PHONE_Y, uz)),
                       ((ax + 8 + d, 0, az), (ax + 9, 0, az))])
    return P, spots


def phone_screen(w=330, h=640):
    """A plain sketch of the viewer page with an alert up (not a screenshot)."""
    t = Image.new("RGB", (w, h), SCREEN_BG)
    d = ImageDraw.Draw(t)
    d.text((18, 16), "Spy Spotter", font=R.font(30, "-Bold"), fill=(235, 238, 245))
    d.rounded_rectangle((14, 66, w - 14, 150), 12, fill=(200, 40, 40))
    d.text((28, 76), "Flock camera", font=R.font(28, "-Bold"), fill="white")
    d.text((28, 112), "strong signal", font=R.font(20), fill=(255, 220, 220))
    d.rounded_rectangle((14, 164, w - 14, 400), 12, fill=(36, 52, 66))
    for a, b in (((30, 330), (150, 250)), ((150, 250), (300, 200)), ((90, 180), (150, 250)), ((150, 250), (230, 390))):
        d.line((a, b), fill=(70, 92, 110), width=7)
    d.ellipse((196, 216, 232, 252), fill=(220, 50, 50), outline="white", width=3)
    d.ellipse((120, 300, 144, 324), fill=(60, 140, 255), outline="white", width=3)
    for i, (name, col) in enumerate((("Flock camera", (220, 50, 50)), ("Wi-Fi network", (120, 130, 145)), ("Headphones", (120, 130, 145)))):
        y = 416 + i * 72
        d.rounded_rectangle((14, y, w - 14, y + 60), 10, fill=(26, 34, 46))
        d.ellipse((26, y + 16, 54, y + 44), fill=col)
        d.text((68, y + 15), name, font=R.font(24), fill=(225, 228, 235))
    return t


def paste_screen(im, arr, proj, sc):
    """Put the drawn screen where the renderer left SCREEN_KEY's flat colour (so parts in front still cover it)."""
    Lv = np.array([-0.35, -0.6, 0.85]); Lv /= np.linalg.norm(Lv)                 # render.py's light, on a face-up quad
    key = np.clip((0.32 + 0.68 * Lv[2]) * np.array(SCREEN_KEY), 0, 1)
    mask = Image.fromarray((np.abs(arr - key).max(-1) < 1e-6).astype(np.uint8) * 255)
    tex = phone_screen()
    w, h = tex.size
    x0, y0, x1, y1, z = sc                                   # the phone's top is its +X end, its left side +Y
    pts = proj(np.array([[x1, y1, z], [x1, y0, z], [x0, y0, z], [x0, y1, z]]))[:, :2]
    A, B = [], []
    for (X, Y), (x, y) in zip(pts, [(0, 0), (w, 0), (w, h), (0, h)]):
        A += [[X, Y, 1, 0, 0, 0, -x * X, -x * Y], [0, 0, 0, X, Y, 1, -y * X, -y * Y]]; B += [x, y]
    coef = np.linalg.solve(np.array(A, float), np.array(B, float))
    im.paste(tex.transform(im.size, Image.PERSPECTIVE, tuple(coef), Image.BICUBIC), (0, 0), mask)


def parts_sheet(path=PARTS_OUT, copy=PARTS_IMG):
    ss, W, H = 3, 640, 560
    eye, tgt = (-285, -85, 215), (4, 30, 0)
    INK, RED = (25, 25, 25), (200, 40, 40)
    # label: text, spot it points at, where the text goes in the panel (x, y, anchor)
    labels = [("Phone, with the viewer page open", "phone", (300, 60, "mm")),
              ("Antenna", "antenna", (560, 150, "mm")),
              ("Dongle", "dongle", (560, 440, "mm")),
              ("USB-C data cable", "cable", (150, 520, "mm"))]
    out = Image.new("RGB", (W * 2, H + 120), "white")
    d = ImageDraw.Draw(out)
    d.text((30, 20), "Spy Spotter Dongle: how it goes together", font=R.font(30, "-Bold"), fill=(15, 15, 15))
    d.text((W * 2 - 30, 30), "render, not a photo  ·  your phone will look different", font=R.font(20), fill=(90, 90, 90), anchor="ra")
    for i, (apart, name, sub) in enumerate(((True, "1. The parts", "Screw the antenna on. Plug the cable into the Dongle and the phone."),
                                            (False, "2. Plugged together", "Either end of the cable fits either socket."))):
        P, S = kit(apart)
        arr, proj = R.render(P, eye=eye, tgt=tgt, W=W * ss, H=H * ss, fov=30)
        big = Image.fromarray((arr * 255).astype(np.uint8))
        paste_screen(big, arr, proj, S["screen"])
        ox, oy = i * W, 60
        out.paste(big.resize((W, H), Image.LANCZOS), (ox, oy))
        at = lambda p: tuple(proj(np.array(p, float))[:2] / ss + (ox, oy))
        if apart:                                            # red arrows: which way each loose part goes
            for a, b in S["gaps"]:
                a, b = np.array(at(a)), np.array(at(b))
                u = (b - a) / np.linalg.norm(b - a); n = np.array([-u[1], u[0]])
                d.line((tuple(a), tuple(b - 9 * u)), fill=RED, width=4)
                d.polygon([tuple(b), tuple(b - 13 * u + 7 * n), tuple(b - 13 * u - 7 * n)], fill=RED)
        for text, spot, (tx, ty, anc) in labels:
            f = R.font(21, "-Bold")
            tx, ty = ox + tx, oy + ty
            box = d.textbbox((tx, ty), text, font=f, anchor=anc)
            sx, sy = at(S[spot])
            ex = min(max(sx, box[0]), box[2])                # leader from the nearest edge of the text
            ey = box[3] + 4 if sy > box[3] else box[1] - 4
            d.line((ex, ey, sx, sy), fill=INK, width=2)
            d.ellipse((sx - 4, sy - 4, sx + 4, sy + 4), fill=INK)
            d.rectangle((box[0] - 5, box[1] - 3, box[2] + 5, box[3] + 3), fill="white")
            d.text((tx, ty), text, font=f, fill=INK, anchor=anc)
        d.text((ox + 40, H + 62), name, font=R.font(24, "-Bold"), fill=(20, 20, 20))
        d.text((ox + 40, H + 94), sub, font=R.font(18), fill=(70, 70, 70))
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)
    out.save(copy)
    print(path)
    print(copy)


def sheet(views, path, copy, title, sub):
    ss, W, H = 3, 620, 460
    panels = []
    for name, open_, snap, eye, tgt in views:
        P, L = scene(open_, snap=snap)
        img, _ = R.render(P, eye=eye, tgt=tgt, W=W * ss, H=H * ss, fov=30)
        im = Image.fromarray((img * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)
        panels.append((name, im, L["outer"]))
    out = Image.new("RGB", (W * len(panels), H + 130), "white")
    d = ImageDraw.Draw(out)
    d.text((30, 20), title, font=R.font(30, "-Bold"), fill=(15, 15, 15))
    d.text((W * len(panels) - 600, 30), sub, font=R.font(20), fill=(90, 90, 90))
    for i, (name, im, o) in enumerate(panels):
        out.paste(im, (i * W, 60))
        d.text((i * W + 40, H + 60), name, font=R.font(24, "-Bold"), fill=(20, 20, 20))
        d.text((i * W + 40, H + 94), f"{o[0]:g} x {o[1]:g} x {o[2]:g} mm outside", font=R.font(19), fill=(70, 70, 70))
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)
    out.save(copy)
    print(path)
    print(copy)


def main(only=()):
    """only: any of case, snap, slide, parts (none = all)."""
    want = lambda k: not only or k in only
    if want("parts"):
        parts_sheet()
    if want("case"):
      sheet([("Closed, on a USB-C cable", False, False, (-85, -125, 95), (0, 0, 16)),
           ("Opened: board and pigtail inside", True, False, (-70, -110, 120), (0, 14, 2))],
          OUT, GUIDE_IMG, "Spy Spotter Dongle: optional case", "XIAO ESP32-C5  ·  3D-printed PETG  ·  render, not a photo")
    if want("snap"):
      sheet([("Snap-fit: closed, no screws", False, True, (-85, -125, 95), (0, 0, 16)),
           ("Opened: four hooks under the lid", True, True, (-70, -110, 120), (0, 14, 2))],
          SNAP_OUT, SNAP_IMG, "Spy Spotter Dongle: snap-fit case",
          "no screws  ·  render, not a photo")
    if want("slide"):
      sheet([("Sliding lid: closed, no screws", False, "slide", (-85, -125, 95), (0, 0, 16)),
           ("Set down 3 mm back, then pushed shut", False, "set", (95, -115, 100), (6, 0, 12)),
           ("Opened: tongues along the lid's edges", True, "slide", (-70, -110, 120), (0, 14, 2))],
          SLIDE_OUT, SLIDE_IMG, "Spy Spotter Dongle: sliding-lid case (--slide)",
          "no screws, PLA or PETG  ·  render, not a photo")


if __name__ == "__main__":
    main(sys.argv[1:])
