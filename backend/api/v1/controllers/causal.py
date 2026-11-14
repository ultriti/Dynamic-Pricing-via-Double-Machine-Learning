from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import joblib
import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder

from config.constants import CAUSAL_REQUIRED_COLUMNS, DEFAULT_FEATURE_COLUMNS, HILLSTROM_COLUMNS
from config.settings import MODEL_PATH, MODEL_VERSIONS_DIR
from services.causal import train_dml_analysis
from services.dowhy_compat import load_causal_model
from services.application import check_hillstrom_schema, load_dataset, prepare_hillstrom_comparison
from services.propensity import run_propensity_score_matching
from api.v1.schemas.propensity import PropensityMatchingRequest
from utils.general_helper import json_records


router = APIRouter(tags=["Causal analysis"])


@router.get("/causal/dag")
def causal_dag():
    """
    DAG for the Hillstrom comparison:
    customer features -> treatment, customer features -> conversion,
    treatment -> conversion.
    `visit` is omitted because it occurs after treatment.
    """
    graph = """
    digraph {
        recency -> email_treatment;
        history -> email_treatment;
        history_segment -> email_treatment;
        mens -> email_treatment;
        womens -> email_treatment;
        zip_code -> email_treatment;
        newbie -> email_treatment;
        channel -> email_treatment;

        recency -> conversion;
        history -> conversion;
        history_segment -> conversion;
        mens -> conversion;
        womens -> conversion;
        zip_code -> conversion;
        newbie -> conversion;
        channel -> conversion;

        email_treatment -> conversion;
    }
    """
    nodes = [
        {"id": feature, "label": feature, "role": "confounder"}
        for feature in DEFAULT_FEATURE_COLUMNS
    ]
    nodes.extend(
        [
            {
                "id": "email_treatment",
                "label": "Email treatment",
                "role": "treatment",
            },
            {"id": "conversion", "label": "Conversion", "role": "outcome"},
        ]
    )
    edges = [
        {"source": feature, "target": target}
        for feature in DEFAULT_FEATURE_COLUMNS
        for target in ["email_treatment", "conversion"]
    ]
    edges.append({"source": "email_treatment", "target": "conversion"})
    return {
        "treatment": "email_treatment (Womens E-Mail=1, No E-Mail=0)",
        "outcome": "conversion",
        "confounders": DEFAULT_FEATURE_COLUMNS,
        "nodes": nodes,
        "edges": edges,
        "excluded_post_treatment_variable": "visit",
        "dot_graph": graph,
        "note": (
            "This graph encodes the chosen assumptions; it does not prove "
            "that all confounders have been measured."
        ),
    }

@router.get("/causal/identify")
def identify_causal_effect(dataset_id: str = Query(...)):
    """Use DoWhy to identify an average effect for Womens E-Mail vs No E-Mail."""
    try:
        CausalModel = load_causal_model()
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail="DoWhy is not installed. Install it with: pip install dowhy",
        )

    resolved_id, df = load_dataset(dataset_id)
    required = DEFAULT_FEATURE_COLUMNS + ["segment", "conversion"]
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Dataset lacks columns needed for causal identification.",
                "missing": missing,
            },
        )

    selected = prepare_hillstrom_comparison(df)
    selected["conversion"] = pd.to_numeric(selected["conversion"], errors="coerce")
    selected = selected.dropna(subset=["conversion"])
    if selected.empty or selected["email_treatment"].nunique() < 2:
        raise HTTPException(
            status_code=400,
            detail="Need both treatment and control rows with valid conversion outcomes.",
        )

    # DoWhy's common_causes should be columns in the provided data.
    # Categorical features are retained as strings here for identification.
    causal_data = selected[
        DEFAULT_FEATURE_COLUMNS + ["email_treatment", "conversion"]
    ].copy()
    graph = """
    digraph {
        recency -> email_treatment; history -> email_treatment;
        history_segment -> email_treatment; mens -> email_treatment;
        womens -> email_treatment; zip_code -> email_treatment;
        newbie -> email_treatment; channel -> email_treatment;
        recency -> conversion; history -> conversion;
        history_segment -> conversion; mens -> conversion;
        womens -> conversion; zip_code -> conversion;
        newbie -> conversion; channel -> conversion;
        email_treatment -> conversion;
    }
    """
    try:
        model = CausalModel(
            data=causal_data,
            treatment="email_treatment",
            outcome="conversion",
            graph=graph,
        )
        estimand = model.identify_effect()
        
        return {
            "dataset_id": resolved_id,
            "treatment": "Womens E-Mail vs No E-Mail",
            "outcome": "conversion",
            "identified_estimand": (
                "E[conversion | email_treatment=1, X] - "
                "E[conversion | email_treatment=0, X]"
            ),
            "adjustment_set": DEFAULT_FEATURE_COLUMNS,
            "estimand_method": "Backdoor adjustment",
            "warning": "Identification depends on the supplied DAG and measured-confounder assumptions.",
        }
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail=f"DoWhy identification failed: {exc}"
        )

