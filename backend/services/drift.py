"""
Automated Data Drift Detection Engine (Week 4 Requirement).
Monitors incoming customer behavior against baseline training distributions
using Kolmogorov-Smirnov (KS) tests, Population Stability Index (PSI),
and categorical distribution divergence.
"""
from __future__ import annotations

import os
import tempfile
if "MPLCONFIGDIR" not in os.environ:
    os.environ["MPLCONFIGDIR"] = tempfile.gettempdir()

from typing import Any
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, chisquare


def calculate_psi(
    expected: np.ndarray,
    actual: np.ndarray,
    num_bins: int = 10,
    epsilon: float = 1e-4,
) -> float:
    """Calculate Population Stability Index (PSI) between expected and actual distributions."""
    if len(expected) == 0 or len(actual) == 0:
        return 0.0

    # Quantile bins based on baseline expected distribution
    percentiles = np.linspace(0, 100, num_bins + 1)
    bin_edges = np.percentile(expected, percentiles)
    bin_edges = np.unique(bin_edges)

    if len(bin_edges) < 2:
        return 0.0

    # Adjust outer edges to capture all points
    bin_edges[0] = -np.inf
    bin_edges[-1] = np.inf

    expected_counts, _ = np.histogram(expected, bins=bin_edges)
    actual_counts, _ = np.histogram(actual, bins=bin_edges)

    expected_pct = expected_counts / len(expected)
    actual_pct = actual_counts / len(actual)

    # Avoid division by zero
    expected_pct = np.where(expected_pct == 0, epsilon, expected_pct)
    actual_pct = np.where(actual_pct == 0, epsilon, actual_pct)

    psi_values = (actual_pct - expected_pct) * np.log(actual_pct / expected_pct)
    return float(np.sum(psi_values))


def detect_dataset_drift(
    baseline_df: pd.DataFrame,
    current_df: pd.DataFrame,
    feature_columns: list[str] | None = None,
    ks_alpha: float = 0.05,
    psi_warning_threshold: float = 0.10,
    psi_drift_threshold: float = 0.25,
) -> dict[str, Any]:
    """
    Detect feature and population drift between baseline and current customer datasets.
    """
    if baseline_df.empty or current_df.empty:
        raise ValueError("Both baseline and current datasets must have at least one row.")

    if feature_columns is None:
        common_cols = [c for c in baseline_df.columns if c in current_df.columns]
        feature_columns = [c for c in common_cols if c not in ["customer_id", "row_id", "Date", "segment", "conversion", "visit", "spend"]]

    feature_results = []
    drifted_features_count = 0
    warning_features_count = 0

    for col in feature_columns:
        if col not in baseline_df.columns or col not in current_df.columns:
            continue

        base_series = baseline_df[col].dropna()
        curr_series = current_df[col].dropna()

        if len(base_series) < 5 or len(curr_series) < 5:
            continue

        is_numeric = pd.api.types.is_numeric_dtype(base_series) and pd.api.types.is_numeric_dtype(curr_series)

        if is_numeric:
            base_arr = base_series.to_numpy(dtype=float)
            curr_arr = curr_series.to_numpy(dtype=float)

            # Two-sample KS test
            ks_res = ks_2samp(base_arr, curr_arr)
            ks_stat = float(ks_res.statistic)
            p_value = float(ks_res.pvalue)

            # PSI
            psi = calculate_psi(base_arr, curr_arr)

            # Shift status
            if psi > psi_drift_threshold or (p_value < ks_alpha and psi > psi_warning_threshold):
                status = "DRIFT_DETECTED"
                drifted_features_count += 1
            elif psi > psi_warning_threshold or p_value < ks_alpha:
                status = "MODERATE_SHIFT"
                warning_features_count += 1
            else:
                status = "STABLE"

            b_mean = float(np.mean(base_arr))
            c_mean = float(np.mean(curr_arr))
            shift_pct = round(((c_mean - b_mean) / b_mean * 100.0) if abs(b_mean) > 1e-6 else 0.0, 2)

            feature_results.append(
                {
                    "feature": col,
                    "type": "numeric",
                    "status": status,
                    "ks_statistic": round(ks_stat, 4),
                    "p_value": round(p_value, 5),
                    "psi": round(psi, 4),
                    "baseline_mean": round(b_mean, 2),
                    "current_mean": round(c_mean, 2),
                    "mean_shift_percent": shift_pct,
                }
            )
        else:
            # Categorical feature drift using Population Stability Index across categories
            base_counts = base_series.value_counts(normalize=True)
            curr_counts = curr_series.value_counts(normalize=True)

            all_cats = list(set(base_counts.index).union(set(curr_counts.index)))
            b_probs = np.array([base_counts.get(cat, 1e-4) for cat in all_cats], dtype=float)
            c_probs = np.array([curr_counts.get(cat, 1e-4) for cat in all_cats], dtype=float)

            b_probs = b_probs / b_probs.sum()
            c_probs = c_probs / c_probs.sum()

            cat_psi = float(np.sum((c_probs - b_probs) * np.log(c_probs / b_probs)))

            if cat_psi > psi_drift_threshold:
                status = "DRIFT_DETECTED"
                drifted_features_count += 1
            elif cat_psi > psi_warning_threshold:
                status = "MODERATE_SHIFT"
                warning_features_count += 1
            else:
                status = "STABLE"

            feature_results.append(
                {
                    "feature": col,
                    "type": "categorical",
                    "status": status,
                    "ks_statistic": None,
                    "p_value": None,
                    "psi": round(cat_psi, 4),
                    "baseline_mean": None,
                    "current_mean": None,
                    "mean_shift_percent": None,
                }
            )

    total_checked = len(feature_results)
    drift_share = drifted_features_count / max(1, total_checked)

    if drift_share > 0.3 or drifted_features_count >= 3:
        overall_status = "CRITICAL_DRIFT"
        recommendation = (
            f"Significant behavioral drift detected across {drifted_features_count} feature(s). "
            f"Customer treatment responsiveness has shifted. Retraining the Double ML causal engine is strongly recommended."
        )
    elif drifted_features_count > 0 or warning_features_count >= 2:
        overall_status = "WARNING"
        recommendation = (
            f"Moderate behavioral shift detected in {drifted_features_count + warning_features_count} feature(s). "
            f"Monitor campaign uplift closely over the next testing window."
        )
    else:
        overall_status = "HEALTHY"
        recommendation = "Customer behavioral distributions match baseline training data. Causal models remain reliable."

    return {
        "overall_status": overall_status,
        "baseline_customers": len(baseline_df),
        "current_customers": len(current_df),
        "total_features_evaluated": total_checked,
        "drifted_features_count": drifted_features_count,
        "warning_features_count": warning_features_count,
        "stable_features_count": total_checked - (drifted_features_count + warning_features_count),
        "recommendation": recommendation,
        "features": feature_results,
    }
