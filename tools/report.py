"""
report.py - a one-file summary of a trip or sweep (spy report), and public-records request drafts
(spy request).

The report is PRIVATE by default: it has exact positions, times, MACs and your route. redact=True drops
the route, the device id and every identifier, rounds positions to 4 decimals and dates to months.
It is self-contained HTML (inline CSS + SVG, no scripts, no map tiles, nothing fetched when opened).

Sites are repeat detections of fixed equipment grouped by exporters.clusters; everything else that is not
a status record is listed as an event. Wording follows docs/LIMITATIONS.md: leads, not proof; approximate.
"""
import datetime as dt
import math
from html import escape
from pathlib import Path
from string import Template

import exporters
import ssdf

FIXED = sorted(ssdf.PUBLIC_ALLOWED | {"CAMERA"})          # equipment that stays put: grouped into sites
TEMPLATES = Path(__file__).resolve().parent.parent / "docs" / "templates"
COLORS = {"FLOCK": "#c62828", "ALPR": "#e65100", "ACOUSTIC": "#6a1b9a", "CRIME_CENTER": "#283593",
          "ROADSIDE": "#00695c", "CAMERA": "#546e7a"}
TIERS = ["alert", "follow", "sensor", "listed", "weak"]
MAX_EVENTS = 300

LIMITS = [
    "Every entry is a lead, not proof. Detections come from radio signatures and can be false positives; "
    "confirm by looking before relying on one.",
    "Positions are where the detector was when it heard the device, usually within about 100 m of the "
    "equipment. They are not the equipment's exact location.",
    "Not detected at all: wired cameras, cellular-only devices and drones without Remote ID. Something "
    "missing from this report may still be there.",
    "Alert thresholds have not been calibrated in the field.",
]
RAYHUNTER_LIMIT = ("Cell-site simulator warnings come from a separate Rayhunter hotspot and are a proof of "
                   "concept: treat them as a reason to look closer, nothing more.")


def find_sites(recs, radius=100, min_hits=1):
    """Numbered sites, in a stable order so `spy request --site N` matches the report."""
    cl = exporters.clusters([r for r in recs if ssdf.is_detection(r)], FIXED, radius, min_hits)
    cl.sort(key=lambda c: (c["first"], c["category"], c["lat"], c["lon"]))
    for i, c in enumerate(cl, 1):
        c["n"] = i
    return cl


def _month(iso):
    return dt.date(int(iso[:4]), int(iso[5:7]), 1).strftime("%B %Y")


def _span(c, months):
    a, b = (_month(c["first"]), _month(c["last"])) if months else (c["first"][:10], c["last"][:10])
    return a if a == b else f"{a} to {b}"


def _legs(recs, gap_s=600):
    """The route as separate lines: a new one per device and after any gap over gap_s seconds."""
    legs, last = [], None
    for r in sorted((r for r in recs if ssdf.latlon(r) and r.get("time")),
                    key=lambda r: (r["device"]["id"], r["time"], r["seq"])):
        try:
            t = dt.datetime.fromisoformat(r["time"].replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        if last is None or last[0] != r["device"]["id"] or t - last[1] > gap_s:
            legs.append([])
        legs[-1].append(ssdf.latlon(r))
        last = (r["device"]["id"], t)
    return legs


def _svg_map(sites, track_legs, w=720, h=420, pad=28):
    pts = [(s["lat"], s["lon"]) for s in sites] + [p for leg in track_legs for p in leg]
    if not pts:
        return ""
    la0, la1 = min(p[0] for p in pts), max(p[0] for p in pts)
    lo0, lo1 = min(p[1] for p in pts), max(p[1] for p in pts)
    k = math.cos(math.radians((la0 + la1) / 2)) or 1e-6
    span_x, span_y = max((lo1 - lo0) * k, 1e-4), max(la1 - la0, 1e-4)      # degrees of latitude
    scale = min((w - 2 * pad) / span_x, (h - 2 * pad) / span_y)
    ox, oy = (w - span_x * scale) / 2, (h - span_y * scale) / 2

    def xy(lat, lon):
        return round(ox + (lon - lo0) * k * scale, 1), round(h - oy - (lat - la0) * scale, 1)

    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Sketch map of sites and route">',
           f'<rect width="{w}" height="{h}" fill="#f6f7f8" stroke="#cfd4d8"/>']
    for leg in track_legs:
        if len(leg) > 1:
            out.append('<polyline fill="none" stroke="#90a4ae" stroke-width="1.5" points="' +
                       " ".join("%s,%s" % xy(*p) for p in leg) + '"/>')
    for s in sites:
        x, y = xy(s["lat"], s["lon"])
        out.append(f'<circle cx="{x}" cy="{y}" r="9" fill="{COLORS.get(s["category"], "#455a64")}"/>'
                   f'<text x="{x}" y="{y + 3.5}" text-anchor="middle" font-size="10" fill="#fff">{s["n"]}</text>')
    m_per_px = 111000.0 / scale                                             # scale bar: a round length <= 160 px
    bar = next((b for b in (5000, 2000, 1000, 500, 200, 100, 50, 20, 10) if b / m_per_px <= 160), 10)
    bx, by, bl = pad, h - 12, bar / m_per_px
    out.append(f'<path d="M{bx} {by}h{bl:.1f}" stroke="#263238" stroke-width="2"/>'
               f'<text x="{bx + bl + 6:.1f}" y="{by + 4}" font-size="11" fill="#263238">'
               f'{bar if bar < 1000 else bar // 1000} {"m" if bar < 1000 else "km"}</text>'
               f'<text x="{w - pad}" y="{pad - 10}" text-anchor="end" font-size="11" fill="#263238">north is up</text>')
    out.append("</svg>")
    return "".join(out)


