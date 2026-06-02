import json
import logging
from typing import Any
from app.core.config import settings

logger = logging.getLogger(__name__)

async def explain(
    winner: Any,
    alternatives: list[Any],
    payload: Any,
    night_context: Any = None,
    waypoint_names: list[str] | None = None,
    departure_local: str | None = None,
) -> str:
    """
    Generates a human-readable explanation using the configured LLM provider.
    """
    alternatives_considered = len(alternatives)

    provider = getattr(settings, "ASTRO_LLM_PROVIDER", "gemini")

    if provider in {"none", ""}:
        return _fallback_explanation(winner, night_context, alternatives_considered, departure_local)

    if provider == "openai":
        if not getattr(settings, "OPENAI_API_KEY", ""):
            logger.warning("No OPENAI_API_KEY set, using fallback explanation")
            return _fallback_explanation(winner, night_context, alternatives_considered, departure_local)
        return await _explain_openai(
            winner=winner,
            alternatives=alternatives,
            payload=payload,
            night_context=night_context,
            waypoint_names=waypoint_names,
            departure_local=departure_local,
        )

    if not settings.GEMINI_API_KEY:
        logger.warning("No GEMINI_API_KEY set, using fallback explanation")
        return _fallback_explanation(winner, night_context, alternatives_considered, departure_local)

    # Derive richer signals so the explanation can be detailed and specific.
    checkpoints = getattr(winner, "checkpoints", []) or []
    breaching_checkpoints = sum(1 for c in checkpoints if getattr(c, "exceeds_critical", False))
    distance_km = round(getattr(winner.route, "total_distance_m", 0) / 1000.0, 1)
    delta_hours = round(getattr(night_context, "vs_requested_delta_hours", 0.0), 1) if night_context else None

    # Construct context
    context = {
        "alternatives_considered": alternatives_considered,
        "critical_temp": payload.critical_temp,
        "recommended": {
            "departure_local_time": departure_local,
            "departure_shift_vs_requested_hours": delta_hours,
            "travel_hours": round(winner.estimated_travel_hours, 1),
            "distance_km": distance_km,
            "max_temp": round(winner.max_temp_exposure, 1),
            "temp_margin_below_critical": round(payload.critical_temp - winner.max_temp_exposure, 1),
            "risk_score": round(winner.risk_score, 2),
            "risk_level": winner.risk_level,
            "total_checkpoints": len(checkpoints),
            "checkpoints_exceeding_critical": breaching_checkpoints,
            "night_travel_hours": round(getattr(winner, "night_travel_hours", 0.0), 1),
            "route_waypoints": (waypoint_names or [])[:8],
        },
        "alternatives": [
            {
                "travel_hours": round(alt.estimated_travel_hours, 1),
                "max_temp": round(alt.max_temp_exposure, 1),
                "risk_score": round(alt.risk_score, 2),
                "risk_level": alt.risk_level,
                "night_travel_hours": round(getattr(alt, "night_travel_hours", 0.0), 1),
            }
            for alt in alternatives[:4]
        ],
    }

    prompt = (
        "You are a logistics intelligence assistant explaining transport routing decisions to a non-technical "
        "operations manager. Write in plain English and avoid jargon.\n\n"
        "Write a DETAILED explanation of AT LEAST 2-3 sentences, You cover as much of the following:\n"
        f"- State briefly that the system evaluated {alternatives_considered} alternative route/departure combination(s) "
        "before selecting this one, and explicitly reference that comparison.\n"
        "- Name the recommended route using its key waypoints, the recommended local departure time,"
        "- Cite the specific numbers: estimated travel hours, distance, the peak (max) cargo temperature, how that compares "
        "to the critical temperature limit, the risk score and risk level.\n"
        "- Explain WHY this combination keeps the cargo safely below the critical temperature (e.g. temperature margin, "
        "how many checkpoints stayed under the limit).\n"
        "- Explain concretely what made the rejected alternatives worse, citing their higher peak temperatures, longer "
        "travel times, or higher risk scores from the data.\n"
        "Style your response in Markdown format."
        f"\nContext details (JSON): {json.dumps(context)}\n"
    )

    if night_context and night_context.night_travel_involved:
        prompt += (
            f"\nThis recommendation involves night-time driving "
            f"({night_context.night_travel_hours:.1f} hours). You MUST also include sentences that:\n"
            "1. Explain why the night departure lowers cargo temperature risk (with specific temperatures).\n"
            "2. Acknowledge the operational tradeoffs: driver fatigue, visibility, fuel availability.\n"
            "3. End with a clear statement that the final departure decision rests with the operations manager based on "
            "their assessment of road conditions and driver readiness.\n"
            "Do NOT recommend against night travel — present it as the data-supported option with known caveats."
        )

    try:
        # Lazy import so the repo can run without google-genai installed when using OpenAI.
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore

        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        resp = client.models.generate_content(
            model="gemini-3.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.3,
                max_output_tokens=1500,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
        text = getattr(resp, "text", None)
        if not text:
            logger.warning("Gemini returned empty/truncated text; using fallback explanation")
            return _fallback_explanation(winner, night_context, alternatives_considered, departure_local)
        return str(text)
    except Exception as e:
        logger.error(f"Gemini API failure: {e}")
        return _fallback_explanation(winner, night_context, alternatives_considered, departure_local)


async def _explain_openai(
    winner: Any,
    alternatives: list[Any],
    payload: Any,
    night_context: Any = None,
    waypoint_names: list[str] | None = None,
    departure_local: str | None = None,
) -> str:
    alternatives_considered = len(alternatives)

    checkpoints = getattr(winner, "checkpoints", []) or []
    breaching_checkpoints = sum(1 for c in checkpoints if getattr(c, "exceeds_critical", False))
    distance_km = round(getattr(winner.route, "total_distance_m", 0) / 1000.0, 1)
    delta_hours = round(getattr(night_context, "vs_requested_delta_hours", 0.0), 1) if night_context else None

    context = {
        "alternatives_considered": alternatives_considered,
        "critical_temp": payload.critical_temp,
        "recommended": {
            "departure_local_time": departure_local,
            "departure_shift_vs_requested_hours": delta_hours,
            "travel_hours": round(winner.estimated_travel_hours, 1),
            "distance_km": distance_km,
            "max_temp": round(winner.max_temp_exposure, 1),
            "temp_margin_below_critical": round(payload.critical_temp - winner.max_temp_exposure, 1),
            "risk_score": round(winner.risk_score, 2),
            "risk_level": winner.risk_level,
            "total_checkpoints": len(checkpoints),
            "checkpoints_exceeding_critical": breaching_checkpoints,
            "night_travel_hours": round(getattr(winner, "night_travel_hours", 0.0), 1),
            "route_waypoints": (waypoint_names or [])[:8],
        },
        "alternatives": [
            {
                "travel_hours": round(alt.estimated_travel_hours, 1),
                "max_temp": round(alt.max_temp_exposure, 1),
                "risk_score": round(alt.risk_score, 2),
                "risk_level": alt.risk_level,
                "night_travel_hours": round(getattr(alt, "night_travel_hours", 0.0), 1),
            }
            for alt in alternatives[:4]
        ],
    }

    system = (
        "You are a logistics intelligence assistant explaining transport routing decisions to a non-technical "
        "operations manager. Write in plain English and avoid jargon."
    )
    user = (
        "Write a DETAILED explanation of AT LEAST 2-3 sentences. You MUST cover as much of the following as possible:\n"
        f"- State briefly that the system evaluated {alternatives_considered} alternative route/departure combination(s) "
        "before selecting this one, and explicitly reference that comparison.\n"
        "- Name the recommended route using its key waypoints, the recommended local departure time.\n"
        "- Cite the specific numbers: estimated travel hours, distance, the peak (max) cargo temperature, how that compares "
        "to the critical temperature limit, the risk score and risk level.\n"
        "- Explain WHY this combination keeps the cargo safely below the critical temperature.\n"
        "- Explain concretely what made the rejected alternatives worse, citing their higher peak temperatures, longer "
        "travel times, or higher risk scores from the data.\n"
        "Style your response in Markdown format.\n"
        f"\nContext details (JSON): {json.dumps(context)}\n"
    )

    if night_context and night_context.night_travel_involved:
        user += (
            f"\nThis recommendation involves night-time driving ({night_context.night_travel_hours:.1f} hours). "
            "You MUST also include sentences that:\n"
            "1. Explain why the night departure lowers cargo temperature risk (with specific temperatures).\n"
            "2. Acknowledge the operational tradeoffs: driver fatigue, visibility, fuel availability.\n"
            "3. End with a clear statement that the final departure decision rests with the operations manager based on "
            "their assessment of road conditions and driver readiness.\n"
            "Do NOT recommend against night travel — present it as the data-supported option with known caveats.\n"
        )

    try:
        # Lazy import to keep OpenAI optional.
        from openai import AsyncOpenAI  # type: ignore

        client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        model = getattr(settings, "OPENAI_MODEL", "gpt-4.1-mini")

        # Prefer the Responses API when available (OpenAI SDK v1+).
        resp = await client.responses.create(
            model=model,
            input=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.3,
            max_output_tokens=1500,
        )

        text = getattr(resp, "output_text", None)
        if not text:
            logger.warning("OpenAI returned empty text; using fallback explanation")
            return _fallback_explanation(winner, night_context, alternatives_considered, departure_local)
        return str(text)
    except Exception as e:
        logger.error(f"OpenAI API failure: {e}")
        return _fallback_explanation(winner, night_context, alternatives_considered, departure_local)


def _fallback_explanation(
    winner: Any,
    night_context: Any = None,
    alternatives_considered: int = 0,
    departure_local: str | None = None,
) -> str:
    distance_km = round(getattr(winner.route, "total_distance_m", 0) / 1000.0, 1)
    when = f" departing at {departure_local}" if departure_local else ""
    exp = (
        f"After evaluating {alternatives_considered} alternative route and departure-time combination(s), the system recommends this option"
        f"{when}. The journey covers roughly {distance_km} km over about {winner.estimated_travel_hours:.1f} hours of travel, "
        f"and the cargo is projected to peak at a maximum of {winner.max_temp_exposure:.1f}°C, which keeps it within the acceptable range. "
        f"This results in a '{winner.risk_level}' risk level with a risk score of {winner.risk_score:.2f}. "
        "The rejected alternatives were ranked lower because they exposed the cargo to higher peak temperatures, longer travel durations, "
        "or carried a greater overall risk score, making this the safest balance of speed and temperature protection."
    )
    if night_context and night_context.night_travel_involved:
        exp += (
            f"\n\nNote: This route involves approximately {night_context.night_travel_hours:.1f} hours of night travel. "
            "While this significantly reduces temperature risk by avoiding the hottest part of the day, it introduces tradeoffs "
            "such as driver fatigue, reduced visibility, and limited fuel availability. The final departure decision rests with the "
            "operations manager based on their assessment of road conditions and driver readiness."
        )
    return exp
