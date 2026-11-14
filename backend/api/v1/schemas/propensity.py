from __future__ import annotations
from pydantic import BaseModel, Field


class PropensityMatchingRequest(BaseModel):
    dataset_id: str | None = None
    feature_columns: list[str] | None = None
    treatment_column: str = "segment"
    outcome_column: str = "conversion"
    caliper_std: float = Field(default=0.2, gt=0)
    max_matches: int = Field(default=5000, ge=100, le=50000)
