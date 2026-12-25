// This worker only constructs NetworKit inputs and calls its unchanged public APIs.
// It runs separately so upstream global random state, OpenMP settings and unbounded
// convergence loops cannot interfere with another GraphMine request.
#include <boost/json/src.hpp>
#include <omp.h>

#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>

#include <networkit/auxiliary/Random.hpp>
#include <networkit/centrality/Closeness.hpp>
#include <networkit/centrality/TopCloseness.hpp>
#include <networkit/centrality/EigenvectorCentrality.hpp>
#include <networkit/centrality/HarmonicCloseness.hpp>
#include <networkit/centrality/KatzCentrality.hpp>
#include <networkit/centrality/LocalClusteringCoefficient.hpp>
#include <networkit/community/PLP.hpp>
#include <networkit/community/PLM.hpp>
#include <networkit/community/ParallelLeiden.hpp>
#include <networkit/centrality/ApproxGroupBetweenness.hpp>
#include <networkit/centrality/GroupDegree.hpp>
#include <networkit/centrality/DegreeCentrality.hpp>
#include <networkit/coarsening/ParallelPartitionCoarsening.hpp>
#include <networkit/community/Modularity.hpp>
#include <networkit/community/Coverage.hpp>
#include <networkit/community/EdgeCut.hpp>
#include <networkit/scd/SetConductance.hpp>
#include <networkit/generators/RmatGenerator.hpp>
#include <networkit/generators/LFRGenerator.hpp>
#include <networkit/centrality/CoreDecomposition.hpp>
#include <networkit/centrality/Betweenness.hpp>
#include <networkit/centrality/KadabraBetweenness.hpp>
#include <networkit/distance/BFS.hpp>
#include <networkit/centrality/GroupCloseness.hpp>
#include <networkit/correlation/Assortativity.hpp>
#include <networkit/distance/Diameter.hpp>
#include <networkit/distance/Eccentricity.hpp>
#include <networkit/global/ClusteringCoefficient.hpp>
#include <networkit/graph/Graph.hpp>
#include <networkit/centrality/PageRank.hpp>
#include <networkit/centrality/DynBetweenness.hpp>
#include <networkit/components/ConnectedComponents.hpp>
#include <networkit/components/DynConnectedComponents.hpp>
#include <networkit/components/DynWeaklyConnectedComponents.hpp>
#include <networkit/distance/AStar.hpp>
#include <networkit/distance/BidirectionalDijkstra.hpp>
#include <networkit/distance/CommuteTimeDistance.hpp>
#include <networkit/algebraic/CSRMatrix.hpp>
#include <networkit/numerics/LAMG/Lamg.hpp>
#include <networkit/distance/EffectiveDiameterApproximation.hpp>
#include <networkit/dynamics/GraphEvent.hpp>
#include <networkit/generators/ErdosRenyiGenerator.hpp>
#include <networkit/generators/BarabasiAlbertGenerator.hpp>
#include <networkit/graph/GraphTools.hpp>
#include <networkit/scd/PageRankNibble.hpp>
#include <networkit/scd/ApproximatePageRank.hpp>
#include <networkit/linkprediction/KatzIndex.hpp>


#include "networkit_protocol.hpp"

namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
struct InputLimit : std::runtime_error { using std::runtime_error::runtime_error; };

std::uint64_t natural(const json::value& value) {
  if (value.is_uint64()) return value.as_uint64();
  if (value.is_int64() && value.as_int64() >= 0) return value.as_int64();
  throw std::invalid_argument("Worker expected a nonnegative integer");
}
json::array scores(const std::vector<double>& values) {
  json::array result;
  result.reserve(values.size());
  for (const auto value : values) {
    if (!std::isfinite(value)) throw std::runtime_error("NetworKit returned a non-finite score");
    result.push_back(value);
  }
  return result;
}
// Upstream scores ordered pairs for which an INTERNAL vertex is in S.
// GraphMine also excludes both endpoints in S. For each vertex outside S
// attach j pendant leaves. The score is a quadratic in j, since leaf paths
// are the original shortest paths with fixed end edges. Each distinct
// outside-outside pair contributes twice its fraction to the j^2 term.
// Two leaves of one parent contribute zero. Taking the second difference
// therefore isolates exactly four times the desired unordered score.
double outside_pairs(const NetworKit::Graph& graph, const std::vector<NetworKit::node>& group) {
  const auto n = graph.numberOfNodes();
  std::vector<bool> member(n, false);
  for (auto v : group) member.at(v) = true;
  const auto score = [&](const NetworKit::Graph& extended) {
    NetworKit::ApproxGroupBetweenness evaluator(extended, group.size(), .1);
    return evaluator.scoreOfGroup(group, false);
  };
  const double base = score(graph);
  auto extended = graph;
  const auto augment = [&]() {
    for (NetworKit::node v = 0; v < n; ++v) {
      if (!member[v]) {
        const auto leaf = extended.addNode();
        extended.addEdge(v, leaf);
      }
    }
    return score(extended);
  };
  const double one = augment();
  const double two = augment();
  return (two - 2 * one + base) / 4;
}

