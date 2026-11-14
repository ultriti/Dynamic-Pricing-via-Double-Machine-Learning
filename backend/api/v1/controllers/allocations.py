from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse

from api.v1.schemas.allocation import AllocationRequest
from config.settings import ALLOCATION_DIR
from services.allocation import optimize_allocation
from services.pricing import classify_causal_segments
from services.application import (
    active_model_path,
    encode_model_features,
    load_dataset,
    load_model,
    prepare_hillstrom_comparison,
    validate_model_dataset,
)
from utils.general_helper import json_records


router = APIRouter(tags=["Allocations"])


@router.post("/allocation/optimize")
def optimize_budget_allocation(request: AllocationRequest):
    """Optimize binary email-intervention assignment under the requested budget."""
    if (request.intervention_cost is None) == (
        request.intervention_cost_column is None
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                "Provide exactly one of intervention_cost or "
                "intervention_cost_column."
            ),
        )

    resolved_id, df = load_dataset(request.dataset_id)
    model, features, preprocessor, metadata = load_model()
    validate_model_dataset(resolved_id, features, metadata, df)
    missing_features = [column for column in features if column not in df.columns]
    if missing_features:
        raise HTTPException(
            status_code=422,
            detail={"message": "Dataset is missing model features.", "missing_features": missing_features},
        )
    if request.customer_id_column and request.customer_id_column not in df.columns:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown customer ID column '{request.customer_id_column}'.",
        )
    if request.customer_id_column and (
        df[request.customer_id_column].isna().any()
        or df[request.customer_id_column].duplicated().any()
    ):
        raise HTTPException(
            status_code=422,
            detail="Customer ID values must be non-empty and unique.",
        )
    if request.segment_column and request.segment_column not in df.columns:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown segment column '{request.segment_column}'.",
        )
    if (
        request.intervention_cost_column
        and request.intervention_cost_column not in df.columns
    ):
        raise HTTPException(
            status_code=422,
            detail=f"Unknown intervention cost column '{request.intervention_cost_column}'.",
        )

    selected = prepare_hillstrom_comparison(df)
    scoring_features = selected[features]
    try:
        transformed = (
            preprocessor.transform(scoring_features)
            if preprocessor is not None
            else scoring_features
        )
        effects = np.asarray(model.effect(transformed, T0=0, T1=1), dtype=float).reshape(-1)
        if len(effects) != len(selected) or not np.isfinite(effects).all():
            raise ValueError("The model returned invalid treatment-effect estimates.")
    except Exception as exc:
        logger.exception("Could not score customers for allocation")
        raise HTTPException(
            status_code=422,
            detail=f"Could not score customers for allocation: {exc}",
        ) from exc

    if request.intervention_cost_column:
        costs = pd.to_numeric(
            selected[request.intervention_cost_column], errors="coerce"
        ).to_numpy(dtype=float)
    else:
        costs = np.full(len(selected), request.intervention_cost, dtype=float)

    customer_ids = (
        selected[request.customer_id_column].astype(str).to_numpy()
        if request.customer_id_column
        else selected.index.astype(str).to_numpy()
    )
    customers = pd.DataFrame(
        {
            "customer_id": customer_ids,
            "ite": effects,
        }
    )
    if request.segment_column:
        customers["segment"] = selected[request.segment_column].fillna(
            "(missing)"
        ).astype(str).to_numpy()
    try:
        optimized = optimize_allocation(
            customers,
            request.budget,
            costs,
            max_customers=request.max_customers,
            min_customers=request.min_customers,
            segment_column="segment" if request.segment_column else None,
            segment_limits={
                segment: limit.model_dump()
                for segment, limit in request.segment_limits.items()
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("SciPy customer-allocation optimization failed")
        raise HTTPException(
            status_code=503, detail=f"Customer-allocation solver failed: {exc}"
        ) from exc

    result_rows = optimized["customers"].rename(
        columns={"ite": "predicted_ite"}
    ).sort_values("predicted_ite", ascending=False, kind="stable")
    allocation_id = str(uuid4())
    csv_path = ALLOCATION_DIR / f"{allocation_id}.csv"
    metadata_path = ALLOCATION_DIR / f"{allocation_id}.json"
    result_rows.to_csv(csv_path, index=False)
    segment_summaries = []
    if "segment" in result_rows:
        for segment, group in result_rows.groupby("segment", dropna=False):
            segment_summaries.append(
                {
                    "segment": str(segment),
                    "customers_evaluated": int(len(group)),
                    "customers_selected": int(group["selected"].sum()),
                    "allocated_budget": float(group.loc[group["selected"], "intervention_cost"].sum()),
                    "expected_incremental_conversions": float(
                        group.loc[group["selected"], "expected_incremental_benefit"].sum()
                    ),
                }
            )
    summary = {
        **optimized["summary"],
        "intervention_cost_model": (
            "dataset column"
            if request.intervention_cost_column
            else "fixed per-customer cost"
        ),
        "segment_summaries": segment_summaries,
    }
    metadata_payload = {
        "allocation_id": allocation_id,
        "dataset_id": resolved_id,
        "model_id": active_model_path().stem,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "total_customers": int(len(result_rows)),
    }
    metadata_path.write_text(
        json.dumps(jsonable_encoder(metadata_payload), allow_nan=False),
        encoding="utf-8",
    )
    return {
        **metadata_payload,
        "offset": 0,
        "limit": min(100, len(result_rows)),
        "customers": json_records(result_rows.head(100)),
        "objective_label": "Expected incremental conversions, not profit.",
        "warning": (
            "Treatment effects are estimates for Womens E-Mail versus No E-Mail. "
            "Intervention costs do not imply discount or revenue effects."
        ),
    }

@router.get("/allocation/{allocation_id}")
def get_allocation_result(
    allocation_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
    selected_only: bool = False,
    query: str | None = None,
    segment: str | None = None,
    sort_by: str = "predicted_ite",
    sort_direction: str = "desc",
):
    try:
        canonical_id = str(UUID(allocation_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid allocation ID.") from exc
    csv_path = ALLOCATION_DIR / f"{canonical_id}.csv"
    metadata_path = ALLOCATION_DIR / f"{canonical_id}.json"
    if not csv_path.is_file() or not metadata_path.is_file():
        raise HTTPException(status_code=404, detail="Allocation result not found.")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    rows = pd.read_csv(csv_path)
    if selected_only:
        rows = rows.loc[rows["selected"].astype(bool)]
    if segment:
        if "segment" not in rows:
            raise HTTPException(
                status_code=422, detail="This allocation has no segment information."
            )
        rows = rows.loc[rows["segment"].astype(str).eq(segment)]
    if query:
        rows = rows.loc[
            rows["customer_id"].astype(str).str.contains(query, case=False, regex=False)
        ]
    sortable_columns = {
        "customer_id",
        "segment",
        "predicted_ite",
        "expected_incremental_benefit",
        "intervention_cost",
        "selected",
    }
    if sort_by not in sortable_columns or sort_by not in rows:
        raise HTTPException(status_code=422, detail="Invalid allocation sort column.")
    if sort_direction not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="Sort direction must be asc or desc.")
    rows = rows.sort_values(
        sort_by, ascending=sort_direction == "asc", kind="stable"
    )
    total = len(rows)
    page = rows.iloc[offset : offset + limit]
    return {
        **metadata,
        "offset": offset,
        "limit": limit,
        "total_customers": total,
        "customers": json_records(page),
    }

@router.get("/allocation/{allocation_id}/export")
def export_allocation_csv(allocation_id: str):
    try:
        canonical_id = str(UUID(allocation_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid allocation ID.") from exc
    csv_path = ALLOCATION_DIR / f"{canonical_id}.csv"
    if not csv_path.is_file():
        raise HTTPException(status_code=404, detail="Allocation result not found.")
    return FileResponse(
        csv_path,
        media_type="text/csv",
        filename=f"econocausal-allocation-{canonical_id}.csv",
    )
