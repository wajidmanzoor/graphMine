#include <algorithm>
#include <cassert>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <vector>
#include <cuda_runtime.h>
#include "DeviceArray.cuh"
#include "GPSMCheckConstraints.cuh"

#include <locale>
#include "sgmgpu_protocol.hpp"

namespace wire = graphmine_sgmgpu;
using Matrix = std::vector<std::vector<uintV>>;
static_assert(wire::max_query <= kMaxQueryVerticesNum, "GPSM query storage exceeded");

static bool read_graph(const char* name, Matrix& adj, size_t limit) {
  std::ifstream in(name);
  in.imbue(std::locale::classic());
  char tag;
  size_t n, m;
  if (!(in >> tag >> n >> m) || tag != 't' || !n || n > limit || m > n*(n-1)/2) return false;
  adj.resize(n);
  std::vector<size_t> degrees(n);
  for (size_t i = 0; i < n; ++i) {
    uintV v, color;
    if (!(in >> tag >> v >> color >> degrees[i]) || tag != 'v' || v != i || color) return false;
  }
  for (size_t i = 0; i < m; ++i) {
    uintV u, v;
    if (!(in >> tag >> u >> v) || tag != 'e' || u >= n || v >= n || u == v) return false;
    adj[u].push_back(v);
    adj[v].push_back(u);
  }
  for (size_t i = 0; i < n; ++i) {
    auto& row = adj[i];
    std::sort(row.begin(), row.end());
    if (row.size() != degrees[i] || std::adjacent_find(row.begin(), row.end()) != row.end())
      return false;
  }
  return !(in >> tag) && in.eof();
}

int main(int argc, char** argv) {
  Matrix query, data;
  if (argc != 4 || !read_graph(argv[1], query, wire::max_query) ||
      !read_graph(argv[2], data, wire::max_host + wire::max_query)) return 2;
  const uintV k = query.size(), n = data.size();
  if (n < k || !wire::bounded(n-k, k)) return 2;

  // Choose a connected traversal order. Each step tests all required
  // backward edges and injectivity against every earlier vertex.
  std::vector<uintV> order{0}, position(k, k);
  position[0] = 0;
  for (size_t i = 0; i < order.size(); ++i)
    for (uintV v : query[order[i]])
      if (position[v] == k) {
        position[v] = order.size();
        order.push_back(v);
      }
  if (order.size() != k) return 2;
  AllConnType conn(k);
  AllCondType cond(k);
  for (uintV level = 1; level < k; ++level) {
    for (uintV u : query[order[level]])
      if (position[u] < level) conn[level].push_back(position[u]);
    for (uintV j = 0; j < level; ++j) cond[level].emplace_back(NON_EQUAL, j);
  }
  std::vector<uintE> ptrs{0};
  std::vector<uintV> cols;
  for (const auto& row : data) {
    cols.insert(cols.end(), row.begin(), row.end());
    ptrs.push_back(cols.size());
  }
  CUDA_ERROR(cudaSetDevice(0));
  DeviceMemoryInfo mem(0, 256u << 20);
  CudaContext context(&mem, nullptr);
  DevTraversalPlan plan(conn, cond, k, &context);
  DevGraphPartition part(&context);
  auto rows = new DeviceArray<uintE>(ptrs.size(), &context);
  auto nodes = new DeviceArray<uintV>(cols.size(), &context);
  HToD(rows->GetArray(), ptrs.data(), ptrs.size());
  HToD(nodes->GetArray(), cols.data(), cols.size());
  part.Set(n, cols.size(), rows, nodes);
  LayeredDeviceArray<uintV> start(k, nullptr);
  Gpsm::ImData im(start, k);
  Gpsm::ImDataDevHolder holder(k, &context);
  GPUProfiler prof(1);
  Gpsm::GpsmWorkContext ctx;
  long long nc = 0;
  ctx.Set(0, 1, nullptr, &nc, &context, &part, &prof, nullptr, nullptr, &im, &holder, &plan);
  IntraPartTask task;
  task.Set(INTRA_PARTITION, &nc, 0, nullptr, 0, n);
  BatchSpec batch(0, n-1);
  Gpsm::InitFirstLevel(&ctx, 0, &batch, &task);
  for (uintV i = 1; i < k; ++i) {
    Gpsm::JoinPhase(&ctx, i);
    CUDA_ERROR(cudaDeviceSynchronize());
    auto width = im.GetInst()[i]->GetSize();
    if (!width || width > wire::max_maps + wire::max_self) return 3;
  }
  const auto count = im.GetInst()[0]->GetSize();
  Matrix columns(k, std::vector<uintV>(count));
  for (uintV j = 0; j < k; ++j) {
    const auto* column = im.GetInst()[position[j]];
    if (column->GetSize() != count) return 3;
    CUDA_ERROR(cudaMemcpy(columns[j].data(), column->GetArray(), count*sizeof(uintV),
                          cudaMemcpyDeviceToHost));
  }
  std::ofstream out(argv[3]);
  out.imbue(std::locale::classic());
  out << wire::pin << ' ' << count << ' ' << k << '\n';
  for (size_t i = 0; i < count; ++i) {
    for (uintV j = 0; j < k; ++j) out << (j ? " " : "") << columns[j][i];
    out << '\n';
  }
  out.close();
  return out ? 0 : 4;
}
