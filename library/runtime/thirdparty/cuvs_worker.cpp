// JSON/row-major tensor conversion only; index construction/search remain upstream.
#include <boost/json/src.hpp>
#include <cuvs/neighbors/ivf_flat.h>
#include <cuvs/neighbors/cagra.h>
#include <cuvs/neighbors/hnsw.h>
#include <cuvs/neighbors/nn_descent.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <set>
#include <stdexcept>
#include <vector>
#include "cuvs_protocol.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
void check(cuvsError_t code) {
  if (code != CUVS_SUCCESS) throw std::runtime_error(cuvsGetLastErrorText() ? cuvsGetLastErrorText() : "cuVS call failed");
}
void cuda_check(cudaError_t code) {
  if (code != cudaSuccess) throw std::runtime_error(cudaGetErrorString(code));
}
struct DeviceBuffer {
  void* data = nullptr;
  explicit DeviceBuffer(std::size_t bytes) { cuda_check(cudaMalloc(&data, bytes)); }
  ~DeviceBuffer() { cudaFree(data); }
};
struct Resources {
  cuvsResources_t resource = 0;
  cuvsIvfFlatIndexParams_t build = nullptr;
  cuvsIvfFlatSearchParams_t search = nullptr;
  cuvsIvfFlatIndex_t index = nullptr;
  Resources() = default;
  ~Resources() {
    if (index) cuvsIvfFlatIndexDestroy(index);
    if (search) cuvsIvfFlatSearchParamsDestroy(search);
    if (build) cuvsIvfFlatIndexParamsDestroy(build);
    if (resource) cuvsResourcesDestroy(resource);
  }
};
DLManagedTensor tensor(void* data, std::int64_t* shape, std::uint8_t code, std::uint8_t bits) {
  DLManagedTensor result{};
  result.dl_tensor.data = data;
  result.dl_tensor.device = {kDLCUDA, 0};
  result.dl_tensor.ndim = 2;
  result.dl_tensor.dtype = {code, bits, 1};
  result.dl_tensor.shape = shape;
  return result;
}
// A cuVS index may retain its dataset. Release the index before its owner
// and release both before the cuVS resource and the original buffers.
struct GraphIndex {
  cuvsResources_t resource = 0;
  cuvsDataset_t padded = nullptr;
  cuvsCagraIndexParams_t cagra_build = nullptr;
  cuvsCagraSearchParams_t cagra_search = nullptr;
  cuvsCagraIndex_t cagra = nullptr;
  cuvsHnswIndexParams_t hnsw_build = nullptr;
  cuvsHnswSearchParams_t hnsw_search = nullptr;
  cuvsHnswIndex_t hnsw = nullptr;
  cuvsNNDescentIndexParams_t descent_build = nullptr;
  cuvsNNDescentIndex_t descent = nullptr;
  ~GraphIndex() {
    if (descent) cuvsNNDescentIndexDestroy(descent);
    if (descent_build) cuvsNNDescentIndexParamsDestroy(descent_build);
    if (hnsw) cuvsHnswIndexDestroy(hnsw);
    if (hnsw_search) cuvsHnswSearchParamsDestroy(hnsw_search);
    if (hnsw_build) cuvsHnswIndexParamsDestroy(hnsw_build);
    if (cagra) cuvsCagraIndexDestroy(cagra);
    if (cagra_search) cuvsCagraSearchParamsDestroy(cagra_search);
    if (cagra_build) cuvsCagraIndexParamsDestroy(cagra_build);
    if (padded) cuvsDatasetDestroy(padded);
    if (resource) cuvsResourcesDestroy(resource);
  }
};
template<class Index>
json::array exclude_self(const std::vector<Index>& output, std::size_t n, std::size_t width) {
  json::array rows;
  for (std::size_t i = 0; i < n; ++i) {
    json::array row;
    std::set<Index> seen;
    for (std::size_t j = 0; j < width; ++j) {
      const auto id = output[i * width + j];
      if (id >= n || !seen.insert(id).second)
        throw std::runtime_error("cuVS returned an invalid or repeated graph-index candidate");
      if (id != i) row.push_back(id);
    }
    rows.push_back(std::move(row));
  }
  return rows;
}
json::object graph_index(std::vector<float>& input, std::size_t n, std::size_t dimension,
                         std::size_t width, const json::string& backend) {
  std::int64_t data_shape[] = {static_cast<std::int64_t>(n), static_cast<std::int64_t>(dimension)};
  std::int64_t result_shape[] = {static_cast<std::int64_t>(n), static_cast<std::int64_t>(width)};
  if (backend == "cuvs-nn-descent") {
    // NN-Descent constructs the neighbor graph itself. No index search or pruning.
    std::vector<std::uint32_t> output(n * width);
    auto dataset = tensor(input.data(), data_shape, kDLFloat, 32);
    auto ids = tensor(output.data(), result_shape, kDLUInt, 32);
    dataset.dl_tensor.device = ids.dl_tensor.device = {kDLCPU, 0};
    GraphIndex state;
    check(cuvsResourcesCreate(&state.resource));
    check(cuvsNNDescentIndexParamsCreate(&state.descent_build));
    check(cuvsNNDescentIndexCreate(&state.descent));
    auto& params = *state.descent_build;
    params.metric = L2Expanded;
    params.graph_degree = width;
    params.intermediate_graph_degree = 64;
    params.return_distances = false;
    params.dist_comp_dtype = NND_DIST_COMP_FP32;
    check(cuvsNNDescentBuild(state.resource, state.descent_build, &dataset, nullptr, state.descent));
    check(cuvsNNDescentIndexGetGraph(state.resource, state.descent, &ids));
    check(cuvsStreamSync(state.resource));
    return {{"backend", backend}, {"neighbors", exclude_self(output, n, width)},
            {"index_parameters", {{"graph_degree", params.graph_degree},
              {"intermediate_graph_degree", params.intermediate_graph_degree},
              {"max_iterations", params.max_iterations}, {"dist_comp_dtype", "FP32"},
              {"termination_threshold", params.termination_threshold}}}};
  }
  if (backend == "cuvs-cagra") {
    std::vector<std::uint32_t> output(n * width);
    DeviceBuffer data(input.size() * sizeof(float)), neighbors(output.size() * sizeof(std::uint32_t)),
                 distances(output.size() * sizeof(float));
    cuda_check(cudaMemcpy(data.data, input.data(), input.size() * sizeof(float), cudaMemcpyHostToDevice));
    auto dataset = tensor(data.data, data_shape, kDLFloat, 32);
    auto ids = tensor(neighbors.data, result_shape, kDLUInt, 32);
    auto values = tensor(distances.data, result_shape, kDLFloat, 32);
    GraphIndex state;
    check(cuvsResourcesCreate(&state.resource));
    check(cuvsCagraIndexParamsCreate(&state.cagra_build));
    check(cuvsCagraSearchParamsCreate(&state.cagra_search));
    check(cuvsCagraIndexCreate(&state.cagra));
    state.cagra_build->metric = L2Expanded;
    state.cagra_build->build_algo = NN_DESCENT;
    state.cagra_build->graph_degree = 32;
    state.cagra_build->intermediate_graph_degree = 64;
    state.cagra_search->itopk_size = 64;
    // The owning padding factory rejects an already aligned device view.
    // Host input supports both aligned and unaligned widths and retains the
    // separate contiguous device query tensor used by CAGRA search.
    auto host_input = tensor(input.data(), data_shape, kDLFloat, 32);
    host_input.dl_tensor.device = {kDLCPU, 0};
    check(cuvsDatasetMakePadded(state.resource, &host_input, CUVS_DATASET_MEM_TYPE_DEVICE, &state.padded));
    check(cuvsCagraBuild(state.resource, state.cagra_build, state.padded, state.cagra));
    check(cuvsCagraSearch(state.resource, state.cagra_search, state.cagra, &dataset, &ids, &values, {0, NO_FILTER}));
    check(cuvsStreamSync(state.resource));
    cuda_check(cudaMemcpy(output.data(), neighbors.data, output.size() * sizeof(std::uint32_t), cudaMemcpyDeviceToHost));
    return {{"backend", "cuvs-cagra"}, {"neighbors", exclude_self(output, n, width)},
            {"index_parameters", {{"graph_degree", state.cagra_build->graph_degree},
              {"intermediate_graph_degree", state.cagra_build->intermediate_graph_degree},
              {"itopk_size", state.cagra_search->itopk_size}, {"build_algo", "NN_DESCENT"}}}};
  }
  // The pinned HNSW API takes host tensors for both build and search. The
  // hierarchy is constructed with the GPU. Search is the original host API.
  std::vector<std::uint64_t> output(n * width);
  std::vector<float> distances(output.size());
  auto dataset = tensor(input.data(), data_shape, kDLFloat, 32);
  auto ids = tensor(output.data(), result_shape, kDLUInt, 64);
  auto values = tensor(distances.data(), result_shape, kDLFloat, 32);
  dataset.dl_tensor.device = ids.dl_tensor.device = values.dl_tensor.device = {kDLCPU, 0};
  GraphIndex state;
  check(cuvsResourcesCreate(&state.resource));
  check(cuvsHnswIndexParamsCreate(&state.hnsw_build));
  check(cuvsHnswSearchParamsCreate(&state.hnsw_search));
  check(cuvsHnswIndexCreate(&state.hnsw));
  state.hnsw_build->hierarchy = cuvsHnswHierarchy::GPU;
  state.hnsw_build->metric = L2Expanded;
  state.hnsw_build->M = 16;
  state.hnsw_build->ef_construction = 100;
  state.hnsw_build->num_threads = 1;
  state.hnsw_search->ef = 100;
  state.hnsw_search->num_threads = 1;
  check(cuvsHnswBuild(state.resource, state.hnsw_build, &dataset, state.hnsw));
  check(cuvsStreamSync(state.resource));
  check(cuvsHnswSearch(state.resource, state.hnsw_search, state.hnsw, &dataset, &ids, &values));
  return {{"backend", "cuvs-hnsw"}, {"neighbors", exclude_self(output, n, width)},
          {"index_parameters", {{"hierarchy", "GPU"}, {"num_threads", 1}, {"M", state.hnsw_build->M},
            {"ef_construction", state.hnsw_build->ef_construction}, {"ef", state.hnsw_search->ef}}}};
}
json::object execute(const json::object& request) {
  if (request.at("protocol").to_number<unsigned>() != cuvs_protocol_version ||
      request.at("source_commit").as_string() != cuvs_source_commit)
    throw std::invalid_argument("cuVS worker protocol or source pin mismatch");
  const auto& rows = request.at("vectors").as_array();
  const auto n = rows.size(), dimension = request.at("dimension").to_number<std::size_t>(),
             k = request.at("k").to_number<std::size_t>();
  if (n == 0 || n > INT32_MAX || k >= n || dimension == 0 || dimension > 65536)
    throw std::invalid_argument("Unsupported cuVS tensor dimensions");
  const auto backend = request.at("backend").as_string();
  if (backend != "cuvs" && backend != "cuvs-cagra" && backend != "cuvs-hnsw" && backend != "cuvs-nn-descent")
    throw std::invalid_argument("Unknown cuVS index");
  if (backend != "cuvs" && (n < 256 || n > 65536 || k == 0 || k > 32 ||
                            dimension > 1024 || n * dimension > 8388608))
    throw std::invalid_argument("Unsupported cuVS graph-index dimensions");
  if (k == 0) return {{"neighbors", json::array(n, json::array{})}, {"n_lists", 0}, {"n_probes", 0}};
  cuda_check(cudaSetDevice(0));
  std::vector<float> input;
  input.reserve(n * dimension);
  for (const auto& row : rows) {
    if (!row.is_array() || row.as_array().size() != dimension) throw std::invalid_argument("Invalid feature width");
    for (const auto& value : row.as_array()) {
      const double x = value.to_number<double>();
      if (!std::isfinite(x) || std::abs(x) > 1e15) throw std::invalid_argument("cuVS feature magnitude exceeds 1e15");
      input.push_back(static_cast<float>(x));
    }
  }
  const auto width = k + 1;
  if (backend != "cuvs") return graph_index(input, n, dimension, width, backend);
  DeviceBuffer data(input.size() * sizeof(float)), neighbors(n * width * sizeof(std::int64_t)),
               distances(n * width * sizeof(float));
  cuda_check(cudaMemcpy(data.data, input.data(), input.size() * sizeof(float), cudaMemcpyHostToDevice));
  std::int64_t data_shape[] = {static_cast<std::int64_t>(n), static_cast<std::int64_t>(dimension)};
  std::int64_t result_shape[] = {static_cast<std::int64_t>(n), static_cast<std::int64_t>(width)};
  auto dataset = tensor(data.data, data_shape, kDLFloat, 32);
  auto ids = tensor(neighbors.data, result_shape, kDLInt, 64);
  auto values = tensor(distances.data, result_shape, kDLFloat, 32);
  Resources state;
  check(cuvsResourcesCreate(&state.resource));
  check(cuvsIvfFlatIndexParamsCreate(&state.build));
  check(cuvsIvfFlatSearchParamsCreate(&state.search));
  check(cuvsIvfFlatIndexCreate(&state.index));
  state.build->metric = L2Expanded;
  state.build->n_lists = std::min<std::size_t>(256, std::max<std::size_t>(1, std::sqrt(n)));
  state.build->kmeans_trainset_fraction = 1.0;
  state.build->add_data_on_build = true;
  check(cuvsIvfFlatBuild(state.resource, state.build, &dataset, state.index));
  state.search->n_probes = std::min<std::uint32_t>(8, state.build->n_lists);
  std::vector<std::int64_t> output(n * width);
  json::array result;
  for (;;) {
    check(cuvsIvfFlatSearch(state.resource, state.search, state.index, &dataset, &ids, &values, {0, NO_FILTER}));
    check(cuvsStreamSync(state.resource));
    cuda_check(cudaMemcpy(output.data(), neighbors.data, output.size() * sizeof(std::int64_t), cudaMemcpyDeviceToHost));
    bool complete = true;
    result.clear();
    for (std::size_t i = 0; i < n; ++i) {
      json::array row;
      std::set<std::int64_t> seen;
      for (std::size_t j = 0; j < width; ++j) {
        const auto neighbor = output[i * width + j];
        if (neighbor >= 0 && neighbor < static_cast<std::int64_t>(n) &&
            neighbor != static_cast<std::int64_t>(i) && seen.insert(neighbor).second)
          row.push_back(neighbor);
      }
      if (row.size() < k) complete = false;
      result.push_back(std::move(row));
    }
    if (complete) break;
    if (state.search->n_probes == state.build->n_lists)
      throw std::runtime_error("cuVS returned too few distinct non-self neighbors");
    state.search->n_probes = std::min(state.build->n_lists, 2 * state.search->n_probes);
  }
  return {{"neighbors", std::move(result)}, {"n_lists", state.build->n_lists},
          {"n_probes", state.search->n_probes}};
}
}
int main(int argc, char** argv) {
  if (argc != 3) return 2;
  json::object response{{"protocol", cuvs_protocol_version}, {"source_commit", cuvs_source_commit}};
  try {
    std::ifstream input(argv[1]);
    if (!input) throw std::runtime_error("Cannot read cuVS worker request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object());
    response["ok"] = true;
  } catch (const std::bad_alloc&) {
    response["ok"] = false; response["error_code"] = "resource_limit"; response["error"] = "cuVS allocation failed";
  } catch (const std::invalid_argument& error) {
    response["ok"] = false; response["error_code"] = "unsupported_input"; response["error"] = error.what();
  } catch (const std::exception& error) {
    response["ok"] = false; response["error_code"] = "backend_failure"; response["error"] = error.what();
  }
  std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
  output << json::serialize(response);
  return output ? 0 : 2;
}
