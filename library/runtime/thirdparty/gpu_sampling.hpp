#pragma once
#include "sampling_input.hpp"
#include "csaw_protocol.hpp"
#include "nextdoor_protocol.hpp"
#include "skywalker_protocol.hpp"

namespace graphmine::runtime {
bool skywalker_compiled() noexcept;
bool nextdoor_compiled() noexcept;
bool csaw_compiled() noexcept;

inline bool gpu_sampling_backend(const std::string& id) {
  return id == "skywalker" || id == "nextdoor" || id == "c-saw";
}
using GpuSamplingResult = std::vector<std::vector<VertexIndex>>;
GpuSamplingResult gpu_walks(const std::string&, const WalkAdjacency&, const std::vector<VertexIndex>&,
                            std::uint64_t, std::uint64_t, int, Work&);
GpuSamplingResult gpu_sample(const std::string&, const SamplingInput&, const std::vector<VertexIndex>&,
                             std::uint64_t, std::uint64_t, int, Work&);
}  // namespace graphmine::runtime
