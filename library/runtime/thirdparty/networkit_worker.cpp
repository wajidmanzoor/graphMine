// This worker only constructs NetworKit inputs and calls its unchanged public APIs.
// It runs separately so upstream global random state, OpenMP settings and unbounded
// convergence loops cannot interfere with another GraphMine request.
#include <boost/json/src.hpp>
#include <omp.h>

#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>

#include <networkit/auxiliary/Random.hpp>
#include <networkit/centrality/Closeness.hpp>
#include <networkit/centrality/EigenvectorCentrality.hpp>
#include <networkit/centrality/HarmonicCloseness.hpp>
#include <networkit/centrality/KatzCentrality.hpp>
#include <networkit/centrality/LocalClusteringCoefficient.hpp>
#include <networkit/community/PLP.hpp>
#include <networkit/distance/Diameter.hpp>
#include <networkit/distance/Eccentricity.hpp>
#include <networkit/global/ClusteringCoefficient.hpp>
#include <networkit/graph/Graph.hpp>

#include "networkit_protocol.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
struct InputLimit : std::runtime_error { using std::runtime_error::runtime_error; };

std::uint64_t natural(const json::value& value) {
  if (value.is_uint64()) return value.as_uint64();
  if (value.is_int64() && value.as_int64() >= 0) return value.as_int64();
  throw std::invalid_argument("Worker expected a nonnegative integer");
}
json::array scores(const std::vector<double>& values) {
  json::array result;
  result.reserve(values.size());
  for (const auto value : values) {
    if (!std::isfinite(value)) throw std::runtime_error("NetworKit returned a non-finite score");
    result.push_back(value);
  }
  return result;
}
json::object execute(const json::object& request) {
  if (natural(request.at("protocol")) != networkit_protocol_version ||
      request.at("source_commit").as_string() != networkit_source_commit)
    throw std::invalid_argument("NetworKit worker protocol or source pin mismatch");
  const auto n = natural(request.at("n"));
  NetworKit::Graph graph(n, request.at("weighted").as_bool(), request.at("directed").as_bool());
  for (const auto& value : request.at("edges").as_array()) {
    const auto& edge = value.as_array();
    const auto u = natural(edge.at(0)), v = natural(edge.at(1));
    const auto weight = edge.at(2).to_number<double>();
    if (u >= n || v >= n || u == v || !std::isfinite(weight) || weight < 0)
      throw std::invalid_argument("Invalid normalized NetworKit edge");
    graph.addEdge(u, v, weight);
  }
  const auto& p = request.at("parameters").as_object();
  const auto operation = request.at("operation").as_string();
  // The initial profiles use one thread. In particular PLP's asynchronous
  // updates otherwise depend on scheduling; this is a declared backend limit.
  omp_set_dynamic(0);
  omp_set_num_threads(1);
  if (p.contains("seed")) Aux::Random::setSeed(natural(p.at("seed")), false);
  json::object result{{"threads", 1}};
  if (operation == "eigenvector") {
    NetworKit::EigenvectorCentrality algorithm(graph, p.at("tolerance").to_number<double>());
    algorithm.run();
    result["scores"] = scores(algorithm.scores());
  } else if (operation == "katz") {
    NetworKit::KatzCentrality algorithm(graph, p.at("alpha").to_number<double>(),
        p.at("beta").to_number<double>(), p.at("tolerance").to_number<double>());
    algorithm.run();
    result["scores"] = scores(algorithm.scores());
  } else if (operation == "closeness") {
    const auto variant = p.at("normalization").as_string() == "wasserman_faust"
        ? NetworKit::ClosenessVariant::GENERALIZED : NetworKit::ClosenessVariant::STANDARD;
    std::unique_ptr<NetworKit::Closeness> algorithm;
    try {
      algorithm = std::make_unique<NetworKit::Closeness>(graph, true, variant);
    } catch (const std::runtime_error& error) {
      // The unchanged constructor rejects STANDARD on disconnected input.
      throw InputLimit(error.what());
    }
    algorithm->run();
    result["scores"] = scores(algorithm->scores());
  } else if (operation == "harmonic") {
    NetworKit::HarmonicCloseness algorithm(graph, p.at("normalized").as_bool());
    algorithm.run();
    result["scores"] = scores(algorithm.scores());
  } else if (operation == "label_propagation") {
    NetworKit::PLP algorithm(graph, 0, natural(p.at("max_iterations")));
    algorithm.run();
    json::array assignment;
    const auto partition = algorithm.getPartition();
    for (NetworKit::node v = 0; v < n; ++v) assignment.push_back(partition.subsetOf(v));
    result["assignment"] = std::move(assignment);
    result["iterations"] = algorithm.numberOfIterations();
  } else if (operation == "eccentricity") {
    json::array eccentricities, farthest;
    for (NetworKit::node v = 0; v < n; ++v) {
      const auto [other, distance] = NetworKit::Eccentricity::getValue(graph, v);
      farthest.push_back(other);
      eccentricities.push_back(distance);
    }
    NetworKit::Diameter diameter(graph, NetworKit::DiameterAlgo::EXACT);
    diameter.run();
    result["eccentricities"] = std::move(eccentricities);
    result["farthest"] = std::move(farthest);
    result["diameter"] = diameter.getDiameter().first;
  } else if (operation == "clustering") {
    NetworKit::LocalClusteringCoefficient algorithm(graph, false);
    algorithm.run();
    const auto values = algorithm.scores();
    result["scores"] = scores(values);
    result["transitivity"] = NetworKit::ClusteringCoefficient::exactGlobal(graph);
    // The upstream avgLocal helper excludes degree-zero/one vertices. The
    // contract instead averages the returned coefficients over every vertex.
    result["average_clustering"] = n ? std::accumulate(values.begin(), values.end(), 0.) / n : 0.;
  } else {
    throw std::invalid_argument("Unknown NetworKit worker operation");
  }
  return result;
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  json::object response{{"protocol", networkit_protocol_version},
                        {"source_commit", networkit_source_commit}};
  try {
    std::ifstream input(argv[1]);
    if (!input) throw std::runtime_error("Cannot read NetworKit worker request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object());
    response["ok"] = true;
  } catch (const InputLimit& error) {
    response["ok"] = false;
    response["error_code"] = "unsupported_input";
    response["error"] = error.what();
  } catch (const std::exception& error) {
    response["ok"] = false;
    response["error_code"] = "backend_failure";
    response["error"] = error.what();
  }
  std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
  output << json::serialize(response);
  return output ? 0 : 2;
}
