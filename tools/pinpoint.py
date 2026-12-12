"""
pinpoint.py - estimate where a fixed camera is from the signal strength logged as you moved past it.

PRIVATE output: it is built from your own track. Nothing here is published; a public map still goes through
export-public (approximate positions, months).

Every logged sighting of one device (same category + MAC) gives a position (yours) and a signal strength.
The model is log-distance path loss:

    rssi = P1 - 10 * n * log10(d)        d = slant distance in meters (horizontal + mounting height)

P1 (strength at 1 m) is unknown for each device and n (how fast the signal falls off) is fixed (--n, 2.7 is a
middle value for streets). For a guessed camera position, the best P1 is the median of rssi + 10 n log10(d),
so the fit only has to search over the position: a coarse grid over the area, then a finer one around the best
cell. Mismatch is measured in absolute dB (L1), which does not let one faded or reflected sample drag the answer.

The uncertainty radius covers every grid cell whose fit is not clearly worse than the best one (Laplace
likelihood, about a 95 % region for two unknowns). It is a statement about these samples and this model only:
walls, trucks and a camera's antenna pattern can move the real spot further than that.

Known weak spots, reported per site rather than hidden:
  * too few samples: the firmware logs a device at most once a minute, so one drive-by may give 1-3 samples.
    Several passes (on different days is fine) pool together because the device's MAC is the same.
  * a straight pass ("line" geometry): distance along the road is found, but not which side of the road.
  * the best spot is on the edge of the search area: the samples do not surround the camera; the estimate
    is a direction more than a place ("open").
Pure standard library (no numpy), so it runs wherever spy.py runs. Tests: tools/tests/test_pinpoint.py.
"""
import json
import math
from pathlib import Path

import ssdf

DEFAULT_CATEGORIES = sorted(ssdf.PUBLIC_ALLOWED)   # fixed infrastructure: a moving device can't be located like this
N_DEFAULT = 2.7          # path-loss exponent: 2 = open air, 3-4 = built-up
HEIGHT_M = 4.0           # camera above the antenna (pole minus car): keeps d > 0 and log10 sane right under it
MIN_SAMPLES = 4          # 3 unknowns (x, y, P1) need more than 3 to say anything about the fit
MIN_SPREAD_M = 30.0      # samples all from one spot say nothing about direction
MAX_ACC_M = 30.0         # drop fixes worse than this (location.accuracy_m, when the record has one)
MARGIN_M = 250.0         # search this far beyond the samples
LINE_RATIO = 0.15        # minor / major axis of the sample spread below this = a straight pass
R_EARTH = 6371000.0


def _enu(origin, p):
    """(lat, lon) -> meters east, north of origin (flat earth: fine over a few km)."""
    lat0 = math.radians(origin[0])
    return (math.radians(p[1] - origin[1]) * R_EARTH * math.cos(lat0), math.radians(p[0] - origin[0]) * R_EARTH)


def _latlon(origin, xy):
    lat0 = math.radians(origin[0])
    return (origin[0] + math.degrees(xy[1] / R_EARTH), origin[1] + math.degrees(xy[0] / (R_EARTH * math.cos(lat0))))


def _median(v):
    s = sorted(v); k = len(s) // 2
    return s[k] if len(s) % 2 else (s[k - 1] + s[k]) / 2


def cost(samples, x, y, n=N_DEFAULT, h=HEIGHT_M):
    """(L1 mismatch in dB, best P1) for a camera at (x, y). samples: [(x, y, rssi)]."""
    a = [10 * n * math.log10(math.sqrt((sx - x) ** 2 + (sy - y) ** 2 + h * h)) for sx, sy, _ in samples]
    p1 = _median([r + ai for (_, _, r), ai in zip(samples, a)])
    return sum(abs(r - (p1 - ai)) for (_, _, r), ai in zip(samples, a)), p1


def _grid(samples, x0, x1, y0, y1, step, n, h):
    out = []
    nx, ny = max(1, int(round((x1 - x0) / step))), max(1, int(round((y1 - y0) / step)))
    for i in range(nx + 1):
        x = x0 + i * step
        for j in range(ny + 1):
            y = y0 + j * step
            c, p1 = cost(samples, x, y, n, h)
            out.append((c, x, y, p1))
    return out


def _geometry(samples):
    """'line' when the samples lie close to one straight line, else 'area'. Also the spread in meters."""
    mx = sum(s[0] for s in samples) / len(samples); my = sum(s[1] for s in samples) / len(samples)
    sxx = sum((s[0] - mx) ** 2 for s in samples) / len(samples)
    syy = sum((s[1] - my) ** 2 for s in samples) / len(samples)
    sxy = sum((s[0] - mx) * (s[1] - my) for s in samples) / len(samples)
    tr, det = sxx + syy, sxx * syy - sxy * sxy
    disc = math.sqrt(max(0.0, tr * tr / 4 - det))
    major, minor = tr / 2 + disc, max(0.0, tr / 2 - disc)
    spread = 2 * math.sqrt(major)
    return ("line" if major > 0 and math.sqrt(minor / major) < LINE_RATIO else "area"), spread


