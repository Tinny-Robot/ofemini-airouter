**TECHNICAL REQUIREMENTS DOCUMENT**

**AI-Powered Smart Transport Timing &**

**Route Optimization System**

| **Document Type** | Technical Requirements Document (TRD)    |
| ----------------- | ---------------------------------------- |
| **Version**       | 1.0.0 - Initial Release                  |
| **Status**        | DRAFT - For Engineering Review           |
| **Date**          | May 2026                                 |
| **Project Code**  | ASTRO-2026                               |
| **Stack**         | Python · FastAPI · GCP APIs · Open-Meteo |
| **API Style**     | RESTful · Async Job Pattern              |

# **1\. Introduction & Project Overview**

## **1.1 Purpose of This Document**

This Technical Requirements Document (TRD) defines the complete engineering specification for the AI-Powered Smart Transport Timing & Route Optimization System (code-named ASTRO). It covers system architecture, API design, data models, service component behaviour, integration contracts, performance targets, and phased implementation strategy.

This document is the single source of truth for engineering teams building, reviewing, and testing the system. All implementation decisions should be validated against the specifications herein.

## **1.2 Problem Statement**

Traditional logistics systems answer one question: "What is the fastest road?" This approach is insufficient for temperature-sensitive agricultural cargo. A fast route that exposes perishable goods to 38 °C afternoon heat in the Niger Delta midlands is worse than a slightly longer route that keeps cargo below its critical temperature threshold throughout the entire journey.

The core insight driving this system: route safety is not just spatial - it is spatio-temporal. The same road can be safe at 05:00 and dangerous at 14:00. The system must evaluate routes across both space AND time simultaneously.

## **1.3 Project Goals**

- Provide a single API endpoint that accepts an origin, destination, critical temperature threshold, and desired departure time, and returns the safest viable route with AI-generated reasoning.
- Integrate Google Directions API (route alternatives), Open-Meteo (free weather forecasting), Google Geocoding API (place name resolution), and Google Gemini (LLM explanation).
- Handle the inherent latency of multi-service orchestration via an asynchronous job pattern - never blocking the HTTP client.
- Deliver production-ready, maintainable Python FastAPI code structured for phased extension.
- Keep external API costs minimal by batching requests and caching weather data.

## **1.4 Scope**

IN SCOPE for v1.0:

- Single origin-to-destination route optimization for food/agricultural cargo.
- Temperature-based risk scoring only (critical_temp threshold model).
- Up to 3 route alternatives evaluated per request.
- Departure time analysis over a configurable window (default: ±24 h around requested departure).
- Async job API with polling.
- In-memory job store (Redis-ready interface).

OUT OF SCOPE for v1.0 (future phases):

- Multi-stop delivery planning.
- Real-time traffic updates.
- Humidity, wind, precipitation risk factors.
- Cold-chain (refrigerated cargo) planning.
- Fuel cost optimisation.
- Fleet management or driver assignment.
- Mobile client application.

## **1.5 Stakeholders**

| **Role**          | **Responsibility**                                | **Consumes**        |
| ----------------- | ------------------------------------------------- | ------------------- |
| Product Owner     | Defines acceptance criteria, prioritises features | TRD Section 3, 8    |
| Backend Engineer  | Implements all service components                 | Full document       |
| DevOps / Infra    | Deploys, monitors, scales services                | Sections 10, 11, 13 |
| QA Engineer       | Writes and executes tests                         | Section 12          |
| External API Team | Manages GCP quota & billing                       | Section 7           |

# **2\. System Architecture**

## **2.1 Architectural Overview**

ASTRO is a stateless REST API service built on FastAPI. It uses an asynchronous job pattern to decouple long-running computation from the HTTP request lifecycle. The architecture is composed of six logical layers:

- API Layer - FastAPI routes that accept requests and return job handles or results.
- Job Orchestration Layer - Background task dispatcher using FastAPI BackgroundTasks.
- Service Layer - Independent, single-responsibility service modules (directions, weather, geocoding, scoring, explanation).
- External Integration Layer - Thin HTTP clients wrapping GCP and Open-Meteo APIs.
- Caching Layer - In-memory LRU cache for weather data, keyed on (lat_rounded, lon_rounded, hour).
- State Store - In-memory job store (JobStore) with a Redis-compatible interface for production scale-out.

## **2.2 Request Lifecycle**

The following sequence describes a complete /optimize request:

- Client sends POST /optimize with origin, destination, critical_temp, departure_time.
- API layer validates the payload with Pydantic and returns a job_id immediately (< 200 ms).
- FastAPI BackgroundTasks fires the optimization worker asynchronously.
- Worker calls Google Directions API to fetch up to 3 route alternatives.
- Worker builds a spatio-temporal checkpoint timeline for each route × departure_time scenario (up to 3 routes × up to 4 departure windows = up to 12 scenarios).
- Worker batch-fetches weather forecasts for all checkpoints using asyncio.gather() - all requests fire concurrently.
- Worker scores each scenario against critical_temp threshold; selects best route.
- Worker reverse-geocodes key waypoints of the winning route.
- Worker calls Gemini with structured scenario data; receives human-readable explanation.
- Worker writes completed result to JobStore.
- Client polls GET /optimize/{job_id} until status = "completed"; receives full result.

## **2.3 Component Diagram (Textual)**

POST /optimize → \[API Layer\] → JobStore.create(job_id)

↓

\[BackgroundTasks\] → optimize_worker.run(job_id, payload)

↓

┌─────────────────────────────────┐

│ Service Orchestration │

│ │

│ directions_service │

│ → Google Directions API │

│ │

│ timeline_service │

│ → (lat, lon, timestamp) list │

│ │

│ weather_service (batch async) │

│ → Open-Meteo API │

│ → weather_cache (LRU) │

│ │

│ risk_scorer │

│ → score per scenario │

│ │

│ geocoding_service │

│ → Google Geocoding API │

│ │

│ explanation_service │

│ → Google Gemini API │

└─────────────────────────────────┘

↓

JobStore.set_result()

↓

GET /optimize/{job_id} → \[API Layer\] → result JSON

## **2.4 Technology Stack**