@router.post("/causal/train")
def train_causal_model(dataset_id: str = Query(...)):
    """Fit an EconML DML forest and evaluate uplift with out-of-fold predictions."""
    resolved_id, df = load_dataset(dataset_id)
    try:
        result = train_dml_analysis(df, DEFAULT_FEATURE_COLUMNS)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"DML training or out-of-fold evaluation failed: {exc}",
        ) from exc

    model = result.pop("_model")
    preprocessor = result.pop("_preprocessor")
    feature_columns = result.pop("_feature_columns")

    customers = result.pop("customers", [])
    result["customers"] = customers
    version_id = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "_"
        + uuid4().hex[:8]
    )
    model_path = MODEL_VERSIONS_DIR / f"causal_forest_{version_id}.joblib"
    MODEL_VERSIONS_DIR.mkdir(parents=True, exist_ok=True)

    model_metadata = {
        "model_version": version_id,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset_id": resolved_id,
        "treatment_definition": result.get("treatment"),
        "outcome": result.get("outcome"),
        "feature_columns": feature_columns,
        "feature_schema": {
            column: str(df[column].dtype) for column in feature_columns
        },
        "model_type": result.get("estimator"),
        "training_configuration": {
            "random_state": 42,
            "cross_fitting_folds": 3,
            "evaluation_folds": result.get("evaluation_folds"),
            "qini_bootstrap_samples": result.get("qini_bootstrap_samples"),
        },
        "evaluation_metrics": {
            "qini_coefficient": result.get("qini_coefficient"),
            "evaluation_customers": result.get("evaluation_customers"),
            "treatment_propensity": result.get("treatment_propensity"),
        },
    }
    joblib.dump(
        {
            "model": model,
            "preprocessor": preprocessor,
            "feature_columns": feature_columns,
            "metadata": model_metadata,
        },
        model_path,
    )
    model_path.with_suffix(".json").write_text(
        json.dumps(jsonable_encoder(model_metadata), allow_nan=False),
        encoding="utf-8",
    )

    return {
        "dataset_id": resolved_id,
        "model_id": model_path.stem,
        "model_version": version_id,
        **result,
    }


@router.post("/causal/propensity-matching")
def propensity_score_matching(request: PropensityMatchingRequest):
    """
    Simulate a randomized A/B test on historical observational data
    using 1:1 Nearest-Neighbor Propensity Score Matching with caliper.
    Returns standardized mean difference (SMD) balance diagnostics and true causal ATE.
    """
    resolved_id, df = load_dataset(request.dataset_id)
    features = request.feature_columns or DEFAULT_FEATURE_COLUMNS

    # Ensure binary treatment
    if request.treatment_column == "segment":
        prepared = prepare_hillstrom_comparison(df)
        treatment_col = "email_treatment"
    else:
        prepared = df.copy()
        treatment_col = request.treatment_column

    try:
        matching_results = run_propensity_score_matching(
            df=prepared,
            feature_columns=features,
            treatment_column=treatment_col,
            outcome_column=request.outcome_column,
            caliper_std=request.caliper_std,
            max_matches=request.max_matches,
        )
        return {
            "dataset_id": resolved_id,
            **matching_results,
        }
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Propensity score matching pipeline failed: {exc}",
        )

