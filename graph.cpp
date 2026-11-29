#include <iostream>
#include <vector>
#include <string>
#include<queue>
#include <climits>
#include <functional>
#include <utility>
#include<algorithm>
#include<limits>
#include<cmath>
#include <cctype>
#include <sstream>
#include <fstream>
#include <unordered_map>

using namespace std;
 struct Edge {
        int destination;
        double distance;
        double time;
        double risk;
        double transportCost;
    };

    struct RouteResult {
    double distance;
    double time;
    double risk;
    double transportCost;
    vector<string> path;
    vector<double> segmentRisks;
    
};
 
   bool isValidRisk(double risk) {
    return risk >= 0 && risk < 100;

   }

   bool isValidEdge(const Edge& e) {
    return e.distance > 0 &&
           e.time > 0 &&
           e.transportCost >= 0;
    }

    string trim(const string& str) {
    size_t first = str.find_first_not_of(" \t\r\n");

    if (first == string::npos) {
        return "";
    }

    size_t last = str.find_last_not_of(" \t\r\n");

    return str.substr(first, last - first + 1);
}


bool loadNetwork(
    const string& filename,
    vector<string>& nodes,
    vector<vector<Edge>>& graph
) {
    ifstream file(filename);

    if (!file.is_open()) {
        cout << "Error: Could not open " << filename << endl;
        return false;
    }

    unordered_map<string, int> cityIndex;

    string line;

    // Skip CSV header
    getline(file, line);

    int lineNumber = 1;

    while (getline(file, line)) {
        lineNumber++;

        if (trim(line).empty()) {
            continue;
        }

        stringstream ss(line);

        string source, destination;
        string distanceStr, timeStr, riskStr, costStr;

        if (!getline(ss, source, ',') ||
            !getline(ss, destination, ',') ||
            !getline(ss, distanceStr, ',') ||
            !getline(ss, timeStr, ',') ||
            !getline(ss, riskStr, ',') ||
            !getline(ss, costStr, ',')) {

            cout << "Invalid CSV data at line "
                 << lineNumber << endl;

            return false;
        }

        source = trim(source);
        destination = trim(destination);

        if (source.empty() || destination.empty()) {
            cout << "Empty city name at line "
                 << lineNumber << endl;

            return false;
        }

        double distance, time, risk, transportCost;

        try {
            size_t p1, p2, p3, p4;

            distance = stod(trim(distanceStr), &p1);
            time = stod(trim(timeStr), &p2);
            risk = stod(trim(riskStr), &p3);
            transportCost = stod(trim(costStr), &p4);

            if (p1 != trim(distanceStr).size() ||
                p2 != trim(timeStr).size() ||
                p3 != trim(riskStr).size() ||
                p4 != trim(costStr).size()) {
                throw invalid_argument("Invalid number");
            }
        }
        catch (...) {
            cout << "Invalid numerical value at line "
                 << lineNumber << endl;

            return false;
        }

        Edge edge;

        edge.distance = distance;
        edge.time = time;
        edge.risk = risk;
        edge.transportCost = transportCost;

        if (!isValidEdge(edge) || !isValidRisk(risk)) {
            cout << "Invalid route values at line "
                 << lineNumber << endl;

            return false;
        }

        // Add source city if it does not exist
        if (cityIndex.find(source) == cityIndex.end()) {
            int index = nodes.size();

            cityIndex[source] = index;
            nodes.push_back(source);
            graph.push_back({});
        }

        // Add destination city if it does not exist
        if (cityIndex.find(destination) == cityIndex.end()) {
            int index = nodes.size();

            cityIndex[destination] = index;
            nodes.push_back(destination);
            graph.push_back({});
        }

        edge.destination = cityIndex[destination];

        int sourceIndex = cityIndex[source];

        graph[sourceIndex].push_back(edge);
    }

    if (nodes.empty()) {
        cout << "Error: Network contains no cities." << endl;
        return false;
    }

    return true;
}
     RouteResult dijkstra(int src, 
                          vector<vector<Edge>> &graph, 
                          int V, 
                          vector<string> &nodes, 
                          int dest, 
                          string mode, 
                          vector<pair<int, int>> blockedPaths) {

        if(mode != "distance" && mode != "time" && mode != "risk" && mode != "cost") {
         
            return {0, 0, 0, 0, {}};
       }
       

       vector<double> dist(V, numeric_limits<double>::infinity());
       dist[src] = 0;
       vector<int> parent(V, -1);  
       vector<int> parentEdge(V, -1);

       priority_queue<pair<double, int>, vector<pair<double, int>>, greater<pair<double, int>> > pq;
            
               pq.push({0, src});

        

       while(pq.size() > 0) {

            
           double d = pq.top().first;
           int u = pq.top().second;
           pq.pop();

           if(d> dist[u]) continue;

           for(int i = 0; i<graph[u].size(); i++) {

            int neighbour = graph[u][i].destination;
            double weight;
            bool isBlocked = false;

            for(int j = 0; j<blockedPaths.size(); j++) {
            
                if(u == blockedPaths[j].first && neighbour == blockedPaths[j].second) {
                   
                 isBlocked = true;
                 break;
 
                }
            }

             if(isBlocked) continue;

            if(mode == "distance") {

                weight = graph[u][i].distance;
            }
            
            else if(mode == "time") {

                weight = graph[u][i].time;
            }
            
            else if(mode == "risk") {

           double r = graph[u][i].risk / 100.0;
           weight = -log(1 - r);
           
           }

            else if(mode == "cost") {

                weight = graph[u][i].transportCost;
            }

            if(dist[neighbour] > dist[u] + weight) {
               
                dist[neighbour] = dist[u] + weight;
                parent[neighbour] = u;
                parentEdge[neighbour] = i;

                pq.push({dist[neighbour], neighbour});

            }

           }

       }

      if(dist[dest] == numeric_limits<double>::infinity()) {
     
        return {numeric_limits<double>::infinity(), 0, 0, 0, {}};
        
       } else {

       vector<string> path;
        int current = dest;
           RouteResult result;

             result.distance = 0;
             result.risk = 0;
             result.time = 0;
             result.transportCost = 0;
        

       while(current !=-1) {
             
              int previous = parent[current];
              int currentCity = current;
 
                   path.push_back(nodes[current]);
                   current = parent[current];
                    
                   if(previous != -1) {
              
     int edgeIndex = parentEdge[currentCity];

     result.distance += graph[previous][edgeIndex].distance;
     result.time += graph[previous][edgeIndex].time;
     result.segmentRisks.push_back(graph[previous][edgeIndex].risk);
     result.risk = 1 - (1 - result.risk) * (1 - graph[previous][edgeIndex].risk / 100.0);
     result.transportCost += graph[previous][edgeIndex].transportCost;
}
        }
       
   reverse(path.begin(), path.end());
   reverse(result.segmentRisks.begin(), result.segmentRisks.end());

      result.path = path;
  
        return result;
        
       }
    
}

