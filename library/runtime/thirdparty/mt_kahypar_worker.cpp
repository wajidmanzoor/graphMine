// Canonical incidence conversion only; partitioning runs unchanged upstream.
#include <boost/json/src.hpp>
#include <mtkahypar.h>
#include <fstream>
#include <stdexcept>
#include <vector>
#include "mt_kahypar_protocol.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
constexpr std::uint64_t limit = (std::uint64_t{1} << 29) - 1;
std::uint64_t natural(const json::value& value) {
  const auto n = value.is_uint64() ? value.as_uint64() :
      value.is_int64() && value.as_int64() >= 0 ? static_cast<std::uint64_t>(value.as_int64()) :
      throw std::invalid_argument("Expected a nonnegative integer");
  if (n > limit) throw std::invalid_argument("Mt-KaHyPar integer input exceeds declared limits");
  return n;
}
struct Session {
  mt_kahypar_context_t* context = nullptr;
  mt_kahypar_hypergraph_t graph{nullptr, NULLPTR_HYPERGRAPH};
  mt_kahypar_partitioned_hypergraph_t partition{nullptr, NULLPTR_PARTITION};
  mt_kahypar_error_t error{};
  Session() { mt_kahypar_initialize(1, false); }
  void check() {
    if (error.status != SUCCESS) throw std::runtime_error(error.msg ? error.msg : "Mt-KaHyPar failed");
  }
  ~Session() {
    if (partition.partitioned_hg) mt_kahypar_free_partitioned_hypergraph(partition);
    if (graph.hypergraph) mt_kahypar_free_hypergraph(graph);
    if (context) mt_kahypar_free_context(context);
    mt_kahypar_free_error_content(&error);
    mt_kahypar_terminate();
  }
};
json::object execute(const json::object& request) {
  if (natural(request.at("protocol")) != mt_kahypar_protocol_version ||
      request.at("source_commit").as_string() != mt_kahypar_source_commit ||
      request.at("tbb_commit").as_string() != tbb_source_commit)
    throw std::invalid_argument("Mt-KaHyPar worker source or protocol mismatch");
  const auto n = natural(request.at("n"));
  const auto& parameters = request.at("parameters").as_object();
  const auto k = natural(parameters.at("num_parts"));
  const auto upper = natural(parameters.at("upper_weight"));
  if (k < 1 || k > n || upper < 1) throw std::invalid_argument("Invalid Mt-KaHyPar partition bounds");
  const auto& values = parameters.at("vertex_weights").as_array();
  if (values.size() != n) throw std::invalid_argument("Invalid vertex-weight length");
  std::vector<mt_kahypar_hypernode_weight_t> weights;
  std::uint64_t sum = 0;
  for (const auto& value : values) {
    const auto w = natural(value);
    if (!w || w > limit - sum) throw std::invalid_argument("Invalid vertex-weight total");
    weights.push_back(w); sum += w;
  }
  const auto& edges = request.at("edges").as_array();
  std::vector<size_t> offsets{0};
  std::vector<mt_kahypar_hypernode_id_t> pins;
  std::vector<mt_kahypar_hyperedge_weight_t> costs;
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
  session.context = mt_kahypar_context_from_preset(DETERMINISTIC);
  if (!session.context) throw std::runtime_error("Cannot initialize Mt-KaHyPar context");
  mt_kahypar_set_seed(0);
  mt_kahypar_set_partitioning_parameters(session.context, k, 0, objective == "cut_net" ? CUT : KM1);
  mt_kahypar_set_context_parameter(session.context, VERBOSE, "0", &session.error); session.check();
  const std::vector<mt_kahypar_hypernode_weight_t> bounds(k, upper);
  mt_kahypar_set_individual_target_block_weights(session.context, k, bounds.data());
  session.graph = mt_kahypar_create_hypergraph(session.context, n, edges.size(), offsets.data(),
      pins.data(), costs.data(), weights.data(), &session.error); session.check();
  if (!session.graph.hypergraph) throw std::runtime_error("Mt-KaHyPar did not create a hypergraph");
  session.partition = mt_kahypar_partition(session.graph, session.context, &session.error); session.check();
  if (!session.partition.partitioned_hg) throw std::runtime_error("Mt-KaHyPar did not return a partition");
  std::vector<mt_kahypar_partition_id_t> assignment(n);
  mt_kahypar_get_partition(session.partition, assignment.data());
  json::array output;
  for (const auto label : assignment) {
    if (label < 0 || static_cast<std::uint64_t>(label) >= k) throw std::runtime_error("Invalid returned part label");
    output.push_back(label);
  }
  const auto cost = objective == "cut_net" ? mt_kahypar_cut(session.partition) : mt_kahypar_km1(session.partition);
  return {{"assignment", std::move(output)}, {"objective_value", cost}};
}
}
int main(int argc, char** argv) {
  if (argc != 3) return 2;
  using namespace graphmine::runtime;
  json::object response{{"protocol", mt_kahypar_protocol_version}, {"source_commit", mt_kahypar_source_commit},
                        {"tbb_commit", tbb_source_commit}};
  try {
    std::ifstream input(argv[1]);
    if (!input) throw std::runtime_error("Cannot read Mt-KaHyPar request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object()); response["ok"] = true;
  } catch (const std::bad_alloc&) {
    response["ok"] = false; response["error_code"] = "resource_limit"; response["error"] = "Mt-KaHyPar allocation failed";
  } catch (const std::exception& error) {
    response["ok"] = false; response["error_code"] = "backend_failure"; response["error"] = error.what();
  }
  std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
  output << json::serialize(response);
  return output ? 0 : 2;
}
