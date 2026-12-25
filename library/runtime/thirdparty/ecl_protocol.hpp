#pragma once
#include <cstddef>

namespace graphmine_ecl {
constexpr char cc_pin[] = "ee55192dc0245324412b31c3d2697e36145698f4f776d93211736569fa11c9c4";
constexpr char mis_pin[] = "e7fd16b707ea709843673bd008042b4ade92359fb866e436d3c082ed85cd443c";
constexpr int version = 1;
constexpr std::size_t max_cc_vertices = 1000000, max_arcs = 8000000, max_mis_vertices = 256;
}  // namespace graphmine_ecl
