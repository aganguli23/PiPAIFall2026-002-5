"""PDF valuation report with a plain Lotwise header (fpdf2, small and pure Python).

Covers every sale structure valued for the property (summary table), then this structure in detail: the value and range,
the step-by-step breakdown shown on the results page, the fee comps, the nearby real structure deals, lot facts and notes."""
import hashlib
from datetime import date

from fpdf import FPDF

TAB = {"fee": "Fee sale", "air_rights": "Air rights sale", "ground_lease": "Ground lease (year-1 rent)", "fundamental": "Income property"}


def _money(v) -> str:
    return "-" if v is None else f"${float(v):,.0f}"


def _t(s) -> str:
    return str(s if s is not None else "-").encode("latin-1", "replace").decode("latin-1")


def _step(st: dict) -> str:
    v, u = st.get("value"), st.get("unit")
    if u == "$":
        return _money(v)
    if u == "$/yr":
        return _money(v) + "/yr"
    if u == "SF":
        return f"{float(v or 0):,.0f} SF"
    if u == "x":
        return f"{float(v or 0):.4f}x"
    if u == "%":
        return f"{float(v or 0) * 100:+.1f}%"
    return f"{_money(v)} {str(u or '').lstrip('$')}"


def _table(pdf: FPDF, cols: list[tuple[str, int]], rows: list[list]):
    pdf.set_font("Helvetica", "B", 8)
    for h, w in cols:
        pdf.cell(w, 6, _t(h))
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for r in rows:
        for (h, w), v in zip(cols, r):
            pdf.cell(w, 5, _t(v)[:48])
        pdf.ln()


def _short(v: float) -> str:
    return f"${v / 1e6:.1f}M" if v >= 1e6 else f"${v / 1e3:.0f}K" if v >= 1e3 else f"${v:.0f}"


def _history_chart(pdf: FPDF, pts: list[dict], per_year: bool):
    """The value every quarter since 2019 as a line over its likely range (2026-12-14), like the Value history tab."""
    pts = [p for p in pts if p.get("value")]
    if len(pts) < 2:
        return
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, "How this site's value has moved", new_x="LMARGIN", new_y="NEXT")
    x0, y0, w, h = pdf.l_margin + 16, pdf.get_y() + 2, 160, 48
    if y0 + h + 14 > pdf.h - pdf.b_margin:
        pdf.add_page()
        y0 = pdf.get_y() + 2
    top = max(float(p.get("high") or p["value"]) for p in pts) * 1.05
    X = lambda i: x0 + w * i / (len(pts) - 1)
    Y = lambda v: y0 + h - h * float(v) / top
    pdf.set_font("Helvetica", "", 7)
    pdf.set_draw_color(225, 229, 235)
    for k in range(5):                                       # gridlines with $ labels
        v = top * k / 4
        pdf.line(x0, Y(v), x0 + w, Y(v))
        pdf.text(pdf.l_margin, Y(v) + 1, _short(v) + ("/yr" if per_year and k else ""))
    band = [(X(i), Y(p.get("high") or p["value"])) for i, p in enumerate(pts)] + \
           [(X(i), Y(p.get("low") or p["value"])) for i, p in reversed(list(enumerate(pts)))]
    pdf.set_fill_color(214, 226, 240)
    pdf.polygon(band, style="F")
    pdf.set_draw_color(27, 54, 93)
    pdf.set_line_width(0.6)
    pdf.polyline([(X(i), Y(p["value"])) for i, p in enumerate(pts)])
    pdf.set_line_width(0.2)
    pdf.set_draw_color(0, 0, 0)
    for i, p in enumerate(pts):                              # a label on each year's first quarter
        if p["quarter"].startswith("Q1") or i == 0:
            pdf.text(X(i) - 3, y0 + h + 4, p["quarter"][-4:])
    first, now = pts[0], pts[-1]
    pdf.set_xy(pdf.l_margin, y0 + h + 6)
    pdf.set_font("Helvetica", "", 8)
    pdf.multi_cell(0, 4, _t(f"{first['quarter']}: {_money(first['value'])}   {now['quarter']}: {_money(now['value'])}   "
                            f"({(float(now['value']) / float(first['value']) - 1) * 100:+.0f}%). Line: value. Shaded: likely range. "
                            "Each quarter uses only the sales and deals recorded before it."), new_x="LMARGIN", new_y="NEXT")


