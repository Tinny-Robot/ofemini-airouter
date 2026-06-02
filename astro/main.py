from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import meta, optimize
from app.core.exceptions import AstroError, classify_error
from app.models.schemas import ErrorResponse

API_DESCRIPTION = """
**ASTRO** (Agricultural Supply Transport Route Optimizer) recommends the safest
route **and** departure time for temperature-sensitive agricultural cargo.

It combines several data sources to evaluate many route/departure combinations and
returns the option that keeps cargo coolest:

- 🗺️ **Google Directions** – candidate routes between origin and destination
- 🌡️ **Google Weather** (≤10 days out) with **Open-Meteo** fallback – hourly temperature forecasts along each route
- 📍 **Google Geocoding** – human-readable waypoint names
- 🤖 **Google Gemini** – a plain-English explanation of the recommendation

### How it works

1. `POST /api/v1/optimize` submits a job and returns a `job_id` immediately (HTTP **202**).
2. Processing happens in the background: routes → departure windows → weather → risk scoring.
3. `GET /api/v1/optimize/{job_id}` polls for the result. Poll until `status` is `completed` or `failed`.

### Errors

Handled failures return a structured body: `{ "error": "...", "error_code": "..." }`.
"""

TAGS_METADATA = [
    {
        "name": "Optimization",
        "description": "Submit optimization jobs and poll for their results.",
    },
    {
        "name": "Meta",
        "description": "Service metadata and health checks.",
    },
]

app = FastAPI(
    title="ASTRO API",
    summary="AI-powered route & departure-time optimization for temperature-sensitive cargo.",
    description=API_DESCRIPTION,
    version="1.0.0",
    contact={"name": "ASTRO", "url": "https://astro-1088499026862.us-central1.run.app"},
    license_info={"name": "MIT"},
    openapi_tags=TAGS_METADATA,
    swagger_ui_parameters={
        "defaultModelsExpandDepth": 1,
        "docExpansion": "list",
        "displayRequestDuration": True,
        "tryItOutEnabled": True,
        "filter": True,
    },
)

app.include_router(meta.router, prefix="/api/v1")
app.include_router(optimize.router, prefix="/api/v1")


@app.exception_handler(AstroError)
async def astro_error_handler(request: Request, exc: AstroError):
    error_code, status_code = classify_error(exc)
    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(error=str(exc) or error_code, error_code=error_code).model_dump(),
    )


@app.get("/", tags=["Meta"], summary="API root", description="Simple welcome message confirming the API is reachable.")
def read_root():
    return {"message": "Welcome to ASTRO API"}
