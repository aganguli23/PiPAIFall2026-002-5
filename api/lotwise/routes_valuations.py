from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from . import auth, db, engines, referrals
from .reports import build_pdf
from .routes_intake import store_devsite

router = APIRouter(prefix="/api/valuations", tags=["valuations"])

PARTNER_TYPES = ["listing_broker", "appraiser", "valuation_firm", "attorney", "surveyor", "photographer", "expediter",
                 "zoning_consultant"]


def _valuation(vid: int, user: dict) -> dict:
    v = db.one("SELECT * FROM valuations WHERE id = %s AND (user_id = %s OR %s)", (vid, user["id"], user["role"] == "admin"))
    if not v:
        raise HTTPException(404, "Valuation not found")
    return v


def _comps(vid: int) -> list[dict]:
    return db.all("""SELECT vc.*, s.sale_date, s.primary_bbl, s.zonedist1, s.sale_price, s.price_per_bsf, s.bsf, s.lat, s.lon,
                            s.nta_code, s.borough_name, s.lotfront, s.first_permit_date, s.permit_types, s.bldgclass_at_sale,
                            s.lots_in_sale, s.land_sf
                     FROM valuation_comps vc JOIN dev_site_sales s USING (sale_id)
                     WHERE vc.valuation_id = %s ORDER BY vc.rank""", (vid,))


def _siblings(v: dict) -> list[dict]:
    """The latest valuation per structure from the same intake: the tabs on the results page."""
    if not v.get("intake_session_id"):
        return [{"id": v["id"], "structure": v["structure"], "value": v["value"], "value_low": v["value_low"], "value_high": v["value_high"],
                 "confidence": v["confidence"], "unit": (v["explanation"] or {}).get("unit", "total")}]
    rows = db.all("""SELECT DISTINCT ON (coalesce(structure, engine)) id, structure, engine, value, value_low, value_high, confidence,
                            explanation->>'unit' unit, explanation->>'quantity_sf' quantity_sf
                     FROM valuations WHERE intake_session_id = %s AND user_id IS NOT DISTINCT FROM %s
                     ORDER BY coalesce(structure, engine), id DESC""", (v["intake_session_id"], v["user_id"]))
    order = {"fee": 0, "air_rights": 1, "ground_lease": 2}
    return sorted(rows, key=lambda r: order.get(r["structure"], 9))


@router.get("")
def mine(user: dict = Depends(auth.current_user)):
    """One row per property (intake): the latest value for each structure."""
    rows = db.all("""SELECT DISTINCT ON (coalesce(intake_session_id, -id), coalesce(structure, engine))
                            id, intake_session_id, engine, structure, value, value_low, value_high, created_at,
                            subject->>'label' AS label, explanation->>'unit' unit, explanation->>'fee_ppbsf' fee_ppbsf
                     FROM valuations WHERE user_id = %s
                     ORDER BY coalesce(intake_session_id, -id), coalesce(structure, engine), id DESC""", (user["id"],))
    return sorted(rows, key=lambda r: r["id"], reverse=True)[:150]


@router.get("/{vid}")
def get(vid: int, user: dict = Depends(auth.current_user)):
    v = _valuation(vid, user)
    return {**v, "comps": _comps(vid), "siblings": _siblings(v)}


def _history_points(v: dict) -> list[dict] | None:
    """Land $/BSF every quarter for the PDF chart (the Value history tab's numbers, cached there)."""
    if v["engine"] != "devsite":
        return None
    try:
        from .routes_seller import history_rows
        return [{"quarter": r["quarter"], "value": r["fee"]["ppbsf"], "low": r["fee"].get("ppbsf_low"), "high": r["fee"].get("ppbsf_high")} for r in history_rows(v)[1] if r.get("fee")]
    except Exception:   # the chart is extra: never fail the report over it
        return None


@router.get("/{vid}/report")
def report(vid: int, user: dict = Depends(auth.current_user)):
    v = _valuation(vid, user)
    pdf, digest = build_pdf(v, _comps(vid), _siblings(v), _history_points(v))
    db.run("INSERT INTO reports (valuation_id, sha256, pdf) VALUES (%s, %s, %s)", (vid, digest, pdf))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="lotwise-valuation-{vid}.pdf"', "X-Report-SHA256": digest})


class Overrides(BaseModel):
    remove: list[str] = []
    add: list[str] = []
    remove_structure: list[int] = []
    restore_structure: list[int] = []
    reason: str | None = None


