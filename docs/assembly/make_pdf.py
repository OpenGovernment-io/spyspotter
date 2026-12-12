"""
Printable PDFs of the assembly guides, with every figure: docs/assembly/pdf/<tier>.pdf

  pip install markdown==3.7 playwright && python -m playwright install chromium
  python docs/assembly/make_pdf.py              # all four
  python docs/assembly/make_pdf.py --tier pro   # one

Docs-only tooling: the guides themselves (docs/assembly/<tier>.md) stay the source. Run
docs/assembly/figures.py and hardware/case/steps.py first if pins or the case changed.
"""
import argparse, re
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
GH = "https://github.com/OpenGovernment-io/spyspotter/blob/main/"
TIERS = {"mini": "Mini", "logger": "Logger", "pro": "Pro", "sweep": "Sweep"}

CSS = """
@page { size: Letter; margin: 16mm 15mm 18mm; }
:root { --ink:#16212b; --muted:#56636e; --rule:#c9d2d9; --tint:#eef2f4; --accent:#0d5c73;
        --warn-bg:#fff3d6; --warn-ink:#4a3000; --warn-rule:#d29c2f; }
* { -webkit-print-color-adjust: exact; print-color-adjust: exact; box-sizing: border-box; }
body { margin:0; color:var(--ink); font: 10.5pt/1.5 "Segoe UI", "Helvetica Neue", Arial, sans-serif; }
h1 { font: 700 26pt/1.1 "Segoe UI Semibold", "Segoe UI", Arial, sans-serif; margin: 0 0 6pt; }
.eyebrow { font: 600 8pt Consolas, monospace; letter-spacing:.12em; text-transform:uppercase; color:var(--accent); }
h2 { font: 700 15pt/1.2 "Segoe UI Semibold", "Segoe UI", Arial, sans-serif; margin: 20pt 0 6pt; padding-top: 6pt;
     border-top: 2px solid var(--ink); break-after: avoid; }
h3 { font: 700 12pt/1.25 "Segoe UI", Arial, sans-serif; margin: 14pt 0 4pt; break-after: avoid; }
h4 { font-weight: 700; margin: 10pt 0 2pt; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
a { color: var(--accent); text-decoration: none; }
code { font: 9pt Consolas, "Courier New", monospace; background: var(--tint); padding: 0 2pt; border-radius: 2pt; overflow-wrap: anywhere; }
pre { background: var(--tint); border: 1px solid var(--rule); border-radius: 3pt; padding: 6pt 8pt; white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; padding: 0; }
blockquote { margin: 8pt 0; padding: 6pt 10pt; border-left: 4px solid var(--rule); color: var(--muted); }
blockquote p { margin: 2pt 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; font-size: 9.5pt; }
th, td { text-align: left; vertical-align: top; padding: 3pt 5pt; border-bottom: 1px solid var(--rule); }
th { font: 600 7.5pt Consolas, monospace; letter-spacing: .08em; text-transform: uppercase; color: var(--muted);
     border-bottom: 1.5px solid var(--ink); }
tr { break-inside: avoid; }
td:first-child { font-weight: 600; }
ol.steps { list-style: none; padding-left: 0; counter-reset: step; }
ol.steps > li { counter-increment: step; position: relative; padding-left: 34pt; margin: 6pt 0; }
ol.steps > li::before { content: ""; position: absolute; left: 0; top: 2pt; width: 10pt; height: 10pt;
                        border: 1.3px solid var(--ink); border-radius: 1.5pt; }
ol.steps > li::after { content: counter(step); position: absolute; left: 15pt; top: 0; font: 700 10pt Consolas, monospace; color: var(--accent); }
li > ul { margin: 3pt 0; }
.warn { background: var(--warn-bg); color: var(--warn-ink); border-left: 4px solid var(--warn-rule); padding: 6pt 9pt; border-radius: 0 3pt 3pt 0; break-inside: avoid; }
figure { margin: 8pt 0 10pt; break-inside: avoid; }
figure img { display: block; max-width: 100%; max-height: 7.2in; height: auto; border: 1px solid var(--rule); border-radius: 3pt; }
li figure img { max-width: 92%; max-height: 4.6in; }
figcaption { font-size: 8.5pt; color: var(--muted); margin-top: 3pt; }
.glance { font: 9pt Consolas, monospace; color: var(--muted); margin: 0 0 10pt; }
"""


