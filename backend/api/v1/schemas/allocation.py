from pydantic import BaseModel, Field


class SegmentAllocationLimit(BaseModel):
    min_customers: int = Field(default=0, ge=0)
    max_customers: int | None = Field(default=None, ge=0)

class AllocationRequest(BaseModel):
    dataset_id: str = Field(min_length=1)
    budget: float = Field(gt=0)
    intervention_cost: float | None = Field(default=None, gt=0)
    intervention_cost_column: str | None = None
    max_customers: int | None = Field(default=None, ge=0)
    min_customers: int = Field(default=0, ge=0)
    customer_id_column: str | None = None
    segment_column: str | None = None
    segment_limits: dict[str, SegmentAllocationLimit] = Field(default_factory=dict)
