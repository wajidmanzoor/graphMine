#pragma once
#include <cstddef>
namespace graphmine_gpusteiner {
constexpr char pin[] = "61e2c94def74d84d4d79d59c7499218ab75d720e";
constexpr std::size_t max_vertices = 8192, max_edges = 65536, max_terminals = 64;
constexpr int infinity = 100000000;  // CUDAMST's INF
}  // namespace graphmine_gpusteiner
