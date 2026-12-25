#include "axoncuda.hpp"

namespace graphmine::runtime {
bool axoncuda_compiled() noexcept { return false; }
AxonPartition axoncuda_partition(const HypergraphInput&, std::size_t, int, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_AXONCUDA for AxonCUDA partitioning");
}
}  // namespace graphmine::runtime
