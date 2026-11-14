from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from typing import Optional

from config.settings import MODEL_PATH, MODEL_VERSIONS_DIR
from services.application import active_model_path, encode_model_features, load_dataset, load_model, validate_model_dataset
from utils.general_helper import json_records


router = APIRouter(tags=["Models"])


@router.get("/model/status")
def model_status():
    model_path = active_model_path()
    return {
        "model_id": model_path.stem,
        "model_file": str(model_path),
        "exists": model_path.is_file(),
    }

@router.get("/model/list")
def list_models():
    model_versions = []
    for metadata_path in sorted(
        MODEL_VERSIONS_DIR.glob("causal_forest_*.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    ):
        model_path = metadata_path.with_suffix(".joblib")
        model_versions.append(
            {
                "model_id": model_path.stem,
                "model_file": model_path.name,
                "exists": model_path.is_file(),
                "metadata": json.loads(metadata_path.read_text(encoding="utf-8")),
            }
        )
    if not model_versions and MODEL_PATH.is_file():
        model_versions.append(
            {
                "model_id": MODEL_PATH.stem,
                "model_file": MODEL_PATH.name,
                "exists": True,
                "metadata": None,
            }
        )
    return {"total": len(model_versions), "models": model_versions}

@router.get("/model/info")
def model_info():
    model, features, preprocessor, metadata = load_model()
    return {
        "model_id": active_model_path().stem,
        "model_class": type(model).__name__,
        "feature_columns": features,
        "has_preprocessor": preprocessor is not None,
        "outcome": metadata.get("outcome"),
        "treatment_definition": metadata.get("treatment_definition"),
        "dataset_id": metadata.get("dataset_id"),
        "model_version": metadata.get("model_version"),
        "trained_at": metadata.get("trained_at"),
        "metadata_available": bool(metadata),
    }

@router.get("/model/ite")
def model_ite(dataset_id: Optional[str] = None):
    """Estimate ITEs for uploaded data using the saved model."""
    resolved_id, df = load_dataset(dataset_id)
    model, features, preprocessor, metadata = load_model()
    validate_model_dataset(resolved_id, features, metadata, df)

    missing = [col for col in features if col not in df.columns]
    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Dataset is missing model feature columns.",
                "missing_features": missing,
                "expected_features": features,
            },
        )

    # Only score the Women's Email and No Email rows for this binary model.
    selected = prepare_hillstrom_comparison(df)
    X = encode_model_features(selected[features])

    try:
        if preprocessor is not None:
            X = preprocessor.transform(X)
        effects = np.asarray(model.effect(X, T0=0, T1=1)).reshape(-1)
        if len(effects) != len(selected) or not np.isfinite(effects).all():
            raise ValueError("Model returned invalid treatment-effect values.")
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=(
                "ITE inference failed. The model must be an EconML estimator with "
                "an effect(X, T0=0, T1=1) method, and features/preprocessing must "
                f"match training. Details: {exc}"
            ),
        )

    results = pd.DataFrame(
        {
            "row_id": selected.index.astype(str),
            "treatment_group": selected["segment"].astype(str).values,
            "ite": effects,
        }
    )
    results["effect_percentage_points"] = results["ite"] * 100

    return {
        "model_id": active_model_path().stem,
        "dataset_id": resolved_id,
        "treatment": "Womens E-Mail (T=1) vs No E-Mail (T=0)",
        "outcome": "conversion",
        "customers_scored": int(len(results)),
        "mean_ite": float(results["ite"].mean()),
        "positive_effect_count": int((results["ite"] > 0).sum()),
        "negative_effect_count": int((results["ite"] < 0).sum()),
        "customers": json_records(results),
        "warning": (
            "ITE values are model estimates, not known individual counterfactuals. "
            "Use only if the uploaded dataset is compatible with training data."
        ),
    }

@router.get("/model/uplift-data")
def uplift_data(dataset_id: Optional[str] = None):
    """
    Return scored rows and observed outcomes to support frontend uplift/Qini charts.
    This endpoint supplies data; it does not claim that a Qini score has been validated.
    """
    resolved_id, df = load_dataset(dataset_id)
    required = ["segment", "conversion"]
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise HTTPException(status_code=400, detail={"missing_columns": missing})

    model, features, preprocessor, metadata = load_model()
    validate_model_dataset(resolved_id, features, metadata, df)
    missing_features = [col for col in features if col not in df.columns]
    if missing_features:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Missing model features.",
                "missing_features": missing_features,
            },
        )

    selected = prepare_hillstrom_comparison(df)
    selected["conversion"] = pd.to_numeric(selected["conversion"], errors="coerce")
    selected = selected.dropna(subset=["conversion"])
    X = encode_model_features(selected[features])

    try:
        if preprocessor is not None:
            X = preprocessor.transform(X)
        effects = np.asarray(model.effect(X, T0=0, T1=1)).reshape(-1)
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail=f"Could not score rows for uplift analysis: {exc}"
        )

    result = pd.DataFrame(
        {
            "row_id": selected.index.astype(str),
            "treatment": selected["email_treatment"].astype(int).values,
            "outcome": selected["conversion"].astype(float).values,
            "ite": effects,
        }
    ).sort_values("ite", ascending=False)

    result["population_fraction"] = np.arange(1, len(result) + 1) / max(len(result), 1)
    return {
        "dataset_id": resolved_id,
        "rows": json_records(result),
        "note": (
            "Use this scored data to calculate uplift/Qini metrics with a validated "
            "method. Do not evaluate causal uplift on the same data used to fit the model."
        ),
    }
