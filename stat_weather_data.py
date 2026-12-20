
import argparse
import sqlite3
import requests
import time

from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor


# ==============================================================================
# 1. CONFIGURATION
# ==============================================================================

API_FORECAST_DAYS = 8

DEFAULT_ROUTE_ID = 91
DEFAULT_BATCH_SIZE = 50

MAX_SPEED_KMPH = 28
MIN_SPEED_KMPH = 10

MARINE_API_URL = "https://marine-api.open-meteo.com/v1/marine"
FORECAST_API_URL = "https://api.open-meteo.com/v1/forecast"


# ==============================================================================
# 2. DATABASE HELPERS
# ==============================================================================

def get_route_ids(db_path="sample.db"):
    """Return all route IDs available in the SQLite database."""

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT route_id
            FROM waypoints
            ORDER BY route_id
            """
        ).fetchall()

    return [int(row[0]) for row in rows]


def get_waypoints_data(
    db_path,
    route_id,
    max_speed=MAX_SPEED_KMPH,
    min_speed=MIN_SPEED_KMPH
):
    """Fetch route waypoints and calculate estimated arrival windows."""

    if (
        max_speed <= 0
        or min_speed <= 0
        or max_speed < min_speed
    ):
        raise ValueError("Invalid speed values.")

    with sqlite3.connect(db_path) as conn:

        rows = conn.execute(
            """
            SELECT point_id, lat, lon, cum_km
            FROM waypoints
            WHERE route_id = ?
            ORDER BY seq ASC
            """,
            (route_id,)
        ).fetchall()

    if not rows:
        raise ValueError(
            f"No waypoints found for route {route_id}."
        )

    return [
        (
            int(point_id),
            float(lat),
            float(lon),
            float(cum_km) / max_speed,
            float(cum_km) / min_speed
        )
        for point_id, lat, lon, cum_km in rows
    ]


# ==============================================================================
# 3. DATETIME HELPERS
# ==============================================================================

def normalize_datetime(value):
    """Convert a datetime into timezone-aware UTC."""

    if value is None:
        return datetime.now(timezone.utc)

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def parse_api_datetime(value):
    """Parse an Open-Meteo timestamp safely."""

    parsed = datetime.fromisoformat(value)

    return normalize_datetime(parsed)


# ==============================================================================
# 4. OPEN-METEO API HELPERS
# ==============================================================================


def request_weather_data(session, url, params):
    """Send an API request with controlled retry handling."""

    api_name = "Marine API" if "marine-api" in url else "Forecast API"
    start_time = time.perf_counter()

    max_retries = 2

    try:
        for attempt in range(max_retries + 1):

            response = session.get(
                url,
                params=params,
                timeout=(10, 60)
            )

            if response.status_code == 429:

                if attempt == max_retries:
                    response.raise_for_status()

                retry_after = response.headers.get("Retry-After")

                try:
                    wait_time = (
                        float(retry_after)
                        if retry_after
                        else 30 * (2 ** attempt)
                    )
                except (ValueError, TypeError):
                    wait_time = 30 * (2 ** attempt)

                wait_time = min(max(wait_time, 1), 120)

                print(
                    f"    {api_name}: Rate limited (429). "
                    f"Retrying in {wait_time:.0f} seconds "
                    f"(attempt {attempt + 1}/{max_retries})..."
                )

                time.sleep(wait_time)
                continue

            response.raise_for_status()

            data = response.json()

            if isinstance(data, dict) and data.get("error"):
                raise RuntimeError(
                    f"Open-Meteo API error: {data.get('reason', data)}"
                )

            return data

        raise RuntimeError(f"{api_name}: All retries exhausted.")

    finally:
        elapsed = time.perf_counter() - start_time
        print(f"    {api_name} response time: {elapsed:.2f} seconds")


def normalize_api_response(data):
    """Normalize single-location and multiple-location responses."""

    if isinstance(data, dict):
        return [data]

    if isinstance(data, list):
        return data

    raise RuntimeError(
        "Unexpected response format from Open-Meteo."
    )


# ==============================================================================
# 5. FETCH WEATHER FOR ONE ROUTE
# ==============================================================================

def fetch_weather(
    route_id,
    db_path="sample.db",
    max_speed=MAX_SPEED_KMPH,
    min_speed=MIN_SPEED_KMPH,
    current_time=None,
    batch_size=DEFAULT_BATCH_SIZE,
    on_batch=None
):
    """
    Fetch marine weather and visibility for route waypoints.

    Weather is collected only for the estimated arrival window
    of each waypoint, within the available forecast horizon.
    """

    if batch_size <= 0:
        raise ValueError("batch_size must be greater than zero.")

    current_time = normalize_datetime(current_time)

    max_forecast_dt = (
        current_time + timedelta(days=API_FORECAST_DAYS)
    )

    waypoints = get_waypoints_data(
        db_path,
        route_id,
        max_speed,
        min_speed
    )

    valid_waypoints = []
    weather_results = []

    # --------------------------------------------------------------------------
    # A. Calculate arrival windows
    # --------------------------------------------------------------------------

    for point_id, lat, lon, start_offset, end_offset in waypoints:

        start_dt = current_time + timedelta(hours=start_offset)

        end_dt = min(
            current_time + timedelta(hours=end_offset),
            max_forecast_dt
        )

        if start_dt <= max_forecast_dt and end_dt >= current_time:

            valid_waypoints.append(
                (point_id, lat, lon, start_dt, end_dt)
            )

        else:
            weather_results.append((point_id, []))

    if not valid_waypoints:
        print(
            f"Route {route_id}: No waypoints fall inside "
            f"the {API_FORECAST_DAYS}-day forecast window."
        )

        return weather_results

    print(
        f"Route {route_id}: "
        f"{len(valid_waypoints)} waypoints eligible for weather data."
    )

    # --------------------------------------------------------------------------
    # B. Request weather in batches
    # --------------------------------------------------------------------------

    with requests.Session() as session:

        for batch_number, start_index in enumerate(
            range(0, len(valid_waypoints), batch_size),
            start=1
        ):

            chunk = valid_waypoints[
                start_index:start_index + batch_size
            ]

            print(
                f"Route {route_id}: Fetching batch "
                f"{batch_number}..."
            )

            batch_start_date = min(
                wp[3] for wp in chunk
            ).strftime("%Y-%m-%d")

            batch_end_date = max(
                wp[4] for wp in chunk
            ).strftime("%Y-%m-%d")

            latitudes = ",".join(
                f"{wp[1]:.4f}" for wp in chunk
            )

            longitudes = ",".join(
                f"{wp[2]:.4f}" for wp in chunk
            )

            shared_params = {
                "latitude": latitudes,
                "longitude": longitudes,
                "start_date": batch_start_date,
                "end_date": batch_end_date,
                "timezone": "UTC"
            }

            marine_params = {
                **shared_params,
                "hourly": [
                    "wave_height",
                    "wave_period",
                    "ocean_current_velocity",
                    "ocean_current_direction"
                ],
                "cell_selection": "sea"
            }

            forecast_params = {
                **shared_params,
                "hourly": ["visibility"],
                "cell_selection": "sea"
            }

            # Fetch marine and visibility data concurrently.
            with ThreadPoolExecutor(max_workers=2) as pool:

                marine_future = pool.submit(
                    request_weather_data,
                    session,
                    MARINE_API_URL,
                    marine_params
                )

                forecast_future = pool.submit(
                    request_weather_data,
                    session,
                    FORECAST_API_URL,
                    forecast_params
                )

                marine_data = marine_future.result()
                forecast_data = forecast_future.result()

            marine_data = normalize_api_response(marine_data)
            forecast_data = normalize_api_response(forecast_data)

            if (
                len(marine_data) != len(chunk)
                or len(forecast_data) != len(chunk)
            ):
                raise RuntimeError(
                    "Open-Meteo returned an unexpected number "
                    "of coordinate results."
                )

            # ------------------------------------------------------------------
            # C. Process weather for each waypoint
            # ------------------------------------------------------------------

            batch_results = []

            for idx, (
                point_id,
                _,
                _,
                start_dt,
                end_dt
            ) in enumerate(chunk):

                marine_hourly = marine_data[idx].get(
                    "hourly", {}
                )

                forecast_hourly = forecast_data[idx].get(
                    "hourly", {}
                )

                visibility_map = dict(
                    zip(
                        forecast_hourly.get("time", []),
                        forecast_hourly.get("visibility", [])
                    )
                )

                window_start = start_dt.replace(
                    minute=0,
                    second=0,
                    microsecond=0
                )

                window_end = end_dt.replace(
                    minute=0,
                    second=0,
                    microsecond=0
                )

                if (
                    end_dt.minute > 0
                    or end_dt.second > 0
                    or end_dt.microsecond > 0
                ):
                    window_end += timedelta(hours=1)

                times = marine_hourly.get("time", [])

                wave_heights = marine_hourly.get(
                    "wave_height", []
                )

                wave_periods = marine_hourly.get(
                    "wave_period", []
                )

                current_speeds = marine_hourly.get(
                    "ocean_current_velocity", []
                )

                current_directions = marine_hourly.get(
                    "ocean_current_direction", []
                )

                records = []

                for t_idx, time_str in enumerate(times):

                    forecast_dt = parse_api_datetime(time_str)

                    if not (
                        window_start <= forecast_dt <= window_end
                    ):
                        continue

                    required_arrays = [
                        wave_heights,
                        wave_periods,
                        current_speeds,
                        current_directions
                    ]

                    if not all(
                        t_idx < len(values)
                        for values in required_arrays
                    ):
                        continue

                    visibility = visibility_map.get(time_str)

                    values = [
                        wave_heights[t_idx],
                        wave_periods[t_idx],
                        current_speeds[t_idx],
                        current_directions[t_idx],
                        visibility
                    ]

                    # Do not store incomplete observations.
                    if any(value is None for value in values):
                        continue

                    records.append({
                        "timestamp": time_str,

                        "wave_height_m": wave_heights[t_idx],

                        "wave_period_s": wave_periods[t_idx],

                        "ocean_current_speed_kmph": (
                            current_speeds[t_idx]
                        ),

                        "ocean_current_direction_deg": (
                            current_directions[t_idx]
                        ),

                        "visibility_m": visibility
                    })

                batch_results.append(
                    (point_id, records)
                )

                weather_results.append(
                    (point_id, records)
                )

            # Save this completed batch immediately.
            if on_batch is not None:
                on_batch(batch_results)

            # Brief pause before requesting the next batch.
            if batch_number < (
                (len(valid_waypoints) + batch_size - 1) // batch_size
            ):
                time.sleep(3)

    return weather_results


# ==============================================================================
# 6. SAVE WEATHER TO SQLITE
# ==============================================================================

def save_weather_batch_to_database(
    batch_results,
    db_path="sample.db"
):
    """Save one successfully fetched batch atomically."""

    rows_to_write = {}

    for point_id, records in batch_results:

        for record in records:

            timestamp = record.get("timestamp")

            if not timestamp:
                continue

            row = (
                point_id,
                timestamp,
                record.get("wave_height_m"),
                record.get("wave_period_s"),
                record.get("ocean_current_speed_kmph"),
                record.get("ocean_current_direction_deg"),
                record.get("visibility_m")
            )

            rows_to_write[(point_id, timestamp)] = row

    if not rows_to_write:
        return 0

    rows = list(rows_to_write.values())
    db_start_time = time.perf_counter()

    with sqlite3.connect(db_path, timeout=60) as conn:

        with conn:

            conn.executemany(
                """
                DELETE FROM waypoint_weather
                WHERE point_id = ? AND timestamp = ?
                """,
                [(row[0], row[1]) for row in rows]
            )

            conn.executemany(
                """
                INSERT INTO waypoint_weather (
                    point_id,
                    timestamp,
                    wave_height_m,
                    wave_period_s,
                    ocean_current_speed_kmph,
                    ocean_current_direction_deg,
                    visibility_m
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                rows
            )

    print(
        f"    Saved {len(rows)} observations from this batch. "
        f"Database time: {time.perf_counter() - db_start_time:.2f}s"
    )

    return len(rows)


