// Request conversion and original API calls only. Upstream source is unchanged.
#include <boost/json/src.hpp>
#include <fstream>
#include <cmath>
#include "benchmarks/KCore/JulienneDBS17/KCore.h"
#include "benchmarks/TriangleCounting/ShunTangwongsan15/Triangle.h"
#include "benchmarks/MaximalIndependentSet/RandomGreedy/MaximalIndependentSet.h"
#include "benchmarks/MaximalMatching/RandomGreedy/MaximalMatching.h"
#include "benchmarks/SCAN/Naive/scan.h"
#include "benchmarks/LowDiameterDecomposition/MPX13/LowDiameterDecomposition.h"
#include "benchmarks/ApproximateSetCover/MANISBPT11/ApproximateSetCover.h"
#include "benchmarks/Spanner/MPXV15/Spanner.h"
#include "gbbs_trace.hpp"
#include "gbbs_protocol.hpp"
namespace {
namespace json=boost::json;
using namespace graphmine::runtime;
json::object execute(const json::object& request) {
  if(request.at("protocol").to_number<unsigned>()!=gbbs_protocol_version || request.at("source_commit").as_string()!=gbbs_source_commit)
    throw std::invalid_argument("GBBS protocol/source pin mismatch");
  const auto n=request.at("n").to_number<std::size_t>();
  const auto& values=request.at("edges").as_array();
  if(n<1 || n>4096 || values.size()>131072)throw std::invalid_argument("GBBS requires 1..4096 vertices and at most 131072 normalized edges");
  using Graph=gbbs::symmetric_graph<gbbs::symmetric_vertex,gbbs::empty>;
  gbbs::sequence<Graph::edge> edges;
  for(const auto& item:values) {
    const auto& row=item.as_array();auto u=row[0].to_number<gbbs::uintE>(),v=row[1].to_number<gbbs::uintE>();
    if(u>=n || v>=n || u==v)throw std::invalid_argument("Invalid normalized GBBS edge");
    edges.push_back({u,v,gbbs::empty{}});
  }
  auto graph=Graph::from_edges(edges,n);
  const std::string op(request.at("operation").as_string());const auto& args=request.at("parameters").as_object();
  if (op == "graph-spanners") {
    const auto k = args.at("stretch").to_number<std::uint64_t>();
    if (k < 1 || k > 512 || n < 2 || n > 512 || values.size() > 8192 ||
        request.at("directed").as_bool() || request.at("weighted").as_bool())
      throw std::invalid_argument("GBBS MPXV15 requires bounded unweighted undirected input");
    // Match the upstream Spanner.cc driver. Parlay's default seed is zero.
    const double beta = std::log(static_cast<double>(n)) / (2 * k);
    const auto result = gbbs::spanner::Spanner(graph, beta);
    json::array pairs;
    for (const auto& edge : result) pairs.push_back(json::array{edge.first, edge.second});
    return {{"edges", pairs}, {"beta", beta}};
  }
  if (op == "densest-subgraph") {
    const auto [trace, winner, score] = charikar_trace::observe(graph);
    json::array order;
    for (const auto v : trace) order.push_back(v);
    return {{"order", order}, {"position", winner}, {"score", score}};
  }
  if (op == "set-cover") {
    const auto sets = args.at("sets").to_number<std::size_t>();
    if (sets == 0 || sets >= n) throw std::invalid_argument("Missing side of set cover");
    // SetCover packs outgoing rows in place. Keep only set -> element
    // arcs, using the GBBS filter for asymmetric adjacency in this container.
    auto is_set = [=](gbbs::uintE u, gbbs::uintE v, gbbs::empty) {
      return u < sets && v >= sets;
    };
    auto incidence = gbbs::filterGraph(graph, is_set);
    auto cover = gbbs::SetCover(incidence);
    json::array selected;
    for (const auto u : cover) selected.push_back(u);
    return {{"vertices", selected}};
  }
  if(op=="k-core") { auto core=gbbs::KCore(graph);json::array out;for(auto k:core)out.push_back(k);return {{"core",out}}; }
  if(op=="degeneracy-ordering") { auto order=gbbs::DegeneracyOrder(graph);json::array out;for(auto v:order)out.push_back(v);return {{"ordering",out}}; }
  if(op=="maximal-independent-set") {
    auto selected=gbbs::MaximalIndependentSet_rootset::MaximalIndependentSet(graph);json::array out;
    for(std::size_t v=0;v<n;++v)if(selected[v])out.push_back(v);return {{"vertices",out}};
  }
  if(op=="maximal-matching") {
    auto matching=gbbs::MaximalMatching(graph);json::array out;
    for(auto e:matching)out.push_back(json::array{std::get<0>(e),std::get<1>(e)});return {{"edges",out}};
  }
  if(op=="triangle-counting") {
    json::array out;const bool enumerate=args.at("enumerate").as_bool();const auto limit=args.at("limit").to_number<std::size_t>();
    auto emit=[&](gbbs::uintE u,gbbs::uintE v,gbbs::uintE w){if(enumerate && out.size()<limit)out.push_back(json::array{u,v,w});};
    auto count=gbbs::Triangle_degree_ordering(graph,emit);return {{"count",count},{"triangles",out}};
  }
  if(op=="structural-clustering-scan") {
    const auto mu=args.at("mu").to_number<std::uint64_t>();const auto epsilon=args.at("epsilon").to_number<double>();
    if(mu<1 || !std::isfinite(epsilon) || epsilon<=0 || epsilon>1)throw std::invalid_argument("Invalid SCAN parameters");
    auto membership=gbbs::naive_scan::Cluster(&graph,mu,static_cast<float>(epsilon));json::array out;
    for(const auto& memberships:membership){json::array row;for(auto c:memberships)row.push_back(c);out.push_back(row);}return {{"memberships",out}};
  }
  if(op=="low-diameter-decomposition") {
    const auto beta=args.at("beta").to_number<double>();if(!std::isfinite(beta) || beta<.01 || beta>1)throw std::invalid_argument("beta must be in [.01,1]");
    auto membership=gbbs::LDD(graph,beta,true);json::array out;for(auto c:membership)out.push_back(c);return {{"membership",out}};
  }
  throw std::invalid_argument("Unknown GBBS operation");
}
}
int main(int argc,char** argv) {
  if(argc!=3)return 2;
  json::object response{{"protocol",gbbs_protocol_version},{"source_commit",gbbs_source_commit}};
  try {
    std::ifstream input(argv[1]);if(!input)throw std::runtime_error("Cannot read GBBS input");
    const std::string text((std::istreambuf_iterator<char>(input)),{});
    response["result"]=execute(json::parse(text).as_object());response["ok"]=true;
  } catch(const std::bad_alloc&){response["ok"]=false;response["error_code"]="resource_limit";response["error"]="GBBS allocation failed";
  } catch(const std::invalid_argument& e){response["ok"]=false;response["error_code"]="unsupported_input";response["error"]=e.what();
  } catch(const std::exception& e){response["ok"]=false;response["error_code"]="backend_failure";response["error"]=e.what();}
  std::ofstream output(argv[2]);output<<json::serialize(response);return output?0:2;
}
