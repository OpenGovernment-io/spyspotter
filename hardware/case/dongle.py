"""
Spy Spotter Dongle case (CadQuery): a snug two-part stick for the bare XIAO ESP32-C5 and its antenna pigtail.

  python hardware/case/dongle.py            # -> hardware/case/stl/dongle_{base,lid}.stl + render/dongle_layout.png
  python hardware/case/dongle.py --check    # layout check only, no CadQuery needed
  python hardware/case/dongle.py --squeeze 0.2       # grip the board harder (0 = just touching; default 0.1)
  python hardware/case/dongle.py --fit 0.3           # plain gap between the board and the side walls; default 0.2
  python hardware/case/dongle.py --snap              # snap-fit lid, no screws -> dongle_{base,lid}_snap.stl
  python hardware/case/dongle.py --slide             # sliding lid, no screws, fine in PLA -> dongle_{base,lid}_slide.stl

One version: a 6.5 mm hole in the end wall for a U.FL (MHF1) -> SMA bulkhead pigtail and a screw-on antenna.
(The XIAO ESP32-C5 has no antenna of its own, and the stick-on one is not always in the bag.)

The Dongle is not in case.py's TIERS on purpose: that generator is built around a battery bay and corner
screw posts, and a case that hugs a 21 x 17.8 mm board has room for neither. Shared sizes (walls, screws,
USB opening, SMA fitting) come from case.py.

How the board is held, and what was changed after the first print (2026-11-19: the board moved up and down
and side to side when a cable was plugged in; lengthwise it was fine, so that is unchanged):
  length   the front wall (USB-C socket in its opening) and the two middle screw posts behind the rear corners
  below    two rails under its long edges
  sides    three crush ribs on each side wall, at the gaps between the board's edge pads. Their tips stand
           SQUEEZE inside the board's edge, so the board presses in and the tips give. Before: a plain gap.
  above    two lid ribs on the long edges (they start behind BOOT and RESET), and a pad on the USB-C
           socket's metal shell, which is where a plug levers the board. Each ends in a thin bead that
           stands SQUEEZE into the part and flattens as the screws close the lid. Before: a 0.2 mm gap and
           nothing at all over the USB end.
Four M2 x 8 self-tapping screws close it. The buttons are not reachable with the lid on.

--snap: no screws. Four arms hang from the lid along the side walls, behind the board (two just behind the
middle posts, two at the rear), and each hook clicks into a window through the side wall. The window's top
edge sits WIN_ABOVE over the hook's catch, so the hooks hold the lid down on its beads. Press the lid
down to close; push the hooks in through the windows (a paperclip) to open. The middle posts stay, solid,
as the board's back stop; the rear posts and every screw hole go. Arm sizes are chosen for PETG (about 4 %
strain when the hook snaps past the wall) and are NOT print-tested: print one and try it before relying on it.
Daniel, 2026-11-21: printed in PLA the arms often break off going in (PLA cracks near 2 %, and the arms print
upright, so the bend pulls their layers apart). PETG only; for PLA use --slide.

--slide: no screws and nothing that bends more than a flat spring. The side walls rise to the top of the case
and the lid sits between them. Under each wall's top is a 45-degree undercut (a dovetail rail), cut away at
pockets; the lid has eight matching tongues a side. Set the lid down SLIDE (3 mm) towards the antenna from
closed, so the tongues drop through the pockets, then push it towards the USB end: the tongues go under the
rails, and a tooth under a spring tongue in the lid's antenna end rides over a sill on the end wall and drops
behind it. The spring tongue is cut out of the lid plate, so it prints flat and bends along its strands:
about 0.8 % strain to release, a fifth of the snap arms'. To open: lift the tongue's tip with a fingernail
(there is a gap under it) and slide the lid back. A lid that slides the whole length is NOT possible here:
the ribs and the pad that hold the board down hang too deep to pass over an end wall. So the ribs only travel
SLIDE, and end SLIDE earlier than in the other versions so they miss the posts on the way down. The lid's
closed height is set by the rails (the beads push it up against them); the wall under the lid is SLIDE_GAP
lower, which is the room the lid has to slide. NOT print-tested.

The board is 21.0 x 17.8 mm (Seeed). USB_SHELL_H (the socket's height above the board) is the usual 3.2 mm
for a surface-mount USB-C socket, NOT measured on this board: if the lid won't close flat, lower --squeeze.
Coordinates as in case.py: origin at the interior centre, z = 0 at the interior floor, mm; the USB end is -X.
Print in PETG or PLA, never metal- or carbon-filled. A clear or natural filament lets the board's light show
through the lid.
"""
import argparse, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case as C  # noqa: E402

