"""Seller endpoints added for model v2 (2026-12-10).

POST /api/value            v1's public endpoint (same request and response as final_simple's /lotwise/api/value), now backed by
                           the v2 model (hand-set score + CatBoost comp picker, BYM2 structure multiples). Also values lots that
                           never had a development-site sale, which v1 could not.
GET  /api/examples         the same 10 example lots v1 shows, with asking prices
GET  /api/bbl?address=     address -> BBL (NYC Planning GeoSearch)
POST /api/valuations/quick the seller app's one-step valuation: address or BBL (+ optional asking prices) -> fee, ground lease
                           and air rights valuations stored like an intake's, so the results page, comps, PDF and history work
GET  /api/valuations/{vid}/professionals
                           who to call: the 3 announced development site sales most like this lot with their brokers, and the 3
                           best fitting appraisal and environmental firms (with this lot's environmental flags and nearby cleanups)
GET  /api/valuations/{vid}/history
                           what the model would have said every quarter from Q1 2019 to today, each quarter using only the
                           sales and deals recorded before it (the multiples are today's model)."""
import json
import math
import re
from datetime import date
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import auth, db, engines, property_lookup as PL
from .engines.devsite import STRUCTURES, covers_structures
from .routes_intake import store_devsite

router = APIRouter(tags=["seller"])
EXAMPLES = json.loads((Path(__file__).parent / "examples.json").read_text())
VERDICT_BAND = 0.15            # asking within +-15% of the estimate is "in line with market" (same rule as v1)
MODEL = "v2: hand-set score + CatBoost comp picker, BYM2 structure multiples"


def verdict(estimate, asking):
    if not asking or not estimate:
        return None
    gap = asking / estimate - 1
    label = "Above market" if gap > VERDICT_BAND else "Below market" if gap < -VERDICT_BAND else "In line with market"
    return {"label": label, "asking": round(asking), "gap_pct": round(gap * 100, 1), "band_pct": round(VERDICT_BAND * 100)}


def money(v):
    try:
        return float(v) if v not in (None, "") and float(v) > 0 else None
    except (TypeError, ValueError):
        return None


def clean_bbl(x) -> str:
    return "".join(ch for ch in str(x or "") if ch.isdigit())


def subject_for(address: str | None, bbl: str | None) -> dict:
    if bbl:
        if len(bbl) != 10:
            raise HTTPException(400, "A BBL has 10 digits: borough (1), block (5), lot (4).")
        s = PL.resolve_subject(None, bbl=bbl)
    elif address and address.strip():
        s = PL.resolve_subject(address.strip())
    else:
        raise HTTPException(400, "Enter an address or a BBL.")
    if not s.get("ok"):
        raise HTTPException(404, s.get("error") or "No tax lot found.")
    if not s.get("bsf"):
        raise HTTPException(422, f"{s.get('label')}: the zoning tables give this lot no buildable SF, so it can't be valued as a development site.")
    return s


# ---------------------------------------------------------------- v1's endpoint, v2 model behind it
class ValueIn(BaseModel):
    bbl: str | None = None
    address: str | None = None
    asking: dict | None = None
    air_rights_sf: float | None = None


@router.get("/api/examples")
def examples():
    return EXAMPLES


@router.get("/api/bbl")
def bbl_for_address(address: str = ""):
    if not address.strip():
        raise HTTPException(400, "Enter an address.")
    try:
        g = PL.geocode(address.strip())
    except Exception:
        raise HTTPException(502, "The address lookup is not responding. Try the BBL instead.")
    if not g or not g.get("bbl"):
        raise HTTPException(404, "No match for that address in New York City.")
    return {"bbl": g["bbl"], "label": g["label"]}


