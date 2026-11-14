from __future__ import annotations
from pydantic import BaseModel, Field


class PricingOptimizationRequest(BaseModel):
    dataset_id: str | None = None
    budget: float = Field(default=5000.0, gt=0)
    base_price: float = Field(default=100.0, gt=0)
    cost_per_message: float = Field(default=0.50, ge=0)
    customer_sample_size: int = Field(default=2000, ge=10, le=20000)
