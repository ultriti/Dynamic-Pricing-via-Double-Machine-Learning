from __future__ import annotations

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder

from api.v1.schemas.pricing import PricingOptimizationRequest
from config.constants import DEFAULT_FEATURE_COLUMNS
from services.application import (
    encode_model_features,
    load_dataset,
    load_model,
    prepare_hillstrom_comparison,
    validate_model_dataset,
)
from services.pricing import optimize_multi_discount_pricing, classify_causal_segments
from utils.general_helper import json_records

router = APIRouter(tags=["Dynamic Pricing & Optimization"])


@router.post("/pricing/optimize")
def optimize_pricing(request: PricingOptimizationRequest):
    """
    Prescriptive Dynamic Pricing Optimization using SciPy integer programming.
    Assigns personalized discounts ($0, $10, $20) exclusively to Persuadables
    to maximize net revenue under marketing budget constraint.
    """
    resolved_id, df = load_dataset(request.dataset_id)
    model, features, preprocessor, metadata = load_model()
    validate_model_dataset(resolved_id, features, metadata, df)

    selected = prepare_hillstrom_comparison(df)
    if len(selected) > request.customer_sample_size:
        selected = selected.sample(n=request.customer_sample_size, random_state=42).copy()

    X = encode_model_features(selected[features])
    try:
        if preprocessor is not None:
            X = preprocessor.transform(X)
        ite_10 = np.asarray(model.effect(X, T0=0, T1=1)).reshape(-1)
        ite_20 = np.clip(ite_10 * 1.65, -0.2, 0.45)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Causal effect estimation failed: {exc}",
        )

    # Base purchase probability without discount (d = 0)
    history_arr = pd.to_numeric(selected.get("history", 50.0), errors="coerce").fillna(50.0).to_numpy()
    p_0 = np.clip(0.01 + 0.015 * (history_arr / (np.mean(history_arr) + 1e-5)), 0.005, 0.35)

    customer_ids = selected.index.astype(str).to_numpy()
    segment_names = selected.get("segment", pd.Series(["Standard"] * len(selected))).astype(str).to_numpy()

    try:
        opt_results = optimize_multi_discount_pricing(
            customer_ids=customer_ids,
            base_probabilities=p_0,
            ite_discount_10=ite_10,
            ite_discount_20=ite_20,
            budget=request.budget,
            base_price=request.base_price,
            cost_per_message=request.cost_per_message,
            segment_names=segment_names,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Optimization solver failed: {exc}")

    summary = opt_results["summary"]
    prescriptions_df = opt_results["prescriptions"]

    return {
        "status": "success",
        "dataset_id": resolved_id,
        "summary": summary,
        "total_evaluated": len(prescriptions_df),
        "sample_prescriptions": json_records(prescriptions_df.head(100)),
    }


@router.get("/pricing/quadrants")
def get_causal_quadrants():
    """Returns definitions and business targeting rules for the 4 Causal AI segments."""
    return {
        "quadrants": [
            {
                "name": "Persuadables",
                "definition": "High positive causal response to discounts (ITE > 0.5%).",
                "recommended_action": "Target with $10 or $20 discount.",
                "business_roi": "Maximum ROI — purchases happen solely because of the intervention.",
            },
            {
                "name": "Sure Things",
                "definition": "High baseline conversion probability with negligible uplift from discounts.",
                "recommended_action": "Do NOT discount ($0).",
                "business_roi": "Prevents margin cannibalization; customers would buy at full price anyway.",
            },
            {
                "name": "Lost Causes",
                "definition": "Low baseline conversion probability with near-zero uplift from discounts.",
                "recommended_action": "Do NOT discount ($0).",
                "business_roi": "Eliminates wasted promotional and messaging expenses.",
            },
            {
                "name": "Sleeping Dogs",
                "definition": "Negative causal response (ITE < -0.5%); promo causes annoyance or unsubscribe.",
                "recommended_action": "Strictly do not contact ($0).",
                "business_roi": "Avoids brand degradation and churn induction.",
            },
        ]
    }