@router.post("/api/value")
def value(body: ValueIn):
    s = subject_for(body.address, clean_bbl(body.bbl) or None)
    asking = {k: money((body.asking or {}).get(k)) for k in STRUCTURES}
    rs = {r["structure"]: r for r in engines.value_devsite(s, list(STRUCTURES), air_rights_sf=money(body.air_rights_sf))}
    fee = rs["fee"]
    out = {"fee": {"ok": True, "land_ppbsf": fee["explanation"]["fee_ppbsf"], "bsf": round(s["bsf"]), "value": fee["value"],
                   "low": fee["value_low"], "high": fee["value_high"], "window_years": fee["explanation"]["window_years"],
                   "verdict": verdict(fee["value"], asking["fee"]), "confidence": fee["confidence"],
                   "comps": [{"sale_id": c["sale_id"], "bbl": c["primary_bbl"], "sale_date": str(c["sale_date"]),
                              "price_per_bsf": round(float(c["price_per_bsf"]), 2), "bsf": round(float(c["bsf"] or 0)),
                              "distance_km": c["distance_km"], "nta_code": c["nta_code"], "weight": round(c["weight"], 3)}
                             for c in fee["comps"]]}}
    for k in ("ground_lease", "air_rights"):
        r = rs.get(k)
        if not r or r.get("unavailable"):
            out[k] = {"ok": False, "message": "Ground lease and air rights cover Manhattan and Brooklyn lots for now."}
            continue
        e = r["explanation"]
        per = next((st["value"] for st in e["steps"] if st["key"] == "blend"), None)
        share = next((st for st in e["steps"] if st["key"] == "blend"), {}).get("note", "")
        m = re.search(r"carry (\d+)%", share)
        qty = e["quantity_sf"]
        out[k] = {"ok": qty > 0, "multiple": r["structure_factor"], "per_unit": per, "quantity_sf": qty, "value": r["value"],
                  "low": r["value_low"], "high": r["value_high"], "nearby_deals": e["structure_comps_used"],
                  "deals_share": int(m.group(1)) / 100 if m else 0.0, "verdict": verdict(r["value"], asking[k]),
                  "confidence": r["confidence"],
                  "message": None if qty > 0 else "No unused buildable SF on this lot, so there are no air rights to value."}
    return {"bbl": s["bbl"], "as_of": date.today().isoformat(), "borough": s.get("borough"), "neighborhood": s.get("nta_name"),
            "zoning": s.get("zonedist1"), "buildable_sf": round(s["bsf"]), "address": s.get("label"), "model": MODEL, "result": out}


# ---------------------------------------------------------------- the seller app's one-step valuation
class QuickIn(BaseModel):
    address: str | None = None
    bbl: str | None = None
    asking: dict | None = None
    air_rights_sf: float | None = None


@router.post("/api/valuations/quick")
def quick(body: QuickIn, user: dict = Depends(auth.current_user)):
    s = subject_for(body.address, clean_bbl(body.bbl) or None)
    asking = {k: v for k in STRUCTURES if (v := money((body.asking or {}).get(k)))}
    ars = money(body.air_rights_sf)
    structures = list(STRUCTURES) if covers_structures(s) else ["fee"]
    fields = {"valuation_type": "development_site", "address": s["label"], "sale_structures": structures, "asking": asking}
    if ars:
        fields["air_rights_sf"] = ars
    sess = db.run("""INSERT INTO intake_sessions (user_id, mode, status, fields, subject) VALUES (%s, 'form', 'submitted', %s, %s)
                     RETURNING id""", (user["id"], db.J(fields), db.J({k: v for k, v in s.items() if k != "pluto"})))
    ids = [store_devsite(user["id"], sess["id"], fields, s, r)
           for r in engines.value_devsite(s, structures, air_rights_sf=ars) if not r.get("unavailable")]
    return {"valuation_ids": ids, "intake_session_id": sess["id"]}


# ---------------------------------------------------------------- quarterly history since Q1 2019
def quarter_ends(today: date) -> list[tuple[str, date]]:
    out = []
    for y in range(2019, today.year + 1):
        for q, (m, d) in enumerate(((3, 31), (6, 30), (9, 30), (12, 31)), 1):
            end = date(y, m, d)
            if end <= today:
                out.append((f"Q{q} {y}", end))
            elif date(y, m - 2, 1) <= today:          # the quarter we are in: value as of today
                out.append((f"Q{q} {y}", today))
    return out