| **Component**   | **Technology**          | **Rationale**                                    |
| --------------- | ----------------------- | ------------------------------------------------ |
| Web Framework   | FastAPI 0.111+          | Native async, automatic OpenAPI, Pydantic v2     |
| Python Version  | Python 3.11+            | asyncio improvements, faster startup             |
| HTTP Client     | httpx (async)           | Async-first, connection pooling, timeout control |
| Data Validation | Pydantic v2             | Type-safe models, fast JSON serialisation        |
| Job State Store | In-memory dict → Redis  | Simple for Phase 1; Redis for multi-instance     |
| Route APIs      | Google Directions API   | Alternatives parameter, detailed waypoints       |
| Weather API     | Open-Meteo              | Free, no key, 16-day hourly forecast, REST       |
| Geocoding       | Google Geocoding API    | Reverse geocode waypoints for place names        |
| LLM             | Google Gemini 2.0 Flash | Fast, low-cost, strong reasoning for explanation |
| ASGI Server     | Uvicorn                 | Production-grade, async, supports workers        |

# **3\. Project File Structure**

## **3.1 Directory Layout**

The project follows a layered directory structure that separates API routing, business logic, external integrations, and configuration. This makes each layer independently testable and replaceable.

astro/

├── main.py # FastAPI app factory, router registration

├── requirements.txt

├── .env.example

├── Dockerfile

│

├── app/

│ ├── api/

│ │ └── routes/

│ │ ├── optimize.py # POST /optimize, GET /optimize/{job_id}

│ │ └── meta.py # GET /health, GET /cargo-types

│ │

│ ├── core/

│ │ ├── config.py # Settings (Pydantic BaseSettings, env vars)

│ │ ├── job_store.py # JobStore class (in-memory, Redis-ready)

│ │ └── exceptions.py # Custom exception classes

│ │

│ ├── models/

│ │ ├── schemas.py # Pydantic request/response models

│ │ └── enums.py # CargoType, JobStatus, RiskLevel enums

│ │

│ ├── services/

│ │ ├── directions.py # Google Directions API client

│ │ ├── timeline.py # Spatio-temporal checkpoint builder

│ │ ├── weather.py # Open-Meteo API client + cache

│ │ ├── risk_scorer.py # Temperature threshold scoring

│ │ ├── geocoding.py # Google Reverse Geocoding client

│ │ └── explanation.py # Gemini API prompt + parser

│ │

│ └── workers/

│ └── optimize_worker.py # Async pipeline orchestrator

│

└── tests/

├── unit/

│ ├── test_timeline.py

│ ├── test_risk_scorer.py

│ └── test_schemas.py

└── integration/

├── test_optimize_flow.py

└── conftest.py # httpx TestClient fixtures

# **4\. Data Models & Schemas**

## **4.1 Design Principles**

- All models use Pydantic v2 with strict type annotations.
- Unix timestamps (int) are used for all datetime fields - no timezone parsing ambiguity.
- Latitude/longitude values are validated to \[-90,90\] and \[-180,180\] respectively.
- critical_temp is a float in degrees Celsius. The scoring engine treats this as a strict upper bound.
- All response models include a schema_version field to support future non-breaking evolution.

## **4.2 Request Model: OptimizeRequest**

| **Field**       | **Type** | **Required** | **Description**                                                                                            |
| --------------- | -------- | ------------ | ---------------------------------------------------------------------------------------------------------- |
| origin.lat      | float    | Yes          | Origin latitude. Range: -90.0 to 90.0                                                                      |
| origin.lon      | float    | Yes          | Origin longitude. Range: -180.0 to 180.0                                                                   |
| destination.lat | float    | Yes          | Destination latitude. Range: -90.0 to 90.0                                                                 |
| destination.lon | float    | Yes          | Destination longitude. Range: -180.0 to 180.0                                                              |
| critical_temp   | float    | Yes          | Max safe cargo temperature in °C. Any checkpoint above this value contributes to risk score.               |
| departure_time  | int      | Yes          | Desired departure as Unix timestamp (UTC). System evaluates this time and up to 3 windows around it (±6h). |

Example request body:

{

"origin": { "lat": 6.5244, "lon": 3.3792 },

"destination": { "lat": 9.0579, "lon": 7.4951 },

"critical_temp": 30.0,

"departure_time": 1780470000

}

## **4.3 Response Model: Job Submission (POST /optimize)**

| **Field**  | **Type**  | **Description**                                                   |
| ---------- | --------- | ----------------------------------------------------------------- |
| job_id     | string    | 8-character alphanumeric identifier. Stable for polling.          |
| status     | JobStatus | Enum: queued \| processing \| completed \| failed                 |
| poll_url   | string    | Convenience URL: /optimize/{job_id}. Ready to use in GET request. |
| created_at | int       | Unix timestamp when the job was created.                          |

## **4.4 Response Model: Job Result (GET /optimize/{job_id})**

When status = "completed", the result object is populated:

| **Field**                                       | **Type**           | **Description**                                                                  |
| ----------------------------------------------- | ------------------ | -------------------------------------------------------------------------------- |
| result.recommended_route.polyline               | list\[LatLon\]     | Ordered list of \[lat, lon\] pairs representing the full route path.             |
| result.recommended_route.waypoint_names         | list\[str\]        | Human-readable place names at key route waypoints (from reverse geocoding).      |
| result.recommended_route.departure_time         | int                | Chosen optimal departure time as Unix timestamp.                                 |
| result.recommended_route.estimated_travel_hours | float              | Total estimated travel duration in decimal hours.                                |
| result.recommended_route.max_temp_exposure      | float              | Peak temperature (°C) encountered across all checkpoints.                        |
| result.recommended_route.risk_level             | RiskLevel          | Enum: low \| medium \| high \| critical. Derived from max_temp vs critical_temp. |
| result.recommended_route.risk_score             | float              | Composite numerical score (0.0 = no risk). Lower is better.                      |
| result.recommended_route.checkpoints            | list\[Checkpoint\] | Full list of (lat, lon, timestamp, temperature, risk_contribution) tuples.       |
| result.explanation                              | string             | Gemini-generated narrative explaining route and departure time selection.        |
| result.alternatives_considered                  | int                | Number of route × departure scenarios evaluated before selecting winner.         |

## **4.5 Internal Models**

