#include <boost/json/src.hpp>
#include <pruned_landmark_labeling.h>
#include <fstream>
#include <stdexcept>

namespace json = boost::json;
constexpr const char* source_pin = "1fd136a12c7a073ac686d197a2397cd36e975973";

int integer(const json::value& value) {
  const auto n = value.is_uint64() ? value.as_uint64()
      : value.is_int64() && value.as_int64() >= 0 ? static_cast<std::uint64_t>(value.as_int64())
      : throw std::invalid_argument("Expected nonnegative dense vertex ID");
  if (n > 98) throw std::invalid_argument("PLL vertex bound exceeded");
  return static_cast<int>(n);
}

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  json::object response{{"protocol", 1}, {"source_commit", source_pin}};
  try {
    std::ifstream input(argv[1]);
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    const auto request = json::parse(text).as_object();
    if (request.at("source_commit") != source_pin || request.at("protocol") != 1)
      throw std::invalid_argument("PLL source/protocol mismatch");
    const int n = integer(request.at("n"));
    std::vector<std::pair<int, int>> edges;
    for (const auto& item : request.at("edges").as_array()) {
      const auto& edge = item.as_array();
      const int u = integer(edge.at(0)), v = integer(edge.at(1));
      if (u >= v || v >= n) throw std::invalid_argument("Invalid normalized PLL edge");
      edges.emplace_back(u, v);
    }
    const auto& pairs = request.at("parameters").as_object().at("pairs").as_array();
    if (pairs.size() > 10000) throw std::invalid_argument("PLL query batch exceeds declared bound");
    PrunedLandmarkLabeling<> solver;
    std::srand(0);
    if (!edges.empty() && !solver.ConstructIndex(edges))
      throw std::runtime_error("Original PLL index construction failed");
    json::array distances;
    for (const auto& item : pairs) {
      const auto& pair = item.as_array();
      const int u = integer(pair.at(0)), v = integer(pair.at(1));
      if (u >= n || v >= n) throw std::invalid_argument("PLL query vertex is outside the graph");
      // The original query handles trailing isolates, including an empty index.
      const int distance = solver.QueryDistance(u, v);
      distances.push_back(distance == INT_MAX ? json::value(nullptr) : json::value(distance));
    }
    response["result"] = json::object{{"distances", distances}, {"indexed_vertex_slots", solver.GetNumVertices()}};
    response["ok"] = true;
  } catch (const std::bad_alloc&) {
    response["ok"] = false; response["error_code"] = "resource_limit"; response["error"] = "PLL allocation failed";
  } catch (const std::exception& error) {
    response["ok"] = false; response["error_code"] = "backend_failure"; response["error"] = error.what();
  }
  std::ofstream output(argv[2]); output << json::serialize(response);
  return output ? 0 : 2;
}
