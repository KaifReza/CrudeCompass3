# 🛢️ CrudeCompass
### Oil Shipping Route Optimizer & Economic Decision Platform

CrudeCompass is a maritime intelligence and decision-support prototype designed to help analyse crude oil shipping routes, assess estimated maritime risks, and compare shipping-related economic decisions.

The platform combines a C++ route optimization engine, a SQLite-based shipping route database, an economic decision simulator, weather data integration, and geopolitical news monitoring in an interactive Streamlit dashboard.

---

## 🚀 Key Features

### 1. Shipping Route Optimization
- C++-based shipping route optimization.
- Dynamic shipping network loaded from CSV.
- Shortest, fastest, safest, and cheapest route comparisons.
- Ability to block selected shipping connections.
- Route distance, estimated transit time, risk, and transportation cost.
- Overall route recommendation.

### 2. Real Shipping Routes & Database Explorer
- SQLite-based shipping route catalogue.
- Actual waypoint geometry for supported routes.
- Interactive route visualization.
- Stored waypoint and weather data.
- Manual weather forecast refresh.

### 3. Risk-Adjusted Economic Decision Simulator
Compare three possible shipping decisions:
- Wait for the existing route.
- Reroute the shipment.
- Switch to an alternative supplier.

The simulator considers:
- Crude oil price.
- Shipment volume.
- Freight costs.
- Insurance assumptions.
- Operational charges.
- Estimated delays.
- Route risk.
- Disruption impact.

### 4. AI-Powered Maritime Intelligence
- Route vulnerability analysis.
- Segment-wise risk contribution.
- Identification of the most vulnerable route segment.
- Geopolitical news monitoring.

---

## 🧰 Technology Stack

| Technology | Purpose |
|---|---|
| Python | Application logic |
| Streamlit | Interactive dashboard |
| C++ | Route optimization |
| SQLite | Shipping route and weather database |
| PyDeck | Interactive map visualization |
| Pandas / Data processing | Data handling |
| Requests | External API integration |

---

## 📁 Project Structure

```text
CrudeCompass_Updated/
│
├── .streamlit/
│   └── config.toml
│
├── app.py
├── economic_engine.py
├── graph.cpp
├── shipping_network.csv
├── sample.db
├── stat_weather_data.py
│
├── requirements.txt
├── README.md
└── .gitignore
```

`graph.exe` is generated locally by compiling the C++ source code and does not need to be committed.

---

## ⚙️ Installation & Setup

### Prerequisites
- Python 3.10 or newer
- GCC / MinGW compiler with C++17 support
- Git
- Visual Studio Code (recommended)

### Step 1: Clone the repository

```bash
git clone YOUR_REPOSITORY_URL
cd CrudeCompass_Updated
```

### Step 2: Create a virtual environment

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\activate
```

### Step 3: Install dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Compile the C++ optimizer

```bash
g++ -std=c++17 -O2 graph.cpp -o graph.exe
```

### Step 5: Run the dashboard

```bash
streamlit run app.py
```

The application will open in your browser, usually at:

```text
http://localhost:8501
```

---

## 📊 Data Sources & Assumptions

CrudeCompass maintains a distinction between stored data, external information, and configurable demonstration assumptions.

- The C++ optimizer uses `shipping_network.csv`, a separate candidate shipping network.
- The database explorer uses route catalogue and waypoint information stored in `sample.db`.
- Weather records are retrieved from the `waypoint_weather` table.
- Weather forecasts can be refreshed manually using the dashboard.
- The application does not represent stored weather observations as live weather.
- Economic calculations use configurable demonstration assumptions, not live freight rates, insurance quotes, or crude oil market prices.
- Database route risk percentages are estimates entered by the user; they are not fabricated from weather observations.
- Transit time in database mode is estimated using the selected average vessel speed.

---

## 🌦️ Weather Integration

The dashboard supports manual weather forecast retrieval through the Open-Meteo marine and visibility APIs.

Returned forecast records are stored in the SQLite database and associated with waypoint identifiers.

The standalone `stat_weather_data.py` script supports periodic weather-data updating separately from the Streamlit application.

---

## ⚠️ Important Notes

1. The C++ candidate network and the full database route catalogue are separate systems.
2. Not every database route necessarily contains waypoint geometry.
3. Weather availability depends on API responses and stored database records.
4. Geopolitical news availability depends on the external news provider.
5. Economic outputs are decision-support estimates, not financial or operational guarantees.
6. Keep API credentials and private configuration files out of public repositories.

---

## 🎯 Project Objective

CrudeCompass aims to bring shipping route optimization, maritime risk assessment, and economic decision support together in one platform.

By combining graph-based optimization, route data, configurable economic modelling, and maritime intelligence, the project provides an interactive environment for exploring crude oil shipping decisions.

---

**CrudeCompass | Maritime Intelligence & Economic Decision Support**

*Hackathon Demonstration Prototype*
