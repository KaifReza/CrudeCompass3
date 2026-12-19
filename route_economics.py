"""Economic calculations for arbitrary real CrudeCompass route candidates.

Weather-risk scores are intentionally NOT interpreted as disruption probabilities.
This module uses explicit economic assumptions and the actual route distance.
"""

from __future__ import annotations

from typing import Any


def evaluate_route_economics(
    route: dict[str, Any],
    barrels: float,
    crude_price_per_barrel: float,
    freight_rate_per_barrel_km: float = 0.001,
    insurance_rate_percent: float = 0.15,
    other_charge_per_barrel: float = 0.50,
    delay_hours: float = 0.0,
    daily_delay_cost: float = 50000.0,
) -> dict[str, float]:
    """Calculate estimated landed cost for one route.

    Transit time is not fabricated or inferred. Delay is a user-provided
    assumption. Risk-adjusted expected disruption cost is omitted because
    the weather score is not a calibrated disruption probability.
    """
    from economic_engine import (
        calculate_landed_cost,
        validate_non_negative,
    )

    barrels = validate_non_negative("Shipment volume", barrels)
    crude_price_per_barrel = validate_non_negative(
        "Crude price per barrel", crude_price_per_barrel
    )
    distance = validate_non_negative(
        "Route distance", route["distance_km"]
    )
    freight_rate = validate_non_negative(
        "Freight rate", freight_rate_per_barrel_km
    )
    insurance_rate = validate_non_negative(
        "Insurance rate", insurance_rate_percent
    )
    other_rate = validate_non_negative(
        "Other charge per barrel", other_charge_per_barrel
    )
    delay_hours = validate_non_negative("Delay hours", delay_hours)
    daily_delay_cost = validate_non_negative(
        "Daily delay cost", daily_delay_cost
    )
    if barrels <= 0:
        raise ValueError("Shipment volume must be greater than zero.")

    crude_cost = crude_price_per_barrel * barrels
    freight_cost = distance * barrels * freight_rate
    insurance_cost = crude_cost * insurance_rate / 100
    other_charges = other_rate * barrels
    delay_cost = daily_delay_cost * delay_hours / 24

    total, per_barrel = calculate_landed_cost(
        crude_price_per_barrel=crude_price_per_barrel,
        barrels=barrels,
        freight_cost=freight_cost,
        insurance_cost=insurance_cost,
        other_charges=other_charges,
        delay_cost=delay_cost,
    )

    return {
        "crude_purchase_cost": crude_cost,
        "freight_cost": freight_cost,
        "insurance_cost": insurance_cost,
        "other_charges": other_charges,
        "delay_cost": delay_cost,
        "landed_total": total,
        "landed_per_barrel": per_barrel,
        "distance_km": distance,
        "weather_risk_score": (
            float(route["weather_score"])
            if route.get("weather_score") is not None else float("nan")
        ),
        "weather_coverage_pct": float(route.get("weather_coverage_pct", 0.0)),
    }
