"""Team admin API (core service): calibration workbench, NTA multiples, structure factors, structure comps, model
quality, settings, model registry."""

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
        "structure_comps": q("SELECT count(*) n FROM structure_comps"),
        "calibration_runs": q("SELECT count(*) n FROM calibration_runs"),
        "placeholder_multiples": q("SELECT count(*) n FROM nta_multiples WHERE is_placeholder"),
        "calibration_fee_runs": q("SELECT count(*) n FROM calibration_runs WHERE coalesce(subject->>'structure','fee') = 'fee'"),
        "comp_overrides": q("SELECT count(*) n FROM comp_overrides"),
        "valuations": q("SELECT count(*) n FROM valuations"),
        "users": q("SELECT count(*) n FROM users"),
    }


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
