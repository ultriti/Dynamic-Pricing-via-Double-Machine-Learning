from __future__ import annotations
from pydantic import BaseModel, Field


class DriftDetectionRequest(BaseModel):
    baseline_dataset_id: str | None = None
    current_dataset_id: str | None = None
    feature_columns: list[str] | None = None
    ks_alpha: float = Field(default=0.05, gt=0, lt=1)
    psi_drift_threshold: float = Field(default=0.25, gt=0)