@lru_cache(maxsize=256)
def _history(subject_json: str, structures: tuple, ars: float | None, today: date) -> list[dict]:
    s = json.loads(subject_json)
    rows = []
    for label, end in quarter_ends(today):
        row = {"quarter": label, "as_of": end.isoformat()}
        for r in engines.value_devsite(s, list(structures), as_of=end.isoformat(), air_rights_sf=ars):
            if r.get("unavailable"):
                continue
            row[r["structure"]] = {"value": r["value"], "low": r["value_low"], "high": r["value_high"],
                                   "ppbsf": round(r["base_ppbsf"], 2), "comps": len(r["comps"]),
                                   "deals": r["explanation"]["structure_comps_used"], "window_years": r["explanation"]["window_years"]}
        rows.append(row)
    return rows


def history_rows(v: dict) -> list[dict]:
    """Every quarter's value for a valuation's lot (cached per lot and day). Also used by the PDF report."""
    s = v["subject"] or {}
    ars = (v["inputs"] or {}).get("air_rights_sf")
    structures = tuple(x for x in STRUCTURES if x == "fee" or covers_structures(s))
    return _history(json.dumps(s, sort_keys=True, default=str), structures, ars if isinstance(ars, (int, float)) else None, date.today())


@router.get("/api/valuations/{vid}/history")
def history(vid: int, user: dict = Depends(auth.current_user)):
    v = db.one("SELECT * FROM valuations WHERE id = %s AND (user_id = %s OR %s)", (vid, user["id"], user["role"] == "admin"))
    if not v or v["engine"] != "devsite":
        raise HTTPException(404, "Valuation not found")
    s = v["subject"] or {}
    structures = tuple(x for x in STRUCTURES if x == "fee" or covers_structures(s))
    return {"structures": list(structures), "rows": history_rows(v),
            "note": "Each quarter uses only the sales and deals recorded before that quarter ended, on today's zoning and "
                    "buildable SF. The air rights and ground lease multiples are today's model."}


# ---------------------------------------------------------------- value now, for the alerts on My valuations (2026-12-14)
ALERT_MOVE = 0.10   # My valuations flags a lot whose value has moved this much since it was valued


@lru_cache(maxsize=512)
def _today(subject_json: str, structure: str, ars: float | None, today: date) -> dict | None:
    r = engines.value_devsite(json.loads(subject_json), [structure], air_rights_sf=ars)
    r = r[0] if r and not r[0].get("unavailable") else None
    return {"value": r["value"], "low": r["value_low"], "high": r["value_high"]} if r else None


@router.get("/api/valuations/{vid}/today")
def value_today(vid: int, user: dict = Depends(auth.current_user)):
    """What the model says this lot is worth today, with today's sales and deals, next to the stored value. Seller comp edits
    are not carried over: this is the fresh model view."""
    v = db.one("SELECT * FROM valuations WHERE id = %s AND (user_id = %s OR %s)", (vid, user["id"], user["role"] == "admin"))
    if not v or v["engine"] != "devsite":
        raise HTTPException(404, "Valuation not found")
    ars = (v["inputs"] or {}).get("air_rights_sf")
    now = _today(json.dumps(v["subject"] or {}, sort_keys=True, default=str), v["structure"] or "fee",
                 ars if isinstance(ars, (int, float)) else None, date.today())
    was = float(v["value"] or 0)
    change = (now["value"] / was - 1) if now and was else None
    return {"valued": was, "valued_on": v["created_at"].date().isoformat(), "today": now, "change": change,
            "alert": change is not None and abs(change) >= ALERT_MOVE}