double calculateScore(const RouteResult& r) {

    double distanceScore = 1.0 / (1.0 + r.distance / 1000.0);

    double timeScore = 1.0 / (1.0 + r.time / 50.0);

    double riskScore = 1.0 - r.risk;

    double costScore = 1.0 / (1.0 + r.transportCost / 5000.0);

    return (distanceScore * 0.20 +
            timeScore * 0.25 +
            riskScore * 0.35 +
            costScore * 0.20) * 100;
}


int main() {

    string source, destination;

vector<string> nodes;
vector<vector<Edge>> graph;

if (!loadNetwork("shipping_network.csv", nodes, graph)) {
    return 1;
}

int V = nodes.size();

if (!(cin >> source >> destination)) {
    return 1;
}

int dest = -1;
int src = -1;

for (int i = 0; i < V; i++) {
    if (nodes[i] == destination)
        dest = i;

    if (nodes[i] == source)
        src = i;
}

if (dest == -1 || src == -1) {
    cout << "Invalid Source or Destination" << endl;
} else {
  
    bool invalidGraph = false;

   vector<pair<int, int>> blockedPath;

   vector<RouteResult> candidates;
   auto shortest = dijkstra(src, graph, V, nodes, dest, "distance", blockedPath);
   auto fastest = dijkstra(src, graph, V, nodes, dest, "time", blockedPath);
   auto safest = dijkstra(src, graph, V, nodes, dest, "risk", blockedPath);
   auto cheapest = dijkstra(src, graph, V, nodes, dest, "cost", blockedPath);
   candidates = {shortest, fastest, safest, cheapest};  

   if(shortest.path.empty()) {
    cout << "No route available for the shortest path!" << endl;
}else {

  cout << "\n========== SHORTEST ROUTE ==========\n";

for(int i = 0; i < shortest.path.size(); i++) {
    cout << shortest.path[i];

    if(i != shortest.path.size() - 1) {
        cout << " -> ";
    }
}
cout << endl;
    cout << endl;

    cout << "Distance: " << shortest.distance << " km" << endl;
    cout << "Time: " << shortest.time << " hr" << endl;
    cout << "Risk: " << shortest.risk * 100 << "%" << endl;
    cout << "Transport cost: " << "$ " << shortest.transportCost << endl;
   
}
   
    if(fastest.path.empty()) {

         cout << "No route available for the fastest way!" << endl;
    }else {

   cout << "\n========== FASTEST ROUTE ==========\n";

    for(int i = 0; i < fastest.path.size(); i++) {
    cout << fastest.path[i];

    if(i != fastest.path.size() - 1) {
        cout << " -> ";
    }
}
cout << endl;
    cout << endl;

    cout << "Distance: " << fastest.distance << " km" << endl;
    cout << "Time: " << fastest.time << " hr" << endl;
    cout << "Risk: " << fastest.risk * 100 << "%" << endl;
    cout << "Transport cost: " << "$ " << fastest.transportCost << endl;
}
    if(safest.path.empty()) {
 
    cout << "No route available for the lowest risk!" << endl;

   } else {

cout << "\n========== LOWEST RISK ROUTE ==========\n";

   for(int i = 0; i < safest.path.size(); i++) {
    cout << safest.path[i];

    if(i != safest.path.size() - 1) {
        cout << " -> ";
    }
}
cout << endl;
    cout << endl;
    
    cout << "Distance: " << safest.distance << " km" << endl;
    cout << "Time: " << safest.time << " hr" << endl;
    cout << "Risk: " << safest.risk * 100 << "%" << endl;
    cout << "Transport cost: " << "$ " << safest.transportCost << endl;
}
 if(cheapest.path.empty()) {

         cout << "No route available for the cheapest way!" << endl;
    }else {
   
       cout << "\n========== CHEAPEST ROUTE ==========\n";

    for(int i = 0; i < cheapest.path.size(); i++) {
    cout << cheapest.path[i];

    if(i != cheapest.path.size() - 1) {
        cout << " -> ";
    }
}
cout << endl;
    cout << endl;
     
    cout << "Distance: " << cheapest.distance << " km" << endl;
    cout << "Time: " << cheapest.time << " hr" << endl;
    cout << "Risk: " << cheapest.risk * 100 << "%" << endl;
    cout << "Transport cost: " << "$ " << cheapest.transportCost << endl;

}

  int bp;

  if (!(cin >> bp)) {
    return 1;
}

if(cin.fail()) {
    cout << "Invalid input!" << endl;
    cin.clear();
    cin.ignore(numeric_limits<streamsize>::max(), '\n');
    return 0;
}

char ch;

while(cin.get(ch)) {
    if(ch == '\n') {
        break;
    }

    if(!isspace(ch)) {
        cout << "Invalid input!" << endl;
        cin.ignore(numeric_limits<streamsize>::max(), '\n');
        return 0;
    }
}

if(bp < 0) {
    cout << "Invalid number of blocked paths!" << endl;
    return 0;
}
if(bp > 10) {
    cout << "Too many blocked paths!" << endl;
    return 0;
}

    vector<string> blockedFrom(bp), blockedTo(bp);

   for(int i = 0; i < bp; i++) {

   

    string line, extra;
    getline(cin, line);

    istringstream iss(line);

    if(!(iss >> blockedFrom[i] >> blockedTo[i]) || (iss >> extra)) {
        cout << "Invalid blocked path input!" << endl;
        return 0;
    }
}

    bool invalidpath = false;

    for(int idx = 0; idx < bp; idx++) {

        bool edgeExists = false;

         int bf = -1, bt = -1;
     
    for(int i = 0; i<nodes.size(); i++) {
        
        if(nodes[i] == blockedFrom[idx]) {
            
            bf = i;
        }

        if(nodes[i] == blockedTo[idx]) {

           bt = i;

        }}

    if(bt == -1 || bf == -1) {

        invalidpath = true;

    }else {

        for(int i = 0; i < graph[bf].size(); i++) {

    if(graph[bf][i].destination == bt) {
        
        edgeExists = true;
    }}

       if(!edgeExists) {

        invalidpath = true;
       } else {
    bool duplicate = false;

    for(int j = 0; j < blockedPath.size(); j++) {
        if(blockedPath[j].first == bf &&
           blockedPath[j].second == bt) {
            duplicate = true;
            break;
        }
    }

    if(duplicate) {
        cout << "Duplicate blocked path entered!" << endl;
        return 0;
    }

    blockedPath.push_back({bf, bt});
}}}

 if(invalidpath) {

        cout << "Invalid blocked path entered!" << endl;
        return 0;
    }else {

        if(!blockedPath.empty()) {
    cout << "\n========== BLOCKED CONNECTIONS ==========\n";

    for(int i = 0; i < blockedPath.size(); i++) {
        cout << i + 1 << ". "
             << nodes[blockedPath[i].first]
             << " -> "
             << nodes[blockedPath[i].second] << endl;
    }

    cout << "==========================================\n";
}

   
    if(bp > 0) {

    auto resultBD = dijkstra(src, graph, V, nodes, dest, "distance", blockedPath);
    auto resultBT = dijkstra(src, graph, V, nodes, dest, "time", blockedPath);
    auto resultBR = dijkstra(src, graph, V, nodes, dest, "risk", blockedPath);
    auto resultBC = dijkstra(src, graph, V, nodes, dest, "cost", blockedPath);
     candidates = {resultBD, resultBT, resultBR, resultBC};


    if(resultBD.path.empty()) {
    cout << "No alternative route available for the shortest way!" << endl;
  }else {

   cout << "\n========== SHORTEST ROUTE (AFTER BLOCKAGE) ==========\n";
     for(int i = 0; i < resultBD.path.size(); i++) {
    cout << resultBD.path[i];

    if(i != resultBD.path.size() - 1) {
        cout << " -> ";
    }
}
cout << endl;
    cout << endl;
    
    cout << "Distance: " << resultBD.distance << " km" << endl;
    cout << "Time: " << resultBD.time << " hr" << endl;
    cout << "Risk: " << resultBD.risk * 100 << "%" << endl;
    cout << "Transport cost: $ " << resultBD.transportCost << endl;
  }

    if(resultBT.path.empty()) {
    cout << "No alternative route available for the fastest way!" << endl;
  }else {

    cout << "\n========== FASTEST ROUTE (AFTER BLOCKAGE) ==========\n";

    for(int i = 0; i < resultBT.path.size(); i++) {
    cout << resultBT.path[i];

    if(i != resultBT.path.size() - 1) {
        cout << " -> ";
    }
}
cout << endl;
    cout << endl;
    
    cout << "Distance: " << resultBT.distance << " km" << endl;
    cout << "Time: " << resultBT.time << " hr" << endl;
    cout << "Risk: " << resultBT.risk * 100 << "%" << endl;
    cout << "Transport cost: $ " << resultBT.transportCost << endl;
}
    if(resultBR.path.empty()) {
    cout << "No alternative route available for the lowest risk!" << endl;
  }else {

    cout << "\n========== LOWEST RISK ROUTE (AFTER BLOCKAGE) ==========\n";
   
    for(int i = 0; i < resultBR.path.size(); i++) {
     cout << resultBR.path[i];

    if(i != resultBR.path.size() - 1) {
        cout << " -> ";
    }
}
cout << endl;
    cout << endl;
    
    cout << "Distance: " << resultBR.distance << " km" << endl;
    cout << "Time: " << resultBR.time << " hr" << endl;
    cout << "Risk: " << resultBR.risk * 100 << "%" << endl;
    cout << "Transport cost: $ " << resultBR.transportCost << endl;
}

if(resultBC.path.empty()) {

    cout << "No alternative route available for the cheapest way!" << endl;

} else {

    cout << "\n========== CHEAPEST ROUTE (AFTER BLOCKAGE) ==========\n";

    for(int i = 0; i < resultBC.path.size(); i++) {
    cout << resultBC.path[i];

    if(i != resultBC.path.size() - 1) {
        cout << " -> ";
    }
}
cout << endl;

    cout << endl;

    cout << "Distance: " << resultBC.distance << " km" << endl;
    cout << "Time: " << resultBC.time << " hr" << endl;
    cout << "Risk: " << resultBC.risk * 100 << "%" << endl;
    cout << "Transport cost: $ " << resultBC.transportCost << endl;
}
    }
}

vector<RouteResult> validCandidates;

     for(const auto& r : candidates) {
        if(!r.path.empty()) {
           validCandidates.push_back(r);
    }
}
   
   double bestScore = -1;
int bestIndex = -1;

for(int i = 0; i < validCandidates.size(); i++) {

   double score = calculateScore(validCandidates[i]);

    if(score > bestScore) {
        bestScore = score;
        bestIndex = i;
    }
}

   if(bestIndex != -1) {

    cout << "\n========== BEST OVERALL ROUTE ==========\n";

    cout << "Path: ";
    for(int i = 0; i < validCandidates[bestIndex].path.size(); i++) {
        cout << validCandidates[bestIndex].path[i];

        if(i != validCandidates[bestIndex].path.size() - 1) {
            cout << " -> ";
        }
    }

    cout << "\nDistance: " << validCandidates[bestIndex].distance << " km";
    cout << "\nTime: " << validCandidates[bestIndex].time << " hr";
    cout << "\nRisk: " << validCandidates[bestIndex].risk * 100 << "%";
    cout << "\nTransport Cost: $ " << validCandidates[bestIndex].transportCost;
    cout << "\nOverall Score: " << bestScore << "/100";

    cout << "\n========================================\n";
}

else {
    cout << "\nNo available route for overall recommendation!\n";
}

// Machine-readable output for Python
cout << "\n@@JSON@@\n";

string routeNames[] = {
    "Shortest",
    "Fastest",
    "Safest",
    "Cheapest"
};

cout << "{\n";
cout << "\"routes\": [";

bool first = true;

for(int i = 0; i < candidates.size(); i++) {

    if(candidates[i].path.empty()) {
        continue;
    }

    if(!first) cout << ",";
    first = false;

    cout << "\n{\"type\":\"" << routeNames[i] << "\",";
    cout << "\"path\":[";

    for(int j = 0; j < candidates[i].path.size(); j++) {
        if(j > 0) cout << ",";
        cout << "\"" << candidates[i].path[j] << "\"";
    }

  cout << "],";

cout << "\"segmentRisks\":[";
for(int j = 0; j < candidates[i].segmentRisks.size(); j++) {
    if(j > 0) cout << ",";
    cout << candidates[i].segmentRisks[j];
}
cout << "],";

cout << "\"distance\":" << candidates[i].distance << ",";
    cout << "\"time\":" << candidates[i].time << ",";
    cout << "\"risk\":" << candidates[i].risk * 100 << ",";
    cout << "\"transportCost\":" << candidates[i].transportCost;
    cout << "}";
}

cout << "\n],";

if(bestIndex != -1) {

    const auto& best = validCandidates[bestIndex];

    cout << "\n\"bestOverall\": {";
    cout << "\"path\":[";

    for(int i = 0; i < best.path.size(); i++) {
        if(i > 0) cout << ",";
        cout << "\"" << best.path[i] << "\"";
    }

  cout << "],";

cout << "\"segmentRisks\":[";
for(int i = 0; i < best.segmentRisks.size(); i++) {
    if(i > 0) cout << ",";
    cout << best.segmentRisks[i];
}
cout << "],";

cout << "\"distance\":" << best.distance << ",";
    cout << "\"time\":" << best.time << ",";
    cout << "\"risk\":" << best.risk * 100 << ",";
    cout << "\"transportCost\":" << best.transportCost << ",";
    cout << "\"score\":" << bestScore;
    cout << "}";

} else {
    cout << "\n\"bestOverall\": null";
}

cout << "\n}\n";

return 0;
}}
