#pragma once

// Shared with the isolated CUDA 10.2 compiler (C++14).
namespace graphmine_graphblast {
constexpr int version = 1;
constexpr char pin[] = "f56f9677276c574c6fe4f1cc104d51f13717e165";
constexpr int max_vertices = 2048;  // choose(n, 3) fits a signed 32-bit count
constexpr int max_arcs = 131072;
constexpr int max_steps = 100000;
constexpr int exact_float = 1 << 24;
}