### **4.5.1 Route (internal)**

| **Field**        | **Type**       | **Description**                                                    |
| ---------------- | -------------- | ------------------------------------------------------------------ |
| route_index      | int            | Position in Google Directions response (0 = recommended by Google) |
| polyline         | list\[LatLon\] | Decoded polyline points                                            |
| total_distance_m | int            | Total distance in metres                                           |
| total_duration_s | int            | Total drive time in seconds (no traffic)                           |
| legs             | list\[Leg\]    | Individual route legs with per-leg distance and duration           |

### **4.5.2 Checkpoint (internal)**

| **Field**         | **Type**      | **Description**                                                                 |
| ----------------- | ------------- | ------------------------------------------------------------------------------- |
| lat               | float         | Latitude of checkpoint                                                          |
| lon               | float         | Longitude of checkpoint                                                         |
| estimated_arrival | int           | Unix timestamp when vehicle is expected at this point                           |
| temperature_c     | float \| None | Forecasted temperature in °C at estimated_arrival. None if weather unavailable. |
| exceeds_critical  | bool          | True if temperature_c > critical_temp                                           |
| risk_contribution | float         | Normalised contribution to scenario risk score (0.0-1.0)                        |

# **5\. API Specification**

## **5.1 Base URL & Versioning**

All endpoints are prefixed with /api/v1. Version is embedded in the URL path (not header) to allow simultaneous deployment of multiple versions during migrations.

Base: https://{host}/api/v1

## **5.2 Endpoint Catalogue**

| **Method** | **Path**                  | **Description**                           | **Auth** |
| ---------- | ------------------------- | ----------------------------------------- | -------- |
| POST       | /optimize                 | Submit optimization job                   | API Key  |
| GET        | /optimize/{job_id}        | Poll job status/result                    | API Key  |
| GET        | /optimize/{job_id}/status | Lightweight status check (no result body) | API Key  |
| GET        | /health                   | Liveness check - returns 200 OK           | None     |
| GET        | /cargo-types              | List supported cargo types & thresholds   | None     |

## **5.3 POST /optimize - Submit Job**

### **Request**

Content-Type: application/json

X-API-Key: &lt;key&gt;

### **Success Response - 202 Accepted**

{

"job_id": "a3f9c1b2",

"status": "queued",

"poll_url": "/api/v1/optimize/a3f9c1b2",

"created_at": 1780470001

}

### **Error Responses**

| **HTTP Code**       | **Condition**                    | **Response body detail**                |
| ------------------- | -------------------------------- | --------------------------------------- |
| 422 Unprocessable   | Pydantic validation fails        | Detailed field errors from Pydantic     |
| 401 Unauthorized    | Missing or invalid X-API-Key     | error: invalid_api_key                  |
| 429 Too Many Req.   | Rate limit exceeded (60 req/min) | error: rate_limit_exceeded, retry_after |
| 503 Service Unavail | Upstream API (GCP) unreachable   | error: upstream_unavailable, service    |

## **5.4 GET /optimize/{job_id} - Poll Result**

### **Status: queued or processing**

{

"job_id": "a3f9c1b2",

"status": "processing",

"created_at": 1780470001,

"result": null

}

### **Status: completed**

{

"job_id": "a3f9c1b2",

"status": "completed",

"completed_at": 1780470023,

"duration_seconds": 22,

"result": {

"recommended_route": {

"polyline": \[\[6.52,3.37\],\[6.89,3.62\],...\],

"waypoint_names": \["Lagos","Sagamu","Ore","Benin City","Lokoja","Abuja"\],

"departure_time": 1780470000,

"estimated_travel_hours": 7.4,

"max_temp_exposure": 27.3,

"risk_level": "low",

"risk_score": 0.14,

"checkpoints": \[...\]

},

"explanation": "This route via Ore and Benin City was selected...",

"alternatives_considered": 9

}

}

### **Status: failed**

{

"job_id": "a3f9c1b2",

"status": "failed",

"error": "Google Directions API returned 0 routes for the given coordinates.",

"error_code": "NO_ROUTES_FOUND"

}

## **5.5 Job State Machine**

A job transitions through the following states. Terminal states (completed, failed) never transition further.

**State Transitions**

queued → processing → completed queued → processing → failed queued: Job accepted, worker not yet started. processing: Worker is actively running the pipeline. completed: All pipeline steps succeeded; result is available. failed: One or more pipeline steps threw an unrecoverable error.

## **5.6 Polling Strategy (Client Guidance)**

Clients should implement exponential backoff when polling:

- First poll: 3 seconds after job submission.
- Subsequent polls: double the interval each time, cap at 10 seconds.
- Total timeout: 90 seconds. If no completion by then, treat as failed client-side.

Typical job completion time is 8-25 seconds depending on network latency to GCP and Open-Meteo.

# **6\. Service Component Specifications**

## **6.1 DirectionsService**

### **Responsibility**

Fetches up to 3 route alternatives between two coordinates using the Google Directions API. Decodes the polyline for each route and returns structured Route objects.

### **External API**

- Endpoint: <https://maps.googleapis.com/maps/api/directions/json>
- Parameters: origin, destination, alternatives=true, mode=driving
- Authentication: API key via key= query parameter (from config)

### **Key Implementation Notes**

- Always request alternatives=true to get up to 3 routes. Fewer may be returned for geographically constrained origin-destination pairs.
- Decode the encoded polyline using the polyline library (pip install polyline). Do NOT implement custom polyline decoding.
- Sample the decoded polyline to ~50 points maximum before passing to TimelineService. Google returns polylines with hundreds of points; weather is only needed at hourly intervals, not GPS-point intervals.
- Retry on HTTP 500/503 with exponential backoff (max 2 retries, 500 ms delay).
- Raise NoRoutesFoundError if routes array is empty.

### **Error Codes Handled**

| **Google Status** | **Action**                                             |
| ----------------- | ------------------------------------------------------ |
| ZERO_RESULTS      | Raise NoRoutesFoundError - no viable road route exists |
| OVER_DAILY_LIMIT  | Raise QuotaExceededError - surface to job as failed    |
| REQUEST_DENIED    | Raise ConfigurationError - check API key               |
| INVALID_REQUEST   | Raise ValidationError - bad coordinates                |