FIT = 0.2                    # plain gap between the board and each side wall, and behind it
SQUEEZE = 0.1                # how far the crush ribs and lid beads stand into the board: they deform to fit
RAIL_W = 1.3                 # rails under the board's long edges (the edge-pad strip: nothing soldered there)
BUTTONS = 7.0                # the lid ribs start this far behind the board's USB edge: BOOT and RESET sit in front
RIB_GAP = 0.3                # lid rib / pad body above the part; the bead below it closes this gap and SQUEEZE more
BEAD_W = 0.5
PIN_PITCH, PINS = 2.54, 7    # edge pads: 7 a side, centred on the board's length
CRUSH_AT = (0, 2, 5)         # crush ribs at these gaps between pads (0 = between the 1st and 2nd from the USB end)
CRUSH_BASE, CRUSH_TIP = 1.0, 0.4          # rib width at the wall and at its tip: narrow, so it gives
USB_SHELL = (6.5, 8.9)       # USB-C socket's metal shell on the board: length from the board's edge x width
USB_SHELL_H = 3.2            # ...and height above the board. Usual value, not measured here
PAD = (1.0, 5.5, 7.0)        # lid pad on the shell: from / to (behind the board's USB edge), width
ANT_GAP = 0.5
COIL = 18.0                  # floor length for the pigtail's spare cable, coiled (two or three turns)
SMA_BODY, SMA_NUT = (11.0, 7.0), (3.3, 9.6)     # depth x width behind the wall: as case.py's "SMA body" / "SMA nut"
# --snap: lid arms (thickness across, width along the wall, length below the lid), the hook's catch (how far it
# reaches into the wall window) and height, the arm's gap to the wall, and the window's clearances
ARM_T, ARM_W, ARM_L = 1.0, 6.0, 4.8
HOOK, HOOK_H = 0.6, 1.0
ARM_GAP = 0.1
WIN_ABOVE, WIN_BELOW = 0.05, 0.3         # window edges above the hook's catch face / below the hook.
                                         # 0.05: the hooks hold the lid down on its beads, as the screws do
# --slide: travel; room under the lid (and beside its plate); the rail's undercut: how far it reaches into the
# wall, its 45-degree part and the upright land below it; tongue pitch; pocket length beyond a tongue, each end;
# lead-in on each tongue's front end
SLIDE, SLIDE_GAP = 3.0, 0.15
DOVE_IN, DOVE, DOVE_LAND = 1.1, 1.0, 0.2
TONGUE_PITCH, POCKET_E, LEAD = 7.0, 0.25, 0.6
CAP_MIN = 2.5                # at least this much of the lid's antenna end lies on top of the walls (rounded corners)
# its latch: a spring tongue in the lid (length, width, thickness), the tooth under its tip, the sill it hooks
# behind (width of wall left outside the tooth), lengthwise play when latched and at the lid's front edge
LATCH_L, LATCH_W, LATCH_T = 12.0, 6.0, 1.2
TOOTH, SILL, LATCH_PLAY, LEN_GAP, LATCH_SLOT = 0.5, 0.8, 0.1, 0.1, 0.6
OUT = Path(__file__).resolve().parent / "stl"
PLAN = Path(__file__).resolve().parent / "render"


