from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from api.v1.schemas.drift import DriftDetectionRequest
from config.constants import DEFAULT_FEATURE_COLUMNS
from config.settings import RAW_HILLSTROM_PATH
from services.application import load_dataset
from services.drift import detect_dataset_drift

router = APIRouter(tags=["Data Drift Monitoring"])


@router.post("/drift/detect")
def detect_drift(request: DriftDetectionRequest):
    """
    Automated Data Drift Detection between baseline and current customer datasets.
    Uses Kolmogorov-Smirnov (KS) tests and Population Stability Index (PSI).
    """
    # Load baseline
    if request.baseline_dataset_id:
        _, baseline_df = load_dataset(request.baseline_dataset_id)
    elif RAW_HILLSTROM_PATH.is_file():
        baseline_df = pd.read_csv(RAW_HILLSTROM_PATH)
    else:
        raise HTTPException(status_code=400, detail="No baseline dataset found.")

    # Load current dataset
    _, current_df = load_dataset(request.current_dataset_id)

    try:
        results = detect_dataset_drift(
            baseline_df=baseline_df,
            current_df=current_df,
            feature_columns=request.feature_columns,
            ks_alpha=request.ks_alpha,
            psi_drift_threshold=request.psi_drift_threshold,
        )
        return results
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Drift detection failed: {exc}")


@router.get("/drift/check")
def quick_drift_check(dataset_id: Optional[str] = None):
    """Quick drift health audit of the active dataset against historical baseline."""
    _, current_df = load_dataset(dataset_id)
    if not RAW_HILLSTROM_PATH.is_file():
        raise HTTPException(status_code=404, detail="Raw baseline data file not found.")

    baseline_df = pd.read_csv(RAW_HILLSTROM_PATH, nrows=5000)
    try:
        results = detect_dataset_drift(
            baseline_df=baseline_df,
            current_df=current_df.head(5000),
            feature_columns=DEFAULT_FEATURE_COLUMNS,
        )
        return results
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Quick drift check failed: {exc}")
