from __future__ import annotations

from pathlib import Path
from typing import Optional

import warnings
import joblib
import pandas as pd
from fastapi import HTTPException

from config.constants import (
    CAUSAL_REQUIRED_COLUMNS,
    DEFAULT_FEATURE_COLUMNS,
    HILLSTROM_COLUMNS,
)
from config.settings import MODEL_PATH, MODEL_VERSIONS_DIR, UPLOAD_DIR
from utils.general_helper import dataset_path


def load_dataset(
    dataset_id: Optional[str] = None,
) -> tuple[str, pd.DataFrame]:
    """
    Load a dataset by ID if provided.
    Otherwise, find the latest uploaded CSV with the required features.
    """

    if dataset_id is not None:
        # Explicit ID: load that particular dataset.
        path = dataset_path(dataset_id)

        if not path.exists():
            raise HTTPException(
                status_code=404,
                detail="Dataset not found.",
            )

        candidates = [(dataset_id, path)]

    else:
        # No ID: search all uploaded CSVs by their features.
        paths = list(UPLOAD_DIR.glob("*.csv"))

        if not paths:
            raise HTTPException(
                status_code=404,
                detail="No dataset uploaded yet.",
            )

        candidates = [
            (path.stem, path)
            for path in sorted(
                paths,
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        ]

    for candidate_id, path in candidates:
        try:
            # Read only the header first to check feature compatibility.
            columns = set(
                pd.read_csv(path, nrows=0).columns.astype(str).str.strip()
            )

            missing_features = set(DEFAULT_FEATURE_COLUMNS) - columns

            if missing_features:
                if dataset_id is not None:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "message": "Dataset does not have the required features.",
                            "missing_features": sorted(missing_features),
                        },
                    )
                continue

            df = pd.read_csv(path)
            df.columns = df.columns.astype(str).str.strip()

        except HTTPException:
            raise
        except Exception as exc:
            if dataset_id is not None:
                raise HTTPException(
                    status_code=400,
                    detail=f"Could not read CSV: {exc}",
                )
            continue

        if df.empty:
            continue

        return candidate_id, df

    raise HTTPException(
        status_code=422,
        detail=(
            "No compatible dataset found. "
            "Upload a CSV containing all required features."
        ),
    )

def load_exploration_dataset(
    dataset_id: Optional[str] = None,
) -> tuple[str, pd.DataFrame]:
    """Load any uploaded CSV for generic descriptive exploration."""
    if dataset_id is not None:
        path = dataset_path(dataset_id)
        resolved_id = dataset_id
    else:
        paths = sorted(
            UPLOAD_DIR.glob("*.csv"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        if not paths:
            raise HTTPException(status_code=404, detail="No dataset uploaded yet.")
        path = paths[0]
        resolved_id = path.stem
    try:
        frame = pd.read_csv(path)
        frame.columns = frame.columns.astype(str).str.strip()
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail=f"Could not read uploaded CSV: {exc}"
        ) from exc
    return resolved_id, frame

def check_hillstrom_schema(df: pd.DataFrame) -> dict:
    missing = [col for col in HILLSTROM_COLUMNS if col not in df.columns]
    return {
        "compatible_columns": len(missing) == 0,
        "missing_columns": missing,
        "extra_columns": [col for col in df.columns if col not in HILLSTROM_COLUMNS],
        "message": (
            "All expected Hillstrom columns are present."
            if not missing
            else "This dataset is missing required Hillstrom columns."
        ),
    }

def active_model_path() -> Path:
    versions = sorted(
        MODEL_VERSIONS_DIR.glob("causal_forest_*.joblib"),
        key=lambda item: item.stat().st_mtime,
    )
    return versions[-1] if versions else MODEL_PATH

def load_model():
    """Load a trusted model bundle or estimator from the configured file."""
    model_path = active_model_path()
    if not model_path.is_file():
        raise HTTPException(
            status_code=503,
            detail=f"Saved model not found at: {model_path}",
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            saved = joblib.load(model_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not load model: {exc}")

    # Preferred format: a dictionary with model and training metadata.
    if isinstance(saved, dict) and "model" in saved:
        model = saved["model"]
        features = saved.get("feature_columns", DEFAULT_FEATURE_COLUMNS)
        preprocessor = saved.get("preprocessor")
        metadata = saved.get("metadata", {})
    else:
        # Supports a directly saved estimator, but cannot infer its preprocessing.
        model = saved
        features = DEFAULT_FEATURE_COLUMNS
        preprocessor = None
        metadata = {}

    return model, list(features), preprocessor, metadata

def validate_model_dataset(
    dataset_id: str, features: list[str], metadata: dict, frame: pd.DataFrame
) -> None:
    """Prevent inference against datasets other than the model's training upload."""
    expected_dataset_id = metadata.get("dataset_id")
    if not expected_dataset_id:
        raise HTTPException(
            status_code=409,
            detail="The saved model has no dataset compatibility metadata; retrain it.",
        )
    if expected_dataset_id != dataset_id:
        raise HTTPException(
            status_code=409,
            detail=(
                "The saved model was trained on a different dataset. "
                "Train a model for the selected dataset before scoring or allocation."
            ),
        )
    if metadata.get("feature_columns") != features:
        raise HTTPException(
            status_code=409,
            detail="The saved model feature schema is incompatible; retrain the model.",
        )
    expected_schema = metadata.get("feature_schema")
    if not expected_schema or any(
        column not in frame.columns
        or str(frame[column].dtype) != expected_schema.get(column)
        for column in features
    ):
        raise HTTPException(
            status_code=409,
            detail="The selected dataset feature types do not match model training.",
        )
    if metadata.get("outcome") != "conversion" or metadata.get(
        "treatment_definition"
    ) != "Womens E-Mail (T=1) vs No E-Mail (T=0)":
        raise HTTPException(
            status_code=409,
            detail="The saved model treatment or outcome definition is incompatible.",
        )

def prepare_hillstrom_comparison(df: pd.DataFrame) -> pd.DataFrame:
    """
    Make a binary comparison:
    Womens E-Mail = T=1; No E-Mail = T=0.
    Exclude Mens E-Mail because it is a different treatment arm.
    """
    if "segment" not in df.columns:
        raise HTTPException(
            status_code=400, detail="Missing 'segment' treatment column."
        )

    allowed = ["Womens E-Mail", "No E-Mail"]
    selected = df[df["segment"].isin(allowed)].copy()
    if selected.empty:
        raise HTTPException(
            status_code=400,
            detail=(
                "No rows found for 'Womens E-Mail' or 'No E-Mail'. "
                "Check the exact values in the segment column."
            ),
        )

    selected["email_treatment"] = (
        selected["segment"].astype(str).str.strip().eq("Womens E-Mail")
    ).astype(int)
    return selected

def encode_model_features(features: pd.DataFrame) -> pd.DataFrame:
    """Keep raw features for the fitted training preprocessor."""
    return features.copy()
