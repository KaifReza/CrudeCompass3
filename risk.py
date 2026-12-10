
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd


# ==============================================================================
# 1. CONFIGURABLE WEATHER RISK THRESHOLDS & WEIGHTS
# ==============================================================================

WEIGHT_WAVE_HEIGHT = 0.35
WEIGHT_WAVE_STEEPNESS = 0.20
WEIGHT_CURRENT_FORCE = 0.25
WEIGHT_VISIBILITY = 0.20

WAVE_HEIGHT_SAFE_M = 1.5
WAVE_HEIGHT_SEVERE_M = 6.0

STEEPNESS_SAFE_RATIO = 0.02
STEEPNESS_SEVERE_RATIO = 0.08

CURRENT_SAFE_KMPH = 1.5
CURRENT_SEVERE_KMPH = 8.0

VISIBILITY_CLEAR_M = 10000.0
VISIBILITY_DANGER_M = 1000.0

MEAN_RISK_BLEND = 0.60
PEAK_RISK_BLEND = 0.40

EARTH_RADIUS_KM = 6371.0088

# Weather data validity window
FORECAST_DAYS = 8


# ==============================================================================
# 2. GEODESIC & VECTOR HELPERS
# ==============================================================================

def forward_bearing_deg(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float
) -> float:

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)

    y = math.sin(dlambda) * math.cos(phi2)

    x = (
        math.cos(phi1) * math.sin(phi2)
        - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    )

    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def smallest_angle_diff_deg(
    angle_a: float,
    angle_b: float
) -> float:

    return abs(
        ((angle_a - angle_b + 180.0) % 360.0) - 180.0
    )


def _clamp_score(value: float) -> float:

    return float(max(0.0, min(100.0, value)))


# ==============================================================================
# 3. INDIVIDUAL WEATHER HAZARD SUB-SCORES
# ==============================================================================

def score_wave_height(wave_height_m: float) -> float:

    if not math.isfinite(wave_height_m):
        return 0.0

    if wave_height_m <= WAVE_HEIGHT_SAFE_M:
        return 0.0

    ratio = (
        (wave_height_m - WAVE_HEIGHT_SAFE_M)
        / (WAVE_HEIGHT_SEVERE_M - WAVE_HEIGHT_SAFE_M)
    )

    return _clamp_score(ratio * 100.0)


def score_wave_steepness(
    wave_height_m: float,
    wave_period_s: float
) -> float:

    if (
        not math.isfinite(wave_height_m)
        or not math.isfinite(wave_period_s)
        or wave_height_m <= 0.0
        or wave_period_s <= 0.0
    ):
        return 0.0

    wavelength_m = (
        9.80665 * (wave_period_s ** 2)
    ) / (2.0 * math.pi)

    steepness = wave_height_m / max(wavelength_m, 1.0)

    if steepness <= STEEPNESS_SAFE_RATIO:
        return 0.0

    ratio = (
        (steepness - STEEPNESS_SAFE_RATIO)
        / (STEEPNESS_SEVERE_RATIO - STEEPNESS_SAFE_RATIO)
    )

    return _clamp_score(ratio * 100.0)


def score_ocean_current(
    current_speed_kmph: float,
    current_dir_deg: Optional[float] = None,
    ship_bearing_deg: Optional[float] = None
) -> float:

    if not math.isfinite(current_speed_kmph):
        return 0.0

    if current_speed_kmph <= CURRENT_SAFE_KMPH:
        base_score = 0.0

    else:
        ratio = (
            (current_speed_kmph - CURRENT_SAFE_KMPH)
            / (CURRENT_SEVERE_KMPH - CURRENT_SAFE_KMPH)
        )

        base_score = _clamp_score(ratio * 100.0)

    if (
        current_dir_deg is None
        or ship_bearing_deg is None
        or not math.isfinite(current_dir_deg)
    ):
        return base_score

    delta_theta = smallest_angle_diff_deg(
        ship_bearing_deg,
        current_dir_deg
    )

    direction_factor = (
        1.0 - 0.25 * math.cos(math.radians(delta_theta))
    )

    return _clamp_score(base_score * direction_factor)


