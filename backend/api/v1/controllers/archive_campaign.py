from __future__ import annotations

import json

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from services.archive_campaign import (
    REPORT_DIR as ARCHIVE_REPORT_DIR,
    train_archive_campaign_model,
)
from utils.general_helper import json_records


router = APIRouter(tags=["Archive campaigns"])


@router.get("/archive-campaign/report")
def archive_campaign_report():
    report_path = ARCHIVE_REPORT_DIR / "archive_campaign_18_review.json"
    if not report_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="No archive campaign analysis is available. Train it first.",
        )
    return json.loads(report_path.read_text(encoding="utf-8"))

@router.get("/archive-campaign/scores")
def archive_campaign_scores(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
    minimum_effect: float | None = None,
    query: str | None = None,
):
    scores_path = ARCHIVE_REPORT_DIR / "archive_campaign_18_scores.csv"
    if not scores_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="No archive campaign scores are available. Train the model first.",
        )
    scores = pd.read_csv(scores_path)
    if minimum_effect is not None:
        scores = scores.loc[scores["estimated_sales_effect"].ge(minimum_effect)]
    if query:
        scores = scores.loc[
            scores["household_key"].astype(str).str.contains(query, case=False, regex=False)
        ]
    total = len(scores)
    page = scores.iloc[offset : offset + limit]
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "scores": json_records(page),
    }

@router.post("/archive-campaign/train")
def train_archive_campaign():
    """Train and audit a household-level model on the local campaign archive."""
    try:
        result = train_archive_campaign_model()
        return {
            "report": result["report"],
            "scores_total": len(result["scores"]),
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
