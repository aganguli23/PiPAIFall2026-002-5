"""One-slide model summary for the model v2 assignment: v1 (final_simple as submitted) vs v2 (final), same held-out sales,
same random-comps baseline. Reads final/models/eval_v2/slide_eval.json and the structure comps file for the deal counts.

  custom_tools/ppt-workspace/.venv/bin/python lotwise/slides/build_v2_slide.py
  -> lotwise/slides/Lotwise_Model_v2_Summary.pptx and .pdf (LibreOffice render)"""
import json
import subprocess
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Emu, Pt

HERE = Path(__file__).parent
LW = HERE.parent
E = json.load(open(LW / "final" / "models" / "eval_v2" / "slide_eval.json"))
S = json.load(open(LW / "data-structure-comps" / "lotwise_structure_comps_mn_bk_v5.json"))
V1_DEALS = 202                                     # real structure deals in final_simple at submission (161 Manhattan, 41 Brooklyn)
deals = len(S["comps"])
bk = sum(1 for c in S["comps"] if c.get("borough_name") == "Brooklyn")

NAVY, INK, BLUE, MUTED, LINE, PANEL, WHITE = (RGBColor.from_string(x) for x in
                                              ("1F2A44", "222222", "2B6CE6", "5B6478", "C9D1E0", "F3F5F9", "FFFFFF"))
GREEN = RGBColor.from_string("1E8449")
prs = Presentation()
prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
s = prs.slides.add_slide(prs.slide_layouts[6])
IN = 914400


def box(x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE):
    sh = s.shapes.add_shape(shape, Emu(int(x * IN)), Emu(int(y * IN)), Emu(int(w * IN)), Emu(int(h * IN)))
    sh.shadow.inherit = False
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(0.75)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        sh.adjustments[0] = 0.06
    return sh


def text(x, y, w, h, runs, size=12, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, space=4):
    """runs: a string, or a list of paragraphs, each a list of (text, {bold, color, size}) pieces."""
    tb = s.shapes.add_textbox(Emu(int(x * IN)), Emu(int(y * IN)), Emu(int(w * IN)), Emu(int(h * IN)))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Emu(0)
    tf.margin_top = tf.margin_bottom = Emu(0)
    tf.vertical_anchor = anchor
    paras = [[(runs, {})]] if isinstance(runs, str) else runs
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space)
        for t, o in para:
            r = p.add_run()
            r.text = t
            f = r.font
            f.name = "Arial"
            f.size = Pt(o.get("size", size))
            f.bold = o.get("bold", bold)
            f.color.rgb = o.get("color", color)
    return tb


M, V1, V2 = E["models"]["random"], E["models"]["v1"], E["models"]["v2"]
T = E["tests"]["v2_vs_v1"]
k = lambda v: f"${v / 1000:,.0f}K"  # noqa: E731

# ================================================================ slide 1: submission overview (links, App V1 vs App V2, features)
text(0.45, 0.3, 12.4, 0.6, "Lotwise: App V1 vs App V2", size=28, color=NAVY, bold=True)
text(0.45, 0.92, 12.4, 0.35, "What NYC development site sellers can get for their lot: land sale, ground lease or air rights. "
     "Team Lotwise: Dev, Ali, Mukund", size=13, color=MUTED)
