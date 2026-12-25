#pragma once
#include <cstddef>
namespace graphmine_graphvite {
constexpr char pin[] = "5aad6dcc5e6318396a13d1c6a05f44a833b9c3bc";
constexpr std::size_t max_vertices = 4096, max_edges = 32768, max_batches = 512;
constexpr std::size_t max_batch_size = 512, max_negative = 16, max_epochs = 2048;
constexpr std::size_t max_transitions = 1048576;
constexpr bool dimension(std::size_t d) { return d == 8 || d == 32 || d == 64 || d == 128; }
}  // namespace graphmine_graphvite
