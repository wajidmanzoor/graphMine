#pragma once
#include <cstddef>
#include <string_view>

namespace graphmine_ligra_components {
inline constexpr char pin[] = "8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c";
inline constexpr char bfs[] = "ligra-bfs-cc";
inline constexpr char shortcut[] = "ligra-shortcut";
inline constexpr char propagation[] = "ligra-label-propagation";
inline constexpr std::size_t max_vertices = 4096;
inline constexpr std::size_t max_edges = 65536;
inline bool accepts(std::string_view name) noexcept {
  return name == bfs || name == shortcut || name == propagation;
}
inline const char* solver(std::string_view name) noexcept {
  return name == bfs ? "Ligra apps/BFSCC.C::Compute"
       : name == shortcut ? "Ligra apps/Components-Shortcut.C::Compute"
                          : "Ligra apps/Components.C::Compute";
}
}  // namespace graphmine_ligra_components
