#pragma once
#include "internal.hpp"
#include "peregrine_protocol.hpp"

namespace graphmine::runtime {
bool peregrine_compiled() noexcept;
struct PeregrineOccurrences {
  std::uint64_t count;
  std::vector<std::vector<VertexIndex>> matches;
};
PeregrineOccurrences peregrine(const MiningGraph&, const MiningGraph&, bool induced, bool embeddings,
                                std::uint64_t list_limit, Work&);
}  // namespace graphmine::runtime
