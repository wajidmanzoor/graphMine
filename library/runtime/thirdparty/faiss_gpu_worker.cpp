// DLPack is unnecessary here. FAISS uploads the supplied host vectors and
// returns dense integer indices through its unmodified GPU search API.
#include <boost/json/src.hpp>
#include <faiss/gpu/GpuIndexCagra.h>
#include <faiss/gpu/GpuIndexIVFFlat.h>
#include <faiss/gpu/StandardGpuResources.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <set>
#include <stdexcept>
#include <vector>
#include "faiss_protocol.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;

// FAISS may pad underfilled IVF results with -1. Request more coarse lists
// only in that case. Invalid indices and duplicates are always errors.
bool query(faiss::Index& index, std::size_t n, std::size_t k,
           const std::vector<float>& data, json::array& rows) {
  if (!index.is_trained || index.ntotal != static_cast<faiss::idx_t>(n))
    throw std::runtime_error("FAISS GPU index has the wrong population");
  const auto width = k + 1;
  std::vector<faiss::idx_t> ids(n * width);
  std::vector<float> distances(n * width);
  index.search(n, data.data(), width, distances.data(), ids.data());
  rows.clear();
  for (std::size_t i = 0; i < n; ++i) {
    json::array row;
    std::set<faiss::idx_t> seen;
    for (std::size_t j = 0; j < width; ++j) {
      const auto id = ids[i * width + j];
      if (id == -1) continue;
      if (id < 0 || static_cast<std::size_t>(id) >= n || !seen.insert(id).second)
        throw std::runtime_error("Invalid or repeated FAISS GPU result");
      if (static_cast<std::size_t>(id) != i) row.push_back(id);
    }
    if (row.size() < k) return false;
    rows.push_back(std::move(row));
  }
  return true;
}

json::object execute(const json::object& request) {
  if (request.at("protocol").to_number<unsigned>() != faiss_protocol_version ||
      request.at("source_commit").as_string() != faiss_source_commit)
    throw std::invalid_argument("FAISS GPU protocol or source pin mismatch");
  const auto backend = request.at("backend").as_string();
  const auto& vectors = request.at("vectors").as_array();
  const auto n = vectors.size(), d = request.at("dimension").to_number<std::size_t>(),
             k = request.at("k").to_number<std::size_t>();
  if (n < 256 || n > 65536 || d < 1 || d > 1024 || n * d > 8388608 || k < 1 || k > 32)
    throw std::invalid_argument("Unsupported FAISS GPU tensor dimensions");
  std::vector<float> data;
  data.reserve(n * d);
  for (const auto& row : vectors) {
    if (row.as_array().size() != d) throw std::invalid_argument("Invalid feature width");
    for (const auto& value : row.as_array()) {
      const auto x = value.to_number<double>();
      if (!std::isfinite(x) || std::abs(x) > 1e15)
        throw std::invalid_argument("Invalid FAISS GPU feature");
      data.push_back(static_cast<float>(x));
    }
  }
  faiss::gpu::StandardGpuResources resources;
  resources.setTempMemory(128 * 1024 * 1024);
  resources.setPinnedMemory(16 * 1024 * 1024);
  json::array rows;
  json::object params;
  if (backend == "faiss-gpu-ivf-flat") {
    faiss::gpu::GpuIndexIVFFlatConfig config;
    config.device = 0;
    config.use_cuvs = false;
    const auto lists = std::min<std::size_t>({256, n / 40, static_cast<std::size_t>(std::sqrt(n))});
    faiss::gpu::GpuIndexIVFFlat index(&resources, d, lists, faiss::METRIC_L2, config);
    index.train(n, data.data());
    index.add(n, data.data());
    index.nprobe = std::min<std::size_t>(8, lists);
    while (!query(index, n, k, data, rows)) {
      if (index.nprobe >= lists)
        throw std::runtime_error("FAISS GPU IVF-Flat returned too few candidates");
      index.nprobe = std::min<std::size_t>(lists, 2 * index.nprobe);
    }
    params = {{"n_lists", lists}, {"n_probes", index.nprobe}, {"use_cuvs", false}};
  } else if (backend == "faiss-gpu-cagra") {
    faiss::gpu::GpuIndexCagraConfig config;
    config.device = 0;
    config.use_cuvs = true;
    config.graph_degree = 32;
    config.intermediate_graph_degree = 64;
    config.build_algo = faiss::gpu::graph_build_algo::NN_DESCENT;
    faiss::gpu::GpuIndexCagra index(&resources, d, faiss::METRIC_L2, config);
    // GpuIndexCagra::add performs the original train-and-populate operation.
    index.add(n, data.data());
    if (!query(index, n, k, data, rows))
      throw std::runtime_error("FAISS GPU CAGRA returned too few candidates");
    params = {{"graph_degree", config.graph_degree},
              {"intermediate_graph_degree", config.intermediate_graph_degree},
              {"build_algo", "NN_DESCENT"}, {"use_cuvs", true}, {"cuvs_version", "26.06"}};
  } else {
    throw std::invalid_argument("Unknown FAISS GPU index");
  }
  return {{"backend", backend}, {"neighbors", std::move(rows)}, {"index_parameters", params}};
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  json::object response{{"protocol", faiss_protocol_version}, {"source_commit", faiss_source_commit}};
  try {
    std::ifstream input(argv[1]);
    if (!input) throw std::runtime_error("Cannot read FAISS GPU request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object());
    response["ok"] = true;
  } catch (const std::bad_alloc&) {
    response["ok"] = false;
    response["error_code"] = "resource_limit";
    response["error"] = "FAISS GPU allocation failed";
  } catch (const std::invalid_argument& error) {
    response["ok"] = false;
    response["error_code"] = "unsupported_input";
    response["error"] = error.what();
  } catch (const std::exception& error) {
    response["ok"] = false;
    response["error_code"] = "backend_failure";
    response["error"] = error.what();
  }
  std::ofstream output(argv[2], std::ios::binary);
  output << json::serialize(response);
  return output ? 0 : 2;
}
