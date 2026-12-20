# CrudeCompass
### Oil Shipping Route Optimizer & Economic Decision Platform

CrudeCompass is a maritime decision-support platform for exploring crude oil shipping routes, assessing estimated maritime risks, and comparing shipping-related economic decisions.

## Features

- C++-based complete-route optimization.
- Route ranking using distance and weather risk.
- SQLite-based shipping route and waypoint database.
- Interactive route visualization using PyDeck.
- Weather integration through Open-Meteo Marine and Forecast APIs.
- Route vulnerability and weather coverage analysis.
- Economic decision simulator for waiting, rerouting, and supplier switching.
- PDF report generation.
- Geopolitical news monitoring.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Application logic |
| Streamlit | Interactive dashboard |
| C++17 | Route optimization |
| SQLite | Route and weather database |
| Pandas | Data processing |
| PyDeck | Interactive maps |
| Open-Meteo | Weather forecast data |
| ReportLab | PDF generation |

## Project Structure

- `app.py` — Main Streamlit application
- `route_optimizer.py` — Python interface for C++ optimizer
- `route_optimizer.cpp` — Complete-route optimization engine
- `risk.py` — Route weather-risk calculations
- `economic_engine.py` — Economic decision calculations
- `route_economics.py` — Route economic analysis
- `crudecompass_pdf.py` — PDF generation
- `stat_weather_data.py` — Weather database updater
- `sample.db` — SQLite route and weather database
- `routes_notes_updated.csv` — Route catalogue
- `ports.csv` — Port information
- `seeding_waypoints(3).csv` — Waypoint data
- `requirements.txt` — Python dependencies
- `packages.txt` — System dependencies

## Local Setup

Install Python 3.10 or newer and a C++17-compatible compiler.

Clone the repository:

    git clone https://github.com/KaifReza/CrudeCompass3.git
    cd CrudeCompass3

Install dependencies:

    pip install -r requirements.txt

Compile the optimizer manually if needed:

    g++ -std=c++17 -O2 route_optimizer.cpp -o route_optimizer

Run the dashboard:

    streamlit run app.py

The Python optimizer interface can also compile the C++ executable automatically.

## Weather Data

Weather forecasts are retrieved from Open-Meteo Marine and Forecast APIs.

Weather observations are associated with route waypoint identifiers and stored in SQLite.

Weather coverage depends on forecast availability, route length, and API responses. Stored forecasts should not be interpreted as guaranteed live observations.

## Important Limitations

- Economic outputs use configurable assumptions and are not live freight or insurance quotes.
- Weather risk estimates depend on available forecast records.
- Some routes may have incomplete weather coverage.
- Geopolitical news availability depends on external data sources.
- Local SQLite changes on Streamlit Community Cloud are not guaranteed to persist across restarts.

## Deployment

The application requires Python dependencies from `requirements.txt` and the C++ compiler specified in `packages.txt`.

The C++ optimizer is compiled for the operating system on which the application runs.

---

**CrudeCompass | Maritime Intelligence & Economic Decision Support**

*Hackathon Demonstration Prototype*