def layout(fit=FIT, squeeze=SQUEEZE, snap=False, slide=False, gap=SLIDE_GAP):
    """Every size and position, pure Python. Rects are (x0, y0, x1, y1)."""
    bx_, by_ = C.PARTS["xiao"]["box"]
    iy = by_ + 2 * fit
    board_z = C.PAD_H                                   # underside of the board, on the rails
    pcb_top = board_z + C.XIAO_PCB
    usb_z = pcb_top + C.USB_ABOVE_PCB                   # USB-C centreline
    need_z = max(usb_z + C.USB[1] / 2 + 0.2, SMA_NUT[1] + 2 * C.G + 0.3)
    iz = math.ceil(round(need_z, 6) * 2) / 2
    mid = bx_ + C.G + fit + C.BOSS_R                    # middle posts, measured from the front inner wall
    tail0 = mid + C.BOSS_R + ANT_GAP
    ix = tail0 + COIL + SMA_BODY[0]
    rear = ix - (SMA_NUT[0] + C.G + C.BOSS_R)           # rear posts stand beside the SMA body, clear of its nut
    fx = -ix / 2                                        # front inner wall
    bx0 = fx + C.G                                      # the board's USB edge
    yb = iy / 2 - C.BOSS_R
    first = (bx_ - (PINS - 1) * PIN_PITCH) / 2          # first pad centre, from the board's end
    shell_top = pcb_top + USB_SHELL_H
    L = dict(
        snap=snap, slide=slide, fit=fit, squeeze=squeeze, inner=(ix, iy, iz), outer=(ix + 2 * C.WALL, iy + 2 * C.WALL, iz + C.FLOOR + C.LID_T),
        board=(bx0, -by_ / 2, bx0 + bx_, by_ / 2), board_z=board_z, pcb_top=pcb_top, usb_z=usb_z,
        bosses=[(fx + x, s * yb) for x in (mid, rear) for s in (-1, 1)],
        rails=[(bx0 + 1.0, s * iy / 2 - (RAIL_W if s > 0 else 0), bx0 + bx_ - 1.0,
                s * iy / 2 + (RAIL_W if s < 0 else 0)) for s in (-1, 1)],
        # side walls: crush ribs between the edge pads; tip_y is where each tip ends (inside the board's edge)
        crush_x=[bx0 + first + (i + 0.5) * PIN_PITCH for i in CRUSH_AT], crush_tip_y=by_ / 2 - squeeze,
        crush_z=(0.0, pcb_top + 0.8),
        # lid: ribs on the board's long edges, pad on the USB shell; *_z is the body, bead_*_z the bead's tip
        ribs_x=(bx0 + BUTTONS, bx0 + bx_ - 0.5), rib_z=pcb_top + RIB_GAP, bead_rib_z=pcb_top - squeeze,
        pad=(bx0 + PAD[0], -PAD[2] / 2, bx0 + PAD[1], PAD[2] / 2), pad_z=shell_top + RIB_GAP,
        bead_pad_z=shell_top - squeeze, shell=(bx0, -USB_SHELL[1] / 2, bx0 + USB_SHELL[0], USB_SHELL[1] / 2),
        lips=[(fx + 1.0, fx + mid - C.BOSS_R - C.CLR), (fx + mid + C.BOSS_R + C.CLR, fx + rear - C.BOSS_R - C.CLR)],
        sma_z=iz / 2, coil=(fx + tail0, -iy / 2 + C.G, fx + tail0 + COIL, iy / 2 - C.G),
        sma_nut=(ix / 2 - SMA_NUT[0], -SMA_NUT[1] / 2, ix / 2, SMA_NUT[1] / 2),
        sma_body=(ix / 2 - SMA_BODY[0], -SMA_BODY[1] / 2, ix / 2, SMA_BODY[1] / 2))
    if snap:
        L["bosses"] = L["bosses"][:2]                   # the middle posts stay (solid) as the board's back stop
        a0 = fx + mid + C.BOSS_R + 0.6                  # front arms just behind them, rear arms near the end wall
        a1 = ix / 2 - (C.CORNER_R - C.WALL + 0.5) - 1.0 - ARM_W
        top = iz - ARM_L + HOOK_H                       # hook's catch face (the lid pulls it up against the window)
        L["arms"] = [(x, s) for x in (a0, a1) for s in (-1, 1)]     # (x start, side)
        L["arm_z"] = (iz - ARM_L, iz)
        L["hook_top"] = top
        L["window"] = (top - HOOK_H - WIN_BELOW, top + WIN_ABOVE)
        lip_end = ix / 2 - 1.0
        cuts = sorted({(a0 - 0.5, a0 + ARM_W + 0.5), (a1 - 0.5, a1 + ARM_W + 0.5)})
        lips, x = [], fx + mid + C.BOSS_R + C.CLR
        for c0, c1 in cuts:
            if c0 - x > 1.0:
                lips.append((x, c0))
            x = c1
        if lip_end - x > 1.0:
            lips.append((x, lip_end))
        L["lips"] = [L["lips"][0]] + lips
    if slide:
        ox = ix + 2 * C.WALL
        L["bosses"] = L["bosses"][:2]                   # as --snap: the middle posts stay, solid
        L["lips"] = []                                  # the rails place the lid
        L["ribs_x"] = (bx0 + BUTTONS, bx0 + bx_ - 0.5 - SLIDE)      # set down SLIDE further back: must miss the posts
        t0 = fx + 0.5
        n = int((ox / 2 - CAP_MIN - SLIDE - t0) / TONGUE_PITCH + 1e-9) + 1
        tongues = [t0 + i * TONGUE_PITCH for i in range(n)]         # x start of each lid tongue, lid closed
        L.update(
            slide_gap=gap, tongues=tongues, top=iz + C.LID_T,
            # where each tongue comes down: a pocket in the rail. The last one is the open end under the cap
            pockets=[(x + SLIDE - POCKET_E, x + 2 * SLIDE + POCKET_E) for x in tongues[:-1]],
            cap_x=tongues[-1] + SLIDE - POCKET_E,                   # behind this the walls stop under the lid
            dove=(iy / 2 + DOVE_IN - DOVE, iy / 2 + DOVE_IN),       # half-widths: above the undercut, at its root
            lid_x=(fx + LEN_GAP, ox / 2), latch=(ox / 2 - LATCH_L, ox / 2),
            catch_x=ox / 2 - SILL - LATCH_PLAY, sill_x=ox / 2 - SILL)
    return L


