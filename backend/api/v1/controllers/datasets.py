from __future__ import annotations

import numpy as np
import pandas as pd
from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.encoders import jsonable_encoder
from typing import Optional

from config.constants import CAUSAL_REQUIRED_COLUMNS, HILLSTROM_COLUMNS
from config.settings import MAX_UPLOAD_BYTES, UPLOAD_DIR
from services.dataset_inspection import inspect_uploaded_dataset
from services.application import check_hillstrom_schema, load_dataset, load_exploration_dataset
from utils.general_helper import dataset_path, json_records


router = APIRouter(tags=["Datasets"])


@router.post("/dataset/upload")
async def upload_dataset(file: UploadFile = File(...)):
    """Upload any CSV; report whether it has the expected Hillstrom columns."""

    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a .csv file.")

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()

    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Maximum upload size is 20 MB.")

    try:
        df = pd.read_csv(BytesIO(content))
        df.columns = df.columns.astype(str).str.strip()

    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse CSV: {exc}")

    if df.empty:
        raise HTTPException(
            status_code=400, detail="CSV must contain at least one data row."
        )
    if df.columns.duplicated().any():
        raise HTTPException(status_code=400, detail="CSV has duplicate column names.")
    if any(not col for col in df.columns):
        raise HTTPException(status_code=400, detail="Every column must have a name.")

    new_id = str(uuid4())
    (UPLOAD_DIR / f"{new_id}.csv").write_bytes(content)

    return {
        "message": "Dataset uploaded.",
        "dataset_id": new_id,
        "filename": Path(file.filename or "upload.csv").name,
        "rows": int(len(df)),
        "columns": df.columns.tolist(),
        "missing_values": int(df.isna().sum().sum()),
        "hillstrom_compatibility": check_hillstrom_schema(df),
    }

