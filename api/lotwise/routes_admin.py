"""Team admin API: review queues, press deals, calibration workbench, NTA multiples, structure factors,
structure comps, partners, settings, model registry."""
import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import auth, db, engines
from .property_lookup import resolve_subject

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(auth.require_admin)])


@router.get("/stats")
def stats():
    q = lambda sql: db.one(sql)["n"]
    return {
        "dev_site_sales": q("SELECT count(*) n FROM dev_site_sales"),
        "usable_sales": q("SELECT count(*) n FROM dev_site_sales WHERE usable_for_model AND NOT ppbsf_outlier"),
        "gl_queue_pending": q("SELECT count(*) n FROM acris_review WHERE queue='ground_lease' AND status='pending'"),
        "air_queue_pending": q("SELECT count(*) n FROM acris_review WHERE queue='air_rights' AND status='pending'"),
        "structure_comps": q("SELECT count(*) n FROM structure_comps"),
        "press_deals": q("SELECT count(*) n FROM press_deals"),
        "calibration_runs": q("SELECT count(*) n FROM calibration_runs"),
        "placeholder_multiples": q("SELECT count(*) n FROM nta_multiples WHERE is_placeholder"),
        "partners": q("SELECT count(*) n FROM partners"),
        "calibration_fee_runs": q("SELECT count(*) n FROM calibration_runs WHERE coalesce(subject->>'structure','fee') = 'fee'"),
        "comp_overrides": q("SELECT count(*) n FROM comp_overrides"),
        "valuations": q("SELECT count(*) n FROM valuations"),
        "users": q("SELECT count(*) n FROM users"),
    }


# ---------- ACRIS review queues (index data only; the team reads the documents) ----------
@router.get("/queues/{queue}")
def queue(queue: str, status: str = "pending", limit: int = 50, offset: int = 0):
    if queue not in ("ground_lease", "air_rights"):
        raise HTTPException(404)
    rows = db.all("""SELECT * FROM acris_review WHERE queue = %s AND status = %s
                     ORDER BY air_rights_flag DESC NULLS LAST, document_date DESC NULLS LAST LIMIT %s OFFSET %s""",
                  (queue, status, limit, offset))
    total = db.one("SELECT count(*) n FROM acris_review WHERE queue = %s AND status = %s", (queue, status))["n"]
    return {"total": total, "rows": rows}


class Review(BaseModel):
    status: str
    review: dict = {}


@router.patch("/queues/item/{document_id}")
def review_item(document_id: str, body: Review, admin: dict = Depends(auth.require_admin)):
    if body.status not in ("pending", "yes", "no", "unsure"):
        raise HTTPException(400, "bad status")
    return db.run("""UPDATE acris_review SET status = %s, review = %s, reviewer = %s, reviewed_at = now()
                     WHERE document_id = %s RETURNING document_id, status""",
                  (body.status, db.J(body.review), admin["username"], document_id))


class Promote(BaseModel):
    price: float | None = None
    sf: float | None = None
    address: str | None = None
    deal_date: str | None = None
    notes: str | None = None


def _structure_comp(structure, source, ref, address, bbl, deal_date, price, sf, admin, notes):
    lat = lon = nta = None
    subj = resolve_subject(address) if address else {}
    if subj.get("ok"):
        lat, lon, nta, bbl = subj["lat"], subj["lon"], subj["nta_code"], bbl or subj["bbl"]
    return db.run("""INSERT INTO structure_comps (structure, source, source_ref, bbl, address, nta_code, deal_date, price, sf,
                       price_per_sf, verified, verified_by, lat, lon, notes)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                  (structure, source, ref, bbl, address, nta, deal_date, price, sf,
                   round(price / sf, 2) if price and sf else None, bool(price and sf), admin, lat, lon, notes))


@router.post("/queues/item/{document_id}/promote")
def promote_item(document_id: str, body: Promote, admin: dict = Depends(auth.require_admin)):
    """A document the team marked 'yes' becomes a structure comp. Price and SF come from the reviewer (never OCR);
    without both it is listed only and does not sway valuations."""
    d = db.one("SELECT * FROM acris_review WHERE document_id = %s", (document_id,))
    if not d or d["status"] != "yes":
        raise HTTPException(400, "Mark the document 'yes' first")
    addr = body.address
    boro = {"1": "Manhattan", "2": "Bronx", "3": "Brooklyn", "4": "Queens", "5": "Staten Island"}
    if not body.address and d["addresses"] and d["bbls"]:
        addr = f"{d['addresses'][0]}, {boro.get(d['bbls'][0][0], '')}"
    return _structure_comp(d["queue"], "acris_review", document_id, addr, (d["bbls"] or [None])[0],
                           body.deal_date or d["document_date"], body.price, body.sf, admin["username"], body.notes)


# ---------- press deals (traded.co / The Real Deal) ----------
class PressDeal(BaseModel):
    source: str
    url: str | None = None
    deal_date: str | None = None
    address: str | None = None
    bbl: str | None = None
    structure: str
    price: float | None = None
    sf: float | None = None
    notes: str | None = None


@router.get("/press-deals")
def press_deals():
    return db.all("SELECT * FROM press_deals ORDER BY id DESC")


@router.post("/press-deals")
def add_press_deal(body: PressDeal, admin: dict = Depends(auth.require_admin)):
    return db.run("""INSERT INTO press_deals (source, url, deal_date, address, bbl, structure, price, sf, notes, entered_by)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                  (body.source, body.url, body.deal_date, body.address, body.bbl, body.structure, body.price, body.sf,
                   body.notes, admin["username"]))


