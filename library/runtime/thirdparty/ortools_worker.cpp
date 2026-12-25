// Private C++20 process. Only bounded integer topology crosses the ABI boundary.
#include "ortools_protocol.hpp"

#include <algorithm>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#include "ortools/algorithms/hungarian.h"
#include "ortools/constraint_solver/constraint_solver.h"
#include "ortools/graph/christofides.h"
#include "ortools/graph/graph.h"
#include "ortools/graph/min_cost_flow.h"
#include "ortools/graph/shortest_paths.h"
#include "ortools/routing/enums.pb.h"
#include "ortools/routing/index_manager.h"
#include "ortools/routing/parameters.h"
#include "ortools/routing/routing.h"
#include "ortools/util/optional_boolean.pb.h"

namespace {
namespace ort = operations_research;
using namespace graphmine_ortools;
using I = std::int64_t;
using Matrix = std::vector<std::vector<I>>;

void check(bool valid) {
  if (!valid) throw std::runtime_error("OR-Tools protocol or result validation failed");
}

int read(std::istream& in, int lo, int hi) {
  int value;
  check(bool(in >> value) && value >= lo && value <= hi);
  return value;
}

void assignment(std::istream& in, std::ostream& out, bool maximize) {
  const int n = read(in, 1, max_order);
  std::vector<std::vector<double>> costs(n, std::vector<double>(n));
  for (auto& row : costs)
    for (auto& c : row) c = read(in, -unit_limit, unit_limit);
  absl::flat_hash_map<int, int> direct, reverse;
  if (maximize) ort::MaximizeLinearAssignment(costs, &direct, &reverse);
  else ort::MinimizeLinearAssignment(costs, &direct, &reverse);
  check(direct.size() == costs.size() && reverse.size() == costs.size());
  out << "OK";
  for (int i = 0; i < n; ++i) {
    const int j = direct.at(i);
    check(j >= 0 && j < n && reverse.at(j) == i);
    out << ' ' << j;
  }
}

void flow(std::istream& in, std::ostream& out) {
  const int n = read(in, 1, max_flow_nodes);
  const int m = read(in, 0, max_flow_arcs);
  ort::SimpleMinCostFlow solver(n, m);
  I total = 0;
  for (int i = 0; i < n; ++i) {
    const I supply = -read(in, -unit_limit, unit_limit);
    solver.SetNodeSupply(i, supply);
    total += supply;
  }
  check(total == 0);
  I bound = 0;
  for (int i = 0; i < m; ++i) {
    const int u = read(in, 0, n - 1), v = read(in, 0, n - 1);
    const I capacity = read(in, 0, unit_limit), cost = read(in, -unit_limit, unit_limit);
    bound += capacity * std::abs(cost);
    check(bound < cost_limit && u != v);
    check(solver.AddArcWithCapacityAndUnitCost(u, v, capacity, cost) == i);
  }
  const auto status = solver.Solve();
  if (status == ort::MinCostFlowBase::INFEASIBLE) {
    out << "INFEASIBLE";
    return;
  }
  check(status == ort::MinCostFlowBase::OPTIMAL);
  out << "OK " << solver.OptimalCost();
  for (int i = 0; i < m; ++i) out << ' ' << solver.Flow(i);
}

std::vector<int> solve_tour(const Matrix& distance, const std::string& method, I& objective) {
  const int n = static_cast<int>(distance.size());
  if (method == "christofides") {
    using Solver = ort::ChristofidesPathSolver<I>;
    Solver solver(n, [&](int u, int v) { return distance[u][v]; });
    solver.SetMatchingAlgorithm(Solver::MatchingAlgorithm::MINIMUM_WEIGHT_MATCHING);
    auto path = solver.TravelingSalesmanPath();
    auto cost = solver.TravelingSalesmanCost();
    check(path.ok() && cost.ok());
    objective = *cost;
    return *path;
  }
  using namespace operations_research::routing;
  IndexManager manager(n, 1, NodeIndex{0});
  Model routing(manager);
  const int evaluator = routing.RegisterTransitCallback([&](I from, I to) -> I {
    return distance[manager.IndexToNode(from).value()][manager.IndexToNode(to).value()];
  });
  routing.SetArcCostEvaluatorOfAllVehicles(evaluator);
  auto params = DefaultRoutingSearchParameters();
  params.set_first_solution_strategy(FirstSolutionStrategy::PATH_CHEAPEST_ARC);
  if (method == "two_opt") {
    params.set_local_search_metaheuristic(LocalSearchMetaheuristic::GREEDY_DESCENT);
    auto* ops = params.mutable_local_search_operators();
    const auto* descriptor = ops->GetDescriptor();
    for (int i = 0; i < descriptor->field_count(); ++i) {
      const auto* field = descriptor->field(i);
      check(field->enum_type() == ort::OptionalBoolean_descriptor() && !field->is_repeated());
      ops->GetReflection()->SetEnumValue(ops, field, ort::BOOL_FALSE);
    }
    ops->set_use_two_opt(ort::BOOL_TRUE);
  } else {
    check(method == "guided_local_search");
    params.set_local_search_metaheuristic(LocalSearchMetaheuristic::GUIDED_LOCAL_SEARCH);
    params.mutable_time_limit()->set_seconds(0);
    params.mutable_time_limit()->set_nanos(150000000);
  }
  const auto* solution = routing.SolveWithParameters(params);
  check(solution != nullptr);
  objective = solution->ObjectiveValue();
  std::vector<int> tour;
  I index = routing.Start(0);
  while (!routing.IsEnd(index)) {
    check(tour.size() < distance.size());
    tour.push_back(manager.IndexToNode(index).value());
    index = solution->Value(routing.NextVar(index));
  }
  tour.push_back(manager.IndexToNode(index).value());
  return tour;
}

void tsp(std::istream& in, std::ostream& out, const std::string& method) {
  const int n = read(in, 2, max_order), m = read(in, 0, n * (n - 1) / 2);
  const bool cycle = read(in, 0, 1);
  using G = util::ListGraph<>;
  G graph(n, m * 2 + n);
  std::vector<ort::PathDistance> lengths;
  auto add = [&](int u, int v, int w) {
    check(graph.AddArc(u, v) == static_cast<int>(lengths.size()));
    lengths.push_back(w);
  };
  for (int i = 0; i < n; ++i) add(i, i, 0);
  for (int i = 0; i < m; ++i) {
    const int u = read(in, 0, n - 1), v = read(in, u + 1, n - 1);
    const int w = read(in, 0, unit_limit);
    add(u, v, w);
    add(v, u, w);
  }
  auto paths = ort::GenericPathContainer<G>::BuildInMemoryCompactPathContainer();
  ort::ComputeAllToAllShortestPathsWithMultipleThreads(graph, lengths, 1, &paths);
  Matrix distance(n, std::vector<I>(n));
  for (int u = 0; u < n; ++u) {
    for (int v = 0; v < n; ++v) {
      distance[u][v] = paths.GetDistance(u, v);
      if (distance[u][v] == ort::kDisconnectedPathDistance) {
        out << "DISCONNECTED";
        return;
      }
    }
  }
  I objective = 0;
  auto tour = solve_tour(distance, method, objective);
  check(tour.size() == distance.size() + 1 && tour.front() == tour.back());
  std::vector<bool> seen(n);
  I sum = 0, largest = -1;
  int cut = 0;
  for (int i = 0; i < n; ++i) {
    const int u = tour[i], v = tour[i + 1];
    check(u >= 0 && u < n && !seen[u] && v >= 0 && v < n);
    seen[u] = true;
    sum += distance[u][v];
    if (distance[u][v] > largest) {
      largest = distance[u][v];
      cut = i;
    }
  }
  check(sum == objective);
  // Map the metric solution back to a walk. Open routes omit the longest tour leg.
  if (!cycle) {
    tour.pop_back();
    std::rotate(tour.begin(), tour.begin() + cut + 1, tour.end());
    objective -= largest;
  }
  std::vector<int> walk{tour.front()}, path;
  for (std::size_t i = 1; i < tour.size(); ++i) {
    paths.GetPath(tour[i - 1], tour[i], &path);
    check(path.size() >= 2 && path.size() <= distance.size() &&
          path.front() == walk.back() && path.back() == tour[i]);
    walk.insert(walk.end(), path.begin() + 1, path.end());
  }
  out << "OK " << objective << ' ' << walk.size();
  for (const auto v : walk) out << ' ' << v;
}
}  // namespace

int main(int argc, char** argv) {
  try {
    check(argc == 3);
    std::ifstream in(argv[1]);
    std::ofstream out(argv[2]);
    std::string source, method;
    read(in, protocol, protocol);
    check(bool(in >> source >> method) && source == pin);
    out << protocol << ' ' << pin << ' ' << method << ' ';
    if (method == "min_cost_flow") flow(in, out);
    else if (method == "minimum_cost" || method == "maximum_weight")
      assignment(in, out, method == "maximum_weight");
    else tsp(in, out, method);
    check((in >> std::ws).eof());
    out << std::endl;
    check(bool(out));
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << ex.what() << '\n';
    return 1;
  }
}
