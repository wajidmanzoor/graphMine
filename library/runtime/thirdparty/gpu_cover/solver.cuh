#pragma once

#include "protocol.hpp"
#include <algorithm>
#include <cstdint>
#include <cuda_runtime.h>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#define USE_GLOBAL_MEMORY 0
#define USE_SHORT_DEGREE 0
#define USE_COUNTERS 0
#define COUNT_BRANCHING_ON_COMPONENTS 0
#define RUN_KILL_TIMEOUT 0
#include "CSRGraphRep.h"
#include "cover_original.cuh"

namespace graphmine_gpu_cover {
#if GRAPHMINE_COMPONENT_MVC
inline constexpr auto pin = component_pin;
#else
inline constexpr auto pin = parallel_pin;
#endif

void checked(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}

template<typename T>
class Device {
 public:
  explicit Device(long count) {
    checked(cudaMalloc(&ptr, sizeof(T) * std::max(1L, count)));
  }
  Device(const Device&) = delete;
  Device& operator=(const Device&) = delete;
  ~Device() { cudaFree(ptr); }
  T* get() { return ptr; }
  void load(const T* src, long count) {
    if (count) checked(cudaMemcpy(ptr, src, count * sizeof(T), cudaMemcpyHostToDevice));
  }

 private:
  T* ptr = nullptr;
};

using Rows = std::vector<std::uint32_t>;

// The upstream benchmark normally initializes its bound from a CPU reduction.
// Start with a strict upper bound instead so only the CUDA solver can supply a size.
class Solver {
 public:
  explicit Solver(unsigned vertices)
      : n(std::max(8u, vertices)), offsets(n + 1), dst(1 + n * n), degree(n),
        values(2), stack(blocks * slots * n), counts(blocks * slots)
#if GRAPHMINE_COMPONENT_MVC
        , parents(blocks * slots), children(blocks * slots)
#endif
  {}

  unsigned operator()(const Rows& rows) {
    // Reserve offset zero so the upstream unsigned binary search can step
    // left of the first neighbor without wrapping. Padding vertices are isolated.
    std::vector<unsigned> starts(n + 1, 1), arcs(1, 0);
    std::vector<int> degrees(n);
    for (unsigned i = 0; i < n; ++i) {
      if (i < rows.size())
        for (unsigned j = 0; j < rows.size(); ++j)
          if ((rows[i] >> j) & 1u) arcs.push_back(j);
      starts[i + 1] = static_cast<unsigned>(arcs.size());
      degrees[i] = static_cast<int>(starts[i + 1] - starts[i]);
    }
    dst.load(arcs.data(), arcs.size());
    offsets.load(starts.data(), starts.size());
    degree.load(degrees.data(), n);
    CSRGraph input{n, static_cast<unsigned>((arcs.size() - 1) / 2),
                   dst.get(), offsets.get(), degree.get()};
    unsigned result[2] = {n + 1, 0};
    values.load(result, 2);
    // Two independent branch paths with one lane each avoid concurrent writes
    // to the same reduction workspace. The blocks share the atomic incumbent.
#if GRAPHMINE_COMPONENT_MVC
    Stacks<int> stacks{stack.get(), counts.get(), parents.get(), children.get(), slots - 1};
    LocalStacks_shared_kernel_int<<<blocks, 1, 2 * n * sizeof(int)>>>(
        stacks, input, values.get(), nullptr, values.get() + 1, nullptr, depth, 0);
#else
    Stacks stacks{stack.get(), counts.get(), slots - 1};
    LocalStacks_shared_kernel<<<blocks, 1, 2 * n * sizeof(int)>>>(
        stacks, input, values.get(), nullptr, values.get() + 1, nullptr, depth);
#endif
    checked(cudaGetLastError());
    checked(cudaMemcpy(result, values.get(), sizeof(result), cudaMemcpyDeviceToHost));
    if (result[1] != blocks + (1u << depth) || result[0] >= rows.size())
      throw std::runtime_error("Invalid original vertex cover result");
    ++calls;
    return result[0];
  }

  unsigned calls = 0;

 private:
  static constexpr int depth = 1, blocks = 1 << depth, slots = 8 * limit + 16;
  const unsigned n;
  Device<unsigned> offsets, dst;
  Device<int> degree;
  Device<unsigned> values;
  Device<int> stack;
  Device<unsigned> counts;
#if GRAPHMINE_COMPONENT_MVC
  Device<int> parents;
  Device<bool> children;
#endif
};

// Given an uncovered edge (u,v), tau(G-u) drops by one exactly when an
// optimal cover can contain u. Otherwise v is forced in every optimum.
inline std::string witness(Solver& solve, Rows rows, unsigned size) {
  std::string chosen(rows.size(), '0');
  while (size) {
    unsigned u = 0;
    while (u < rows.size() && !rows[u]) ++u;
    if (u == rows.size()) throw std::runtime_error("Cover size exceeds residual edges");
    unsigned v = 0;
    while (!((rows[u] >> v) & 1u)) ++v;
    auto remove = [&](unsigned i) {
      Rows next = rows;
      next[i] = 0;
      for (auto& row : next) row &= ~(std::uint32_t{1} << i);
      return next;
    };
    auto without_u = remove(u);
    unsigned residual = solve(without_u);
    if (residual == size - 1) {
      chosen[u] = '1';
      rows = std::move(without_u);
    } else if (residual == size) {
      chosen[v] = '1';
      rows = remove(v);
    } else {
      throw std::runtime_error("Inconsistent size after deleting one vertex");
    }
    --size;
  }
  if (std::any_of(rows.begin(), rows.end(), [](auto row) { return row != 0; }))
    throw std::runtime_error("Cover left an edge uncovered");
  return chosen;
}

}  // namespace graphmine_gpu_cover