## **6.2 TimelineService**

### **Responsibility**

This is the most algorithmically novel component. Given a route (polyline + total_duration_s) and a departure_time (Unix timestamp), it produces a list of Checkpoint objects - each with an estimated arrival timestamp.

Conceptually, it "walks" the vehicle along the route through both space AND time. The output is a list of (lat, lon, timestamp) tuples representing where the vehicle will be at each moment.

### **Algorithm**

- Receive sampled polyline points (list of LatLon) and total_duration_s.
- Calculate cumulative distance from start to each point using the Haversine formula.
- Divide total_duration_s by total_distance_m to get average speed (m/s).
- For each polyline point, compute estimated_arrival = departure_time + (cumulative_distance / speed).
- Output list of Checkpoint objects with lat, lon, estimated_arrival populated. Weather fields left as None.

### **Checkpoint Sampling Strategy**

Raw polylines contain hundreds of points. We only need ~10-15 checkpoints per route for meaningful weather variation. Sampling strategy:

- Minimum: 1 checkpoint per hour of estimated travel time.
- Maximum: 15 checkpoints per route.
- Always include first and last points (origin and destination).
- Sample intermediate points at regular distance intervals.

### **Departure Window Expansion**

TimelineService also receives the departure window configuration. For each route, it generates multiple timelines - one per departure_time_candidate. Default behaviour: generate 4 candidates at \[departure_time, departure_time + 6h, departure_time + 12h, departure_time + 18h\]. This gives the risk scorer scenarios that span a full day of weather variation.

**Why This Matters**

Weather at noon vs. midnight can differ by 12-15°C in West African lowlands. A vehicle leaving Lagos at 06:00 will pass through the Niger-Benue confluence at ~14:00 - peak heat. The same vehicle leaving at 20:00 arrives at ~04:00 - well within safe temperature range. TimelineService makes this difference visible to the risk scorer.

## **6.3 WeatherService**

### **Responsibility**

Fetches hourly temperature forecasts for a list of (lat, lon, timestamp) tuples. Uses Open-Meteo - a free, no-auth weather API with 16-day hourly forecast availability.

### **External API**

- Endpoint: <https://api.open-meteo.com/v1/forecast>
- Parameters: latitude, longitude, hourly=temperature_2m, timezone=UTC, forecast_days=16
- Authentication: None required

### **Batch Strategy**

The naive approach of one HTTP request per checkpoint is prohibitively slow. WeatherService batches all requests and fires them concurrently:

weather_data = await asyncio.gather(\*\[

fetch_weather_for_checkpoint(cp)

for cp in all_checkpoints

\])

With asyncio.gather, 30 checkpoint requests complete in ~2-3 seconds total instead of ~30 seconds sequentially.

### **Caching Layer**

Weather data for the same grid cell and hour should never be fetched twice. Cache design:

- Key: (round(lat, 2), round(lon, 2), timestamp_floored_to_hour)
- Rounding to 2 decimal places ~= 1.1 km grid resolution - acceptable for weather purposes.
- Implementation: Python functools.lru_cache or a simple dict with TTL of 1 hour.
- Estimated cache hit rate for typical Lagos-Abuja scenarios: 40-60% (routes share overlapping corridors).

### **Timestamp-to-Forecast Mapping**

Open-Meteo returns hourly arrays. To find the temperature at a specific Unix timestamp:

- Convert timestamp to UTC datetime.
- Floor to nearest hour.
- Find the matching index in the hourly time array.
- Return hourly.temperature_2m\[index\].

## **6.4 RiskScorer**

### **Responsibility**

Computes a numerical risk score for each (route × departure_time) scenario based on how many checkpoints exceed the critical_temp threshold and by how much.

### **Scoring Algorithm**

- For each checkpoint c in scenario S:

- If c.temperature_c is None (weather fetch failed): assign neutral score 0.0, flag as data_missing.
- excess = max(0, c.temperature_c - critical_temp)
- c.risk_contribution = tanh(excess / 5.0) # sigmoid-like, caps at 1.0

- scenario.risk_score = mean(c.risk_contribution for all c)
- Scenarios are sorted ascending by risk_score. Lowest score = recommended.

### **Risk Level Classification**

| **Risk Level** | **risk_score Range** | **Meaning**                                                 |
| -------------- | -------------------- | ----------------------------------------------------------- |
| low            | 0.00 - 0.15          | All or most checkpoints well below critical_temp            |
| medium         | 0.15 - 0.35          | Some checkpoints approach or slightly exceed threshold      |
| high           | 0.35 - 0.65          | Multiple checkpoints significantly above threshold          |
| critical       | 0.65 - 1.00          | Cargo almost certainly damaged - all alternatives exhausted |

### **Tie-breaking**

When two scenarios share risk_score within 0.01, prefer: (1) shorter estimated_travel_hours, then (2) earlier departure_time. This reflects the operational preference for faster delivery when risk is equal.

## **6.5 GeocodingService**

### **Responsibility**

Converts key waypoint coordinates on the winning route to human-readable place names (city/town/locality). These names are used to make the AI explanation narrative concrete and geographically meaningful.

### **External API**

- Endpoint: <https://maps.googleapis.com/maps/api/geocode/json>
- Parameters: latlng={lat},{lon}, result_type=locality|administrative_area_level_2
- Authentication: API key (same as Directions API - same GCP project)

### **Waypoint Selection Strategy**

Reverse geocoding every polyline point would be expensive. Instead, select ~5-7 key waypoints:

- Always include: origin point and destination point.
- Include the checkpoint with the highest temperature reading (the "hotspot").
- Distribute remaining selections evenly across the route by distance.

### **Fallback**

If reverse geocoding fails for a waypoint (API error or no result), fall back to "lat,lon" string representation. The explanation engine is prompted to handle unnamed waypoints gracefully.

## **6.6 ExplanationService**

### **Responsibility**

Generates a human-readable, executive-quality explanation of why the recommended route and departure time were selected. Uses Google Gemini 2.0 Flash via the Vertex AI / Gemini API.

### **Input to Gemini**

ExplanationService constructs a structured JSON context object and injects it into the prompt:

