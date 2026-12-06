// Convert canonical normalized edges and call unchanged LAGraph C APIs.
// A separate process bounds upstream global state and non-interruptible calls.
#include <boost/json/src.hpp>
#include <LAGraph.h>
#include <LAGraphX.h>

#include <cmath>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

#include "lagraph_protocol.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
struct InputLimit : std::runtime_error { using std::runtime_error::runtime_error; };
void check(int code, const char* message = "") {
  if (code == GrB_SUCCESS) return;
  if (code == GrB_OUT_OF_MEMORY) throw std::bad_alloc();
  throw std::runtime_error("LAGraph/GraphBLAS status " + std::to_string(code) + ": " + message);
}
std::uint64_t natural(const json::value& value) {
  if (value.is_uint64()) return value.as_uint64();
  if (value.is_int64() && value.as_int64() >= 0) return value.as_int64();
  throw std::invalid_argument("Worker expected a nonnegative integer");
}
struct Session {
  char message[LAGRAPH_MSG_LEN]{};
  Session() { check(LAGraph_Init(message), message); }
  ~Session() { LAGraph_Finalize(message); }
};
struct Data {
  GrB_Matrix matrix = nullptr;
  LAGraph_Graph graph = nullptr;
  GrB_Vector values = nullptr;
  ~Data() {
    GrB_Vector_free(&values);
    LAGraph_Delete(&graph, nullptr);
    GrB_Matrix_free(&matrix);
  }
};

json::object execute(const json::object& request) {
  if (natural(request.at("protocol")) != lagraph_protocol_version ||
      request.at("source_commit").as_string() != lagraph_source_commit ||
      request.at("graphblas_commit").as_string() != graphblas_source_commit)
    throw std::invalid_argument("LAGraph worker protocol or source pin mismatch");
  const auto n = natural(request.at("n"));
  if (n > GrB_INDEX_MAX || n > std::numeric_limits<std::size_t>::max())
    throw InputLimit("Vertex count exceeds the GraphBLAS index range");
  if (request.at("directed").as_bool() || request.at("weighted").as_bool())
    throw InputLimit("These LAGraph profiles require a simple unweighted undirected projection");
  Session session;
  Data data;
  check(GrB_Matrix_new(&data.matrix, GrB_BOOL, n, n));
  // LAGraph requires row-major storage, including singleton matrices.
  check(GxB_Matrix_Option_set_INT32(data.matrix, GxB_FORMAT, GxB_BY_ROW));
  std::vector<std::uint64_t> degree(n, 0);
  for (const auto& value : request.at("edges").as_array()) {
    const auto& edge = value.as_array();
    const auto u = natural(edge.at(0)), v = natural(edge.at(1));
    if (u >= n || v >= n || u >= v || edge.at(2).to_number<double>() != 1.)
      throw std::invalid_argument("Invalid normalized LAGraph edge");
    bool existing = false;
    if (GrB_Matrix_extractElement_BOOL(&existing, data.matrix, u, v) != GrB_NO_VALUE)
      throw std::invalid_argument("Duplicate normalized LAGraph edge");
    check(GrB_Matrix_setElement_BOOL(data.matrix, true, u, v));
    check(GrB_Matrix_setElement_BOOL(data.matrix, true, v, u));
    ++degree[u]; ++degree[v];
  }
  check(LAGraph_New(&data.graph, &data.matrix, LAGraph_ADJACENCY_UNDIRECTED, session.message), session.message);
  const auto& parameters = request.at("parameters").as_object();
  const auto operation = request.at("operation").as_string();
  json::object result{{"threads", 1}, {"jit", false}};
  if (operation == "label_propagation") {
    const auto limit = natural(parameters.at("max_iterations"));
    if (!limit || limit > static_cast<std::uint64_t>(std::numeric_limits<int>::max()))
      throw InputLimit("LAGraph label-propagation iteration limit must fit a positive int");
    check(LAGraph_cdlp(&data.values, data.graph, static_cast<int>(limit), session.message), session.message);
    json::array labels;
    for (GrB_Index v = 0; v < n; ++v) {
      std::uint64_t label = 0;
      check(GrB_Vector_extractElement_UINT64(&label, data.values, v));
      if (label >= n) throw std::runtime_error("LAGraph returned an invalid community label");
      labels.push_back(label);
    }
    result["assignment"] = std::move(labels);
    // The upstream API does not report iterations or convergence status.
    result["iterations"] = nullptr;
  } else if (operation == "clustering") {
    // Bound integer intermediates before invoking upstream triangle counting.
    // Degrees are normalization metadata, not a replacement triangle solver.
    std::uint64_t wedges = 0;
    const auto maximum = static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max());
    for (auto d : degree) {
      if (d < 2) continue;
      const auto left = d % 2 ? d : d / 2;
      const auto right = d % 2 ? (d - 1) / 2 : d - 1;
      if (left > (maximum - wedges) / right)
        throw InputLimit("Total wedge count exceeds the supported signed 64-bit triangle-count range");
      wedges += left * right;
    }
    check(LAGraph_Cached_IsSymmetricStructure(data.graph, session.message), session.message);
    check(LAGraph_Cached_NSelfEdges(data.graph, session.message), session.message);
    check(LAGraph_lcc(&data.values, data.graph, session.message), session.message);
    json::array scores;
    long double sum = 0;
    for (GrB_Index v = 0; v < n; ++v) {
      double value = 0;
      const auto code = GrB_Vector_extractElement_FP64(&value, data.values, v);
      if (code != GrB_NO_VALUE) check(code);
      if (!std::isfinite(value) || value < 0 || value > 1)
        throw std::runtime_error("LAGraph returned an invalid clustering coefficient");
      scores.push_back(value);
      sum += value;
    }
    std::uint64_t triangles = 0;
    check(LAGraph_TriangleCount(&triangles, data.graph, session.message), session.message);
    if (triangles > wedges / 3) throw std::runtime_error("LAGraph triangle count exceeds the wedge bound");
    result["scores"] = std::move(scores);
    result["transitivity"] = wedges ? static_cast<double>(3.L * triangles / wedges) : 0.;
    result["average_clustering"] = n ? static_cast<double>(sum / n) : 0.;
    result["triangles"] = triangles;
  } else {
    throw std::invalid_argument("Unknown LAGraph worker operation");
  }
  return result;
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  json::object response{{"protocol", graphmine::runtime::lagraph_protocol_version},
      {"source_commit", graphmine::runtime::lagraph_source_commit},
      {"graphblas_commit", graphmine::runtime::graphblas_source_commit}};
  try {
    std::ifstream input(argv[1]);
    if (!input) throw std::runtime_error("Cannot read LAGraph worker request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object());
    response["ok"] = true;
  } catch (const InputLimit& error) {
    response["ok"] = false; response["error_code"] = "unsupported_input"; response["error"] = error.what();
  } catch (const std::bad_alloc&) {
    response["ok"] = false; response["error_code"] = "resource_limit"; response["error"] = "LAGraph worker memory allocation failed";
  } catch (const std::exception& error) {
    response["ok"] = false; response["error_code"] = "backend_failure"; response["error"] = error.what();
  }
  std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
  output << json::serialize(response);
  return output ? 0 : 2;
}
