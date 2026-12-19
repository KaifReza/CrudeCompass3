"""Custom PDF report generation for CrudeCompass.

The route map is drawn as a static vector graphic directly from the selected
route's ordered waypoint coordinates. It does not capture the Streamlit
WebGL canvas or depend on browser printing.
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from math import isfinite
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Table,
    TableStyle, PageBreak, KeepTogether, Flowable,
)
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics


NAVY = colors.HexColor("#102A43")
TEAL = colors.HexColor("#087E8B")
PALE = colors.HexColor("#EAF1F6")
MID = colors.HexColor("#526777")
LIGHT = colors.HexColor("#DCE6ED")
WHITE = colors.white


def _num(value, decimals=2, suffix=""):
    try:
        number = float(value)
        if not isfinite(number):
            return "Unavailable"
        return f"{number:,.{decimals}f}{suffix}"
    except (TypeError, ValueError):
        return "Unavailable"


def _money(value):
    try:
        number = float(value)
        if not isfinite(number):
            return "Unavailable"
        return f"${number:,.2f}"
    except (TypeError, ValueError):
        return "Unavailable"


def _paragraph(value, style):
    return Paragraph(str(value), style)


class RouteMapFlowable(Flowable):
    """Static equirectangular route plot using the exact supplied waypoints."""

    def __init__(self, points, origin, destination, width=174*mm, height=88*mm):
        super().__init__()
        self.points = points or []
        self.origin = origin or {}
        self.destination = destination or {}
        self.width = width
        self.height = height

    def draw(self):
        c = self.canv
        w, h = self.width, self.height
        c.saveState()
        c.setFillColor(colors.HexColor("#F3F7FA"))
        c.roundRect(0, 0, w, h, 5, fill=1, stroke=0)

        valid = []
        for p in self.points:
            try:
                lon, lat = float(p["lon"]), float(p["lat"])
                if isfinite(lon) and isfinite(lat):
                    valid.append((lon, lat))
            except (KeyError, TypeError, ValueError):
                continue

        if len(valid) < 2:
            c.setFillColor(NAVY)
            c.setFont("Helvetica", 10)
            c.drawCentredString(w/2, h/2, "Route waypoint geometry unavailable")
            c.restoreState()
            return

        min_lon = min(x for x, _ in valid)
        max_lon = max(x for x, _ in valid)
        min_lat = min(y for _, y in valid)
        max_lat = max(y for _, y in valid)
        lon_pad = max((max_lon-min_lon)*0.12, 1.5)
        lat_pad = max((max_lat-min_lat)*0.18, 1.5)
        min_lon -= lon_pad
        max_lon += lon_pad
        min_lat -= lat_pad
        max_lat += lat_pad
        plot_x, plot_y = 15*mm, 12*mm
        plot_w, plot_h = w-30*mm, h-25*mm

        def project(lon, lat):
            x = plot_x + (lon-min_lon)/(max_lon-min_lon or 1)*plot_w
            y = plot_y + (lat-min_lat)/(max_lat-min_lat or 1)*plot_h
            return x, y

        # Graticule and border.
        c.setStrokeColor(colors.HexColor("#D5E0E8"))
        c.setLineWidth(0.35)
        for i in range(5):
            x = plot_x + plot_w*i/4
            y = plot_y + plot_h*i/4
            c.line(x, plot_y, x, plot_y+plot_h)
            c.line(plot_x, y, plot_x+plot_w, y)
        c.setStrokeColor(colors.HexColor("#9FB2C1"))
        c.rect(plot_x, plot_y, plot_w, plot_h, fill=0, stroke=1)

        # Longitude/latitude tick labels.
        c.setFillColor(MID)
        c.setFont("Helvetica", 6.5)
        for i in range(5):
            lon = min_lon + (max_lon-min_lon)*i/4
            lat = min_lat + (max_lat-min_lat)*i/4
            c.drawCentredString(plot_x+plot_w*i/4, 3.5*mm, f"{lon:.1f}°")
            c.drawRightString(plot_x-2*mm, plot_y+plot_h*i/4-2, f"{lat:.1f}°")

        # Draw ordered route line.
        c.setStrokeColor(TEAL)
        c.setLineWidth(2.6)
        c.setLineCap(1)
        path = c.beginPath()
        x0, y0 = project(*valid[0])
        path.moveTo(x0, y0)
        for lon, lat in valid[1:]:
            x, y = project(lon, lat)
            path.lineTo(x, y)
        c.drawPath(path, stroke=1, fill=0)

        # Endpoint markers from the actual port coordinates.
        for port, label, fill in (
            (self.origin, "ORIGIN", colors.HexColor("#F5A623")),
            (self.destination, "DESTINATION", colors.HexColor("#087E8B")),
        ):
            try:
                x, y = project(float(port["lon"]), float(port["lat"]))
                c.setFillColor(fill)
                c.circle(x, y, 3.1, fill=1, stroke=0)
                c.setFillColor(NAVY)
                c.setFont("Helvetica-Bold", 7)
                c.drawString(x+4, y+4, label)
            except (KeyError, TypeError, ValueError):
                pass

        c.setFillColor(MID)
        c.setFont("Helvetica-Oblique", 6.5)
        c.drawRightString(w-4*mm, 3.5*mm, "Waypoint-based equirectangular route plot")
        c.restoreState()


def _table(rows, widths=None, header=True, font_size=8):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), font_size),
        ("TEXTCOLOR", (0, 0), (-1, -1), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.35, LIGHT),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if header:
        commands += [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), WHITE),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ]
        if len(rows) > 1:
            commands.append(("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, PALE]))
    t.setStyle(TableStyle(commands))
    return t


def _header_footer(canvas, doc):
    canvas.saveState()
    width, height = A4
    canvas.setFillColor(NAVY)
    canvas.rect(0, height-9*mm, width, 9*mm, fill=1, stroke=0)
    canvas.setFillColor(WHITE)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawString(18*mm, height-6*mm, "CRUDECOMPASS  |  PROJECT REPORT")
    canvas.setStrokeColor(LIGHT)
    canvas.line(18*mm, 14*mm, width-18*mm, 14*mm)
    canvas.setFillColor(MID)
    canvas.setFont("Helvetica", 7)
    canvas.drawString(18*mm, 9*mm, "CrudeCompass · IIEST Shibpur")
    canvas.drawRightString(width-18*mm, 9*mm, f"Page {doc.page}")
    canvas.restoreState()


def build_crudecompass_pdf(data, sections):
    """Return a PDF byte string for the selected report sections."""
    buffer = BytesIO()
    doc = BaseDocTemplate(
        buffer, pagesize=A4,
        rightMargin=18*mm, leftMargin=18*mm,
        topMargin=17*mm, bottomMargin=19*mm,
        title="CrudeCompass Project Report",
        author="CrudeCompass, IIEST Shibpur",
    )
    frame = Frame(
        doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
        id="normal",
    )
    doc.addPageTemplates([PageTemplate(id="main", frames=frame, onPage=_header_footer)])

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="CCCover", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=27, leading=32, textColor=NAVY, alignment=TA_CENTER, spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="CCSubtitle", parent=styles["Normal"], fontSize=11,
        leading=16, textColor=TEAL, alignment=TA_CENTER, spaceAfter=12,
    ))
    styles.add(ParagraphStyle(
        name="CCH1", parent=styles["Heading1"], fontSize=16,
        leading=20, textColor=NAVY, spaceBefore=8, spaceAfter=9,
    ))
    styles.add(ParagraphStyle(
        name="CCH2", parent=styles["Heading2"], fontSize=10,
        leading=13, textColor=TEAL, spaceBefore=8, spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="CCBody", parent=styles["BodyText"], fontSize=8.5,
        leading=12, textColor=NAVY, spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="CCSmall", parent=styles["BodyText"], fontSize=7,
        leading=9, textColor=MID,
    ))

    story = []
    selected = set(sections)
    route = data["selected_route"]
    route_id = int(data["selected_route_id"])
    ranked = data.get("ranked_routes", [])
    economics = data.get("economics_by_id", {})
    risk = data.get("risk_result", {})
    waypoints = data.get("waypoints", [])
    assumptions = data.get("economic_assumptions", {})
    origin_name = data.get("origin_name", "Origin")
    destination_name = data.get("destination_name", "Destination")
    distance = route.get("distance_km")

    def heading(text):
        story.append(Paragraph(text, styles["CCH1"]))

    def body(text):
        story.append(Paragraph(str(text), styles["CCBody"]))

    def add_table(rows, widths=None, font_size=8):
        story.append(_table(rows, widths, True, font_size))
        story.append(Spacer(1, 5*mm))

    # Cover page.
    if "Project title page and team details" in selected:
        story += [
            Spacer(1, 32*mm),
            Paragraph("CRUDECOMPASS", styles["CCCover"]),
            Paragraph("OIL SHIPPING ROUTE OPTIMIZER &amp;<br/>ECONOMIC DECISION PLATFORM", styles["CCSubtitle"]),
            Spacer(1, 10*mm),
            RouteMapFlowable(
                waypoints,
                data.get("origin_port", {}),
                data.get("destination_port", {}),
                width=170*mm, height=82*mm,
            ),
            Spacer(1, 12*mm),
            Paragraph("<b>PROJECT TEAM</b>", styles["CCH2"]),
            Paragraph("CrudeCompass<br/>IIEST Shibpur", styles["CCBody"]),
            Paragraph(
                f"Generated {datetime.now().strftime('%d %B %Y, %H:%M')}",
                styles["CCSmall"],
            ),
            PageBreak(),
        ]

    if "Selected supplier and destination" in selected:
        heading("Selected Supplier &amp; Destination")
        add_table([
            ["Parameter", "Selected value"],
            ["Supplier / origin", origin_name],
            ["Destination", destination_name],
            ["Origin port ID", str(data.get("origin_port", {}).get("port_id", "—"))],
            ["Destination port ID", str(data.get("destination_port", {}).get("port_id", "—"))],
            ["Selected route", str(route.get("name", f"Route {route_id}"))],
            ["Route ID / type", f"{route_id} / {str(route.get('route_type', '')).title()}"],
            ["Route distance", _num(distance, 1, " km")],
        ], [58*mm, 112*mm])

    if "Selected route map (static, accurate map)" in selected:
        heading("Selected Route Map")
        story.append(RouteMapFlowable(
            waypoints,
            data.get("origin_port", {}),
            data.get("destination_port", {}),
            width=170*mm, height=100*mm,
        ))
        story.append(Spacer(1, 3*mm))
        body(
            "The plotted line follows the selected route's ordered latitude/longitude "
            "waypoints from the project waypoint dataset. The map is a static "
            "equirectangular geographic plot and is independent of the browser's "
            "interactive WebGL map."
        )
        story.append(Spacer(1, 4*mm))

    if "Base vs Cape route comparison" in selected:
        heading("Base vs Cape Route Comparison")
        rows = [["Route ID", "Type", "Distance (km)", "Optimizer score", "Weather coverage", "Landed cost (USD)"]]
        for item in ranked:
            rid = int(item["route_id"])
            econ = economics.get(rid, {})
            score = item.get("optimizer_score")
            cov = item.get("weather_coverage_pct")
            rows.append([
                str(rid),
                str(item.get("route_type", "")).title(),
                _num(item.get("distance_km"), 1),
                _num(score, 2) if score is not None else "Not ranked",
                _num(cov, 1, "%") if cov is not None else "Unknown",
                _money(econ.get("landed_total")),
            ])
        add_table(rows, [17*mm, 20*mm, 27*mm, 28*mm, 28*mm, 50*mm], 7)

    if "Optimizer scores and ranking" in selected:
        heading("Optimizer Scores & Ranking")
        rows = [["Rank", "Route ID", "Route", "Type", "Distance (km)", "Weather index", "Score"]]
        rank_no = 0
        for item in ranked:
            score = item.get("optimizer_score")
            if score is not None:
                rank_no += 1
                rank_text = str(rank_no)
            else:
                rank_text = "—"
            rows.append([
                rank_text, str(item.get("route_id")),
                str(item.get("name", ""))[:42],
                str(item.get("route_type", "")).title(),
                _num(item.get("distance_km"), 1),
                _num(item.get("weather_score"), 2) if item.get("weather_score") is not None else "Unknown",
                _num(score, 2) if score is not None else "Not ranked",
            ])
        add_table(rows, [13*mm, 17*mm, 49*mm, 19*mm, 27*mm, 25*mm, 20*mm], 7)
        body(
            f"Ranking mode: <b>{data.get('ranking_mode', 'Unknown')}</b>. "
            f"Distance weight: {_num(float(data.get('distance_weight', 0))*100, 0, '%')}; "
            f"weather weight: {_num(float(data.get('weather_weight', 0))*100, 0, '%')}."
        )

    if "Weather coverage and risk analysis" in selected:
        heading("Weather Coverage & Risk Analysis")
        coverage = risk.get("weather_coverage_pct")
        risk_score = risk.get("weather_risk_score")
        rows = [
            ["Metric", "Selected route result"],
            ["Weather coverage", _num(coverage, 1, "%")],
            ["Waypoints evaluated", str(risk.get("waypoints_evaluated", "Unavailable"))],
            ["Weather risk index", _num(risk_score, 2) + " / 100" if risk_score is not None else "Unknown"],
            ["Risk classification", str(risk.get("risk_level", "UNKNOWN"))],
            ["Wave height risk", _num(risk.get("wave_height_risk"))],
            ["Wave steepness risk", _num(risk.get("wave_steepness_risk"))],
            ["Ocean current risk", _num(risk.get("current_risk"))],
            ["Visibility risk", _num(risk.get("visibility_risk"))],
        ]
        add_table(rows, [65*mm, 105*mm])
        body(
            "Weather coverage describes the fraction of route waypoints with usable "
            "weather observations. The weather risk index is a 0–100 index, not an "
            "incident probability. Partial or missing coverage must not be interpreted "
            "as a complete voyage-wide assessment."
        )

    if "Economic and landed-cost analysis" in selected:
        heading("Economic & Landed-Cost Analysis")
        econ = data.get("selected_economics", {}) or {}
        rows = [["Cost component", "Selected route estimate"]]
        preferred = [
            (("purchase_cost", "crude_cost", "crude_purchase_cost", "crude_purchase"), "Crude purchase cost"),
            (("freight_cost",), "Freight cost"),
            (("insurance_cost",), "Insurance cost"),
            (("other_charges", "other_charge_cost", "other_cost"), "Other charges"),
            (("delay_cost",), "Delay cost"),
            (("landed_total",), "Total landed cost"),
            (("landed_per_barrel",), "Landed cost per barrel"),
        ]
        for aliases, label in preferred:
            found = next((key for key in aliases if key in econ), None)
            if found is not None:
                rows.append([label, _money(econ.get(found))])
        if len(rows) == 1:
            rows.append(["Total landed cost", _money(econ.get("landed_total"))])
            rows.append(["Cost per barrel", _money(econ.get("landed_per_barrel"))])
        add_table(rows, [85*mm, 85*mm])
        body("Economic assumptions used:")
        assumption_rows = [["Input", "Value"]]
        for key, value in assumptions.items():
            assumption_rows.append([key.replace("_", " ").title(), str(value)])
        add_table(assumption_rows, [85*mm, 85*mm], 7)
        body(
            "These are scenario estimates based on user-entered assumptions. "
            "The weather-risk index is not converted into a disruption probability "
            "or an expected disruption cost."
        )

    if "Route waypoint and distance details" in selected:
        heading("Route Waypoint & Distance Details")
        story.append(Paragraph(
            f"Route ID {route_id} contains <b>{len(waypoints):,}</b> ordered "
            f"waypoints in the route geometry dataset. Catalogue distance: "
            f"<b>{_num(distance, 1)} km</b>.",
            styles["CCBody"],
        ))
        # Include a representative, evenly distributed sample for a readable report.
        if waypoints:
            sample_count = min(16, len(waypoints))
            indices = sorted(set(round(i*(len(waypoints)-1)/max(sample_count-1, 1)) for i in range(sample_count)))
            sample = [waypoints[i] for i in indices]
            rows = [["Sequence", "Latitude", "Longitude", "Cumulative km"]]
            for p in sample:
                rows.append([
                    str(p.get("seq", "")),
                    _num(p.get("lat"), 5),
                    _num(p.get("lon"), 5),
                    _num(p.get("cum_km"), 1),
                ])
            add_table(rows, [35*mm, 40*mm, 40*mm, 55*mm], 7)
            body(
                "The table shows an evenly distributed sample of the ordered waypoint "
                "records to keep the PDF readable. The complete waypoint dataset remains "
                "in the project CSV."
            )
        else:
            body("No route waypoint records were available for this selected route.")

    if "Methodology and assumptions" in selected:
        heading("Methodology & Assumptions")
        body(
            "<b>Route selection:</b> Candidate alternatives are filtered by the selected "
            "origin and destination port IDs. Each candidate retains its catalogue route ID."
        )
        body(
            "<b>Optimizer:</b> The C++ engine ranks complete catalogue routes. Distance "
            "penalty is normalized across candidates. Where weather is available, the "
            "composite penalty combines the configured distance and weather weights. "
            "Routes with unknown weather are not assigned a fabricated zero-risk score."
        )
        body(
            "<b>Weather:</b> Weather risk is calculated from stored observations associated "
            "with route waypoint IDs. Coverage may be partial. The index is not an incident probability."
        )
        body(
            "<b>Economics:</b> Landed-cost calculations use the displayed shipment, crude, "
            "freight, insurance, other-charge and delay assumptions. They are estimates, "
            "not live market quotes or guaranteed shipping costs."
        )
        body(
            "<b>Map:</b> The static report map is drawn from the selected route's ordered "
            "waypoint coordinates and port coordinates. It does not use a browser screenshot."
        )
        body(
            f"<b>Selected route:</b> {origin_name} to {destination_name}, "
            f"route ID {route_id}, {_num(distance, 1)} km."
        )

    if not story:
        story.append(Paragraph("No report sections were selected.", styles["CCBody"]))

    doc.build(story)
    return buffer.getvalue()
