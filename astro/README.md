# ASTRO - AI-Powered Smart Transport Timing & Route Optimization System

ASTRO is an asynchronous REST API service built with FastAPI that optimizes agricultural transport routes. It evaluates both spatial and temporal factors (routes and departure times) to keep temperature-sensitive cargo safe. It integrates with Google Directions, Google Geocoding, Open-Meteo, and Google Gemini to provide a data-driven recommended route, departure window, and a human-readable explanation.

## Project Structure

* `app/api/` - FastAPI routers and endpoints
* `app/core/` - Configuration, exceptions, and the in-memory job store
* `app/models/` - Pydantic schemas and Enums
* `app/services/` - Independent service modules (Directions, Geocoding, Weather, Timeline, RiskScorer, Explanation)
* `app/workers/` - Background async task orchestrators

## Prerequisites

* Python 3.11+
* Google Cloud Platform API Key (with Directions API and Geocoding API enabled)
* Google Gemini API Key

## Setup Instructions

1. **Navigate to the project directory**
   ```bash
   cd astro
   ```

2. **Create and activate a virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   Copy the example environment file and fill in your keys:
   ```bash
   cp .env.example .env
   ```
   *Note: You can use the same Google API Key for both `GOOGLE_DIRECTIONS_API_KEY` and `GOOGLE_GEOCODING_API_KEY`.*

## How to Run

### Running Locally (Development)

Start the Uvicorn server with hot-reload enabled:

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

The API will be available at `http://localhost:8000`. You can view the interactive Swagger documentation at `http://localhost:8000/docs`.

### Running with Docker

You can also build and run the application using Docker:

1. **Build the image**
   ```bash
   docker build -t astro-api .
   ```

2. **Run the container**
   ```bash
   docker run -p 8000:8000 --env-file .env astro-api
   ```

## Key API Endpoints

* `GET /api/v1/health` - Check if the API is running
* `POST /api/v1/optimize` - Submit a new optimization job
* `GET /api/v1/optimize/{job_id}` - Poll for job completion using the ID returned from the POST request

## Running Tests

To run the integration tests:
```bash
pytest tests/
```