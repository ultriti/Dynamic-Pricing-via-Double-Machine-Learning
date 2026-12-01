import numpy as np
import pandas as pd
import pytest

from backend.services.pricing import classify_causal_segments, optimize_multi_discount_pricing
from backend.services.propensity import run_propensity_score_matching
from backend.services.drift import detect_dataset_drift, calculate_psi


def test_classify_causal_segments():
    base_probs = np.array([0.02, 0.20, 0.01, 0.05])
    ite_scores = np.array([0.08, 0.001, -0.001, -0.04])

    segments, counts = classify_causal_segments(base_probs, ite_scores)

    assert segments[0] == "Persuadable"
    assert segments[1] == "Sure Thing"
    assert segments[2] == "Lost Cause"
    assert segments[3] == "Sleeping Dog"
    assert counts["Persuadable"] == 1
    assert counts["Sure Thing"] == 1
    assert counts["Lost Cause"] == 1
    assert counts["Sleeping Dog"] == 1


def test_optimize_multi_discount_pricing_budget_constraint():
    n = 20
    customer_ids = np.array([f"C_{i}" for i in range(n)])
    base_probs = np.full(n, 0.02)
    ite_10 = np.linspace(0.01, 0.15, n)
    ite_20 = ite_10 * 1.5
    budget = 50.0  # Allows only a few $10 or $20 discounts

    result = optimize_multi_discount_pricing(
        customer_ids=customer_ids,
        base_probabilities=base_probs,
        ite_discount_10=ite_10,
        ite_discount_20=ite_20,
        budget=budget,
        base_price=100.0,
        cost_per_message=0.50,
    )

    summary = result["summary"]
    prescriptions = result["prescriptions"]

    assert summary["allocated_budget"] <= budget + 1e-4
    assert len(prescriptions) == n
    assert "executive_summary" in summary
    assert "Persuadable" in summary["causal_quadrant_breakdown"]
    assert set(prescriptions["prescribed_discount"].unique()).issubset({0, 10, 20})


def test_propensity_score_matching():
    np.random.seed(42)
    n = 200
    df = pd.DataFrame(
        {
            "recency": np.random.randint(1, 12, size=n),
            "history": np.random.uniform(50, 500, size=n),
            "channel": np.random.choice(["Web", "Phone", "Multichannel"], size=n),
            "treatment": np.random.choice([0, 1], size=n, p=[0.6, 0.4]),
            "conversion": np.random.choice([0, 1], size=n, p=[0.9, 0.1]),
        }
    )

    results = run_propensity_score_matching(
        df=df,
        feature_columns=["recency", "history", "channel"],
        treatment_column="treatment",
        outcome_column="conversion",
        caliper_std=0.25,
    )

    assert results["status"] == "success"
    assert results["matched_pairs"] > 0
    assert "covariate_balance" in results
    assert "matched_causal_ate" in results
    assert "propensity_overlap" in results


def test_drift_detection_healthy_and_drifted():
    np.random.seed(42)
    baseline_df = pd.DataFrame(
        {
            "recency": np.random.normal(5, 1, 100),
            "history": np.random.normal(100, 20, 100),
            "channel": np.random.choice(["Web", "Phone"], size=100, p=[0.7, 0.3]),
        }
    )

    # Identical distribution -> Healthy
    same_df = baseline_df.copy()
    healthy_report = detect_dataset_drift(baseline_df, same_df)
    assert healthy_report["overall_status"] == "HEALTHY"

    # Heavily shifted distribution -> Drift detected
    shifted_df = pd.DataFrame(
        {
            "recency": np.random.normal(15, 3, 100),
            "history": np.random.normal(500, 50, 100),
            "channel": np.random.choice(["Web", "Phone"], size=100, p=[0.1, 0.9]),
        }
    )
    drifted_report = detect_dataset_drift(baseline_df, shifted_df)
    assert drifted_report["overall_status"] in ["WARNING", "CRITICAL_DRIFT"]
    assert drifted_report["drifted_features_count"] > 0
