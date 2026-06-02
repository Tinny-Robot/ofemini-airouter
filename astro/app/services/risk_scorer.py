import math
import logging
from typing import List, Any
from datetime import datetime, timezone, timedelta

logger = logging.getLogger(__name__)

# Risk contribution assigned to a checkpoint whose weather could not be fetched.
# Missing data must NOT read as "safe" (0.0) or a route with failed forecasts
# could win purely because we lack information about it.
MISSING_DATA_RISK_PENALTY = 0.5

def is_night_checkpoint(timestamp: int) -> bool:
    """
    A checkpoint is classified as a night checkpoint if its estimated_arrival (converted to WAT)
    falls within 21:00-05:00 WAT.
    WAT is UTC+1.
    """
    dt_utc = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    wat_tz = timezone(timedelta(hours=1))
    dt_wat = dt_utc.astimezone(wat_tz)
    hour = dt_wat.hour
    return hour >= 21 or hour < 5

def rank(scenarios: List[Any], critical_temp: float) -> List[Any]:
    for scenario in scenarios:
        valid_temps = []
        night_checkpoints = 0
        total_risk = 0.0
        missing_count = 0
        
        for cp in scenario.checkpoints:
            cp.exceeds_critical = False
            cp.risk_contribution = 0.0
            
            if cp.temperature_c is not None:
                valid_temps.append(cp.temperature_c)
                excess = max(0, cp.temperature_c - critical_temp)
                if excess > 0:
                    cp.exceeds_critical = True
                
                # Risk calculation
                cp.risk_contribution = math.tanh(excess / 5.0)
                total_risk += cp.risk_contribution
            else:
                # No weather data: apply a penalty so unknown != safe.
                cp.risk_contribution = MISSING_DATA_RISK_PENALTY
                total_risk += cp.risk_contribution
                missing_count += 1
                
            if is_night_checkpoint(cp.estimated_arrival):
                night_checkpoints += 1

        # Mean risk_score (missing-data penalties are included in total_risk).
        num_cps = len(scenario.checkpoints)
        scenario.risk_score = round(total_risk / num_cps if num_cps > 0 else 0.0, 3)
        if missing_count:
            logger.warning(
                "Scenario (route %s, dep %s) missing weather for %d/%d checkpoints; risk penalized.",
                getattr(scenario.route, "route_index", "?"), scenario.departure_time, missing_count, num_cps,
            )
        
        # Max temp exposure
        scenario.max_temp_exposure = max(valid_temps) if valid_temps else 0.0
        
        # Risk level classification
        if scenario.risk_score <= 0.15:
            scenario.risk_level = "low"
        elif scenario.risk_score <= 0.35:
            scenario.risk_level = "medium"
        elif scenario.risk_score <= 0.65:
            scenario.risk_level = "high"
        else:
            scenario.risk_level = "critical"

        # Night travel hours metric per Addendum A.4
        scenario.night_travel_hours = (night_checkpoints * (scenario.estimated_travel_hours / num_cps)) if num_cps else 0.0

    # Tie-breaking logic from Addendum A.6
    # 1. Lower risk_score
    # 2. More night_travel_hours (if risk scores within 0.05)
    # 3. Shorter estimated_travel_hours
    # 4. Closer to requested departure_time (done outside this func or we don't have requested here, assuming requested exists on payload, not scenario, so we just use departure_time stability)

    def sort_key(s: Any):
        # We bucket risk scores by 0.05 blocks to allow night travel hours to tie-break loosely similar risks
        risk_bucket = round(s.risk_score * 20) / 20.0
        return (
            risk_bucket,
            -s.night_travel_hours,
            s.estimated_travel_hours,
            s.departure_time # Fallback
        )
    
    return sorted(scenarios, key=sort_key)
