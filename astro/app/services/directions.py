import httpx
import logging
import asyncio
from typing import List, Dict, Any

from app.core.config import settings
from app.core.exceptions import NoRoutesFoundError, QuotaExceededError, ConfigurationError, RouteParseError

logger = logging.getLogger(__name__)

GOOGLE_DIRECTIONS_API_URL = "https://maps.googleapis.com/maps/api/directions/json"


async def get_alternatives(origin: Any, destination: Any) -> List[Any]:
    """
    Fetches up to 3 route alternatives between origin and destination.
    Decodes the polyline and samples it to ~50 points maximum.
    """
    provider = getattr(settings, "ASTRO_DIRECTIONS_PROVIDER", "google")

    if provider == "osrm":
        return await _get_alternatives_osrm(origin, destination)

    if not settings.GOOGLE_DIRECTIONS_API_KEY:
        raise ConfigurationError("GOOGLE_DIRECTIONS_API_KEY is not set.")

    params = {
        "origin": f"{origin.lat},{origin.lon}",
        "destination": f"{destination.lat},{destination.lon}",
        "alternatives": "true",
        "mode": "driving",
        "units": "metric",
        "language": "en",
        "key": settings.GOOGLE_DIRECTIONS_API_KEY,
    }

    # Retry logic (max 2 retries, 500 ms backoff)
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=settings.ASTRO_HTTP_TIMEOUT_S) as client:
                response = await client.get(GOOGLE_DIRECTIONS_API_URL, params=params)
                response.raise_for_status()
                data = response.json()
        except httpx.RequestError as e:
            if attempt == 2:
                logger.error("Failed to fetch directions after 3 attempts.")
                raise RouteParseError(f"HTTP Request failed: {e}")
            await asyncio.sleep(0.5 * (attempt + 1))
            continue
            
        status = data.get("status")
        if status == "ZERO_RESULTS":
            raise NoRoutesFoundError("No road route found between the given coordinates.")
        elif status == "OVER_DAILY_LIMIT" or status == "OVER_QUERY_LIMIT":
            raise QuotaExceededError("Google Directions API quota exceeded.")
        elif status == "REQUEST_DENIED":
            raise ConfigurationError("Google Directions API request denied. Check API key.")
        elif status == "INVALID_REQUEST":
            raise ValueError("Invalid request coordinates to Google Directions API.")
        elif status != "OK":
            if attempt == 2:
                raise RouteParseError(f"Google Directions API error: {status}")
            await asyncio.sleep(0.5 * (attempt + 1))
            continue
            
        break

    routes = []
    directions_routes = data.get("routes", [])
    if not directions_routes:
        raise NoRoutesFoundError("No route returned from Google.")

    # We expect up to 3 route alternatives
    for idx, r in enumerate(directions_routes[:settings.ASTRO_MAX_ROUTES]):
        try:
            legs_data = r["legs"]
            total_distance_m = sum(leg["distance"]["value"] for leg in legs_data)
            total_duration_s = sum(leg["duration"]["value"] for leg in legs_data)
            encoded_polyline = r["overview_polyline"]["points"]
            # Lazy import: only needed for Google polylines.
            import polyline  # type: ignore
            decoded_points = polyline.decode(encoded_polyline)
            
            from app.models.schemas import Leg
            parsed_legs = [
                Leg(distance_m=leg["distance"]["value"], duration_s=leg["duration"]["value"])
                for leg in legs_data
            ]

            # Sample to ~50 points maximum
            max_points = 50
            if len(decoded_points) > max_points:
                step = max(1, len(decoded_points) // max_points)
                sampled_points = decoded_points[::step]
                # Ensure the last point is always included
                if sampled_points[-1] != decoded_points[-1]:
                    sampled_points.append(decoded_points[-1])
            else:
                sampled_points = decoded_points

            # In models, LatLon could be represented differently. We assign as dicts or objects depending on what we have.
            # Using dicts or relying on kwargs for instantiation.
            from app.models.schemas import Route, LatLon
            lat_lons = [LatLon(lat=lat, lon=lon) for lat, lon in sampled_points]

            route_obj = Route(
                route_index=idx,
                polyline=lat_lons,
                total_distance_m=total_distance_m,
                total_duration_s=total_duration_s,
                legs=parsed_legs
            )
            routes.append(route_obj)
        except (KeyError, Exception) as e:
            logger.warning(f"Error parsing route alternative {idx}: {e}")
            continue

    if not routes:
        raise RouteParseError("Failed to parse any valid routes from API response.")

    return routes


async def _get_alternatives_osrm(origin: Any, destination: Any) -> List[Any]:
    """
    Free routing via OSRM (Open Source Routing Machine).

    Uses GeoJSON geometries to avoid any polyline encoding dependency.
    """
    base = (getattr(settings, "OSRM_BASE_URL", "") or "").rstrip("/")
    if not base:
        raise ConfigurationError("OSRM_BASE_URL is not set.")

    url = f"{base}/route/v1/driving/{origin.lon},{origin.lat};{destination.lon},{destination.lat}"
    params = {
        "alternatives": "true",
        "overview": "full",
        "geometries": "geojson",
        "steps": "false",
        # annotations=false by default
    }

    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=settings.ASTRO_HTTP_TIMEOUT_S) as client:
                resp = await client.get(url, params=params, headers={"Accept": "application/json"})
                resp.raise_for_status()
                data = resp.json()
        except httpx.RequestError as e:
            if attempt == 2:
                raise RouteParseError(f"OSRM HTTP request failed: {e}")
            await asyncio.sleep(0.5 * (attempt + 1))
            continue

        code = data.get("code")
        if code == "Ok":
            break
        if code in {"NoRoute", "NoSegment"}:
            raise NoRoutesFoundError("No road route found between the given coordinates.")
        if attempt == 2:
            raise RouteParseError(f"OSRM routing error: {code}")
        await asyncio.sleep(0.5 * (attempt + 1))

    osrm_routes = data.get("routes", []) or []
    if not osrm_routes:
        raise NoRoutesFoundError("No route returned from OSRM.")

    from app.models.schemas import Route, LatLon, Leg

    routes = []
    for idx, r in enumerate(osrm_routes[: settings.ASTRO_MAX_ROUTES]):
        try:
            total_distance_m = int(r.get("distance", 0))
            total_duration_s = int(r.get("duration", 0))

            coords = (r.get("geometry") or {}).get("coordinates") or []
            # OSRM GeoJSON coordinates are [lon, lat]
            decoded_points = [(lat, lon) for lon, lat in coords if isinstance(lon, (int, float)) and isinstance(lat, (int, float))]

            if not decoded_points:
                raise RouteParseError("OSRM returned empty geometry.")

            max_points = 50
            if len(decoded_points) > max_points:
                step = max(1, len(decoded_points) // max_points)
                sampled_points = decoded_points[::step]
                if sampled_points[-1] != decoded_points[-1]:
                    sampled_points.append(decoded_points[-1])
            else:
                sampled_points = decoded_points

            lat_lons = [LatLon(lat=lat, lon=lon) for lat, lon in sampled_points]

            # OSRM can provide legs, but without step breakdown we treat it as one leg.
            parsed_legs = [Leg(distance_m=total_distance_m, duration_s=total_duration_s)]

            routes.append(
                Route(
                    route_index=idx,
                    polyline=lat_lons,
                    total_distance_m=total_distance_m,
                    total_duration_s=total_duration_s,
                    legs=parsed_legs,
                )
            )
        except Exception as e:
            logger.warning(f"Error parsing OSRM route alternative {idx}: {e}")
            continue

    if not routes:
        raise RouteParseError("Failed to parse any valid routes from OSRM response.")

    return routes