def _table(head, rows):
    if not rows:
        return "<p class=none>None.</p>"
    return ("<table><thead><tr>" + "".join(f"<th>{escape(h)}</th>" for h in head) + "</tr></thead><tbody>" +
            "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</tbody></table>")


CSS = """
body{font:14px/1.45 system-ui,Segoe UI,Helvetica,Arial,sans-serif;color:#1c2428;max-width:860px;margin:24px auto;padding:0 16px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px;border-bottom:1px solid #cfd4d8;padding-bottom:4px}
.meta{color:#55626a}.flag{display:inline-block;padding:2px 8px;border-radius:3px;font-weight:600;font-size:12px}
.private{background:#fdecea;color:#8e1b12}.redacted{background:#e8f1ee;color:#12543f}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;padding:4px 8px;border-bottom:1px solid #e3e6e8;vertical-align:top}
th{font-weight:600;color:#55626a}svg{width:100%;height:auto}.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
.none{color:#55626a}li{margin:4px 0}code{font-size:12px}@media print{body{margin:0}h2{break-after:avoid}tr{break-inside:avoid}}
"""


def build(recs, title="Spy Spotter report", redact=False, radius=100, min_hits=1, today=None):
    """-> (html, summary dict)."""
    e = escape
    dets = [r for r in recs if ssdf.is_detection(r) and r.get("category") != "DEVICE"]   # every other device: not in a report
    timed = sorted(r["time"] for r in recs if r.get("time"))
    sites = find_sites(recs, radius, min_hits)
    events = sorted((r for r in dets if r["category"] not in FIXED), key=lambda r: (r.get("time") or "", r["seq"]))
    track = [] if redact else _legs(recs)

    devices = {}
    for r in recs:
        d = r["device"]
        devices[d["id"]] = " ".join(x for x in (d.get("tier"), "firmware " + d["firmware"] if d.get("firmware") else "") if x)
    dev_text = (", ".join(sorted(set(devices.values()))) or "unknown") if redact else \
        ", ".join(f"{i} ({t})" if t else i for i, t in sorted(devices.items()))
    period = "no timestamps" if not timed else (
        _span({"first": timed[0], "last": timed[-1]}, True) if redact else f"{timed[0]} to {timed[-1]}")

    by_cat = {}
    for r in dets:
        row = by_cat.setdefault(r["category"], dict.fromkeys(TIERS, 0) | {"n": 0})
        row["n"] += 1
        t = (r.get("confidence") or {}).get("tier")
        if t in row:
            row[t] += 1
    cat_rows = [[e(ssdf.CATEGORY_TEXT.get(c, c)), row["n"]] + [row[t] or "" for t in TIERS]
                for c, row in sorted(by_cat.items(), key=lambda kv: -kv[1]["n"])]

    dp = 4 if redact else 5
    site_rows = [[f'<span class=dot style="background:{COLORS.get(s["category"], "#455a64")}"></span>{s["n"]}',
                  e(ssdf.CATEGORY_TEXT[s["category"]]) + ", suspected", e("; ".join(s["labels"])),
                  f'{s["lat"]:.{dp}f}, {s["lon"]:.{dp}f}', e(_span(s, redact)), len(s["days"]), s["hits"],
                  "" if s["rssi_max"] is None else f'{s["rssi_max"]} dBm'] +
                 ([] if redact else ["<code>" + e(" ".join(s["macs"][:4])) + ("</code> ..." if len(s["macs"]) > 4
                                                                              else "</code>")])
                 for s in sites]

    ev_head = ["Time (UTC)", "What", "Detail", "Signal"] + ([] if redact else ["Position", "Identifier"])
    ev_rows = []
    for r in events[:MAX_EVENTS]:
        t, ll = r.get("time") or "", ssdf.latlon(r)
        row = [e(t[:7] if redact else t), e(ssdf.CATEGORY_TEXT.get(r["category"], r["category"])),
               e(r.get("label") or ""), "" if ssdf.rssi(r) is None else f"{ssdf.rssi(r)} dBm"]
        if not redact:
            tg = r.get("target") or {}
            ident = " ".join(str(x) for x in (tg.get("mac"), tg.get("ssid"), tg.get("name")) if x)
            row += [f"{ll[0]:.5f}, {ll[1]:.5f}" if ll else "", f"<code>{e(ident)}</code>" if ident else ""]
        ev_rows.append(row)

    limits = LIMITS + ([RAYHUNTER_LIMIT] if "CELL_SITE_SIMULATOR" in by_cat else [])
    flag = ('<span class="flag redacted">Redacted: no route, no identifiers, positions rounded, dates by month</span>'
            if redact else
            '<span class="flag private">PRIVATE: shows where you were, exact times and device identifiers</span>')
    svg = _svg_map(sites, track)
    html = "".join([
        "<!doctype html><html lang=en><head><meta charset=utf-8>",
        '<meta name=viewport content="width=device-width,initial-scale=1">',
        f"<title>{e(title)}</title><style>{CSS}</style></head><body>",
        f"<h1>{e(title)}</h1><p class=meta>Generated {today or dt.date.today().isoformat()} &middot; "
        f"Detector: {e(dev_text)} &middot; Period: {e(period)}</p><p>{flag}</p>",
        f"<p>{len(recs)} records: {len(dets)} detections, {len(sites)} suspected fixed sites, "
        f"{len(events)} other events.</p>",
        "<h2>Detections by kind</h2>", _table(["Kind", "Records"] + [t.capitalize() for t in TIERS], cat_rows),
        "<h2>Suspected fixed sites</h2>",
        (f"<figure style='margin:0 0 12px'>{svg}<figcaption class=meta>Numbered dots are the sites below"
         f"{'' if redact else '; the grey line is the route'}. No base map: plot the coordinates to see streets."
         "</figcaption></figure>") if svg and sites else "",
        _table(["#", "Kind", "Matched signature", "Approx. position", "Seen", "Days", "Detections", "Strongest"]
               + ([] if redact else ["Identifiers"]), site_rows),
        "<h2>Other events</h2>", _table(ev_head, ev_rows),
        f"<p class=meta>Showing the first {MAX_EVENTS} of {len(events)}.</p>" if len(events) > MAX_EVENTS else "",
        "<h2>How to read this</h2><ul>", "".join(f"<li>{e(x)}</li>" for x in limits), "</ul>",
        "</body></html>"])
    return html, {"records": len(recs), "detections": len(dets), "sites": len(sites), "events": len(events)}


