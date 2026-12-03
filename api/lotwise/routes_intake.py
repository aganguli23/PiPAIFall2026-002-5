"""Intake (core service): the seller fills the form -> review (red outlines) -> manual T&C -> development-site valuation."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import auth, db, engines
from . import intake_fields as F
from . import usage
from .config import TC_VERSION
from .property_lookup import resolve_subject

router = APIRouter(prefix="/api/intake", tags=["intake"])


def load_session(sid: int, user: dict) -> dict:
    s = db.one("SELECT * FROM intake_sessions WHERE id = %s AND user_id = %s", (sid, user["id"]))
    if not s:
        raise HTTPException(404, "Intake session not found")
    return s


def view(s: dict) -> dict:
    return {"id": s["id"], "mode": s["mode"], "status": s["status"], "transcript": s["transcript"],
            "fields": s["fields"], "field_meta": {k: v for k, v in (s["field_meta"] or {}).items() if not k.startswith("_")},
            "missing": F.missing(s["fields"] or {}), "subject": s["subject"],
            "assistant": None, "asking": None}


@router.get("/schema")
def schema():
    return {"fields": F.public_schema(), "skip_token": F.SKIP, "tc_version": TC_VERSION}


class NewSession(BaseModel):
    mode: str = "form"


@router.post("/sessions")
def new_session(body: NewSession, user: dict = Depends(auth.current_user)):
    if usage.sessions_block(user["id"]):
        raise HTTPException(429, "You've started a lot of valuations today. Open one from My valuations, or try again tomorrow.")
    s = db.run("""INSERT INTO intake_sessions (user_id, mode, transcript, messages) VALUES (%s, 'form', '[]', '[]') RETURNING *""",
               (user["id"],))
    return view(s)


@router.get("/drafts")
def drafts(user: dict = Depends(auth.current_user)):
    """Unfinished intakes the seller has started (said something or gave an address), newest first."""
    rows = db.all("""SELECT id, status, fields, transcript, updated_at FROM intake_sessions
                     WHERE user_id = %s AND status <> 'submitted' ORDER BY updated_at DESC LIMIT 20""", (user["id"],))
    out = []
    for r in rows:
        f = r["fields"] or {}
        if not f:
            continue
        addr = f.get("address") if f.get("address") not in (None, F.SKIP) else None
        out.append({"id": r["id"], "address": addr, "left": len(F.missing(f)), "updated_at": r["updated_at"]})
    return out


@router.get("/sessions/{sid}")
def get_session(sid: int, user: dict = Depends(auth.current_user)):
    return view(load_session(sid, user))


class FieldEdit(BaseModel):
    fields: dict


@router.put("/sessions/{sid}/fields")
def edit_fields(sid: int, body: FieldEdit, user: dict = Depends(auth.current_user)):
    s = load_session(sid, user)
    fields, meta = s["fields"] or {}, s["field_meta"] or {}
    changed = []
    for k, v in body.fields.items():
        if k in F.FIELD_KEYS and fields.get(k) != v:
            fields[k] = v
            meta[k] = {"filled_by": "seller"}
            changed.append(k)
    subject = s["subject"]
    if {"address", "additional_lots"} & set(changed):
        subject = None                                           # stale lot facts; re-resolved on lookup/submit
    s = db.run("""UPDATE intake_sessions SET fields = %s, field_meta = %s, subject = %s, status = 'review', updated_at = now()
                  WHERE id = %s RETURNING *""", (db.J(fields), db.J(meta), db.J(subject) if subject else None, sid))
    return view(s)


def _extra_lots(f: dict):
    v = f.get("additional_lots")
    return v if isinstance(v, list) and v else None


@router.post("/sessions/{sid}/resolve")
def resolve(sid: int, user: dict = Depends(auth.current_user)):
    s = load_session(sid, user)
    addr = (s["fields"] or {}).get("address")
    if not addr or addr == F.SKIP:
        raise HTTPException(400, "No address yet")
    subject = resolve_subject(addr, _extra_lots(s["fields"] or {}))
    s = db.run("UPDATE intake_sessions SET subject = %s, updated_at = now() WHERE id = %s RETURNING *", (db.J(subject), sid))
    return view(s)


def store_devsite(user_id: int, sid: int | None, inputs: dict, subject: dict, r: dict) -> int:
    v = db.run("""INSERT INTO valuations (user_id, intake_session_id, engine, structure, inputs, subject, base_ppbsf,
                  nta_multiple, structure_factor, sway, value, value_low, value_high, confidence, versions, explanation)
                  VALUES (%s,%s,'devsite',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
               (user_id, sid, r["structure"], db.J(inputs), db.J({k: v for k, v in subject.items() if k not in ("pluto",)}),
                r["base_ppbsf"], r["nta_multiple"], r["structure_factor"], r["sway"], r["value"], r["value_low"], r["value_high"],
                r["confidence"], db.J(r["versions"]), db.J({**r["explanation"], "unit": r.get("unit", "total"), "label": r.get("label")})))
    for i, c in enumerate(r["comps"], 1):
        db.run("""INSERT INTO valuation_comps (valuation_id, sale_id, rank, score, distance_km, comp_ppbsf, normalized_ppbsf,
                  weight, reason) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
               (v["id"], c["sale_id"], i, round(c["score"], 4), c["distance_km"], c["comp_ppbsf"],
                round(c["normalized_ppbsf"], 2), round(c["weight"], 4), c["reason"]))
    return v["id"]


class Submit(BaseModel):
    tc_accepted: bool


@router.post("/sessions/{sid}/submit")
def submit(sid: int, body: Submit, user: dict = Depends(auth.current_user)):
    s = load_session(sid, user)
    f = s["fields"] or {}
    gaps = F.missing(f)
    if gaps:
        raise HTTPException(400, {"message": "Some fields still need an answer", "missing": gaps})
    if not body.tc_accepted:
        raise HTTPException(400, "Please accept the terms and conditions")
    db.run("INSERT INTO tc_acceptances (user_id, intake_session_id, tc_version) VALUES (%s, %s, %s)",
           (user["id"], sid, TC_VERSION))
    ids = []
    subject = s["subject"] if (s["subject"] or {}).get("ok") else resolve_subject(f["address"], _extra_lots(f))
    if not subject.get("ok"):
        raise HTTPException(400, subject.get("error") or "Could not resolve the address")
    structures = f.get("sale_structures") if isinstance(f.get("sale_structures"), list) else ["fee"]
    structures = list(dict.fromkeys(["fee", *(structures or [])]))      # the fee value always comes first
    ars = f.get("air_rights_sf") if isinstance(f.get("air_rights_sf"), (int, float)) else None
    for r in engines.value_devsite(subject, structures, air_rights_sf=ars):
        if r.get("unavailable"):
            continue
        ids.append(store_devsite(user["id"], sid, f, subject, r))
    db.run("UPDATE intake_sessions SET status = 'submitted', subject = %s, updated_at = now() WHERE id = %s",
           (db.J(subject), sid))
    return {"valuation_ids": ids}
