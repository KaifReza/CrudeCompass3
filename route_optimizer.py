"""Python bridge for the CrudeCompass C++ complete-route optimizer.

This module deliberately evaluates the existing complete-route catalogue.
It does NOT feed the 90 routes into the old toy-network Dijkstra graph.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd


class RouteOptimizerError(RuntimeError):
    pass


def _find_column(frame: pd.DataFrame, candidates: tuple[str, ...]) -> str:
    for name in candidates:
        if name in frame.columns:
            return name
    raise RouteOptimizerError(
        f"Required column not found. Expected one of: {', '.join(candidates)}"
    )


def _compile_optimizer(source_path: Path, executable_path: Path) -> None:
    compiler = shutil.which("g++")
    if not compiler:
        raise RouteOptimizerError(
            "g++ was not found. Install/use the MSYS2 MinGW-w64 compiler and ensure g++ is on PATH."
        )

    needs_compile = (
        not executable_path.exists()
        or executable_path.stat().st_mtime < source_path.stat().st_mtime
    )
    if not needs_compile:
        return

    command = [
        compiler, "-std=c++17", "-O2", str(source_path),
        "-o", str(executable_path),
    ]
    result = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8",
        errors="replace", check=False,
    )
    if result.returncode != 0:
        raise RouteOptimizerError(
            "C++ optimizer compilation failed:\n" +
            (result.stderr.strip() or result.stdout.strip())
        )


def optimize_route_candidates(
    route_catalogue_df: pd.DataFrame,
    risk_routes_df: pd.DataFrame,
    waypoints_df: pd.DataFrame,
    weather_df: pd.DataFrame,
    origin_port_id: int,
    destination_port_id: int,
    distance_weight: float = 0.5,
    weather_weight: float = 0.5,
    project_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Return ranked real route alternatives for one supplier/destination pair.

    `route_catalogue_df` must contain route_id, origin_port_id, dest_port_id,
    distance_km and route_type; route name is optional.
    The three risk dataframes are passed to the existing risk.py function.
    """

    if not 0 <= distance_weight <= 1 or not 0 <= weather_weight <= 1:
        raise ValueError("Weights must be between 0 and 1.")
    if abs((distance_weight + weather_weight) - 1.0) > 1e-8:
        raise ValueError("Distance and weather weights must add up to 1.0.")

    required = ("route_id", "origin_port_id", "dest_port_id", "distance_km", "route_type")
    missing = [column for column in required if column not in route_catalogue_df.columns]
    if missing:
        raise RouteOptimizerError(
            "Route catalogue is missing columns: " + ", ".join(missing)
        )

    candidates = route_catalogue_df[
        (pd.to_numeric(route_catalogue_df["origin_port_id"], errors="coerce") == int(origin_port_id))
        & (pd.to_numeric(route_catalogue_df["dest_port_id"], errors="coerce") == int(destination_port_id))
    ].copy()

    if candidates.empty:
        return {
            "ranking_mode": "no_candidates",
            "weights": {"distance": distance_weight, "weather": weather_weight},
            "routes": [],
        }

    try:
        from risk import calculate_route_weather_risk
    except Exception as exc:
        raise RouteOptimizerError(f"Could not import risk.py: {exc}") from exc

    rows: list[dict[str, Any]] = []
    for _, route in candidates.iterrows():
        route_id = int(route["route_id"])
        risk_result = calculate_route_weather_risk(
            route_id, risk_routes_df, waypoints_df, weather_df
        )

        coverage = float(risk_result.get("weather_coverage_pct") or 0.0)
        score_value = risk_result.get("weather_risk_score")
        if score_value is None or pd.isna(score_value) or coverage <= 0:
            weather_score = 0.0
            status = "UNKNOWN"
        else:
            weather_score = float(score_value)
            status = "MEASURED" if coverage >= 99.999 else "PARTIAL"

        name_column = "name" if "name" in candidates.columns else None
        name = str(route[name_column]) if name_column else f"Route {route_id}"
        route_type = str(route["route_type"])
        distance = float(route["distance_km"])

        # TSV fields are sanitized to prevent accidental column splitting.
        safe_name = name.replace("\t", " ").replace("\n", " ").replace("\r", " ")
        safe_type = route_type.replace("\t", " ").replace("\n", " ").replace("\r", " ")
        rows.append({
            "route_id": route_id,
            "name": name,
            "route_type": route_type,
            "distance_km": distance,
            "weather_score": weather_score,
            "weather_coverage_pct": coverage,
            "weather_status": status,
            "_tsv": (
                f"{route_id}\t{safe_name}\t{safe_type}\t{distance}\t"
                f"{weather_score}\t{coverage}\t{status}\n"
            ),
        })

    root = Path(project_dir) if project_dir else Path(__file__).resolve().parent
    source_path = root / "route_optimizer.cpp"
    executable_path = root / ("route_optimizer.exe" if __import__("os").name == "nt" else "route_optimizer")
    if not source_path.exists():
        raise RouteOptimizerError(f"Missing C++ source file: {source_path}")

    _compile_optimizer(source_path, executable_path)

    with tempfile.TemporaryDirectory(prefix="crudecompass_") as temp_dir:
        input_path = Path(temp_dir) / "route_candidates.tsv"
        input_path.write_text(
            "".join(row["_tsv"] for row in rows),
            encoding="utf-8",
        )
        command = [
            str(executable_path), str(input_path),
            str(distance_weight), str(weather_weight),
        ]
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8",
            errors="replace", check=False,
        )

    if result.returncode != 0:
        raise RouteOptimizerError(
            "C++ optimizer execution failed:\n" +
            (result.stderr.strip() or result.stdout.strip())
        )

    try:
        output = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RouteOptimizerError(
            f"C++ optimizer returned invalid JSON: {exc}\n{result.stdout[:1000]}"
        ) from exc

    return output