def to_pdf(html_path, pdf_path):
    from playwright.sync_api import sync_playwright      # pip install playwright && playwright install chromium
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(Path(html_path).resolve().as_uri(), wait_until="load")
        pg.pdf(path=str(pdf_path), format="Letter", print_background=True,
               margin={"top": "14mm", "bottom": "14mm", "left": "12mm", "right": "12mm"})
        b.close()


# ======================================================================== public-records request drafts
REQUEST_DEVICE = {     # how a request describes the equipment: what it appears to be, never a certainty
    "FLOCK": "an automated license plate reader (its radio signature matches Flock equipment)",
    "ALPR": "an automated license plate reader",
    "ACOUSTIC": "an acoustic gunshot detection sensor",
    "CRIME_CENTER": "real-time crime center equipment",
    "ROADSIDE": "a roadside vehicle-tracking sensor",
    "CAMERA": "a surveillance camera",
}


def template_for(state=None, folder=TEMPLATES):
    """(path, exact): the state's template if there is one, else the generic one."""
    if state:
        p = Path(folder) / f"records_request_{state.lower()}.md"
        if p.exists():
            return p, True
    return Path(folder) / "records_request.md", not state


def fill_request(site, agency, requester="", state=None, folder=TEMPLATES, today=None):
    path, _ = template_for(state, folder)
    text = path.read_text(encoding="utf-8")
    if text.startswith("<!--"):                          # the template's own note to maintainers
        text = text[text.index("-->") + 3:].lstrip()
    return Template(text).substitute(
        date=(today or dt.date.today()).strftime("%B %d, %Y").replace(" 0", " "),
        agency=agency, requester=requester or "[YOUR NAME AND CONTACT DETAILS]",
        device=REQUEST_DEVICE[site["category"]],
        where=f"latitude {site['lat']:.4f}, longitude {site['lon']:.4f}",
        seen=_span(site, True))
