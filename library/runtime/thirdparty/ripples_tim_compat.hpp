#pragma once

#include "ripples/find_most_influential.h"
#include "ripples/generate_rrr_sets.h"
#include "ripples/imm_configuration.h"

// tim.h at 82b20dc calls the older vector overloads. Supply only the
// bookkeeping and range arguments added to the same pin's sequential APIs.
// Keep the sampled sets and their in-place order visible to the caller.
namespace ripples {
template <class Graph, class Generator, class Iterator, class Model>
void GenerateRRRSets(Graph& graph, Generator& generator, Iterator first, Iterator last,
                     Model&& model, sequential_tag&&) {
  GenerateRRRSetsRecord record{};
  GenerateRRRSets(graph, generator, first, last, record, std::forward<Model>(model), sequential_tag{});
}

template <class Graph, class Set>
auto FindMostInfluentialSet(const Graph& graph, std::size_t k, std::vector<Set>& sets,
                            sequential_tag&&) {
  if (sets.empty()) throw std::runtime_error("Ripples TIM+ requested an empty coverage sample");
  IMMConfiguration config;
  config.k = k;
  FindMostInfluentialSetRecord record{};
  return FindMostInfluentialSet(graph, config, sets.begin(), sets.end(), record, false, sequential_tag{});
}
}  // namespace ripples

#include "ripples/tim.h"