def score_visibility(visibility_m: float) -> float:

    if not math.isfinite(visibility_m):
        return 0.0

    if visibility_m >= VISIBILITY_CLEAR_M:
        return 0.0

    if visibility_m <= VISIBILITY_DANGER_M:
        return 100.0

    ratio = (
        (VISIBILITY_CLEAR_M - visibility_m)
        / (VISIBILITY_CLEAR_M - VISIBILITY_DANGER_M)
    )

    return _clamp_score(ratio * 100.0)


def classify_risk_band(risk_score: float) -> str:

    if risk_score < 25.0:
        return "LOW"

    if risk_score < 50.0:
        return "MODERATE"

    if risk_score < 75.0:
        return "HIGH"

    return "CRITICAL"


# ==============================================================================
# 4. WAYPOINT ORDERING
# ==============================================================================

def _prepare_ordered_waypoints(
    waypoints_df: pd.DataFrame,
    route_id: int
) -> pd.DataFrame:

    sub = waypoints_df[
        waypoints_df["route_id"] == route_id
    ].copy()

    if sub.empty:
        return sub

    # seq=1 is the Indian destination port.
    # Descending order gives ship travel direction.

    return sub.sort_values(
        "seq",
        ascending=False
    ).reset_index(drop=True)


# ==============================================================================
# 5. WEATHER RESULTS CONVERSION
# ==============================================================================

def weather_results_to_df(
    weather_results: List[Tuple[int, List[Dict[str, Any]]]]
) -> pd.DataFrame:

    rows = []

    for point_id, records in weather_results:

        for rec in records:

            rows.append({
                "point_id": point_id,
                "timestamp": rec.get("timestamp"),

                "wave_height_m": (
                    rec.get("wave_height_m")
                    if rec.get("wave_height_m") is not None
                    else rec.get("wave_height")
                ),

                "wave_period_s": (
                    rec.get("wave_period_s")
                    if rec.get("wave_period_s") is not None
                    else rec.get("wave_period")
                ),

                "ocean_current_speed_kmph": (
                    rec.get("ocean_current_speed_kmph")
                    if rec.get("ocean_current_speed_kmph") is not None
                    else rec.get("ocean_current_speed")
                ),

                "ocean_current_direction_deg": (
                    rec.get("ocean_current_direction_deg")
                    if rec.get("ocean_current_direction_deg") is not None
                    else rec.get("ocean_current_direction")
                ),

                "visibility_m": (
                    rec.get("visibility_m")
                    if rec.get("visibility_m") is not None
                    else rec.get("visibility")
                )
            })

    columns = [
        "point_id",
        "timestamp",
        "wave_height_m",
        "wave_period_s",
        "ocean_current_speed_kmph",
        "ocean_current_direction_deg",
        "visibility_m"
    ]

    return pd.DataFrame(rows, columns=columns)


# ==============================================================================
# 6. UNKNOWN RISK RESULT
# ==============================================================================

def _unknown_risk_result(
    route_id: int,
    route_row: pd.Series,
    coverage_pct: float = 0.0,
    evaluated: int = 0
) -> Dict[str, Any]:

    return {
        "route_id": int(route_id),
        "route_name": str(route_row["name"]),
        "route_type": str(route_row.get("route_type", "")),

        "waypoints_evaluated": int(evaluated),
        "weather_coverage_pct": round(coverage_pct, 1),

        "wave_height_risk": None,
        "wave_steepness_risk": None,
        "current_risk": None,
        "visibility_risk": None,

        "max_wave_height_m": None,
        "min_visibility_m": None,
        "max_current_speed_kmph": None,

        "weather_risk_score": None,
        "risk_level": "UNKNOWN"
    }


# ==============================================================================
# 7. MAIN ROUTE WEATHER RISK ENGINE
# ==============================================================================