@router.post("/press-deals/{pid}/promote")
def promote_press(pid: int, admin: dict = Depends(auth.require_admin)):
    p = db.one("SELECT * FROM press_deals WHERE id = %s", (pid,))
    if not p or p["structure"] not in ("ground_lease", "air_rights"):
        raise HTTPException(400, "Only ground-lease or air-rights press deals become structure comps")
    return _structure_comp(p["structure"], "press_deal", p["url"] or f"press:{pid}", p["address"], p["bbl"], p["deal_date"],
                           float(p["price"]) if p["price"] else None, float(p["sf"]) if p["sf"] else None,
                           admin["username"], p["notes"])


# ---------- calibration workbench (reverse valuation) ----------
class Calibrate(BaseModel):
    address: str
    sale_price: float
    sale_date: str | None = None
    sf_override: float | None = None
    structure: str = "fee"
    source_ref: str | None = None
    notes: str | None = None


def save_run(created_by: str, subject: dict, price: float, date, sf_override, r: dict, notes, structure: str) -> int:
    return db.run("""INSERT INTO calibration_runs (created_by, subject, sale_price, sale_date, sf_override, base_ppbsf, comps, implied, notes)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                  (created_by, db.J({**subject, "structure": structure}), price, date, sf_override, r["base_ppbsf"],
                   db.J(r["comps"]), db.J(r["implied"]), notes))["id"]


@router.post("/calibration")
def calibrate(body: Calibrate, admin: dict = Depends(auth.require_admin)):
    """Reverse-value one sold deal (fee, ground lease or air rights) and store the implied multiples."""
    if body.structure not in engines.STRUCTURES:
        raise HTTPException(400, "structure must be fee, ground_lease or air_rights")
    subject = resolve_subject(body.address)
    if not subject.get("ok"):
        raise HTTPException(400, subject.get("error"))
    r = engines.reverse_value(subject, body.sale_price, body.sale_date, sf_override=body.sf_override, structure=body.structure)
    rid = save_run(admin["username"], {**subject, "source_ref": body.source_ref}, body.sale_price, body.sale_date,
                   body.sf_override, r, body.notes, body.structure)
    return {"id": rid, "subject": subject, **r}


class Batch(BaseModel):
    nta_code: str | None = None
    borough: str | None = None
    year_from: int = 2019
    limit: int = 100


@router.post("/calibration/batch-from-sales")
def calibrate_batch(body: Batch, admin: dict = Depends(auth.require_admin)):
    """Reverse-value development-site sales that already happened (each against only the comps that sold before it),
    to see which NTA multiple reproduces the actual prices. Capped per call on the VM; models/calibrate_from_sales.py runs
    the whole city on the Mac."""
    from .calibration import reverse_from_sale
    rows = db.all("""SELECT * FROM dev_site_sales s LEFT JOIN comp_features f USING (sale_id)
                     WHERE s.usable_for_model AND NOT s.ppbsf_outlier AND s.lat IS NOT NULL AND s.sale_year >= %s
                       AND (%s::text IS NULL OR s.nta_code = %s) AND (%s::text IS NULL OR s.borough_name = %s)
                       AND NOT EXISTS (SELECT 1 FROM calibration_runs c WHERE c.subject->>'sale_id' = s.sale_id)
                     ORDER BY s.sale_date DESC LIMIT %s""",
                  (body.year_from, body.nta_code, body.nta_code, body.borough, body.borough, min(body.limit, 200)))
    done = [reverse_from_sale(r, admin["username"]) for r in rows]
    return {"ran": len(done), "runs": [d for d in done if d]}


@router.get("/calibration")
def calibration_runs(limit: int = 200):
    return db.all("""SELECT id, created_by, created_at, subject->>'label' label, subject->>'nta_code' nta_code,
                            subject->>'structure' structure, subject->>'sale_id' sale_id, sale_price, sale_date, base_ppbsf,
                            implied, structure_comp_id FROM calibration_runs ORDER BY id DESC LIMIT %s""", (limit,))


@router.get("/calibration/summary")
def calibration_summary():
    """Per-NTA view of implied NTA multiples from fee calibrations, and per-structure implied factors: the numbers the
    team reviews before setting multiples (nothing is applied automatically)."""
    nta = db.all("""SELECT c.subject->>'nta_code' nta_code, n.nta_name, n.borough, count(*) runs,
                           percentile_cont(0.5) WITHIN GROUP (ORDER BY (c.implied->'fee'->>'implied_nta_multiple')::numeric) median_implied,
                           percentile_cont(0.25) WITHIN GROUP (ORDER BY (c.implied->'fee'->>'implied_nta_multiple')::numeric) p25,
                           percentile_cont(0.75) WITHIN GROUP (ORDER BY (c.implied->'fee'->>'implied_nta_multiple')::numeric) p75,
                           max(m.multiple) current_multiple, bool_or(m.is_placeholder) is_placeholder
                    FROM calibration_runs c LEFT JOIN nta_2020 n ON n.nta_code = c.subject->>'nta_code'
                    LEFT JOIN nta_multiples m ON m.nta_code = c.subject->>'nta_code'
                    WHERE coalesce(c.subject->>'structure', 'fee') = 'fee' AND c.implied->'fee'->>'implied_nta_multiple' IS NOT NULL
                    GROUP BY 1, 2, 3 ORDER BY runs DESC""")
    struct = db.all("""SELECT c.subject->>'structure' structure, count(*) runs,
                              percentile_cont(0.5) WITHIN GROUP (ORDER BY (c.implied->(c.subject->>'structure')->>'implied_structure_factor')::numeric) median_implied_factor
                       FROM calibration_runs c WHERE c.subject->>'structure' IN ('ground_lease', 'air_rights')
                       GROUP BY 1""")
    return {"nta": nta, "structures": struct}


@router.post("/calibration/{rid}/promote")
def promote_run(rid: int, admin: dict = Depends(auth.require_admin)):
    """Turn a ground-lease / air-rights calibration into a verified structure comp (it then sways nearby valuations)."""
    c = db.one("SELECT * FROM calibration_runs WHERE id = %s", (rid,))
    if not c:
        raise HTTPException(404)
    st = (c["subject"] or {}).get("structure")
    if st not in ("ground_lease", "air_rights"):
        raise HTTPException(400, "Only ground-lease or air-rights calibrations become structure comps")
    s = c["subject"]
    sf = float(c["sf_override"] or s.get("bsf") or 0) or None
    sc = db.run("""INSERT INTO structure_comps (structure, source, source_ref, bbl, address, nta_code, deal_date, price, sf, price_per_sf,
                     implied_multiple, verified, verified_by, lat, lon, notes)
                   VALUES (%s,'calibration',%s,%s,%s,%s,%s,%s,%s,%s,%s,true,%s,%s,%s,%s) RETURNING id""",
                (st, s.get("source_ref") or f"calibration:{rid}", s.get("bbl"), s.get("label"), s.get("nta_code"), c["sale_date"],
                 c["sale_price"], sf, round(float(c["sale_price"]) / sf, 2) if sf else None,
                 (c["implied"].get(st) or {}).get("all_in_multiple"), admin["username"], s.get("lat"), s.get("lon"), c["notes"]))
    db.run("UPDATE calibration_runs SET structure_comp_id = %s WHERE id = %s RETURNING id", (sc["id"], rid))
    return {"structure_comp_id": sc["id"]}


# ---------- NTA multiples & structure factors ----------
@router.get("/nta-multiples")
def nta_multiples():
    """Air rights and ground lease multiples by NTA (Manhattan and Brooklyn): the conversion from land $/BSF to air rights
    $/SF and to year-1 ground rent, fitted from the real deals around the broker defaults. Land $/BSF itself has no multiple."""
    return db.all("""SELECT n.nta_code, n.nta_name, n.borough,
                            ar.multiple AS ar_multiple, ar.n_comps AS ar_deals, gl.multiple AS gl_multiple, gl.n_comps AS gl_deals
                     FROM nta_2020 n
                     LEFT JOIN nta_structure_multiples ar ON ar.nta_code = n.nta_code AND ar.structure = 'air_rights'
                     LEFT JOIN nta_structure_multiples gl ON gl.nta_code = n.nta_code AND gl.structure = 'ground_lease'
                     WHERE n.nta_code LIKE 'MN%%' OR n.nta_code LIKE 'BK%%' ORDER BY n.borough, n.nta_name""")


class Multiple(BaseModel):
    nta_code: str
    multiple: float
    notes: str | None = None


@router.put("/nta-multiples")
def set_multiple(body: Multiple, admin: dict = Depends(auth.require_admin)):
    db.run("""INSERT INTO nta_multiples (nta_code, multiple, approved_by, notes, is_placeholder, updated_at)
              VALUES (%s,%s,%s,%s,false,now())
              ON CONFLICT (nta_code) DO UPDATE SET multiple = EXCLUDED.multiple, approved_by = EXCLUDED.approved_by,
                notes = EXCLUDED.notes, is_placeholder = false, updated_at = now()""",
           (body.nta_code, body.multiple, admin["username"], body.notes))
    db.run("INSERT INTO nta_multiple_history (nta_code, multiple, changed_by, notes) VALUES (%s,%s,%s,%s)",
           (body.nta_code, body.multiple, admin["username"], body.notes))
    return {"ok": True}


@router.get("/structure-factors")
def structure_factors():
    return db.all("SELECT * FROM structure_factors ORDER BY structure")


class Factor(BaseModel):
    structure: str
    factor: float
    notes: str | None = None


@router.put("/structure-factors")
def set_factor(body: Factor, admin: dict = Depends(auth.require_admin)):
    return db.run("""UPDATE structure_factors SET factor = %s, notes = %s, updated_by = %s, updated_at = now(), is_placeholder = false
                     WHERE structure = %s RETURNING *""", (body.factor, body.notes, admin["username"], body.structure))


# ---------- structure comps (verified ground leases / air rights) ----------
@router.get("/structure-comps")
def structure_comps(synthetic: bool = False):
    """Real deals by default; ?synthetic=true lists the synthetic training rows (never used in a seller's valuation)."""
    return db.all("""SELECT id, structure, source, source_ref, address, bbl, nta_code, deal_date, price, sf, price_per_sf,
                            comp_metric_value, comp_metric_sf, engine_base_ppbsf, implied_multiple, fit_weight, verified,
                            verified_by, is_synthetic, notes, detail->>'base_quality' base_quality
                     FROM structure_comps WHERE is_synthetic = %s ORDER BY deal_date DESC NULLS LAST, id DESC""", (synthetic,))


@router.get("/quality")
def quality():
    """Model quality for the team: live models vs random, calibration runs, backtests."""
    def latest(kind):
        return db.one("SELECT id, created_at, summary FROM calibration_batches WHERE kind = %s ORDER BY id DESC LIMIT 1", (kind,))
    return {
        "models": db.all("SELECT name, version, kind, active, metrics, notes, updated_at FROM model_registry ORDER BY name"),
        "fee": latest("fee_nta"), "structures": latest("structure_nta"), "backtest": latest("backtest"),
        "universe": db.one("""SELECT count(*) sales, count(*) FILTER (WHERE usable_for_model AND NOT ppbsf_outlier) usable,
                                     count(*) FILTER (WHERE ppbsf_outlier) outliers, min(sale_date) first, max(sale_date) last
                              FROM dev_site_sales"""),
        "structure_comps": db.all("""SELECT structure, is_synthetic, count(*) n, round(avg(implied_multiple)::numeric, 4) avg_implied
                                     FROM structure_comps GROUP BY 1, 2 ORDER BY 1, 2"""),
        "batches": db.all("SELECT id, created_at, created_by, kind, summary FROM calibration_batches ORDER BY id DESC LIMIT 20"),
    }


class StructureComp(BaseModel):
    structure: str
    source: str = "manual"
    source_ref: str | None = None
    address: str | None = None
    bbl: str | None = None
    deal_date: str | None = None
    price: float | None = None
    sf: float | None = None
    implied_multiple: float | None = None
    verified: bool = True
    notes: str | None = None


@router.post("/structure-comps")
def add_structure_comp(body: StructureComp, admin: dict = Depends(auth.require_admin)):
    lat = lon = nta = None
    if body.address:
        subj = resolve_subject(body.address)
        if subj.get("ok"):
            lat, lon, nta = subj["lat"], subj["lon"], subj["nta_code"]
    pps = round(body.price / body.sf, 2) if body.price and body.sf else None
    return db.run("""INSERT INTO structure_comps (structure, source, source_ref, bbl, address, nta_code, deal_date, price, sf,
                       price_per_sf, implied_multiple, verified, verified_by, lat, lon, notes)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                  (body.structure, body.source, body.source_ref, body.bbl, body.address, nta, body.deal_date, body.price,
                   body.sf, pps, body.implied_multiple, body.verified, admin["username"], lat, lon, body.notes))


# ---------- partners ----------
@router.get("/partners")
def partners(partner_type: str | None = None, q: str | None = None, limit: int = 100, offset: int = 0):
    where, args = ["true"], []
    if partner_type:
        where.append("partner_type = %s"); args.append(partner_type)
    if q:
        where.append("(name ILIKE %s OR firm ILIKE %s OR specialties ILIKE %s)"); args += [f"%{q}%"] * 3
    w = " AND ".join(where)
    rows = db.all(f"""SELECT p.*, (SELECT count(*) FROM partner_deals d WHERE d.partner_id = p.id) deals FROM partners p
                      WHERE {w} ORDER BY (source <> 'nys_dos') DESC, firm NULLS LAST, name LIMIT %s OFFSET %s""",
                  (*args, min(limit, 500), offset))
    counts = db.all("SELECT partner_type, source, count(*) n FROM partners GROUP BY 1, 2 ORDER BY 1, 2")
    return {"total": db.one(f"SELECT count(*) n FROM partners WHERE {w}", tuple(args))["n"], "rows": rows, "counts": counts}


@router.get("/handoffs")
def handoffs(limit: int = 100):
    return db.all("""SELECT h.*, p.name, p.firm, p.partner_type, o.valuation_id, v.subject->>'label' label
                     FROM referral_handoffs h JOIN partners p ON p.id = h.partner_id JOIN referral_optins o ON o.id = h.optin_id
                     LEFT JOIN valuations v ON v.id = o.valuation_id ORDER BY h.id DESC LIMIT %s""", (limit,))


@router.get("/broker-referrals")
def broker_referrals():
    """Every firm we can recommend: how often sellers saw it and opened its site, and what it bids for a paid slot."""
    return db.all("""SELECT f.firm, f.deals, coalesce(r.shown, 0) shown, coalesce(r.clicks, 0) clicks, b1.monthly_bid::float8 bid1, b2.monthly_bid::float8 bid2
                     FROM (SELECT broker_firm firm, count(*) deals FROM broker_deals WHERE usable AND broker_firm IS NOT NULL AND NOT coalesce((raw->>'firm_closed')::bool, false) GROUP BY 1) f
                     LEFT JOIN (SELECT firm, count(*) FILTER (WHERE event = 'shown') shown, count(*) FILTER (WHERE event = 'website') clicks FROM broker_referrals GROUP BY 1) r USING (firm)
                     LEFT JOIN broker_bids b1 ON b1.firm = f.firm AND b1.grp = 1 AND b1.active AND NOT b1.demo LEFT JOIN broker_bids b2 ON b2.firm = f.firm AND b2.grp = 2 AND b2.active AND NOT b2.demo
                     ORDER BY greatest(b1.monthly_bid, b2.monthly_bid) DESC NULLS LAST, 3 DESC, 2 DESC""")


class BrokerBid(BaseModel):
    firm: str
    group: int
    monthly_bid: float | None = None      # None withdraws the bid


@router.put("/broker-bids")
def set_broker_bid(body: BrokerBid):
    """A firm's monthly bid for group 1 (a place among the three shown) or group 2 (the top spot among the three). Only firms in the first ten for a site can win there (engines/brokers.py)."""
    from .engines import brokers as BR
    if body.group not in BR.FLOOR:
        raise HTTPException(400, "Group is 1 or 2")
    if body.monthly_bid is not None and body.monthly_bid < BR.FLOOR[body.group]:
        raise HTTPException(400, f"The lowest bid for group {body.group} is ${BR.FLOOR[body.group]} a month")
    if not db.one("SELECT 1 x FROM broker_deals WHERE broker_firm = %s AND usable LIMIT 1", (body.firm,)):
        raise HTTPException(400, "No site sales on record for this firm")
    return db.run("""INSERT INTO broker_bids (firm, grp, monthly_bid, active) VALUES (%s, %s, coalesce(%s, 0), %s) ON CONFLICT (firm, grp, demo) DO UPDATE
                     SET monthly_bid = excluded.monthly_bid, active = excluded.active, updated_at = now() RETURNING *""", (body.firm, body.group, body.monthly_bid, body.monthly_bid is not None))


class HandoffStatus(BaseModel):
    status: str


@router.patch("/handoffs/{hid}")
def set_handoff(hid: int, body: HandoffStatus):
    """Outcome labels for the referral matcher: logged -> contacted -> engaged / declined."""
    if body.status not in ("logged", "contacted", "engaged", "declined"):
        raise HTTPException(400, "bad status")
    return db.run("UPDATE referral_handoffs SET status = %s WHERE id = %s RETURNING id, status", (body.status, hid))


class Deal(BaseModel):
    sale_ref: str
    role: str | None = None
    notes: str | None = None


@router.post("/partners/{pid}/deals")
def add_partner_deal(pid: int, body: Deal):
    """Deal history (e.g. 'broker on 123 Main St sale, 2024'): a feature for the referral matcher."""
    return db.run("INSERT INTO partner_deals (partner_id, sale_ref, role, notes) VALUES (%s,%s,%s,%s) RETURNING *",
                  (pid, body.sale_ref, body.role, body.notes))


class Partner(BaseModel):
    partner_type: str
    name: str | None = None
    firm: str | None = None
    website: str | None = None
    phone: str | None = None
    email: str | None = None
    boroughs: list[str] = []
    specialties: str | None = None
    license_number: str | None = None
    notes: str | None = None


@router.post("/partners")
def add_partner(body: Partner):
    return db.run("""INSERT INTO partners (partner_type, name, firm, website, phone, email, boroughs, specialties, license_number,
                       notes, source) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'manual') RETURNING *""",
                  (body.partner_type, body.name, body.firm, body.website, body.phone, body.email, body.boroughs,
                   body.specialties, body.license_number, body.notes))


# ---------- settings & models ----------
@router.get("/settings")
def settings():
    return db.all("SELECT * FROM settings ORDER BY key")


class Setting(BaseModel):
    key: str
    value: dict | list | float | int | str | bool


@router.put("/settings")
def set_setting(body: Setting):
    db.run("INSERT INTO settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
           (body.key, db.J(body.value)))
    return {"ok": True}


@router.get("/models")
def models():
    return db.all("SELECT * FROM model_registry ORDER BY name")


class ModelEntry(BaseModel):
    name: str
    version: str
    kind: str
    active: bool = True
    metrics: dict = {}
    notes: str | None = None


@router.put("/models")
def set_model(body: ModelEntry):
    """Switch a model slot (e.g. comp_ranker -> kind 'trained') after dropping its export into api/lotwise/model_store/."""
    db.run("""INSERT INTO model_registry (name, version, kind, active, metrics, notes, updated_at) VALUES (%s,%s,%s,%s,%s,%s,now())
              ON CONFLICT (name) DO UPDATE SET version = EXCLUDED.version, kind = EXCLUDED.kind, active = EXCLUDED.active,
                metrics = EXCLUDED.metrics, notes = EXCLUDED.notes, updated_at = now()""",
           (body.name, body.version, body.kind, body.active, db.J(body.metrics), body.notes))
    return {"ok": True}


@router.get("/market-index")
def market_index(area: str = "NYC", granularity: str = "year"):
    rows = db.all("SELECT period, median_ppbsf, n_sales FROM market_index WHERE area = %s ORDER BY period", (area,))
    rows = [r for r in rows if ("Q" in r["period"]) == (granularity == "quarter")]
    fc = db.one("SELECT version, kind FROM model_registry WHERE name = 'price_forecast'")
    forecast = None
    f = Path(__file__).parent / "model_store" / "price_forecast.json"
    if fc and fc["kind"] == "trained" and f.exists():
        forecast = {**fc, **(json.loads(f.read_text())["areas"].get(area) or {})}
    return {"area": area, "rows": rows, "forecast": forecast,
            "areas": [r["area"] for r in db.all("SELECT DISTINCT area FROM market_index WHERE area !~ '^[A-Z]{2}[0-9]' ORDER BY 1")]}
