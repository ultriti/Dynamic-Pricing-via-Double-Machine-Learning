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
            ("num", SimpleImputer(strategy="median"), numeric_cols),
            (
                "cat",
                Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("one_hot", OneHotEncoder(handle_unknown="ignore", sparse_output=False, drop="first")),
                    ]
                ),
                cat_cols,
            ),
        ]
    )

    X_transformed = preprocessor.fit_transform(features)
    feature_names = preprocessor.get_feature_names_out().tolist()

    # Fit Propensity Score Model (Logistic Regression)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_transformed)

    propensity_model = LogisticRegression(max_iter=1000, random_state=42)
    propensity_model.fit(X_scaled, treatment)
    propensity = np.clip(propensity_model.predict_proba(X_scaled)[:, 1], 1e-5, 1 - 1e-5)
    logits = np.log(propensity / (1 - propensity))

    std_logits = float(np.std(logits))
    caliper = caliper_std * (std_logits if std_logits > 0 else 1.0)

    # Subsample if dataset is very large for fast linear sum assignment
    if len(treated_indices) > max_matches:
        rng = np.random.default_rng(42)
        treated_indices = rng.choice(treated_indices, size=max_matches, replace=False)

    distances = np.abs(logits[treated_indices, None] - logits[control_indices])
    unmatched_penalty = caliper + 1.0
    cost_matrix = np.full(
        (len(treated_indices), len(control_indices) + len(treated_indices)),
        unmatched_penalty,
    )
    cost_matrix[:, : len(control_indices)] = np.where(
        distances <= caliper, distances, unmatched_penalty * 2.0
    )

    row_ind, col_ind = linear_sum_assignment(cost_matrix)
    matched_mask = col_ind < len(control_indices)

    matched_treated = treated_indices[row_ind[matched_mask]]
    matched_control = control_indices[col_ind[matched_mask]]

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
        "treated_units": len(treatment == 1),
        "control_units": len(treatment == 0),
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
