import httpx
import logging
from typing import List, Any
import asyncio

from app.core.config import settings

logger = logging.getLogger(__name__)

GOOGLE_GEOCODING_API_URL = "https://maps.googleapis.com/maps/api/geocode/json"

_geocode_cache = {}

async def _reverse_geocode_point(client: httpx.AsyncClient, cp: Any) -> str:
    lat_1dp = round(cp.lat, 1)
    lon_1dp = round(cp.lon, 1)
    cache_key = (lat_1dp, lon_1dp)
    
    if cache_key in _geocode_cache:
        return _geocode_cache[cache_key]

    provider = getattr(settings, "ASTRO_GEOCODING_PROVIDER", "google")
    if provider == "none":
        fallback = f"{lat_1dp},{lon_1dp}"
        _geocode_cache[cache_key] = fallback
        return fallback

    if provider == "nominatim":
        fallback = f"{lat_1dp},{lon_1dp}"
        base = (getattr(settings, "NOMINATIM_BASE_URL", "") or "").rstrip("/")
        ua = getattr(settings, "NOMINATIM_USER_AGENT", "") or "astro/1.0"

        if not base:
            logger.warning("No NOMINATIM_BASE_URL set, using fallback coordinates")
            _geocode_cache[cache_key] = fallback
            return fallback

        params = {
            "format": "jsonv2",
            "lat": cp.lat,
            "lon": cp.lon,
            "zoom": 10,
            "addressdetails": 1,
        }

        try:
            resp = await client.get(
                f"{base}/reverse",
                params=params,
                headers={"User-Agent": ua, "Accept": "application/json"},
            )
            resp.raise_for_status()
            data = resp.json() or {}

            address = data.get("address") or {}
            # Prefer a compact locality-like label if present.
            name = (
                address.get("city")
                or address.get("town")
                or address.get("village")
                or address.get("municipality")
                or address.get("county")
                or data.get("name")
                or data.get("display_name")
                or fallback
            )

            _geocode_cache[cache_key] = name
            return name
        except Exception as e:
            logger.warning(f"Nominatim reverse geocoding failed for {cp.lat},{cp.lon}: {e}")
            _geocode_cache[cache_key] = fallback
            return fallback

    params = {
        "latlng": f"{cp.lat},{cp.lon}",
        "result_type": "locality|administrative_area_level_2",
        "language": "en",
        "key": settings.GOOGLE_GEOCODING_API_KEY
    }
    
    fallback = f"{lat_1dp},{lon_1dp}"
    
    try:
        resp = await client.get(GOOGLE_GEOCODING_API_URL, params=params)
        resp.raise_for_status()
        data = resp.json()
        
        if data.get("status") == "OK" and data.get("results"):
            # Get the first place name
            addr = data["results"][0].get("formatted_address", fallback)
            # Simplify to just the city/town optionally, but formatted_address is good.
            # Usually locality is enough
            for ac in data["results"][0].get("address_components", []):
                if "locality" in ac["types"]:
                    addr = ac["long_name"]
                    break
            
            _geocode_cache[cache_key] = addr
            return addr
        else:
            return fallback
    except Exception as e:
        logger.warning(f"Geocoding failed for {cp.lat},{cp.lon}: {e}")
        return fallback

async def reverse_batch(waypoints: List[Any]) -> List[str]:
    """
    Reverse geocodes a batch of checkpoints for the recommended route.
    """
    provider = getattr(settings, "ASTRO_GEOCODING_PROVIDER", "google")
    if provider == "google" and not settings.GOOGLE_GEOCODING_API_KEY:
        logger.warning("No GOOGLE_GEOCODING_API_KEY set, using fallback coordinates")
        return [f"{round(wp.lat, 1)},{round(wp.lon, 1)}" for wp in waypoints]

    timeout = httpx.Timeout(getattr(settings, "ASTRO_HTTP_TIMEOUT_S", 10.0))
    async with httpx.AsyncClient(timeout=timeout) as client:
        # Nominatim public instances are rate limited; keep concurrency low.
        sem = asyncio.Semaphore(2 if provider == "nominatim" else 10)

        async def _guarded(wp: Any):
            async with sem:
                res = await _reverse_geocode_point(client, wp)
                if provider == "nominatim":
                    await asyncio.sleep(1.0)
                return res

        results = await asyncio.gather(*[_guarded(wp) for wp in waypoints], return_exceptions=True)
        
        names = []
        for res, wp in zip(results, waypoints):
            if isinstance(res, Exception):
                names.append(f"{round(wp.lat, 1)},{round(wp.lon, 1)}")
            else:
                names.append(res)
        return names
