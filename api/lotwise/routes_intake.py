"""Intake: conversation (chat or voice, Claude Sonnet 5.5) -> fields (live form) -> review (red outlines) -> manual T&C
-> valuation (development-site and/or fundamental engine)."""
import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import auth, db, engines
from . import intake_agent as agent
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
            "assistant": "rules-fallback" if (s["field_meta"] or {}).get("_fallback") else "claude",
            "asking": _asking(s)}


def _asking(s: dict) -> dict | None:
    """The field the assistant's last message asks about, for tap-to-answer buttons."""
    meta, fields = s["field_meta"] or {}, s["fields"] or {}
    key = meta.get("_asking")
    if not key or key not in F.missing(fields):
        return None
    f = next(x for x in F.FIELDS if x["key"] == key)
    return {"key": key, "kind": f["kind"], "options": f.get("options") or [], "max": f.get("max"),
            "optional": not F.is_required(f, fields), "times": (meta.get("_asks") or {}).get(key, 0)}


def save_turn(sid: int, out: dict) -> dict:
    return db.run("""UPDATE intake_sessions SET transcript = %s, messages = %s, fields = %s, field_meta = %s, subject = %s,
                     updated_at = now() WHERE id = %s RETURNING *""",
                  (db.J(out["transcript"]), db.J(out["messages"]), db.J(out["fields"]), db.J(out["field_meta"]),
                   db.J(out["subject"]) if out.get("subject") is not None else None, sid))


@router.get("/schema")
def schema():
    return {"fields": F.public_schema(), "skip_token": F.SKIP, "tc_version": TC_VERSION}


class NewSession(BaseModel):
    mode: str = "chat"


@router.post("/sessions")
def new_session(body: NewSession, user: dict = Depends(auth.current_user)):
    if usage.sessions_block(user["id"]):
        raise HTTPException(429, "You've started a lot of valuations today. Open one from My valuations, or try again tomorrow.")
    init = agent.initial_state()
    s = db.run("""INSERT INTO intake_sessions (user_id, mode, transcript, messages) VALUES (%s, %s, %s, %s) RETURNING *""",
               (user["id"], body.mode if body.mode in ("chat", "voice", "form") else "chat",
                db.J(init["transcript"]), db.J(init["messages"])))
    return view(s)


@router.get("/drafts")
def drafts(user: dict = Depends(auth.current_user)):
    """Unfinished intakes the seller has started (said something or gave an address), newest first."""
    rows = db.all("""SELECT id, status, fields, transcript, updated_at FROM intake_sessions
                     WHERE user_id = %s AND status <> 'submitted' ORDER BY updated_at DESC LIMIT 20""", (user["id"],))
    out = []
    for r in rows:
        f = r["fields"] or {}
        talked = any(m.get("role") == "user" for m in (r["transcript"] or []))
        if not talked and not f:
            continue
        addr = f.get("address") if f.get("address") not in (None, F.SKIP) else None
        out.append({"id": r["id"], "address": addr, "left": len(F.missing(f)), "updated_at": r["updated_at"]})
    return out


@router.get("/sessions/{sid}")
def get_session(sid: int, user: dict = Depends(auth.current_user)):
    return view(load_session(sid, user))


class Message(BaseModel):
    text: str


@router.post("/sessions/{sid}/message")
async def message(sid: int, body: Message, user: dict = Depends(auth.current_user)):
    s = await asyncio.to_thread(load_session, sid, user)
    out = await agent.run_turn(s, body.text.strip()[:4000], mode="chat")
    return view(await asyncio.to_thread(save_turn, sid, out))


@router.post("/sessions/{sid}/message/stream")
async def message_stream(sid: int, body: Message, user: dict = Depends(auth.current_user)):
    """Server-sent events: `delta` (reply text as it streams), `form` (live form updates), `done` (final session view)."""
    s = await asyncio.to_thread(load_session, sid, user)
    q: asyncio.Queue = asyncio.Queue()

    async def on_text(delta):
        await q.put(("delta", {"text": delta}))

    async def on_form(fields, meta, subject):
        await q.put(("form", {"fields": fields, "field_meta": {k: v for k, v in meta.items() if not k.startswith("_")},
                              "missing": F.missing(fields), "subject": subject}))

    async def work():
        try:
            out = await agent.run_turn(s, body.text.strip()[:4000], mode="chat", on_text=on_text, on_form=on_form)
            await q.put(("done", view(await asyncio.to_thread(save_turn, sid, out))))
        except Exception as e:                                   # never leave the client hanging
            await q.put(("error", {"message": type(e).__name__}))
        await q.put(None)

    async def events():
        task = asyncio.create_task(work())
        try:
            while (item := await q.get()) is not None:
                yield f"event: {item[0]}\ndata: {json.dumps(item[1], default=str)}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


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
                  weight, reason, evidence) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
               (v["id"], c["sale_id"], i, round(c["score"], 4), c["distance_km"], c["comp_ppbsf"],
                round(c["normalized_ppbsf"], 2), round(c["weight"], 4), c["reason"], c.get("evidence")))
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
    if f.get("valuation_type") == "fundamental":
        r = engines.value_fundamental(f)
        v = db.run("""INSERT INTO valuations (user_id, intake_session_id, engine, inputs, subject, value, value_low, value_high,
                      versions, explanation) VALUES (%s,%s,'fundamental',%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                   (user["id"], sid, db.J(f), db.J(subject if subject.get("ok") else {"label": f.get("address")}),
                    r["value"], r["value_low"], r["value_high"], db.J({"engine": "fundamental-v1"}),
                    db.J({k: r[k] for k in r if k not in ("value", "value_low", "value_high")})))
        ids.append(v["id"])
    else:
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
