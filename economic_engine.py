
import math


# =====================================================
# DEFAULT DEMO ASSUMPTIONS
# =====================================================

DEFAULT_ROUTE_METRICS = {
    "Wait": {
        "distance_km": 1650.0,
        "transit_time_hours": 45.0
    },
    "Reroute": {
        "distance_km": 1800.0,
        "transit_time_hours": 55.0
    },
    "Switch Supplier": {
        "distance_km": 2000.0,
        "transit_time_hours": 60.0
    }
}

DEFAULT_RISKS = {
    "Wait": 4.94,
    "Reroute": 1.99,
    "Switch Supplier": 2.50
}

DEFAULT_DELAY_HOURS = {
    "Wait": 48.0,
    "Reroute": 12.0,
    "Switch Supplier": 8.0
}


# =====================================================
# INPUT VALIDATION
# =====================================================

def validate_non_negative(name, value):

    if not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number.")

    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and non-negative.")


# =====================================================
# LANDED COST CALCULATION
# =====================================================

def calculate_landed_cost(
    crude_price_per_barrel,
    barrels,
    freight_cost,
    insurance_cost,
    other_charges,
    delay_cost=0
):

    values = {
        "Crude price": crude_price_per_barrel,
        "Shipment volume": barrels,
        "Freight cost": freight_cost,
        "Insurance cost": insurance_cost,
        "Other charges": other_charges,
        "Delay cost": delay_cost
    }

    for name, value in values.items():
        validate_non_negative(name, value)

    if barrels <= 0:
        raise ValueError("Shipment volume must be greater than zero.")

    crude_cost = crude_price_per_barrel * barrels

    total_cost = (
        crude_cost
        + freight_cost
        + insurance_cost
        + other_charges
        + delay_cost
    )

    return total_cost, total_cost / barrels


# =====================================================
# ECONOMIC DECISION ENGINE
# =====================================================

