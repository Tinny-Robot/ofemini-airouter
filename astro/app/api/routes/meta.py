from fastapi import APIRouter

from app.models.schemas import HealthResponse

router = APIRouter(tags=["Meta"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
    response_description="The service is up and able to handle requests.",
)
def health_check():
    """Lightweight liveness probe used by load balancers and uptime checks."""
    return HealthResponse(status="ok")
