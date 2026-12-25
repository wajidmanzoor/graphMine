// Convert canonical normalized edges and call unchanged LAGraph C APIs.
// A separate process bounds upstream global state and non-interruptible calls.
#include <boost/json/src.hpp>
#include <LAGraph.h>
#include <LAGraphX.h>

#include <cmath>
#include <fstream>
#include <limits>
#include <map>
#include <numeric>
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
struct MatrixSet {
  std::vector<GrB_Matrix> matrices;
  explicit MatrixSet(std::size_t n) : matrices(n, nullptr) {}
  ~MatrixSet() { for (auto& matrix : matrices) GrB_Matrix_free(&matrix); }
};

json::object execute(const json::object& request) {
  if (natural(request.at("protocol")) != lagraph_protocol_version ||
      request.at("source_commit").as_string() != lagraph_source_commit ||
      request.at("graphblas_commit").as_string() != graphblas_source_commit)
    throw std::invalid_argument("LAGraph worker protocol or source pin mismatch");
  const auto n = natural(request.at("n"));
  if (n > GrB_INDEX_MAX || n > std::numeric_limits<std::size_t>::max())
    throw InputLimit("Vertex count exceeds the GraphBLAS index range");
  const bool directed=request.at("directed").as_bool();
  const auto operation = request.at("operation").as_string();
  if (request.at("weighted").as_bool() || (directed && operation!="pagerank" && operation!="betweenness"))
    throw InputLimit("This LAGraph operation requires simple unweighted topology and its declared direction");
  Session session;
  Data data;
  check(GrB_Matrix_new(&data.matrix, GrB_BOOL, n, n));
  // LAGraph requires row-major storage, including singleton matrices.
  check(GxB_Matrix_Option_set_INT32(data.matrix, GxB_FORMAT, GxB_BY_ROW));
  std::vector<std::uint64_t> degree(n, 0);
  for (const auto& value : request.at("edges").as_array()) {
    const auto& edge = value.as_array();
    const auto u = natural(edge.at(0)), v = natural(edge.at(1));
    if (u >= n || v >= n || u == v || (!directed && u > v) || edge.at(2).to_number<double>() != 1.)
      throw std::invalid_argument("Invalid normalized LAGraph edge");
    bool existing = false;
    if (GrB_Matrix_extractElement_BOOL(&existing, data.matrix, u, v) != GrB_NO_VALUE)
      throw std::invalid_argument("Duplicate normalized LAGraph edge");
    check(GrB_Matrix_setElement_BOOL(data.matrix, true, u, v));
    if(!directed)check(GrB_Matrix_setElement_BOOL(data.matrix, true, v, u));
    ++degree[u]; if(!directed)++degree[v];
  }
  check(LAGraph_New(&data.graph, &data.matrix, directed?LAGraph_ADJACENCY_DIRECTED:LAGraph_ADJACENCY_UNDIRECTED, session.message), session.message);
  const auto& parameters = request.at("parameters").as_object();
  json::object result{{"threads", 1}, {"jit", false}};
  if(operation=="components" || operation=="triangles" || operation=="truss" ||
     operation=="mis" || operation=="betweenness" || operation=="pagerank") {
    check(LAGraph_Cached_IsSymmetricStructure(data.graph,session.message),session.message);
    check(LAGraph_Cached_NSelfEdges(data.graph,session.message),session.message);
    check(LAGraph_Cached_OutDegree(data.graph,session.message),session.message);
    // For undirected graphs the original APIs use A directly; Cached_AT then
    // reports LAGRAPH_CACHE_NOT_NEEDED rather than creating a transpose.
    if(directed && (operation=="betweenness" || operation=="pagerank"))check(LAGraph_Cached_AT(data.graph,session.message),session.message);
    if(operation=="triangles") {
      std::uint64_t count=0;check(LAGraph_TriangleCount(&count,data.graph,session.message),session.message);
      result["count"]=count;
    } else if(operation=="components") {
      json::array labels;
      if(n) {
        check(LAGr_ConnectedComponents(&data.values,data.graph,session.message),session.message);
        for(GrB_Index v=0;v<n;++v){std::uint64_t label=0;check(GrB_Vector_extractElement_UINT64(&label,data.values,v));labels.push_back(label);}
      }
      result["values"]=labels;
    } else if(operation=="mis") {
      json::array selected;
      if(n) {
        check(LAGraph_MaximalIndependentSet(&data.values,data.graph,natural(parameters.at("seed")),nullptr,session.message),session.message);
        for(GrB_Index v=0;v<n;++v){bool member=false;auto code=GrB_Vector_extractElement_BOOL(&member,data.values,v);if(code!=GrB_NO_VALUE)check(code);if(member)selected.push_back(v);}
      }
      result["vertices"]=selected;
    } else if(operation=="truss") {
      if(n>512 || request.at("edges").as_array().size()>100000)throw InputLimit("LAGraph AllKTruss profile is bounded to 512 vertices and 100000 simple edges");
      const auto size=std::max<std::uint64_t>(4,n+2);MatrixSet sets(size);
      std::vector<std::int64_t> triangles(size),edges(size),steps(size);std::int64_t kmax=0;
      check(LAGraph_AllKTruss(sets.matrices.data(),&kmax,triangles.data(),edges.data(),steps.data(),data.graph,session.message),session.message);
      if(kmax<3 || kmax>=size)throw std::runtime_error("Invalid original AllKTruss range");
      // Decode upstream membership matrices; no support peeling is implemented here.
      std::map<std::pair<GrB_Index,GrB_Index>,std::uint32_t> numbers;
      for(const auto& value:request.at("edges").as_array()){const auto& e=value.as_array();numbers[{natural(e[0]),natural(e[1])}]=2;}
      for(std::int64_t k=3;k<kmax;++k) {
        GrB_Index count=0;check(GrB_Matrix_nvals(&count,sets.matrices[k]));
        std::vector<GrB_Index> u(count),v(count);std::vector<std::uint32_t> support(count);
        check(GrB_Matrix_extractTuples_UINT32(u.data(),v.data(),support.data(),&count,sets.matrices[k]));
        for(GrB_Index i=0;i<count;++i)if(u[i]<v[i])numbers.at({u[i],v[i]})=static_cast<std::uint32_t>(k);
      }
      json::array rows;for(const auto& item:numbers)rows.push_back(json::array{item.first.first,item.first.second,item.second});
      result["edges"]=rows;
    } else {
      json::array scores;
      if(n) {
        if(operation=="betweenness") {
          if(n>2048)throw InputLimit("All-source LAGraph betweenness is bounded to 2048 vertices");
          std::vector<GrB_Index> sources(n);std::iota(sources.begin(),sources.end(),0);
          check(LAGr_Betweenness(&data.values,data.graph,sources.data(),static_cast<std::int32_t>(n),session.message),session.message);
        } else {
          int iterations=0;
          check(LAGr_PageRank(&data.values,&iterations,data.graph,parameters.at("alpha").to_number<float>(),
            parameters.at("tolerance").to_number<float>(),parameters.at("max_iterations").to_number<int>(),session.message),session.message);
          result["iterations"]=iterations;
        }
        for(GrB_Index v=0;v<n;++v){double score=0;auto code=GrB_Vector_extractElement_FP64(&score,data.values,v);if(code!=GrB_NO_VALUE)check(code);if(!std::isfinite(score))throw std::runtime_error("Nonfinite LAGraph score");scores.push_back(score);}
      }
      result["values"]=scores;
    }
  } else if (operation == "label_propagation") {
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
