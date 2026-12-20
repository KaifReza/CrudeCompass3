
from streamlit_autorefresh import st_autorefresh
from pathlib import Path
from datetime import datetime, timedelta, timezone
import os
import sqlite3
import subprocess
import sys
import time
import threading

import pandas as pd
import pydeck as pdk
import streamlit as st

from economic_engine import compare_decisions
from risk import calculate_route_weather_risk
from route_optimizer import optimize_route_candidates, RouteOptimizerError
from route_economics import evaluate_route_economics
from crudecompass_pdf import build_crudecompass_pdf

# Cross-platform file locking
if os.name == "nt":
    import msvcrt
else:
    import fcntl


# ============================================================
# PATHS AND CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

ROUTES_FILE = BASE_DIR / "routes_notes_updated.csv"
PORTS_FILE = BASE_DIR / "ports.csv"
WAYPOINTS_FILE = BASE_DIR / "seeding_waypoints(3).csv"
DATABASE_FILE = BASE_DIR / "sample.db"

WEATHER_UPDATER = BASE_DIR / "stat_weather_data.py"
WEATHER_LOCK_FILE = BASE_DIR / "weather_update.lock"
WEATHER_TIMESTAMP_FILE = BASE_DIR / "weather_last_success.txt"
WEATHER_STATUS_FILE = BASE_DIR / "weather_refresh_status.txt"

WEATHER_REFRESH_INTERVAL = timedelta(hours=3)
WEATHER_RETRY_INTERVAL = timedelta(minutes=30)
WEATHER_ATTEMPT_FILE = BASE_DIR / "weather_last_attempt.txt"

# Track the background weather updater across Streamlit reruns
_weather_thread = None
_weather_thread_guard = threading.Lock()


# ============================================================
# PAGE CONFIGURATION AND STYLING
# ============================================================