L1 = 0.45
box(L1, 1.45, 5.75, 2.55, fill=PANEL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
B1 = lambda h, t: [(h, {"bold": True}), (t, {})]  # noqa: E731
text(L1 + 0.2, 1.58, 5.4, 2.35, [
    [("Submission links", {"bold": True, "color": NAVY, "size": 14})],
    B1("Live app (App V2): ", "https://35.211.113.29/lotwise/"),
    B1("Same endpoint as App V1: ", "POST /lotwise/api/value, same request and response, now model V2"),
    B1("Code: ", "github.com/aganguli23/PiPAIFall2026-002-5 (App V2 on main, App V1 on branch app-v1)"),
    B1("Data and models: ", "github.com/aganguli23/lotwise-data-models"),
    B1("App V1: ", "its Railway URL went offline when the trial ended Dec 6. It runs unchanged at /lotwise-simple/"),
], size=10.5, space=5)
box(L1, 4.15, 5.75, 2.3, fill=PANEL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
text(L1 + 0.2, 4.28, 5.4, 2.1, [
    [("App V2 for sellers, in the order they see it", {"bold": True, "color": NAVY, "size": 14})],
    B1("1. Value your site: ", "address or BBL, optional asking prices, 10 examples, no sign-in"),
    B1("2. Your options: ", "land sale, ground lease, air rights side by side, each with an asking-price verdict"),
    B1("3. Value history: ", "the lot's value every quarter since 2019, asking price on the chart"),
    B1("4. Get a professional opinion: ", "brokers who just sold 3 similar sites, matched appraisers and environmental firms"),
    B1("5. Why: ", "the math step by step, comps on a map you can edit, nearby deals, PDF report"),
], size=10.5, space=4)
R1, cw1, rh1 = 6.5, [1.55, 2.05, 2.25], 0.5
rows1 = [("", "App V1", "App V2"),
         ("Where it runs", "Railway (offline), now /lotwise-simple/", "/lotwise/ on the same server"),
         ("Lots it values", "Only lots with a past development sale", "Any NYC lot, by address or BBL"),
         ("Comp picker", "k-means segments + linear regression, 13 traits", "Appraiser's score + CatBoost correction, 58 traits"),
         ("Multiples", "Linear regression, hard caps", "BYM2 spatial model, no caps"),
         ("Real deals", f"{V1_DEALS}", f"{deals} (893 new ACRIS documents read)"),
         ("Typical miss on land $/BSF", f"{V1['median_abs_pct_err']:.1f}%", f"{V2['median_abs_pct_err']:.1f}% (random comps {M['median_abs_pct_err']:.1f}%)"),
         ("Typical dollar miss", k(V1["median_dollar_miss"]), k(V2["median_dollar_miss"])),
         ("Seller features", "Value a lot, asking-price verdict", "The five on the left")]
for i, row in enumerate(rows1):
    x = R1
    for j, cell in enumerate(row):
        head = i == 0
        sh = box(x, 1.45 + i * rh1, cw1[j], rh1, fill=NAVY if head else (PANEL if i % 2 == 0 else WHITE), line=LINE)
        tf = sh.text_frame
        tf.word_wrap = True
        tf.margin_left, tf.margin_right, tf.vertical_anchor = Emu(int(0.08 * IN)), Emu(int(0.05 * IN)), MSO_ANCHOR.MIDDLE
        r = tf.paragraphs[0].add_run()
        r.text = cell
        r.font.name, r.font.size, r.font.bold = "Arial", Pt(9.5), head or j == 0
        r.font.color.rgb = WHITE if head else (NAVY if j == 2 else INK)
        x += cw1[j]
text(R1, 1.45 + len(rows1) * rh1 + 0.08, 5.85, 0.3, "Accuracy on the same 1,007 held-out sales. Details and tests on the next slide.",
     size=9, color=MUTED)
text(0.45, 6.72, 6, 0.25, "Lotwise", size=10, color=MUTED)
text(11.9, 6.72, 0.9, 0.25, "1", size=10, color=MUTED, align=PP_ALIGN.RIGHT)

# ================================================================ slide 2: the model, v1 vs v2
s = prs.slides.add_slide(prs.slide_layouts[6])

# ---------------------------------------------------------------- title
text(0.45, 0.3, 12.4, 0.6, "App V1 vs App V2: a better comp picker and more deals, same test", size=26, color=NAVY, bold=True)
text(0.45, 0.88, 12.4, 0.4, f"App V1 = final_simple as submitted. App V2 = final, serving the same /api/value endpoint. Both trained on sales "
     f"before Dec 13 2024 and tested on the {E['n']:,} development site sales after it that both can value.", size=12, color=MUTED)

# ---------------------------------------------------------------- left: what changed
L, TOP = 0.45, 1.5
text(L, TOP, 6.1, 0.35, "What changed", size=15, color=NAVY, bold=True)
B = lambda h, t: [(h, {"bold": True}), (t, {})]  # noqa: E731
text(L, TOP + 0.42, 6.1, 3.6, [
    B("Different model family. ", "v1 grouped lots with k-means, then a linear regression on 13 comp traits picked the 5 comps. "
      "v2 starts from an appraiser's similarity score and a CatBoost ranker corrects it using 58 traits: the lot's full profile, "
      "permit timing, foot traffic and transit."),
    B("More data. ", f"We read all 893 new ACRIS documents (Brooklyn, 2015 on). Real deals behind the multiples: "
      f"{V1_DEALS} in v1, {deals} in v2 ({bk} in Brooklyn). With them the ground lease model now beats the plain 4% default "
      "in leave-one-out tests (0.62 vs 0.64 log error), which it did not before."),
    B("Better multiples. ", "v1 fit air rights and ground lease multiples with a capped linear regression. v2 uses a BYM2 "
      "spatial model that borrows strength from neighboring areas, with no hard caps."),
    B("More of the city. ", "v1 could only value lots that had a past development sale. v2 values any lot and replays its value "
      "every quarter since 2019."),
], size=11, space=7)

# ---------------------------------------------------------------- right: the scorecard
R, W = 6.95, 5.85
rows = [("", "Random", "App V1", "App V2"),
        ("Typical miss on land $/BSF", f"{M['median_abs_pct_err']:.1f}%", f"{V1['median_abs_pct_err']:.1f}%", f"{V2['median_abs_pct_err']:.1f}%"),
        ("Within 25% of the sale price", f"{M['within_25pct']:.0f}%", f"{V1['within_25pct']:.0f}%", f"{V2['within_25pct']:.0f}%"),
        ("R² of log $/BSF", f"{M['r2_log']:.2f}", f"{V1['r2_log']:.2f}", f"{V2['r2_log']:.2f}"),
        ("Typical dollar miss per site", k(M["median_dollar_miss"]), k(V1["median_dollar_miss"]), k(V2["median_dollar_miss"]))]
cw = [2.6, 1.25, 1.0, 1.0]
rh = 0.42
for i, row in enumerate(rows):
    x = R
    for j, cell in enumerate(row):
        head = i == 0
        sh = box(x, TOP + i * rh, cw[j], rh, fill=NAVY if head else (PANEL if i % 2 == 0 else WHITE), line=LINE)
        tf = sh.text_frame
        tf.margin_left, tf.margin_right, tf.vertical_anchor = Emu(int(0.1 * IN)), Emu(int(0.05 * IN)), MSO_ANCHOR.MIDDLE
        r = tf.paragraphs[0].add_run()
        r.text = cell if j or not head else f"{E['n']:,} test sales"
        r.font.name, r.font.size, r.font.bold = "Arial", Pt(11), head or j == 3
        r.font.color.rgb = WHITE if head else (NAVY if j == 3 else INK)
        x += cw[j]

y = TOP + len(rows) * rh + 0.22
box(R, y, W, 0.95, fill=PANEL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
text(R + 0.2, y + 0.1, 2.1, 0.75, "p < 0.0001", size=24, color=BLUE, bold=True, anchor=MSO_ANCHOR.MIDDLE)
text(R + 2.25, y + 0.14, W - 2.4, 0.75,
     f"chance v2 beats v1 by luck (paired test, p = {T['wilcoxon_p']:.6f}). v2 is closer to the sale price on "
     f"{T['share_closer_pct']:.0f}% of sales. Both beat random comps.", size=10.5, color=INK, anchor=MSO_ANCHOR.MIDDLE)

# ---------------------------------------------------------------- bottom: user terms and retraining
y2 = 4.82
box(L, y2, 6.1, 1.62, fill=PANEL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
text(L + 0.2, y2 + 0.15, 5.7, 1.5, [
    [("What it means for a seller", {"bold": True, "color": NAVY, "size": 14})],
    [(f"On the median test site (sale price ${E['median_sale_price'] / 1e6:.2f}M), v2's typical miss is {k(V2['median_dollar_miss'])}, "
      f"down from {k(V1['median_dollar_miss'])} with v1 and {k(M['median_dollar_miss'])} with random comps. Each valuation is "
      f"{k(T['dollar_saved_per_valuation_median'])} closer than v1's at the median, so a seller is less likely to list too low "
      "or chase a price that sits. Time: under 5 seconds for all three options with comps, against the days a broker opinion "
      "of value usually takes. In practice, sellers start from a price much closer to what the market will pay, so they "
      "leave less money on the table, sit unsold less often, and walk into broker talks with a better ability to judge "
      "valuation quality and choose the right professional.", {})],
], size=10, space=4)
box(R, y2, W, 1.62, fill=PANEL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
d2 = E["drift_v2"]
text(R + 0.2, y2 + 0.15, W - 0.4, 1.5, [
    [("How often to retrain", {"bold": True, "color": NAVY, "size": 14})],
    [(f"v2's error did not grow over the 21 months after training ({d2['pct_points_per_year']:+.1f} points a year, p = "
      f"{d2['p']:.2f}). So: load new city sales monthly (comps refresh on their own), check drift every quarter, retrain the "
      "picker once a year or when the typical miss rises 3 points, and refit the multiples after each new batch of deals.", {})],
], size=10.5, space=5)

text(0.45, 6.72, 6, 0.25, "Lotwise", size=10, color=MUTED)
text(11.9, 6.72, 0.9, 0.25, "2", size=10, color=MUTED, align=PP_ALIGN.RIGHT)
text(0.45, 6.5, 12.4, 0.2, "Typical miss: median gap between the estimate and the sale price. Dollar miss: that gap times the "
     "site's buildable SF. Random comps: 5 eligible comps drawn at random, 20 draws per sale.", size=8.5, color=MUTED)

# ================================================================ slide 3: Xs and Ys of the comp picker (steps 1 and 2), the rest below
s = prs.slides.add_slide(prs.slide_layouts[6])
text(0.45, 0.28, 12.4, 0.6, "The Xs and Ys of the comp picker, App V1 vs App V2", size=24, color=NAVY, bold=True)
text(0.45, 0.8, 12.4, 0.35, "Picking the right 5 comparable sales is what sets the land value, so this is where the two apps differ most. "
     "X = what a model looks at, grouped by kind. Y = what it learns to predict.", size=11.5, color=MUTED)
cw = [1.85, 2.6, 2.6, 2.0, 3.35]
X0, Y0 = 0.45, 1.3
def cell(x, y, w, h, t, fill, color=INK, bold=False, size=8.5, align=PP_ALIGN.LEFT):
    sh = box(x, y, w, h, fill=fill, line=LINE)
    tf = sh.text_frame
    tf.word_wrap = True
    tf.margin_left, tf.margin_right, tf.vertical_anchor = Emu(int(0.07 * IN)), Emu(int(0.05 * IN)), MSO_ANCHOR.MIDDLE
    tf.paragraphs[0].alignment = align
    r = tf.paragraphs[0].add_run()
    r.text = t
    r.font.name, r.font.size, r.font.bold, r.font.color.rgb = "Arial", Pt(size), bold, color
# group header and model header rows
cell(X0, Y0, cw[0], 0.3, "", NAVY)
cell(X0 + cw[0], Y0, cw[1] + cw[2], 0.3, "App V1", NAVY, WHITE, True, 11, PP_ALIGN.CENTER)
cell(X0 + sum(cw[:3]), Y0, cw[3] + cw[4], 0.3, "App V2", NAVY, WHITE, True, 11, PP_ALIGN.CENTER)
heads = ["Kind of X", "Step 1. K-means groups lots (28 Xs about the lot)", "Step 2. Regression scores each comp (13 Xs, lot vs comp)",
         "Step 1. Appraiser's score (8 Xs, set by us)", "Step 2. CatBoost corrects the score (58 Xs, lot vs comp)"]
x = X0
for j, h in enumerate(heads):
    cell(x, Y0 + 0.3, cw[j], 0.45, h, RGBColor.from_string("2E4470"), WHITE, True, 8.5, PP_ALIGN.CENTER)
    x += cw[j]
grid = [
    ("Location", "Distance to Midtown and to the nearest job center", "Distance, same neighborhood", "Distance, same neighborhood", "Distance, same neighborhood"),
    ("Time", "", "Years before the valuation, permit lag", "Years before the valuation", "Years before the valuation, permit lag"),
    ("Size and shape", "Lot area, frontage", "Buildable SF ratio, frontage ratio", "Buildable SF ratio", "Buildable SF ratio, frontage ratio"),
    ("Zoning rules", "Residential, commercial, manufacturing and max FAR, zoning family", "FAR gap, same zoning family", "FAR gap, same zoning family",
     "FAR gap, same zoning family, each lot's FAR and inclusionary housing (MIH)"),
    ("Neighborhood market", "Median income, rent and home value, population density, assessed land $/SF", "Neighborhood price level ratio", "",
     "Neighborhood price level ratio"),
    ("Transit and foot traffic", "Nearest subway, subways within 1 km, transit commuters", "Subway distance gap, foot traffic ratio",
     "Subway distance gap, foot traffic ratio", "Subway distance gap, foot traffic ratio"),
    ("What is built around it", "Average floors, high-rise share, built FAR, land use mix", "", "", "(inside the full lot profile)"),
    ("The sale itself", "", "Comp was vacant, lots in the sale", "", "Comp was vacant, lots in the sale"),
    ("Full lot profile", "", "", "", "How alike the two lots are on all 360 public facts (zoning, census, transit, amenities, flood, crime, "
     "land use), as 40 summary gaps plus one overall distance"),
]
y = Y0 + 0.75
for i, row in enumerate(grid):
    h = 0.5 if i == len(grid) - 1 else 0.34
    x = X0
    for j, t in enumerate(row):
        cell(x, y, cw[j], h, t if (t or j == 0) else "-", WHITE if i % 2 else PANEL, NAVY if j == 0 else (MUTED if not t else INK), j == 0)
        x += cw[j]
    y += h
yrow = ("Y (what it learns)", "None. Groups lots into 16 segments, and comps must share the lot's segment",
        "The lot's own sale price per buildable SF", "None. Weights set like an appraiser would",
        "How good each candidate was: how close its $/BSF came to the lot's actual sale price")
x = X0
for j, t in enumerate(yrow):
    cell(x, y, cw[j], 0.5, t, RGBColor.from_string("E3ECFB"), NAVY if j == 0 else INK, True if j == 0 else False, 8.5)
    x += cw[j]
y += 0.5
text(X0, y + 0.06, 12.4, 0.25, "Both apps then take the 5 best-scored comps and weight them by score. App V2 drops the k-means gate, so a good comp "
     "is never ruled out just for being in another segment.", size=9, color=MUTED)
# the rest of the model, compact
yb = 6.1
box(X0, yb, 12.4, 0.56, fill=PANEL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
text(X0 + 0.15, yb + 0.07, 12.1, 0.5, [
    [("After the comps (same idea in both apps): ", {"bold": True, "color": NAVY}),
     ("3. Land value = the comps' weighted $/BSF x buildable SF, no model.  4. Air rights and ground lease multiples: X = lot size, "
      f"FAR, subway, zoning, MIH. Y = each real deal's multiple. App V1 linear regression with caps ({V1_DEALS} deals), App V2 BYM2 "
      f"spatial model, no caps ({deals} deals).  5. Up to 3 nearby real deals: fixed weights in App V1, learned in App V2.", {})]], size=8.5)
text(0.45, 6.75, 6, 0.25, "Lotwise", size=10, color=MUTED)
text(11.9, 6.75, 0.9, 0.25, "3", size=10, color=MUTED, align=PP_ALIGN.RIGHT)

out = HERE / "Lotwise_Model_v2_Summary.pptx"
prs.save(out)
subprocess.run(["/Applications/LibreOffice.app/Contents/MacOS/soffice", "--headless", "--convert-to", "pdf", "--outdir", str(HERE), str(out)],
               check=True, capture_output=True)
print("wrote", out, "and the PDF")