json::array degree_table(const NetworKit::Graph& graph, bool histogram) {
  json::array rows;
  if (!graph.numberOfNodes()) return rows;
  NetworKit::DegreeCentrality algorithm(graph);
  algorithm.run();
  std::vector<NetworKit::index> degree;
  for (double score : algorithm.scores()) {
    if (!std::isfinite(score) || score < 0 || score >= graph.numberOfNodes() || std::trunc(score) != score)
      throw std::runtime_error("Invalid degree from NetworKit");
    degree.push_back(static_cast<NetworKit::index>(score));
  }
  const NetworKit::Partition classes(degree);
  const auto counts = classes.subsetSizeMap();
  if (histogram) {
    for (NetworKit::count k = 0; k <= counts.rbegin()->first; ++k)
      rows.push_back(json::object{{"degree", k}, {"count", counts.count(k) ? counts.at(k) : 0}});
    return rows;
  }
  // Coarsening sums edges between degree classes. GraphMine reports
  // both orientations, so an edge within a class contributes twice.
  NetworKit::ParallelPartitionCoarsening coarsen(graph, classes, false);
  coarsen.run();
  const auto& coarse = coarsen.getCoarseGraph();
  const auto& mapping = coarsen.getFineToCoarseNodeMapping();
  std::map<NetworKit::count, NetworKit::node> parts;
  for (NetworKit::node v = 0; v < graph.numberOfNodes(); ++v)
    if (degree[v]) parts[degree[v]] = mapping.at(v);
  if (parts.size() > 256) throw InputLimit("Mixing table supports at most 256 nonzero degree classes");
  for (const auto& [k, u] : parts) {
    for (const auto& [l, v] : parts) {
      const auto count = coarse.weight(u, v) * (u == v ? 2 : 1);
      if (!std::isfinite(count) || count < 0 || count > 2 * graph.numberOfEdges() || std::trunc(count) != count)
        throw std::runtime_error("Invalid NetworKit degree-class weight");
      rows.push_back(json::object{{"source_degree", k}, {"target_degree", l},
                                  {"count", static_cast<NetworKit::count>(count)}});
    }
  }
  return rows;
}

