#include "internal.hpp"
namespace graphmine::runtime {
bool boost_graph_compiled() noexcept { return false; }
json::object boost_bellman_ford(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_BOOST_GRAPH=ON");
}
json::object boost_closeness(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_BOOST_GRAPH=ON");
}
json::object boost_extension(const std::string&, const Graph&, const json::object&, const std::string&, Work&) { throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_BOOST_GRAPH=ON"); }
std::vector<std::int64_t> boost_flow(std::size_t, const std::vector<IntegerFlowArc>&, VertexIndex, VertexIndex, const std::string&, Work&) { throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_BOOST_GRAPH=ON"); }
std::vector<VertexIndex> boost_cardinality_matching(std::size_t,const std::vector<std::pair<VertexIndex,VertexIndex>>&,Work&) {throw Failure("backend_unavailable","Build with GRAPHMINE_WITH_BOOST_GRAPH=ON");}
}  // namespace graphmine::runtime
