#include <algorithm>
#include <cmath>
#include <cfloat>
#include <stdexcept>
#include <type_traits>
#include <fstream>
#include <iostream>
#include <vector>
#include <cuda_runtime.h>

#include "bootcmatchg_protocol.hpp"
#include "matrix/vector.cu"

// The matching entrypoint reads only these fields. The complete AMG matrix
// descriptor also brings in an unrelated sparse matrix multiplication package.
// The uninstantiated CPU template in suitor.cu needs these two declarations.
struct CSR {
  int n;
  bool on_the_device;
  int* row;
  int* col;
  double* val;
};
namespace CSRm {
CSR* copyToHost(CSR*);
void free(CSR*);
}
#include "AMG/suitor.cu"

namespace {
template <typename T>
T* allocate(int count) {
  T* data = nullptr;
  if (cudaMalloc(&data, count * sizeof(T)) != cudaSuccess) throw std::bad_alloc{};
  return data;
}

template <typename T>
T* read_device(std::ifstream& input, int length, int upper, bool offsets) {
  std::vector<T> buffer(length);
  input.read(reinterpret_cast<char*>(buffer.data()), length * sizeof(T));
  if (!input) throw std::runtime_error("Incomplete input");
  if constexpr (std::is_same_v<T, int>) {
    if (std::any_of(buffer.begin(), buffer.end(),
        [&](int x) { return x < 0 || x > upper; })) throw std::runtime_error("Index out of range");
    if (offsets && (buffer.front() != 0 || buffer.back() != upper ||
                    !std::is_sorted(buffer.begin(), buffer.end())))
      throw std::runtime_error("Invalid CSR offsets");
  } else if (std::any_of(buffer.begin(), buffer.end(),
                         [](double x) { return !std::isfinite(x) || x < 0; })) {
    throw std::runtime_error("Invalid CSR weights");
  }
  auto* data = allocate<T>(length);
  if (cudaMemcpy(data, buffer.data(), length * sizeof(T), cudaMemcpyHostToDevice) != cudaSuccess)
    throw std::runtime_error("Upload failed");
  return data;
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3 || cudaSetDevice(0) != cudaSuccess) return 2;
  std::ifstream input(argv[1], std::ios::binary);
  int n, arcs;
  input.read(reinterpret_cast<char*>(&n), sizeof(n));
  input.read(reinterpret_cast<char*>(&arcs), sizeof(arcs));
  if (!input || n < 2 || n > graphmine_bootcmatchg::max_vertices ||
      arcs < 2 || arcs > 2 * graphmine_bootcmatchg::max_edges || arcs % 2) return 3;
  CSR matrix{n, true, read_device<int>(input, n + 1, arcs, true),
                      read_device<int>(input, arcs, n - 1, false),
                      read_device<double>(input, arcs, 0, false)};
  if (input.peek() != EOF) return 4;
  vector<int> partners{n, true, allocate<int>(n)}, locks{n, true, allocate<int>(n)};
  vector<double> offers{n, true, allocate<double>(n)};
  if (approx_match_gpu_suitor(&matrix, &partners, &offers, &locks) != &partners ||
      cudaGetLastError() != cudaSuccess || cudaDeviceSynchronize() != cudaSuccess) return 5;
  std::vector<int> selected(n);
  std::vector<double> accepted(n);
  if (cudaMemcpy(selected.data(), partners.val, n * sizeof(int), cudaMemcpyDeviceToHost) != cudaSuccess ||
      cudaMemcpy(accepted.data(), offers.val, n * sizeof(double), cudaMemcpyDeviceToHost) != cudaSuccess)
    return 6;
  cudaFree(matrix.row);
  cudaFree(matrix.col);
  cudaFree(matrix.val);
  cudaFree(partners.val);
  cudaFree(offers.val);
  cudaFree(locks.val);
  std::ofstream output(argv[2], std::ios::binary);
  output << graphmine_bootcmatchg::pin << '\n';
  output.write(reinterpret_cast<const char*>(selected.data()), n * sizeof(int));
  output.write(reinterpret_cast<const char*>(accepted.data()), n * sizeof(double));
  return output.flush() ? 0 : 7;
} catch (const std::exception& error) {
  std::cerr << error.what() << '\n';
  return 8;
}
