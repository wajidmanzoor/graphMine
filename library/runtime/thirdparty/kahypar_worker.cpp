// Canonical incidence conversion only; partitioning runs unchanged upstream.
#include <boost/json/src.hpp>
#include <libkahypar.h>
#include <fstream>
#include <stdexcept>
#include <vector>
#include "kahypar_protocol.hpp"
#include "kahypar_configs.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
constexpr std::uint64_t limit = (std::uint64_t{1} << 29) - 1;
std::uint64_t natural(const json::value& value) {
  const auto n = value.is_uint64() ? value.as_uint64() :
      value.is_int64() && value.as_int64() >= 0 ? static_cast<std::uint64_t>(value.as_int64()) :
      throw std::invalid_argument("Expected a nonnegative integer");
  if (n > limit) throw std::invalid_argument("KaHyPar integer input exceeds declared limits");
  return n;
}
struct Session {
  kahypar_context_t* context = kahypar_context_new();
  Session() { if (!context) throw std::bad_alloc(); }
  ~Session() { kahypar_context_free(context); }
};
json::object execute(const json::object& request) {
  if (natural(request.at("protocol")) != kahypar_protocol_version ||
      request.at("source_commit").as_string() != kahypar_source_commit ||
      request.at("program_options_commit").as_string() != program_options_source_commit)
    throw std::invalid_argument("KaHyPar worker source or protocol mismatch");
  const auto n = natural(request.at("n"));
  const auto& parameters = request.at("parameters").as_object();
  const auto k = natural(parameters.at("num_parts"));
  const auto upper = natural(parameters.at("upper_weight"));
  if (k < 1 || k > n || upper < 1) throw std::invalid_argument("Invalid KaHyPar partition bounds");
  const auto& values = parameters.at("vertex_weights").as_array();
  if (values.size() != n) throw std::invalid_argument("Invalid vertex-weight length");
  std::vector<kahypar_hypernode_weight_t> weights;
  std::uint64_t sum = 0;
  for (const auto& value : values) {
    const auto w = natural(value);
    if (!w || w > limit - sum) throw std::invalid_argument("Invalid vertex-weight total");
    weights.push_back(w); sum += w;
  }
  const auto& edges = request.at("edges").as_array();
  std::vector<size_t> offsets{0};
  std::vector<kahypar_hypernode_id_t> pins;
  std::vector<kahypar_hyperedge_weight_t> costs;
  for (const auto& value : edges) {
    const auto& edge = value.as_array();
    const auto w = natural(edge.at(0));
    const auto& vertices = edge.at(1).as_array();
    if (!w || vertices.empty() || vertices.size() > limit - pins.size())
      throw std::invalid_argument("Invalid weighted hyperedge");
    for (const auto& vertex : vertices) {
      const auto v = natural(vertex);
      if (v >= n) throw std::invalid_argument("Hyperedge endpoint out of range");
      pins.push_back(v);
    }
    offsets.push_back(pins.size()); costs.push_back(w);
  }
  const auto objective = parameters.at("objective").as_string();
  if (objective != "cut_net" && objective != "connectivity_minus_one")
    throw std::invalid_argument("Unknown hypergraph objective");
  Session session;
  kahypar_configure_context_from_string(session.context,
      objective == "cut_net" ? kahypar_cut_configuration : kahypar_km1_configuration);
  kahypar_set_seed(session.context, 0);
  kahypar_supress_output(session.context, true);
  const std::vector<kahypar_hypernode_weight_t> bounds(k, upper);
  kahypar_set_custom_target_block_weights(k, bounds.data(), session.context);
  std::vector<kahypar_partition_id_t> assignment(n, -1);
  kahypar_hyperedge_weight_t cost = -1;
  kahypar_partition(n, edges.size(), 0, k, weights.data(), costs.data(), offsets.data(),
      pins.data(), &cost, session.context, assignment.data());
  json::array output;
  for (const auto label : assignment) {
    if (label < 0 || static_cast<std::uint64_t>(label) >= k) throw std::runtime_error("Invalid returned part label");
    output.push_back(label);
  }
  return {{"assignment", std::move(output)}, {"objective_value", cost}};
}
}
int main(int argc, char** argv) {
  if (argc != 3) return 2;
  using namespace graphmine::runtime;
  json::object response{{"protocol", kahypar_protocol_version}, {"source_commit", kahypar_source_commit},
                        {"program_options_commit", program_options_source_commit}};
  try {
    std::ifstream input(argv[1]);
    if (!input) throw std::runtime_error("Cannot read KaHyPar request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object()); response["ok"] = true;
  } catch (const std::bad_alloc&) {
    response["ok"] = false; response["error_code"] = "resource_limit"; response["error"] = "KaHyPar allocation failed";
  } catch (const std::exception& error) {
    response["ok"] = false; response["error_code"] = "backend_failure"; response["error"] = error.what();
  }
  std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
  output << json::serialize(response);
  return output ? 0 : 2;
}