def compare_decisions(
    barrels,
    crude_price,
    scenario_risks=None,
    disruption_impact=500000,
    scenario_route_metrics=None,
    scenario_delay_hours=None,
    reroute_available=True,

    # Configurable economic assumptions
    freight_rate_per_barrel_km=0.001,
    insurance_rate_percent=0.15,
    risk_loading_factor=3.0,
    other_charge_per_barrel=0.50,
    daily_delay_cost=50000,
    supplier_price_premium_per_barrel=4.0
):

    # -------------------------------------------------
    # 1. Validate general inputs
    # -------------------------------------------------

    validate_non_negative("Shipment volume", barrels)
    validate_non_negative("Crude price", crude_price)
    validate_non_negative("Disruption impact", disruption_impact)

    if barrels <= 0:
        raise ValueError("Shipment volume must be greater than zero.")

    validate_non_negative(
        "Freight rate",
        freight_rate_per_barrel_km
    )

    validate_non_negative(
        "Insurance rate",
        insurance_rate_percent
    )

    validate_non_negative(
        "Risk loading factor",
        risk_loading_factor
    )

    validate_non_negative(
        "Other charge per barrel",
        other_charge_per_barrel
    )

    validate_non_negative(
        "Daily delay cost",
        daily_delay_cost
    )

    validate_non_negative(
        "Supplier price premium",
        supplier_price_premium_per_barrel
    )

    # -------------------------------------------------
    # 2. Load scenario risks
    # -------------------------------------------------

    risks = DEFAULT_RISKS.copy()

    if scenario_risks is not None:
        risks.update(scenario_risks)

    # -------------------------------------------------
    # 3. Load route metrics
    # -------------------------------------------------

    route_metrics = {
        name: data.copy()
        for name, data in DEFAULT_ROUTE_METRICS.items()
    }

    if scenario_route_metrics is not None:

        for name, metrics in scenario_route_metrics.items():

            if name not in route_metrics:
                raise ValueError(f"Unknown scenario: {name}")

            route_metrics[name].update(metrics)

    # -------------------------------------------------
    # 4. Load estimated delay hours
    # -------------------------------------------------

    delays = DEFAULT_DELAY_HOURS.copy()

    if scenario_delay_hours is not None:
        delays.update(scenario_delay_hours)

    # -------------------------------------------------
    # 5. Define decisions
    # -------------------------------------------------

    options = {
        "Wait": {
            "crude_price": crude_price
        },

        "Reroute": {
            "crude_price": crude_price
        },

        "Switch Supplier": {
            "crude_price": (
                crude_price + supplier_price_premium_per_barrel
            )
        }
    }

    if not reroute_available:
        options.pop("Reroute", None)

    # -------------------------------------------------
    # 6. Calculate each decision
    # -------------------------------------------------

    results = {}

    for name, data in options.items():

        risk = risks[name]

        validate_non_negative(f"{name} risk", risk)

        if risk > 100:
            raise ValueError("Risk cannot exceed 100%.")

        metrics = route_metrics[name]

        distance = metrics["distance_km"]
        transit_time = metrics["transit_time_hours"]

        validate_non_negative(
            f"{name} route distance",
            distance
        )

        validate_non_negative(
            f"{name} transit time",
            transit_time
        )

        delay_hours = delays[name]

        validate_non_negative(
            f"{name} delay hours",
            delay_hours
        )

        # ---------------------------------------------
        # A. Crude purchase cost
        # ---------------------------------------------

        scenario_crude_price = data["crude_price"]

        crude_purchase_cost = (
            scenario_crude_price * barrels
        )

        # ---------------------------------------------
        # B. Freight cost
        # ---------------------------------------------

        freight_cost = (
            distance
            * barrels
            * freight_rate_per_barrel_km
        )

        # ---------------------------------------------
        # C. Risk-adjusted insurance
        # ---------------------------------------------

        base_insurance = (
            crude_purchase_cost
            * insurance_rate_percent / 100
        )

        risk_loading = (
            1 + risk_loading_factor * risk / 100
        )

        insurance_cost = base_insurance * risk_loading

        # ---------------------------------------------
        # D. Other charges
        # ---------------------------------------------

        other_charges = (
            other_charge_per_barrel * barrels
        )

        # ---------------------------------------------
        # E. Delay cost
        # ---------------------------------------------

        delay_cost = (
            daily_delay_cost
            * delay_hours / 24
        )

        # ---------------------------------------------
        # F. Calculate landed cost
        # ---------------------------------------------

        total_cost, cost_per_barrel = calculate_landed_cost(
            crude_price_per_barrel=scenario_crude_price,
            barrels=barrels,
            freight_cost=freight_cost,
            insurance_cost=insurance_cost,
            other_charges=other_charges,
            delay_cost=delay_cost
        )

        # ---------------------------------------------
        # G. Expected disruption cost
        # ---------------------------------------------

        expected_risk_cost = (
            risk / 100 * disruption_impact
        )

        # ---------------------------------------------
        # H. Risk-adjusted total cost
        # ---------------------------------------------

        risk_adjusted_total = (
            total_cost + expected_risk_cost
        )

        risk_adjusted_per_barrel = (
            risk_adjusted_total / barrels
        )

        # ---------------------------------------------
        # I. Store results
        # ---------------------------------------------

        results[name] = {

            "crude_purchase_cost": crude_purchase_cost,

            "freight_cost": freight_cost,

            "insurance_cost": insurance_cost,

            "other_charges": other_charges,

            "delay_cost": delay_cost,

            "total_cost": total_cost,

            "cost_per_barrel": cost_per_barrel,

            "risk": risk,

            "expected_risk_cost": expected_risk_cost,

            "risk_adjusted_total": risk_adjusted_total,

            "risk_adjusted_per_barrel": risk_adjusted_per_barrel,

            "distance_km": distance,

            "transit_time_hours": transit_time,

            "delay_hours": delay_hours,

            "freight_rate_per_barrel_km": freight_rate_per_barrel_km,

            "insurance_rate_percent": insurance_rate_percent
        }

    return results


# =====================================================
# RECOMMENDATION
# =====================================================

def get_best_decision(results):

    if not results:
        raise ValueError("No decisions are available.")

    return min(
        results,
        key=lambda option: results[option]["risk_adjusted_total"]
    )


# =====================================================
# STANDALONE TEST
# =====================================================

if __name__ == "__main__":

    results = compare_decisions(
        barrels=100000,
        crude_price=75
    )

    print("\n========== CRUDECOMPASS ECONOMIC ENGINE ==========")

    for option, data in results.items():

        print(f"\n{option}")

        print(
            f"Crude Purchase: "
            f"${data['crude_purchase_cost']:,.2f}"
        )

        print(
            f"Freight: "
            f"${data['freight_cost']:,.2f}"
        )

        print(
            f"Insurance: "
            f"${data['insurance_cost']:,.2f}"
        )

        print(
            f"Other Charges: "
            f"${data['other_charges']:,.2f}"
        )

        print(
            f"Delay Cost: "
            f"${data['delay_cost']:,.2f}"
        )

        print(
            f"Landed Cost: "
            f"${data['total_cost']:,.2f}"
        )

        print(f"Route Risk: {data['risk']:.2f}%")

        print(
            f"Expected Disruption Cost: "
            f"${data['expected_risk_cost']:,.2f}"
        )

        print(
            f"Risk-Adjusted Total: "
            f"${data['risk_adjusted_total']:,.2f}"
        )

        print(
            f"Risk-Adjusted Per Barrel: "
            f"${data['risk_adjusted_per_barrel']:.2f}"
        )

    best_option = get_best_decision(results)

    print("\n========== RECOMMENDATION ==========")
    print("Best decision:", best_option)