def guide_html(tier, plan_dir="../../hardware/case/render/"):
    """(title, body HTML) of one guide; repo links go to GitHub."""
    md = (HERE / f"{tier}.md").read_text(encoding="utf-8")
    md = re.sub(r"(?m)^   (- |  \S)", r"    \1", md)        # Python-Markdown nests lists at 4 spaces
    h = markdown.markdown(md, extensions=["tables", "fenced_code", "sane_lists"])
    h1 = re.search(r"<h1>(.*?)</h1>", h, flags=re.S).group(1)
    h = re.sub(r"<h1>.*?</h1>", "", h, count=1, flags=re.S)
    # images -> captioned figures (file paths relative to docs/assembly)
    h = re.sub(r'<p>\s*<img alt="([^"]*)" src="([^"]+)"\s*/?>\s*</p>',
               r'<figure><img src="\2" alt="\1"><figcaption>\1</figcaption></figure>', h)
    # the case plan drawing is linked in the guide: show it in the PDF too
    def plan(m):
        img = re.search(rf"{tier}_layout[\w]*\.png", m.group(0)).group(0)      # e.g. pro_layout_spk40.png
        return (m.group(0) + f'<figure><img src="{plan_dir}{img}" alt="Plan view">'
                f'<figcaption>Plan view: where each part sits on the floor, the shelf and under the lid, seen from above. '
                f'Red circles are screw posts; red bars are openings in the walls.</figcaption></figure>')
    # only the paragraph that *links* the plan drawing (other mentions are plain text)
    h = re.sub(rf'<p>(?:(?!</p>).)*?href="\.\./\.\./hardware/case/render/{tier}_layout[\w]*\.png"(?:(?!</p>).)*</p>',
               plan, h, count=1, flags=re.S)
    # numbered lists in the test and build sections get tick boxes, numbering continued across stages
    def steps(m):
        t = m.group(0).replace("<ol>", '<ol class="steps">')
        return re.sub(r'<ol start="(\d+)">', lambda k: f'<ol class="steps" start="{k.group(1)}" style="counter-reset: step {int(k.group(1)) - 1}">', t)
    h = re.sub(r"<h2>(4|5)\. .*?(?=<h2>|$)", steps, h, flags=re.S)
    h = re.sub(r"<p><strong>(The MOSFET is a known weak spot.*?)</p>", r'<p class="warn"><strong>\1</p>', h, flags=re.S)
    h = re.sub(r"<p><strong>(Receive-only\..*?)</p>", r'<p class="warn"><strong>\1</p>', h, flags=re.S)
    h = h.replace('href="../../hardware/case/render/', f'href="{plan_dir}') if not plan_dir.startswith("../") else h
    h = h.replace('href="../../', f'href="{GH}').replace('href="../', f'href="{GH}docs/')
    return h1, h


def build_html(tier):
    h1, h = guide_html(tier)
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{h1}</title><style>{CSS}</style></head><body>'
            f'<div class="eyebrow">Spy Spotter · build guide</div><h1>{h1}</h1>{h}</body></html>')


def make(tier, browser):
    out = HERE / "pdf"
    out.mkdir(exist_ok=True)
    tmp = HERE / f".{tier}.pdf.html"            # next to the guide so img/ and ../../ paths resolve
    tmp.write_text(build_html(tier), encoding="utf-8")
    try:
        pg = browser.new_page()
        pg.goto(tmp.as_uri(), wait_until="load")
        pg.pdf(path=str(out / f"spy-spotter-{tier}-assembly.pdf"), format="Letter", print_background=True,
               display_header_footer=True, margin={"top": "16mm", "bottom": "18mm", "left": "15mm", "right": "15mm"},
               header_template="<span></span>",
               footer_template=f'<div style="font:8px Segoe UI,Arial;color:#666;width:100%;padding:0 15mm;display:flex;justify-content:space-between">'
                               f'<span>Spy Spotter {TIERS[tier]}: assembly guide</span>'
                               f'<span>page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>')
        pg.close()
    finally:
        tmp.unlink(missing_ok=True)
    print(out / f"spy-spotter-{tier}-assembly.pdf")


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright      # only the PDFs need a browser
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", choices=list(TIERS))
    a = ap.parse_args()
    with sync_playwright() as p:
        b = p.chromium.launch()
        for t in [a.tier] if a.tier else list(TIERS):
            make(t, b)
        b.close()
