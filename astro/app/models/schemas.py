from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import JobStatus, RiskLevel


class LatLon(BaseModel):
    """A WGS-84 geographic coordinate."""
    lat: float = Field(..., ge=-90.0, le=90.0, description="Latitude in decimal degrees.", examples=[6.5244])
    lon: float = Field(..., ge=-180.0, le=180.0, description="Longitude in decimal degrees.", examples=[3.3792])


class OptimizeRequest(BaseModel):
    """Inputs for a route + departure-time optimization job."""
    origin: LatLon = Field(..., description="Pickup location.")
    destination: LatLon = Field(..., description="Drop-off location.")
    critical_temp: float = Field(
        ...,
        description="Maximum safe cargo temperature, in °C. Exposure above this drives the risk score up.",
        examples=[25.0],
    )
    departure_time: int = Field(
        ...,
        description="Desired departure as a Unix timestamp (seconds, UTC). The optimizer searches a window around this time.",
        examples=[1780000000],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "origin": {"lat": 6.5244, "lon": 3.3792},
                    "destination": {"lat": 9.0579, "lon": 7.4951},
                    "critical_temp": 25.0,
                    "departure_time": 1780000000,
                }
            ]
        }
    )


class JobSubmitResponse(BaseModel):
    """Returned immediately (HTTP 202) when a job is accepted for processing."""
    job_id: str = Field(..., description="Unique 8-character job identifier.", examples=["4877ce96"])
    status: JobStatus = Field(..., description="Lifecycle status; always `queued` on submission.")
    poll_url: str = Field(..., description="Relative URL to poll for the job result.", examples=["/api/v1/optimize/4877ce96"])
    created_at: int = Field(..., description="Submission time as a Unix timestamp (UTC).", examples=[1780000000])
    schema_version: str = Field("1.0", description="Response schema version.")


# --- Internal Models ---

class Leg(BaseModel):
    distance_m: int = Field(..., description="Leg distance in meters.")
    duration_s: int = Field(..., description="Leg duration in seconds.")


class Route(BaseModel):
    route_index: int = Field(..., description="Index of this alternative as returned by the directions provider.")
    polyline: List[LatLon] = Field(..., description="Sampled route geometry (decoded polyline points).")
    total_distance_m: int = Field(..., description="Total route distance in meters.")
    total_duration_s: int = Field(..., description="Total route duration in seconds.")
    legs: List[Leg] = Field(..., description="Per-leg distance and duration breakdown.")


class Checkpoint(BaseModel):
    """A sampled point along the route with its forecasted weather and risk."""
    lat: float = Field(..., description="Checkpoint latitude.")
    lon: float = Field(..., description="Checkpoint longitude.")
    estimated_arrival: int = Field(..., description="Estimated arrival as a Unix timestamp (UTC).")
    temperature_c: Optional[float] = Field(None, description="Forecasted temperature in °C, or null if unavailable.")
    exceeds_critical: bool = Field(..., description="True if the forecasted temperature exceeds the critical limit.")
    risk_contribution: float = Field(..., description="This checkpoint's contribution to the scenario risk score.")


class Scenario(BaseModel):
    route: Route
    departure_time: int = Field(..., description="Candidate departure time as a Unix timestamp (UTC).")
    checkpoints: List[Checkpoint]
    estimated_travel_hours: float = Field(..., description="Estimated travel time in hours.")
    max_temp_exposure: float = Field(..., description="Peak forecasted cargo temperature along the route in °C.")
    risk_score: float = Field(..., description="Mean risk score across checkpoints (0 = safe, 1 = severe).")
    risk_level: str = Field(..., description="Categorical risk level derived from the risk score.")
    night_travel_hours: float = Field(0.0, description="Estimated hours of travel during night-time (21:00–05:00 WAT).")


# --- Response Models ---

class RecommendedRoute(BaseModel):
    """The winning route + departure combination."""
    polyline: List[LatLon] = Field(..., description="Sampled geometry of the recommended route.")
    waypoint_names: List[str] = Field(..., description="Human-readable place names for the route checkpoints.")
    departure_time: int = Field(..., description="Recommended departure as a Unix timestamp (UTC).")
    estimated_travel_hours: float = Field(..., description="Estimated travel time in hours.")
    max_temp_exposure: float = Field(..., description="Peak forecasted cargo temperature in °C.")
    risk_level: RiskLevel = Field(..., description="Categorical risk level of the recommendation.")
    risk_score: float = Field(..., description="Mean risk score (0 = safe, 1 = severe).")
    checkpoints: List[Checkpoint] = Field(..., description="Per-checkpoint weather and risk detail.")


class DepartureRecommendation(BaseModel):
    """Summary of how the recommended departure differs from the request."""
    vs_requested_delta_hours: float = Field(..., description="Hours the recommended departure shifts vs. the requested time (negative = earlier).")
    rationale_summary: str = Field(..., description="Short machine-generated rationale for the departure choice.")
    night_travel_involved: bool = Field(..., description="True if the recommendation includes night-time driving.")
    night_travel_hours: float = Field(..., description="Estimated hours of night-time travel.")


class JobResult(BaseModel):
    """The completed optimization result."""
    recommended_departure_time: int = Field(..., description="Recommended departure as a Unix timestamp (UTC).")
    recommended_departure_local: str = Field(..., description="Recommended departure in local time (ISO 8601, WAT / UTC+1).")
    recommended_route: RecommendedRoute
    departure_recommendation: DepartureRecommendation
    explanation: str = Field(..., description="Plain-English explanation of the recommendation for operations managers.")
    alternatives_considered: int = Field(..., description="Number of route/departure combinations evaluated.")


class JobResponse(BaseModel):
    """Full job record returned when polling. `result` is populated only once `status` is `completed`."""
    job_id: str = Field(..., description="Unique 8-character job identifier.", examples=["4877ce96"])
    status: JobStatus = Field(..., description="Current lifecycle status of the job.")
    created_at: Optional[int] = Field(None, description="Submission time as a Unix timestamp (UTC).")
    completed_at: Optional[int] = Field(None, description="Completion time as a Unix timestamp (UTC), if finished.")
    duration_seconds: Optional[int] = Field(None, description="Processing duration in seconds, if finished.")
    result: Optional[JobResult] = Field(None, description="The optimization result; null until the job completes.")
    error: Optional[str] = Field(None, description="Human-readable error message if the job failed.")
    error_code: Optional[str] = Field(None, description="Stable machine-readable error code if the job failed.")
    schema_version: str = Field("1.0", description="Response schema version.")


class ErrorResponse(BaseModel):
    """Structured error body returned for handled failures."""
    error: str = Field(..., description="Human-readable error message.", examples=["No road route found between the given coordinates."])
    error_code: str = Field(..., description="Stable machine-readable error code.", examples=["NO_ROUTES_FOUND"])


class HealthResponse(BaseModel):
    """Liveness probe response."""
    status: str = Field(..., description="Service status; `ok` when healthy.", examples=["ok"])
