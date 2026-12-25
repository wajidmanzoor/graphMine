#include "family_util.hpp"
namespace graphmine::runtime {
namespace {
json::object certified_spanner(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"stretch", "seed", "weight_mode"});
  const auto k = natural(args, "stretch", 3, 1);
  const auto seed = natural(args, "seed", 0);
  const auto n = graph.vertex_count();
  if (graph.directed() || n < 2 || n > 512 || graph.edge_count() > 8192 || k > 512 ||
      seed != 0 || choice(args, "weight_mode", "unweighted", {"unweighted", "edge_weight"}) != "unweighted")
    throw Failure("unsupported_input", "MPXV15 requires 2..512 undirected vertices, up to 8192 records, "
                                      "unweighted, stretch 1..512 and seed 0");
  const auto adj = adjacency(graph, work);
  json::array pairs;
  for (VertexIndex u = 0; u < n; ++u)
    for (const auto v : adj[u])
      if (u < v) pairs.push_back(json::array{u, v});

  const auto reply = gbbs_call(n, pairs, false, false, "graph-spanners", {{"stretch", k}}, work);
  std::vector<Vertices> kept(n);
  std::set<std::pair<VertexIndex, VertexIndex>> chosen;
  for (const auto& edge : reply.at("edges").as_array()) {
    work.tick();
    const auto& row = edge.as_array();
    if (row.size() != 2) throw Failure("backend_failure", "Malformed GBBS spanner edge");
    auto u = uint(row[0], "source"), v = uint(row[1], "target");
    if (u > v) std::swap(u, v);
    if (v >= n || u == v || !std::binary_search(adj[u].begin(), adj[u].end(), v) ||
        !chosen.emplace(u, v).second)
      throw Failure("correctness_mismatch", "GBBS spanner is not a simple input subgraph");
    kept[u].push_back(v);
    kept[v].push_back(u);
  }

