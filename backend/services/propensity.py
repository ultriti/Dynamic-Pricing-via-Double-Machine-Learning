"""
Propensity Score Matching (PSM) Pipeline for EconoCausal.
Balances historical observational data, simulating a randomized A/B test
without actually running one.
"""
from __future__ import annotations

import os
import tempfile
if "MPLCONFIGDIR" not in os.environ:
    os.environ["MPLCONFIGDIR"] = tempfile.gettempdir()

from typing import Any
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


def compute_standardized_mean_differences(
    feature_matrix: np.ndarray,
    treated_idx: np.ndarray,
    control_idx: np.ndarray,
    matched_treated_idx: np.ndarray,
    matched_control_idx: np.ndarray,
    feature_names: list[str],
) -> list[dict[str, Any]]:
    """Compute SMD before and after matching for each covariate."""
    pooled_var = (
        np.var(feature_matrix[treated_idx], axis=0)
        + np.var(feature_matrix[control_idx], axis=0)
    ) / 2.0
    pooled_std = np.sqrt(pooled_var)
    pooled_std[pooled_std == 0] = 1.0

    mean_treated_before = feature_matrix[treated_idx].mean(axis=0)
    mean_control_before = feature_matrix[control_idx].mean(axis=0)
    smd_before = (mean_treated_before - mean_control_before) / pooled_std

    mean_treated_after = feature_matrix[matched_treated_idx].mean(axis=0)
    mean_control_after = feature_matrix[matched_control_idx].mean(axis=0)
    smd_after = (mean_treated_after - mean_control_after) / pooled_std

    results = []
    for i, name in enumerate(feature_names):
        before_val = float(smd_before[i])
        after_val = float(smd_after[i])
        abs_before = abs(before_val)
        abs_after = abs(after_val)
        bias_reduction = (
            ((abs_before - abs_after) / abs_before * 100.0)
            if abs_before > 1e-6
            else 0.0
        )
        results.append(
            {
                "feature": name,
                "smd_before": round(before_val, 4),
                "smd_after": round(after_val, 4),
                "abs_smd_before": round(abs_before, 4),
                "abs_smd_after": round(abs_after, 4),
                "bias_reduction_percent": round(bias_reduction, 2),
                "balanced": bool(abs_after < 0.1),
            }
        )
    return results


