
import csv
from pathlib import Path


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent
PORTS_FILE = BASE_DIR / "data" / "ports.csv"

REQUIRED_COLUMNS = {
    "port_id",
    "name",
    "country",
    "location_type",
    "latitude",
    "longitude"
}


# =====================================================
# LOAD GLOBAL PORT AND TERMINAL DATA
# =====================================================

def load_ports(file_path=PORTS_FILE):
    """Load validated ports and terminals from CSV."""

    file_path = Path(file_path)

    if not file_path.exists():
        return []

    ports = []

    try:
        with open(
            file_path,
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file)

            if not reader.fieldnames:
                return []

            if not REQUIRED_COLUMNS.issubset(reader.fieldnames):
                return []

            for row in reader:
                try:
                    latitude = float(row["latitude"])
                    longitude = float(row["longitude"])

                    port = {
                        "port_id": row["port_id"].strip(),
                        "name": row["name"].strip(),
                        "country": row["country"].strip(),
                        "location_type": row["location_type"].strip(),
                        "latitude": latitude,
                        "longitude": longitude
                    }

                    if (
                        not port["port_id"]
                        or not port["name"]
                        or not port["country"]
                    ):
                        continue

                    if not (-90 <= latitude <= 90):
                        continue

                    if not (-180 <= longitude <= 180):
                        continue

                    ports.append(port)

                except (ValueError, TypeError, AttributeError):
                    continue

    except (OSError, csv.Error):
        return []

    # Remove duplicate port IDs.
    unique_ports = {}
    for port in ports:
        unique_ports[port["port_id"]] = port

    return list(unique_ports.values())


# =====================================================
# STREAMLIT LOCATION SELECTOR
# =====================================================

def render_location_selector(ports):
    """Render searchable source and destination selectors."""

    import streamlit as st

    st.subheader("Shipping Locations")

    if len(ports) < 2:
        st.warning(
            "Port database is not ready. "
            "At least two valid ports are required."
        )
        return None

    labels = {
        (
            f"{port['name']} — {port['country']} "
            f"({port['location_type']}) [{port['port_id']}]"
        ): port
        for port in ports
    }

    source_label = st.selectbox(
        "Source port / terminal",
        options=list(labels.keys()),
        key="cc_source"
    )

    source = labels[source_label]

    destination_options = {
        label: port
        for label, port in labels.items()
        if port["port_id"] != source["port_id"]
    }

    destination_label = st.selectbox(
        "Destination port / terminal",
        options=list(destination_options.keys()),
        key="cc_destination"
    )

    destination = destination_options[destination_label]

    return {
        "source": source,
        "destination": destination
    }


# =====================================================
# INTERACTIVE SHIPPING MAP
# =====================================================

def render_route_map(source, destination, route_coordinates=None):
    """
    Display selected ports on an interactive map.

    route_coordinates must contain actual route coordinates
    as [longitude, latitude] pairs.
    """

    import streamlit as st

    st.subheader("Shipping Route Map")

    if not source or not destination:
        st.info("Select source and destination to view the map.")
        return

    try:
        import pydeck as pdk

        locations = [
            {
                "name": source["name"],
                "label": "SOURCE",
                "latitude": source["latitude"],
                "longitude": source["longitude"]
            },
            {
                "name": destination["name"],
                "label": "DESTINATION",
                "latitude": destination["latitude"],
                "longitude": destination["longitude"]
            }
        ]

        layers = [
            pdk.Layer(
                "ScatterplotLayer",
                data=locations,
                get_position="[longitude, latitude]",
                get_radius=45000,
                get_fill_color=[30, 130, 220, 200],
                pickable=True
            ),
            pdk.Layer(
                "TextLayer",
                data=locations,
                get_position="[longitude, latitude]",
                get_text="name",
                get_size=14,
                get_color=[30, 30, 30],
                get_alignment_baseline="'bottom'"
            )
        ]

        # Draw a route only when actual route geometry is supplied.
        if route_coordinates and len(route_coordinates) >= 2:
            route_data = [{
                "path": route_coordinates
            }]

            layers.append(
                pdk.Layer(
                    "PathLayer",
                    data=route_data,
                    get_path="path",
                    get_width=2500,
                    width_min_pixels=3,
                    get_color=[220, 80, 40],
                    pickable=True
                )
            )

        center_lat = (
            source["latitude"] + destination["latitude"]
        ) / 2

        center_lon = (
            source["longitude"] + destination["longitude"]
        ) / 2

        deck = pdk.Deck(
            layers=layers,
            initial_view_state=pdk.ViewState(
                latitude=center_lat,
                longitude=center_lon,
                zoom=2,
                pitch=0
            ),
            tooltip={
                "text": "{label}: {name}"
            }
        )

        st.pydeck_chart(deck, use_container_width=True)

        if not route_coordinates:
            st.caption(
                "Showing selected locations only. "
                "The actual maritime route geometry "
                "has not yet been supplied."
            )

    except ImportError:
        st.error(
            "PyDeck is not installed. "
            "Install it using: pip install pydeck"
        )


# =====================================================
# WHAT-IF SIMULATION CONTROLS
# =====================================================

def render_what_if_controls(route_segments=None):
    """Render disruption and refinery-limit controls."""

    import streamlit as st

    st.subheader("What-if Simulation")

    simulate_disruption = st.checkbox(
        "Simulate a shipping disruption",
        value=False,
        key="cc_disruption"
    )

    blocked_segment = None

    if simulate_disruption:

        if route_segments:
            blocked_segment = st.selectbox(
                "Select disrupted route segment",
                options=route_segments,
                key="cc_blocked_segment"
            )
        else:
            blocked_segment = st.text_input(
                "Enter disrupted segment",
                placeholder="Source port -> Destination port",
                key="cc_blocked_segment_text"
            )

    st.markdown("**Refinery Requirements**")

    col1, col2 = st.columns(2)

    with col1:
        api_min = st.number_input(
            "Minimum API gravity",
            min_value=0.0,
            max_value=100.0,
            value=30.0,
            key="cc_api_min"
        )

    with col2:
        api_max = st.number_input(
            "Maximum API gravity",
            min_value=0.0,
            max_value=100.0,
            value=40.0,
            key="cc_api_max"
        )

    sulphur_max = st.number_input(
        "Maximum sulphur (%)",
        min_value=0.0,
        max_value=100.0,
        value=1.5,
        step=0.1,
        key="cc_sulphur_max"
    )

    valid_limits = api_min <= api_max

    if not valid_limits:
        st.error("Minimum API cannot exceed maximum API.")

    return {
        "simulate_disruption": simulate_disruption,
        "blocked_segment": blocked_segment,
        "limits": {
            "api_min": api_min,
            "api_max": api_max,
            "sulphur_max": sulphur_max
        },
        "valid_limits": valid_limits
    }