# ---------------------------------------------------------------- who to call (brokers, appraisers, environmental firms)
NEEDS_LABEL = {"development_site": "development sites", "land": "land", "air_rights": "air rights", "ground_lease": "ground leases",
               "lender": "lender appraisals", "condemnation": "litigation and condemnation", "phase_1": "Phase I reports",
               "phase_2": "soil and groundwater testing (Phase II)", "oer_e_designation": "E-designation sign-off with NYC OER",
               "nyc_vcp": "NYC Voluntary Cleanup Program", "nys_bcp": "the state Brownfield Cleanup Program",
               "remediation": "cleanups", "pre_demolition_survey": "asbestos and hazardous material surveys before demolition",
               "geotechnical": "soil and foundation engineering"}


def _km(a_lat, a_lon, b_lat, b_lon) -> float:
    from .property_lookup import haversine_m
    return haversine_m(a_lat, a_lon, b_lat, b_lon) / 1000


def _month(d) -> str:
    return d.strftime("%b %Y") if d else "date not given"


def similar_broker_deals(s: dict, land_ppbsf: float | None, k: int = 3) -> list[dict]:
    """The k announced development site sales most like this lot: near, similar buildable SF and $/BSF, recent."""
    boro = PL.BORO_NAME.get(str(s.get("bbl") or "")[:1])
    rows = db.all("""SELECT * FROM broker_deals WHERE usable AND lat IS NOT NULL AND bbl IS DISTINCT FROM %s
                     AND (announced IS NULL OR announced >= current_date - interval '3 years')""", (s.get("bbl"),))
    bsf = float(s.get("bsf") or 0)
    out = []
    for r in rows:
        km = _km(s["lat"], s["lon"], r["lat"], r["lon"])
        yrs = (date.today() - r["announced"]).days / 365.25 if r["announced"] else 1.5
        size = abs(math.log(float(r["buildable_sf"]) / bsf)) if r["buildable_sf"] and bsf else 1.0
        price = abs(math.log(float(r["price_per_bsf"]) / land_ppbsf)) if r["price_per_bsf"] and land_ppbsf else 0.7
        score = -min(km, 25) / 2.5 - 0.8 * size - 0.6 * price - 0.4 * yrs + (0.6 if r["borough"] == boro else 0)
        out.append((score, km, r))
    out.sort(key=lambda x: x[0], reverse=True)
    res = []
    for score, km, r in out[:k]:
        bits = [f"{km * 0.621:.1f} mi away"]
        if r["buildable_sf"]:
            bits.append(f"{float(r['buildable_sf']):,.0f} buildable SF")
        if r["price_per_bsf"]:
            bits.append(f"${float(r['price_per_bsf']):,.0f}/BSF")
        bits.append(_month(r["announced"]))
        url = (r["raw"] or {}).get("article_url") or r["source_url"].split("#")[0]
        res.append({"address": r["address"], "neighborhood": r["neighborhood"], "borough": r["borough"],
                    "sale_price": float(r["sale_price"]) if r["sale_price"] else None,
                    "price_per_bsf": float(r["price_per_bsf"]) if r["price_per_bsf"] else None,
                    "buildable_sf": float(r["buildable_sf"]) if r["buildable_sf"] else None,
                    "announced": str(r["announced"]) if r["announced"] else None, "broker_firm": r["broker_firm"],
                    "named_brokers": r["named_brokers"], "source_url": url, "source": r["source"], "distance_mi": round(km * 0.621, 2),
                    "reason": ", ".join(bits), "notes": r["notes"]})
    return res


def _rank_firms(kind: str, needs: list[str], boro: str | None, k: int = 3) -> list[dict]:
    firms = db.all("SELECT * FROM professionals WHERE kind = %s", (kind,))
    scored = []
    for f in firms:
        have = [n for n in needs if n in (f["specialties"] or [])]
        score = len(have) + (0.5 if boro in (f["boroughs"] or []) else 0) + (0.3 if f["phone"] else 0)
        scored.append((score, have, f))
    scored.sort(key=lambda x: (-x[0], x[2]["firm"]))
    return [{"firm": f["firm"], "website": f["website"], "phone": f["phone"], "office": f["office"], "evidence": f["evidence"],
             "evidence_url": f["evidence_url"], "matches": [NEEDS_LABEL[n] for n in have],
             "reason": ("Works on " + ", ".join(NEEDS_LABEL[n] for n in have)) if have else "Covers this borough"}
            for _, have, f in scored[:k]]