def save_weather_to_database(
    route_id,
    db_path="sample.db",
    max_speed=MAX_SPEED_KMPH,
    min_speed=MIN_SPEED_KMPH,
    current_time=None,
    batch_size=DEFAULT_BATCH_SIZE
):
    """
    Fetch weather and save each successful batch immediately.

    Previously saved batches remain in the database if a later
    batch fails.
    """

    total_saved = 0

    def save_batch(batch_results):
        nonlocal total_saved

        total_saved += save_weather_batch_to_database(
            batch_results=batch_results,
            db_path=db_path
        )

    fetch_weather(
        route_id=route_id,
        db_path=db_path,
        max_speed=max_speed,
        min_speed=min_speed,
        current_time=current_time,
        batch_size=batch_size,
        on_batch=save_batch
    )

    if total_saved == 0:

        print(
            f"Route {route_id}: No new weather records returned. "
            "Existing database records were preserved."
        )

    print(
        f"Route {route_id}: Total records saved: {total_saved}"
    )

    return total_saved


# ==============================================================================
# 7. UPDATE MULTIPLE ROUTES
# ==============================================================================

def update_routes(
    route_ids,
    db_path="sample.db",
    batch_size=DEFAULT_BATCH_SIZE
):
    """Update weather data for multiple routes."""

    total_updated = 0
    successful_routes = 0
    failed_routes = []

    for route_id in route_ids:

        print("\n" + "=" * 55)
        print(f"Updating route {route_id}")
        print("=" * 55)

        try:

            updated = save_weather_to_database(
                route_id=route_id,
                db_path=db_path,
                batch_size=batch_size
            )

            total_updated += updated
            successful_routes += 1

        except Exception as error:

            print(
                f"ERROR updating route {route_id}: {error}"
            )

            failed_routes.append(
                (route_id, str(error))
            )

    print("\n" + "=" * 55)
    print("WEATHER UPDATE SUMMARY")
    print("=" * 55)

    print(f"Routes attempted: {len(route_ids)}")
    print(f"Routes completed: {successful_routes}")
    print(f"Routes failed: {len(failed_routes)}")
    print(f"Total records saved: {total_updated}")

    if failed_routes:

        print("\nFailed routes:")

        for route_id, error in failed_routes:
            print(f"Route {route_id}: {error}")

    return {
        "routes_attempted": len(route_ids),
        "routes_completed": successful_routes,
        "failed_routes": failed_routes,
        "records_updated": total_updated
    }


