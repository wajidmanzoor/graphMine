#include "matchmaker2_protocol.hpp"
#include <cuda_runtime.h>
#include <algorithm>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

// Original declaration in the example translation unit. main is renamed
// only in that unit and the unused CLI sections are discarded by the linker.
void APFB_GPUBFS(int*, int*, int*, int*, int, int, int*, int*, bool*, bool*, bool*, int, int);

namespace {
void checked(cudaError_t code) {
  if (code != cudaSuccess) throw std::runtime_error(cudaGetErrorString(code));
}

struct Allocation {
  void* data = nullptr;
  explicit Allocation(std::size_t bytes) { checked(cudaMalloc(&data, bytes)); }
  ~Allocation() { cudaFree(data); }
  Allocation(const Allocation&) = delete;
  Allocation& operator=(const Allocation&) = delete;
  int* ints() { return static_cast<int*>(data); }
};

template <typename T>
void upload(T* dst, const std::vector<T>& src) {
  if (!src.empty()) checked(cudaMemcpy(dst, src.data(), src.size() * sizeof(T), cudaMemcpyHostToDevice));
}

void download(std::vector<int>& dst, const int* src) {
  checked(cudaMemcpy(dst.data(), src, dst.size() * sizeof(int), cudaMemcpyDeviceToHost));
}
}  // namespace

int main(int argc, char** argv) try {
  using namespace graphmine_matchmaker2;
  if (argc != 3) return 1;
  std::ifstream in(argv[1]);
  int cols, rows, m;
  std::string source;
  if (!(in >> source >> cols >> rows >> m) || source != pin ||
      cols < 1 || cols > max_side || rows < 1 || rows > max_side || m < 0 || m > max_edges) return 2;
  std::vector<std::set<int>> adj(cols);
  for (int i = 0; i < m; ++i) {
    int c, r;
    if (!(in >> c >> r) || c < 0 || c >= cols || r < 0 || r >= rows || !adj[c].insert(r).second)
      return 3;
  }
  if (!(in >> std::ws).eof()) return 4;
  std::vector<int> offsets{0}, indices;
  for (const auto& col : adj) {
    indices.insert(indices.end(), col.begin(), col.end());
    offsets.push_back(static_cast<int>(indices.size()));
  }
  checked(cudaSetDevice(0));
  Allocation cx((cols + 1) * sizeof(int)), ci(std::max(1, m) * sizeof(int));
  Allocation cm((cols + 2) * sizeof(int)), rm(rows * sizeof(int));
  Allocation pred((rows + 1) * sizeof(int)), bfs(cols * sizeof(int)), state(3 * sizeof(bool));
  upload(cx.ints(), offsets);
  upload(ci.ints(), indices);
  // APFB uses -1 for an unmatched endpoint and -2 for a pending row.
  // Its swap and cleanup kernels read these indices before testing them.
  // Pass interior pointers so each sentinel has a defined value of -1.
  upload(cm.ints(), std::vector<int>(cols + 2, -1));
  upload(rm.ints(), std::vector<int>(rows, -1));
  upload(pred.ints(), std::vector<int>(rows + 1, -1));
  checked(cudaMemset(state.data, 0, 3 * sizeof(bool)));
  bool* flags = static_cast<bool*>(state.data);
  APFB_GPUBFS(cx.ints(), ci.ints(), rm.ints(), cm.ints() + 2, rows, cols,
              bfs.ints(), pred.ints() + 1, flags, flags + 1, flags + 2, 1, 1);
  checked(cudaGetLastError());
  checked(cudaDeviceSynchronize());
  std::vector<int> column_mates(cols), row_mates(rows), levels(cols);
  download(column_mates, cm.ints() + 2);
  download(row_mates, rm.ints());
  download(levels, bfs.ints());
  std::ofstream out(argv[2]);
  out << pin << ' ' << cols << ' ' << rows << '\n';
  for (int i = 0; i < cols; ++i) out << column_mates[i] << ' ' << levels[i] << '\n';
  for (auto v : row_mates) out << v << '\n';
  return out.flush() ? 0 : 5;
} catch (const std::exception& error) {
  std::cerr << error.what() << '\n';
  return 6;
}