@router.get("/api/valuations/{vid}/professionals")
def professionals(vid: int, user: dict = Depends(auth.current_user)):
    v = db.one("SELECT * FROM valuations WHERE id = %s AND (user_id = %s OR %s)", (vid, user["id"], user["role"] == "admin"))
    if not v or v["engine"] != "devsite":
        raise HTTPException(404, "Valuation not found")
    s = v["subject"] or {}
    boro = PL.BORO_NAME.get(str(s.get("bbl") or "")[:1])
    sibs = {r["structure"]: r for r in db.all("""SELECT DISTINCT ON (structure) structure, value, base_ppbsf FROM valuations
                                                WHERE intake_session_id IS NOT DISTINCT FROM %s AND user_id = %s ORDER BY structure, id DESC""",
                                             (v["intake_session_id"], v["user_id"]))} if v["intake_session_id"] else {v["structure"]: v}
    land = float((sibs.get("fee") or v)["base_ppbsf"] or 0) or None
    brokers = similar_broker_deals(s, land)

    appr_needs = ["development_site", "land"]
    if float((sibs.get("air_rights") or {}).get("value") or 0) > 0:
        appr_needs.insert(0, "air_rights")
    if "ground_lease" in sibs:
        appr_needs.insert(0, "ground_lease")
    appraisers = _rank_firms("appraiser", appr_needs, boro)

    e = db.one("SELECT hazmat, air, noise FROM ref_edesig WHERE bbl = %s", (str(s.get("bbl")),)) or {}
    near = db.all("SELECT * FROM oer_sites WHERE lat BETWEEN %s AND %s AND lon BETWEEN %s AND %s",
                  (s["lat"] - 0.01, s["lat"] + 0.01, s["lon"] - 0.013, s["lon"] + 0.013)) if s.get("lat") else []
    near = sorted(({**r, "km": _km(s["lat"], s["lon"], r["lat"], r["lon"])} for r in near), key=lambda r: r["km"])
    near = [r for r in near if r["km"] <= 0.8]
    signals, env_needs = [], ["phase_1"]
    if e.get("hazmat"):
        signals.append("This lot carries a hazardous materials E-designation, so the Department of Buildings will not issue a new "
                       "building permit until NYC's Office of Environmental Remediation signs off.")
        env_needs += ["oer_e_designation", "phase_2", "remediation"]
    elif e.get("air") or e.get("noise"):
        signals.append("This lot carries an air quality or noise E-designation that the new building has to meet.")
        env_needs.append("oer_e_designation")
    if len(near) >= 3:
        signals.append(f"{len(near)} NYC cleanup projects are within half a mile, so buyers will likely ask for soil testing.")
        env_needs += ["nyc_vcp", "phase_2"]
    if str(s.get("zonedist1") or "").startswith("M"):
        signals.append("The lot is zoned for manufacturing, a common source of past contamination.")
        env_needs.append("phase_2")
    if float(s.get("bldgarea") or 0) > 0:
        signals.append("There is a building on the lot, so an asbestos and hazardous materials survey comes before demolition.")
        env_needs.append("pre_demolition_survey")
    if not signals:
        signals.append("Nothing on record flags this lot, but most buyers and lenders still ask for a Phase I report.")
    env = _rank_firms("environmental", list(dict.fromkeys(env_needs)), boro)
    nearby = [{"project": r["project_name"], "program": r["program"], "phase": r["phase"], "distance_mi": round(r["km"] * 0.621, 2),
               "doc_url": r["doc_url"]} for r in near[:3]]
    return {"brokers": brokers, "appraisers": appraisers, "environmental": env, "env_signals": signals, "oer_nearby": nearby,
            "oer_nearby_count": len(near)}