{

"recommended": {

"route_via": \["Lagos", "Sagamu", "Ore", "Benin City", "Lokoja", "Abuja"\],

"departure_time_local": "2026-06-01 06:00 WAT",

"travel_hours": 7.4,

"max_temp": 27.1,

"risk_score": 0.12,

"risk_level": "low",

"hotspot": { "place": "Ore", "temp": 27.1, "time": "09:30 WAT" }

},

"alternatives": \[

{ "route_via": \["Lagos","Sagamu","Ilorin","Abuja"\], "max_temp": 34.5,

"risk_score": 0.58, "risk_level": "high" },

{ "route_via": \["Lagos","Sagamu","Ore","Benin","Lokoja","Abuja"\],

"departure_time": "2026-06-01 12:00 WAT", "max_temp": 36.2, "risk_score": 0.71 }

\],

"critical_temp": 30,

"cargo": "food (farm produce)"

}

### **Prompt Template**

System prompt:

<div class="joplin-table-wrapper"><table><tbody><tr><th><p>You are a logistics intelligence assistant. You explain transport routing decisions to non-technical operations managers. Be concise (3-5 paragraphs), use plain English, avoid jargon. Always mention:</p><ul><li>The chosen route and departure time.</li><li>Why this combination keeps cargo below the critical temperature.</li><li>What made the rejected alternatives worse (specific temperatures, times, or corridors).</li><li>Any caveats the operations manager should be aware of.</li></ul></th></tr></tbody></table></div>

### **Output Parsing**

Gemini response is raw text. ExplanationService returns it as-is (no JSON parsing required). Max tokens: 500. Temperature setting: 0.3 (factual, low creativity).

### **Fallback**

If Gemini API call fails (network error, quota exceeded), ExplanationService generates a deterministic template-based fallback using the structured data. This ensures the API never fails solely because of LLM unavailability.

# **7\. Asynchronous Job System**

## **7.1 Why Async Jobs**

The optimization pipeline makes ~30+ sequential and concurrent external HTTP calls. Measured end-to-end latency ranges from 8 to 30 seconds depending on GCP region proximity, Open-Meteo server load, and route complexity. HTTP clients default to 30-second timeouts; nginx/load balancers often have even shorter thresholds.

The async job pattern completely sidesteps this problem. The API accepts work instantly and returns a job handle. The client polls at its own pace. This also enables future extensions like webhook callbacks and server-sent events (SSE) streaming.

## **7.2 JobStore Implementation**

### **Interface**

class JobStore:

def create(self, job_id: str) -> None

def set_status(self, job_id: str, status: JobStatus) -> None

def set_result(self, job_id: str, result: dict) -> None

def set_failed(self, job_id: str, error: str, code: str) -> None

def get(self, job_id: str) -> dict | None

def cleanup_expired(self, max_age_hours: int = 24) -> int

### **Phase 1: In-Memory Implementation**

Uses a Python dict. Fast, no dependencies. Not suitable for multi-process/multi-instance deployments (jobs created by process A are invisible to process B).

### **Phase 3: Redis Implementation**

Swap the in-memory dict for a Redis hash. The interface remains identical. Redis keys use a TTL of 24 hours to auto-expire old jobs. Use redis.asyncio (aioredis) for non-blocking operations.

## **7.3 Background Worker**

### **Orchestration Flow**

The optimize_worker.py module contains a single async function run_optimization(job_id, payload):

async def run_optimization(job_id: str, payload: OptimizeRequest):

store.set_status(job_id, JobStatus.PROCESSING)

try:

\# Step 1: Get routes

routes = await directions_svc.get_alternatives(payload.origin, payload.destination)

\# Step 2: Build timelines for all routes × departure windows

scenarios = timeline_svc.build_scenarios(routes, payload.departure_time)

\# Step 3: Batch weather fetch (concurrent)

scenarios = await weather_svc.enrich_scenarios(scenarios)

\# Step 4: Score + rank

ranked = risk_scorer.rank(scenarios, payload.critical_temp)

winner = ranked\[0\]

\# Step 5: Reverse geocode key waypoints of winner

winner.waypoint_names = await geocoding_svc.reverse_batch(

winner.key_waypoints)

\# Step 6: Generate explanation

explanation = await explanation_svc.explain(winner, ranked\[1:\], payload)

result = build_result(winner, explanation, len(ranked))

store.set_result(job_id, result)

except NoRoutesFoundError:

store.set_failed(job_id, "No road route found", "NO_ROUTES_FOUND")

except QuotaExceededError as e:

store.set_failed(job_id, str(e), "QUOTA_EXCEEDED")

except Exception as e:

logger.exception("Unhandled error in job %s", job_id)

store.set_failed(job_id, str(e), "INTERNAL_ERROR")

## **7.4 Job ID Generation**

Job IDs are 8-character alphanumeric strings generated from uuid4. They are case-insensitive for client convenience.

import uuid

job_id = str(uuid.uuid4()).replace("-","")\[:8\].upper()

Collision probability at 1000 concurrent jobs: 1 in ~10^11. Negligible.

## **7.5 Job Expiry**

Completed and failed jobs are retained in the store for 24 hours, then swept by a background cleanup task. During Phase 1 (in-memory), cleanup is triggered on each new job creation if last cleanup was > 1 hour ago. In Phase 3 (Redis), TTL handles expiry automatically.

# **8\. External Service Integrations**

## **8.1 Google Directions API**

| **Parameter** | **Value / Notes**                                                 |
| ------------- | ----------------------------------------------------------------- |
| Base URL      | <https://maps.googleapis.com/maps/api/directions/json>            |
| Auth          | API key - restrict to Directions API and server IP in GCP console |
| alternatives  | true - mandatory to get multiple route options                    |
| mode          | driving - always. Walking/cycling not relevant for logistics.     |
| units         | metric - distances in metres, durations in seconds                |
| language      | en - English place names in waypoint descriptions                 |
| Cost (2026)   | ~\$0.005 per call. Budget: ~300 calls/day = \$1.50/day            |
| Rate Limit    | 50 QPS per key. Our max usage: 1 call per job submission.         |

## **8.2 Open-Meteo Weather API**