def calculate_route_weather_risk(
    route_id: int,
    routes_df: pd.DataFrame,
    waypoints_df: pd.DataFrame,
    weather_df: Optional[pd.DataFrame] = None
) -> Dict[str, Any]:

    route_match = routes_df[
        routes_df["route_id"] == route_id
    ]

    if route_match.empty:
        raise ValueError(
            f"route_id={route_id} not found in routes_df"
        )

    route_row = route_match.iloc[0]

    ordered_wp = _prepare_ordered_waypoints(
        waypoints_df,
        route_id
    )

    if ordered_wp.empty:
        return _unknown_risk_result(route_id, route_row)

    if weather_df is None or weather_df.empty:
        return _unknown_risk_result(route_id, route_row)

    # --------------------------------------------------------------------------
    # A. Calculate ship heading for every waypoint
    # --------------------------------------------------------------------------

    bearings_by_point = {}

    for i in range(len(ordered_wp) - 1):

        p1 = ordered_wp.iloc[i]
        p2 = ordered_wp.iloc[i + 1]

        bearings_by_point[int(p1["point_id"])] = (
            forward_bearing_deg(
                float(p1["lat"]),
                float(p1["lon"]),
                float(p2["lat"]),
                float(p2["lon"])
            )
        )

    if len(ordered_wp) >= 2:

        last_pid = int(ordered_wp.iloc[-1]["point_id"])
        prev_pid = int(ordered_wp.iloc[-2]["point_id"])

        bearings_by_point[last_pid] = bearings_by_point[prev_pid]

    # --------------------------------------------------------------------------
    # B. Select weather records belonging to this route
    # --------------------------------------------------------------------------

    wp_ids = ordered_wp["point_id"].astype(int).tolist()

    w_sub = weather_df[
        weather_df["point_id"].isin(wp_ids)
    ].copy()

    if w_sub.empty:
        return _unknown_risk_result(route_id, route_row)

    # --------------------------------------------------------------------------
    # C. Remove expired and excessively distant forecast observations
    # --------------------------------------------------------------------------

    required_columns = [
        "timestamp",
        "wave_height_m",
        "wave_period_s",
        "ocean_current_speed_kmph",
        "ocean_current_direction_deg",
        "visibility_m"
    ]

    missing_columns = [
        col for col in required_columns
        if col not in w_sub.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Weather data is missing columns: {missing_columns}"
        )

    now = pd.Timestamp.now(tz="UTC")

    forecast_limit = now + pd.Timedelta(days=FORECAST_DAYS)

    w_sub["timestamp"] = pd.to_datetime(
        w_sub["timestamp"],
        errors="coerce",
        utc=True
    )

    w_sub = w_sub.dropna(
        subset=["timestamp"]
    )

    w_sub = w_sub[
        (w_sub["timestamp"] >= now)
        & (w_sub["timestamp"] <= forecast_limit)
    ].copy()

    # --------------------------------------------------------------------------
    # D. Remove incomplete or invalid observations
    # --------------------------------------------------------------------------

    numeric_columns = [
        "wave_height_m",
        "wave_period_s",
        "ocean_current_speed_kmph",
        "ocean_current_direction_deg",
        "visibility_m"
    ]

    for col in numeric_columns:

        w_sub[col] = pd.to_numeric(
            w_sub[col],
            errors="coerce"
        )

        w_sub[col] = w_sub[col].replace(
            [np.inf, -np.inf],
            np.nan
        )

    # All five measurements are required for a complete observation.
    w_sub = w_sub.dropna(
        subset=numeric_columns
    ).copy()

    # Reject physically invalid negative values.
    w_sub = w_sub[
        (w_sub["wave_height_m"] >= 0)
        & (w_sub["wave_period_s"] > 0)
        & (w_sub["ocean_current_speed_kmph"] >= 0)
        & (w_sub["visibility_m"] >= 0)
    ].copy()

    if w_sub.empty:
        return _unknown_risk_result(route_id, route_row)

    # --------------------------------------------------------------------------
    # E. Calculate risk for every weather observation
    # --------------------------------------------------------------------------

    w_sub["wave_steepness_risk"] = w_sub.apply(
        lambda row: score_wave_steepness(
            float(row["wave_height_m"]),
            float(row["wave_period_s"])
        ),
        axis=1
    )

    w_sub["current_risk"] = w_sub.apply(
        lambda row: score_ocean_current(
            float(row["ocean_current_speed_kmph"]),
            float(row["ocean_current_direction_deg"]),
            bearings_by_point.get(
                int(row["point_id"])
            )
        ),
        axis=1
    )

    # --------------------------------------------------------------------------
    # F. Aggregate worst-case conditions per waypoint
    # --------------------------------------------------------------------------

    wp_agg = w_sub.groupby(
        "point_id",
        as_index=False
    ).agg(
        wave_height_m=("wave_height_m", "max"),

        wave_steepness_risk=(
            "wave_steepness_risk",
            "max"
        ),

        current_risk=("current_risk", "max"),

        ocean_current_speed_kmph=(
            "ocean_current_speed_kmph",
            "max"
        ),

        visibility_m=("visibility_m", "min")
    )

    if wp_agg.empty:
        return _unknown_risk_result(route_id, route_row)

    # --------------------------------------------------------------------------
    # G. Calculate individual and composite waypoint risks
    # --------------------------------------------------------------------------

    wave_scores = []
    steep_scores = []
    curr_scores = []
    vis_scores = []
    composite_scores = []

    for _, row in wp_agg.iterrows():

        wh = float(row["wave_height_m"])

        s_steep = float(row["wave_steepness_risk"])
        s_curr = float(row["current_risk"])

        vis = float(row["visibility_m"])

        s_wave = score_wave_height(wh)
        s_vis = score_visibility(vis)

        composite = (
            WEIGHT_WAVE_HEIGHT * s_wave
            + WEIGHT_WAVE_STEEPNESS * s_steep
            + WEIGHT_CURRENT_FORCE * s_curr
            + WEIGHT_VISIBILITY * s_vis
        )

        wave_scores.append(s_wave)
        steep_scores.append(s_steep)
        curr_scores.append(s_curr)
        vis_scores.append(s_vis)

        composite_scores.append(composite)

    # --------------------------------------------------------------------------
    # H. Calculate final route risk
    # --------------------------------------------------------------------------

    mean_risk = float(
        np.mean(composite_scores)
    )

    peak_risk = float(
        np.percentile(composite_scores, 90)
    )

    final_risk = _clamp_score(
        MEAN_RISK_BLEND * mean_risk
        + PEAK_RISK_BLEND * peak_risk
    )

    coverage_pct = (
        len(wp_agg) / max(len(ordered_wp), 1)
    ) * 100.0

    return {
        "route_id": int(route_id),
        "route_name": str(route_row["name"]),
        "route_type": str(route_row.get("route_type", "")),

        "waypoints_evaluated": int(len(wp_agg)),
        "weather_coverage_pct": round(coverage_pct, 1),

        "wave_height_risk": round(
            float(np.mean(wave_scores)), 2
        ),

        "wave_steepness_risk": round(
            float(np.mean(steep_scores)), 2
        ),

        "current_risk": round(
            float(np.mean(curr_scores)), 2
        ),

        "visibility_risk": round(
            float(np.mean(vis_scores)), 2
        ),

        "max_wave_height_m": round(
            float(wp_agg["wave_height_m"].max()), 2
        ),

        "min_visibility_m": round(
            float(wp_agg["visibility_m"].min()), 1
        ),

        "max_current_speed_kmph": round(
            float(wp_agg["ocean_current_speed_kmph"].max()), 2
        ),

        "weather_risk_score": round(final_risk, 2),

        "risk_level": classify_risk_band(final_risk)
    }


