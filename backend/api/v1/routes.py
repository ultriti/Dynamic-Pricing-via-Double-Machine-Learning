from fastapi import APIRouter

from api.v1.controllers import (
    allocations,
    archive_campaign,
    causal,
    datasets,
    drift,
    models,
    pricing,
    system,
)

api_router = APIRouter(prefix="/api/v1")
for route_module in (system, datasets, causal, allocations, pricing, drift, archive_campaign, models):
    api_router.include_router(route_module.router)

