"""Pricing parameters set by the team in the admin console (NTA multiples, structure factors, settings)."""
from .. import db

DEFAULTS = {
    # MVP v1 picker rules: always 5 fee comps sold within the 2 years before the valuation date. If a date has fewer than
    # 5 anywhere in the city (early 2016), the window widens step by step and the valuation says so.
    "comp_rules": {"fee_k": 5, "window_years": 2, "fallback_years": [3, 5], "min_candidates": 25},
    # Up to 3 real same-structure comps within 1 mile, also within the 2 years before the date. Each pulls the structure
    # multiple toward its own implied multiple by weight_per_comp x fit_weight, capped in total.
    # Structure value per unit = fit-weighted geometric blend of those comps' own $/SF with an anchor (fee $/BSF x NTA
    # structure multiple) that counts as anchor_k comps. anchor_k, prior_n and band_log were tuned by leave-one-out
    # backtests on the real Manhattan comps (models/structure_anchor_study.py, 2026-11-19): air rights lean on nearby
    # deals, ground leases lean on the calibrated multiple because rent per BSF varies a lot between lots.
    "structure_rules": {"k": 3, "max_km": 1.609, "window_years": 2,
                        "anchor_k": {"air_rights": 0.25, "ground_lease": 2.0},
                        "prior_n": {"air_rights": 3.0, "ground_lease": 12.0}, "neighbor_w": 0.5,
                        "band_log": {"air_rights": 0.46, "ground_lease": 0.90}},
    "fundamental": {"range_pct": 0.10},
}
# Broker priors the structure multiples shrink toward: air rights price / fee land value per BSF, ground lease year-1
# rent / fee land value. Fee is 1.0 by definition.
PRIORS = {"fee": 1.0, "air_rights": 0.50, "ground_lease": 0.04}


def setting(key: str) -> dict:
    return {**DEFAULTS.get(key, {}), **(db.setting(key) or {})}


def nta_multiples() -> dict[str, float]:
    return {r["nta_code"]: float(r["multiple"]) for r in db.all("SELECT nta_code, multiple FROM nta_multiples")}


def nta_multiple(nta_code: str | None) -> tuple[float, bool]:
    """(multiple, is_placeholder). Unknown NTA -> 1.0 placeholder."""
    row = db.one("SELECT multiple, is_placeholder FROM nta_multiples WHERE nta_code = %s", (nta_code,))
    return (float(row["multiple"]), bool(row["is_placeholder"])) if row else (1.0, True)


def structure_factor(structure: str) -> tuple[float, bool]:
    row = db.one("SELECT factor, is_placeholder FROM structure_factors WHERE structure = %s", (structure,))
    return (float(row["factor"]), bool(row["is_placeholder"])) if row else (1.0, True)


def structure_multiple(nta_code: str | None, structure: str) -> tuple[float, dict]:
    """Calibrated multiple for a structure in an NTA. Falls back to the Manhattan-wide level, then the broker prior."""
    row = db.one("SELECT multiple, n_comps, eff_weight, spread, prior FROM nta_structure_multiples WHERE nta_code = %s AND structure = %s",
                 (nta_code, structure))
    if row:
        return float(row["multiple"]), {"kind": "nta", "n_comps": row["n_comps"], "eff_weight": float(row["eff_weight"] or 0),
                                        "spread": float(row["spread"]) if row["spread"] is not None else None}
    sf, placeholder = structure_factor(structure)
    if not placeholder:
        return sf, {"kind": "manhattan", "n_comps": 0, "eff_weight": 0.0, "spread": None}
    return PRIORS[structure], {"kind": "prior", "n_comps": 0, "eff_weight": 0.0, "spread": None}
