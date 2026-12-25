#pragma once
#include <cstddef>

namespace graphmine_dygrass {
inline constexpr char pin[] = "3a69c8b45bf044fbf3b60b47cb5efa8c40576691";
inline constexpr std::size_t max_vertices = 64;
inline constexpr std::size_t max_updates = 32;
inline constexpr unsigned walkers = 512;
inline constexpr unsigned steps = 100;
inline constexpr float distortion = 100;
}  // namespace graphmine_dygrass