def build_pdf(valuation: dict, comps: list[dict], siblings: list[dict] | None = None,
              history: list[dict] | None = None) -> tuple[bytes, str]:
    e = valuation.get("explanation") or {}
    unit = e.get("unit", "total")
    s = valuation.get("subject") or {}
    pdf = FPDF(format="Letter")
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(0, 10, "Lotwise", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, _t(f"Automated valuation report  |  {date.today():%B %d, %Y}  |  Valuation #{valuation['id']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 7, _t(s.get("label") or s.get("address") or "Subject property"), new_x="LMARGIN", new_y="NEXT")

    if siblings and len(siblings) > 1:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, "Summary", new_x="LMARGIN", new_y="NEXT")
        _table(pdf, [("Structure", 70), ("Value", 50)],
               [[TAB.get(x.get("structure") or x.get("engine"), x.get("structure")),
                 _money(x.get("value")) + ("/yr" if x.get("unit") == "per_year" else "")] for x in siblings])
        pdf.ln(2)

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, _t(TAB.get(valuation.get("structure") or valuation.get("engine"), "Valuation")), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 9, _money(valuation.get("value")) + ("/yr" if unit == "per_year" else ""), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    conf = f"  |  confidence {float(valuation['confidence']) * 100:.0f}%" if valuation.get("confidence") is not None else ""
    pdf.cell(0, 6, _t(f"Likely range {_money(valuation.get('value_low'))} to {_money(valuation.get('value_high'))}{conf}"),
             new_x="LMARGIN", new_y="NEXT")

    if valuation["engine"] == "devsite" and e.get("steps"):
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, "How we got here", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for i, st in enumerate(e["steps"], 1):
            pdf.cell(130, 5, _t(f"{i}. {st.get('label')}"))
            pdf.cell(0, 5, _t(_step(st)), new_x="LMARGIN", new_y="NEXT")
    elif valuation["engine"] == "fundamental":
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5, _t(f"Annual net operating income {_money(e.get('noi'))} / cap rate {float(e.get('cap_rate') or 0) * 100:.2f}%"),
                 new_x="LMARGIN", new_y="NEXT")

    if history:
        _history_chart(pdf, history, unit == "per_year")

    included = [c for c in comps if c.get("included", True)]
    if included:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, "Comparable development sites (sold, then a new building or demolition permit was filed)", new_x="LMARGIN", new_y="NEXT")
        _table(pdf, [("Sold", 20), ("Lot", 24), ("Class", 12), ("Permit", 16), ("Front ft", 16), ("BSF", 20), ("Price", 28), ("$/BSF", 20),
                     ("Weight", 14), ("km", 12)],
               [[str(c.get("sale_date")), c.get("primary_bbl"), c.get("bldgclass_at_sale"), c.get("permit_types"),
                 f"{float(c.get('lotfront') or 0):,.0f}", f"{float(c.get('bsf') or 0):,.0f}", _money(c.get("sale_price")),
                 _money(c.get("price_per_bsf")), f"{float(c.get('weight') or 0) * 100:.0f}%", c.get("distance_km")] for c in included[:12]])

    deals = e.get("structure_comps") or []
    if valuation.get("structure") in ("air_rights", "ground_lease"):
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, "Nearby real deals (within 1 mile, 2 years)", new_x="LMARGIN", new_y="NEXT")
        if deals:
            ar = valuation["structure"] == "air_rights"
            _table(pdf, [("Address", 60), ("Date", 22), ("Price" if ar else "Yr-1 rent", 28), ("Rights SF" if ar else "Lot BSF", 22),
                         ("$/SF", 20), ("Weight", 16), ("km", 14)],
                   [[d.get("address"), d.get("deal_date"), _money(d.get("comp_metric_value")), f"{float(d.get('comp_metric_sf') or 0):,.0f}",
                     _money(d.get("metric_per_sf")), f"{float(d.get('weight_share') or 0) * 100:.0f}%", d.get("distance_km")] for d in deals])
        else:
            pdf.set_font("Helvetica", "", 9)
            pdf.cell(0, 5, "None, so the value uses the calibrated neighborhood multiple.", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, "The lot", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for k, v in (("BBL", s.get("bbl")), ("Neighborhood", f"{s.get('nta_name') or '-'} ({s.get('nta_code') or '-'})"), ("Zoning", s.get("zonedist1")),
                 ("Lot area", f"{float(s.get('lotarea') or 0):,.0f} SF"), ("Frontage", f"{float(s.get('lotfront') or 0):,.0f} ft"),
                 ("Max FAR", s.get("max_far")), ("Buildable SF", f"{float(s.get('bsf') or 0):,.0f}")):
        pdf.cell(50, 5, _t(k))
        pdf.cell(0, 5, _t(v), new_x="LMARGIN", new_y="NEXT")
    for w in e.get("warnings") or []:
        pdf.set_font("Helvetica", "", 8)
        pdf.multi_cell(0, 4, _t("Note: " + w), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 4, "This is an automated valuation produced by Lotwise from public records and the inputs you provided. "
                         "It is not an appraisal and should not be relied on as one.")
    data = bytes(pdf.output())
    return data, hashlib.sha256(data).hexdigest()
