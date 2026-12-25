#include <algorithm>
#include <cfloat>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <numeric>
#include <string>
#include <vector>
#include <cuda_runtime.h>
#include "nvgraph_cublas.hxx"
#include <thrust/detail/config/compiler_fence.h>
#include "graph_contracting_visitor.hxx"
#include "widest_path.hxx"
#include "nvgraph_protocol.hpp"

namespace {
namespace wire = graphmine_nvgraph;

void check(cudaError_t code) {
  if (code != cudaSuccess) throw std::runtime_error(cudaGetErrorString(code));
}
template<class T> void upload(T* destination, const std::vector<T>& input) {
  check(cudaMemcpy(destination, input.data(), input.size() * sizeof(T), cudaMemcpyHostToDevice));
}
template<class T> std::vector<T> download(const T* source, std::size_t n) {
  std::vector<T> result(n);
  check(cudaMemcpy(result.data(), source, n * sizeof(T), cudaMemcpyDeviceToHost));
  return result;
}

using Graph = nvgraph::ValuedCsrGraph<int, double>;

void widest(Graph& graph, int source, std::ostream& out) {
  const int n = graph.get_num_vertices();
  nvgraph::Cublas::get_handle();
  nvgraph::Vector<double> input(n), result(n);
  nvgraph::set_connectivity<int, double>(n, source, DBL_MAX, -DBL_MAX, input.raw());
  result.copy(input);
  nvgraph::WidestPath<int, double> solver(graph);
  if (solver.solve(source, input, result) != nvgraph::NVGRAPH_OK)
    throw std::runtime_error("nvGRAPH max-min solver did not converge");
  check(cudaDeviceSynchronize());
  const auto values = download(result.raw(), n);
  for (int v = 0; v < n; ++v) {
    const auto value = values[v];
    if (v == source && value == DBL_MAX) out << "-1\n";
    else if (v != source && value == -DBL_MAX) out << "0\n";
    else if (v != source && value >= 1 && value <= wire::max_edges && std::floor(value) == value)
      out << static_cast<int>(value) << '\n';
    else throw std::runtime_error("Invalid nvGRAPH capacity rank");
  }
  nvgraph::Cublas::destroy_handle();
}

void contract(Graph& graph, const std::vector<int>& clusters, int count, std::ostream& out) {
  // Use the same concrete specialization as the public dispatcher for
  // multiply/sum on vertices and edges, without compiling every semiring.
  using Index = thrust::device_vector<int>;
  using Values = thrust::device_vector<double>;
  using Product = nvgraph::SemiRingFctrSelector<nvgraph::Multiply, double>::FctrType;
  using Sum = nvgraph::SemiRingFctrSelector<nvgraph::Sum, double>::FctrType;
  Index mapping(clusters.begin(), clusters.end());
  Product vc, ec;
  Sum vr, er;
  nvgraph::GraphContractionVisitor<Index, Values, Product, Sum, Product, Sum>
      visitor(graph, mapping, 0, vc, vr, ec, er);
  graph.Accept(visitor);
  check(cudaDeviceSynchronize());
  std::unique_ptr<Graph> result(static_cast<Graph*>(visitor.get_contracted_graph()));
  if (!result || result->get_num_vertices() != static_cast<std::size_t>(count) ||
      result->get_num_edges() > graph.get_num_edges())
    throw std::runtime_error("Invalid nvGRAPH contraction size");
  const auto m = result->get_num_edges();
  const auto row = download(result->get_raw_row_offsets(), count+1);
  const auto col = download(result->get_raw_column_indices(), m);
  const auto values = download(result->get_raw_values(), m);
  if (row.front() != 0 || row.back() != static_cast<int>(m) || !std::is_sorted(row.begin(), row.end()))
    throw std::runtime_error("Invalid nvGRAPH contraction offsets");
  out << m << '\n';
  for (int u = 0; u < count; ++u)
    for (int j = row[u]; j < row[u+1]; ++j) {
      const auto value = values[j];
      if (col[j] < u || col[j] >= count || !(value >= 1 && value <= wire::max_integer) ||
          std::floor(value) != value)
        throw std::runtime_error("Invalid nvGRAPH contracted edge");
      out << u << ' ' << col[j] << ' ' << static_cast<long long>(value) << '\n';
    }
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string revision, op, extra;
  int n, m, arg;
  if (!(in >> revision >> op >> n >> m >> arg) || revision != wire::pin ||
      (op != "widest" && op != "contract") || n < 1 || n > wire::max_vertices ||
      m < 1 || m > wire::max_edges) return 2;
  std::vector<int> clusters;
  if (op == "contract") {
    if (arg < 1 || arg > n || n > wire::max_contraction_vertices || m > wire::max_contraction_edges)
      return 2;
    clusters.resize(n);
    for (int& c : clusters) if (!(in >> c) || c < 0 || c >= arg) return 2;
  } else if (arg < 0 || arg >= n) return 2;
  std::vector<int> offset(n+1), columns(m);
  std::vector<double> values(m);
  int prior = -1;
  for (int j = 0; j < m; ++j) {
    int row;
    long long weight;
    if (!(in >> row >> columns[j] >> weight) || row < prior || row < 0 || row >= n ||
        columns[j] < 0 || columns[j] >= n || weight < 1 || weight > wire::max_integer) return 2;
    ++offset[row+1];
    values[j] = static_cast<double>(weight);
    prior = row;
  }
  if (in >> extra) return 2;
  std::partial_sum(offset.begin(), offset.end(), offset.begin());
  check(cudaSetDevice(0));
  cnmemDevice_t dev{};
  dev.device = 0;
  dev.size = 8 * 1024 * 1024;
  if (cnmemInit(1, &dev, CNMEM_FLAGS_MANAGED) != CNMEM_STATUS_SUCCESS)
    throw std::runtime_error("nvGRAPH CNMeM initialization failed");
  std::ofstream out(argv[2]);
  out << revision << ' ' << op << ' ' << n << ' ' << arg << '\n';
  {
    Graph graph(n, m, 0);
    upload(graph.get_raw_row_offsets(), offset);
    upload(graph.get_raw_column_indices(), columns);
    upload(graph.get_raw_values(), values);
    if (op == "widest") widest(graph, arg, out);
    else contract(graph, clusters, arg, out);
    check(cudaDeviceSynchronize());
  }
  if (cnmemFinalize() != CNMEM_STATUS_SUCCESS) return 3;
  out.close();
  return out ? 0 : 4;
} catch (const std::exception& e) {
  std::cerr << "nvGRAPH: " << e.what() << '\n';
  return 5;
}