# ==============================================================================
# 8. COMMAND-LINE EXECUTION
# ==============================================================================

def main():

    parser = argparse.ArgumentParser(
        description="CrudeCompass weather database updater."
    )

    parser.add_argument(
        "--db",
        default="sample.db",
        help="SQLite database path."
    )

    parser.add_argument(
        "--route-id",
        type=int,
        nargs="+",
        default=None,
        help="One or more route IDs to update."
    )

    parser.add_argument(
        "--all-routes",
        action="store_true",
        help="Update every route in the database."
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help="Number of waypoints per API batch."
    )

    args = parser.parse_args()

    if args.batch_size <= 0:
        parser.error("--batch-size must be greater than zero.")

    if args.all_routes and args.route_id:
        parser.error(
            "Use either --all-routes or --route-id, not both."
        )

    if args.all_routes:

        route_ids = get_route_ids(args.db)

    elif args.route_id:

        route_ids = args.route_id

    else:

        route_ids = [DEFAULT_ROUTE_ID]

    if not route_ids:
        print("No routes found in the database.")
        return

    print("=" * 55)
    print("CRUDECOMPASS WEATHER DATABASE UPDATE")
    print("=" * 55)

    print(f"Database: {args.db}")
    print(f"Routes selected: {route_ids}")
    print(f"Batch size: {args.batch_size}")

    summary = update_routes(
        route_ids=route_ids,
        db_path=args.db,
        batch_size=args.batch_size
    )

    if summary["failed_routes"]:
        raise SystemExit(1)

    if summary["routes_completed"] != summary["routes_attempted"]:
        raise SystemExit(1)

    print("\nAll selected routes updated successfully.")


if __name__ == "__main__":
    main()
