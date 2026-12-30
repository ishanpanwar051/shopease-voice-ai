"""Data drift monitoring engine using PSI & KS-test (plus optional Evidently wrapper)."""

from __future__ import annotations

import logging
import numpy as np

from app.ml.config import KS_ALPHA, PSI_HIGH_DRIFT, PSI_MODERATE_DRIFT

logger = logging.getLogger("shopease.ml.drift")


def compute_psi(reference: np.ndarray, current: np.ndarray, bins: int = 10) -> float:
    """
    Compute Population Stability Index (PSI) using quantile bins fit on reference data.
    <0.10: stable | 0.10..0.25: moderate shift | >=0.25: significant drift.
    """
    ref = reference[np.isfinite(reference)]
    cur = current[np.isfinite(current)]
    if ref.size < 5 or cur.size < 5:
        return 0.0

    quantiles = np.linspace(0.0, 1.0, bins + 1)
    edges = np.unique(np.quantile(ref, quantiles))
    if edges.size < 3:
        return 0.0

    edges[0] = -np.inf
    edges[-1] = np.inf
    ref_counts, _ = np.histogram(ref, bins=edges)
    cur_counts, _ = np.histogram(cur, bins=edges)

    eps = 1e-4
    ref_pct = np.clip(ref_counts / max(1, ref.size), eps, None)
    cur_pct = np.clip(cur_counts / max(1, cur.size), eps, None)
    psi = float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))
    return round(max(0.0, psi), 4)


def detect_tabular_drift(
    reference_samples: dict[str, list[float]],
    current_samples: dict[str, list[float]],
    psi_threshold: float = PSI_HIGH_DRIFT,
    ks_alpha: float = KS_ALPHA,
) -> dict[str, object]:
    """Compare reference training feature samples against current inference samples."""
    from scipy.stats import ks_2samp

    feature_results: dict[str, dict[str, object]] = {}
    drifted_count = 0
    evaluated_features = 0
    min_n = 0

    for feat, ref_vals in reference_samples.items():
        cur_vals = current_samples.get(feat, [])
        ref_arr = np.asarray([v for v in ref_vals if v is not None], dtype=float)
        cur_arr = np.asarray([v for v in cur_vals if v is not None], dtype=float)
        if ref_arr.size < 5 or cur_arr.size < 5:
            feature_results[feat] = {
                "psi": 0.0,
                "ks_stat": 0.0,
                "p_value": 1.0,
                "severity": "insufficient_data",
                "drifted": False,
                "ref_mean": round(float(ref_arr.mean()), 3) if ref_arr.size else 0.0,
                "cur_mean": round(float(cur_arr.mean()), 3) if cur_arr.size else 0.0,
            }
            continue

        evaluated_features += 1
        min_n = cur_arr.size if min_n == 0 else min(min_n, cur_arr.size)
        psi = compute_psi(ref_arr, cur_arr)
        ks_res = ks_2samp(ref_arr, cur_arr)
        ks_stat = round(float(ks_res.statistic), 4)
        p_val = round(float(ks_res.pvalue), 6)

        if psi >= psi_threshold:
            severity = "high"
            drifted = True
        elif psi >= PSI_MODERATE_DRIFT or p_val < ks_alpha:
            severity = "moderate"
            drifted = psi >= PSI_MODERATE_DRIFT and p_val < ks_alpha
        else:
            severity = "stable"
            drifted = False

        if drifted:
            drifted_count += 1

        feature_results[feat] = {
            "psi": psi,
            "ks_stat": ks_stat,
            "p_value": p_val,
            "severity": severity,
            "drifted": drifted,
            "ref_mean": round(float(ref_arr.mean()), 3),
            "cur_mean": round(float(cur_arr.mean()), 3),
        }

    drift_share = round(drifted_count / evaluated_features, 4) if evaluated_features else 0.0
    overall = drifted_count >= 1
    return {
        "report_engine": "psi_ks_scipy",
        "evaluated_features": evaluated_features,
        "sample_count": int(min_n),
        "overall_drift_detected": overall,
        "drift_share": drift_share,
        "feature_drifts": feature_results,
    }