# ==============================================================================
# 8. COMPARE WEATHER RISKS BETWEEN ROUTES
# ==============================================================================

def compare_route_weather_risks(
    route_ids: List[int],
    routes_df: pd.DataFrame,
    waypoints_df: pd.DataFrame,
    weather_df: Optional[pd.DataFrame] = None
) -> Dict[str, Any]:

    results = [
        calculate_route_weather_risk(
            rid,
            routes_df,
            waypoints_df,
            weather_df
        )
        for rid in route_ids
    ]

    # Unknown routes must never be ranked as the safest.
    known_results = [
        result
        for result in results
        if result["weather_risk_score"] is not None
    ]

    known_results.sort(
        key=lambda x: x["weather_risk_score"]
    )

    safest = (
        known_results[0]
        if known_results
        else None
    )

    return {
        "safest_route": (
            safest["route_name"]
            if safest else None
        ),

        "safest_route_id": (
            safest["route_id"]
            if safest else None
        ),

        "lowest_weather_risk_score": (
            safest["weather_risk_score"]
            if safest else None
        ),

        "routes": results
    }


# ==============================================================================
# 9. CSV LOADER HELPER
# ==============================================================================

def load_weather_risk_data(
    routes_path: Union[str, Path],
    waypoints_path: Union[str, Path],
    weather_path: Optional[Union[str, Path]] = None
) -> Tuple[pd.DataFrame, pd.DataFrame, Optional[pd.DataFrame]]:

    routes_df = pd.read_csv(routes_path)

    waypoints_df = pd.read_csv(waypoints_path)

    weather_df = (
        pd.read_csv(weather_path)
        if weather_path
        else None
    )

    return routes_df, waypoints_df, weather_df
