#pragma once

namespace graphmine_cuda_floyd {
constexpr char pin[] = "c21f114eb4da7d4900a6017e293fdb0f43d94141";
constexpr int version = 1, max_vertices = 512;
constexpr int unreachable = 1 << 29;  // Actual value of the upstream MAX_DISTANCE macro.
}  // namespace graphmine_cuda_floyd