@router.get("/{vid}/candidates")
def add_candidates(vid: int, user: dict = Depends(auth.current_user)):
    """Nearby development-site sales the seller can add as comps (not already in this valuation)."""
    v = _valuation(vid, user)
    s = v["subject"] or {}
    if v["engine"] != "devsite" or not s.get("lat"):
        return []
    as_of = v["created_at"].date()
    rows = db.all("""SELECT sale_id, sale_date, primary_bbl, zonedist1, sale_price, bsf, price_per_bsf, lat, lon, nta_code, lotfront,
                            bldgclass_at_sale, first_permit_date
                     FROM dev_site_sales WHERE usable_for_model AND NOT ppbsf_outlier AND lat BETWEEN %s AND %s AND lon BETWEEN %s AND %s
                       AND sale_date < %s AND sale_date >= %s - interval '2 years' AND first_permit_date < %s
                       AND coalesce(lotfront, 0) >= 25
                       AND sale_id NOT IN (SELECT sale_id FROM valuation_comps WHERE valuation_id = %s)""",
                  (s["lat"] - 0.04, s["lat"] + 0.04, s["lon"] - 0.05, s["lon"] + 0.05, as_of, as_of, as_of, vid))
    from .property_lookup import haversine_m
    for r in rows:
        r["distance_km"] = round(haversine_m(s["lat"], s["lon"], r["lat"], r["lon"]) / 1000, 2)
    return sorted(rows, key=lambda r: r["distance_km"])[:40]


@router.post("/{vid}/comps")
def override_comps(vid: int, body: Overrides, user: dict = Depends(auth.current_user)):
    """Seller removes/adds comps -> every edit is logged (training labels for the comp picker) -> re-valued as a new
    valuation that remembers its parent and the cumulative edits."""
    v = _valuation(vid, user)
    if v["engine"] != "devsite":
        raise HTTPException(400, "Comps apply to development-site valuations only")
    for sid in body.remove:
        db.run("INSERT INTO comp_overrides (valuation_id, sale_id, action, reason, user_id) VALUES (%s,%s,'remove',%s,%s)",
               (vid, sid, body.reason, user["id"]))
        db.run("UPDATE valuation_comps SET included = false WHERE valuation_id = %s AND sale_id = %s", (vid, sid))
    for sid in body.add:
        db.run("INSERT INTO comp_overrides (valuation_id, sale_id, action, reason, user_id) VALUES (%s,%s,'add',%s,%s)",
               (vid, sid, body.reason, user["id"]))
    prev = (v["explanation"] or {}).get("overrides") or {}
    removed = sorted((set(prev.get("removed", [])) | set(body.remove)) - set(body.add))
    added = sorted((set(prev.get("added", [])) | set(body.add)) - set(body.remove))
    s_removed = sorted((set(prev.get("removed_structure", [])) | set(body.remove_structure)) - set(body.restore_structure))
    ars = (v["inputs"] or {}).get("air_rights_sf")
    r = engines.value_devsite(v["subject"], [v["structure"] or "fee"], exclude_sale_ids=removed, add_sale_ids=added,
                              exclude_structure_ids=s_removed, air_rights_sf=ars if isinstance(ars, (int, float)) else None)[0]
    r["explanation"]["overrides"] = {"parent_id": vid, "removed": removed, "added": added, "removed_structure": s_removed}
    new_id = store_devsite(v["user_id"], v["intake_session_id"], v["inputs"], v["subject"], r)
    return {"ok": True, "valuation_id": new_id, "value": r["value"], "previous_value": float(v["value"] or 0)}


class OptIn(BaseModel):
    partner_types: list[str]


@router.post("/{vid}/referrals")
def referral_optin(vid: int, body: OptIn, user: dict = Depends(auth.current_user)):
    v = _valuation(vid, user)
    types = [t for t in body.partner_types if t in PARTNER_TYPES]
    if not types:
        raise HTTPException(400, "Pick at least one type of professional")
    optin = db.run("INSERT INTO referral_optins (user_id, valuation_id, partner_types) VALUES (%s,%s,%s) RETURNING id",
                   (user["id"], vid, types))
    structures = [x for x in [v["structure"]] if x] or (v["inputs"] or {}).get("sale_structures") or ["fee"]
    matches, version, empty = [], None, []
    for t in types:
        found, version = referrals.match(v["subject"] or {}, structures, t)
        if not found:
            empty.append(t)
        for p in found:
            db.run("INSERT INTO referral_handoffs (optin_id, partner_id, score, reasons) VALUES (%s,%s,%s,%s)",
                   (optin["id"], p["id"], p["score"], p["reasons"]))
            matches.append(p)
    return {"optin_id": optin["id"], "matcher": version, "matches": matches, "no_partners_yet": empty}


@router.get("/meta/partner-types")
def partner_types():
    return PARTNER_TYPES
