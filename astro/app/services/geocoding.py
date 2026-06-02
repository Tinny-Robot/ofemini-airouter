import httpx
import logging
from typing import List, Any
import asyncio

from app.core.config import settings

logger = logging.getLogger(__name__)

GEOCODING_API_URL = "https://maps.googleapis.com/maps/api/geocode/json"

_geocode_cache = {}

async def _reverse_geocode_point(client: httpx.AsyncClient, cp: Any) -> str:
    lat_1dp = round(cp.lat, 1)
    lon_1dp = round(cp.lon, 1)
    cache_key = (lat_1dp, lon_1dp)
    
    if cache_key in _geocode_cache:
        return _geocode_cache[cache_key]

    params = {
        "latlng": f"{cp.lat},{cp.lon}",
        "result_type": "locality|administrative_area_level_2",
        "language": "en",
        "key": settings.GOOGLE_GEOCODING_API_KEY
    }
    
    fallback = f"{lat_1dp},{lon_1dp}"
    
    try:
        resp = await client.get(GEOCODING_API_URL, params=params)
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
    if not settings.GOOGLE_GEOCODING_API_KEY:
        logger.warning("No GEOCODING_API_KEY set, using fallback coordinates")
        return [f"{round(wp.lat, 1)},{round(wp.lon, 1)}" for wp in waypoints]

    timeout = httpx.Timeout(getattr(settings, "ASTRO_HTTP_TIMEOUT_S", 10.0))
    async with httpx.AsyncClient(timeout=timeout) as client:
        tasks = [_reverse_geocode_point(client, wp) for wp in waypoints]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        names = []
        for res, wp in zip(results, waypoints):
            if isinstance(res, Exception):
                names.append(f"{round(wp.lat, 1)},{round(wp.lon, 1)}")
            else:
                names.append(res)
        return names
