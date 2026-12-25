#include "peregrine.hpp"

namespace graphmine::runtime {
bool peregrine_compiled() noexcept { return false; }
PeregrineOccurrences peregrine(const MiningGraph&, const MiningGraph&, bool, bool, std::uint64_t, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_PEREGRINE for Peregrine");
}
}  // namespace graphmine::runtime
