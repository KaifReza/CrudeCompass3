import csv
import json
import subprocess
import requests
import sqlite3
from pathlib import Path

import streamlit as st
import pydeck as pdk

from economic_engine import compare_decisions, get_best_decision
from stat_weather_data import save_weather_to_database


# =====================================================
# DATABASE-BACKED SHIPPING DATA HELPERS
# =====================================================

DB_PATH = Path(__file__).with_name("sample.db")

@st.cache_data(ttl=300)
def load_database_routes():
    """Load the route catalogue from the supplied SQLite database."""
    if not DB_PATH.exists():
        return []
    with sqlite3.connect(DB_PATH) as connection:
        rows = connection.execute(
            """
            SELECT route_id, name, total_waypoints, total_distance_km
            FROM total_waypoints_per_route
            ORDER BY route_id
            """
        ).fetchall()
    return rows

@st.cache_data(ttl=300)
def load_route_geometry(route_id):
    """Return the actual ordered waypoint geometry for one database route."""
    with sqlite3.connect(DB_PATH) as connection:
        rows = connection.execute(
            """
            SELECT point_id, seq, lat, lon, cum_km
            FROM seeding_waypoints
            WHERE route_id = ?
            ORDER BY seq
            """,
            (int(route_id),)
        ).fetchall()
    return rows

@st.cache_data(ttl=300)
def load_route_weather(route_id):
    """Return stored weather joined to the matching route waypoint."""
    with sqlite3.connect(DB_PATH) as connection:
        rows = connection.execute(
            """
            SELECT w.point_id, p.seq, p.lat, p.lon, p.cum_km,
                   w.timestamp, w.wave_height_m, w.wave_period_s,
                   w.ocean_current_speed_kmph,
                   w.ocean_current_direction_deg, w.visibility_m
            FROM waypoint_weather AS w
            JOIN seeding_waypoints AS p ON p.point_id = w.point_id
            WHERE p.route_id = ?
            ORDER BY w.timestamp DESC, p.seq
            """,
            (int(route_id),)
        ).fetchall()
    return rows


# =====================================================
# PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="CrudeCompass",
    page_icon="🛢️",
    layout="wide"
)

# =====================================================
# CUSTOM UI DESIGN
# =====================================================

st.markdown("""
<style>

/* ===== MAIN BACKGROUND ===== */

.stApp,
[data-testid="stAppViewContainer"],
[data-testid="stMain"],
[data-testid="stMainBlockContainer"],
[data-testid="stMainBlockContainer"] > div {
    background-color: #AFC5D6 !important;
}

[data-testid="stHeader"] {
    background-color: #AFC5D6 !important;
}

/* ===== SIDEBAR ===== */

[data-testid="stSidebar"],
[data-testid="stSidebar"] > div,
[data-testid="stSidebarContent"] {
    background-color: #102A43 !important;
}

[data-testid="stSidebar"] * {
    color: #F0F5F9 !important;
}

/* ===== HEADINGS ===== */

h1,
[data-testid="stHeading"] h1 {
    color: #102A43 !important;
    font-weight: 800 !important;
}

h2,
[data-testid="stHeading"] h2 {
    color: #102A43 !important;
    font-size: 23px !important;
    font-weight: 800 !important;
    padding: 12px 16px !important;
    background: rgba(255,255,255,0.55) !important;
    border-left: 5px solid #087E8B !important;
    border-radius: 7px !important;
    margin-top: 22px !important;
    margin-bottom: 16px !important;
}

h3,
[data-testid="stHeading"] h3 {
    color: #087E8B !important;
    font-weight: 700 !important;
}

/* ===== TEXT ===== */

[data-testid="stMain"] p,
[data-testid="stMain"] label {
    color: #334E68 !important;
}

hr {
    border-color: #C8D8E3 !important;
}

/* ===== METRIC CARDS ===== */

[data-testid="stMetric"] {
    background: #FFFFFF !important;
    border: 1px solid #DCE6ED !important;
    border-left: 4px solid #087E8B !important;
    padding: 16px !important;
    border-radius: 10px !important;
    box-shadow: 0 2px 7px rgba(16,42,67,0.06) !important;
}

[data-testid="stMetricValue"] {
    color: #102A43 !important;
    font-weight: 750 !important;
}

[data-testid="stMetricLabel"] {
    color: #627D98 !important;
}

/* ===== BUTTONS ===== */

/* PRIMARY BUTTONS */
button[kind="primary"],
[data-testid="stBaseButton-primary"] {
    background-color: #087E8B !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 8px !important;
    font-weight: 700 !important;
    min-height: 42px !important;
    opacity: 1 !important;
}

button[kind="primary"] *,
[data-testid="stBaseButton-primary"] * {
    color: #FFFFFF !important;
    fill: #FFFFFF !important;
    opacity: 1 !important;
}

button[kind="primary"]:hover,
[data-testid="stBaseButton-primary"]:hover {
    background-color: #065F6B !important;
}

/* ===== INPUTS ===== */

[data-testid="stNumberInput"] input,
[data-testid="stTextInput"] input {
    background: #FFFFFF !important;
    border-radius: 7px !important;
}

[data-testid="stSelectbox"] {
    border-radius: 7px !important;
}

/* ===== EXPANDERS ===== */

[data-testid="stExpander"] {
    background: #FFFFFF !important;
    border: 1px solid #DCE6ED !important;
    border-radius: 9px !important;
}

/* ===== ALERTS ===== */

[data-testid="stAlert"] {
    border-radius: 9px !important;
}

/* ===== TABLES ===== */

[data-testid="stDataFrame"] {
    border: 1px solid #DCE6ED !important;
    border-radius: 9px !important;
}

/* ===== LINKS ===== */

a {
    color: #087E8B !important;
    font-weight: 600 !important;
}

/* ===== CAPTIONS ===== */

[data-testid="stCaptionContainer"] {
    color: #627D98 !important;
}

</style>
""", unsafe_allow_html=True)


# =====================================================
# CRUDECOMPASS HEADER
# =====================================================

st.html("""
<div style="
    background: linear-gradient(120deg, #102A43, #163A56);
    padding: 28px 32px;
    border-radius: 14px;
    border-left: 6px solid #20B2AA;
    margin-bottom: 28px;
">

    <div style="
        color: #8FE3DF;
        font-size: 12px;
        font-weight: 700;
        letter-spacing: 2px;
        margin-bottom: 10px;
    ">
        MARITIME INTELLIGENCE PLATFORM
    </div>

    <div style="
        color: #FFFFFF;
        font-size: 36px;
        font-weight: 800;
        margin-bottom: 8px;
    ">
        CrudeCompass
    </div>

    <div style="
        color: #8FE3DF;
        font-size: 19px;
        font-weight: 600;
        margin-bottom: 10px;
    ">
        Oil Shipping Route Optimizer & Economic Decision Platform
    </div>

    <div style="
        color: #D9E6F2;
        font-size: 14px;
    ">
        Intelligent route planning, maritime risk assessment
        and economic decision support.
    </div>

</div>
""")