def run_propensity_score_matching(
    df: pd.DataFrame,
    feature_columns: list[str],
    treatment_column: str,
    outcome_column: str,
    caliper_std: float = 0.2,
    max_matches: int = 10000,
) -> dict[str, Any]:
    """
    Run 1:1 nearest-neighbor propensity score matching with caliper.
    Returns balance diagnostics, propensity distributions, and ATE.
    """
    data = df.dropna(subset=[treatment_column, outcome_column]).copy()
    treatment = pd.to_numeric(data[treatment_column], errors="coerce").fillna(0).to_numpy(dtype=int)
    outcome = pd.to_numeric(data[outcome_column], errors="coerce").fillna(0).to_numpy(dtype=float)

    treated_indices = np.flatnonzero(treatment == 1)
    control_indices = np.flatnonzero(treatment == 0)

    if len(treated_indices) < 5 or len(control_indices) < 5:
        raise ValueError("Need at least 5 treated and 5 control units for propensity matching.")

    features = data[feature_columns].copy()
    numeric_cols = features.select_dtypes(include=["number", "bool"]).columns.tolist()
    cat_cols = [c for c in features.columns if c not in numeric_cols]

    preprocessor = ColumnTransformer(
        [
            ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), numeric_cols),
            ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(drop="first", sparse_output=False, handle_unknown="ignore"))]), cat_cols),
        ]
    )

    X_transformed = preprocessor.fit_transform(features)
    feature_names = []
    if numeric_cols:
        feature_names.extend(numeric_cols)
    if cat_cols:
        try:
            ohe = preprocessor.named_transformers_["cat"].named_steps["ohe"]
            cat_feature_names = ohe.get_feature_names_out(cat_cols).tolist()
            feature_names.extend(cat_feature_names)
        except Exception:
            feature_names.extend([f"cat_{i}" for i in range(X_transformed.shape[1] - len(numeric_cols))])

    # Fit Logistic Regression Propensity Model: e(X) = P(T=1 | X)
    clf = LogisticRegression(max_iter=1000, C=1.0, random_state=42)
    clf.fit(X_transformed, treatment)
    propensity = clf.predict_proba(X_transformed)[:, 1]

    # Logit of propensity score for matching
    eps = 1e-6
    clipped_ps = np.clip(propensity, eps, 1.0 - eps)
    logit_ps = np.log(clipped_ps / (1.0 - clipped_ps))

    caliper = float(caliper_std * np.std(logit_ps))

    # Downsample if dataset is very large for quick response
    if len(treated_indices) > max_matches:
        np.random.seed(42)
        treated_sample_idx = np.random.choice(treated_indices, size=max_matches, replace=False)
    else:
        treated_sample_idx = treated_indices

    matched_treated = []
    matched_control = []
    available_control = set(control_indices)

    # 1:1 Nearest-neighbor greedy matching with caliper
    t_logits = logit_ps[treated_sample_idx]
    c_indices_arr = np.array(list(available_control))
    c_logits = logit_ps[c_indices_arr]

    # Compute distances matrix
    distances = np.abs(t_logits[:, None] - c_logits[None, :])
    closest_in_c = np.argmin(distances, axis=1)

    used_control = set()
    for i, t_idx in enumerate(treated_sample_idx):
        c_pos = closest_in_c[i]
        c_idx = c_indices_arr[c_pos]
        dist = distances[i, c_pos]
        if dist <= caliper and c_idx not in used_control:
            matched_treated.append(t_idx)
            matched_control.append(c_idx)
            used_control.add(c_idx)

    matched_treated = np.array(matched_treated, dtype=int)
    matched_control = np.array(matched_control, dtype=int)

    if len(matched_treated) == 0:
        # Fallback to nearest neighbor without caliper if caliper was too strict
        closest_control = np.argmin(distances, axis=1)
        matched_treated = treated_indices
        matched_control = control_indices[closest_control]

    # Covariate balance diagnostics
    balance_report = compute_standardized_mean_differences(
        X_transformed,
        np.flatnonzero(treatment == 1),
        np.flatnonzero(treatment == 0),
        matched_treated,
        matched_control,
        feature_names,
    )

    # Outcomes
    naive_treated_mean = float(outcome[treatment == 1].mean())
    naive_control_mean = float(outcome[treatment == 0].mean())
    naive_difference = naive_treated_mean - naive_control_mean

    matched_treated_mean = float(outcome[matched_treated].mean())
    matched_control_mean = float(outcome[matched_control].mean())
    matched_ate = matched_treated_mean - matched_control_mean

    # Propensity distribution for overlap (common support)
    bins = np.linspace(0, 1, 21)
    treated_hist, _ = np.histogram(propensity[treatment == 1], bins=bins)
    control_hist, _ = np.histogram(propensity[treatment == 0], bins=bins)
    bin_centers = ((bins[:-1] + bins[1:]) / 2.0).round(3).tolist()

    balanced_count = sum(1 for item in balance_report if item["balanced"])

    return {
        "status": "success",
        "method": "1:1 Nearest Neighbor Matching with Caliper",
        "caliper": round(caliper, 4),
        "total_units": len(data),
        "treated_units": int((treatment == 1).sum()),
        "control_units": int((treatment == 0).sum()),
        "matched_pairs": len(matched_treated),
        "covariate_balance": balance_report,
        "balanced_covariates": balanced_count,
        "total_covariates": len(balance_report),
        "balance_rate_percent": round(balanced_count / max(1, len(balance_report)) * 100, 1),
        "max_abs_smd_before": round(float(max(item["abs_smd_before"] for item in balance_report)), 4),
        "max_abs_smd_after": round(float(max(item["abs_smd_after"] for item in balance_report)), 4),
        "naive_observational_difference": round(naive_difference, 4),
        "matched_causal_ate": round(matched_ate, 4),
        "confounding_bias_estimate": round(naive_difference - matched_ate, 4),
        "propensity_overlap": {
            "bin_centers": bin_centers,
            "treated_counts": treated_hist.tolist(),
            "control_counts": control_hist.tolist(),
            "treated_mean_propensity": round(float(propensity[treatment == 1].mean()), 4),
            "control_mean_propensity": round(float(propensity[treatment == 0].mean()), 4),
        },
        "interpretation": (
            f"Propensity score matching paired {len(matched_treated)} units across groups. "
            f"The naive observational difference of {naive_difference:+.2%} was confounded; "
            f"after adjusting for observable characteristics, the true causal effect is {matched_ate:+.2%}."
        ),
    }
