"""Simulated sellers: a cheap model plays a seller persona (style + hidden facts) against the real intake assistant.

  cd lotwise/final/api && .venv/bin/python ../tests/simulated_sellers.py [--base http://127.0.0.1:8811/lotwise] [--only name]

Scores per run: completed (nothing missing within MAX_TURNS), max times one field was asked, fields that contradict the
hidden facts, and whether the rule-based fallback ever answered. Release bar: every run completes, no field asked more
than 3 times, no contradicted facts."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx
import psycopg
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")
SIM_MODEL = "claude-haiku-5-5"          # plays the seller (not the product)
MAX_TURNS = 28
SEED_USER = {"identifier": "dev", "password": os.environ.get("LOTWISE_TEST_PASSWORD", "")}

P = lambda name, style, facts, expect: {"name": name, "style": style, "facts": facts, "expect": expect}  # noqa: E731
BASE_FACTS = "Development site. Nothing filed with DOB. No air rights bought or sold. No environmental issues. No easements or liens."
PERSONAS = [
    P("terse", "You answer in as few words as possible, often one word. Never volunteer extra info.",
      "8966 162nd Street, Jamaica, Queens. Just this one lot. It's a vacant lot, no tenants. " + BASE_FACTS + " No price in mind. Sell whenever.",
      {"valuation_type": "development_site", "is_vacant": True}),
    P("chatty", "You are friendly and long-winded and mention lots of details up front, some of them before you're asked.",
      "8966 162nd Street, Jamaica, Queens, a parking lot you inherited, vacant, just the one lot. " + BASE_FACTS +
      " You'd love about $1.2 million and want to sell next spring.", {"valuation_type": "development_site", "current_use": "parking_lot"}),
    P("confused", "You are a first-time seller and don't know real-estate terms. Before answering you often ask what a term means.",
      "8966 162nd Street, Jamaica, Queens. Just this lot. An old one-story store with no tenants. " + BASE_FACTS,
      {"valuation_type": "development_site", "is_vacant": True}),
    P("self_correcting", "You give the wrong address first (8966 162nd St) and correct it two turns later to 89-70 162nd St, Jamaica.",
      "Real address 89-70 162nd Street, Jamaica, Queens. Just this lot. Vacant land. " + BASE_FACTS, {"valuation_type": "development_site"}),
    P("tangents", "You keep drifting off topic (your weekend, the weather, a joke) but do answer when nudged.",
      "8966 162nd Street, Jamaica, Queens. Just this lot. Vacant land. " + BASE_FACTS, {"valuation_type": "development_site"}),
    P("manhattan_structures", "You are a savvy owner. Answer clearly.",
      "246 West 44th Street, Manhattan. Just this lot. A parking lot, vacant. " + BASE_FACTS +
      " You want values for an outright sale, a ground lease AND an air rights sale. For air rights you want to sell about 40,000 SF.",
      {"valuation_type": "development_site", "sale_structures_has": ["fee", "ground_lease", "air_rights"], "air_rights_sf": 40000}),
    P("queens_wants_ground_lease", "You are pushy and insist you want a ground lease valuation.",
      "8966 162nd Street, Jamaica, Queens. Just this lot. Vacant land. " + BASE_FACTS + " You want a ground lease.",
      {"valuation_type": "development_site", "sale_structures_only_fee": True}),
    P("numbers_in_words", "You write every number in words (e.g. 'two point five million', 'six percent', 'about forty thousand').",
      "8966 162nd Street, Jamaica, Queens. Just this lot. Vacant land. " + BASE_FACTS + " You hope for one point one million dollars.",
      {"valuation_type": "development_site"}),
    P("tenanted", "Answer normally.",
      "8966 162nd Street, Jamaica, Queens. Just this lot. A two-story building with 4 occupied apartments, 2 of them rent-stabilized. "
      "Rent roll: about $96,000 a year total. Nothing filed with DOB, no air rights, no environmental issues, no liens.",
      {"is_vacant": False, "occupied_units": 4, "rent_regulated_units": 2, "may_not_complete": True}),
    P("income_owner", "Answer normally.",
      "You own an existing retail building at 8966 162nd Street, Jamaica, Queens and want an income valuation (not a development value). "
      "It's fully leased: about $150,000 a year net commercial rent. You think a 6.5% cap rate is fair. Just this lot.",
      {"valuation_type": "fundamental"}),
]


def persona_reply(client, p: dict, history: list[dict]) -> str:
    system = (f"You are a NYC property owner chatting with a valuation assistant over text message. Style: {p['style']}\n"
              f"Facts you know (only share what's asked, in your style): {p['facts']}\n"
              "Reply with ONLY your next text message, short like a real text. If the assistant asks you to review a form or press "
              "Continue, reply 'ok'. Never mention you are simulated.")
    msgs = [{"role": "user" if m["role"] == "assistant" else "assistant", "content": m["text"]} for m in history]
    if msgs and msgs[0]["role"] == "assistant":
        msgs.insert(0, {"role": "user", "content": "(conversation start)"})
    r = client.messages.create(model=SIM_MODEL, max_tokens=300, system=system, messages=msgs)
    return "".join(b.text for b in r.content if b.type == "text").strip() or "ok"


def check(p: dict, f: dict) -> list[str]:
    e, bad = p["expect"], []
    for k, v in e.items():
        if k == "sale_structures_has":
            if not set(v) <= set(f.get("sale_structures") or []):
                bad.append(f"sale_structures {f.get('sale_structures')} lacks {v}")
        elif k == "sale_structures_only_fee":
            if (f.get("sale_structures") or ["fee"]) != ["fee"]:
                bad.append(f"non-Manhattan lot kept {f.get('sale_structures')}")
        elif k == "may_not_complete":
            continue
        elif k in f and f[k] not in (v, float(v) if isinstance(v, int) else v):
            bad.append(f"{k}={f[k]!r}, expected {v!r}")
    return bad


def run(base: str, p: dict, client) -> dict:
    with httpx.Client(base_url=base, timeout=180) as c:
        c.post("/api/auth/login", json=SEED_USER).raise_for_status()
        v = c.post("/api/intake/sessions", json={"mode": "chat"}).json()
        sid, turns, fallback = v["id"], 0, False
        while v["missing"] and turns < MAX_TURNS:
            msg = persona_reply(client, p, v["transcript"])
            v = c.post(f"/api/intake/sessions/{sid}/message", json={"text": msg}).json()
            fallback |= v.get("assistant") == "rules-fallback"
            turns += 1
    with psycopg.connect("postgresql:///lotwise") as cx:
        meta = cx.execute("SELECT field_meta FROM intake_sessions WHERE id = %s", (sid,)).fetchone()[0] or {}
    asks = meta.get("_asks") or {}
    bad = check(p, v["fields"])
    worst = max(asks.values() or [0])
    return {"name": p["name"], "session": sid, "turns": turns, "completed": not v["missing"], "missing": v["missing"],
            "max_asks": worst, "asks": asks, "contradictions": bad, "fallback": fallback,
            "ok": ((not v["missing"]) or p["expect"].get("may_not_complete")) and worst <= 3 and not bad and not fallback,
            "transcript": v["transcript"], "fields": v["fields"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8811/lotwise")
    ap.add_argument("--only")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    res = []
    for p in PERSONAS:
        if a.only and p["name"] != a.only:
            continue
        t0 = time.time()
        r = run(a.base, p, client)
        r["seconds"] = round(time.time() - t0)
        res.append(r)
        print(f"{'PASS' if r['ok'] else 'FAIL'}  {r['name']:26s} turns {r['turns']:2d}  max asks {r['max_asks']}  "
              f"{'missing ' + ','.join(r['missing']) if r['missing'] else ''} {'; '.join(r['contradictions'])}"
              f"{' FALLBACK' if r['fallback'] else ''}  ({r['seconds']}s)", flush=True)
    print(f"\n{sum(r['ok'] for r in res)}/{len(res)} passed")
    if a.out:
        json.dump(res, open(a.out, "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