# =====================================================
# LOAD SHIPPING NETWORK
# =====================================================

csv_path = Path(__file__).with_name("shipping_network.csv")

if not csv_path.exists():
    st.error("shipping_network.csv was not found beside app.py.")
    st.stop()

cities = set()

try:
    with open(csv_path, "r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        required_columns = {"source", "destination"}
        if not reader.fieldnames or not required_columns.issubset(reader.fieldnames):
            st.error(
                "shipping_network.csv must contain 'source' and "
                "'destination' columns."
            )
            st.stop()

        for row in reader:
            source_city = (row.get("source") or "").strip()
            destination_city = (row.get("destination") or "").strip()

            if source_city:
                cities.add(source_city)
            if destination_city:
                cities.add(destination_city)

except (OSError, csv.Error) as error:
    st.error(f"Could not read shipping_network.csv: {error}")
    st.stop()

cities = sorted(cities)

if len(cities) < 2:
    st.error("The shipping network must contain at least two valid cities.")
    st.stop()


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def calculate_route_risk(segment_risks):
    """Combine independent segment risks into an overall route risk."""
    survival_probability = 1.0

    for risk in segment_risks:
        survival_probability *= (1 - float(risk) / 100)

    return (1 - survival_probability) * 100


def classify_risk(risk):
    if risk < 2:
        return "Low", "🟢"
    elif risk <= 5:
        return "Moderate", "🟡"
    return "High", "🔴"


def display_route_details(route, show_transport_cost=True):
    """Display the metrics and segment risks for one C++ route result."""

    st.write("**Path:**", " → ".join(route["path"]))

    metric_columns = st.columns(4 if show_transport_cost else 3)

    metric_columns[0].metric("Distance", f'{route["distance"]} km')
    metric_columns[1].metric("Time", f'{route["time"]} hr')
    metric_columns[2].metric("Risk", f'{float(route["risk"]):.2f}%')

    if show_transport_cost:
        metric_columns[3].metric(
            "Transport Cost",
            f'${float(route["transportCost"]):,.2f}'
        )

    risk_level, risk_icon = classify_risk(float(route["risk"]))
    st.write(f"**Risk assessment:** {risk_icon} {risk_level} risk")

    with st.expander("View segment-wise risk breakdown"):
        segment_risks = route.get("segmentRisks", [])

        if not segment_risks:
            st.info("No segment-wise risk data was returned.")
        else:
            for index, risk in enumerate(segment_risks):
                if index + 1 < len(route["path"]):
                    start = route["path"][index]
                    end = route["path"][index + 1]
                    st.write(f"**{start} → {end}:** {float(risk):.2f}% risk")

            combined_risk = calculate_route_risk(segment_risks)
            st.write(f"**Combined route risk:** {combined_risk:.2f}%")

# =====================================================
# GEOPOLITICAL NEWS FETCHING
# =====================================================

@st.cache_data(ttl=600)
def fetch_geopolitical_news():

    api_url = "https://api.gdeltproject.org/api/v2/doc/doc"

    search_query = (
        '("oil shipping" OR "maritime security" OR '
        '"shipping disruption" OR "oil sanctions" OR '
        '"Red Sea" OR "Strait of Hormuz")'
    )

    parameters = {
        "query": search_query,
        "mode": "ArtList",
        "format": "json",
        "maxrecords": 10,
        "timespan": "7d",
        "sort": "DateDesc"
    }

    response = requests.get(
        api_url,
        params=parameters,
        timeout=20
    )

    if response.status_code == 429:
       return None

    response.raise_for_status()

    if "json" not in response.headers.get("Content-Type", "").lower():
        raise ValueError("The news service did not return JSON data.")

    news_data = response.json()

    return news_data.get("articles", [])

# =====================================================
# GEOSPATIAL MAP FUNCTION
# =====================================================

def display_shipping_map(routes):

    st.subheader("🌍 Global Shipping Intelligence Map")

    # Coordinates: [longitude, latitude]
    port_coordinates = {
        "Mumbai": [72.8777, 19.0760],
        "Chennai": [80.2707, 13.0827],
        "Kolkata": [88.3639, 22.5726],
        "Singapore": [103.8198, 1.3521],
        "Dubai": [55.2708, 25.2048],
        "Rotterdam": [4.4777, 51.9244]
    }

    # -------------------------------------------------
    # PORT MARKERS AND LABELS
    # -------------------------------------------------

    port_data = []

    for city, coordinates in port_coordinates.items():

        port_data.append({
            "name": city,
            "coordinates": coordinates
        })

    # -------------------------------------------------
    # ROUTE SELECTION
    # -------------------------------------------------

    route_labels = [
        (
            f'{route.get("type", "Route")} — '
            f'{" → ".join(route["path"])}'
        )
        for route in routes
    ]

    selected_label = st.selectbox(
        "Highlight a shipping route",
        route_labels,
        key="map_route_selection"
    )

    selected_index = route_labels.index(selected_label)

    selected_route = routes[selected_index]

    # -------------------------------------------------
    # PREPARE ROUTE DATA
    # -------------------------------------------------

    route_data_map = []

    for index, route in enumerate(routes):

        route_coordinates = []

        for city in route["path"]:

            if city in port_coordinates:
                route_coordinates.append(port_coordinates[city])

        if len(route_coordinates) < 2:
            continue

        risk = float(route["risk"])

        # Risk-based colours.
        if risk < 2:
            risk_color = [0, 220, 100]

        elif risk <= 5:
            risk_color = [255, 165, 0]

        else:
            risk_color = [255, 65, 65]

        is_selected = index == selected_index

        route_data_map.append({
            "path": route_coordinates,
            "route_type": route.get("type", "Route"),
            "risk": risk,
            "color": risk_color,
            "width": 6500 if is_selected else 3000,
            "selected": is_selected
        })

    if not route_data_map:

        st.warning("No mappable shipping routes were found.")
        return

    # -------------------------------------------------
    # PORT MARKER LAYER
    # -------------------------------------------------

    port_layer = pdk.Layer(
        "ScatterplotLayer",
        data=port_data,
        get_position="coordinates",
        get_radius=70000,
        get_fill_color=[255, 190, 0],
        get_line_color=[255, 255, 255],
        line_width_min_pixels=2,
        stroked=True,
        pickable=True
    )

    # -------------------------------------------------
    # PORT LABEL LAYER
    # -------------------------------------------------

    label_layer = pdk.Layer(
        "TextLayer",
        data=port_data,
        get_position="coordinates",
        get_text="name",
        get_size=20,
        get_color=[255, 255, 255],
        get_alignment_baseline="bottom",
        get_pixel_offset=[0, -15],
        font_family="Arial",
        font_weight="bold",
        pickable=True
    )

    # -------------------------------------------------
    # SHIPPING ROUTE LAYER
    # -------------------------------------------------

    route_layer = pdk.Layer(
        "PathLayer",
        data=route_data_map,
        get_path="path",
        get_color="color",
        get_width="width",
        width_min_pixels=3,
        pickable=True,
        auto_highlight=True
    )

    # -------------------------------------------------
    # MAP VIEW
    # -------------------------------------------------

    view_state = pdk.ViewState(
        latitude=25,
        longitude=65,
        zoom=2.2,
        pitch=0
    )

    deck = pdk.Deck(
        layers=[
            route_layer,
            port_layer,
            label_layer
        ],
        initial_view_state=view_state,
        tooltip={
            "html": (
                "<b>{route_type}</b>"
                "<br/>Risk: {risk}%"
                "<br/>{name}"
            ),
            "style": {
                "backgroundColor": "#222222",
                "color": "white"
            }
        }
    )

    st.pydeck_chart(
        deck,
        use_container_width=True
    )

    # -------------------------------------------------
    # MAP LEGEND
    # -------------------------------------------------

    st.markdown("### Map Legend")

    legend_col1, legend_col2, legend_col3 = st.columns(3)

    with legend_col1:
        st.markdown("🟢 **Low risk**")
        st.caption("Below 2%")

    with legend_col2:
        st.markdown("🟠 **Moderate risk**")
        st.caption("2% to 5%")

    with legend_col3:
        st.markdown("🔴 **High risk**")
        st.caption("Above 5%")

    st.info(
        f"Selected route: {selected_route.get('type', 'Route')} | "
        f"Estimated risk: {float(selected_route['risk']):.2f}%"
    )

    st.caption(
        "The selected route is displayed with a thicker line. "
        "Route colours represent the estimated risk returned by "
        "the C++ optimizer."
    )

# =====================================================
# SECTION 1 — SHIPPING ROUTE OPTIMIZER
# =====================================================

st.header("1. Shipping Route Optimizer")

source_col, destination_col = st.columns(2)

with source_col:
    source = st.selectbox("Source", cities, key="route_source")

with destination_col:
    destination_options = [city for city in cities if city != source]
    destination = st.selectbox(
        "Destination",
        destination_options,
        key="route_destination"
    )

blocked_text = st.text_area(
    "Blocked connections (one per line)",
    placeholder="Mumbai Chennai\nKolkata Singapore",
    help=(
        "Enter one directed connection per line, using the exact city names "
        "from the network."
    )
)

if st.button("Calculate Routes", type="primary", key="calculate_routes"):

    # Clear old results so failed searches cannot leave stale routes available.
    st.session_state.pop("route_data", None)
    st.session_state.pop("economic_results", None)
    st.session_state.pop("wait_route_choice", None)
    st.session_state.pop("reroute_route_choice", None)

    if source == destination:
        st.error("Source and destination must be different.")
    else:
        blocked_paths = []
        invalid_lines = []

        for line_number, line in enumerate(blocked_text.splitlines(), start=1):
            if not line.strip():
                continue

            parts = line.split()

            if len(parts) != 2:
                invalid_lines.append(
                    f"Line {line_number}: '{line}' must contain exactly "
                    "two city names separated by a space."
                )
                continue

            from_city, to_city = parts

            if from_city not in cities or to_city not in cities:
                invalid_lines.append(
                    f"Line {line_number}: '{line}' contains a city "
                    "that is not in shipping_network.csv."
                )
                continue

            blocked_paths.append((from_city, to_city))

        if invalid_lines:
            for message in invalid_lines:
                st.error(message)
        else:
            input_data = (
                f"{source} {destination}\n"
                f"{len(blocked_paths)}\n"
            )

            for from_city, to_city in blocked_paths:
                input_data += f"{from_city} {to_city}\n"

            exe_path = Path(__file__).with_name("graph.exe")

            if not exe_path.exists():
                st.error("graph.exe was not found. Compile graph.cpp first.")
            else:
                try:
                    result = subprocess.run(
                        [str(exe_path)],
                        input=input_data,
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=30,
                        cwd=str(Path(__file__).parent)
                    )

                    if result.returncode != 0:
                        st.error("The C++ route optimizer returned an error.")
                        st.code(result.stderr or result.stdout or "No error details.")
                    else:
                        marker = "@@JSON@@"

                        if marker not in result.stdout:
                            st.error("JSON output was not found in the C++ response.")
                            st.code(result.stdout or "The C++ program returned no output.")
                        else:
                            json_output = result.stdout.split(marker, 1)[1].strip()
                            route_result = json.loads(json_output)

                            if "routes" not in route_result:
                                st.error("The C++ response is missing the 'routes' field.")
                            else:
                                st.session_state["route_data"] = route_result
                                st.success("Route calculation completed!")

                except subprocess.TimeoutExpired:
                    st.error("The route optimizer took too long and was stopped.")
                except json.JSONDecodeError as error:
                    st.error(f"Could not parse the C++ JSON response: {error}")
                except OSError as error:
                    st.error(f"Could not execute graph.exe: {error}")
                except Exception as error:
                    st.error(f"Unexpected route calculation error: {error}")


# Display the most recently calculated route results.
route_data = st.session_state.get("route_data")

if route_data is not None:
    routes = route_data.get("routes", [])

    # Display the interactive shipping map.
    if routes:
        display_shipping_map(routes)

    st.subheader("Available Routes")

    if not routes:
        st.warning("No valid shipping route exists for the selected conditions.")
    else:
        for route in routes:
            route_type = route.get("type", "Unnamed")
            with st.expander(f"{route_type} Route", expanded=True):
                display_route_details(route)

    best_route = route_data.get("bestOverall")

    st.subheader("Best Overall Route Recommendation")

    if best_route is not None:
        st.success("Recommended route")
        st.subheader(" → ".join(best_route["path"]))

        best_columns = st.columns(4)
        best_columns[0].metric("Distance", f'{best_route["distance"]} km')
        best_columns[1].metric("Time", f'{best_route["time"]} hr')
        best_columns[2].metric(
            "Risk",
            f'{float(best_route["risk"]):.2f}%'
        )
        best_columns[3].metric(
            "Score",
            f'{float(best_route["score"]):.0f}/100'
        )

        risk_level, risk_icon = classify_risk(float(best_route["risk"]))
        st.info(
            f"{risk_icon} {risk_level} risk — "
            f"calculated route risk: {float(best_route['risk']):.2f}%"
        )

        with st.expander("View recommended route risk breakdown"):
            segment_risks = best_route.get("segmentRisks", [])

            for index, risk in enumerate(segment_risks):
                if index + 1 < len(best_route["path"]):
                    start = best_route["path"][index]
                    end = best_route["path"][index + 1]
                    st.write(f"**{start} → {end}:** {float(risk):.2f}% risk")

            if segment_risks:
                combined_risk = calculate_route_risk(segment_risks)
                st.write(f"**Combined route risk:** {combined_risk:.2f}%")
    else:
        st.warning("No overall recommended route is available.")

# =====================================================
# SECTION 2 — DATABASE-BACKED SHIPPING ROUTES & WEATHER
# =====================================================

st.divider()
st.header("2. Real Shipping Routes & Stored Weather Database")
st.write(
    "Explore the supplied route catalogue, actual waypoint geometry and "
    "weather records stored in sample.db. This database view is separate "
    "from the small C++ candidate network above."
)

if not DB_PATH.exists():
    st.error("sample.db was not found beside app.py. Place the supplied database in this folder.")
else:
    try:
        db_routes = load_database_routes()
        if not db_routes:
            st.warning("No route catalogue records were found in sample.db.")
        else:
            route_lookup = {
                f"{row[0]} — {row[1]}": row
                for row in db_routes
            }
            chosen_db_label = st.selectbox(
                "Choose a database shipping route",
                list(route_lookup.keys()),
                key="database_route_choice"
            )
            chosen_db_route = route_lookup[chosen_db_label]
            db_route_id, db_route_name, db_waypoint_count, db_distance = chosen_db_route

            info_cols = st.columns(3)
            info_cols[0].metric("Route ID", str(db_route_id))
            info_cols[1].metric("Catalogue waypoints", str(db_waypoint_count or 0))
            info_cols[2].metric(
                "Recorded route distance",
                f"{db_distance:,.1f} km" if db_distance is not None else "Not available"
            )

            geometry = load_route_geometry(db_route_id)
            weather_rows = load_route_weather(db_route_id)

            if not geometry:
                st.warning(
                    "This route has no waypoint geometry in the database, "
                    "so a route map cannot be drawn for it. No coordinates have been estimated."
                )
            else:
                route_path = [[float(row[3]), float(row[2])] for row in geometry]
                center_lat = sum(point[1] for point in route_path) / len(route_path)
                center_lon = sum(point[0] for point in route_path) / len(route_path)

                path_layer = pdk.Layer(
                    "PathLayer",
                    data=[{"path": route_path}],
                    get_path="path",
                    get_color=[35, 130, 220],
                    get_width=4,
                    width_min_pixels=3,
                    pickable=True
                )
                start_end_layer = pdk.Layer(
                    "ScatterplotLayer",
                    data=[
                        {"position": route_path[0], "label": "Start"},
                        {"position": route_path[-1], "label": "End"}
                    ],
                    get_position="position",
                    get_radius=35000,
                    get_fill_color=[245, 170, 40],
                    get_line_color=[255, 255, 255],
                    line_width_min_pixels=1,
                    stroked=True,
                    pickable=True
                )
                st.subheader("Actual route waypoint map")
                st.pydeck_chart(
                    pdk.Deck(
                        layers=[path_layer, start_end_layer],
                        initial_view_state=pdk.ViewState(
                            latitude=center_lat,
                            longitude=center_lon,
                            zoom=2.5,
                            pitch=0
                        ),
                        tooltip={"text": "{label}"}
                    ),
                    use_container_width=True
                )
                st.caption(
                    f"Map uses {len(geometry):,} ordered waypoint coordinates from "
                    "seeding_waypoints. It is not the C++ demo network."
                )

            st.subheader("Waypoint data")
            if geometry:
                waypoint_rows = [
                    {
                        "Sequence": row[1],
                        "Latitude": row[2],
                        "Longitude": row[3],
                        "Cumulative distance (km)": row[4]
                    }
                    for row in geometry
                ]
                st.dataframe(waypoint_rows, use_container_width=True, hide_index=True)

            st.subheader("Weather records for this route")
            if st.button(
                "Fetch latest weather forecast for this route",
                key="fetch_database_route_weather"
            ):
                with st.spinner("Requesting marine and visibility forecasts for route waypoints..."):
                    try:
                        rows_upserted = save_weather_to_database(
                            route_id=int(db_route_id),
                            db_path=str(DB_PATH)
                        )
                        load_route_weather.clear()
                        weather_rows = load_route_weather(db_route_id)
                        st.success(f"Weather refresh finished. {rows_upserted:,} records were inserted or updated.")
                    except requests.RequestException as error:
                        st.error(f"Weather provider request failed: {error}")
                    except (sqlite3.Error, ValueError, KeyError) as error:
                        st.error(f"Could not update the route weather database: {error}")
                    except Exception as error:
                        st.error(f"Unexpected weather update error: {error}")

            st.caption(
                "Forecast refresh is manual: the app does not call the weather APIs on every rerun. "
                "The refresh writes returned forecast records into waypoint_weather in sample.db."
            )

            if not weather_rows:
                st.info("No stored weather records are linked to this route in sample.db. Use the button above to request a forecast.")
            else:
                timestamps = sorted({row[5] for row in weather_rows}, reverse=True)
                selected_weather_time = st.selectbox(
                    "Select a stored weather timestamp",
                    timestamps,
                    key="database_weather_timestamp"
                )
                selected_weather = [row for row in weather_rows if row[5] == selected_weather_time]

                weather_cols = st.columns(4)
                wave_values = [row[6] for row in selected_weather if row[6] is not None]
                visibility_values = [row[10] for row in selected_weather if row[10] is not None]
                current_values = [row[8] for row in selected_weather if row[8] is not None]
                weather_cols[0].metric(
                    "Waypoints with weather",
                    str(len(selected_weather))
                )
                weather_cols[1].metric(
                    "Average wave height",
                    f"{sum(wave_values)/len(wave_values):.2f} m" if wave_values else "N/A"
                )
                weather_cols[2].metric(
                    "Average current speed",
                    f"{sum(current_values)/len(current_values):.2f} km/h" if current_values else "N/A"
                )
                weather_cols[3].metric(
                    "Average visibility",
                    f"{sum(visibility_values)/len(visibility_values):,.0f} m" if visibility_values else "N/A"
                )

                st.caption(
                    f"Stored database timestamp: {selected_weather_time}. "
                    "These are records already present in sample.db, not a live refresh."
                )

                weather_points = [
                    {
                        "position": [float(row[3]), float(row[2])],
                        "wave_height": row[6],
                        "visibility": row[10],
                        "point_id": row[0]
                    }
                    for row in selected_weather
                    if row[2] is not None and row[3] is not None
                ]
                if weather_points:
                    weather_layer = pdk.Layer(
                        "ScatterplotLayer",
                        data=weather_points,
                        get_position="position",
                        get_radius=18000,
                        get_fill_color=[235, 80, 65, 190],
                        get_line_color=[255, 255, 255],
                        line_width_min_pixels=1,
                        stroked=True,
                        pickable=True
                    )
                    st.pydeck_chart(
                        pdk.Deck(
                            layers=[path_layer, weather_layer],
                            initial_view_state=pdk.ViewState(
                                latitude=center_lat,
                                longitude=center_lon,
                                zoom=2.5,
                                pitch=0
                            ),
                            tooltip={
                                "html": "Point ID: {point_id}<br/>Wave height: {wave_height} m<br/>Visibility: {visibility} m"
                            }
                        ),
                        use_container_width=True
                    )

                weather_table = [
                    {
                        "Point ID": row[0],
                        "Waypoint sequence": row[1],
                        "Distance along route (km)": row[4],
                        "Wave height (m)": row[6],
                        "Wave period (s)": row[7],
                        "Current speed (km/h)": row[8],
                        "Current direction (°)": row[9],
                        "Visibility (m)": row[10]
                    }
                    for row in selected_weather
                ]
                st.dataframe(weather_table, use_container_width=True, hide_index=True)

                st.caption(
                    f"Database coverage for this route: {len(weather_rows):,} weather rows "
                    f"across {len({row[0] for row in weather_rows}):,} waypoint locations."
                )
    except sqlite3.Error as error:
        st.error(f"Could not read sample.db: {error}")

# =====================================================
# SECTION 2 — ECONOMIC DECISION SIMULATOR
# =====================================================

st.divider()
st.header("3. Risk-Adjusted Economic Decision Simulator")

st.write(
    "Compare waiting, rerouting and switching suppliers using estimated "
    "landed cost, route risk and disruption impact."
)

st.info(
    "All economic rates and assumptions are configurable demonstration "
    "values. They are not live freight rates, insurance quotes or market data."
)


# -----------------------------------------------------
# A. Main shipment inputs
# -----------------------------------------------------

st.markdown("### Shipment Information")

input_col1, input_col2, input_col3 = st.columns(3)

with input_col1:
    crude_price = st.number_input(
        "Crude price per barrel (USD)",
        min_value=0.0,
        value=75.0,
        step=1.0,
        key="crude_price_input"
    )

with input_col2:
    barrels = st.number_input(
        "Shipment volume (barrels)",
        min_value=1,
        value=100000,
        step=10000,
        key="barrels_input"
    )

with input_col3:
    disruption_impact = st.number_input(
        "Estimated disruption impact (USD)",
        min_value=0.0,
        value=500000.0,
        step=50000.0,
        key="disruption_impact_input"
    )


# -----------------------------------------------------
# B. Configurable economic assumptions
# -----------------------------------------------------

st.markdown("### Additional Economic Assumptions")
st.caption(
    "Adjust these assumptions to test how changes in shipping and "
    "operational costs affect the recommended decision."
)

assumption_col1, assumption_col2 = st.columns(2)

with assumption_col1:
    freight_rate = st.number_input(
        "Freight rate (USD per barrel-km)",
        min_value=0.0,
        value=0.001,
        step=0.0001,
        format="%.4f",
        key="freight_rate_input"
    )

    insurance_rate_percent = st.number_input(
        "Base insurance rate (%)",
        min_value=0.0,
        value=0.15,
        step=0.01,
        format="%.3f",
        key="insurance_rate_input"
    )

    risk_loading_factor = st.number_input(
        "Insurance risk loading factor",
        min_value=0.0,
        value=3.0,
        step=0.5,
        key="risk_loading_input",
        help=(
            "Controls how strongly route risk increases the estimated "
            "insurance cost."
        )
    )

    other_charge_per_barrel = st.number_input(
        "Other operational charges (USD per barrel)",
        min_value=0.0,
        value=0.50,
        step=0.10,
        key="other_charge_input"
    )

with assumption_col2:
    daily_delay_cost = st.number_input(
        "Daily delay cost (USD)",
        min_value=0.0,
        value=50000.0,
        step=5000.0,
        key="daily_delay_cost_input"
    )

    supplier_price_premium = st.number_input(
        "Alternative supplier premium (USD per barrel)",
        min_value=0.0,
        value=4.0,
        step=0.5,
        key="supplier_premium_input"
    )

    switch_supplier_distance = st.number_input(
        "Alternative supplier route distance (km)",
        min_value=1.0,
        value=2000.0,
        step=100.0,
        key="switch_supplier_distance_input"
    )

    switch_supplier_time = st.number_input(
        "Alternative supplier transit time (hours)",
        min_value=1.0,
        value=60.0,
        step=1.0,
        key="switch_supplier_time_input"
    )


# -----------------------------------------------------
# C. Scenario delay assumptions
# -----------------------------------------------------

st.markdown("### Estimated Scenario Delays")

delay_col1, delay_col2, delay_col3 = st.columns(3)

with delay_col1:
    wait_delay_hours = st.number_input(
        "Wait scenario delay (hours)",
        min_value=0.0,
        value=48.0,
        step=4.0,
        key="wait_delay_input"
    )

with delay_col2:
    reroute_delay_hours = st.number_input(
        "Reroute scenario delay (hours)",
        min_value=0.0,
        value=12.0,
        step=2.0,
        key="reroute_delay_input"
    )

with delay_col3:
    switch_delay_hours = st.number_input(
        "Switch supplier delay (hours)",
        min_value=0.0,
        value=8.0,
        step=2.0,
        key="switch_delay_input"
    )

# =====================================================
# D. ROUTE RISK INTEGRATION
# =====================================================

st.markdown("### Route Risk Inputs")
route_source = st.radio(
    "Choose the route source for this economic comparison",
    ["C++ candidate network", "Real database route catalogue"],
    horizontal=True,
    key="economic_route_source"
)

route_data = st.session_state.get("route_data")
available_routes = route_data.get("routes", []) if route_data else []
routes_calculated = route_data is not None

reroute_available = False
route_status = "not_calculated"
wait_route = None
reroute_route = None
wait_db_route = None
reroute_db_route = None

if route_source == "C++ candidate network":
    if routes_calculated and available_routes:
        route_status = "available"

        route_options = {
            (
                f'{route["type"]} — {" → ".join(route["path"])} '
                f'({float(route["risk"]):.2f}%)'
            ): route
            for route in available_routes
        }

        st.caption(
            "Wait and Reroute risks, distances and transit times are taken "
            "from the C++ candidate network optimizer."
        )
        wait_label = st.selectbox(
            "Current route (Wait option)", list(route_options.keys()),
            key="wait_route_choice"
        )
        wait_route = route_options[wait_label]

        reroute_options = {
            label: route for label, route in route_options.items()
            if route["path"] != wait_route["path"]
        }
        if reroute_options:
            reroute_available = True
            reroute_label = st.selectbox(
                "Alternative route (Reroute option)", list(reroute_options.keys()),
                key="reroute_route_choice"
            )
            reroute_route = reroute_options[reroute_label]
        else:
            st.warning(
                "Reroute is unavailable because the optimizer found no "
                "different alternative path. The Reroute decision will be excluded."
            )

        wait_risk = float(wait_route["risk"])
        reroute_risk = float(reroute_route["risk"]) if reroute_available else wait_risk
        st.write(f"**Wait route risk:** {wait_risk:.2f}%")
        if reroute_available:
            st.write(f"**Alternative route risk:** {reroute_risk:.2f}%")

    elif not routes_calculated:
        route_status = "not_calculated"
        reroute_available = True
        st.warning(
            "Calculate routes in Section 1 first. Until then, the economic "
            "simulator uses illustrative route risks and route metrics."
        )
        manual_col1, manual_col2, manual_col3 = st.columns(3)
        with manual_col1:
            wait_risk = st.number_input(
                "Wait route risk (%)", min_value=0.0, max_value=100.0,
                value=4.94, step=0.25, key="manual_wait_risk"
            )
        with manual_col2:
            reroute_risk = st.number_input(
                "Reroute risk (%)", min_value=0.0, max_value=100.0,
                value=1.99, step=0.25, key="manual_reroute_risk"
            )
        with manual_col3:
            switch_risk = st.number_input(
                "Switch supplier route risk (%)", min_value=0.0, max_value=100.0,
                value=2.50, step=0.25, key="manual_switch_risk"
            )
    else:
        route_status = "no_route"
        st.error(
            "No valid shipping route exists for the selected source, destination "
            "and blocked connections. Economic decisions cannot be calculated."
        )

    if route_status == "available":
        switch_risk = st.number_input(
            "Switch supplier route risk (%)", min_value=0.0, max_value=100.0,
            value=2.50, step=0.25, key="switch_supplier_risk"
        )

else:
    # Use only catalogue routes that have real waypoint geometry and distance.
    db_economic_routes = [
        row for row in load_database_routes()
        if row[2] and int(row[2]) > 1 and row[3] is not None and float(row[3]) > 0
    ] if DB_PATH.exists() else []

    if len(db_economic_routes) < 2:
        route_status = "no_database_alternatives"
        st.error(
            "The database needs at least two routes with recorded waypoint geometry "
            "and distance before a database-route comparison can be calculated."
        )
    else:
        route_status = "database"
        db_economic_options = {
            f'{row[0]} — {row[1]} ({float(row[3]):,.1f} km)': row
            for row in db_economic_routes
        }
        db_economic_labels = list(db_economic_options.keys())

        st.caption(
            "These choices use the route catalogue's recorded distance and waypoint "
            "geometry. The database does not contain a verified transit duration or "
            "a precomputed route-risk percentage."
        )
        wait_db_label = st.selectbox(
            "Current route (Wait option)", db_economic_labels,
            key="economic_db_wait_route"
        )
        wait_db_route = db_economic_options[wait_db_label]
        alternative_labels = [
            label for label in db_economic_labels
            if db_economic_options[label][0] != wait_db_route[0]
        ]
        reroute_db_label = st.selectbox(
            "Alternative database route (Reroute option)", alternative_labels,
            key="economic_db_reroute_route"
        )
        reroute_db_route = db_economic_options[reroute_db_label]
        reroute_available = True

        speed_knots = st.number_input(
            "Assumed average vessel speed (knots)",
            min_value=1.0, max_value=30.0, value=13.0, step=0.5,
            key="economic_db_speed_knots",
            help="Transit time is estimated from recorded route distance and this user-set speed. It is not a recorded database value."
        )
        speed_kmh = float(speed_knots) * 1.852
        wait_risk = st.number_input(
            "Wait route risk estimate (%)", min_value=0.0, max_value=100.0,
            value=5.0, step=0.25, key="economic_db_wait_risk",
            help="The route database does not supply a risk score. Enter an estimate from your risk assessment."
        )
        reroute_risk = st.number_input(
            "Alternative route risk estimate (%)", min_value=0.0, max_value=100.0,
            value=3.0, step=0.25, key="economic_db_reroute_risk",
            help="The route database does not supply a risk score. Enter an estimate from your risk assessment."
        )
        switch_risk = st.number_input(
            "Switch supplier route risk (%)", min_value=0.0, max_value=100.0,
            value=2.50, step=0.25, key="economic_db_switch_risk"
        )

        # Show stored weather context without pretending it is a live risk score.
        for label, selected_route in (("Wait route", wait_db_route), ("Alternative route", reroute_db_route)):
            weather_records = load_route_weather(int(selected_route[0]))
            with st.expander(f"Stored weather context — {label}: {selected_route[1]}"):
                if weather_records:
                    latest_timestamp = weather_records[0][5]
                    latest_rows = [row for row in weather_records if row[5] == latest_timestamp]
                    wave_values = [float(row[6]) for row in latest_rows if row[6] is not None]
                    visibility_values = [float(row[10]) for row in latest_rows if row[10] is not None]
                    m1, m2, m3 = st.columns(3)
                    m1.metric("Latest stored timestamp", latest_timestamp)
                    m2.metric("Waypoints with weather", f"{len({row[0] for row in weather_records}):,}")
                    m3.metric("Weather records", f"{len(weather_records):,}")
                    if wave_values:
                        st.write(f"Mean wave height at latest timestamp: {sum(wave_values) / len(wave_values):.2f} m")
                    if visibility_values:
                        st.write(f"Mean visibility at latest timestamp: {sum(visibility_values) / len(visibility_values):,.0f} m")
                    st.caption("Stored observations/forecasts are shown as context only; they are not automatically converted into the risk percentage above.")
                else:
                    st.info("No stored weather records are linked to this route.")

        st.write(f"**Wait route risk estimate:** {wait_risk:.2f}%")
        st.write(f"**Alternative route risk estimate:** {reroute_risk:.2f}%")

# =====================================================
# E. CALCULATE ECONOMIC DECISIONS
# =====================================================

if st.button(
    "Calculate Risk-Adjusted Decisions",
    type="primary",
    key="calculate_economic_decisions"
):

    if route_status in ("no_route", "no_database_alternatives"):

        st.error(
            "Cannot calculate economic decisions because no valid "
            "shipping route exists."
        )

    else:

        try:

            scenario_risks = {
                "Wait": float(wait_risk),
                "Reroute": float(reroute_risk),
                "Switch Supplier": float(switch_risk)
            }

            # Alternative supplier route is manually estimated.
            scenario_route_metrics = {
                "Switch Supplier": {
                    "distance_km": float(switch_supplier_distance),
                    "transit_time_hours": float(switch_supplier_time)
                }
            }

            # Use actual C++ route metrics whenever routes are available.
            if route_status == "available":

                scenario_route_metrics["Wait"] = {
                    "distance_km": float(wait_route["distance"]),
                    "transit_time_hours": float(wait_route["time"])
                }

                if reroute_available:

                    scenario_route_metrics["Reroute"] = {
                        "distance_km": float(reroute_route["distance"]),
                        "transit_time_hours": float(reroute_route["time"])
                    }

            # Database route distance is recorded; transit time is an estimate
            # calculated from the user's explicitly selected vessel speed.
            if route_status == "database":
                speed_kmh = float(speed_knots) * 1.852
                scenario_route_metrics["Wait"] = {
                    "distance_km": float(wait_db_route[3]),
                    "transit_time_hours": float(wait_db_route[3]) / speed_kmh
                }
                scenario_route_metrics["Reroute"] = {
                    "distance_km": float(reroute_db_route[3]),
                    "transit_time_hours": float(reroute_db_route[3]) / speed_kmh
                }

            scenario_delay_hours = {
                "Wait": float(wait_delay_hours),
                "Reroute": float(reroute_delay_hours),
                "Switch Supplier": float(switch_delay_hours)
            }

            results = compare_decisions(
                barrels=int(barrels),
                crude_price=float(crude_price),
                scenario_risks=scenario_risks,
                disruption_impact=float(disruption_impact),
                scenario_route_metrics=scenario_route_metrics,
                scenario_delay_hours=scenario_delay_hours,
                reroute_available=reroute_available,
                freight_rate_per_barrel_km=float(freight_rate),
                insurance_rate_percent=float(insurance_rate_percent),
                risk_loading_factor=float(risk_loading_factor),
                other_charge_per_barrel=float(other_charge_per_barrel),
                daily_delay_cost=float(daily_delay_cost),
                supplier_price_premium_per_barrel=float(supplier_price_premium)
            )

            if not results:

                st.error(
                    "The economic engine returned no available decisions."
                )

            else:

                st.success("Risk-adjusted comparison completed!")

                st.session_state["economic_results"] = results

        except (ValueError, KeyError, TypeError) as error:

            st.error(f"Could not calculate economic decisions: {error}")

        except Exception as error:

            st.error(f"Unexpected economic engine error: {error}")


# =====================================================
# F. DISPLAY ECONOMIC RESULTS
# =====================================================

results = st.session_state.get("economic_results")

if results:

    st.subheader("Decision Comparison")

    result_columns = st.columns(len(results))

    for column, (option, data) in zip(result_columns, results.items()):

        with column:

            st.markdown(f"#### {option}")

            st.metric(
                "Landed Cost / Barrel",
                f'${data["cost_per_barrel"]:,.2f}'
            )

            st.metric(
                "Risk-Adjusted / Barrel",
                f'${data["risk_adjusted_per_barrel"]:,.2f}'
            )

            st.write(f'**Route risk:** {data["risk"]:.2f}%')

            st.write(
                f'**Expected disruption cost:** '
                f'${data["expected_risk_cost"]:,.2f}'
            )

            st.caption(
                f'Distance: {data["distance_km"]:,.0f} km · '
                f'Transit time: {data["transit_time_hours"]:,.1f} hr'
            )


    # -------------------------------------------------
    # DETAILED COST BREAKDOWN
    # -------------------------------------------------

    st.subheader("Detailed Cost Breakdown")

    table_data = []

    for option, data in results.items():

        table_data.append({
            "Decision": option,
            "Distance (km)": data["distance_km"],
            "Transit Time (hr)": data["transit_time_hours"],
            "Route Risk (%)": data["risk"],
            "Crude Purchase": data["crude_purchase_cost"],
            "Freight": data["freight_cost"],
            "Insurance": data["insurance_cost"],
            "Other Charges": data["other_charges"],
            "Delay Cost": data["delay_cost"],
            "Landed Cost": data["total_cost"],
            "Expected Risk Cost": data["expected_risk_cost"],
            "Risk-Adjusted Total": data["risk_adjusted_total"],
            "Risk-Adjusted / Barrel": data["risk_adjusted_per_barrel"]
        })

    currency_columns = [
        "Crude Purchase",
        "Freight",
        "Insurance",
        "Other Charges",
        "Delay Cost",
        "Landed Cost",
        "Expected Risk Cost",
        "Risk-Adjusted Total",
        "Risk-Adjusted / Barrel"
    ]

    column_config = {
        column: st.column_config.NumberColumn(format="$%.2f")
        for column in currency_columns
    }

    column_config.update({
        "Distance (km)": st.column_config.NumberColumn(format="%.1f km"),
        "Transit Time (hr)": st.column_config.NumberColumn(format="%.1f hr"),
        "Route Risk (%)": st.column_config.NumberColumn(format="%.2f%%")
    })

    st.dataframe(
        table_data,
        use_container_width=True,
        hide_index=True,
        column_config=column_config
    )


    # -------------------------------------------------
    # RECOMMENDATION
    # -------------------------------------------------

    best_option = get_best_decision(results)

    best_data = results[best_option]

    st.subheader("Risk-Adjusted Recommendation")

    st.success(f"Recommended decision: {best_option}")

    recommendation_col1, recommendation_col2 = st.columns(2)

    with recommendation_col1:

        st.metric(
            "Risk-Adjusted Total Cost",
            f'${best_data["risk_adjusted_total"]:,.2f}'
        )

    with recommendation_col2:

        st.metric(
            "Risk-Adjusted Cost per Barrel",
            f'${best_data["risk_adjusted_per_barrel"]:,.2f}'
        )

    st.caption(
        "The recommendation selects the option with the lowest estimated "
        "landed cost plus expected disruption cost. It does not yet model "
        "supplier reliability, crude-grade compatibility, refinery "
        "constraints or live geopolitical conditions."
    )

# =====================================================
# SECTION 3 — AI-POWERED MARITIME INTELLIGENCE
# =====================================================

st.divider()

st.header("4. AI-Powered Maritime Intelligence")

st.write(
    "Analyse shipping route vulnerabilities, geopolitical developments "
    "and maritime conditions to support better shipping decisions."
)

# -----------------------------------------------------
# A. ROUTE INTELLIGENCE
# -----------------------------------------------------

st.subheader("🧭 Route Intelligence")

route_data = st.session_state.get("route_data")
routes = route_data.get("routes", []) if route_data else []

if not routes:

    st.warning(
        "Calculate shipping routes in Section 1 to activate "
        "Route Intelligence."
    )

else:

    route_choices = {
        (
            f'{route.get("type", "Route")} — '
            f'{" → ".join(route["path"])} '
            f'({float(route["risk"]):.2f}% risk)'
        ): route
        for route in routes
    }

    selected_route_label = st.selectbox(
        
        "Select a route for intelligence analysis",
        list(route_choices.keys()),
        key="intelligence_route_choice"
    )

    selected_route = route_choices[selected_route_label]

    # -------------------------------------------------
    # SEGMENT-WISE RISK ANALYSIS
    # -------------------------------------------------

    st.markdown("#### Route Vulnerability Analysis")

    segment_risks = selected_route.get("segmentRisks", [])
    route_path = selected_route.get("path", [])

    if not segment_risks:

        st.warning("Segment-wise risk data is unavailable.")

    else:

        segment_data = []

        for index, risk in enumerate(segment_risks):

            if index + 1 < len(route_path):

                start = route_path[index]
                end = route_path[index + 1]

                risk = float(risk)

                if risk < 2:
                    risk_level = "Low"
                elif risk <= 5:
                    risk_level = "Moderate"
                else:
                    risk_level = "High"

                segment_data.append({
                    "Segment": f"{start} → {end}",
                    "Risk (%)": risk,
                    "Risk Level": risk_level
                })

        if segment_data:

            route_order_segment_data = segment_data.copy()
            segment_data.sort(
                key=lambda item: item["Risk (%)"],
                reverse=True
            )

            st.dataframe(
                segment_data,
                use_container_width=True,
                hide_index=True
            )

            # -----------------------------------------
            # ROUTE RISK CONTRIBUTION
            # -----------------------------------------

            st.markdown("#### Segment Risk Contribution")

            contribution_data = []

            survival_probability = 1.0

            for item in route_order_segment_data:

                segment_risk = item["Risk (%)"]

                contribution = (
                    survival_probability * segment_risk / 100
                ) * 100

                contribution_data.append({
                    "Segment": item["Segment"],
                    "Risk Contribution (%)": contribution
                })

                survival_probability *= (
                    1 - segment_risk / 100
                )

            st.bar_chart(
                {
                    item["Segment"]: item["Risk Contribution (%)"]
                    for item in contribution_data
                }
            )

            st.caption(
                "Each bar represents the segment's contribution to "
                "the combined route risk, accounting for the risks "
                "of preceding segments."
            )

            highest_risk_segment = segment_data[0]

            st.metric(
                "Most Vulnerable Segment",
                highest_risk_segment["Segment"],
                f'{highest_risk_segment["Risk (%)"]:.2f}% risk'
            )

            # -----------------------------------------
            # AUTOMATED ROUTE RISK EXPLANATION
            # -----------------------------------------

            st.markdown("#### Risk Intelligence Summary")

            total_risk = float(selected_route["risk"])
            highest_segment_risk = highest_risk_segment["Risk (%)"]
            highest_segment_name = highest_risk_segment["Segment"]

            st.write(
                f"The selected route has an estimated overall risk "
                f"of **{total_risk:.2f}%**."
            )

            st.write(
                f"The most vulnerable segment is "
                f"**{highest_segment_name}**, with an estimated "
                f"segment risk of **{highest_segment_risk:.2f}%**."
            )

            if highest_segment_risk > 5:

                st.error(
                    "This segment has high estimated risk. "
                    "Consider evaluating an alternative shipping route."
                )

            elif highest_segment_risk >= 2:

                st.warning(
                    "This segment has moderate estimated risk. "
                    "Monitor its conditions and compare alternative routes."
                )

            else:

                st.success(
                    "All identified segments have relatively low "
                    "estimated risk."
                )
        else:

            st.warning("No valid route segments were found.")

# -----------------------------------------------------
# B. GEOPOLITICAL INTELLIGENCE
# -----------------------------------------------------

st.divider()

st.subheader("🌐 Geopolitical Intelligence")

st.write(
    "Monitor geopolitical developments that may affect crude oil "
    "shipping, maritime trade routes and global energy supply."
)

st.info(
    "Explore recent, source-linked reports on geopolitical "
    "developments that may affect maritime trade and oil shipping."
)

st.markdown("#### Latest Geopolitical News")

if st.button("Refresh Geopolitical News", key="refresh_geopolitical_news"):
    fetch_geopolitical_news.clear()

try:
    articles = fetch_geopolitical_news()

    if articles is None:
        st.warning(
        "The news provider is temporarily rate-limiting requests. "
        "Please try again after 10 minutes."
    )

    elif not articles:
        st.info("No matching geopolitical news articles were found.")

    else:
        for article in articles:

            title = article.get("title", "Untitled article")
            url = article.get("url")
            domain = article.get("domain", "Unknown publisher")
            date = article.get("seendate", "Date unavailable")

            with st.container():

                st.markdown(f"**{title}**")

                st.caption(f"{domain} | {date}")

                if url:
                    st.markdown(f"[Read Original Article]({url})")

                st.divider()

except requests.RequestException as error:

    st.error(f"Could not retrieve geopolitical news: {error}")

except (ValueError, KeyError) as error:

    st.error(f"Could not process news response: {error}")

except Exception as error:

    st.error(f"Unexpected news error: {error}")

# =====================================================
# FOOTER
# =====================================================

st.divider()

st.caption("CrudeCompass | Hackathon Demonstration Prototype")    