def fit(samples, n=N_DEFAULT, h=HEIGHT_M, margin=MARGIN_M):
    """Best camera position for samples [(x, y, rssi)] in local meters. Returns a dict with x, y, p1_dbm,
    radius_m, mad_db (typical mismatch per sample), open (best spot on the search edge), geometry, spread_m."""
    xs = [s[0] for s in samples]; ys = [s[1] for s in samples]
    x0, x1, y0, y1 = min(xs) - margin, max(xs) + margin, min(ys) - margin, max(ys) + margin
    coarse = _grid(samples, x0, x1, y0, y1, 10.0, n, h)
    best = min(coarse)
    fine = _grid(samples, best[1] - 15, best[1] + 15, best[2] - 15, best[2] + 15, 1.0, n, h)
    c, bx, by, p1 = min(fine + [best])
    b = max(c / len(samples), 1.0)                  # Laplace scale: mean |mismatch|, at least 1 dB
    near = [(gx, gy) for gc, gx, gy, _ in coarse if (gc - c) / b <= 3.0]   # 2 * dlogL <= 6 ~ 95 % for 2 unknowns
    radius = max([math.hypot(gx - bx, gy - by) for gx, gy in near] + [5.0]) + 5.0   # + half a coarse cell
    edge = any(gx <= x0 + 1e-6 or gx >= x1 - 1e-6 or gy <= y0 + 1e-6 or gy >= y1 - 1e-6 for gx, gy in near)
    geom, spread = _geometry(samples)
    return {"x": bx, "y": by, "p1_dbm": round(p1, 1), "radius_m": round(radius), "mad_db": round(c / len(samples), 1),
            "open": edge, "geometry": geom, "spread_m": round(spread)}


def _usable(r, max_acc):
    if ssdf.latlon(r) is None or ssdf.rssi(r) is None or not ssdf.mac(r):
        return False
    acc = (r.get("location") or {}).get("accuracy_m")
    return acc is None or acc <= max_acc


def pinpoint(recs, categories=DEFAULT_CATEGORIES, n=N_DEFAULT, h=HEIGHT_M, min_samples=MIN_SAMPLES,
           max_acc=MAX_ACC_M):
    """One result per device (category + MAC) seen in the given records. Each has the estimate (lat, lon,
    radius_m...) or, when there is not enough to go on, 'skipped' with the reason. Sorted best first."""
    cats = {c.upper() for c in categories}
    bad = cats - ssdf.PUBLIC_ALLOWED
    if bad:
        raise ValueError(f"pinpoint works on fixed infrastructure only ({sorted(ssdf.PUBLIC_ALLOWED)}), not {sorted(bad)}")
    groups = {}
    for r in recs:
        if r.get("category") in cats and _usable(r, max_acc):
            groups.setdefault((r["category"], ssdf.mac(r)), []).append(r)
    out = []
    for (cat, mac), rows in groups.items():
        pts = [ssdf.latlon(r) for r in rows]
        origin = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        samples = [(*_enu(origin, p), float(ssdf.rssi(r))) for p, r in zip(pts, rows)]
        times = sorted(r["time"] for r in rows if r.get("time"))
        res = {"category": cat, "mac": mac, "label": ssdf.title(rows[0]), "samples": len(samples),
               "days": len({t[:10] for t in times}), "first": times[0] if times else None,
               "last": times[-1] if times else None, "rssi_max": max(s[2] for s in samples)}
        geom, spread = _geometry(samples) if len(samples) > 1 else ("point", 0)
        if len(samples) < min_samples:
            res["skipped"] = f"{len(samples)} sample{'s' * (len(samples) != 1)}, need {min_samples}"
        elif spread < MIN_SPREAD_M:
            res["skipped"] = f"samples only {spread:.0f} m apart, need {MIN_SPREAD_M:.0f}"
        if "skipped" in res:
            strongest = max(range(len(samples)), key=lambda i: samples[i][2])
            res["lat"], res["lon"] = pts[strongest]     # fallback: where it was loudest (what clusters() leans on)
            out.append(res); continue
        f = fit(samples, n, h)
        res["lat"], res["lon"] = _latlon(origin, (f["x"], f["y"]))
        res.update({k: f[k] for k in ("p1_dbm", "radius_m", "mad_db", "open", "geometry", "spread_m")})
        out.append(res)
    out.sort(key=lambda r: ("skipped" in r, r.get("open", False), r.get("radius_m", 1e9)))
    return out


def notes(r):
    """Plain-language caveats for one result."""
    if "skipped" in r:
        return [f"not located: {r['skipped']}; position shown is where it was strongest"]
    out = []
    if r["open"]:
        out.append("open: the samples don't surround it, so this is more a direction than a place")
    if r["geometry"] == "line":
        out.append("straight pass: the side of the road is a guess; pass it from another street")
    if r["mad_db"] > 8:
        out.append(f"noisy: samples miss the model by {r['mad_db']:g} dB on average")
    return out


def to_geojson(results, out, n=N_DEFAULT):
    """PRIVATE GeoJSON: estimated spot per device, with the uncertainty and the caveats. Has MACs and times."""
    feats = []
    for r in results:
        props = {k: r[k] for k in ("category", "label", "mac", "samples", "days", "first", "last", "rssi_max",
                                   "p1_dbm", "radius_m", "mad_db", "geometry", "skipped") if r.get(k) is not None}
        props["notes"] = notes(r)
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
                      "properties": props})
    Path(out).write_text(json.dumps({"type": "FeatureCollection", "private": True,
                                     "model": {"path_loss_n": n, "height_m": HEIGHT_M},
                                     "features": feats}, indent=1), encoding="utf-8")
    return f"{sum('skipped' not in r for r in results)} located, {sum('skipped' in r for r in results)} not"
