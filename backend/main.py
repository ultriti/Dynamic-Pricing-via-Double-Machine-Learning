from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

if "MPLCONFIGDIR" not in os.environ:
    os.environ["MPLCONFIGDIR"] = tempfile.gettempdir()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.v1.routes import api_router
from config.settings import ALLOCATION_DIR, UPLOAD_DIR
from services.application import active_model_path

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOCATION_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="EconoCausal API",
    description="Hillstrom dataset exploration and causal-effect analysis",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1):517\d+$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/")
def home():
    return {
        "message": "EconoCausal API is running",
        "docs": "/docs",
        "model_file": active_model_path().name,
    }
