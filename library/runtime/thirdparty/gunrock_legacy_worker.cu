// The worker handles one request in the single visible CUDA context.
#include "gunrock_legacy_protocol.hpp"
#include <gunrock/app/cc/cc_app.cu>
#include <gunrock/app/salsa/salsa_enactor.cuh>
#include <gunrock/app/salsa/salsa_problem.cuh>
#include <gunrock/app/salsa/salsa_functor.cuh>

#include <fstream>
#include <iomanip>
#include <memory>
#include <stdexcept>
#include <vector>

namespace {
namespace wire = graphmine_gunrock_legacy;
using Rows = std::vector<std::vector<int>>;
using CsrGraph = gunrock::Csr<int, int, double>;

void check(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}

void fill_csr(CsrGraph& graph, const Rows& rows, int m) {
  graph.FromScratch<false, false>(static_cast<int>(rows.size()), m);
  graph.out_nodes = 0;
  int offset = 0;
  for (int i = 0; i < graph.nodes; ++i) {
    graph.row_offsets[i] = offset;
    if (!rows[i].empty()) ++graph.out_nodes;
    for (const int v : rows[i]) graph.column_indices[offset++] = v;
  }
  graph.row_offsets[graph.nodes] = offset;
}

void run_components(CsrGraph& graph, std::ostream& out) {
  GRGraph input{}, output{};
  GRSetup config{};
  GRTypes types{};
  types.VTXID_TYPE = VTXID_INT;
  types.SIZET_TYPE = SIZET_INT;
  types.VALUE_TYPE = VALUE_INT;
  input.num_nodes = graph.nodes;
  input.num_edges = graph.edges;
  input.row_offsets = graph.row_offsets;
  input.col_indices = graph.column_indices;
  int device = 0;
  config.quiet = true;
  config.num_devices = 1;
  config.device_list = &device;
  gunrock_cc(&output, &input, &config, types);
  check(cudaDeviceSynchronize());
  // runCC allocates node_value1 with new[]. Its separate aggregation field
  // refers to an expired stack local, so only the surviving labels are used.
  std::unique_ptr<int[]> labels(static_cast<int*>(output.node_value1));
  if (!labels) throw std::runtime_error("Missing component labels");
  for (int i = 0; i < graph.nodes; ++i) out << ' ' << labels[i];
}

void rank_roles(CsrGraph& csr, CsrGraph& csc, int iterations, std::ostream& out) {
  int device = 0;
  cudaStream_t streams[2];
  check(cudaStreamCreate(&streams[0]));
  check(cudaStreamCreate(&streams[1]));
  {
    mgpu::ContextPtr context = mgpu::CreateCudaDeviceAttachStream(device, streams[0]);
    using Problem = gunrock::app::salsa::SALSAProblem<int, int, double>;
    using Enactor = gunrock::app::salsa::SALSAEnactor<Problem>;
    std::vector<double> hubs(csr.nodes), authorities(csr.nodes);
    Problem problem;
    check(problem.Init(false, &csr, &csc, 1, &device, "random", streams, 2.0, 1.0, 1, -1));
    Enactor enactor(1, &device, false, false, true);
    check(enactor.Init(&context, &problem, 0));
    check(problem.Reset(enactor.GetFrontierType(), 200.0, 200.0));
    check(enactor.Reset());
    check(enactor.Enact(iterations));
    check(problem.Extract(hubs.data(), authorities.data()));
    check(cudaDeviceSynchronize());
    out << std::setprecision(17);
    for (auto value : hubs) out << ' ' << value;
    for (auto value : authorities) out << ' ' << value;
  }
  check(cudaStreamDestroy(streams[1]));
  check(cudaStreamDestroy(streams[0]));
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string operation, revision, extra;
  int protocol, n, m, iterations;
  if (!(in >> protocol >> revision >> operation >> n >> m >> iterations) ||
      protocol != wire::version || n < 2 || m < 1) return 2;
  const bool rank = operation == "salsa";
  if (rank) {
    if (revision != wire::salsa_pin || n > wire::max_vertices || m < n || m > wire::max_arcs ||
        iterations < 1 || iterations > wire::max_iterations) return 2;
  } else if (operation != "cc" || revision != wire::cc_pin || n > wire::max_cc_vertices ||
             m > wire::max_cc_arcs || iterations != 0) return 2;
  Rows rows(n), transpose(n);
  int previous = -1;
  for (int i = 0; i < m; ++i) {
    int u, v;
    if (!(in >> u >> v) || u < 0 || v < 0 || u >= n || v >= n || u == v ||
        u < previous || (!rows[u].empty() && v <= rows[u].back())) return 2;
    rows[u].push_back(v);
    transpose[v].push_back(u);
    previous = u;
  }
  if (in >> extra || (!rank && rows != transpose)) return 2;
  check(cudaSetDevice(0));
  CsrGraph csr(false), csc(false);
  fill_csr(csr, rows, m);
  std::ofstream out(argv[2]);
  out << protocol << ' ' << revision << ' ' << operation << ' ' << n << ' ' << iterations;
  if (rank) {
    fill_csr(csc, transpose, m);
    rank_roles(csr, csc, iterations, out);
  } else {
    run_components(csr, out);
  }
  check(cudaDeviceSynchronize());
  check(cudaGetLastError());
  out << std::endl;
  return out ? 0 : 4;
} catch (const std::exception& ex) {
  std::cerr << ex.what() << std::endl;
  return 3;
}