st.set_page_config(
    page_title="CrudeCompass",
    page_icon="🛢️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Automatically refresh the dashboard every 5 minutes
st_autorefresh(
    interval=5 * 60 * 1000,
    key="crudecompass_auto_refresh"
)

st.markdown(
    """
    <style>
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        background: #EAF1F6;
    }

    [data-testid="stSidebar"],
    [data-testid="stSidebar"] > div {
        background: #102A43;
    }

    [data-testid="stSidebar"] * {
        color: #F0F5F9 !important;
    }

    h1, h2, h3 {
        color: #102A43;
        font-weight: 800;
    }

    [data-testid="stMetric"] {
        background: white;
        border: 1px solid #D5E1EA;
        border-left: 4px solid #087E8B;
        padding: 14px;
        border-radius: 10px;
    }

    [data-testid="stMetricValue"] {
        color: #102A43;
    }

    div.stButton > button[kind="primary"] {
        background: #087E8B;
        color: white;
        border: 0;
        border-radius: 8px;
        font-weight: 700;
    }

    .main-header {
        background: linear-gradient(120deg, #102A43, #163A56);
        padding: 25px 30px;
        border-radius: 14px;
        border-left: 6px solid #20B2AA;
        margin-bottom: 20px;
    }

    .main-header-label {
        color: #8FE3DF;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 2px;
    }

    .main-header-title {
        color: white;
        font-size: 36px;
        font-weight: 800;
        margin: 5px 0;
    }

    .main-header-subtitle {
        color: #8FE3DF;
        font-size: 15px;
        font-weight: 600;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# GENERAL HELPERS
# ============================================================

def display_port(name):
    return str(name).title()


def safe_number(value, default=None):
    try:
        number = float(value)

        if pd.isna(number):
            return default

        return number

    except (TypeError, ValueError):
        return default


def format_number(value, decimals=2, suffix=""):
    number = safe_number(value)

    if number is None:
        return "Unavailable"

    return f"{number:,.{decimals}f}{suffix}"


def get_route_options(origin_name, destination_name):
    selected = ROUTES[
        (ROUTES["origin_name"] == origin_name)
        & (ROUTES["destination_name"] == destination_name)
    ].copy()

    return selected.sort_values(["route_type", "route_id"])


def route_waypoints(route_id):
    points = WAYPOINTS[
        WAYPOINTS["route_id"] == int(route_id)
    ]

    return points.sort_values("seq")


# ============================================================
# WEATHER DATA AUTOMATIC BACKGROUND REFRESH
# ============================================================

def acquire_weather_lock(lock_file):

    if os.name == "nt":

        lock_file.seek(0, os.SEEK_END)

        if lock_file.tell() == 0:
            lock_file.write(b"0")
            lock_file.flush()

        lock_file.seek(0)

        while True:
            try:
                msvcrt.locking(
                    lock_file.fileno(),
                    msvcrt.LK_LOCK,
                    1,
                )
                return

            except OSError:
                time.sleep(1)

    else:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)


def release_weather_lock(lock_file):

    if os.name == "nt":

        lock_file.seek(0)

        msvcrt.locking(
            lock_file.fileno(),
            msvcrt.LK_UNLCK,
            1,
        )

    else:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)




def refresh_weather_if_needed():
    global _weather_thread

    if not WEATHER_UPDATER.exists():
        st.caption(
            "Weather updater is unavailable. "
            "Previously stored weather data will be used."
        )
        return

    def worker():
        try:
            with open(WEATHER_LOCK_FILE, "a+b") as lock_file:
                acquire_weather_lock(lock_file)

                try:
                    now = datetime.now(timezone.utc)

                    # Check the last successful update.
                    last_success = None

                    if WEATHER_TIMESTAMP_FILE.exists():
                        try:
                            last_success = datetime.fromisoformat(
                                WEATHER_TIMESTAMP_FILE.read_text(
                                    encoding="utf-8"
                                ).strip()
                            )
                        except (ValueError, OSError):
                            last_success = None

                    if last_success is not None:
                        if last_success.tzinfo is None:
                            last_success = last_success.replace(
                                tzinfo=timezone.utc
                            )

                        if now - last_success < WEATHER_REFRESH_INTERVAL:
                            WEATHER_STATUS_FILE.write_text(
                                "success:recent-cache",
                                encoding="utf-8",
                            )
                            return

                    # Check the last attempt to avoid repeated failures.
                    last_attempt = None

                    if WEATHER_ATTEMPT_FILE.exists():
                        try:
                            last_attempt = datetime.fromisoformat(
                                WEATHER_ATTEMPT_FILE.read_text(
                                    encoding="utf-8"
                                ).strip()
                            )
                        except (ValueError, OSError):
                            last_attempt = None

                    if last_attempt is not None:
                        if last_attempt.tzinfo is None:
                            last_attempt = last_attempt.replace(
                                tzinfo=timezone.utc
                            )

                        if now - last_attempt < WEATHER_RETRY_INTERVAL:
                            WEATHER_STATUS_FILE.write_text(
                                "error:recent-attempt-cooldown",
                                encoding="utf-8",
                            )
                            return

                    WEATHER_STATUS_FILE.write_text(
                        "running",
                        encoding="utf-8",
                    )

                    WEATHER_ATTEMPT_FILE.write_text(
                        datetime.now(timezone.utc).isoformat(),
                        encoding="utf-8",
                    )

                    result = subprocess.run(
                        [
                            sys.executable,
                            str(WEATHER_UPDATER),
                            "--all-routes",
                            "--db",
                            str(DATABASE_FILE),
                        ],
                        cwd=str(BASE_DIR),
                        capture_output=True,
                        text=True,
                        timeout=20 * 60,
                    )

                    if result.returncode == 0:
                        WEATHER_TIMESTAMP_FILE.write_text(
                            datetime.now(timezone.utc).isoformat(),
                            encoding="utf-8",
                        )

                        WEATHER_STATUS_FILE.write_text(
                            "success:updated",
                            encoding="utf-8",
                        )

                    else:
                        details = (
                            result.stderr
                            or result.stdout
                            or "Weather updater returned a non-zero exit code."
                        )

                        WEATHER_STATUS_FILE.write_text(
                            "error:" + details[-3000:],
                            encoding="utf-8",
                        )

                finally:
                    release_weather_lock(lock_file)

        except subprocess.TimeoutExpired:
            WEATHER_STATUS_FILE.write_text(
                "error:weather update timed out; stored records retained.",
                encoding="utf-8",
            )

        except Exception as error:
            try:
                WEATHER_STATUS_FILE.write_text(
                    f"error:{error}",
                    encoding="utf-8",
                )
            except OSError:
                pass

    # Prevent multiple updater threads during Streamlit reruns.
    with _weather_thread_guard:
        if (
            _weather_thread is None
            or not _weather_thread.is_alive()
        ):
            _weather_thread = threading.Thread(
                target=worker,
                name="CrudeCompassWeatherRefresh",
                daemon=True,
            )
            _weather_thread.start()

    # Display the current updater status.
    status = ""

    if WEATHER_STATUS_FILE.exists():
        try:
            status = WEATHER_STATUS_FILE.read_text(
                encoding="utf-8"
            ).strip()
        except OSError:
            status = ""

    if status == "running":
        st.caption(
            "Weather data is updating automatically in the background. "
            "The dashboard remains available using stored records."
        )

    elif status.startswith("success:"):
        st.caption(
            "Weather data is up to date or was refreshed successfully."
        )

    elif status.startswith("error:"):
        st.caption(
            "Automatic weather refresh was unsuccessful. "
            "Previously stored weather data is being used."
        )

    else:
        st.caption(
            "Weather refresh starts automatically in the background."
        )

# ============================================================
# LOAD ROUTE CSV FILES
# ============================================================

@st.cache_data
def load_data():

    required_files = [
        ROUTES_FILE,
        PORTS_FILE,
        WAYPOINTS_FILE,
    ]

    for file_path in required_files:

        if not file_path.exists():

            raise FileNotFoundError(
                f"{file_path.name} is missing. "
                "Keep all required CSV files in the same folder as app.py."
            )

    routes = pd.read_csv(ROUTES_FILE)
    ports = pd.read_csv(PORTS_FILE)
    waypoints = pd.read_csv(WAYPOINTS_FILE)

    required_routes = {
        "route_id",
        "name",
        "origin_port_id",
        "dest_port_id",
        "route_type",
        "distance_km",
        "note",
    }

    required_ports = {
        "port_id",
        "name",
        "country",
        "lat",
        "lon",
    }

    required_waypoints = {
        "route_id",
        "seq",
        "lat",
        "lon",
    }

    if not required_routes.issubset(routes.columns):

        raise ValueError(
            "routes_notes_updated.csv is missing required columns."
        )

    if not required_ports.issubset(ports.columns):

        raise ValueError(
            "ports.csv is missing required columns."
        )

    if not required_waypoints.issubset(waypoints.columns):

        raise ValueError(
            "seeding_waypoints(3).csv is missing required columns."
        )

    for column in [
        "route_id",
        "origin_port_id",
        "dest_port_id",
    ]:

        routes[column] = pd.to_numeric(
            routes[column],
            errors="raise",
        ).astype(int)

    routes["distance_km"] = pd.to_numeric(
        routes["distance_km"],
        errors="coerce",
    )

    ports["port_id"] = pd.to_numeric(
        ports["port_id"],
        errors="raise",
    ).astype(int)

    ports["lat"] = pd.to_numeric(
        ports["lat"],
        errors="coerce",
    )

    ports["lon"] = pd.to_numeric(
        ports["lon"],
        errors="coerce",
    )

    waypoints["route_id"] = pd.to_numeric(
        waypoints["route_id"],
        errors="raise",
    ).astype(int)

    waypoints["seq"] = pd.to_numeric(
        waypoints["seq"],
        errors="raise",
    ).astype(int)

    waypoints["lat"] = pd.to_numeric(
        waypoints["lat"],
        errors="coerce",
    )

    waypoints["lon"] = pd.to_numeric(
        waypoints["lon"],
        errors="coerce",
    )

    port_lookup = ports.set_index("port_id").to_dict("index")

    all_port_ids = set(ports["port_id"])

    referenced_port_ids = set(
        routes["origin_port_id"]
    ).union(
        routes["dest_port_id"]
    )

    if not referenced_port_ids.issubset(all_port_ids):

        raise ValueError(
            "A route refers to a port ID missing from ports.csv."
        )

    routes["origin_name"] = routes["origin_port_id"].map(
        lambda port_id: port_lookup[port_id]["name"]
    )

    routes["destination_name"] = routes["dest_port_id"].map(
        lambda port_id: port_lookup[port_id]["name"]
    )

    waypoints = waypoints.dropna(
        subset=["lat", "lon"]
    )

    waypoints = waypoints[
        waypoints["lat"].between(-90, 90)
        & waypoints["lon"].between(-180, 180)
    ]

    waypoints = waypoints.sort_values(
        ["route_id", "seq"]
    )

    return routes, ports, waypoints


# ============================================================
# LOAD SQLITE WEATHER DATABASE
# ============================================================

@st.cache_data(ttl=60)
def load_risk_database():

    if not DATABASE_FILE.exists():

        raise FileNotFoundError(
            "sample.db is missing. "
            "Place it in the same folder as app.py."
        )

    with sqlite3.connect(DATABASE_FILE) as conn:

        routes_df = pd.read_sql_query(
            """
            SELECT route_id, name, total_waypoints, total_distance_km
            FROM routes
            """,
            conn,
        )

        waypoints_df = pd.read_sql_query(
            """
            SELECT point_id, route_id, seq, lat, lon, cum_km
            FROM waypoints
            """,
            conn,
        )

        weather_df = pd.read_sql_query(
            """
            SELECT point_id, timestamp, wave_height_m, wave_period_s,
                   ocean_current_speed_kmph,
                   ocean_current_direction_deg, visibility_m
            FROM waypoint_weather
            """,
            conn,
        )

    required_routes = {
        "route_id",
        "name",
    }

    required_waypoints = {
        "point_id",
        "route_id",
        "seq",
        "lat",
        "lon",
    }

    required_weather = {
        "point_id",
        "timestamp",
        "wave_height_m",
        "wave_period_s",
        "ocean_current_speed_kmph",
        "ocean_current_direction_deg",
        "visibility_m",
    }

    if not required_routes.issubset(routes_df.columns):

        raise ValueError(
            "Invalid routes table in sample.db."
        )

    if not required_waypoints.issubset(waypoints_df.columns):

        raise ValueError(
            "Invalid waypoints table in sample.db."
        )

    if not required_weather.issubset(weather_df.columns):

        raise ValueError(
            "Invalid waypoint_weather table in sample.db."
        )

    routes_df["route_id"] = pd.to_numeric(
        routes_df["route_id"],
        errors="coerce",
    )

    waypoints_df["route_id"] = pd.to_numeric(
        waypoints_df["route_id"],
        errors="coerce",
    )

    waypoints_df["point_id"] = pd.to_numeric(
        waypoints_df["point_id"],
        errors="coerce",
    )

    weather_df["point_id"] = pd.to_numeric(
        weather_df["point_id"],
        errors="coerce",
    )

    routes_df = routes_df.dropna(
        subset=["route_id"]
    )

    waypoints_df = waypoints_df.dropna(
        subset=["route_id", "point_id"]
    )

    weather_df = weather_df.dropna(
        subset=["point_id"]
    )

    routes_df["route_id"] = routes_df["route_id"].astype(int)

    waypoints_df["route_id"] = waypoints_df["route_id"].astype(int)
    waypoints_df["point_id"] = waypoints_df["point_id"].astype(int)

    weather_df["point_id"] = weather_df["point_id"].astype(int)

    if "route_type" not in routes_df.columns:
        routes_df["route_type"] = ""

    weather_df["timestamp"] = pd.to_datetime(
        weather_df["timestamp"],
        errors="coerce",
        utc=True,
    )

    numeric_columns = [
        "wave_height_m",
        "wave_period_s",
        "ocean_current_speed_kmph",
        "ocean_current_direction_deg",
        "visibility_m",
    ]

    for column in numeric_columns:

        weather_df[column] = pd.to_numeric(
            weather_df[column],
            errors="coerce",
        )

    weather_df = weather_df.dropna(
        subset=["timestamp"]
    )

    return routes_df, waypoints_df, weather_df


# ============================================================
# LOAD APPLICATION DATA
# ============================================================

try:

    ROUTES, PORTS, WAYPOINTS = load_data()

except (OSError, ValueError, KeyError) as error:

    st.error(f"Could not load route data: {error}")
    st.stop()


try:

    DB_ROUTES, DB_WAYPOINTS, DB_WEATHER = load_risk_database()

except Exception as error:

    st.error(f"Could not load risk database: {error}")
    st.stop()


# Start automatic weather update only after reading existing records.
# This prevents the updater from blocking the initial database read.

refresh_weather_if_needed()


# ============================================================
# WEATHER RISK ANALYSIS
# ============================================================

def calculate_selected_route_risk(route_id):

    return calculate_route_weather_risk(
        int(route_id),
        DB_ROUTES,
        DB_WAYPOINTS,
        DB_WEATHER,
    )


def render_route_risk(route_id):

    st.subheader(
        "Route Risk & Weather Intelligence"
    )

    try:

        result = calculate_selected_route_risk(route_id)

    except Exception as error:

        st.error(
            f"Could not calculate weather risk: {error}"
        )

        return

    coverage = safe_number(
        result.get("weather_coverage_pct"),
        0.0,
    )

    evaluated = int(
        safe_number(
            result.get("waypoints_evaluated"),
            0,
        )
    )

    coverage = max(
        0.0,
        min(100.0, coverage),
    )

    risk_score = safe_number(
        result.get("weather_risk_score")
    )

    risk_level = str(
        result.get("risk_level", "UNKNOWN")
    ).upper()

    st.markdown(
        "#### Weather Data Coverage"
    )

    total_waypoints = len(
        DB_WAYPOINTS[
            DB_WAYPOINTS["route_id"] == int(route_id)
        ]
    )

    coverage_cols = st.columns(3)

    coverage_cols[0].metric(
        "Weather Coverage",
        f"{coverage:.1f}%",
    )

    coverage_cols[1].metric(
        "Waypoints Evaluated",
        f"{evaluated:,}",
    )

    coverage_cols[2].metric(
        "Total Database Waypoints",
        f"{total_waypoints:,}",
    )

    st.progress(
        coverage / 100
    )

    if coverage <= 0 or evaluated == 0:

        st.warning(
            "No usable weather observations are available for this route. "
            "The route risk is UNKNOWN, not LOW."
        )

    elif coverage < 100:

        st.warning(
            f"Weather observations cover only {coverage:.1f}% of this route. "
            "The score applies only to evaluated waypoints and is not a "
            "complete voyage-wide assessment."
        )

    else:

        st.success(
            "Weather observations are available for all route waypoints."
        )

    st.markdown(
        "#### Calculated Weather Risk"
    )

    if (
        risk_score is None
        or risk_level == "UNKNOWN"
        or evaluated == 0
    ):

        st.info(
            "A reliable weather risk score cannot be calculated because "
            "usable weather coverage is unavailable."
        )

    else:

        risk_col, level_col = st.columns(2)

        risk_col.metric(
            "Weather Risk Index",
            f"{risk_score:.2f} / 100",
        )

        level_col.metric(
            "Risk Classification",
            risk_level,
        )

        st.caption(
            "The risk index is a score from 0 to 100. "
            "It is NOT a probability or percentage of an incident."
        )

    route_points = DB_WAYPOINTS[
        DB_WAYPOINTS["route_id"] == int(route_id)
    ]

    point_ids = route_points["point_id"].unique()

    route_weather = DB_WEATHER[
        DB_WEATHER["point_id"].isin(point_ids)
    ].copy()

    if evaluated > 0:

        st.markdown(
            "#### Risk Component Scores"
        )

        components = [
            ("wave_height_risk", "Wave Height Risk"),
            ("wave_steepness_risk", "Wave Steepness Risk"),
            ("current_risk", "Ocean Current Risk"),
            ("visibility_risk", "Visibility Risk"),
        ]

        component_cols = st.columns(4)

        for column, (key, label) in zip(
            component_cols,
            components,
        ):

            column.metric(
                label,
                format_number(result.get(key)),
            )

        st.markdown(
            "#### Stored Sea Conditions"
        )

        weather_cols = st.columns(4)

        weather_cols[0].metric(
            "Maximum Wave Height",
            format_number(
                result.get("max_wave_height_m"),
                suffix=" m",
            ),
        )

        weather_cols[1].metric(
            "Maximum Current Speed",
            format_number(
                result.get("max_current_speed_kmph"),
                suffix=" km/h",
            ),
        )

        min_visibility = safe_number(
            result.get("min_visibility_m")
        )

        weather_cols[2].metric(
            "Minimum Visibility",
            f"{min_visibility / 1000:.2f} km"
            if min_visibility is not None
            else "Unavailable",
        )

        min_period = (
            safe_number(route_weather["wave_period_s"].min())
            if not route_weather.empty
            else None
        )

        weather_cols[3].metric(
            "Minimum Wave Period",
            format_number(
                min_period,
                suffix=" s",
            ),
        )

        valid_timestamps = pd.to_datetime(
            route_weather["timestamp"],
            errors="coerce",
            utc=True
        ).dropna()

        if not valid_timestamps.empty:

            first_record = valid_timestamps.min()
            last_record = valid_timestamps.max()

            current_utc = pd.Timestamp.now(tz="UTC")
            forecast_end = current_utc + pd.Timedelta(days=8)

            st.caption(
                "Expected forecast window: "
                f"{current_utc.strftime('%d %b %Y, %H:%M UTC')} to "
                f"{forecast_end.strftime('%d %b %Y, %H:%M UTC')}"
            )

            st.caption(
                "Stored weather record period: "
                f"{first_record.strftime('%d %b %Y, %H:%M UTC')} to "
                f"{last_record.strftime('%d %b %Y, %H:%M UTC')}"
            )

        st.caption(
            "Sea-condition values are calculated from stored weather records "
            "associated with this route's waypoint IDs. They are not "
            "guaranteed live observations."
        )

        with st.expander(
            "View stored weather records"
        ):

            display_columns = [
                "point_id",
                "timestamp",
                "wave_height_m",
                "wave_period_s",
                "ocean_current_speed_kmph",
                "ocean_current_direction_deg",
                "visibility_m",
            ]

            display_weather = route_weather[
                display_columns
            ].copy()

            display_weather = display_weather.sort_values(
                ["point_id", "timestamp"]
            )

            display_weather = display_weather.rename(
                columns={
                    "point_id": "Waypoint ID",
                    "timestamp": "Timestamp",
                    "wave_height_m": "Wave Height (m)",
                    "wave_period_s": "Wave Period (s)",
                    "ocean_current_speed_kmph": "Current Speed (km/h)",
                    "ocean_current_direction_deg": "Current Direction (°)",
                    "visibility_m": "Visibility (m)",
                }
            )

            st.dataframe(
                display_weather,
                use_container_width=True,
                hide_index=True,
            )


# ============================================================
# ROUTE MAP
# ============================================================

def build_route_map(
    route,
    origin_port,
    destination_port,
):

    points = route_waypoints(
        route["route_id"]
    )

    if len(points) < 2:

        st.warning(
            "No waypoint path is available for this route in the supplied "
            "waypoint CSV. The map will not draw an artificial straight line."
        )

        return

    path = [
        [float(row.lon), float(row.lat)]
        for row in points.itertuples()
    ]

    route_layer = pdk.Layer(
        "PathLayer",
        data=[
            {
                "path": path,
                "route_name": route["name"],
                "distance": safe_number(
                    route["distance_km"],
                    0,
                ),
                "route_type": route["route_type"],
            }
        ],
        get_path="path",
        get_color=[8, 126, 139],
        get_width=6500,
        width_min_pixels=4,
        pickable=True,
    )

    marker_data = [
        {
            "position": [
                float(origin_port["lon"]),
                float(origin_port["lat"]),
            ],
            "label": display_port(origin_port["name"]),
            "kind": "Origin",
        },
        {
            "position": [
                float(destination_port["lon"]),
                float(destination_port["lat"]),
            ],
            "label": display_port(destination_port["name"]),
            "kind": "Destination",
        },
    ]

    marker_layer = pdk.Layer(
        "ScatterplotLayer",
        data=marker_data,
        get_position="position",
        get_radius=55000,
        get_fill_color=[245, 166, 35],
        get_line_color=[255, 255, 255],
        line_width_min_pixels=2,
        stroked=True,
        pickable=True,
    )

    label_layer = pdk.Layer(
        "TextLayer",
        data=marker_data,
        get_position="position",
        get_text="label",
        get_size=14,
        get_color=[16, 42, 67],
        get_pixel_offset=[0, -16],
        pickable=True,
    )

    min_lon = min(
        point[0] for point in path
    )

    max_lon = max(
        point[0] for point in path
    )

    min_lat = min(
        point[1] for point in path
    )

    max_lat = max(
        point[1] for point in path
    )

    span = max(
        max_lon - min_lon,
        max_lat - min_lat,
    )

    if span < 8:
        zoom = 5

    elif span < 20:
        zoom = 4

    elif span < 45:
        zoom = 3

    else:
        zoom = 2

    deck = pdk.Deck(
        layers=[
            route_layer,
            marker_layer,
            label_layer,
        ],
        initial_view_state=pdk.ViewState(
            latitude=(min_lat + max_lat) / 2,
            longitude=(min_lon + max_lon) / 2,
            zoom=zoom,
            pitch=0,
        ),
        tooltip={
            "html": (
                "<b>{route_name}</b><br/>"
                "Route type: {route_type}<br/>"
                "Distance: {distance} km"
            ),
            "style": {
                "backgroundColor": "#102A43",
                "color": "white",
            },
        },
    )

    st.pydeck_chart(
        deck,
        use_container_width=True,
    )


# ============================================================
# ECONOMIC DECISION SIMULATOR
# ============================================================

def render_economic_simulator():

    st.header(
        "Risk-Adjusted Economic Decision Simulator"
    )

    st.caption(
        "The route CSVs contain route distances and notes, but do not "
        "contain verified transit times or live economic inputs. "
        "Enter your assumptions below."
    )

    origin_names = sorted(
        ROUTES["origin_name"].dropna().unique().tolist()
    )

    if not origin_names:

        st.warning(
            "No origin routes are available in the route dataset."
        )

        return

    c1, c2 = st.columns(2)

    with c1:

        origin = st.selectbox(
            "Origin port",
            origin_names,
            key="economy_origin",
            format_func=display_port,
        )

    valid_destinations = sorted(
        ROUTES.loc[
            ROUTES["origin_name"] == origin,
            "destination_name",
        ].dropna().unique().tolist()
    )

    if not valid_destinations:

        st.warning(
            "No destinations are listed for this origin."
        )

        return

    with c2:

        destination = st.selectbox(
            "Destination port",
            valid_destinations,
            key="economy_destination",
            format_func=display_port,
        )

    choices = get_route_options(
        origin,
        destination,
    )

    if choices.empty:

        st.warning(
            "No route is listed for this port pair."
        )

        return

    labels = {
        int(row.route_id): (
            f"{str(row.route_type).title()} route — "
            f"{float(row.distance_km):,.1f} km"
        )
        for row in choices.itertuples()
    }

    route_ids = choices["route_id"].astype(int).tolist()

    current_id = st.selectbox(
        "Current route (Wait)",
        route_ids,
        format_func=lambda value: labels[value],
        key="economy_current_route",
    )

    alternative_ids = [
        route_id
        for route_id in route_ids
        if route_id != current_id
    ]

    reroute_available = bool(alternative_ids)

    if reroute_available:

        alternative_id = st.selectbox(
            "Alternative route (Reroute)",
            alternative_ids,
            format_func=lambda value: labels[value],
            key="economy_alternative_route",
        )

    else:

        alternative_id = current_id

        st.info(
            "Only one route option is listed for this port pair."
        )

    current_route = choices[
        choices["route_id"] == current_id
    ].iloc[0]

    alternative_route = choices[
        choices["route_id"] == alternative_id
    ].iloc[0]

    st.subheader(
        "Shipment Assumptions"
    )

    col1, col2, col3 = st.columns(3)

    with col1:

        crude_price = st.number_input(
            "Crude price (USD/barrel)",
            min_value=0.0,
            value=75.0,
            step=1.0,
        )

        barrels = st.number_input(
            "Shipment volume (barrels)",
            min_value=1,
            value=100000,
            step=10000,
        )

    with col2:

        disruption_impact = st.number_input(
            "Disruption impact (USD)",
            min_value=0.0,
            value=500000.0,
            step=50000.0,
        )

        freight_rate = st.number_input(
            "Freight rate (USD/barrel-km)",
            min_value=0.0,
            value=0.001,
            step=0.0001,
            format="%.4f",
        )

    with col3:

        insurance_rate = st.number_input(
            "Base insurance rate (%)",
            min_value=0.0,
            value=0.15,
            step=0.01,
        )

        risk_loading = st.number_input(
            "Insurance risk loading factor",
            min_value=0.0,
            value=3.0,
            step=0.5,
        )

    st.subheader(
        "Risk and Transit-Time Assumptions"
    )

    st.caption(
        "These are manually entered scenario assumptions. The database "
        "weather risk index is a different measurement and is not "
        "automatically converted into a probability."
    )

    risk_cols = st.columns(3)

    with risk_cols[0]:

        wait_risk = st.number_input(
            "Current route risk (%)",
            min_value=0.0,
            max_value=100.0,
            value=2.5,
            step=0.25,
        )

        wait_time = st.number_input(
            "Current route transit time (hours)",
            min_value=1.0,
            value=60.0,
            step=1.0,
        )

    with risk_cols[1]:

        reroute_risk = st.number_input(
            "Alternative route risk (%)",
            min_value=0.0,
            max_value=100.0,
            value=2.0,
            step=0.25,
            disabled=not reroute_available,
        )

        reroute_time = st.number_input(
            "Alternative route transit time (hours)",
            min_value=1.0,
            value=65.0,
            step=1.0,
            disabled=not reroute_available,
        )

    with risk_cols[2]:

        switch_risk = st.number_input(
            "Switch supplier route risk (%)",
            min_value=0.0,
            max_value=100.0,
            value=2.5,
            step=0.25,
        )

        switch_time = st.number_input(
            "Switch supplier transit time (hours)",
            min_value=1.0,
            value=60.0,
            step=1.0,
        )

    st.subheader(
        "Cost and Delay Assumptions"
    )

    cost_cols = st.columns(3)

    with cost_cols[0]:

        other_charges = st.number_input(
            "Other charges (USD/barrel)",
            min_value=0.0,
            value=0.50,
            step=0.10,
        )

        daily_delay = st.number_input(
            "Daily delay cost (USD)",
            min_value=0.0,
            value=50000.0,
            step=5000.0,
        )

    with cost_cols[1]:

        supplier_premium = st.number_input(
            "Alternative supplier premium (USD/barrel)",
            min_value=0.0,
            value=4.0,
            step=0.5,
        )

        wait_delay = st.number_input(
            "Wait delay (hours)",
            min_value=0.0,
            value=48.0,
            step=4.0,
        )

    with cost_cols[2]:

        reroute_delay = st.number_input(
            "Reroute delay (hours)",
            min_value=0.0,
            value=12.0,
            step=2.0,
            disabled=not reroute_available,
        )

        switch_delay = st.number_input(
            "Switch supplier delay (hours)",
            min_value=0.0,
            value=8.0,
            step=2.0,
        )

    if st.button(
        "Calculate Economic Decisions",
        type="primary",
    ):

        scenario_risks = {
            "Wait": float(wait_risk),
            "Reroute": float(reroute_risk),
            "Switch Supplier": float(switch_risk),
        }

        scenario_metrics = {
            "Wait": {
                "distance_km": float(
                    current_route["distance_km"]
                ),
                "transit_time_hours": float(wait_time),
            },
            "Switch Supplier": {
                "distance_km": float(
                    current_route["distance_km"]
                ),
                "transit_time_hours": float(switch_time),
            },
        }

        if reroute_available:

            scenario_metrics["Reroute"] = {
                "distance_km": float(
                    alternative_route["distance_km"]
                ),
                "transit_time_hours": float(reroute_time),
            }

        scenario_delays = {
            "Wait": float(wait_delay),
            "Reroute": float(reroute_delay),
            "Switch Supplier": float(switch_delay),
        }

        try:

            results = compare_decisions(
                barrels=int(barrels),
                crude_price=float(crude_price),
                scenario_risks=scenario_risks,
                disruption_impact=float(disruption_impact),
                scenario_route_metrics=scenario_metrics,
                scenario_delay_hours=scenario_delays,
                reroute_available=reroute_available,
                freight_rate_per_barrel_km=float(freight_rate),
                insurance_rate_percent=float(insurance_rate),
                risk_loading_factor=float(risk_loading),
                other_charge_per_barrel=float(other_charges),
                daily_delay_cost=float(daily_delay),
                supplier_price_premium_per_barrel=float(
                    supplier_premium
                ),
            )

            st.session_state["economic_results"] = results

        except (ValueError, KeyError, TypeError) as error:

            st.error(
                f"Could not calculate decisions: {error}"
            )

            return

    results = st.session_state.get(
        "economic_results"
    )

    if not results:
        return

    st.subheader(
        "Decision Comparison"
    )

    result_cols = st.columns(
        max(1, len(results))
    )

    for col, (option, data) in zip(
        result_cols,
        results.items(),
    ):

        with col:

            st.markdown(
                f"#### {option}"
            )

            st.metric(
                "Landed cost / barrel",
                f'${data["cost_per_barrel"]:,.2f}',
            )

            st.metric(
                "Risk-adjusted / barrel",
                f'${data["risk_adjusted_per_barrel"]:,.2f}',
            )

            st.write(
                f'**Scenario risk:** {data["risk"]:.2f}%'
            )

            st.write(
                "**Expected disruption cost:** "
                f'${data["expected_risk_cost"]:,.2f}'
            )

    best_option = min(
        results,
        key=lambda option: results[option]["risk_adjusted_total"],
    )

    best_data = results[best_option]

    st.subheader(
        "Recommendation"
    )

    st.success(
        f"Lowest estimated risk-adjusted cost: {best_option}"
    )

    st.metric(
        "Risk-adjusted total cost",
        f'${best_data["risk_adjusted_total"]:,.2f}',
    )

    st.caption(
        "This comparison depends on the assumptions entered above. "
        "It is not a live freight, insurance, crude-price or "
        "maritime-risk feed."
    )




# ============================================================
# INTEGRATED ROUTE OPTIMIZER
# ============================================================

def render_integrated_optimizer():

    st.header("Integrated Route Optimizer")

    st.caption(
        "Compare complete base and Cape voyage alternatives using the "
        "C++ route optimizer, stored weather-risk analysis, and estimated "
        "landed costs. Weather scores are not incident probabilities."
    )

    origin_names = sorted(
        ROUTES["origin_name"].dropna().astype(str).unique().tolist()
    )

    if not origin_names:
        st.warning("No supplier origins are available.")
        return

    c1, c2 = st.columns(2)

    with c1:
        origin = st.selectbox(
            "Supplier / Origin",
            origin_names,
            key="integrated_origin",
            format_func=display_port,
        )

    origin_rows = ROUTES[
        ROUTES["origin_name"] == origin
    ]

    destination_names = sorted(
        origin_rows["destination_name"].dropna().astype(str).unique().tolist()
    )

    if not destination_names:
        st.warning("No destinations are available for this supplier.")
        return

    with c2:
        destination = st.selectbox(
            "Indian destination",
            destination_names,
            key="integrated_destination",
            format_func=display_port,
        )

    options = get_route_options(origin, destination)

    if options.empty:
        st.warning("No complete route alternatives were found.")
        return

    origin_port_id = int(options.iloc[0]["origin_port_id"])
    destination_port_id = int(options.iloc[0]["dest_port_id"])

    st.markdown("### Optimization preferences")

    weight_col, info_col = st.columns([1, 2])

    with weight_col:
        distance_weight = st.slider(
            "Importance of distance",
            min_value=0.0,
            max_value=1.0,
            value=0.5,
            step=0.05,
            key="integrated_distance_weight",
        )

    weather_weight = round(1.0 - distance_weight, 2)

    with info_col:
        st.metric("Weather importance", f"{weather_weight:.0%}")
        st.caption(
            "The two weights always add up to 100%. The optimizer "
            "uses weather data only where usable coverage exists. "
            "Routes with unknown weather are not assigned an artificial "
            "zero-risk score."
        )

    if st.button(
        "Optimize available routes",
        type="primary",
        key="run_integrated_optimizer",
    ):
        try:
            with st.spinner(
                "Calculating weather risk and ranking complete routes..."
            ):
                result = optimize_route_candidates(
                    route_catalogue_df=ROUTES,
                    risk_routes_df=DB_ROUTES,
                    waypoints_df=DB_WAYPOINTS,
                    weather_df=DB_WEATHER,
                    origin_port_id=origin_port_id,
                    destination_port_id=destination_port_id,
                    distance_weight=float(distance_weight),
                    weather_weight=float(weather_weight),
                    project_dir=BASE_DIR,
                )

            st.session_state["integrated_optimizer_result"] = {
                "origin_port_id": origin_port_id,
                "destination_port_id": destination_port_id,
                "origin": origin,
                "destination": destination,
                "result": result,
            }
            st.session_state.pop("integrated_optimizer_error", None)

        except (RouteOptimizerError, ValueError, KeyError, TypeError) as error:
            st.session_state["integrated_optimizer_error"] = str(error)
            st.session_state.pop("integrated_optimizer_result", None)

        except Exception as error:
            st.session_state["integrated_optimizer_error"] = (
                f"Unexpected optimizer error: {error}"
            )
            st.session_state.pop("integrated_optimizer_result", None)

    optimizer_error = st.session_state.get("integrated_optimizer_error")
    if optimizer_error:
        st.error(f"Optimizer could not complete: {optimizer_error}")
        return

    saved = st.session_state.get("integrated_optimizer_result")

    if not saved:
        st.info(
            "Choose a supplier and destination, set the optimization "
            "weights, then select **Optimize available routes**."
        )
        st.markdown("#### Available route alternatives")
        preview = options[
            ["route_id", "route_type", "distance_km", "name"]
        ].rename(
            columns={
                "route_id": "Route ID",
                "route_type": "Route type",
                "distance_km": "Distance (km)",
                "name": "Route",
            }
        )
        st.dataframe(preview, use_container_width=True, hide_index=True)
        return

    # Do not display a previous result after the user changes the port pair.
    if (
        saved["origin_port_id"] != origin_port_id
        or saved["destination_port_id"] != destination_port_id
    ):
        st.info("Run the optimizer for the newly selected port pair.")
        return

    result = saved["result"]
    ranked_routes = result.get("routes", [])

    if not ranked_routes:
        st.warning("The optimizer found no valid complete route candidates.")
        return

    st.markdown("### C++ optimizer results")

    mode = result.get("ranking_mode", "unknown")
    if mode == "distance_and_weather":
        st.success(
            "Ranking mode: distance + available weather risk. "
            "Routes without weather coverage are shown as unranked."
        )
    elif mode == "distance_only":
        st.warning(
            "No candidate has usable weather coverage. The optimizer "
            "has fallen back to distance-only ranking."
        )
    else:
        st.info(f"Ranking mode: {mode}")

    # Economic assumptions are kept separate from the weather-risk index.
    st.markdown("### Landed-cost assumptions")
    econ_cols = st.columns(3)

    with econ_cols[0]:
        barrels = st.number_input(
            "Shipment volume (barrels)",
            min_value=1,
            value=100000,
            step=10000,
            key="integrated_barrels",
        )
        crude_price = st.number_input(
            "Crude price (USD/barrel)",
            min_value=0.0,
            value=75.0,
            step=1.0,
            key="integrated_crude_price",
        )

    with econ_cols[1]:
        freight_rate = st.number_input(
            "Freight (USD/barrel-km)",
            min_value=0.0,
            value=0.001,
            step=0.0001,
            format="%.4f",
            key="integrated_freight_rate",
        )
        insurance_rate = st.number_input(
            "Insurance rate (%)",
            min_value=0.0,
            value=0.15,
            step=0.01,
            key="integrated_insurance_rate",
        )

    with econ_cols[2]:
        other_charge = st.number_input(
            "Other charges (USD/barrel)",
            min_value=0.0,
            value=0.50,
            step=0.10,
            key="integrated_other_charge",
        )
        delay_hours = st.number_input(
            "Assumed delay (hours)",
            min_value=0.0,
            value=0.0,
            step=4.0,
            key="integrated_delay_hours",
        )

    daily_delay_cost = st.number_input(
        "Daily delay cost (USD)",
        min_value=0.0,
        value=50000.0,
        step=5000.0,
        key="integrated_daily_delay_cost",
    )

    economics_by_id = {}
    economics_errors = {}

    for route_result in ranked_routes:
        route_id = int(route_result["route_id"])
        try:
            economics_by_id[route_id] = evaluate_route_economics(
                route=route_result,
                barrels=float(barrels),
                crude_price_per_barrel=float(crude_price),
                freight_rate_per_barrel_km=float(freight_rate),
                insurance_rate_percent=float(insurance_rate),
                other_charge_per_barrel=float(other_charge),
                delay_hours=float(delay_hours),
                daily_delay_cost=float(daily_delay_cost),
            )
        except (ValueError, KeyError, TypeError) as error:
            economics_errors[route_id] = str(error)

    table_rows = []
    displayed_rank = 0
    for route_result in ranked_routes:
        route_id = int(route_result["route_id"])
        if route_result.get("optimizer_score") is not None:
            displayed_rank += 1
            rank_label = displayed_rank
        else:
            rank_label = "—"
        economics = economics_by_id.get(route_id, {})
        score = route_result.get("optimizer_score")
        weather_score = route_result.get("weather_score")
        coverage = route_result.get("weather_coverage_pct")

        table_rows.append({
            "Rank": rank_label,
            "Route ID": route_id,
            "Route": route_result.get("name", f"Route {route_id}"),
            "Type": str(route_result.get("route_type", "")).title(),
            "Distance (km)": route_result.get("distance_km"),
            "Weather index": (
                f"{float(weather_score):.2f}/100"
                if weather_score is not None else "Unknown"
            ),
            "Weather coverage": (
                f"{float(coverage):.1f}%"
                if coverage is not None else "Unknown"
            ),
            "Weather status": route_result.get("weather_status", "UNKNOWN"),
            "Optimizer score": (
                f"{float(score):.2f}/100"
                if score is not None else "Not ranked"
            ),
            "Landed cost (USD)": economics.get("landed_total"),
            "Cost/barrel (USD)": economics.get("landed_per_barrel"),
        })

    comparison_df = pd.DataFrame(table_rows)

    st.dataframe(
        comparison_df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Distance (km)": st.column_config.NumberColumn(format="%.1f"),
            "Landed cost (USD)": st.column_config.NumberColumn(format="$%.2f"),
            "Cost/barrel (USD)": st.column_config.NumberColumn(format="$%.4f"),
        },
    )

    if economics_errors:
        with st.expander("Economic calculation warnings"):
            for route_id, message in economics_errors.items():
                st.warning(f"Route {route_id}: {message}")

    st.caption(
        "Optimizer score is a comparative ranking score, not a probability. "
        "Weather index is 0–100 and is not converted into expected incident "
        "cost. Landed costs use the assumptions entered above and do not "
        "include a calibrated weather-disruption premium."
    )

    st.markdown("### Inspect a route")

    route_ids = [int(item["route_id"]) for item in ranked_routes]
    route_labels = {
        int(item["route_id"]): (
            f'{str(item.get("route_type", "")).title()} — '
            f'{float(item["distance_km"]):,.1f} km '
            f'(ID {int(item["route_id"])})'
        )
        for item in ranked_routes
    }

    default_route_id = route_ids[0]
    selected_route_id = st.selectbox(
        "Route to display on map",
        route_ids,
        index=route_ids.index(default_route_id),
        format_func=lambda value: route_labels[value],
        key=f"integrated_selected_route_{origin_port_id}_{destination_port_id}",
    )

    selected_route = options[
        options["route_id"] == selected_route_id
    ]

    if selected_route.empty:
        st.error("Selected route is not present in the route catalogue.")
        return

    selected_route = selected_route.iloc[0]

    origin_match = PORTS[
        PORTS["port_id"] == int(selected_route["origin_port_id"])
    ]
    destination_match = PORTS[
        PORTS["port_id"] == int(selected_route["dest_port_id"])
    ]

    if origin_match.empty or destination_match.empty:
        st.error("Port coordinates are unavailable for the selected route.")
        return

    selected_economics = economics_by_id.get(selected_route_id, {})
    selected_optimizer_result = next(
        item for item in ranked_routes
        if int(item["route_id"]) == selected_route_id
    )
    selected_score = selected_optimizer_result.get("optimizer_score")
    selected_coverage = selected_optimizer_result.get("weather_coverage_pct")

    summary_cols = st.columns(4)

    summary_cols[0].metric(
        "Route distance",
        f'{float(selected_route["distance_km"]):,.1f} km',
    )
    summary_cols[1].metric(
        "Optimizer score",
        f"{float(selected_score):.2f}/100" if selected_score is not None else "Not ranked",
    )
    summary_cols[2].metric(
        "Weather coverage",
        f"{float(selected_coverage):.1f}%" if selected_coverage is not None else "Unknown",
    )
    summary_cols[3].metric(
        "Estimated landed cost",
        (
            f'${selected_economics["landed_total"]:,.2f}'
            if selected_economics else "Unavailable"
        ),
    )

    st.subheader("Selected route map")
    build_route_map(
        selected_route,
        origin_match.iloc[0],
        destination_match.iloc[0],
    )

    render_route_risk(selected_route_id)

    st.caption(
        "The map uses the actual ordered waypoint geometry supplied for "
        "the selected complete route. It does not draw an artificial "
        "straight line between ports."
    )

    # CUSTOM PDF REPORT BUILDER
    st.divider()
    st.subheader("Custom PDF Report")
    st.caption(
        "Choose the sections you want. The PDF uses the currently selected "
        "route and its actual ordered waypoint coordinates."
    )

    report_sections = [
        "Project title page and team details",
        "Selected supplier and destination",
        "Selected route map (static, accurate map)",
        "Base vs Cape route comparison",
        "Optimizer scores and ranking",
        "Weather coverage and risk analysis",
        "Economic and landed-cost analysis",
        "Route waypoint and distance details",
        "Methodology and assumptions",
    ]

    chosen_report_sections = st.multiselect(
        "Sections to include",
        options=report_sections,
        default=report_sections,
        key="integrated_pdf_sections",
    )

    if st.button(
        "Generate custom PDF report",
        type="primary",
        key="generate_crudecompass_pdf",
        disabled=not chosen_report_sections,
    ):
        try:
            selected_risk = calculate_selected_route_risk(selected_route_id)
            selected_waypoints = route_waypoints(selected_route_id).copy()

            report_data = {
                "project_name": "CrudeCompass",
                "project_subtitle": "Oil Shipping Route Optimizer & Economic Decision Platform",
                "team_name": "CrudeCompass",
                "institution": "IIEST Shibpur",
                "origin_name": display_port(origin),
                "destination_name": display_port(destination),
                "origin_port": origin_match.iloc[0].to_dict(),
                "destination_port": destination_match.iloc[0].to_dict(),
                "selected_route": selected_route.to_dict(),
                "selected_route_id": int(selected_route_id),
                "selected_optimizer": selected_optimizer_result,
                "selected_economics": selected_economics,
                "ranked_routes": ranked_routes,
                "route_options": options.to_dict(orient="records"),
                "economics_by_id": economics_by_id,
                "risk_result": selected_risk,
                "waypoints": selected_waypoints.to_dict(orient="records"),
                "distance_weight": float(distance_weight),
                "weather_weight": float(weather_weight),
                "ranking_mode": mode,
                "economic_assumptions": {
                    "shipment_volume_barrels": float(barrels),
                    "crude_price_usd_per_barrel": float(crude_price),
                    "freight_usd_per_barrel_km": float(freight_rate),
                    "insurance_rate_percent": float(insurance_rate),
                    "other_charges_usd_per_barrel": float(other_charge),
                    "assumed_delay_hours": float(delay_hours),
                    "daily_delay_cost_usd": float(daily_delay_cost),
                },
            }

            pdf_bytes = build_crudecompass_pdf(
                report_data,
                chosen_report_sections,
            )

            st.download_button(
                "Download CrudeCompass PDF",
                data=pdf_bytes,
                file_name=(
                    f"CrudeCompass_{str(origin).replace(' ', '_')}_"
                    f"{str(destination).replace(' ', '_')}_"
                    f"Route_{int(selected_route_id)}.pdf"
                ),
                mime="application/pdf",
                key="download_crudecompass_pdf",
            )
            st.success("Your custom PDF report is ready.")
        except Exception as error:
            st.error(f"Could not generate the PDF report: {error}")


# ============================================================
# HEADER
# ============================================================

st.markdown("""
<div class="main-header">
    <div class="main-header-title">CrudeCompass</div>
    <div class="main-header-subtitle">
        Oil Shipping Route Optimizer & Economic Decision Platform
    </div>
</div>
""", unsafe_allow_html=True)

# ============================================================
# SIDEBAR NAVIGATION
# ============================================================

with st.sidebar:

    st.markdown(
        "## 🧭 Navigation"
    )

    page = st.radio(
        "Dashboard section",
        [
            "Route Dashboard",
            "Economic Decision Simulator",
            "Integrated Route Optimizer",
        ],
    )

    st.divider()

    st.caption(
        "Route geometry is loaded from the supplied waypoint CSV."
    )

    st.caption(
        "Weather risk is calculated from the SQLite database."
    )


# ============================================================
# ROUTE DASHBOARD
# ============================================================

if page == "Route Dashboard":

    st.header(
        "Global Shipping Route Dashboard"
    )

    # Only ports with outgoing routes are shown as origins.
    # Destination-only ports such as Kandla will not appear here.

    port_names = sorted(
        ROUTES["origin_name"].dropna().astype(str).unique().tolist()
    )

    if not port_names:

        st.error(
            "No origin ports were found in the route dataset."
        )

        st.stop()

    left, right = st.columns(2)

    with left:

        default_origin_index = (
            port_names.index("kharg island")
            if "kharg island" in port_names
            else 0
        )

        origin = st.selectbox(
            "Origin port",
            port_names,
            index=default_origin_index,
            format_func=display_port,
            key="dashboard_origin",
        )

    destination_options = sorted(
        ROUTES.loc[
            ROUTES["origin_name"] == origin,
            "destination_name",
        ].dropna().astype(str).unique().tolist()
    )

    if not destination_options:

        st.warning(
            "No destinations are listed for this origin port."
        )

        st.stop()

    with right:

        default_destination = (
            "mumbai"
            if "mumbai" in destination_options
            else destination_options[0]
        )

        destination = st.selectbox(
            "Destination port",
            destination_options,
            index=destination_options.index(default_destination),
            format_func=display_port,
            key="dashboard_destination",
        )

    options = get_route_options(
        origin,
        destination,
    )

    if options.empty:

        st.warning(
            "No route is listed for this port pair."
        )

        st.stop()

    route_ids = options["route_id"].astype(int).tolist()

    route_labels = {
        int(row.route_id): (
            f"{str(row.route_type).title()} route "
            f"· {float(row.distance_km):,.1f} km"
        )
        for row in options.itertuples()
    }

    selected_route_id = st.selectbox(
        "Select route",
        route_ids,
        format_func=lambda route_id: route_labels[route_id],
        key="dashboard_selected_route",
    )

    selected = options[
        options["route_id"] == selected_route_id
    ].iloc[0]

    origin_match = PORTS[
        PORTS["port_id"] == int(
            selected["origin_port_id"]
        )
    ]

    destination_match = PORTS[
        PORTS["port_id"] == int(
            selected["dest_port_id"]
        )
    ]

    if origin_match.empty or destination_match.empty:

        st.error(
            "Origin or destination port coordinates are missing."
        )

        st.stop()

    origin_port = origin_match.iloc[0]
    destination_port = destination_match.iloc[0]

    point_count = len(
        route_waypoints(selected_route_id)
    )

    st.subheader(
        "Selected Route"
    )

    st.write(
        f"**{display_port(origin)} → "
        f"{display_port(destination)}** "
        f"· {str(selected['route_type']).title()} route"
    )

    metric_cols = st.columns(3)

    metric_cols[0].metric(
        "Route Distance",
        f'{selected["distance_km"]:,.1f} km',
    )

    metric_cols[1].metric(
        "Route ID",
        str(selected_route_id),
    )

    metric_cols[2].metric(
        "Waypoints Available",
        f"{point_count:,}",
    )

    note = str(
        selected.get("note", "")
    ).strip()

    if note and note.lower() != "nan":

        st.caption(
            f"Route note: {note}"
        )

    # ROUTE MAP

    st.subheader(
        "Maritime Route Map"
    )

    build_route_map(
        selected,
        origin_port,
        destination_port,
    )

    # WEATHER RISK INTELLIGENCE

    render_route_risk(
        selected_route_id
    )

    # ROUTE COMPARISON

    st.subheader(
        "Routes for This Port Pair"
    )

    comparison = options.copy()

    comparison["Map geometry"] = comparison[
        "route_id"
    ].apply(
        lambda route_id: (
            "Available"
            if len(route_waypoints(route_id)) >= 2
            else "Not supplied"
        )
    )

    comparison = comparison.rename(
        columns={
            "route_id": "Route ID",
            "route_type": "Route type",
            "distance_km": "Distance (km)",
            "note": "Route note",
        }
    )

    st.dataframe(
        comparison[
            [
                "Route ID",
                "Route type",
                "Distance (km)",
                "Map geometry",
                "Route note",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )

    st.caption(
        "Only the selected route is drawn. The map uses ordered "
        "latitude/longitude waypoints and does not connect ports "
        "with an artificial straight line."
    )


# ============================================================
# ECONOMIC SIMULATOR PAGE
# ============================================================

elif page == "Economic Decision Simulator":

    render_economic_simulator()

elif page == "Integrated Route Optimizer":

    render_integrated_optimizer()


# ============================================================
# FOOTER
# ============================================================

st.divider()

st.caption(
    "CrudeCompass · Route distance and geometry come from the "
    "supplied CSV datasets. Weather risk is calculated using "
    "stored SQLite weather records. Economic simulator risks "
    "and transit-time values remain user-entered assumptions."
)
