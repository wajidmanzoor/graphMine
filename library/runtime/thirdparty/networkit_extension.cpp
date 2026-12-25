#include <algorithm>
#include <cmath>
#include <set>
#include "internal.hpp"

namespace graphmine::runtime {
namespace {
std::string option(const json::object& a,const char* key,const char* initial) { return a.contains(key)?string(a.at(key),key):initial; }
json::object output(json::object data,json::object ports,const json::object& args) {
  return {{"parameters",args},{"result",data},{"ports",ports},{"complete",true},{"quality","numerical"},
    {"diagnostics",{{"arithmetic","float64"},{"execution","isolated native NetworKit worker"},{"upstream_threads",1}}}};
}
}
json::object networkit_extension(const std::string& problem,const Graph& graph,const json::object& args,Work& work) {
  const auto n=graph.vertex_count();
  const auto weight=option(args,"weight_mode","unweighted");
  require(weight=="unweighted" || weight=="edge_weight","Invalid weight_mode");
  const bool weighted=weight=="edge_weight";
  if(problem=="edge-betweenness-centrality") {
    fields(args,{"normalized","weight_mode"});
    const auto input=weighted_graph(graph,weighted,true,"min","outgoing",work);
    for(const auto& row:input.rows) for(const auto& arc:row) { work.tick(); require(arc.weight>0,"Brandes requires positive lengths"); }
    const auto response=networkit_call(input,weighted,"edge_brandes",{},work);
    const bool normalized=boolean(args,"normalized",true);
    const double scale=normalized?(n>1?1./static_cast<double>(n)/static_cast<double>(n-1):0.):graph.directed()?1.:.5;
    json::array rows; std::set<std::pair<VertexIndex,VertexIndex>> seen;
    for(const auto& raw:response.at("edges").as_array()) {
      const auto& e=raw.as_array();auto u=uint(e.at(0),"source"),v=uint(e.at(1),"target");const auto value=number(e.at(2),"score")*scale;
      require(u<n && v<n && u!=v && value>=0,"Invalid upstream edge score");
      if(!graph.directed() && v<u) std::swap(u,v);
      require(seen.insert({u,v}).second,"Repeated upstream edge score");
      rows.push_back(json::object{{"source",id_json(graph.external_id(u))},{"target",id_json(graph.external_id(v))},{"score",value}});
    }
    work.output(rows.size());auto port=result_port("edge_scores",rows);port["score_field"]="score";
    return output({{"scores",rows}},{{"scores",port}},args);
  }
  if (problem == "degree-assortativity-distribution") {
    fields(args, {"mode"});
    const auto mode = option(args, "mode", "histogram");
    require(mode == "histogram" || mode == "mixing_matrix" || mode == "assortativity",
            "NetworKit supports histogram, mixing_matrix and assortativity");
    require(!graph.directed(), "NetworKit degree measures support undirected input only");
    const auto input = weighted_graph(graph, false, true, "min", "outgoing", work);
    if (mode == "assortativity") {
      const auto response = networkit_call(input, false, "assortativity", {}, work);
      const auto value = response.at("value");
      if (!value.is_null()) require(std::abs(number(value, "assortativity")) <= 1. + 1e-12, "Invalid correlation");
      work.output(1);
      return output({{"value", value}}, {{"value", result_port("scalar", value)}}, args);
    }
    const bool histogram = mode == "histogram";
    const auto response = networkit_call(input, false, histogram ? "degree_histogram" : "degree_mixing", {}, work);
    const auto& rows = response.at("rows").as_array();
    std::uint64_t counts = 0, incidences = 0, degree_sum = 0;
    for (const auto& row : input.rows) incidences += row.size();
    std::size_t index = 0;
    for (const auto& entry : rows) {
      work.tick();
      const auto& row = entry.as_object();
      const auto count = uint(row.at("count"), "count");
      counts += count;
      if (histogram) {
        require(uint(row.at("degree"), "degree") == index, "Incomplete degree histogram");
        degree_sum += count * index++;
      }
    }
    require(histogram ? (counts == n && degree_sum == incidences) : counts == incidences,
            "Inconsistent degree totals");
    work.output(rows.size());
    auto result = output({{"rows", rows}}, {{"rows", result_port("table", rows)}}, args);
    result["quality"] = "exact";
    result.at("diagnostics").as_object()["solver"] = histogram
        ? "DegreeCentrality and Partition::subsetSizeMap" : "DegreeCentrality and ParallelPartitionCoarsening";
    return result;
  }
  if (problem == "group-centrality") {
    fields(args, {"mode", "vertices", "k", "normalized", "weight_mode"});
    const auto mode = option(args, "mode", "closeness");
    const bool greedy = mode == "greedy_betweenness";
    const bool betweenness = greedy || mode == "betweenness";
    const bool degree = mode == "degree";
    require(mode == "closeness" || degree || betweenness, "Invalid group centrality mode");
    require(!graph.directed(), "NetworKit group centrality supports undirected input");
    require(!weighted || mode == "closeness", "NetworKit group degree and betweenness require unweighted input");
    std::set<VertexIndex> chosen;
    if (args.contains("vertices"))
      for (const auto& value : args.at("vertices").as_array()) chosen.insert(graph.dense_index(external_id(value)));
    const auto k = greedy ? (args.contains("k") ? uint(args.at("k"), "k") : 1U) : chosen.size();
    require(!greedy || chosen.empty(), "Greedy selection does not accept supplied vertices");
    require(k > 0 && k < n, "A nonempty proper group is required");
    require(!betweenness || (n <= 128 && k <= n - 2), "Group betweenness requires at most 128 vertices and two outside vertices");
    require(!greedy || k <= 16, "Greedy group selection supports k up to 16");
    json::array dense;
    for (const auto v : chosen) dense.push_back(v);
    const auto input = weighted_graph(graph, weighted, true, "min", "outgoing", work);
    for (const auto& row : input.rows) for (const auto& arc : row) {
      work.tick();
      require(arc.weight > 0, "Group closeness requires positive lengths");
    }
    const auto operation = betweenness ? "group_betweenness" : degree ? "group_degree" : "group_closeness";
    const auto response = networkit_call(input, weighted, operation, {{"vertices", dense}, {"k", k}, {"seed", 0}}, work);
    if (greedy) {
      for (const auto& item : response.at("vertices").as_array()) {
        const auto v = uint(item, "group member");
        require(v < n && chosen.insert(v).second, "Invalid selected group");
      }
      require(chosen.size() == k, "Incomplete group selection");
    }
    json::array vertices;
    for (const auto v : chosen) vertices.push_back(id_json(graph.external_id(v)));
    double value = number(response.at("value"), "group score");
    const auto outside = static_cast<double>(n - k);
    if (betweenness) {
      const auto pairs = outside * (outside - 1) / 2;
      require(value >= -1e-8 && value <= pairs + 1e-8, "Invalid group betweenness score");
      value = std::clamp(value, 0., pairs);
      if (boolean(args, "normalized", true)) value /= pairs;
    } else if (degree) {
      require(value >= 0 && value <= outside && std::trunc(value) == value, "Invalid group degree count");
      value /= outside;
    } else require(value >= 0, "Negative group closeness");
    work.output(vertices.size() + 1);
    auto result = output({{"value", value}, {"vertices", vertices}},
                         {{"value", result_port("scalar", value)}, {"vertices", result_port("vertex_set", vertices)}}, args);
    auto& diagnostics = result.at("diagnostics").as_object();
    diagnostics["solver"] = betweenness ? "ApproxGroupBetweenness" : degree ? "GroupDegree" : "GroupCloseness";
    if (betweenness) diagnostics["evaluation"] = "All-source scoreOfGroup with pendant-leaf endpoint exclusion";
    if (greedy) {
      result["quality"] = "approximate";
      diagnostics["selection"] = "Greedy coverage of sampled shortest-path interiors";
      diagnostics["epsilon"] = .1;
      diagnostics["seed"] = 0;
    }
    return result;
  }
  fields(args, {"mode", "partition", "vertices", "resolution", "weight_mode"});
  require(problem == "community-quality-metrics", "Unknown NetworKit profile");
  require(!graph.directed(), "Partition quality requires undirected input");
  const auto mode = option(args, "mode", "partition");
  require(mode == "partition" || mode == "cut" || mode == "edge_cut" ||
          mode == "ratio_cut" || mode == "modularity", "Unknown partition metric");
  require(!args.contains("resolution") || number(args.at("resolution"), "resolution") == 1.,
          "NetworKit partition metrics require resolution=1");
  require(mode != "partition" || !weighted, "Partition mode reports unweighted quality");
  const auto input = weighted_graph(graph, weighted, true, weighted ? "sum" : "min", "outgoing", work);
  if (mode == "cut") {
    require(!args.contains("partition") || args.at("partition").as_array().empty(), "Cut requires a vertex subset only");
    std::set<VertexIndex> selected;
    if (args.contains("vertices"))
      for (const auto& value : args.at("vertices").as_array()) selected.insert(graph.dense_index(external_id(value)));
    require(!selected.empty() && selected.size() < n, "Cut needs a nonempty proper vertex subset");
    json::array members;
    for (auto v : selected) members.push_back(v);
    const auto reply = networkit_call(input, weighted, "set_cut", {{"vertices", members}}, work);
    const auto boundary = number(reply.at("cut_size"), "cut size");
    long double volume[2]{}, crossing = 0;
    for (VertexIndex u = 0; u < n; ++u) {
      const bool inside = selected.count(u);
      for (const auto& arc : input.rows[u]) {
        work.tick();
        volume[inside] += arc.weight;
        if (inside && !selected.count(arc.target)) crossing += arc.weight;
      }
    }
    const auto divisor = std::min(volume[0], volume[1]);
    if (std::abs(boundary - crossing) > 1e-10L * (1 + crossing))
      throw Failure("correctness_mismatch", "Inconsistent NetworKit edge cut");
    json::value conductance = nullptr;
    if (divisor > 0) {
      const auto value = number(reply.at("conductance"), "conductance");
      if (value < 0 || value > 1 + 1e-10 || std::abs(value - crossing / divisor) > 1e-10L)
        throw Failure("correctness_mismatch", "Inconsistent NetworKit conductance");
      conductance = std::min(1., value);
    }
    json::array rows{json::object{{"metric", "cut_size"}, {"value", boundary}},
                     json::object{{"metric", "conductance"}, {"value", conductance}}};
    work.output(rows.size());
    auto result = output({{"metrics", rows}}, {{"metrics", result_port("table", rows)}}, args);
    result.at("diagnostics").as_object()["solver"] = "NetworKit::EdgeCut and NetworKit::SetConductance";
    return result;
  }
  require(!args.contains("vertices") || args.at("vertices").as_array().empty(), "Supply a partition only");
  std::vector<std::size_t> assignment(n,n);std::vector<std::size_t> sizes;
  if(args.contains("partition")) for(const auto& group:args.at("partition").as_array()) {
    std::set<VertexIndex> unique;for(const auto& value:group.as_array()) unique.insert(graph.dense_index(external_id(value)));
    if(unique.empty()) continue;
    for(const auto v:unique) {require(assignment[v]==n,"Partition groups overlap");assignment[v]=sizes.size();}
    sizes.push_back(unique.size());
  }
  require(std::find(assignment.begin(),assignment.end(),n)==assignment.end(),"Partition must cover every vertex");
  json::array labels;for(const auto v:assignment) labels.push_back(v);
  if (mode != "partition") {
    require(n && !sizes.empty(), "A nonempty partition is required");
    if (mode == "ratio_cut") {
      require(sizes.size() <= 256, "NetworKit ratio cut supports up to 256 groups");
      std::size_t operations = n;
      for (const auto& row : input.rows) operations += row.size();
      work.tick_product({sizes.size(), operations});
    }
    const auto reply = networkit_call(input, weighted, "partition_metric",
                                      {{"assignment", labels}, {"mode", mode}}, work);
    const auto value = number(reply.at("value"), "partition metric");
    require(mode == "modularity" ? std::abs(value) <= 1 + 1e-10 : value >= 0, "Invalid partition score");
    json::array rows{json::object{{"metric", mode}, {"value", value}}};
    work.output(1);
    auto result = output({{"metrics", rows}}, {{"metrics", result_port("table", rows)}}, args);
    result.at("diagnostics").as_object()["solver"] = mode == "modularity" ? "NetworKit::Modularity"
        : mode == "edge_cut" ? "NetworKit::EdgeCut" : "NetworKit::EdgeCut per group divided by cardinality";
    return result;
  }
  const auto response=networkit_call(input,false,"partition_quality",{{"assignment",labels}},work);
  double internal=0,edges=0;for(VertexIndex u=0;u<n;++u)for(const auto& arc:input.rows[u])if(u<arc.target){work.tick();++edges;if(assignment[u]==assignment[arc.target])++internal;}
  const double pairs=static_cast<double>(n)*static_cast<double>(n?n-1:0)/2.;double within=0;for(const auto size:sizes)within+=static_cast<double>(size)*static_cast<double>(size?size-1:0)/2.;
  const double performance=pairs?(internal+pairs-within-(edges-internal))/pairs:1.;
  json::array rows{json::object{{"metric","modularity"},{"value",response.at("modularity")}},json::object{{"metric","unweighted_coverage"},{"value",response.at("coverage")}},json::object{{"metric","unweighted_performance"},{"value",performance}}};
  work.output(rows.size());auto result=output({{"metrics",rows}},{{"metrics",result_port("table",rows)}},args);
  result.at("diagnostics").as_object()["performance"]="Algebraic pair-count reduction from returned partition and normalized input; modularity and coverage use unchanged upstream APIs";
  return result;
}
}
