"""Structure comp picker linear-real-2026-11-30: linear weights tuned on real deals (models/train_structure_ranker.py)."""
FEATURES = ["dist_km", "years_before", "log_bsf_ratio", "far_diff", "same_nta", "same_family", "fit_weight", "subway_diff_km"]
WEIGHTS = [-1.7, -0.85, -0.3, 0.15, 0.3, 0.7, 0.8, -0.2]


def apply_catboost_model(x):
    return sum(a * b for a, b in zip(WEIGHTS, x))