@router.get("/dataset/list")
def list_datasets():
    datasets = []
    for path in sorted(
        UPLOAD_DIR.glob("*.csv"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    ):
        try:
            columns = pd.read_csv(path, nrows=0).columns.tolist()
            datasets.append(
                {
                    "dataset_id": path.stem,
                    "filename": path.name,
                    "columns": columns,
                    "size_bytes": path.stat().st_size,
                }
            )
        except Exception:
            continue
    return {"total": len(datasets), "datasets": datasets}

@router.get("/dataset/inspect")
def inspect_dataset(dataset_id: str = Query(...)):
    """Inspect an uploaded CSV without imposing Hillstrom model requirements."""
    path = dataset_path(dataset_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Dataset not found.")
    try:
        return inspect_uploaded_dataset(
            path,
            dataset_id,
            causal_required_columns=CAUSAL_REQUIRED_COLUMNS,
            hillstrom_required_columns=HILLSTROM_COLUMNS,
        )
    except (UnicodeDecodeError, pd.errors.ParserError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=f"Could not inspect uploaded CSV: {exc}"
        ) from exc

@router.get("/dataset/preview")
def dataset_preview(dataset_id: Optional[str] = None):
    dataset_id, df = load_exploration_dataset(dataset_id)
    return {
        "dataset_id": dataset_id,
        "rows": len(df),
        "columns": df.columns.tolist(),
        "data": json_records(df.head(10)),
    }

@router.get("/dataset/filter")
def dataset_filter(
    column: str,
    values: list[str] = Query(..., min_length=1),
    dataset_id: Optional[str] = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Filter any uploaded dataset by one or more exact categorical values."""
    resolved_id, df = load_exploration_dataset(dataset_id)
    if column not in df.columns:
        raise HTTPException(status_code=422, detail=f"Unknown dataset column '{column}'.")
    value_mask = df[column].astype(str).isin(
        [value for value in values if value != "(Missing)"]
    )
    if "(Missing)" in values:
        value_mask |= df[column].isna()
    selected = df.loc[value_mask]
    total = len(selected)
    return {
        "dataset_id": resolved_id,
        "column": column,
        "values": values,
        "total": total,
        "offset": offset,
        "limit": limit,
        "rows": json_records(selected.iloc[offset : offset + limit]),
    }

@router.get("/dataset/summary")
def dataset_summary(dataset_id: Optional[str] = None):
    dataset_id, df = load_exploration_dataset(dataset_id)

    # get all details of the csv ----
    result = {
        "dataset_id": dataset_id,
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "missing_values": int(df.isna().sum().sum()),
        "hillstrom_compatibility": check_hillstrom_schema(df),
    }

    for col in ["conversion", "visit"]:
        if col in df.columns:
            values = pd.to_numeric(df[col], errors="coerce")
            result[f"{col}_rate_percent"] = (
                round(float(values.mean() * 100), 2) if values.notna().any() else None
            )

    if "spend" in df.columns:
        spend = pd.to_numeric(df["spend"], errors="coerce")
        result["total_spend"] = round(float(spend.sum()), 2)
        result["average_spend"] = round(float(spend.mean()), 2)

    if "segment" in df.columns:
        result["treatment_group_counts"] = {
            str(key): int(value)
            for key, value in df["segment"].value_counts(dropna=False).items()
        }
    return result

@router.get("/dataset/columns")
def dataset_columns(dataset_id: Optional[str] = None):
    dataset_id, df = load_exploration_dataset(dataset_id)
    stats = (
        df.describe(include="all")
        .astype(object)
        .where(pd.notna(df.describe(include="all")), None)
    )
    # print({"dataset_id": dataset_id, "stats": jsonable_encoder(stats.to_dict())})
    return {"dataset_id": dataset_id, "stats": jsonable_encoder(stats.to_dict())}

@router.get("/dataset/value-counts/{column}")
def dataset_value_counts(column: str, dataset_id: Optional[str] = None):
    dataset_id, df = load_exploration_dataset(dataset_id)
    if column not in df.columns:
        raise HTTPException(status_code=400, detail=f"Column '{column}' not found.")
    counts = df[column].value_counts(dropna=False)
    print(
        {
            "dataset_id": dataset_id,
            "column": column,
            "counts": {
                str(key) if pd.notna(key) else "(Missing)": int(value)
                for key, value in counts.items()
            },
        }
    )
    return {
        "dataset_id": dataset_id,
        "column": column,
        "counts": {
            str(key) if pd.notna(key) else "(Missing)": int(value)
            for key, value in counts.items()
        },
    }

@router.get("/dataset/correlation")
def dataset_correlation(dataset_id: Optional[str] = None):
    dataset_id, df = load_exploration_dataset(dataset_id)
    numeric = df.select_dtypes(include="number")
    corr = numeric.corr().round(3).astype(object)
    corr = corr.where(pd.notna(corr), None)
    return {
        "dataset_id": dataset_id,
        "columns": numeric.columns.tolist(),
        "correlation": jsonable_encoder(corr.to_dict()),
    }

@router.get("/dataset/distribution/{column}")
def dataset_distribution(
    column: str,
    dataset_id: Optional[str] = None,
    bins: int = Query(default=20, ge=1, le=100),
):
    dataset_id, df = load_exploration_dataset(dataset_id)
    if column not in df.columns:
        raise HTTPException(status_code=400, detail=f"Column '{column}' not found.")

    values = df[column].dropna()
    numeric = pd.to_numeric(values, errors="coerce")
    if len(values) and numeric.notna().all():
        counts, edges = np.histogram(numeric, bins=bins)
        labels = [f"{edges[i]:.2f}-{edges[i + 1]:.2f}" for i in range(len(counts))]
        return {
            "dataset_id": dataset_id,
            "column": column,
            "type": "numeric",
            "labels": labels,
            "values": counts.astype(int).tolist(),
        }

    counts = values.astype(str).value_counts()

    # print(
    #     {
    #         "dataset_id": dataset_id,
    #         "column": column,
    #         "type": "categorical",
    #         "labels": counts.index.tolist(),
    #         "values": counts.astype(int).tolist(),
    #     }
    # )
    return {
        "dataset_id": dataset_id,
        "column": column,
        "type": "categorical",
        "labels": counts.index.tolist(),
        "values": counts.astype(int).tolist(),
    }

@router.get("/dataset/scatter")
def dataset_scatter(
    x: str = "history",
    y: str = "spend",
    dataset_id: Optional[str] = None,
    sample: int = Query(default=500, ge=1, le=5000),
):
    dataset_id, df = load_exploration_dataset(dataset_id)
    if x not in df.columns or y not in df.columns:
        raise HTTPException(
            status_code=400, detail="Requested x or y column not found."
        )

    plot = df[[x, y]].copy()
    plot[x] = pd.to_numeric(plot[x], errors="coerce")
    plot[y] = pd.to_numeric(plot[y], errors="coerce")
    plot = plot.replace([np.inf, -np.inf], np.nan).dropna()
    total = len(plot)
    if total > sample:
        plot = plot.sample(sample, random_state=42)
    return {
        "dataset_id": dataset_id,
        "x": x,
        "y": y,
        "valid_points": total,
        "data": json_records(plot),
    }
