"""PDF valuation report with a plain Lotwise header (fpdf2, small and pure Python).

Covers every sale structure valued for the property (summary table), then this structure in detail: the value and range,
the step-by-step breakdown shown on the results page, the fee comps, the nearby real structure deals, lot facts and notes."""
import hashlib
import math
from datetime import date

from fpdf import FPDF

TAB = {"fee": "Fee sale", "air_rights": "Air rights sale (starting point)", "ground_lease": "Ground lease (starting point)", "fundamental": "Income property"}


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


def _history_chart(pdf: FPDF, pts: list[dict]):
    """Land value per buildable SF every quarter as a line over its likely range (2026-12-14), like the Value history tab."""
    pts = [p for p in pts if p.get("value")]
    if len(pts) < 2:
        return
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, "How your land value per buildable SF has moved", new_x="LMARGIN", new_y="NEXT")
    x0, y0, w, h = pdf.l_margin + 16, pdf.get_y() + 2, 160, 48
    if y0 + h + 14 > pdf.h - pdf.b_margin:
        pdf.add_page()
        y0 = pdf.get_y() + 2
    most = max(float(p.get("high") or p["value"]) for p in pts)
    step = next(m * 10 ** e for e in range(0, 9) for m in (1, 2, 2.5, 5) if m * 10 ** e * 5 >= most)      # round gridlines
    lines = math.ceil(most / step)
    top = step * lines
    X = lambda i: x0 + w * i / (len(pts) - 1)  # noqa: E731
    Y = lambda v: y0 + h - h * float(v) / top  # noqa: E731
    pdf.set_font("Helvetica", "", 7)
    pdf.set_draw_color(225, 229, 235)
    for k in range(lines + 1):                                     # gridlines with $ labels
        v = step * k
        pdf.line(x0, Y(v), x0 + w, Y(v))
        pdf.text(pdf.l_margin, Y(v) + 1, f"${v:,.0f}")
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
    pdf.multi_cell(0, 4, _t(f"{first['quarter']}: {_money(first['value'])}/BSF   {now['quarter']}: {_money(now['value'])}/BSF   "
                            f"({(float(now['value']) / float(first['value']) - 1) * 100:+.0f}%). Line: value. Shaded: likely range. "
                            "Each quarter uses only the sales and deals recorded before it, and the model of its time."), new_x="LMARGIN", new_y="NEXT")


def build_pdf(valuation: dict, comps: list[dict], siblings: list[dict] | None = None, history: list[dict] | None = None) -> tuple[bytes, str]:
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

    land = float(e.get("fee_ppbsf") or 0)
    if land and valuation.get("engine") == "devsite":
        bsf = float((valuation.get("subject") or {}).get("bsf") or 0)
        pdf.set_font("Helvetica", "B", 18)
        pdf.cell(0, 10, _t(f"Land value: {_money(land)} per buildable SF"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _t(f"x {bsf:,.0f} buildable SF = {_money(land * bsf)}. This is the number to anchor on: it comes from real sales of similar sites. Ground lease and air rights values "
                                "are worked out from it and depend heavily on the terms, so they are starting points for a negotiation and not prices."), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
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
    lr = e.get("lease_rent")
    if lr:
        pdf.multi_cell(0, 5, _t(f"Total value today of all the rent over the lease. The owner also gets the land back at the end, which is not included. As an example, rent could start "
                                f"near {_money(lr['first_year'])} a year with {lr['years']:g} years, {lr['growth'] * 100:g}% yearly increases and a {lr['rate'] * 100:.1f}% discount rate."),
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
        _history_chart(pdf, history)

    included = [c for c in comps if c.get("included", True)]
    if included:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, "Comparable development sites (new building or demolition permit filed within 2 years after the sale)", new_x="LMARGIN", new_y="NEXT")
        _table(pdf, [("Sold", 20), ("Lot", 24), ("Class", 12), ("Permit", 14), ("Front ft", 14), ("BSF", 17), ("Price", 24), ("$/BSF", 16), ("Adjusted", 18),
                     ("Evid.", 11), ("Weight", 14), ("km", 10)],
               [[str(c.get("sale_date")), c.get("primary_bbl"), c.get("bldgclass_at_sale"), c.get("permit_types"),
                 f"{float(c.get('lotfront') or 0):,.0f}", f"{float(c.get('bsf') or 0):,.0f}", _money(c.get("sale_price")),
                 _money(c.get("price_per_bsf")), _money(c.get("normalized_ppbsf") or c.get("price_per_bsf")), "" if c.get("evidence") is None else c["evidence"], f"{float(c.get('weight') or 0) * 100:.0f}%", c.get("distance_km")] for c in included[:12]])

    deals = e.get("structure_comps") or []
    if valuation.get("structure") in ("air_rights", "ground_lease"):
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, "Nearby real deals (within 1 mile, 2 years)", new_x="LMARGIN", new_y="NEXT")
        if deals:
            ar = valuation["structure"] == "air_rights"
            _table(pdf, [("Address", 60), ("Date", 22), ("Price" if ar else "Lease total", 28), ("Rights SF" if ar else "Lot BSF", 22),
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
