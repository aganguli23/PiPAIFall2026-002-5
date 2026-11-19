"""Referral matcher. rules-v1 (live): score each partner of the requested type on borough coverage, license status,
specialty keywords that fit the deal, logged deal history and desk-research depth. Your trained matcher replaces
`score()` by registering model_registry.referral_matcher with kind='trained' and dropping
api/lotwise/model_store/referral_matcher.py (function score(features: dict) -> float)."""
import importlib
import re

from . import db

DEAL_WORDS = {"fee": ["development", "land", "site", "investment sales", "multifamily"],
              "ground_lease": ["ground lease", "leasehold", "net lease"],
              "air_rights": ["air rights", "development rights", "zoning lot", "transfer"]}
TYPE_WORDS = {"attorney": ["real estate", "land use", "zoning", "transactional"],
              "zoning_consultant": ["zoning", "land use", "far"], "expediter": ["dob", "permit", "filing"],
              "surveyor": ["survey", "alta", "boundary"], "photographer": ["aerial", "drone", "architectural"]}


def features(p: dict, subject: dict, structures: list[str]) -> dict:
    # Registry rows keep the business address in notes, so only researched text counts as specialties.
    spec = " ".join(str(x or "") for x in (p.get("specialties"), p.get("notes") if p.get("source") != "nys_dos" else "")).lower()
    borough = (subject.get("borough") or "").lower()
    boroughs = [b.lower() for b in (p.get("boroughs") or [])]
    words = sum((DEAL_WORDS.get(s, []) for s in structures), []) + TYPE_WORDS.get(p["partner_type"], [])
    return {"borough_match": 1.0 if borough and any(borough.startswith(b[:5]) or b.startswith(borough[:5]) for b in boroughs) else 0.0,
            "citywide": 1.0 if len(boroughs) >= 5 else 0.0,
            "license_active": 1.0 if p.get("license_active") is not False else 0.0,
            "specialty_hits": float(sum(1 for w in words if re.search(rf"\b{re.escape(w)}\b", spec))),
            "deals": float(p.get("deals") or 0),
            "desk_research": 1.0 if p.get("source") == "desk_research" else 0.0,
            "has_website": 1.0 if p.get("website") else 0.0}


def rules_score(f: dict) -> float:
    return (2.0 * f["borough_match"] + 0.8 * f["citywide"] + 1.5 * f["license_active"] + 1.2 * min(f["specialty_hits"], 3)
            + 0.6 * min(f["deals"], 5) + 1.0 * f["desk_research"] + 0.3 * f["has_website"])


def scorer():
    row = db.one("SELECT version, kind, active FROM model_registry WHERE name = 'referral_matcher'")
    if row and row["active"] and row["kind"] == "trained":
        try:
            return importlib.import_module("lotwise.model_store.referral_matcher").score, row["version"]
        except Exception:
            pass
    return rules_score, "rules-v1"


def reasons(f: dict) -> str:
    bits = []
    if f["borough_match"]:
        bits.append("works in your borough")
    elif f["citywide"]:
        bits.append("covers all of NYC")
    if f["license_active"]:
        bits.append("active NYS license")
    if f["specialty_hits"]:
        bits.append("specializes in this kind of deal")
    if f["deals"]:
        bits.append(f"{int(f['deals'])} logged comparable deals")
    return ", ".join(bits) or "licensed professional"


def match(subject: dict, structures: list[str], partner_type: str, k: int = 3) -> tuple[list[dict], str]:
    """Candidates come from SQL with a borough-first prefilter (the registry has ~20k brokers), then get scored."""
    borough = subject.get("borough") or ""
    rows = db.all("""SELECT p.*, (SELECT count(*) FROM partner_deals d WHERE d.partner_id = p.id) AS deals FROM partners p
                     WHERE p.partner_type = %s AND coalesce(p.license_active, true)
                     ORDER BY (p.source = 'desk_research') DESC,
                              (%s = ANY(p.boroughs) OR cardinality(p.boroughs) >= 5) DESC, random()
                     LIMIT 300""", (partner_type, borough))
    fn, version = scorer()
    scored = []
    for p in rows:
        f = features(p, subject, structures)
        scored.append((fn(f), f, p))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [{"id": p["id"], "partner_type": p["partner_type"], "name": p["name"], "firm": p["firm"], "website": p["website"],
             "county": p["county"], "license_type": p["license_type"], "score": round(s, 2), "reasons": reasons(f)}
            for s, f, p in scored[:k]], version