def check(L):
    """List of layout problems (empty = OK)."""
    ix, iy, iz = L["inner"]
    out = []
    def need(name, gap, want):
        if gap < want - 1e-6:
            out.append(f"{name}: gap {gap:.2f} mm, need {want:g}")
    b = L["board"]
    need("board to the side walls", iy / 2 - b[3], 0.05)
    if iy / 2 - b[3] > 0.45:
        out.append(f"board is loose: {iy / 2 - b[3]:.2f} mm a side (keep --fit at 0.4 or less)")
    if not 0 <= L["squeeze"] <= 0.3:
        out.append("--squeeze must be 0 to 0.3 mm: more and the board won't go in or the lid won't close")
    circ = lambda c: ("circ", c[0], c[1], C.BOSS_R)
    for i, c in enumerate(L["bosses"]):
        need(f"post {i} to the board", C.gap2d(circ(c), ("rect", *b)), 0.05)
        for key in ("sma_nut", "sma_body"):
            need(f"post {i} to the {key.replace('_', ' ')}", C.gap2d(circ(c), ("rect", *L[key])), C.G)
    for i in (0, 1):                                    # the rear corners of the board must meet a post, not a gap
        if C.gap2d(circ(L["bosses"][i]), ("rect", *b)) > 0.45:
            out.append("the middle posts are too far behind the board to stop it")
    need("cable way between the middle posts", L["bosses"][1][1] - L["bosses"][0][1] - 2 * C.BOSS_R, 4.0)
    need("SMA nut to floor and lid", min(L["sma_z"] - SMA_NUT[1] / 2, iz - L["sma_z"] - SMA_NUT[1] / 2), C.G)
    need("USB opening to the top of the wall", iz - (L["usb_z"] + C.USB[1] / 2), 0.1)
    first = (b[2] - b[0] - (PINS - 1) * PIN_PITCH) / 2
    for x in L["crush_x"]:                              # a rib must land between two edge pads, on the board
        k = (x - b[0] - first) / PIN_PITCH
        if abs(k - math.floor(k) - 0.5) > 0.05 or not (b[0] + 2 < x < b[2] - 2):
            out.append(f"crush rib at {x - b[0]:.2f} mm is not between two edge pads")
    need("lid pad inside the USB shell's top", min(L["pad"][0] - L["shell"][0], L["shell"][2] - L["pad"][2],
                                                   L["shell"][3] - L["pad"][3]), 0.5)
    need("lid ribs clear of the buttons", L["ribs_x"][0] - b[0], BUTTONS)
    if iz - L["pad_z"] < 1.0 or iz - L["rib_z"] < 1.0:
        out.append("no room for the lid ribs or the pad")
    if L.get("snap"):
        z0, z1 = L["window"]
        need("wall above the snap windows", iz - z1, 1.5)
        need("snap arms above the floor", L["arm_z"][0], 0.5)
        strain = 1.5 * ARM_T * HOOK / ARM_L ** 2
        if strain > 0.045:
            out.append(f"snap arms bend {strain:.1%} going in: too stiff for PETG (keep it under 4.5 %)")
        for x, sdir in L["arms"]:
            arm = (x, sdir * (iy / 2 - ARM_GAP) - (ARM_T + 2 * HOOK if sdir > 0 else 0),
                   x + ARM_W, sdir * (iy / 2 - ARM_GAP) + (0 if sdir > 0 else ARM_T + 2 * HOOK))   # + room to flex in
            need("snap arm to the board", x - b[2], 0.5)
            for c in L["bosses"]:
                need("snap arm to a post", C.gap2d(circ(c), ("rect", *arm)), 0.3)
            for key in ("sma_nut", "sma_body"):
                need(f"snap arm to the {key.replace('_', ' ')}", C.gap2d(("rect", *L[key]), ("rect", *arm)), 0.3)
            need("snap arm to the end wall", ix / 2 - (x + ARM_W), 1.0)
    if L.get("slide"):
        ox = L["outer"][0]
        g = L["slide_gap"]
        if not 0.05 <= g <= 0.3:
            out.append("--slide-gap must be 0.05 to 0.3 mm: less binds, more and the board is loose under the lid")
        need("wall left outside the rail's undercut", C.WALL - DOVE_IN, 0.8)
        need("wall on top of the rail", L["dove"][0] - iy / 2, 0.0)
        if DOVE_LAND + DOVE > C.LID_T - 0.5:
            out.append("the rail's undercut is too tall for the lid")
        need("tongues a side", len(L["tongues"]), 6)
        for (a, b_), t in zip(L["pockets"], L["tongues"][1:]):      # every tongue sits under a rail piece when closed
            need("rail piece between two pockets", (t + SLIDE - POCKET_E) - b_, 2.5)
        need("cap on the walls", ox / 2 - L["cap_x"], CAP_MIN)
        # set down SLIDE behind closed: the ribs must still be in front of the posts, the pad still over the shell
        for i, c in enumerate(L["bosses"]):
            s = 1 if c[1] > 0 else -1
            y0, y1 = sorted((s * (iy / 2 - C.CLR), s * (iy / 2 - C.CLR - 1.2)))
            rib = ("rect", L["ribs_x"][0] + SLIDE, y0, L["ribs_x"][1] + SLIDE, y1)
            need(f"lid rib to post {i} as the lid comes down", C.gap2d(circ(c), rib), 0.3)
        need("lid ribs long enough", L["ribs_x"][1] - L["ribs_x"][0], 8.0)
        need("lid pad on the shell as the lid comes down", L["shell"][2] - (L["pad"][0] + SLIDE), 1.5)
        strain = 1.5 * LATCH_T * (TOOTH + 0.1) / LATCH_L ** 2
        if strain > 0.012:
            out.append(f"latch tongue bends {strain:.1%} to release: too much for PLA (keep it under 1.2 %)")
        need("wall between the latch pocket and the SMA hole", iz - TOOTH - 0.25 - (L["sma_z"] + C.SMA_HOLE / 2), 1.0)
        need("latch tongue behind the lid ribs", L["latch"][0] - L["ribs_x"][1], 2.0)
        need("latch tongue between the rails", L["dove"][0] - g - (LATCH_W / 2 + LATCH_SLOT), 3.0)
    return out


