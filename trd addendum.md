# ASTRO TRD — Addendum A: Departure Time Optimization & Night Travel Strategy

**Document:** ASTRO-2026 — Technical Requirements Document  
**Addendum Ref:** A  
**Status:** DRAFT  
**Applies to:** Sections 4, 5, 6.2, 6.4, 6.6 of the main TRD

---

## A.1 What This Addendum Addresses

The main TRD treats departure time as a parameter that produces multiple *scenarios to score*. It does not frame **departure time selection as a first-class optimization output** in its own right. Specifically, the TRD fails to:

1. Establish that the *recommended departure time* is a primary output — not a subordinate field nested inside the route object.
2. Treat night travel as a deliberate, evaluated strategy rather than an accidental byproduct of the 6-hour window sweep.
3. Define how the departure window is constructed relative to the user's *requested* time (currently it only looks forward).
4. Specify what the Gemini explanation must say about *why a particular departure time was chosen*.
5. Acknowledge and surface the night travel tradeoffs (temperature benefit vs. road safety/driver fatigue) so the operations manager can make an informed call.

---

## A.2 Departure Time as a Primary Output

### Correction to Section 4.4 (Response Model)

The field `result.recommended_route.departure_time` should be promoted to the **top level of the result object**, alongside the route. The conceptual output of the system is a **(route, departure_time) pair** — neither is subordinate to the other.

**Updated result structure:**

```json
{
  "job_id": "a3f9c1b2",
  "status": "completed",
  "result": {
    "recommended_departure_time": 1780512000,
    "recommended_departure_local": "2026-06-02T02:00:00+01:00",
    "recommended_route": { ... },
    "departure_recommendation": {
      "vs_requested_delta_hours": -4.0,
      "rationale_summary": "Departing 4 hours earlier than requested avoids peak afternoon heat on the Sagamu–Ore corridor.",
      "night_travel_involved": true,
      "night_travel_hours": 3.2
    },
    "explanation": "..."
  }
}
```

**New fields defined:**

| Field | Type | Description |
|---|---|---|
| `recommended_departure_time` | int | Unix timestamp of the chosen optimal departure. Top-level field. |
| `recommended_departure_local` | string | ISO 8601 local time (WAT, UTC+1) for human readability. |
| `departure_recommendation.vs_requested_delta_hours` | float | How many hours earlier (negative) or later (positive) the recommendation is vs. the user's requested time. |
| `departure_recommendation.rationale_summary` | string | One-sentence machine-generated summary of *why* this time was chosen. |
| `departure_recommendation.night_travel_involved` | bool | True if any portion of the recommended trip falls between 21:00 and 05:00 WAT. |
| `departure_recommendation.night_travel_hours` | float | Total hours of the trip that fall within the night window. |

---

## A.3 Departure Window Construction

### Correction to Section 6.2 (TimelineService)

The current TRD generates departure candidates only *forward* from the requested time:

```
[T, T+6h, T+12h, T+18h]
```

This is wrong. A user requesting departure at 14:00 tomorrow should also be shown that departing at 22:00 *tonight* (T−16h) is meaningfully safer — and that window is currently invisible to the system.

### Corrected Window Logic

TimelineService must build a **bidirectional window** centred on the requested departure time, spanning a full 24-hour evaluation period:

```
window_start = departure_time - 12h
window_end   = departure_time + 12h
candidates   = range(window_start, window_end, step=ASTRO_DEPARTURE_INTERVAL_H)
```

With the default 6-hour interval, this yields 5 candidates:

```
[T−12h, T−6h, T, T+6h, T+12h]
```

This guarantees that at least one night-time departure is evaluated regardless of what time the user submits. For a 14:00 requested departure, the candidates span 02:00 → 02:00 the next day, naturally covering the 02:00, 08:00, 14:00, 20:00, and 02:00 slots.

### Configuration Update (Section 9)

Add the following environment variable to `core/config.py`:

| Variable | Type | Default | Description |
|---|---|---|---|
| `ASTRO_DEPARTURE_WINDOW_HOURS_BACK` | int | 12 | Hours before requested departure to start window |
| `ASTRO_DEPARTURE_WINDOW_HOURS_FWD`  | int | 12 | Hours after requested departure to end window |

The previous `ASTRO_DEPARTURE_INTERVAL_H` remains unchanged (default: 6).

---

## A.4 Night Travel as a Deliberate Strategy

### Rationale

Agricultural cargo in West Africa faces its highest temperature risk during **12:00–18:00 WAT** on inland routes (Niger-Benue confluence region, Sagamu–Ore lowlands). Night travel — roughly **21:00–05:00 WAT** — consistently keeps ambient temperature 8–15°C below the peak daytime reading on the same route. This is not a corner case; it is often the *dominant* safe-transit strategy.

The system must actively reason about this, not accidentally stumble onto it.

### Definition of "Night Travel" in the System

```python
NIGHT_WINDOW_START_HOUR = 21   # 9 PM WAT
NIGHT_WINDOW_END_HOUR   = 5    # 5 AM WAT
```

A checkpoint is classified as a **night checkpoint** if its `estimated_arrival` (converted to WAT) falls within this window.

### Night Travel Metric (Addition to RiskScorer — Section 6.4)

Add the following computed field to each Scenario after scoring:

```python
scenario.night_travel_hours = sum(
    1.0 for cp in scenario.checkpoints
    if is_night_checkpoint(cp.estimated_arrival)
) * (scenario.estimated_travel_hours / len(scenario.checkpoints))
```