json::object execute(const json::object& request) {
  if (natural(request.at("protocol")) != networkit_protocol_version ||
      request.at("source_commit").as_string() != networkit_source_commit)
    throw std::invalid_argument("NetworKit worker protocol or source pin mismatch");
  const auto n = natural(request.at("n"));
  NetworKit::Graph graph(n, request.at("weighted").as_bool(), request.at("directed").as_bool());
  for (const auto& value : request.at("edges").as_array()) {
    const auto& edge = value.as_array();
    const auto u = natural(edge.at(0)), v = natural(edge.at(1));
    const auto weight = edge.at(2).to_number<double>();
    if (u >= n || v >= n || u == v || !std::isfinite(weight) || weight < 0)
      throw std::invalid_argument("Invalid normalized NetworKit edge");
    graph.addEdge(u, v, weight);
  }
  const auto& p = request.at("parameters").as_object();
  const auto operation = request.at("operation").as_string();
  // The initial profiles use one thread. In particular PLP's asynchronous
  // updates otherwise depend on scheduling; this is a declared backend limit.
  omp_set_dynamic(0);
  omp_set_num_threads(1);
  if (p.contains("seed")) Aux::Random::setSeed(natural(p.at("seed")), false);
  json::object result{{"threads", 1}};
  if (operation == "pagerank") {
    NetworKit::PageRank algorithm(graph,p.at("alpha").to_number<double>(),p.at("tolerance").to_number<double>(),false,NetworKit::PageRank::SinkHandling::DISTRIBUTE_SINKS);
    algorithm.maxIterations=natural(p.at("max_iterations")); algorithm.norm=NetworKit::PageRank::Norm::L1_NORM;
    algorithm.run();result["scores"]=scores(algorithm.scores());result["iterations"]=algorithm.numberOfIterations();
  } else if(operation == "astar" || operation == "bidirectional") {
    json::array distances,predecessors;const auto source=natural(p.at("source"));
    std::vector<double> heuristic(n,0.);
    for(NetworKit::node v=0;v<n;++v) {
      if(v==source) {distances.push_back(0);predecessors.push_back(nullptr);continue;}
      std::unique_ptr<NetworKit::STSP> algorithm;
      if(operation=="astar")algorithm=std::make_unique<NetworKit::AStar>(graph,heuristic,source,v,true);
      else algorithm=std::make_unique<NetworKit::BidirectionalDijkstra>(graph,source,v,true);
      algorithm->run();const auto distance=algorithm->getDistance();
      if(!std::isfinite(distance) || distance==std::numeric_limits<double>::max()) {distances.push_back(nullptr);predecessors.push_back(nullptr);continue;}
      const auto path=algorithm->getPath();distances.push_back(distance);predecessors.push_back(path.empty()?source:path.back());
    }
    result["distances"]=std::move(distances);result["predecessors"]=std::move(predecessors);
  } else if (operation == "link_katz") {
    const auto length = natural(p.at("max_path_length"));
    const double damping = p.at("damping").to_number<double>();
    if (graph.isDirected() || graph.isWeighted() || n > 64 || !length || length > 6 ||
        (damping != .5 && damping != .25 && damping != .125 && damping != .0625))
      throw InputLimit("Invalid bounded NetworKit Katz parameters");
    NetworKit::KatzIndex index(graph, length, damping);
    json::array values;
    for (const auto& pair : p.at("pairs").as_array()) {
      const auto& ends = pair.as_array();
      const auto u = natural(ends.at(0)), v = natural(ends.at(1));
      if (u >= v || v >= n) throw InputLimit("Invalid Katz pair");
      values.push_back(index.run(u, v));
    }
    result["values"] = std::move(values);
  } else if (operation == "link_rooted") {
    const double restart = p.at("restart_probability").to_number<double>();
    if (graph.isDirected() || graph.isWeighted() || n > 64 || !(restart >= .1 && restart <= .9))
      throw InputLimit("Invalid bounded NetworKit rooted PageRank parameters");
    // NetworKit pushes on the lazy walk. Eliminate its stay probability
    // algebraically to match the non-lazy restart probability in the API.
    const double alpha = restart / (2 - restart);
    json::array vectors;
    for (const auto& id : p.at("roots").as_array()) {
      const auto root = natural(id);
      if (root >= n || !graph.degree(root))
        throw InputLimit("Rooted PageRank requires positive degree at each candidate endpoint");
      // The implementation retains push state, so use a fresh instance per root.
      NetworKit::ApproximatePageRank rank(graph, alpha, 1e-14);
      std::vector<double> values(n);
      std::vector<bool> seen(n);
      for (const auto& [v, value] : rank.run(root)) {
        if (v >= n || seen[v]) throw std::runtime_error("Invalid rooted PageRank vertex");
        seen[v] = true;
        values[v] = value;
      }
      vectors.push_back(json::object{{"root", root}, {"scores", scores(values)}});
    }
    result["vectors"] = std::move(vectors);
  } else if (operation == "kemeny_resistance" || operation == "current_flow") {
    const bool current = operation == "current_flow";
    if (current && (graph.isDirected() || !graph.isWeighted() || n < 3 || n > 32))
      throw InputLimit("Current flow requires 3..32 undirected vertices with conductances");
    NetworKit::ConnectedComponents connected(graph);
    connected.run();
    if (connected.numberOfComponents() != 1)
      throw InputLimit(current ? "Current flow requires connected input" : "Kemeny requires connected input");
    // The tolerance argument to CommuteTimeDistance only controls random
    // projections. Its single-pair method fixes the solver tolerance at
    // 1e-5. Use the same public NetworKit solver with a tighter setting.
    NetworKit::Lamg<NetworKit::CSRMatrix> solver(1e-14);
    solver.setupConnected(NetworKit::CSRMatrix::laplacianMatrix(graph));
    // One unit injection per non-ground vertex gives all columns of
    // the grounded inverse. Subtract the floating gauge in the adapter.
    const auto n = graph.numberOfNodes();
    json::array potentials;
    std::vector<NetworKit::Vector> solutions;
    for (NetworKit::node u = 0; u + 1 < n; ++u) {
      NetworKit::Vector injection(n, 0.), potential(n, 0.);
      injection[u] = 1.;
      injection[n - 1] = -1.;
      solver.solve(injection, potential, 1000, 32768);
      json::array column;
      for (NetworKit::node i = 0; i < n; ++i) {
        if (!std::isfinite(potential[i]))
          throw std::runtime_error("Nonfinite NetworKit potential");
        column.push_back(potential[i]);
      }
      potentials.push_back(std::move(column));
      if (current) solutions.push_back(std::move(potential));
    }
    result["potentials"] = std::move(potentials);
    if (current) {
      // The last voltage column is the zero reference. Subtracting two
      // columns gives a unit source/sink solution up to a constant gauge.
      solutions.emplace_back(n, 0.);
      graph.indexEdges();
      const auto incidence = NetworKit::CSRMatrix::incidenceMatrix(graph);
      auto magnitude = incidence;
      const auto absolute = [](double value) { return std::abs(value); };
      magnitude.apply(absolute);
      NetworKit::Vector total(n, 0.);
      for (NetworKit::node s = 0; s < n; ++s) {
        for (NetworKit::node t = s + 1; t < n; ++t) {
          // The two factors of sqrt(conductance) in |B| |B^T x|
          // yield the sum of absolute incident currents at each vertex.
          auto flow = NetworKit::CSRMatrix::mTvMultiply(incidence, solutions[s] - solutions[t]);
          flow.apply(absolute);
          auto incident = magnitude * flow;
          incident[s] = incident[t] = 0.;
          total += incident;
        }
      }
      total *= .5;
      json::array values;
      for (NetworKit::node v = 0; v < n; ++v) {
        if (!std::isfinite(total[v])) throw std::runtime_error("Nonfinite NetworKit current");
        values.push_back(total[v]);
      }
      result["throughflow"] = std::move(values);
    }
  } else if(operation == "resistance") {
    NetworKit::ConnectedComponents connected(graph);connected.run();
    if(connected.numberOfComponents()!=1)throw InputLimit("Electrical profiles require connected input");
    NetworKit::CommuteTimeDistance algorithm(graph);
    const double volume=NetworKit::GraphTools::volume(graph);json::array values;
    for(const auto& pair:p.at("pairs").as_array()) {
      const auto u=natural(pair.as_array()[0]),v=natural(pair.as_array()[1]);
      const auto distance=u==v?0.:algorithm.runSinglePair(u,v);
      const auto value=distance*distance/volume;
      if(!std::isfinite(value) || value<0)throw std::runtime_error("Invalid effective resistance");
      values.push_back(value);
    }
    result["values"]=std::move(values);
  } else if(operation == "effective_diameter") {
    NetworKit::ConnectedComponents connected(graph);connected.run();if(connected.numberOfComponents()!=1)throw InputLimit("ANF requires connected input");
    NetworKit::EffectiveDiameterApproximation algorithm(graph,p.at("ratio").to_number<double>(),natural(p.at("sketches")),natural(p.at("extra_bits")));
    algorithm.run();const auto value=algorithm.getEffectiveDiameter();
    if(!std::isfinite(value) || value<0)throw std::runtime_error("Invalid ANF estimate");result["value"]=value;
  } else if(operation == "nibble") {
    std::set<NetworKit::node> seeds;for(const auto& x:p.at("seeds").as_array())seeds.insert(natural(x));
    NetworKit::PageRankNibble algorithm(graph,p.at("alpha").to_number<double>(),p.at("epsilon").to_number<double>());
    json::array selected;for(const auto v:algorithm.expandOneCommunity(seeds))selected.push_back(v);result["vertices"]=std::move(selected);
  } else if(operation == "dynamic_components" || operation == "dynamic_betweenness") {
    std::unique_ptr<NetworKit::DynConnectedComponents> cc;
    std::unique_ptr<NetworKit::DynWeaklyConnectedComponents> weak;
    std::unique_ptr<NetworKit::DynBetweenness> bc;
    if(operation=="dynamic_betweenness") {
      NetworKit::ConnectedComponents connected(graph);connected.run();
      if(connected.numberOfComponents()!=1)throw InputLimit("Dynamic betweenness requires a connected initial graph");
      bc=std::make_unique<NetworKit::DynBetweenness>(graph);bc->run();
    } else if(graph.isDirected()) {weak=std::make_unique<NetworKit::DynWeaklyConnectedComponents>(graph);weak->run();}
    else {cc=std::make_unique<NetworKit::DynConnectedComponents>(graph);cc->run();}
    json::array states;
    auto snapshot=[&]() {
      json::object state;
      if(bc)state["scores"]=scores(bc->scores());
      else {json::array assignment;for(NetworKit::node v=0;v<n;++v)assignment.push_back(cc?cc->componentOfNode(v):weak->componentOfNode(v));state["assignment"]=std::move(assignment);}
      states.push_back(std::move(state));
    };snapshot();
    for(const auto& raw:p.at("updates").as_array()) {
      const auto& e=raw.as_object();const auto u=natural(e.at("source")),v=natural(e.at("target"));
      const bool add=e.at("operation")=="insert";
      if((add && graph.hasEdge(u,v)) || (!add && !graph.hasEdge(u,v)))throw InputLimit("Update does not change normalized graph topology");
      if(bc && !add)throw InputLimit("Dynamic betweenness supports insertions only");
      if(add)graph.addEdge(u,v);else graph.removeEdge(u,v);
      NetworKit::GraphEvent event(add?NetworKit::GraphEvent::EDGE_ADDITION:NetworKit::GraphEvent::EDGE_REMOVAL,u,v);
      if(bc)bc->update(event);else if(cc)cc->update(event);else weak->update(event);snapshot();
    }
    result["states"]=std::move(states);
  } else if (operation == "rmat_draws") {
    const auto& q = p.at("quadrants").as_array();
    // Weighted R-MAT with zero node reduction and no discarded loops
    // performs precisely n*edgeFactor draws. Weights are multiplicities.
    NetworKit::RmatGenerator algorithm(natural(p.at("scale")), natural(p.at("factor")),
        q.at(0).to_number<double>(), q.at(1).to_number<double>(),
        q.at(2).to_number<double>(), q.at(3).to_number<double>(), true, 0, false);
    const auto generated = algorithm.generate();
    json::array counts;
    generated.forEdges([&](NetworKit::node u, NetworKit::node v, double weight) {
      if (!std::isfinite(weight) || weight < 1 || weight > 65536 || weight != std::trunc(weight))
        throw std::runtime_error("Invalid R-MAT draw multiplicity");
      counts.push_back(json::array{u, v, static_cast<std::uint64_t>(weight)});
    });
    result["counts"] = std::move(counts);
  } else if (operation == "lfr") {
    const auto minimum = natural(p.at("min_community"));
    NetworKit::LFRGenerator algorithm(n);
    // NetworKit takes negative exponents. Fit all degrees in even
    // the smallest possible community before stochastic assignment.
    algorithm.generatePowerlawDegreeSequence(natural(p.at("average_degree")), minimum - 1,
                                             -p.at("tau1").to_number<double>());
    algorithm.generatePowerlawCommunitySizeSequence(minimum, n / 2, -p.at("tau2").to_number<double>());
    algorithm.setMu(p.at("mixing").to_number<double>());
    algorithm.run();
    const auto generated = algorithm.getMoveGraph();
    const auto groups = algorithm.getMovePartition();
    json::array edges, assignment;
    generated.forEdges([&](NetworKit::node u, NetworKit::node v) { edges.push_back(json::array{u, v}); });
    for (NetworKit::node v = 0; v < n; ++v) assignment.push_back(groups.subsetOf(v));
    result["assignment"] = std::move(assignment);
    result["edges"] = std::move(edges);
  } else if (operation == "set_cut") {
    std::set<NetworKit::node> members;
    std::vector<NetworKit::index> labels(n, 0);
    for (const auto& id : p.at("vertices").as_array()) {
      members.insert(natural(id));
      labels.at(natural(id)) = 1;
    }
    NetworKit::SetConductance conductance(graph, members);
    conductance.run();
    NetworKit::EdgeCut cut;
    result["cut_size"] = cut.getQuality(NetworKit::Partition(labels), graph);
    result["conductance"] = conductance.getConductance();
  } else if (operation == "partition_metric") {
    std::vector<NetworKit::index> labels;
    for (const auto& v : p.at("assignment").as_array()) labels.push_back(natural(v));
    NetworKit::Partition partition(labels);
    const auto& mode = p.at("mode");
    NetworKit::EdgeCut cut;
    if (mode == "modularity") {
      NetworKit::Modularity modularity;
      result["value"] = graph.totalEdgeWeight() > 0 ? modularity.getQuality(partition, graph) : 0.;
    } else if (mode == "edge_cut") {
      result["value"] = cut.getQuality(partition, graph);
    } else {
      // Ratio cut sums the one-versus-rest boundary of each class
      // divided by its number of vertices.
      double ratio = 0;
      for (const auto& [label, size] : partition.subsetSizeMap()) {
        std::vector<NetworKit::index> binary(n);
        for (NetworKit::node v = 0; v < n; ++v) binary[v] = labels[v] == label;
        ratio += cut.getQuality(NetworKit::Partition(binary), graph) / size;
      }
      result["value"] = ratio;
    }
  } else if(operation == "generator") {
    NetworKit::Graph generated;
    if(p.at("model")=="erdos_renyi") {
      NetworKit::ErdosRenyiGenerator algorithm(n,p.at("probability").to_number<double>(),p.at("directed").as_bool(),false);generated=algorithm.generate();
    } else {
      const auto m=natural(p.at("attachment_edges"));NetworKit::Graph initial(m+1,false,false);
      for(NetworKit::node v=1;v<=m;++v)initial.addEdge(0,v);
      NetworKit::BarabasiAlbertGenerator algorithm(m,n,initial,true);generated=algorithm.generate();
    }
    json::array edges;generated.forEdges([&](NetworKit::node u,NetworKit::node v){edges.push_back(json::array{u,v});});result["edges"]=std::move(edges);
  } else if (operation == "core") {
    NetworKit::CoreDecomposition algorithm(graph, false); algorithm.run();
    result["scores"] = scores(algorithm.scores());
  } else if (operation == "sampled_brandes") {
    const auto k = natural(p.at("k"));
    if (graph.isWeighted() || n < 3 || n > 64 || k < 2 || k > n)
      throw InputLimit("NetworKit sampled Brandes needs 3..64 vertices, 2..n sources and unit lengths");
    const auto chosen = NetworKit::GraphTools::randomNodes(graph, k);
    if (chosen.size() != k) throw std::runtime_error("Incomplete NetworKit source sample");
    // Both runs must accumulate ordered source-target pairs. The upstream
    // graph constructor expands each undirected edge into two arcs.
    NetworKit::Graph base(graph, false, true);
    auto augmented = base;
    json::array ids;
    for (auto s : chosen) {
      ids.push_back(s);
      const auto copy = augmented.addNode();
      // A source copy cannot be entered. Its one-step path to s contributes
      // no interior vertex. Every other shortest path starts with the same
      // first hop as from s, since going via s would add a redundant step.
      augmented.addEdge(copy, s);
      base.forNeighborsOf(s, [&](NetworKit::node v) { augmented.addEdge(copy, v); });
    }
    NetworKit::Betweenness before(base, false), after(augmented, false);
    before.run();
    after.run();
    result["sources"] = std::move(ids);
    result["baseline"] = scores(before.scores());
    result["augmented"] = scores(after.scores());
  } else if (operation == "kadabra") {
    if (graph.isDirected() || graph.isWeighted() || n < 4 || n > 64 ||
        graph.numberOfEdges() == n * (n - 1) / 2)
      throw InputLimit("KADABRA requires noncomplete, undirected, unweighted input with 4..64 vertices");
    // The pinned backtracker can mishandle competing shortest paths. A
    // unique shortest path leaves exactly one predecessor at every step.
    for (NetworKit::node u = 0; u < n; ++u) {
      NetworKit::BFS bfs(graph, u, true);
      bfs.run();
      for (NetworKit::node v = u + 1; v < n; ++v)
        if (bfs._numberOfPaths(v) != 1.)
          throw InputLimit("KADABRA requires exactly one shortest path between each pair of vertices");
    }
    NetworKit::KadabraBetweenness sampler(graph, .005, .01, true);
    sampler.run();
    result["scores"] = scores(sampler.scores());
    result["sample_count"] = sampler.getNumberOfIterations();
    NetworKit::Betweenness verifier(graph, true);
    verifier.run();
    result["verification_scores"] = scores(verifier.scores());
  } else if (operation == "brandes" || operation == "edge_brandes") {
    if(n==0) {result["scores"]=json::array{};result["edges"]=json::array{};return result;}
    graph.indexEdges();
    NetworKit::Betweenness algorithm(graph, false, operation == "edge_brandes"); algorithm.run();
    result["scores"] = scores(algorithm.scores());
    if (operation == "edge_brandes") {
      const auto values = algorithm.edgeScores(); json::array rows;
      graph.forEdges([&](NetworKit::node u, NetworKit::node v, double, NetworKit::edgeid e) {
        if (!std::isfinite(values[e])) throw std::runtime_error("Nonfinite edge betweenness");
        rows.push_back(json::array{u,v,values[e]});
      }); result["edges"] = std::move(rows);
    }
  } else if (operation == "plm") {
    NetworKit::PLM algorithm(graph, false, p.at("resolution").to_number<double>(), "none"); algorithm.run();
    const auto partition = algorithm.getPartition(); json::array assignment;
    for (NetworKit::node v=0;v<n;++v) assignment.push_back(partition.subsetOf(v));
    result["assignment"] = std::move(assignment); result["iterations"] = nullptr;
  } else if (operation == "leiden") {
    NetworKit::ParallelLeiden algorithm(graph, 3, true, p.at("resolution").to_number<double>());
    algorithm.run();
    auto partition = algorithm.getPartition();
    partition.compact();
    json::array assignment;
    for (NetworKit::node v = 0; v < n; ++v) assignment.push_back(partition.subsetOf(v));
    result["assignment"] = std::move(assignment);
    result["iterations"] = nullptr;
  } else if (operation == "group_betweenness" || operation == "group_degree") {
    std::vector<NetworKit::node> group;
    for (const auto& v : p.at("vertices").as_array()) group.push_back(natural(v));
    if (operation == "group_degree") {
      NetworKit::GroupDegree algorithm(graph, group.size(), false);
      result["value"] = algorithm.scoreOfGroup(group);
    } else {
      if (group.empty()) {
        NetworKit::ApproxGroupBetweenness algorithm(graph, natural(p.at("k")), .1);
        algorithm.run();
        group = algorithm.groupMaxBetweenness();
      }
      result["value"] = outside_pairs(graph, group);
    }
    json::array vertices;
    for (auto v : group) vertices.push_back(v);
    result["vertices"] = std::move(vertices);
  } else if (operation == "degree_histogram" || operation == "degree_mixing") {
    result["rows"] = degree_table(graph, operation == "degree_histogram");
  } else if (operation == "group_closeness") {
    std::vector<NetworKit::node> group; for (const auto& v:p.at("vertices").as_array()) group.push_back(natural(v));
    NetworKit::GroupCloseness algorithm(graph); result["value"] = algorithm.scoreOfGroup(group);
  } else if (operation == "assortativity") {
    std::vector<double> degrees(n); for(NetworKit::node v=0;v<n;++v) degrees[v]=graph.degree(v);
    // Numeric upstream assortativity visits each edge once. Supply both orientations
    // to represent the undirected endpoint-pair distribution in the shared contract.
    NetworKit::Graph symmetric(n,false,true);
    graph.forEdges([&](NetworKit::node u,NetworKit::node v){symmetric.addEdge(u,v);symmetric.addEdge(v,u);});
    NetworKit::Assortativity algorithm(symmetric,degrees); algorithm.run(); const auto value=algorithm.getCoefficient();
    result["value"] = std::isfinite(value) ? json::value(value) : json::value(nullptr);
  } else if (operation == "partition_quality") {
    std::vector<NetworKit::index> labels; for(const auto& v:p.at("assignment").as_array()) labels.push_back(natural(v));
    NetworKit::Partition partition(labels);
    NetworKit::Modularity modularity; NetworKit::Coverage coverage;
    result["modularity"] = graph.numberOfEdges() ? modularity.getQuality(partition,graph) : 0.;
    result["coverage"] = graph.numberOfEdges() ? json::value(coverage.getQuality(partition,graph)) : json::value(nullptr);
  } else if (operation == "eigenvector") {
    NetworKit::EigenvectorCentrality algorithm(graph, p.at("tolerance").to_number<double>());
    algorithm.run();
    result["scores"] = scores(algorithm.scores());
  } else if (operation == "katz") {
    NetworKit::KatzCentrality algorithm(graph, p.at("alpha").to_number<double>(),
        p.at("beta").to_number<double>(), p.at("tolerance").to_number<double>());
    algorithm.run();
    result["scores"] = scores(algorithm.scores());
  } else if (operation == "top_closeness") {
    const auto k = natural(p.at("top_k"));
    if (n < 2 || n > 4096 || k == 0 || k > n || graph.isDirected() || graph.isWeighted())
      throw InputLimit("TopCloseness requires 1 <= k <= n and 2..4096 undirected unweighted vertices");
    NetworKit::ConnectedComponents connected(graph);
    connected.run();
    if (connected.numberOfComponents() != 1)
      throw InputLimit("TopCloseness requires a connected graph");
    NetworKit::TopCloseness algorithm(graph, k);
    algorithm.run();
    // Include every boundary tie before resolving by external ID in the parent.
    json::array nodes;
    for (const auto v : algorithm.topkNodesList(true)) nodes.push_back(v);
    result["nodes"] = std::move(nodes);
    result["scores"] = scores(algorithm.topkScoresList(true));
  } else if (operation == "closeness") {
    const auto variant = p.at("normalization").as_string() == "wasserman_faust"
        ? NetworKit::ClosenessVariant::GENERALIZED : NetworKit::ClosenessVariant::STANDARD;
    std::unique_ptr<NetworKit::Closeness> algorithm;
    try {
      algorithm = std::make_unique<NetworKit::Closeness>(graph, true, variant);
    } catch (const std::runtime_error& error) {
      // The unchanged constructor rejects STANDARD on disconnected input.
      throw InputLimit(error.what());
    }
    algorithm->run();
    result["scores"] = scores(algorithm->scores());
  } else if (operation == "harmonic") {
    NetworKit::HarmonicCloseness algorithm(graph, p.at("normalized").as_bool());
    algorithm.run();
    result["scores"] = scores(algorithm.scores());
  } else if (operation == "label_propagation") {
    NetworKit::PLP algorithm(graph, 0, natural(p.at("max_iterations")));
    algorithm.run();
    json::array assignment;
    const auto partition = algorithm.getPartition();
    for (NetworKit::node v = 0; v < n; ++v) assignment.push_back(partition.subsetOf(v));
    result["assignment"] = std::move(assignment);
    result["iterations"] = algorithm.numberOfIterations();
  } else if (operation == "eccentricity") {
    json::array eccentricities, farthest;
    for (NetworKit::node v = 0; v < n; ++v) {
      const auto [other, distance] = NetworKit::Eccentricity::getValue(graph, v);
      farthest.push_back(other);
      eccentricities.push_back(distance);
    }
    NetworKit::Diameter diameter(graph, NetworKit::DiameterAlgo::EXACT);
    diameter.run();
    result["eccentricities"] = std::move(eccentricities);
    result["farthest"] = std::move(farthest);
    result["diameter"] = diameter.getDiameter().first;
  } else if (operation == "clustering") {
    NetworKit::LocalClusteringCoefficient algorithm(graph, false);
    algorithm.run();
    const auto values = algorithm.scores();
    result["scores"] = scores(values);
    result["transitivity"] = NetworKit::ClusteringCoefficient::exactGlobal(graph);
    // The upstream avgLocal helper excludes degree-zero/one vertices. The
    // contract instead averages the returned coefficients over every vertex.
    result["average_clustering"] = n ? std::accumulate(values.begin(), values.end(), 0.) / n : 0.;
  } else {
    throw std::invalid_argument("Unknown NetworKit worker operation");
  }
  return result;
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  json::object response{{"protocol", networkit_protocol_version},
                        {"source_commit", networkit_source_commit}};
  try {
    std::ifstream input(argv[1]);
    if (!input) throw std::runtime_error("Cannot read NetworKit worker request");
    const std::string text((std::istreambuf_iterator<char>(input)), {});
    response["result"] = execute(json::parse(text).as_object());
    response["ok"] = true;
  } catch (const InputLimit& error) {
    response["ok"] = false;
    response["error_code"] = "unsupported_input";
    response["error"] = error.what();
  } catch (const std::exception& error) {
    response["ok"] = false;
    response["error_code"] = "backend_failure";
    response["error"] = error.what();
  }
  std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
  output << json::serialize(response);
  return output ? 0 : 2;
}
