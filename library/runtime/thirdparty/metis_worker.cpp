// Canonical integer CSR adapter; the partition algorithm remains upstream.
#include <boost/json/src.hpp>
#include <metis.h>
#include <cmath>
#include <fstream>
#include <stdexcept>
#include <vector>
#include "metis_protocol.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
constexpr idx_t limit = (idx_t{1} << 29) - 1;
idx_t integer(const json::value& value) {
  auto n = value.is_uint64() ? value.as_uint64() :
      value.is_int64() && value.as_int64() >= 0 ? static_cast<std::uint64_t>(value.as_int64()) :
      throw std::invalid_argument("Expected a nonnegative integer");
  if (n > limit) throw std::invalid_argument("METIS integer input exceeds the declared limit");
  return static_cast<idx_t>(n);
}
json::object execute(const json::object& request) {
  static_assert(sizeof(idx_t) == 8 && sizeof(real_t) == 8);
  if (integer(request.at("protocol")) != metis_protocol_version ||
      request.at("source_commit").as_string() != metis_source_commit ||
      request.at("gklib_commit").as_string() != gklib_source_commit)
    throw std::invalid_argument("METIS worker protocol or source pin mismatch");
  idx_t n = integer(request.at("n")), constraints = 1;
  const auto& parameters = request.at("parameters").as_object();
  idx_t k = integer(parameters.at("num_parts"));
  if (k < 2 || k > n) throw std::invalid_argument("Invalid METIS partition count");
  const auto& edges = request.at("edges").as_array();
  if (edges.size() > static_cast<std::size_t>(limit)) throw std::invalid_argument("Too many METIS edges");
  std::vector<idx_t> offsets(n + 1), adjacency(2 * edges.size()), costs(2 * edges.size());
  idx_t edge_sum = 0;
  for (const auto& item : edges) {
    const auto& edge = item.as_array();
    auto u = integer(edge.at(0)), v = integer(edge.at(1)), w = integer(edge.at(2));
    if (u >= v || v >= n || w < 1 || w > limit - edge_sum)
      throw std::invalid_argument("Invalid METIS normalized edge");
    ++offsets[u + 1]; ++offsets[v + 1]; edge_sum += w;
  }
  for (idx_t v = 0; v < n; ++v) offsets[v + 1] += offsets[v];
  auto cursor = offsets;
  for (const auto& item : edges) {
    const auto& edge = item.as_array();
    auto u = integer(edge.at(0)), v = integer(edge.at(1)), w = integer(edge.at(2));
    adjacency[cursor[u]] = v; costs[cursor[u]++] = w;
    adjacency[cursor[v]] = u; costs[cursor[v]++] = w;
  }
  const auto& values = parameters.at("vertex_weights").as_array();
  if (values.size() != static_cast<std::size_t>(n)) throw std::invalid_argument("Invalid METIS vertex weights");
  std::vector<idx_t> weights(n), assignment(n);
  idx_t total = 0;
  for (idx_t v = 0; v < n; ++v) {
    weights[v] = integer(values[v]);
    if (weights[v] < 1 || weights[v] > limit - total) throw std::invalid_argument("Invalid METIS weight sum");
    total += weights[v];
  }
  real_t imbalance = parameters.at("upper_ratio").to_number<double>();
  if (!std::isfinite(imbalance) || imbalance < 1) throw std::invalid_argument("Invalid METIS imbalance bound");
  idx_t options[METIS_NOPTIONS], cut = 0;
  METIS_SetDefaultOptions(options);
  options[METIS_OPTION_NUMBERING] = 0;
  options[METIS_OPTION_SEED] = 0;
  options[METIS_OPTION_OBJTYPE] = METIS_OBJTYPE_CUT;
  options[METIS_OPTION_DBGLVL] = 0;
  const auto code = METIS_PartGraphKway(&n, &constraints, offsets.data(), adjacency.data(),
      weights.data(), nullptr, costs.data(), &k, nullptr, &imbalance, options, &cut, assignment.data());
  if (code == METIS_ERROR_MEMORY) throw std::bad_alloc();
  if (code != METIS_OK) throw std::runtime_error("METIS_PartGraphKway failed: " + std::to_string(code));
  json::array result;
  for (auto label : assignment) {
    if (label < 0 || label >= k) throw std::runtime_error("METIS returned an invalid part label");
    result.push_back(label);
  }
  return {{"assignment", std::move(result)}, {"edge_cut", cut}};
}
}

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  using namespace graphmine::runtime;
  json::object response{{"protocol", metis_protocol_version}, {"source_commit", metis_source_commit},
                        {"gklib_commit", gklib_source_commit}};
  try {
    std::ifstream input(argv[1]);
    if (!input) throw std::runtime_error("Cannot read METIS worker request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object());
    response["ok"] = true;
  } catch (const std::bad_alloc&) {
    response["ok"] = false; response["error_code"] = "resource_limit";
    response["error"] = "METIS worker allocation failed";
  } catch (const std::exception& error) {
    response["ok"] = false; response["error_code"] = "backend_failure"; response["error"] = error.what();
  }
  std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
  output << json::serialize(response);
  return output ? 0 : 2;
}