# ===================================================================== geometry (CadQuery)
def _xz(pts, y0, y1):
    """Prism: outline in (x, z), from y0 to y1."""
    import cadquery as cq
    s = cq.Workplane("XZ").polyline(pts).close().extrude(y1 - y0)
    return s.translate((0, y0 - s.val().BoundingBox().ymin, 0))


def _yz(pts, x0, x1):
    """Prism: outline in (y, z), from x0 to x1."""
    import cadquery as cq
    return cq.Workplane("YZ").polyline(pts).close().extrude(x1 - x0).translate((x0, 0, 0))


def build(fit=FIT, squeeze=SQUEEZE, snap=False, slide=False, gap=SLIDE_GAP):
    import cadquery as cq
    L = layout(fit, squeeze, snap, slide, gap)
    ix, iy, iz = inner = L["inner"]
    ox, oy, _ = L["outer"]
    fx = -ix / 2
    base = C.rbox(ox, oy, iz + C.FLOOR + (C.LID_T if slide else 0), C.CORNER_R).translate((0, 0, -C.FLOOR))
    base = base.cut(C.rbox(ix, iy, iz + 1, C.CORNER_R - C.WALL + 0.5))
    for r in L["rails"]:
        base = base.union(C.bx(r[0], r[1], r[2], r[3], 0, L["board_z"]))
    z0, z1 = L["crush_z"]
    for x in L["crush_x"]:                               # tapered ribs: wide at the wall (and a little into it), narrow tip
        for s in (-1, 1):
            yw, yt = s * (iy / 2 + 0.3), s * L["crush_tip_y"]
            pts = [(x - CRUSH_BASE / 2, yw), (x + CRUSH_BASE / 2, yw), (x + CRUSH_TIP / 2, yt), (x - CRUSH_TIP / 2, yt)]
            base = base.union(cq.Workplane("XY").polyline(pts).close().extrude(z1 - z0).translate((0, 0, z0)))
    for (x, y) in L["bosses"]:
        s = 1 if y > 0 else -1                           # the post, and a web that ties it into the side wall
        base = base.union(C.cyl(x, y, C.BOSS_R, 0, iz))
        base = base.union(C.bx(x - C.BOSS_R * 0.8, min(y, s * iy / 2), x + C.BOSS_R * 0.8, max(y, s * iy / 2), 0, iz))
    if slide:
        g, top, xr = L["slide_gap"], L["top"] + 1, L["cap_x"]
        yt, yb = L["dove"]
        zl, zs = iz + DOVE_LAND, iz + DOVE_LAND + DOVE       # the undercut: upright land, then 45 degrees inward
        base = base.cut(_yz([(-yt, top), (-yt, zs), (-yb, zl), (-yb, iz - g), (yb, iz - g), (yb, zl), (yt, zs), (yt, top)],
                            fx, xr + 0.01))
        for a, b in L["pockets"]:                           # where the tongues come down: no undercut
            for s in (-1, 1):
                ya, yc = sorted((s * (yt - 0.05), s * yb))
                base = base.cut(C.bx(a, ya, b, yc, iz - g, top))
        base = base.cut(C.bx(xr, -oy, ox / 2 + 1, oy, iz - g, top))      # under the lid's cap: walls end below it
        w = LATCH_W / 2 + 0.5                               # the sill the tooth hooks behind, and the tooth's pocket
        base = base.union(C.bx(L["sill_x"], -w, ox / 2, w, iz - g - 0.01, iz))
        base = base.cut(C.bx(ix / 2 - 0.5, -w, L["sill_x"], w, iz - TOOTH - 0.25, iz + 0.01))
    elif not snap:
        for (x, y) in L["bosses"]:
            base = base.cut(C.cyl(x, y, C.PILOT_D / 2, max(-1.0, iz - 9), iz + 1))
    else:                                               # a window through each side wall for a hook
        z0, z1 = L["window"]
        for x, sdir in L["arms"]:                       # from just inside the wall to past its outside
            ya, yb = sorted((sdir * (iy / 2 - 0.5), sdir * (iy / 2 + C.WALL + 1.0)))
            base = base.cut(C.bx(x - 0.3, ya, x + ARM_W + 0.3, yb, z0, z1))
    base = base.cut(C.wall_cut(inner, "-X", 0, L["usb_z"], *C.USB, 2.5))
    base = base.cut(C.round_hole(inner, "+X", 0, L["sma_z"], C.SMA_HOLE))

    lid = C.rbox(ox, oy, C.LID_T, C.CORNER_R)             # z = 0 is the underside; lips, ribs and the pad hang below
    if slide:                                           # a plate between the walls + a cap on top of them at the antenna end
        g, yp = L["slide_gap"], L["dove"][0] - L["slide_gap"]
        yt, yb = L["dove"]
        cap = lid.intersect(C.bx(L["cap_x"] + 0.3, -oy, ox / 2 + 1, oy, -1, C.LID_T + 1))
        lid = C.bx(L["lid_x"][0], -yp, L["lid_x"][1], yp, 0, C.LID_T).union(cap)
        zs = DOVE_LAND + DOVE
        for x in L["tongues"]:                          # same slope as the rail (they touch); g of room at the land
            for s in (-1, 1):
                lid = lid.union(_yz([(s * (yp - 0.5), 0), (s * (yb - g), 0), (s * (yb - g), DOVE_LAND + g), (s * yt, zs),
                                     (s * (yp - 0.5), zs)], x, x + SLIDE))
                ya, yc = sorted((s * yp, s * (yb + 0.1)))   # lead-in: the front end starts LEAD lower
                lid = lid.cut(_xz([(x - 0.01, zs + 0.01), (x - 0.01, zs - LEAD), (x + LEAD, zs + 0.01)], ya, yc))
        x0, x1 = L["latch"]                             # spring tongue: two slots, thinned from below, tooth at the tip
        w, up, xc = LATCH_W / 2, C.LID_T - LATCH_T, L["catch_x"]
        for s in (-1, 1):
            ya, yc = sorted((s * w, s * (w + LATCH_SLOT)))
            lid = lid.cut(C.bx(x0, ya, x1 + 1, yc, -1, C.LID_T + 1))
        lid = lid.cut(C.bx(x0, -w - 0.01, x1 + 1, w + 0.01, -1, up))
        lid = lid.union(_xz([(xc, up + 0.01), (xc, -TOOTH), (xc - 0.2, -TOOTH), (xc - 0.3 - TOOTH, 0.1),
                             (xc - 0.3 - TOOTH, up + 0.01)], -w, w))
    for (x, y) in ([] if snap or slide else L["bosses"]):
        lid = lid.cut(C.cyl(x, y, C.SCREW_CLR / 2, -1, C.LID_T + 1))
        lid = lid.cut(C.cyl(x, y, 2.1, C.LID_T - 1.0, C.LID_T + 1))
    dn = lambda z: -(iz - z)                             # interior height -> lid coordinates
    t = 1.2
    for sy in (-1, 1):
        y0, y1 = sorted((sy * (iy / 2 - C.CLR), sy * (iy / 2 - C.CLR - t)))
        for (xa, xb) in L["lips"]:
            lid = lid.union(C.bx(xa, y0, xb, y1, -1.5, 0))
        xa, xb = L["ribs_x"]                            # the same strip, deep enough to reach the board's edge
        lid = lid.union(C.bx(xa, y0, xb, y1, dn(L["rib_z"]), 0))
        ym = (y0 + y1) / 2                              # ...ending in a bead that presses on it
        lid = lid.union(C.bx(xa, ym - BEAD_W / 2, xb, ym + BEAD_W / 2, dn(L["bead_rib_z"]), dn(L["rib_z"]) + 0.01))
    p = L["pad"]                                        # pad over the USB-C socket's shell, two beads across it
    lid = lid.union(C.bx(p[0], p[1], p[2], p[3], dn(L["pad_z"]), 0))
    for xb in (p[0] + 0.8, p[2] - 0.8 - BEAD_W):
        lid = lid.union(C.bx(xb, p[1], xb + BEAD_W, p[3], dn(L["bead_pad_z"]), dn(L["pad_z"]) + 0.01))
    if snap:                                            # arms + hooks (hook profile: flat catch on top, 45 deg lead-in)
        za, _ = L["arm_z"]
        ht = L["hook_top"] - iz                         # lid coordinates: z = 0 is the lid's underside
        for x, sdir in L["arms"]:
            yo = sdir * (iy / 2 - ARM_GAP)              # the arm's outer face
            yi = yo - sdir * ARM_T
            lid = lid.union(C.bx(x, min(yo, yi), x + ARM_W, max(yo, yi), za - iz, 0))
            prof = [(yo, ht), (yo + sdir * HOOK, ht), (yo + sdir * HOOK, ht - (HOOK_H - HOOK)), (yo, ht - HOOK_H)]
            hook = cq.Workplane("YZ").polyline(prof).close().extrude(ARM_W).translate((x, 0, 0))
            lid = lid.union(hook)
    return dict(base=base, lid=lid, layout=L)