  // A path is a sequence of original edges. Replacing each edge by a path
  // of at most k hops bounds the stretch of every finite shortest path.
  std::int64_t maximum = 0;
  for (VertexIndex u = 0; u < n; ++u) {
    if (adj[u].empty() || adj[u].back() <= u) continue;
    const auto witness = cpu_bfs(kept, u, k, work);
    for (const auto v : adj[u]) {
      if (v <= u) continue;
      const auto hops = witness.distances[v];
      if (hops < 1 || static_cast<std::uint64_t>(hops) > k)
        throw Failure("unsupported_input", "GBBS MPXV15 missed the requested stretch");
      maximum = std::max(maximum, hops);
    }
  }
  work.output(n + chosen.size());
  json::array vertices, edges;
  for (VertexIndex u = 0; u < n; ++u)
    vertices.push_back(json::object{{"id", id_json(graph.external_id(u))}});
  // Retain the first original edge identifier per undirected pair. All
  // lengths in the certified graph are one, including weighted inputs.
  for (const auto& edge : graph.canonical().edges) {
    auto u = graph.dense_index(edge.source), v = graph.dense_index(edge.target);
    if (u > v) std::swap(u, v);
    if (chosen.erase({u, v}))
      edges.push_back(json::object{{"id", id_json(edge.id)}, {"source", id_json(edge.source)},
                                   {"target", id_json(edge.target)}, {"weight", 1}});
  }
  json::object subgraph{
      {"graph", {{"id", "gbbs-spanner"}, {"directed", false},
                 {"allows_parallel_edges", false}, {"allows_self_loops", false}}},
      {"vertices", vertices}, {"edges", edges}};
  auto result = output({{"stretch", k}, {"seed", seed}, {"weight_mode", "unweighted"}},
                       {{"graph", subgraph}}, {{"graph", result_port("graph", subgraph)}},
                       true, "approximate");
  result["diagnostics"] = json::object{
      {"solver", "gbbs::spanner::Spanner"}, {"method", "MPXV15"}, {"beta", reply.at("beta")},
      {"upstream_seed", seed}, {"checked_input_edges", pairs.size()},
      {"maximum_replacement_hops", maximum}, {"stretch_verified", true}};
  return result;
}
}  // namespace
json::object gbbs_extension(const std::string& problem,const Graph& graph,const json::object& args,Work& work) {
  using namespace family_util;
  if (problem == "graph-spanners") return certified_spanner(graph, args, work);
  require(!graph.directed(),"GBBS profiles require undirected topology");
  const auto n=graph.vertex_count();require(n>=1 && n<=4096,"GBBS profiles require 1..4096 vertices");
  const auto adj=adjacency(graph,work);json::array edges;
  for(VertexIndex u=0;u<n;++u)for(auto v:adj[u])if(u<v){work.tick();edges.push_back(json::array{u,v});}
  require(edges.size()<=131072,"GBBS supports at most 131072 normalized edges");
  json::object options,resolved=args;
  std::optional<std::uint64_t> requested;
  bool enumerate=false;std::size_t limit=65536;
  if(problem=="k-core") {
    fields(args,{"requested_k","mode"});require(choice(args,"mode","core",{"core","onion","corona"})=="core","GBBS supports core mode only");
    if(args.contains("requested_k") && !args.at("requested_k").is_null())requested=uint(args.at("requested_k"),"requested_k");
    resolved={{"mode","core"},{"requested_k",requested?json::value(*requested):json::value(nullptr)}};
  } else if(problem=="maximal-independent-set") {
    fields(args,{"random_seed"});require(!args.contains("random_seed") || args.at("random_seed").is_null(),"GBBS RandomGreedy exposes no seed control; random_seed must be null");
    resolved={{"random_seed",nullptr}};
  } else if(problem=="triangle-counting") {
    fields(args,{"mode","result_limit"});enumerate=choice(args,"mode","count",{"count","enumerate"})=="enumerate";
    if(args.contains("result_limit") && !args.at("result_limit").is_null()) {
      limit=uint(args.at("result_limit"),"result_limit");require(enumerate && limit>0 && limit<=65536,"GBBS result_limit requires enumerate mode and 1..65536");
    }
    options={{"enumerate",enumerate},{"limit",limit}};
    resolved={{"mode",enumerate?"enumerate":"count"},{"result_limit",args.contains("result_limit")?args.at("result_limit"):json::value(nullptr)}};
  } else if(problem=="structural-clustering-scan") {
    fields(args,{"mu","epsilon"});const auto mu=natural(args,"mu",2,1);const auto epsilon=args.contains("epsilon")?number(args.at("epsilon"),"epsilon"):.7;
    require(mu<=4096 && epsilon>0 && epsilon<=1,"SCAN requires mu in [1,4096] and epsilon in (0,1]");options=resolved={{"mu",mu},{"epsilon",epsilon}};
  } else if(problem=="low-diameter-decomposition") {
    fields(args,{"beta"});const auto beta=args.contains("beta")?number(args.at("beta"),"beta"):.2;
    require(beta>=.01 && beta<=1,"GBBS beta must be in [.01,1]");options=resolved={{"beta",beta}};
  } else fields(args,{});
  const auto reply=gbbs_call(n,edges,false,false,problem,options,work);
  auto id=[&](const json::value& value){const auto v=uint(value,"GBBS vertex");if(v>=n)throw Failure("backend_failure","GBBS returned invalid vertex");return id_json(graph.external_id(v));};
  if(problem=="k-core") {
    const auto& core=reply.at("core").as_array();require(core.size()==n,"GBBS omitted core numbers");json::array rows,selected;std::uint64_t maximum=0;
    for(VertexIndex v=0;v<n;++v){const auto k=uint(core[v],"core");require(k<=adj[v].size(),"GBBS core exceeds degree");maximum=std::max(maximum,k);rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"core_number",k}});if(requested && k>=*requested)selected.push_back(id_json(graph.external_id(v)));}
    work.output(n);auto scores=result_port("vertex_scores",rows);scores["score_field"]="core_number";
    json::object ports{{"scores",scores}},result{{"vertices",rows},{"degeneracy",maximum}};
    if(requested){ports["vertices"]=result_port("vertex_set",selected);result["selected_vertices"]=selected;}
    return output(resolved,result,ports,true,"exact");
  }
  if(problem=="triangle-counting") {
    const auto count=uint(reply.at("count"),"triangle count");json::array groups;
    for(const auto& item:reply.at("triangles").as_array()){json::array members;for(const auto& v:item.as_array())members.push_back(id(v));groups.push_back(json::object{{"vertices",members}});}
    if(enumerate && (!args.contains("result_limit") || args.at("result_limit").is_null()) && count>limit)
      throw Failure("resource_limit","Uncapped GBBS triangle materialization exceeds 65536 instances");
    const bool complete=enumerate && groups.size()==count;work.output(groups.size());
    return output(resolved,{{"count",count},{"groups",groups}},{{"count",result_port("scalar",count)},{"groups",result_port("vertex_groups",groups,complete)}},!enumerate || complete,"exact");
  }
  if(problem=="maximal-independent-set") {
    std::set<std::size_t> selected;json::array vertices;
    for(const auto& x:reply.at("vertices").as_array()){const auto v=uint(x,"MIS vertex");require(v<n && selected.insert(v).second,"Invalid GBBS independent set");vertices.push_back(id(x));}
    for(std::size_t v=0;v<n;++v){bool covered=selected.count(v);for(auto u:adj[v]){work.tick();require(!(selected.count(v) && selected.count(u)),"GBBS independence failed");covered|=selected.count(u)>0;}require(covered,"GBBS maximality failed");}
    work.output(vertices.size());return output(resolved,{{"vertices",vertices},{"size",vertices.size()},{"maximal",true}},{{"vertices",result_port("vertex_set",vertices)}},true,"exact");
  }
  if(problem=="maximal-matching") {
    std::set<std::size_t> matched;json::array matching;
    for(const auto& item:reply.at("edges").as_array()) {const auto& e=item.as_array();const auto u=uint(e[0],"matching source"),v=uint(e[1],"matching target");
      require(u<n && v<n && u!=v && std::binary_search(adj[u].begin(),adj[u].end(),v) && matched.insert(u).second && matched.insert(v).second,"Invalid GBBS matching");
      matching.push_back(json::object{{"source",id(e[0])},{"target",id(e[1])}});
    }
    for(const auto& item:edges){const auto& e=item.as_array();require(matched.count(uint(e[0],"source")) || matched.count(uint(e[1],"target")),"GBBS matching is not maximal");}
    work.output(matching.size());return output(resolved,{{"edges",matching},{"size",matching.size()}},{{"edges",result_port("edge_set",matching)},{"size",result_port("scalar",matching.size())}},true,"exact");
  }
  if(problem=="degeneracy-ordering") {
    const auto& values=reply.at("ordering").as_array();require(values.size()==n,"Incomplete GBBS ordering");std::set<std::size_t> seen;std::vector<std::size_t> position(n);json::array ordering;
    for(std::size_t i=0;i<n;++i){const auto v=uint(values[i],"ordered vertex");require(v<n && seen.insert(v).second,"Invalid GBBS permutation");position[v]=i;ordering.push_back(json::object{{"position",i},{"vertex",id(values[i])}});}
    std::size_t maximum=0;for(std::size_t v=0;v<n;++v){std::size_t later=0;for(auto u:adj[v]){work.tick();later+=position[u]>position[v];}maximum=std::max(maximum,later);}
    work.output(n);return output(resolved,{{"ordering",ordering},{"degeneracy",maximum}},{{"ordering",result_port("table",ordering)},{"degeneracy",result_port("scalar",maximum)}},true,"exact");
  }
  std::map<std::uint64_t,json::array> clusters;json::array membership,unassigned;
  if(problem=="structural-clustering-scan") {
    const auto& raw=reply.at("memberships").as_array();require(raw.size()==n,"Incomplete GBBS SCAN membership");
    for(std::size_t v=0;v<n;++v){json::array roots;for(const auto& c:raw[v].as_array()){roots.push_back(id(c));clusters[uint(c,"cluster")].push_back(id_json(graph.external_id(v)));}if(roots.empty())unassigned.push_back(id_json(graph.external_id(v)));membership.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"clusters",roots}});}
  } else {
    const auto& raw=reply.at("membership").as_array();require(raw.size()==n,"Incomplete GBBS LDD membership");
    for(std::size_t v=0;v<n;++v){const auto c=uint(raw[v],"cluster");require(c<n,"Invalid GBBS LDD cluster");clusters[c].push_back(id_json(graph.external_id(v)));membership.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"cluster",id(raw[v])}});}
  }
  json::array groups;for(const auto& [c,members]:clusters)groups.push_back(json::object{{"cluster",id_json(graph.external_id(c))},{"vertices",members}});
  work.output(membership.size()+groups.size()+unassigned.size());
  json::object ports{{"groups",result_port("vertex_groups",groups)},{"membership",result_port("table",membership)}};
  json::object result{{"groups",groups},{"membership",membership}};
  if(problem=="structural-clustering-scan"){ports["unassigned"]=result_port("vertex_set",unassigned);result["unassigned"]=unassigned;}
  else result["guarantee_met"]=false;
  return output(resolved,result,ports,true,problem=="structural-clustering-scan"?"numerical":"approximate");
}
}