| **Parameter**   | **Value / Notes**                                                            |
| --------------- | ---------------------------------------------------------------------------- |
| Base URL        | <https://api.open-meteo.com/v1/forecast>                                     |
| Auth            | None required for free tier                                                  |
| hourly          | temperature_2m - 2-metre air temperature in °C                               |
| timezone        | UTC - always request UTC, convert on display only                            |
| forecast_days   | 16 - maximum supported. Sufficient for all planning horizons.                |
| Cost            | Free tier: 10,000 calls/day. Commercial tier available.                      |
| Response format | JSON. hourly.time\[i\] and hourly.temperature_2m\[i\] are aligned arrays.    |
| Latency         | ~100-300 ms per call from West Africa. asyncio.gather reduces net wall time. |

**Important Note on Open-Meteo Coverage**

Open-Meteo has global coverage but forecast accuracy degrades beyond 7 days. For departure windows more than 7 days in the future, the system should warn the user that temperature forecasts are indicative, not precise. This warning should be included in the API response as a data_quality_note field.

## **8.3 Google Geocoding API**

| **Parameter**  | **Value / Notes**                                                                   |
| -------------- | ----------------------------------------------------------------------------------- |
| Base URL       | <https://maps.googleapis.com/maps/api/geocode/json>                                 |
| Auth           | Same API key as Directions - restrict to Geocoding API in GCP console               |
| result_type    | locality\|administrative_area_level_2 - gets city/town level                        |
| language       | en                                                                                  |
| Cost           | ~\$0.005 per call. ~5-7 calls per job = \$0.03/job                                  |
| Cache strategy | Cache reverse geocode results by (lat_1dp, lon_1dp) - 1 decimal place ~11 km radius |

## **8.4 Google Gemini API**

| **Parameter** | **Value / Notes**                                              |
| ------------- | -------------------------------------------------------------- |
| Model         | gemini-2.0-flash - fast, low-cost, strong reasoning            |
| Auth          | Service Account JSON key (Vertex AI) or Gemini API Key         |
| max_tokens    | 500 - sufficient for a 3-5 paragraph explanation               |
| temperature   | 0.3 - factual mode, minimal hallucination risk                 |
| Cost (2026)   | ~\$0.0005 per 1000 tokens output. 500 tokens = ~\$0.00025/call |
| Timeout       | 15 seconds - if exceeded, use template-based fallback          |
| Retry policy  | 1 retry on 503/429. No retry on 400 (bad prompt).              |

## **8.5 API Key Management**

- All API keys are stored as environment variables. Never commit keys to source code.
- Use a single GCP project for both Directions and Geocoding APIs to share one billing account.
- Create separate API keys for Directions and Geocoding to enable per-service quota monitoring.
- Restrict each API key in GCP Console to the specific APIs it needs.
- For production, use GCP Secret Manager to inject keys at runtime.
- Rate limit your own application at the API gateway level to prevent runaway quota consumption.

# **9\. Configuration Management**

## **9.1 Environment Variables**

All configuration is managed through environment variables, loaded via Pydantic BaseSettings in core/config.py. This provides type validation, default values, and .env file support for local development.

| **Variable**               | **Type** | **Default** | **Description**                                      |
| -------------------------- | -------- | ----------- | ---------------------------------------------------- |
| GOOGLE_DIRECTIONS_API_KEY  | str      | (required)  | GCP API key for Directions                           |
| GOOGLE_GEOCODING_API_KEY   | str      | (required)  | GCP API key for Geocoding                            |
| GEMINI_API_KEY             | str      | (required)  | Gemini API key                                       |
| ASTRO_ENV                  | str      | development | Environment tag: development\|staging\|production    |
| ASTRO_MAX_ROUTES           | int      | 3           | Max route alternatives to evaluate per job           |
| ASTRO_DEPARTURE_WINDOWS    | int      | 4           | Number of departure time offsets to evaluate         |
| ASTRO_DEPARTURE_INTERVAL_H | int      | 6           | Hours between departure window candidates            |
| ASTRO_MAX_CHECKPOINTS      | int      | 15          | Max checkpoints sampled per route                    |
| ASTRO_WEATHER_CACHE_TTL    | int      | 3600        | Weather cache TTL in seconds                         |
| ASTRO_JOB_TTL_HOURS        | int      | 24          | Hours before completed jobs are purged               |
| ASTRO_HTTP_TIMEOUT_S       | float    | 10.0        | Per-request timeout for external API calls           |
| REDIS_URL                  | str      | None        | Redis connection URL. If unset, use in-memory store. |
| LOG_LEVEL                  | str      | INFO        | Logging level: DEBUG\|INFO\|WARNING\|ERROR           |

# **10\. Error Handling Strategy**

## **10.1 Error Classification**

All errors fall into one of three categories, each with a different handling strategy:

| **Category**               | **Examples**                                                | **Strategy**                                              |
| -------------------------- | ----------------------------------------------------------- | --------------------------------------------------------- |
| Client Error               | Invalid coordinates, missing fields, unsupported cargo type | Return HTTP 4xx immediately; do not start job             |
| Recoverable Pipeline Error | Weather fetch timeout, geocoding no result                  | Log warning; use fallback value; continue pipeline        |
| Fatal Pipeline Error       | No routes found, GCP quota exceeded, schema error           | Mark job as failed; return structured error in job result |

## **10.2 Custom Exception Hierarchy**

class AstroError(Exception): pass

├── RouteError(AstroError)

│ ├── NoRoutesFoundError

│ └── RouteParseError

├── WeatherError(AstroError)

│ ├── WeatherFetchError

│ └── WeatherDataMissingError

├── GeocodingError(AstroError)

├── ExplanationError(AstroError)

└── QuotaExceededError(AstroError)

## **10.3 Retry Policy**

| **Service**       | **Retries** | **Backoff**     | **On Final Failure**               |
| ----------------- | ----------- | --------------- | ---------------------------------- |
| Google Directions | 2           | 500 ms, 1000 ms | Raise RouteError → job fails       |
| Open-Meteo        | 1           | 300 ms          | Use None for temperature; continue |
| Google Geocoding  | 1           | 300 ms          | Use "lat,lon" string; continue     |
| Gemini            | 1           | 1000 ms         | Use template explanation; continue |

## **10.4 Structured Logging**

Every log line includes: job_id (where applicable), service, duration_ms, and a structured context dict. Use Python structlog or standard logging with a JSON formatter.

