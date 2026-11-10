"""
Router for GET /metrics endpoint.
"""

from app.core.metrics import metrics_collector
from fastapi import APIRouter, Response

router = APIRouter(tags=["Metrics"])


@router.get(
    "/metrics",
    summary="Prometheus Metrics",
    description="Returns application metrics in Prometheus exposition format.",
    response_class=Response,
)
async def get_metrics() -> Response:
    content = metrics_collector.generate_prometheus_metrics()
    return Response(
        content=content,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
