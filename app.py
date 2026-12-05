from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

from economic_engine import compare_decisions


# ============================================================
# FILES
# Keep these three CSV files in the same folder as app.py.
# ============================================================
BASE_DIR = Path(__file__).resolve().parent
ROUTES_FILE = BASE_DIR / "routes_notes_updated.csv"
PORTS_FILE = BASE_DIR / "ports.csv"
WAYPOINTS_FILE = BASE_DIR / "seeding_waypoints(3).csv"


# ============================================================
# PAGE
# ============================================================
st.set_page_config(
    page_title="CrudeCompass",
    page_icon="🛢️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        background: #EAF1F6;
    }
    [data-testid="stSidebar"], [data-testid="stSidebar"] > div {
        background: #102A43;
    }
    [data-testid="stSidebar"] * { color: #F0F5F9 !important; }
    h1, h2, h3 { color: #102A43; font-weight: 800; }
    [data-testid="stMetric"] {
        background: white;
        border: 1px solid #D5E1EA;
        border-left: 4px solid #087E8B;
        padding: 14px;
        border-radius: 10px;
    }
    [data-testid="stMetricValue"] { color: #102A43; }
    div.stButton > button[kind="primary"] {
        background: #087E8B;
        color: white;
        border: 0;
        border-radius: 8px;
        font-weight: 700;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# LOAD AND VALIDATE THE THREE ROUTE FILES
# ============================================================
@st.cache_data
def load_data():
    for file_path in (ROUTES_FILE, PORTS_FILE, WAYPOINTS_FILE):
        if not file_path.exists():
            raise FileNotFoundError(
                f"{file_path.name} is missing. Keep all three CSV files "
                "in the same folder as app.py."
            )

    routes = pd.read_csv(ROUTES_FILE)
    ports = pd.read_csv(PORTS_FILE)
    waypoints = pd.read_csv(WAYPOINTS_FILE)

    required_routes = {
        "route_id", "name", "origin_port_id", "dest_port_id",
        "route_type", "distance_km", "note"
    }
    required_ports = {"port_id", "name", "country", "lat", "lon"}
    required_waypoints = {"route_id", "seq", "lat", "lon"}

    if not required_routes.issubset(routes.columns):
        raise ValueError("routes_notes_updated.csv is missing required columns.")
    if not required_ports.issubset(ports.columns):
        raise ValueError("ports.csv is missing required columns.")
    if not required_waypoints.issubset(waypoints.columns):
        raise ValueError("seeding_waypoints(3).csv is missing required columns.")

    routes["route_id"] = pd.to_numeric(routes["route_id"], errors="raise").astype(int)
    routes["origin_port_id"] = pd.to_numeric(
        routes["origin_port_id"], errors="raise"
    ).astype(int)
    routes["dest_port_id"] = pd.to_numeric(
        routes["dest_port_id"], errors="raise"
    ).astype(int)
    routes["distance_km"] = pd.to_numeric(
        routes["distance_km"], errors="coerce"
    )
    ports["port_id"] = pd.to_numeric(ports["port_id"], errors="raise").astype(int)
    waypoints["route_id"] = pd.to_numeric(
        waypoints["route_id"], errors="raise"
    ).astype(int)
    waypoints["seq"] = pd.to_numeric(waypoints["seq"], errors="raise").astype(int)
    waypoints["lat"] = pd.to_numeric(waypoints["lat"], errors="coerce")
    waypoints["lon"] = pd.to_numeric(waypoints["lon"], errors="coerce")

    port_lookup = ports.set_index("port_id").to_dict("index")
    if not set(routes["origin_port_id"]).union(
        routes["dest_port_id"]
    ).issubset(set(ports["port_id"])):
        raise ValueError("A route refers to a port ID that is missing from ports.csv.")

    routes["origin_name"] = routes["origin_port_id"].map(
        lambda port_id: port_lookup[port_id]["name"]
    )
    routes["destination_name"] = routes["dest_port_id"].map(
        lambda port_id: port_lookup[port_id]["name"]
    )

    # Keep only valid coordinate rows and order each route by sequence.
    waypoints = waypoints.dropna(subset=["lat", "lon"])
    waypoints = waypoints.sort_values(["route_id", "seq"])

    return routes, ports, waypoints


try:
    ROUTES, PORTS, WAYPOINTS = load_data()
except (OSError, ValueError, KeyError) as error:
    st.error(str(error))
    st.stop()


# ============================================================
# HELPERS
# ============================================================
def display_port(name):
    return str(name).title()


def route_waypoints(route_id):
    points = WAYPOINTS[WAYPOINTS["route_id"] == int(route_id)]
    points = points.sort_values("seq")
    return points


def build_route_map(route, origin_port, destination_port):
    points = route_waypoints(route["route_id"])

    if len(points) < 2:
        st.warning(
            "No waypoint path is available for this route in the supplied "
            "seeding_waypoints CSV. The map will not draw a straight-line "
            "replacement, because that could show a ship crossing land."
        )
        return

    # PyDeck expects [longitude, latitude] pairs.
    path = [
        [float(row.lon), float(row.lat)]
        for row in points.itertuples()
    ]

    route_layer = pdk.Layer(
        "PathLayer",
        data=[{
            "path": path,
            "route_name": route["name"],
            "distance": float(route["distance_km"]),
            "route_type": route["route_type"],
        }],
        get_path="path",
        get_color=[8, 126, 139],
        get_width=6500,
        width_min_pixels=4,
        pickable=True,
    )

    marker_data = [
        {
            "position": [float(origin_port["lon"]), float(origin_port["lat"])],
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

    min_lon = min(point[0] for point in path)
    max_lon = max(point[0] for point in path)
    min_lat = min(point[1] for point in path)
    max_lat = max(point[1] for point in path)
    span = max(max_lon - min_lon, max_lat - min_lat)

    if span < 8:
        zoom = 5
    elif span < 20:
        zoom = 4
    elif span < 45:
        zoom = 3
    else:
        zoom = 2

    deck = pdk.Deck(
        layers=[route_layer, marker_layer, label_layer],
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
    st.pydeck_chart(deck, use_container_width=True)


def get_route_options(origin_name, destination_name):
    selected = ROUTES[
        (ROUTES["origin_name"] == origin_name)
        & (ROUTES["destination_name"] == destination_name)
    ].copy()
    return selected.sort_values(["route_type", "route_id"])


def render_economic_simulator():
    st.header("Risk-Adjusted Economic Decision Simulator")
    st.caption(
        "The supplied route CSVs contain route distance and route notes, "
        "but do not contain route risk or transit-time values. Enter those "
        "assumptions below rather than treating estimates as live data."
    )

    origin_names = sorted(ROUTES["origin_name"].unique())
    destination_names = sorted(ROUTES["destination_name"].unique())

    c1, c2 = st.columns(2)
    with c1:
        origin = st.selectbox(
            "Origin port",
            origin_names,
            key="economy_origin",
            format_func=display_port,
        )
    valid_destinations = sorted(
        ROUTES.loc[ROUTES["origin_name"] == origin, "destination_name"].unique()
    )
    with c2:
        destination = st.selectbox(
            "Destination port",
            valid_destinations,
            key="economy_destination",
            format_func=display_port,
        )

    choices = get_route_options(origin, destination)
    if choices.empty:
        st.warning("No route is listed for this port pair.")
        return

    labels = {
        int(row.route_id): (
            f'{str(row.route_type).title()} route '
            f'— {float(row.distance_km):,.1f} km'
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
    alternative_ids = [route_id for route_id in route_ids if route_id != current_id]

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
        st.info("Only one route option is listed for this port pair.")

    current_route = choices[choices["route_id"] == current_id].iloc[0]
    alternative_route = choices[choices["route_id"] == alternative_id].iloc[0]

    st.subheader("Shipment assumptions")
    col1, col2, col3 = st.columns(3)
    with col1:
        crude_price = st.number_input(
            "Crude price (USD/barrel)", min_value=0.0, value=75.0, step=1.0
        )
        barrels = st.number_input(
            "Shipment volume (barrels)", min_value=1, value=100000, step=10000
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
            "Base insurance rate (%)", min_value=0.0, value=0.15, step=0.01
        )
        risk_loading = st.number_input(
            "Insurance risk loading factor", min_value=0.0, value=3.0, step=0.5
        )

    st.subheader("Risk and transit-time assumptions")
    st.caption("These values are entered by the user; they are not in the three CSV files.")
    risk_cols = st.columns(3)
    with risk_cols[0]:
        wait_risk = st.number_input(
            "Current route risk (%)", min_value=0.0, max_value=100.0,
            value=2.5, step=0.25,
        )
        wait_time = st.number_input(
            "Current route transit time (hours)", min_value=1.0,
            value=60.0, step=1.0,
        )
    with risk_cols[1]:
        reroute_risk = st.number_input(
            "Alternative route risk (%)", min_value=0.0, max_value=100.0,
            value=2.0, step=0.25, disabled=not reroute_available,
        )
        reroute_time = st.number_input(
            "Alternative route transit time (hours)", min_value=1.0,
            value=65.0, step=1.0, disabled=not reroute_available,
        )
    with risk_cols[2]:
        switch_risk = st.number_input(
            "Switch supplier route risk (%)", min_value=0.0,
            max_value=100.0, value=2.5, step=0.25,
        )
        switch_time = st.number_input(
            "Switch supplier transit time (hours)", min_value=1.0,
            value=60.0, step=1.0,
        )

    st.subheader("Cost and delay assumptions")
    cost_cols = st.columns(3)
    with cost_cols[0]:
        other_charges = st.number_input(
            "Other charges (USD/barrel)", min_value=0.0, value=0.50, step=0.10
        )
        daily_delay = st.number_input(
            "Daily delay cost (USD)", min_value=0.0,
            value=50000.0, step=5000.0,
        )
    with cost_cols[1]:
        supplier_premium = st.number_input(
            "Alternative supplier premium (USD/barrel)",
            min_value=0.0, value=4.0, step=0.5,
        )
        wait_delay = st.number_input(
            "Wait delay (hours)", min_value=0.0, value=48.0, step=4.0
        )
    with cost_cols[2]:
        reroute_delay = st.number_input(
            "Reroute delay (hours)", min_value=0.0,
            value=12.0, step=2.0, disabled=not reroute_available,
        )
        switch_delay = st.number_input(
            "Switch supplier delay (hours)", min_value=0.0,
            value=8.0, step=2.0,
        )

    if st.button("Calculate Economic Decisions", type="primary"):
        scenario_risks = {
            "Wait": float(wait_risk),
            "Reroute": float(reroute_risk),
            "Switch Supplier": float(switch_risk),
        }
        scenario_metrics = {
            "Wait": {
                "distance_km": float(current_route["distance_km"]),
                "transit_time_hours": float(wait_time),
            },
            "Switch Supplier": {
                "distance_km": float(current_route["distance_km"]),
                "transit_time_hours": float(switch_time),
            },
        }
        if reroute_available:
            scenario_metrics["Reroute"] = {
                "distance_km": float(alternative_route["distance_km"]),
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
                supplier_price_premium_per_barrel=float(supplier_premium),
            )
            st.session_state["economic_results"] = results
        except (ValueError, KeyError, TypeError) as error:
            st.error(f"Could not calculate decisions: {error}")

    results = st.session_state.get("economic_results")
    if not results:
        return

    st.subheader("Decision comparison")
    result_cols = st.columns(len(results))
    for col, (option, data) in zip(result_cols, results.items()):
        with col:
            st.markdown(f"#### {option}")
            st.metric("Landed cost / barrel", f'${data["cost_per_barrel"]:,.2f}')
            st.metric(
                "Risk-adjusted / barrel",
                f'${data["risk_adjusted_per_barrel"]:,.2f}',
            )
            st.write(f'**Route risk:** {data["risk"]:.2f}%')
            st.write(f'**Expected disruption cost:** ${data["expected_risk_cost"]:,.2f}')

    best_option = min(
        results,
        key=lambda option: results[option]["risk_adjusted_total"],
    )
    best_data = results[best_option]

    st.subheader("Recommendation")
    st.success(f"Lowest estimated risk-adjusted cost: {best_option}")
    st.metric(
        "Risk-adjusted total cost",
        f'${best_data["risk_adjusted_total"]:,.2f}',
    )
    st.caption(
        "This comparison depends on the assumptions entered above. "
        "It is not a live freight, insurance, crude-price or maritime-risk feed."
    )


# ============================================================
# HEADER AND NAVIGATION
# ============================================================
st.markdown(
    """
    <div style="
        background:linear-gradient(120deg,#102A43,#163A56);
        padding:25px 30px;border-radius:14px;
        border-left:6px solid #20B2AA;margin-bottom:20px;">
      <div style="color:#8FE3DF;font-size:11px;font-weight:700;
                  letter-spacing:2px;">MARITIME INTELLIGENCE PLATFORM</div>
      <div style="color:white;font-size:36px;font-weight:800;margin:5px 0;">
        CrudeCompass
      </div>
      <div style="color:#8FE3DF;font-size:17px;font-weight:600;">
        Oil Shipping Route Optimizer & Economic Decision Platform
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("## 🧭 Navigation")
    page = st.radio(
        "Dashboard section",
        ["Route Dashboard", "Economic Decision Simulator"],
    )
    st.divider()
    st.caption("Route geometry is loaded from the supplied waypoint dataset.")


# ============================================================
# ROUTE DASHBOARD
# ============================================================
if page == "Route Dashboard":
    st.header("Global Shipping Route Dashboard")

    port_names = (
        PORTS.sort_values("name")["name"]
        .astype(str)
        .tolist()
    )

    left, right = st.columns(2)
    with left:
        origin = st.selectbox(
            "Origin port",
            port_names,
            index=port_names.index("kharg island") if "kharg island" in port_names else 0,
            format_func=display_port,
        )

    destination_options = sorted(
        ROUTES.loc[ROUTES["origin_name"] == origin, "destination_name"].unique()
    )
    if not destination_options:
        st.warning("No destinations are listed for this origin port.")
        st.stop()

    with right:
        default_destination = (
            "mumbai" if "mumbai" in destination_options else destination_options[0]
        )
        destination = st.selectbox(
            "Destination port",
            destination_options,
            index=destination_options.index(default_destination),
            format_func=display_port,
        )

    options = get_route_options(origin, destination)
    if options.empty:
        st.warning("No route is listed for this port pair.")
        st.stop()

    route_ids = options["route_id"].astype(int).tolist()
    route_labels = {
        int(row.route_id): (
            f'{str(row.route_type).title()} route '
            f'· {float(row.distance_km):,.1f} km'
        )
        for row in options.itertuples()
    }

    selected_route_id = st.selectbox(
        "Select route",
        route_ids,
        format_func=lambda route_id: route_labels[route_id],
    )
    selected = options[options["route_id"] == selected_route_id].iloc[0]

    origin_port = PORTS[PORTS["port_id"] == int(selected["origin_port_id"])].iloc[0]
    destination_port = PORTS[
        PORTS["port_id"] == int(selected["dest_port_id"])
    ].iloc[0]
    point_count = len(route_waypoints(selected_route_id))

    st.subheader("Selected Route")
    st.write(
        f'**{display_port(origin)} → {display_port(destination)}** '
        f'· {str(selected["route_type"]).title()} route'
    )

    metric_cols = st.columns(3)
    metric_cols[0].metric("Route distance", f'{selected["distance_km"]:,.1f} km')
    metric_cols[1].metric("Route ID", str(selected_route_id))
    metric_cols[2].metric("Waypoints available", f"{point_count:,}")

    note = str(selected.get("note", "")).strip()
    if note and note.lower() != "nan":
        st.caption(f"Route note: {note}")

    st.subheader("Maritime Route Map")
    build_route_map(selected, origin_port, destination_port)

        # Temporary Risk and Cost Factors for PPT Screenshot
    st.subheader("Route Risk & Cost Analysis")

    risk_col, cost_col = st.columns(2)

    with risk_col:
        st.metric("Risk Factor", "4.85%")
        st.caption("Moderate Risk · Illustrative value")

    with cost_col:
        st.metric("Estimated Shipping Cost", "$5,400")
        st.caption("Illustrative value")

        # Temporary Weather & Sea Conditions for PPT
    st.subheader("Weather & Sea Conditions")

    weather_cols = st.columns(4)

    weather_cols[0].metric("Wind Speed", "18 km/h", "Moderate")
    weather_cols[1].metric("Wind Direction", "SW", "South-West")
    weather_cols[2].metric("Wave Height", "1.8 m", "Moderate Sea")
    weather_cols[3].metric("Visibility", "8 km", "Good")

    weather_cols2 = st.columns(3)

    weather_cols2[0].metric("Sea Temperature", "27°C")
    weather_cols2[1].metric("Humidity", "76%")
    weather_cols2[2].metric("Weather", "Partly Cloudy")    

    st.subheader("Routes for this port pair")
    comparison = options.copy()
    comparison["Map geometry"] = comparison["route_id"].apply(
        lambda route_id: (
            "Available" if len(route_waypoints(route_id)) >= 2 else "Not supplied"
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
            ["Route ID", "Route type", "Distance (km)", "Map geometry", "Route note"]
        ],
        use_container_width=True,
        hide_index=True,
    )

    st.caption(
        "Only the selected route is drawn. The map uses the ordered latitude/"
        "longitude waypoints; it does not connect ports with an artificial "
        "straight line."
    )


# ============================================================
# ECONOMIC SIMULATOR
# ============================================================
elif page == "Economic Decision Simulator":
    render_economic_simulator()


# ============================================================
# FOOTER
# ============================================================
st.divider()
st.caption(
    "CrudeCompass · Route distance and geometry come from the supplied CSV "
    "datasets. Risk and transit-time inputs in the economic simulator are "
    "user-entered assumptions."
)