logger.info("weather_fetch_complete", job_id=job_id,

checkpoints=len(checkpoints), duration_ms=elapsed,

cache_hits=hits, cache_misses=misses)

# **11\. Performance Targets & Optimisations**

## **11.1 Latency Budget**

Target: end-to-end job completion in under 20 seconds for a typical Lagos-Abuja request with 3 route alternatives and 4 departure windows.

| **Pipeline Step**        | **Estimated Time** | **Parallelisable?**                     |
| ------------------------ | ------------------ | --------------------------------------- |
| Google Directions fetch  | 1.5 s              | No (single call with alternatives=true) |
| Timeline building (×12)  | < 0.1 s            | Yes - pure Python, no I/O               |
| Weather fetch (×15-30)   | 3-5 s              | Yes - asyncio.gather, all concurrent    |
| Risk scoring (×12)       | < 0.1 s            | Yes - pure Python, no I/O               |
| Reverse geocoding (×5-7) | 1.5-2 s            | Yes - asyncio.gather                    |
| Gemini explanation       | 2-5 s              | No (single call, after scoring)         |
| TOTAL (estimated)        | 8-13 s             | Parallel where possible                 |

## **11.2 Key Optimisations**

### **Concurrent Weather Fetching**

asyncio.gather fires all weather checkpoint requests simultaneously. This is the single most impactful optimisation - reduces weather phase from ~30 s to ~3 s.

### **Weather Cache**

LRU cache keyed on rounded coordinates reduces repeat calls for overlapping routes. For a scenario set with shared corridors, cache hit rate can reach 60%+.

### **Polyline Sampling**

Sampling the route polyline to max 15 checkpoints reduces weather calls from ~200+ per route to ~15. Weather variation across 70 km is minimal - coarser sampling is appropriate.

### **Geocoding Cache**

Place names change rarely. Cache reverse geocoding responses keyed on 1-decimal-place coordinates (11 km radius). TTL: 7 days.

### **httpx Connection Pooling**

Use a shared httpx.AsyncClient instance with connection limits for each external service. Avoids TCP handshake overhead on each request. Initialize clients at app startup (lifespan event).

## **11.3 Throughput**

Each job runs in a FastAPI background task (asyncio coroutine). Under uvicorn with 4 workers, the system can handle ~20 concurrent job submissions before queueing. For higher throughput, replace BackgroundTasks with a Celery + Redis task queue or Cloud Tasks (Phase 3).

# **12\. Testing Strategy**

## **12.1 Test Pyramid**

| **Level**   | **Scope**                                | **Tools**                 | **Target Coverage** |
| ----------- | ---------------------------------------- | ------------------------- | ------------------- |
| Unit        | TimelineService, RiskScorer (pure logic) | pytest                    | 100%                |
| Unit        | Schema validation (Pydantic models)      | pytest                    | 100%                |
| Unit        | ExplanationService prompt builder        | pytest + mock             | 90%                 |
| Integration | Full optimize flow with mocked HTTP      | pytest + httpx mock       | 80%                 |
| Integration | JobStore CRUD behaviour                  | pytest                    | 95%                 |
| E2E         | Live API call with real GCP keys (CI/CD) | pytest + real environment | 1 smoke test        |

## **12.2 Critical Unit Test Cases**

### **TimelineService**

- Given a 500 km route taking 6 hours and departure at T=0, the 3rd checkpoint (at ~150 km) should have estimated_arrival = T + 1.8h (within 1 minute tolerance).
- When polyline has < 2 points, raise ValueError.
- Checkpoint count must be capped at ASTRO_MAX_CHECKPOINTS regardless of polyline length.

### **RiskScorer**

- A scenario where all checkpoints are 5°C below critical_temp should return risk_score = 0.0.
- A scenario where all checkpoints exceed critical_temp by 10°C should return risk_score > 0.9.
- When temperature_c is None, checkpoint risk_contribution should be 0.0 (neutral, not penalised).
- Winner selection should correctly prefer lower risk_score; tie-break by shorter travel time.

### **Schema Validation**

- Origin lat = 91.0 should raise ValidationError.
- critical_temp = -999.0 should not raise (physically unusual but system-valid).
- departure_time = 0 (1970 epoch) should raise ValidationError (too far in the past).

## **12.3 Integration Test Flow**

The integration test suite mocks all external HTTP calls using pytest-httpx and verifies the complete pipeline:

- POST /optimize with valid payload → assert 202, valid job_id returned.
- GET /optimize/{job_id} immediately → assert status = "queued" or "processing".
- Wait for background task completion (asyncio.sleep in test).
- GET /optimize/{job_id} again → assert status = "completed", result.recommended_route present.
- Assert result.recommended_route.risk_score ≤ all alternatives' risk scores.
- Assert result.explanation is non-empty string.

# **13\. Security Considerations**

## **13.1 API Authentication**

All /optimize endpoints require an X-API-Key header. In Phase 1, this is a static key stored in configuration. In production, rotate keys quarterly and issue per-client keys to enable revocation.

The /health and /cargo-types endpoints are public (no auth required) as they contain no sensitive data.

## **13.2 Input Validation**

Pydantic v2 validates all input at the boundary. Additional validation rules:

- Latitude/longitude coordinates must be within valid Earth bounds.
- departure_time must be a Unix timestamp within the range: now - 1 hour to now + 30 days.
- critical_temp must be within the range -30°C to 60°C (sane physical range).
- Coordinates must not point to open ocean (no routing possible). This is naturally handled by Google Directions returning ZERO_RESULTS.

## **13.3 API Key Security**

- Never log API keys. Sanitise environment variables from log output.
- Use GCP Application Default Credentials (ADC) in Cloud Run deployments instead of key files.
- Restrict GCP API keys to specific APIs and allowed IP ranges in GCP Console.

## **13.4 Rate Limiting**

- Apply rate limiting at the API gateway level: 60 POST /optimize requests per minute per IP.
- Internal safeguard: if the job store exceeds 1000 active jobs, return 503.

## **13.5 Data Privacy**

