#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <sstream>
#include <string>
#include <vector>

struct Candidate {
    int route_id{};
    std::string name;
    std::string route_type;
    double distance_km{};
    double weather_score{};
    double coverage_pct{};
    std::string weather_status;
    bool weather_available{false};
    double optimizer_score{0.0};
};

static std::string jsonEscape(const std::string& value) {
    std::ostringstream out;
    for (unsigned char c : value) {
        switch (c) {
            case '"': out << "\\\""; break;
            case '\\': out << "\\\\"; break;
            case '\b': out << "\\b"; break;
            case '\f': out << "\\f"; break;
            case '\n': out << "\\n"; break;
            case '\r': out << "\\r"; break;
            case '\t': out << "\\t"; break;
            default:
                if (c < 0x20) {
                    out << "\\u" << std::hex << std::setw(4)
                        << std::setfill('0') << static_cast<int>(c)
                        << std::dec;
                } else out << static_cast<char>(c);
        }
    }
    return out.str();
}

static bool parseDouble(const std::string& text, double& value) {
    try {
        size_t used = 0;
        value = std::stod(text, &used);
        return used == text.size() && std::isfinite(value);
    } catch (...) {
        return false;
    }
}

int main(int argc, char* argv[]) {
    if (argc != 4) {
        std::cerr << "Usage: route_optimizer <input.tsv> <distance_weight> <weather_weight>\n";
        return 2;
    }

    double distanceWeight = 0.5, weatherWeight = 0.5;
    if (!parseDouble(argv[2], distanceWeight) ||
        !parseDouble(argv[3], weatherWeight) ||
        distanceWeight < 0 || weatherWeight < 0 ||
        std::abs(distanceWeight + weatherWeight - 1.0) > 1e-6) {
        std::cerr << "Weights must be non-negative and sum to 1.0.\n";
        return 2;
    }

    std::ifstream input(argv[1]);
    if (!input) {
        std::cerr << "Could not open candidate input file.\n";
        return 2;
    }

    std::vector<Candidate> candidates;
    std::string line;
    int lineNumber = 0;
    while (std::getline(input, line)) {
        ++lineNumber;
        if (line.empty()) continue;

        std::stringstream ss(line);
        std::vector<std::string> fields;
        std::string field;
        while (std::getline(ss, field, '\t')) fields.push_back(field);
        if (fields.size() != 7) {
            std::cerr << "Invalid TSV row at line " << lineNumber << ".\n";
            return 2;
        }

        Candidate c;
        try {
            c.route_id = std::stoi(fields[0]);
        } catch (...) {
            std::cerr << "Invalid route ID at line " << lineNumber << ".\n";
            return 2;
        }
        c.name = fields[1];
        c.route_type = fields[2];

        if (!parseDouble(fields[3], c.distance_km) ||
            !parseDouble(fields[4], c.weather_score) ||
            !parseDouble(fields[5], c.coverage_pct) ||
            c.distance_km <= 0 || c.weather_score < 0 ||
            c.weather_score > 100 || c.coverage_pct < 0 ||
            c.coverage_pct > 100) {
            std::cerr << "Invalid numeric route data at line " << lineNumber << ".\n";
            return 2;
        }

        c.weather_status = fields[6];
        c.weather_available = (c.weather_status != "UNKNOWN" && c.coverage_pct > 0);
        candidates.push_back(c);
    }

    if (candidates.empty()) {
        std::cout << "{\"routes\":[],\"ranking_mode\":\"no_candidates\"}\n";
        return 0;
    }

    double minDistance = std::numeric_limits<double>::max();
    double maxDistance = std::numeric_limits<double>::lowest();
    for (const auto& c : candidates) {
        minDistance = std::min(minDistance, c.distance_km);
        maxDistance = std::max(maxDistance, c.distance_km);
    }

    bool anyWeather = false;
    for (const auto& c : candidates) anyWeather = anyWeather || c.weather_available;

    for (auto& c : candidates) {
        const double distancePenalty =
            (maxDistance == minDistance) ? 0.0 :
            (c.distance_km - minDistance) / (maxDistance - minDistance);

        if (anyWeather && c.weather_available) {
            const double penalty =
                distanceWeight * distancePenalty +
                weatherWeight * (c.weather_score / 100.0);
            c.optimizer_score = (1.0 - penalty) * 100.0;
        } else if (!anyWeather) {
            c.optimizer_score = (1.0 - distancePenalty) * 100.0;
        } else {
            // No composite score for routes with no weather observations.
            c.optimizer_score = -1.0;
        }
    }

    std::stable_sort(candidates.begin(), candidates.end(),
        [](const Candidate& a, const Candidate& b) {
            const bool aRankable = a.optimizer_score >= 0;
            const bool bRankable = b.optimizer_score >= 0;
            if (aRankable != bRankable) return aRankable;
            if (aRankable && a.optimizer_score != b.optimizer_score)
                return a.optimizer_score > b.optimizer_score;
            return a.distance_km < b.distance_km;
        });

    std::cout << std::fixed << std::setprecision(4);
    std::cout << "{\"ranking_mode\":\""
              << (anyWeather ? "distance_and_weather" : "distance_only")
              << "\",\"weights\":{\"distance\":"
              << distanceWeight << ",\"weather\":" << weatherWeight
              << "},\"routes\":[";

    for (size_t i = 0; i < candidates.size(); ++i) {
        const auto& c = candidates[i];
        if (i) std::cout << ",";
        std::cout << "{\"route_id\":" << c.route_id
                  << ",\"name\":\"" << jsonEscape(c.name)
                  << "\",\"route_type\":\"" << jsonEscape(c.route_type)
                  << "\",\"distance_km\":" << c.distance_km
                  << ",\"weather_score\":";
        if (c.weather_available) std::cout << c.weather_score;
        else std::cout << "null";
        std::cout << ",\"weather_coverage_pct\":" << c.coverage_pct
                  << ",\"weather_status\":\"" << jsonEscape(c.weather_status)
                  << "\",\"optimizer_score\":";
        if (c.optimizer_score >= 0) std::cout << c.optimizer_score;
        else std::cout << "null";
        std::cout << "}";
    }
    std::cout << "]}\n";
    return 0;
}