This is surfaced in the response (see A.2) so the operations manager can see exactly how much of the journey falls in the night window.

---

## A.5 Night Travel Tradeoff Handling

Night travel is not unconditionally better. The system must acknowledge real operational constraints and surface them without making the decision on behalf of the user.

### Tradeoffs the Explanation Must Address

| Factor | Night Travel Advantage | Night Travel Risk |
|---|---|---|
| Temperature | 8–15°C cooler on inland routes | — |
| Road safety | Less traffic, cooler road surface | Reduced visibility, harder to spot road hazards |
| Driver fatigue | — | Night driving increases fatigue risk on long journeys |
| Security | — | Certain road segments have elevated security risk after dark (route-dependent) |
| Fuel stops | — | Fewer open fuel stations in rural areas 00:00–04:00 |

### ExplanationService Prompt Update (Section 6.6)

When `night_travel_involved = true`, the Gemini prompt must include an additional instruction block:

```
This recommendation involves night-time driving between {night_start_time} and {night_end_time} WAT 
({night_travel_hours:.1f} hours). You MUST include a paragraph that:
1. Explains why the night departure lowers cargo temperature risk (with specific temperatures).
2. Acknowledges the operational tradeoffs: driver fatigue, visibility, fuel availability.
3. Ends with a clear statement that the final departure decision rests with the operations manager
   based on their assessment of road conditions and driver readiness.
Do NOT recommend against night travel — present it as the data-supported option with known caveats.
```

This ensures the explanation is honest without being paternalistic — the system gives the best *data-driven* answer and flags what it cannot know (driver state, local security conditions).

---

## A.6 Scenario Ranking Update

### Correction to Section 6.4 (RiskScorer)

The current tie-breaking rule is: equal risk_score → prefer shorter travel time → prefer earlier departure.

With departure optimization now explicit, the tie-breaking rule should be updated to:

1. **Lower risk_score** (primary — unchanged)
2. **More night_travel_hours** — if two scenarios have risk scores within 0.05 of each other, prefer the one with more night coverage (cooler overall even if scores are similar)
3. **Shorter estimated_travel_hours** — faster delivery when risk and night coverage are equal
4. **Closer to requested departure_time** — minimise schedule disruption as a last resort

---

## A.7 Updated Worker Flow (Section 7.3)

The optimize_worker must be updated to:

1. Build the bidirectional departure window (Section A.3) instead of the forward-only window.
2. After selecting the winner, compute and attach `departure_recommendation` fields (Section A.2).
3. Detect `night_travel_involved` and conditionally enrich the Gemini prompt (Section A.5).
4. Promote `recommended_departure_time` to the top level of the result dict.

```python
# After scoring
winner = ranked[0]

# Compute departure recommendation metadata
delta_h = (winner.departure_time - payload.departure_time) / 3600
night_hours = compute_night_travel_hours(winner.checkpoints)

departure_rec = DepartureRecommendation(
    vs_requested_delta_hours=round(delta_h, 1),
    rationale_summary=build_departure_rationale(winner, payload.critical_temp),
    night_travel_involved=night_hours > 0,
    night_travel_hours=round(night_hours, 1),
)

# Gemini explanation — pass night flag
explanation = await explanation_svc.explain(
    winner, ranked[1:], payload, night_context=departure_rec
)
```

---

## A.8 Example: How the Output Changes

**Request:** Lagos → Abuja, critical_temp = 30°C, requested departure = 2026-06-01T14:00 WAT

**Before this addendum** — system might return:

```json
{
  "recommended_route": {
    "departure_time": 1780470000,
    "estimated_travel_hours": 7.4,
    "max_temp_exposure": 36.2,
    "risk_level": "high"
  }
}
```
*(The 14:00 departure is evaluated but no night option is surfaced — cargo gets hot.)*

**After this addendum** — system returns:

```json
{
  "recommended_departure_time": 1780425600,
  "recommended_departure_local": "2026-06-01T02:00:00+01:00",
  "departure_recommendation": {
    "vs_requested_delta_hours": -12.0,
    "rationale_summary": "A 02:00 WAT departure keeps the entire route below 28°C by reaching the Ore–Benin corridor before 07:00.",
    "night_travel_involved": true,
    "night_travel_hours": 3.2
  },
  "recommended_route": {
    "departure_time": 1780425600,
    "estimated_travel_hours": 7.4,
    "max_temp_exposure": 27.8,
    "risk_level": "low"
  }
}
```

The system now makes the correct recommendation — the same road, 12 hours earlier, entirely different risk profile.

---

## A.9 Summary of Changes to Main TRD

| Section | Change |
|---|---|
| §4.4 Response Model | Add `recommended_departure_time`, `recommended_departure_local`, `departure_recommendation` as top-level result fields |
| §6.2 TimelineService | Replace forward-only window with bidirectional ±12h window around requested time |
| §6.4 RiskScorer | Add `night_travel_hours` metric; update tie-breaking rule |
| §6.6 ExplanationService | Add conditional night travel prompt block; mandate tradeoff paragraph |
| §7.3 Worker Flow | Compute and attach `departure_recommendation`; pass night context to ExplanationService |
| §9 Configuration | Add `ASTRO_DEPARTURE_WINDOW_HOURS_BACK` and `ASTRO_DEPARTURE_WINDOW_HOURS_FWD` env vars |