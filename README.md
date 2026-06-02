## ofemini-airouter

`ofemini-airouter` is an asynchronous **FastAPI** service that recommends a **route** and **departure time** for temperature‑sensitive agricultural cargo. It evaluates multiple route alternatives and multiple departure windows, forecasts temperatures along each candidate plan, scores risk, and returns a plain‑English explanation.

### What it does

- **Routes**: fetches up to `ASTRO_MAX_ROUTES` route alternatives between origin and destination
- **Departure planning**: generates bidirectional departure windows around the requested departure time
- **Forecasting**: samples checkpoints along each route and pulls hourly temperature forecasts per checkpoint
- **Risk scoring**: computes a risk score + risk level based on critical temperature exceedance
- **Explanation**: produces an ops‑friendly summary of why the chosen plan is safest

### Default providers (free/open)

This branch defaults to free/open providers (no Google required):

- **Routing**: OSRM (Open Source Routing Machine)
- **Reverse geocoding**: Nominatim (OpenStreetMap)
- **Weather**: Open‑Meteo
- **LLM explanation**: OpenAI GPT (configurable model)

Google Directions / Geocoding / Weather and Gemini remain optional via configuration.

### API

- **Health**: `GET /api/v1/health`
- **Submit job**: `POST /api/v1/optimize` → returns `{ job_id, poll_url }` (HTTP 202)
- **Poll job**: `GET /api/v1/optimize/{job_id}` → returns status + result/error once complete

Example request body:

```json
{
  "origin": { "lat": 6.5244, "lon": 3.3792 },
  "destination": { "lat": 9.0579, "lon": 7.4951 },
  "critical_temp": 25.0,
  "departure_time": 1780000000
}
```

### Local development

```bash
cd astro
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### Docker

```bash
cd astro
docker build -t ofemini-airouter .
docker run --rm -p 8080:8080 --env-file .env ofemini-airouter
```

The container respects `PORT` (defaults to 8080).

### Configuration notes

- **Nominatim**: set `NOMINATIM_USER_AGENT` to identify your app (recommended/required by public instances).
- **OpenAI**: set `OPENAI_API_KEY` to enable GPT explanations (otherwise the service falls back to a deterministic explanation string).

### Deployment

This repo is set up to run cleanly on AWS App Runner / container platforms:
- binds to `0.0.0.0`
- reads `PORT` at runtime
- includes `astro/.dockerignore` to avoid shipping `.env` and caches