Origin/destination coordinates submitted to the API may constitute location data. Document in your privacy policy that coordinates are passed to Google APIs (subject to Google's privacy terms) and Open-Meteo. Do not log raw coordinates in production logs - log only job_id and job status.

# **14\. Phased Implementation Plan**

## **Phase 1 - Core Pipeline (MVP)**

**Target Duration**

2-3 weeks for a focused engineer.

### **Deliverables**

- Implement Pydantic schemas (models/schemas.py, models/enums.py).
- Implement DirectionsService with Google Directions API integration.
- Implement TimelineService with Haversine-based checkpoint building.
- Implement WeatherService with Open-Meteo + asyncio.gather batching + LRU cache.
- Implement RiskScorer with tanh-based scoring and risk level classification.
- Wire all services into optimize_worker.py.
- Implement in-memory JobStore.
- Implement API routes: POST /optimize, GET /optimize/{job_id}, GET /health.
- Write unit tests for TimelineService and RiskScorer.
- Write integration test for full pipeline with mocked HTTP clients.

### **Acceptance Criteria**

- POST /optimize returns job_id in < 300 ms.
- GET /optimize/{job_id} returns completed result within 30 seconds.
- Risk scorer correctly identifies the lower-temperature scenario in a controlled test case.
- All unit tests pass.

## **Phase 2 - AI Explanation + Geocoding**

**Target Duration**

1 week, layered on top of Phase 1 output.

### **Deliverables**

- Implement GeocodingService with reverse geocode + cache.
- Implement ExplanationService with Gemini prompt construction, API call, and fallback.
- Integrate both services into optimize_worker.py (after scoring).
- Add GET /cargo-types endpoint (returns static cargo type metadata).
- Enhance result response to include waypoint_names and explanation fields.

### **Acceptance Criteria**

- waypoint_names contains human-readable place names for key route waypoints.
- explanation is a coherent 3-5 paragraph narrative explaining the route decision.
- If Gemini is unavailable, a template-based fallback explanation is returned (not an error).

## **Phase 3 - Production Hardening**

**Target Duration**

2 weeks. Deploy after Phase 2 is validated in staging.

### **Deliverables**

- Replace in-memory JobStore with Redis-backed implementation (redis.asyncio).
- Add structured JSON logging (structlog) with job_id correlation across all log lines.
- Implement cleanup task for expired jobs.
- Add Prometheus metrics: job_submitted_total, job_completed_total, job_failed_total, pipeline_duration_seconds histogram.
- Add Dockerfile and docker-compose.yml (service + Redis).
- Add Cloud Run deployment configuration (service.yaml).
- Implement /optimize/{job_id}/status lightweight endpoint.
- Add webhook callback support (optional callback_url in request payload).

### **Acceptance Criteria**

- System handles 20 concurrent job submissions without degradation.
- Job results persist across API server restarts (Redis store).
- Prometheus metrics endpoint /metrics returns valid data.
- Cloud Run deployment succeeds and passes smoke test.

# **15\. Appendix**

## **A. Haversine Distance Formula**

Used in TimelineService to calculate distance between two (lat, lon) coordinate pairs:

from math import radians, sin, cos, sqrt, atan2

def haversine_m(lat1, lon1, lat2, lon2) -> float:

R = 6_371_000 # Earth radius in metres

phi1, phi2 = radians(lat1), radians(lat2)

dphi = radians(lat2 - lat1)

dlambda = radians(lon2 - lon1)

a = sin(dphi/2)\*\*2 + cos(phi1)\*cos(phi2)\*sin(dlambda/2)\*\*2

return R \* 2 \* atan2(sqrt(a), sqrt(1 - a))

## **B. Risk Score Formula Explained**

We use tanh(excess / 5.0) as the per-checkpoint risk function because:

- It returns 0.0 when temperature exactly equals critical_temp (no excess).
- It rises steeply for small exceedances (1-5°C above threshold) - most relevant range for food cargo.
- It saturates near 1.0 for large exceedances - preventing a single extreme outlier from dominating the total score.
- The divisor 5.0 is the "sensitivity parameter" - a 5°C exceedance maps to tanh(1.0) ≈ 0.76. This can be made configurable in future versions.

## **C. Open-Meteo API Example Response**

{

"latitude": 6.5,

"longitude": 3.4,

"hourly": {

"time": \["2026-06-01T00:00","2026-06-01T01:00",...\],

"temperature_2m": \[26.1, 25.4, 24.8, ...\]

}

}

## **D. Glossary**

| **Term**      | **Definition**                                                                                                                                        |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Checkpoint    | A (lat, lon, estimated_arrival, temperature) tuple representing a predicted vehicle position and forecasted conditions at that position and time.     |
| critical_temp | The maximum safe temperature (°C) for the cargo. Any checkpoint exceeding this value contributes positively to the risk score.                        |
| Scenario      | A specific combination of (route, departure_time) being evaluated. With 3 routes × 4 departure windows = 12 scenarios per job.                        |
| Polyline      | A Google-encoded string representing a sequence of geographic coordinates. Decoded to a list of (lat, lon) pairs.                                     |
| risk_score    | A float in \[0, 1\] representing the aggregate cargo risk for a scenario. Lower is safer. Computed as mean of per-checkpoint tanh risk contributions. |
| WAT           | West Africa Time. UTC+1. Used when presenting times to users in Nigeria.                                                                              |
| job_id        | 8-character alphanumeric identifier assigned to each optimization job for async polling.                                                              |
| Timeline      | The ordered list of Checkpoints for a given (route, departure_time) scenario. The core output of TimelineService.                                     |
| LRU Cache     | Least-Recently-Used cache. Evicts the oldest unused entry when capacity is exceeded. Used for weather data keyed on (lat, lon, hour).                 |
| ASTRO         | Project code name: AI Smart Transport Route Optimizer.                                                                                                |

## **E. Recommended Python Dependencies**

\# requirements.txt

fastapi>=0.111.0

uvicorn\[standard\]>=0.29.0

httpx>=0.27.0

pydantic>=2.7.0

pydantic-settings>=2.2.0

polyline>=2.0.2

python-dotenv>=1.0.0

structlog>=24.0.0

google-generativeai>=0.7.0

redis\[asyncio\]>=5.0.0 # Phase 3 only

pytest>=8.0.0

pytest-asyncio>=0.23.0

pytest-httpx>=0.30.0