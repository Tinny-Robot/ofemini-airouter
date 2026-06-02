from math import radians, sin, cos, sqrt, atan2
import logging
from typing import List, Any
from app.core.config import settings
from app.models.schemas import Scenario, Checkpoint

logger = logging.getLogger(__name__)

def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great circle distance in meters between two points on the earth."""
    R = 6371000  # Earth radius in metres
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi = radians(lat2 - lat1)
    dlambda = radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(dlambda / 2) ** 2
    return R * 2 * atan2(sqrt(a), sqrt(1 - a))

def build_scenarios(routes: List[Any], requested_departure_time: int) -> List[Any]:
    """
    Builds bidirectional departure windows and checkpoint timelines.
    """
    scenarios = []
    
    # Bi-directional window implementation
    window_back = getattr(settings, "ASTRO_DEPARTURE_WINDOW_HOURS_BACK", 12)
    window_fwd = getattr(settings, "ASTRO_DEPARTURE_WINDOW_HOURS_FWD", 12)
    interval = getattr(settings, "ASTRO_DEPARTURE_INTERVAL_H", 6)
    
    window_start = requested_departure_time - (window_back * 3600)
    window_end = requested_departure_time + (window_fwd * 3600)
    
    # +1 to ensure the end of the range might be included if exact
    departure_candidates = list(range(window_start, window_end + 1, interval * 3600))
    
    # Ensure requested_departure_time is exactly one of the candidates if interval aligns, 
    # but the range guarantees coverage.
    if requested_departure_time not in departure_candidates:
        departure_candidates.append(requested_departure_time)
        departure_candidates.sort()

    for route in routes:
        if route.total_distance_m == 0:
            continue
        speed_m_s = route.total_distance_m / max(1, route.total_duration_s)
        
        for dep_time in departure_candidates:
            checkpoints = []
            cumulative_distance = 0.0
            
            # Polyline points
            points = route.polyline
            if not points:
                continue
                
            # Sample to max 15 points
            max_checkpoints = getattr(settings, "ASTRO_MAX_CHECKPOINTS", 15)
            # Minimum 1 checkpoint per hour of estimated travel time
            min_checkpoints = max(2, int(route.total_duration_s / 3600))
            num_points_to_sample = min(max_checkpoints, max(min_checkpoints, len(points)))
            
            sampled_indices = set()
            if num_points_to_sample <= 2:
                sampled_indices = {0, len(points) - 1}
            else:
                step = (len(points) - 1) / (num_points_to_sample - 1)
                sampled_indices = {int(round(i * step)) for i in range(num_points_to_sample)}
                sampled_indices.add(0)
                sampled_indices.add(len(points) - 1)
            
            sampled_indices = sorted(list(sampled_indices))
            
            prev_point = points[0]
            for i, p in enumerate(points):
                # Calculate running distance
                if i > 0:
                    dist = haversine_m(prev_point.lat, prev_point.lon, p.lat, p.lon)
                    cumulative_distance += dist
                
                if i in sampled_indices:
                    estimated_arr = int(dep_time + (cumulative_distance / speed_m_s))
                    cp = Checkpoint(
                        lat=p.lat,
                        lon=p.lon,
                        estimated_arrival=estimated_arr,
                        temperature_c=None,
                        exceeds_critical=False,
                        risk_contribution=0.0
                    )
                    checkpoints.append(cp)
                
                prev_point = p

            scenario = Scenario(
                route=route,
                departure_time=dep_time,
                checkpoints=checkpoints,
                estimated_travel_hours=round(route.total_duration_s / 3600, 2),
                max_temp_exposure=0.0,
                risk_score=0.0,
                risk_level="unknown",
            )
            scenarios.append(scenario)
            
    return scenarios
