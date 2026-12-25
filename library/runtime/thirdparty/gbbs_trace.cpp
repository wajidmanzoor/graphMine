#include "gbbs_trace.hpp"
#include "benchmarks/KCore/JulienneDBS17/KCore.h"

// The pinned Charikar entry point returns a scalar. Keep the order and the
// first maximizing position from that very invocation. Both observers call
// the unmodified functions and return their original values. The two headers
// included by DensestSubgraph.h have already been included at global scope.
namespace charikar_trace {
static std::vector<::gbbs::uintE> order;
static std::size_t winner;
namespace gbbs {
using namespace ::gbbs;
inline auto DegeneracyOrder(Graph& graph) {
  auto values = ::gbbs::DegeneracyOrder(graph);
  order.assign(values.begin(), values.end());
  return values;
}
namespace parlay {
using namespace ::parlay;
template<class Range> double reduce_max(Range& scores) {
  const double best = ::parlay::reduce_max(scores);
  winner = 0;
  while (winner < scores.size() && scores[winner] != best) ++winner;
  if (winner == scores.size()) throw std::runtime_error("No GBBS density witness");
  return best;
}
}  // namespace parlay
}  // namespace gbbs
#include "benchmarks/ApproximateDensestSubgraph/GreedyCharikar/DensestSubgraph.h"

Witness observe(Graph& graph) {
  const double score = gbbs::CharikarAppxDensestSubgraph(graph);
  return {std::move(order), winner, score};
}
}  // namespace charikar_trace