def suffix(L):
    return "_snap" if L.get("snap") else "_slide" if L.get("slide") else ""


def export(outdir, fit=FIT, squeeze=SQUEEZE, snap=False, slide=False, gap=SLIDE_GAP):
    import cadquery as cq
    p = build(fit, squeeze, snap, slide, gap)
    sfx = suffix(p["layout"])
    outdir.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(p["base"].translate((0, 0, C.FLOOR)), str(outdir / f"dongle_base{sfx}.stl"))
    cq.exporters.export(p["lid"].rotate((0, 0, 0), (1, 0, 0), 180).translate((0, 0, C.LID_T)),
                        str(outdir / f"dongle_lid{sfx}.stl"))      # print face-down
    return p


def plan(L, path):
    """Top view of where everything sits, to scale (matplotlib)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle, Circle, FancyBboxPatch, Polygon
    ix, iy, iz = L["inner"]
    ox, oy, oz = L["outer"]
    fig, ax = plt.subplots(figsize=(ox / 7 + 1.2, oy / 7 + 1.6), dpi=200)
    ax.add_patch(FancyBboxPatch((-ox / 2 + C.CORNER_R, -oy / 2 + C.CORNER_R), ox - 2 * C.CORNER_R, oy - 2 * C.CORNER_R,
                                boxstyle=f"round,pad={C.CORNER_R}", fc="#dfe6ee", ec="#33455c", lw=1.2))
    ax.add_patch(Rectangle((-ix / 2, -iy / 2), ix, iy, fc="white", ec="#33455c", lw=0.8))
    def box(r, fc, label, **kw):
        ax.add_patch(Rectangle((r[0], r[1]), r[2] - r[0], r[3] - r[1], fc=fc, ec="#222", lw=0.7, **kw))
        if label:
            ax.text((r[0] + r[2]) / 2, (r[1] + r[3]) / 2, label, ha="center", va="center", fontsize=6)
    for r in L["rails"]:
        box(r, "#b9c4d2", "")
    box(L["board"], "#9fd3a8", "")
    ax.text(L["board"][2] - 6.5, 0, "XIAO\nESP32-C5", ha="center", va="center", fontsize=6)
    box(L["shell"], "#c9ced6", "")
    box(L["pad"], "#5b7fb5", "", alpha=0.75)             # under the lid
    xa, xb = L["ribs_x"]
    for s in (-1, 1):
        y0, y1 = sorted((s * (iy / 2 - C.CLR), s * (iy / 2 - C.CLR - 1.2)))
        box((xa, y0, xb, y1), "#5b7fb5", "", alpha=0.75)
        for x in L["crush_x"]:
            ax.add_patch(Polygon([(x - 0.5, s * iy / 2), (x + 0.5, s * iy / 2), (x, s * L["crush_tip_y"])], fc="#111", ec="none"))
    box(L["coil"], "#f6eccb", "pigtail cable,\ncoiled", ls="--")
    box(L["sma_body"], "#d9a35b", "")
    box(L["sma_nut"], "#b5802f", "")
    ax.text(L["sma_body"][0] + 3.5, 0, "SMA", ha="center", va="center", fontsize=6)
    ax.add_patch(Rectangle((ix / 2, -C.SMA_HOLE / 2), C.WALL, C.SMA_HOLE, fc="#c1121f", ec="none"))
    for (x, y) in L["bosses"]:
        ax.add_patch(Circle((x, y), C.BOSS_R, fc="#c1121f", ec="none"))      # red, as in layout.py's plans
        if not (L.get("snap") or L.get("slide")):
            ax.add_patch(Circle((x, y), C.PILOT_D / 2, fc="white", ec="none"))
    if L.get("slide"):                                                        # pockets (wall), tongues (lid), latch
        yt, yb = L["dove"]
        for s in (-1, 1):
            for a, b in L["pockets"]:
                ax.add_patch(Rectangle((a, yt if s > 0 else -yb), b - a, yb - yt, fc="#c1121f", ec="none"))
            for x in L["tongues"]:
                ax.add_patch(Rectangle((x, yt if s > 0 else -yb), SLIDE, yb - yt, fc="#5b7fb5", ec="#222", lw=0.4))
        x0, x1 = L["latch"]
        ax.add_patch(Rectangle((x0, -LATCH_W / 2), x1 - x0, LATCH_W, fc="none", ec="#5b7fb5", lw=0.9))
        ax.add_patch(Rectangle((L["catch_x"] - 0.8, -LATCH_W / 2), 0.8, LATCH_W, fc="#5b7fb5", ec="none"))
        ax.plot([L["cap_x"]] * 2, [-oy / 2, oy / 2], color="#33455c", lw=0.6, ls=":")
    for x, sdir in L.get("arms", []):                                         # snap arms (lid) + wall windows
        y0 = sdir * (iy / 2 - ARM_GAP) - (ARM_T if sdir > 0 else 0)
        ax.add_patch(Rectangle((x, y0), ARM_W, ARM_T, fc="#7b8ca3", ec="#222", lw=0.5))
        ax.add_patch(Rectangle((x - 0.3, sdir * iy / 2 if sdir > 0 else -iy / 2 - C.WALL), ARM_W + 0.6, C.WALL,
                               fc="#c1121f", ec="none"))
    ax.add_patch(Rectangle((-ix / 2 - C.WALL, -C.USB[0] / 2), C.WALL, C.USB[0], fc="#c1121f", ec="none"))
    ax.text(-ox / 2 - 1.0, 0, "USB-C", ha="right", va="center", fontsize=6, color="#c1121f")
    kind = ", snap-fit lid (--snap)" if L.get("snap") else ", sliding lid (--slide)" if L.get("slide") else ""
    more = (" Grey: snap arms, red: their wall windows." if L.get("snap") else
            "\nBlue on the walls: lid tongues (closed). Red: the pockets they drop through, 3 mm back. "
            "Outline: the latch tongue, its tooth at the tip." if L.get("slide") else "")
    ax.set_title(f"Dongle case{kind}: {ox:g} x {oy:g} x {oz:g} mm outside. "
                 f"Blue: lid ribs and pad that hold the board down. Black: crush ribs on the side walls.{more}", fontsize=6)
    ax.set_xlim(-ox / 2 - 9, ox / 2 + 3); ax.set_ylim(-oy / 2 - 2, oy / 2 + 2)
    ax.set_aspect("equal"); ax.axis("off")
    fig.savefig(path, bbox_inches="tight"); plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fit", type=float, default=FIT, help="plain gap between board and side wall, mm a side")
    ap.add_argument("--squeeze", type=float, default=SQUEEZE,
                    help="how far the crush ribs and lid beads stand into the board, mm (0 = just touching)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--snap", action="store_true", help="snap-fit lid instead of screws (_snap files)")
    ap.add_argument("--slide", action="store_true", help="sliding lid instead of screws, for PLA (_slide files)")
    ap.add_argument("--slide-gap", type=float, default=SLIDE_GAP,
                    help="--slide: room the lid has to slide, mm (default 0.15; more if it binds)")
    ap.add_argument("--check", action="store_true", help="check the layouts and exit (all three lids)")
    a = ap.parse_args()
    if a.snap and a.slide:
        ap.error("--snap or --slide, not both")
    bad = 0
    for sn, sl in (((False, False), (True, False), (False, True)) if a.check else ((a.snap, a.slide),)):
        L = layout(a.fit, a.squeeze, sn, sl, a.slide_gap)
        probs = check(L)
        o = L["outer"]
        print(f"dongle{' --snap' if sn else ' --slide' if sl else '':8s} {o[0]:g} x {o[1]:g} x {o[2]:g} mm  "
              f"{'OK' if not probs else str(len(probs)) + ' problem(s)'}")
        for pr in probs:
            print("    " + pr)
        bad += len(probs)
    if a.check or bad:
        sys.exit(1 if bad else 0)
    p = export(Path(a.out), a.fit, a.squeeze, a.snap, a.slide, a.slide_gap)
    if Path(a.out) == OUT:
        plan(p["layout"], PLAN / f"dongle_layout{suffix(p['layout'])}.png")
