import sys
import time
import asyncio
import datetime
import traceback

from app.core.job_store import job_store_instance
from app.core.exceptions import AstroError, classify_error
from app.models.enums import JobStatus, RiskLevel
from app.models.schemas import OptimizeRequest, JobResult, RecommendedRoute, DepartureRecommendation

from app.services.directions import get_alternatives
from app.services.timeline import build_scenarios
from app.services.weather import enrich_scenarios
from app.services.risk_scorer import rank
from app.services.geocoding import reverse_batch
from app.services.explanation import explain

async def process_job_async(job_id: str, request: OptimizeRequest):
    job_store_instance.set_status(job_id, JobStatus.PROCESSING)
    
    try:
        # 2. DirectionsService gets routes
        routes = await get_alternatives(request.origin, request.destination)
        
        # 1 & 3. TimelineService creates bidirectional departure windows and checkpoints
        req_dep_time = request.departure_time or int(time.time())
        scenarios = build_scenarios(routes, req_dep_time)
        
        # 4. Batch fetch weather for all checkpoints across all scenarios using WeatherService
        scenarios = await enrich_scenarios(scenarios)
        
        # 5. Score the scenarios using RiskScorer and sort to find the winner
        ranked_scenarios = rank(scenarios, request.critical_temp)
        winner_scenario = ranked_scenarios[0]
        
        # 6. Use GeocodingService on the winning route
        waypoint_names = await reverse_batch(winner_scenario.checkpoints)
        
        # 7. Prepare the departure_recommendation block
        delta_h = (winner_scenario.departure_time - req_dep_time) / 3600.0
        departure_rec = DepartureRecommendation(
            vs_requested_delta_hours=round(delta_h, 1),
            rationale_summary=f"Optimized departure based on critical temperature limits and minimized travel risk.",
            night_travel_involved=winner_scenario.night_travel_hours > 0,
            night_travel_hours=round(winner_scenario.night_travel_hours, 1),
        )

        # Build UTC+1 local time format for WAT (West Africa Time)
        tz_wat = datetime.timezone(datetime.timedelta(hours=1))
        dt_local = datetime.datetime.fromtimestamp(winner_scenario.departure_time, tz_wat)

        # 8. Generate the explanation with ExplanationService
        explanation = await explain(
            winner=winner_scenario,
            alternatives=ranked_scenarios[1:],
            payload=request,
            night_context=departure_rec,
            waypoint_names=waypoint_names,
            departure_local=dt_local.isoformat()
        )
        
        # 9. Wrap it all in JobResult and commit to JobStore

        recommended_route = RecommendedRoute(
            polyline=winner_scenario.route.polyline,
            waypoint_names=waypoint_names,
            departure_time=winner_scenario.departure_time,
            estimated_travel_hours=winner_scenario.estimated_travel_hours,
            max_temp_exposure=winner_scenario.max_temp_exposure,
            risk_level=winner_scenario.risk_level,
            risk_score=winner_scenario.risk_score,
            checkpoints=winner_scenario.checkpoints
        )
        
        result_model = JobResult(
            recommended_departure_time=winner_scenario.departure_time,
            recommended_departure_local=dt_local.isoformat(),
            recommended_route=recommended_route,
            departure_recommendation=departure_rec,
            explanation=explanation,
            alternatives_considered=len(ranked_scenarios) - 1
        )
        
        job_store_instance.set_result(job_id, result_model.model_dump(mode="json"))
        
    except AstroError as e:
        error_code, _ = classify_error(e)
        job_store_instance.set_failed(job_id, str(e), error_code)
    except Exception as e:
        traceback.print_exc()
        job_store_instance.set_failed(job_id, str(e), "WORKER_ERROR")

def process_job(job_id: str, request: OptimizeRequest):
    asyncio.run(process_job_async(job_id, request))
