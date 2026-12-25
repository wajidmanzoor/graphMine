#include <cmath>
#include <map>
#include <set>
#include "family_util.hpp"

namespace graphmine::runtime {
namespace {
using namespace family_util;
void supported(bool ok, const char* why) { if (!ok) throw Failure("unsupported_input", why); }
std::string option(const json::object& args, const char* key, const char* initial) {
  return args.contains(key) ? string(args.at(key), key) : initial;
}
json::object output(const json::object& args, json::object data, json::object ports, const char* solver) {
  return {{"parameters",args},{"result",std::move(data)},{"ports",std::move(ports)},
          {"complete",true},{"quality","exact"},{"diagnostics",{{"solver",solver}}}};
}
json::object generate(const json::object& args, Work& work) {
  fields(args, {"model", "n", "probability", "attachment_edges", "directed", "seed", "tau1", "tau2",
                "mixing", "average_degree", "min_community", "max_iterations", "rmat_edge_factor",
                "rmat_probabilities", "rmat_scramble", "rmat_edge_policy", "gnm_edges"}, {"n"});
  const auto model = option(args, "model", "erdos_renyi");
  const bool uniform = model == "erdos_renyi_gnm";
  supported(uniform || model == "rmat", "GAPBS supports model=rmat or erdos_renyi_gnm");
  require(uniform == (args.contains("gnm_edges") && !args.at("gnm_edges").is_null()),
          "Supply gnm_edges exactly for model=erdos_renyi_gnm");
  const auto n = natural(args, "n", 0, 1);
  const auto seed = natural(args, "seed", 0);
  const bool directed = boolean(args, "directed", false);
  const auto policy = choice(args, "rmat_edge_policy", "simple", {"simple", "preserve"});
  const auto m = uniform ? uint(args.at("gnm_edges"), "gnm_edges") : 0;
  auto factor = natural(args, "rmat_edge_factor", 16, 1);
  supported(n <= 65536 && !(n & (n - 1)), "GAPBS requires a power-of-two n up to 65536");
  supported(seed == 27491095, "Select the fixed GAPBS seed 27491095 explicitly");
  supported(boolean(args, "rmat_scramble", true), "GAPBS requires default rmat_scramble");
  if (uniform) {
    supported(n >= 2 && n <= 4096 && m <= 8192 && m <= n * (n - 1) / (directed ? 1 : 2),
              "GAPBS G(n,m) requires 2..4096 vertices and up to 8192 feasible nonloop pairs");
    supported(factor == 16 && policy == "simple", "G(n,m) requires default R-MAT controls");
    // Request a bounded number of original uniform draws in whole multiples of n.
    // Every eligible nonloop pair has the same multiplicity (one or two orientations).
    factor = (24 * m + 64 + n - 1) / n;
  }
  supported(factor <= 1000000 / n, "GAPBS supports up to 1000000 draws");
  const json::array fixed{.57, .19, .19, .05};
  supported(!args.contains("rmat_probabilities") || args.at("rmat_probabilities") == fixed,
            "GAPBS requires the default R-MAT quadrants");
  for (const auto& field : std::initializer_list<std::pair<const char*, double>>{
           {"probability", .1}, {"attachment_edges", 1}, {"tau1", 3}, {"tau2", 1.5},
           {"mixing", .1}, {"average_degree", 5}, {"min_community", 20}, {"max_iterations", 500}})
    supported(!args.contains(field.first) || number(args.at(field.first), field.first) == field.second,
              "GAPBS requires default controls for unrelated generators");
  work.output(n + (uniform ? m : n * factor));
  work.tick(n + n * factor);
  WeightedGraph unused;
  const auto response = gapbs_call(unused, "generate",
      {{"n", n}, {"rmat_edge_factor", factor}, {"uniform", uniform}}, work);
  if (uniform && (!response.contains("uniform") || response.at("uniform") != true))
    throw Failure("backend_failure", "The installed GAPBS worker lacks uniform generation");
  const auto& raw = response.at("edges").as_array();
  require(raw.size() == n * factor, "Original GAPBS generator returned the wrong draw count");
  json::array vertices, edges;
  std::set<std::pair<std::uint64_t, std::uint64_t>> seen;
  for (std::uint64_t v = 0; v < n; ++v) vertices.push_back(json::object{{"id", v}});
  std::size_t inspected = 0;
  for (const auto& value : raw) {
    if (uniform && edges.size() == m) break;
    ++inspected;
    const auto& pair = value.as_array();
    require(pair.size() == 2, "Malformed GAPBS edge");
    auto u = uint(pair[0], "source"), v = uint(pair[1], "target");
    require(u < n && v < n, "Invalid original GAPBS generated endpoint");
    if (policy == "simple") {
      if (u == v) continue;
      if (!directed && v < u) std::swap(u, v);
      if (!seen.emplace(u, v).second) continue;
    }
    edges.push_back(json::object{{"id", edges.size()}, {"source", u}, {"target", v}});
  }
  if (uniform && edges.size() != m)
    throw Failure("resource_limit", "GAPBS draw limit reached before obtaining m distinct nonloop pairs");
  json::object generated{{"graph", {{"id", uniform ? "gapbs-gnm" : "gapbs-rmat"}, {"directed", directed},
      {"allows_self_loops", policy == "preserve"}, {"allows_parallel_edges", policy == "preserve"}}},
      {"vertices", vertices}, {"edges", edges}};
  auto result = output(args, {{"graph", generated}}, {{"graph", result_port("graph", generated)}},
      uniform ? "GAPBS::Generator::GenerateEL(true)" : "GAPBS::Generator::GenerateEL(false)");
  auto& diagnostics = result.at("diagnostics").as_object();
  diagnostics["upstream_seed"] = seed;
  diagnostics["drawn_edges"] = n * factor;
  diagnostics["emitted_edges"] = edges.size();
  if (uniform) {
    result["quality"] = "stochastic";
    diagnostics["inspected_draws"] = inspected;
    diagnostics["normalization"] = "first m distinct nonloop pairs in original uniform draw order";
  } else {
    diagnostics["quadrants"] = "original uint32 thresholds for [.57,.19,.19,.05]";
  }
  return result;
}
json::object bfs(const Graph& graph, const json::object& args, Work& work) {
  fields(args,{"sources","source_mode","depth_limit","return_predecessors"},{"sources"});
  auto sources=vertices(graph,args.at("sources"),"sources"); require(!sources.empty(),"sources must be nonempty");
  const auto mode=choice(args,"source_mode","independent",{"independent","nearest_source"});
  const auto depth=limit(args,"depth_limit",0); const bool predecessors=boolean(args,"return_predecessors",true);
  auto input=weighted_graph(graph,false,true,"min","outgoing",work);
  const auto n=graph.vertex_count(); work.output(n*(mode=="independent"?sources.size():1));
  work.tick(n*sources.size());
  std::vector<std::vector<std::int64_t>> distances,parents;
  for (const auto source:sources) {
    const auto raw=gapbs_call(input,"bfs",{{"source",source}},work).at("values").as_array();
    require(raw.size()==n,"Invalid GAPBS parent dimensions");
    std::vector<std::int64_t> parent,dist(n,-1);
    for (const auto& value:raw) parent.push_back(value.to_number<std::int64_t>());
    require(parent[source]==source,"GAPBS root parent differs"); dist[source]=0;
    // Convert the returned parent forest to depths; no graph search is performed.
    for (VertexIndex v=0;v<n;++v) {
      if (parent[v]<0 || dist[v]>=0) continue;
      std::vector<VertexIndex> chain; auto u=v;
      while (dist[u]<0) {
        work.tick(); require(chain.size()<n && parent[u]>=0 && parent[u]<n,"Invalid GAPBS parent forest");
        chain.push_back(u); u=static_cast<VertexIndex>(parent[u]);
      }
      for (auto i=chain.rbegin();i!=chain.rend();++i) { dist[*i]=dist[u]+1; u=*i; }
    }
    if (depth) for (auto& d:dist) if (d>=0 && static_cast<std::uint64_t>(d)>*depth) d=-1;
    distances.push_back(std::move(dist)); parents.push_back(std::move(parent));
  }
  json::array rows,reached; std::set<VertexIndex> found;
  auto append=[&](VertexIndex v,std::size_t s) {
    const auto d=distances[s][v]; json::object row{{"vertex",id_json(graph.external_id(v))},
      {"distance",d<0?json::value(nullptr):json::value(d)},
      {"source",d<0&&mode=="nearest_source"?json::value(nullptr):id_json(graph.external_id(sources[s]))}};
    if(predecessors) row["predecessor"]=d<=0?json::value(nullptr):id_json(graph.external_id(parents[s][v]));
    if(d>=0)found.insert(v); rows.push_back(std::move(row));
  };
  if(mode=="independent") for(std::size_t s=0;s<sources.size();++s)for(VertexIndex v=0;v<n;++v)append(v,s);
  else for(VertexIndex v=0;v<n;++v) {
    std::size_t best=0;for(std::size_t s=1;s<sources.size();++s)
      if(distances[s][v]>=0&&(distances[best][v]<0||distances[s][v]<distances[best][v]))best=s;
    append(v,best);
  }
  for(auto v:found)reached.push_back(id_json(graph.external_id(v)));
  return output(args,{{"distances",rows}},{{"distances",result_port("table",rows)},{"vertices",result_port("vertex_set",reached)}},"GAPBS::DOBFS");
}
json::object sssp(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"source","weight_policy","cutoff","return_predecessors"},{"source"});
  supported(option(args,"weight_policy","nonnegative")=="nonnegative","GAPBS DeltaStep requires nonnegative policy");
  // Validate surviving lengths after canonical loop removal.
  auto input=weighted_graph(graph,true,false,"min","outgoing",work);const auto n=graph.vertex_count();
  const auto source=graph.dense_index(external_id(args.at("source")));
  bool zero_weight=false;
  for(const auto& row:input.rows)for(const auto& arc:row) {
    supported(std::trunc(arc.weight)==arc.weight&&arc.weight>=0&&static_cast<long double>(arc.weight)*std::max<std::size_t>(1,n)<(1LL<<29),
      "GAPBS DeltaStep requires nonnegative integer weights and n*max_weight < 2^29");
    zero_weight=zero_weight||arc.weight==0;
  }
  std::optional<Exact> cutoff;if(args.contains("cutoff")&&!args.at("cutoff").is_null()) {
    cutoff=exact_number(args.at("cutoff"),"cutoff");require(*cutoff>=0,"cutoff must be nonnegative");
  }
  const bool predecessors=boolean(args,"return_predecessors",true);
  const auto raw=gapbs_call(input,"sssp",{{"source",source}},work).at("values").as_array();
  require(raw.size()==n,"Invalid GAPBS distance dimensions");
  std::vector<std::int64_t> distances(n,-1),parents(n,-1);
  for(VertexIndex v=0;v<n;++v)if(!raw[v].is_null())distances[v]=raw[v].to_number<std::int64_t>();
  // Strictly positive tight edges give an acyclic predecessor certificate.
  if(predecessors)for(VertexIndex u=0;u<n;++u)if(distances[u]>=0)for(const auto& arc:input.rows[u])
    if(distances[arc.target]==distances[u]+static_cast<std::int64_t>(arc.weight)&&parents[arc.target]<0)parents[arc.target]=u;
  if(predecessors&&zero_weight) {
    // Original DOBFS selects an acyclic witness from the tight-edge graph.
    // Distances still come exclusively from original DeltaStep.
    WeightedGraph tight; tight.directed=true; tight.rows.resize(n);
    for(VertexIndex u=0;u<n;++u)if(distances[u]>=0)for(const auto& arc:input.rows[u])
      if(distances[arc.target]==distances[u]+static_cast<std::int64_t>(arc.weight))tight.rows[u].push_back({arc.target,1});
    const auto witness=gapbs_call(tight,"bfs",{{"source",source}},work).at("values").as_array();
    require(witness.size()==n,"Invalid GAPBS witness dimensions");
    for(VertexIndex v=0;v<n;++v)parents[v]=witness[v].to_number<std::int64_t>();
  }
  json::array rows;work.output(n);
  for(VertexIndex v=0;v<n;++v) {
    auto d=distances[v];if(cutoff&&d>=0&&Exact(d)>*cutoff)d=-1;
    json::object row{{"vertex",id_json(graph.external_id(v))}};
    if(d>=0)exact_field(row,"distance",Exact(d));else row["distance"]=nullptr;
    if(predecessors) {
      require(d<0||v==source||parents[v]>=0,"GAPBS distance lacks a predecessor certificate");
      row["predecessor"]=d<0||v==source?json::value(nullptr):id_json(graph.external_id(parents[v]));
    }
    rows.push_back(std::move(row));
  }
  auto port=result_port("vertex_scores",rows);port["score_field"]="distance";port["exact_score_field"]="distance_exact";
  return output(args,{{"distances",rows}},{{"distances",port}},"GAPBS::DeltaStep");
}
}
json::object gapbs_extension(const std::string& problem,const Graph& graph,const json::object& args,const std::string& backend,Work& work) {
  if(problem=="graph-generators")return generate(args,work);
  supported(graph.vertex_count()<INT32_MAX,"GAPBS requires fewer than INT32_MAX vertices");
  if(problem=="breadth-first-search")return bfs(graph,args,work);
  if(problem=="single-source-shortest-paths")return sssp(graph,args,work);
  if(problem=="connected-components") {
    fields(args,{"connectivity_mode"});supported(option(args,"connectivity_mode","weakly_connected")=="weakly_connected","GAPBS Afforest supports weak connectivity only");
    auto input=weighted_graph(graph,false,true,"min","undirected_projection",work);
    const auto labels=gapbs_call(input,backend=="gapbs-shiloach-vishkin"?"cc_sv":"cc",{},work).at("values").as_array();require(labels.size()==graph.vertex_count(),"Invalid GAPBS component dimensions");
    std::map<std::int64_t,std::vector<VertexIndex>> parts;
    for(VertexIndex v=0;v<labels.size();++v)parts[labels[v].to_number<std::int64_t>()].push_back(v);
    std::vector<std::vector<VertexIndex>> ordered;for(auto& entry:parts)ordered.push_back(std::move(entry.second));
    std::sort(ordered.begin(),ordered.end(),[](const auto& a,const auto& b){return a.size()!=b.size()?a.size()>b.size():a<b;});
    json::array groups;for(const auto& part:ordered)groups.push_back(json::object{{"group",groups.size()},{"vertices",ids(graph,part)},{"size",part.size()}});
    work.output(graph.vertex_count());return output(args,{{"groups",groups},{"count",groups.size()}},{{"groups",result_port("vertex_groups",groups)}},backend=="gapbs-shiloach-vishkin"?"GAPBS::ShiloachVishkin":"GAPBS::Afforest");
  }
  if(problem=="triangle-counting") {
    fields(args,{"mode","result_limit"});require(!graph.directed(),"Triangle counting requires undirected input");
    supported(option(args,"mode","count")=="count","GAPBS triangle counting supports count mode only");
    require(!args.contains("result_limit")||args.at("result_limit").is_null(),"result_limit requires enumerate mode");
    auto input=weighted_graph(graph,false,true,"min","undirected_projection",work);
    const auto count=gapbs_call(input,"tc",{},work).at("count");work.output(1);
    return output(args,{{"count",count},{"groups",json::array{}},{"vertex_triangle_counts",json::array{}}},
      {{"count",result_port("scalar",count)},{"groups",result_port("vertex_groups",json::array{},false)}},"GAPBS::OrderedCount");
  }
  if(problem=="pagerank") {
    fields(args,{"alpha","tolerance","max_iterations","weight_mode","ranking_model"});
    supported(option(args,"ranking_model","pagerank")=="pagerank"&&option(args,"weight_mode","unweighted")=="unweighted","GAPBS supports unweighted PageRank only");
    const auto alpha=args.contains("alpha")?number(args.at("alpha"),"alpha"):0.85;
    const auto tolerance=args.contains("tolerance")?number(args.at("tolerance"),"tolerance"):1e-9;
    const auto iterations=natural(args,"max_iterations",1000,1);
    supported(alpha==0.85&&tolerance>=1e-6&&iterations<=INT32_MAX,"GAPBS PageRank requires alpha=0.85, tolerance>=1e-6, and int32 iterations");
    auto input=weighted_graph(graph,false,true,"sum","outgoing",work);
    for(const auto& row:input.rows) {
      supported(!row.empty(),"GAPBS PageRank has no dangling redistribution; dangling vertices are unsupported");
      for(const auto& arc:row)supported(arc.weight==1,"GAPBS PageRank requires simple topology; parallel arcs are unsupported");
    }
    const auto raw=gapbs_call(input,"pr",{{"max_iterations",iterations},{"tolerance",tolerance/10}},work).at("values").as_array();
    const auto n=graph.vertex_count();require(raw.size()==n,"Invalid GAPBS score dimensions");
    std::vector<double> scores;double total=0;
    for(const auto& x:raw){const auto v=number(x,"score");require(v>=0,"Invalid GAPBS PageRank score");scores.push_back(v);total+=v;}
    if(n)require(total>0&&std::isfinite(total),"Invalid GAPBS PageRank mass");
    for(auto& x:scores)x/=total;
    std::vector<long double> next(n,n?(1-alpha)/n:0);
    for(VertexIndex u=0;u<n;++u)for(const auto& arc:input.rows[u])next[arc.target]+=alpha*scores[u]/input.rows[u].size();
    long double residual=0;json::array rows;
    for(VertexIndex v=0;v<n;++v){residual+=std::abs(next[v]-scores[v]);rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"score",scores[v]}});}
    if(residual>tolerance)throw Failure("convergence_failure","GAPBS PageRank fixed-point residual exceeds requested tolerance");
    work.output(n);auto port=result_port("vertex_scores",rows);port["score_field"]="score";
    auto out=output(args,{{"vertices",rows}},{{"scores",port}},"GAPBS::PageRankPullGS");out["quality"]="numerical";
    auto& diagnostics=out.at("diagnostics").as_object();diagnostics["fixed_point_residual_l1"]=static_cast<double>(residual);
    diagnostics["l1_error_bound"]=static_cast<double>(residual/(1-alpha));diagnostics["arithmetic"]="upstream_float32";return out;
  }
  throw Failure("unsupported_input","No GAPBS profile for this problem");
}
}
