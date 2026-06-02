import asyncio
import logging
import time
from typing import List, Any
import httpx
from datetime import datetime, timezone

from app.core.config import settings

logger = logging.getLogger(__name__)

OPEN_METEO_API_URL = "https://api.open-meteo.com/v1/forecast"
GOOGLE_WEATHER_API_URL = "https://weather.googleapis.com/v1/forecast/hours:lookup"

# Google's hourly forecast horizon is 240 hours (10 days) from the current hour.
# Within this window we prefer Google Weather; beyond it we fall back to Open-Meteo.
GOOGLE_FORECAST_HORIZON_S = 10 * 24 * 3600
GOOGLE_MAX_PAGES = 10  # 24 hours/page * 10 = 240 hours, the API maximum

# Simple in-memory dict cache, source-agnostic.
# Key: (lat_rounded, lon_rounded, timestamp_floored_to_hour)
_weather_cache = {}


def _hour_floor_ts(ts: int) -> int:
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    return int(dt.replace(minute=0, second=0, microsecond=0).timestamp())


def _parse_iso_hour_ts(iso_str: str) -> int:
    # Google returns interval.startTime like "2026-02-07T04:00:00Z" (UTC, hour-aligned).
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return int(dt.replace(minute=0, second=0, microsecond=0).timestamp())


async def _fetch_weather(client: httpx.AsyncClient, cp: Any) -> float | None:
    # Round to 2 decimal places
    lat_2dp = round(cp.lat, 2)
    lon_2dp = round(cp.lon, 2)

    # Floor timestamp to hour
    hour_timestamp = _hour_floor_ts(cp.estimated_arrival)
    cache_key = (lat_2dp, lon_2dp, hour_timestamp)

    if cache_key in _weather_cache:
        return _weather_cache[cache_key]

    now_hour_ts = _hour_floor_ts(int(time.time()))
    lead_seconds = hour_timestamp - now_hour_ts

    # Within the next 10 days (and not in the past) -> Google Weather (optional).
    if 0 <= lead_seconds < GOOGLE_FORECAST_HORIZON_S and getattr(settings, "GOOGLE_WEATHER_API_KEY", ""):
        temp = await _fetch_google_weather(client, lat_2dp, lon_2dp, hour_timestamp, now_hour_ts)
        if temp is not None:
            return temp
        logger.info("Google Weather missed for %s,%s; falling back to Open-Meteo", lat_2dp, lon_2dp)

    # Beyond 10 days, in the past, or Google failed -> Open-Meteo.
    return await _fetch_open_meteo(client, lat_2dp, lon_2dp, hour_timestamp)


async def _fetch_google_weather(
    client: httpx.AsyncClient,
    lat_2dp: float,
    lon_2dp: float,
    target_hour_ts: int,
    now_hour_ts: int,
) -> float | None:
    """Fetch hourly temperature from the Google Weather API, caching every hour returned."""
    # Number of hours from the current hour up to (and including) the target hour.
    lead_hours = int((target_hour_ts - now_hour_ts) // 3600) + 1
    lead_hours = max(1, min(lead_hours, 240))

    page_token = None
    try:
        for _ in range(GOOGLE_MAX_PAGES):
            params = {
                "key": settings.GOOGLE_WEATHER_API_KEY,
                "location.latitude": lat_2dp,
                "location.longitude": lon_2dp,
                "hours": lead_hours,
                "pageSize": 24,
                "unitsSystem": "METRIC",
            }
            if page_token:
                params["pageToken"] = page_token

            resp = await client.get(GOOGLE_WEATHER_API_URL, params=params)
            resp.raise_for_status()
            data = resp.json()

            for fh in data.get("forecastHours", []):
                start = fh.get("interval", {}).get("startTime")
                degrees = fh.get("temperature", {}).get("degrees")
                if start is None or degrees is None:
                    continue
                ts = _parse_iso_hour_ts(start)
                _weather_cache[(lat_2dp, lon_2dp, ts)] = degrees

            cache_key = (lat_2dp, lon_2dp, target_hour_ts)
            if cache_key in _weather_cache:
                return _weather_cache[cache_key]

            page_token = data.get("nextPageToken")
            if not page_token:
                break
    except Exception as e:
        logger.warning(f"Google Weather fetch failed for {lat_2dp}, {lon_2dp}: {e}")
        return None

    return _weather_cache.get((lat_2dp, lon_2dp, target_hour_ts))


async def _fetch_open_meteo(
    client: httpx.AsyncClient,
    lat_2dp: float,
    lon_2dp: float,
    target_hour_ts: int,
) -> float | None:
    dt = datetime.fromtimestamp(target_hour_ts, tz=timezone.utc)
    params = {
        "latitude": lat_2dp,
        "longitude": lon_2dp,
        "hourly": "temperature_2m",
        "timezone": "UTC",
        "forecast_days": 16,
    }

    try:
        resp = await client.get(OPEN_METEO_API_URL, params=params)
        resp.raise_for_status()
        data = resp.json()

        times = data["hourly"]["time"]
        temps = data["hourly"]["temperature_2m"]

        # Open-Meteo time strings are hour-aligned in UTC, e.g. "2026-02-07T04:00".
        target_iso = dt.strftime("%Y-%m-%dT%H:00")

        try:
            target_idx = times.index(target_iso)
            temp = temps[target_idx]
            _weather_cache[(lat_2dp, lon_2dp, target_hour_ts)] = temp
            return temp
        except ValueError:
            logger.warning(f"Time {target_iso} not in Open-Meteo forecast response")
            return None

    except Exception as e:
        logger.warning(f"Open-Meteo fetch failed for {lat_2dp}, {lon_2dp}: {e}")
        return None

async def enrich_scenarios(scenarios: List[Any]) -> List[Any]:
    """
    Batch fetches weather forecasts concurrently for all checkpoints in all scenarios.
    """
    timeout = httpx.Timeout(getattr(settings, "ASTRO_HTTP_TIMEOUT_S", 10.0))
    async with httpx.AsyncClient(timeout=timeout) as client:
        # Flatten all checkpoints to process concurrently
        all_cps = []
        for s in scenarios:
            for cp in s.checkpoints:
                all_cps.append(cp)

        # Batch them using asyncio.gather
        tasks = [_fetch_weather(client, cp) for cp in all_cps]
        temps = await asyncio.gather(*tasks, return_exceptions=True)

        for cp, temp in zip(all_cps, temps):
            if isinstance(temp, Exception):
                logger.warning(f"Encountered exception fetching weather: {temp}")
                cp.temperature_c = None
            else:
                cp.temperature_c = temp

    return scenarios
