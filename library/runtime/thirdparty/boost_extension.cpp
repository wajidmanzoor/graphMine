#include <boost/graph/adjacency_list.hpp>
#include <boost/graph/astar_search.hpp>
#include <boost/graph/bellman_ford_shortest_paths.hpp>
#include <boost/graph/boyer_myrvold_planar_test.hpp>
#include <boost/graph/connected_components.hpp>
#include <boost/graph/dominator_tree.hpp>
#include <boost/graph/boykov_kolmogorov_max_flow.hpp>
#include <boost/graph/edmonds_karp_max_flow.hpp>
#include <boost/graph/floyd_warshall_shortest.hpp>
#include <boost/graph/hawick_circuits.hpp>
#include <boost/graph/johnson_all_pairs_shortest.hpp>
#include <boost/graph/max_cardinality_matching.hpp>
#include <boost/graph/cuthill_mckee_ordering.hpp>
#include <boost/graph/kamada_kawai_spring_layout.hpp>
#include <boost/graph/circle_layout.hpp>
#include <boost/graph/topology.hpp>
#include <boost/graph/push_relabel_max_flow.hpp>
#include <boost/graph/stoer_wagner_min_cut.hpp>
#include <boost/graph/strong_components.hpp>
#include <boost/graph/transitive_reduction.hpp>
#include <boost/graph/vf2_sub_graph_iso.hpp>
#include <algorithm>
#include <cmath>
#include <map>
#include <numeric>
#include <set>
#include "family_util.hpp"
#include "enumeration_input.hpp"
#include "pattern_match.hpp"

namespace graphmine::runtime {
namespace {
using I = std::int64_t;
constexpr I infinity = I(1) << 60;
using Directed = boost::adjacency_list<boost::vecS,boost::vecS,boost::bidirectionalS,
    boost::no_property,boost::property<boost::edge_weight_t,I>>;
using Undirected = boost::adjacency_list<boost::vecS,boost::vecS,boost::undirectedS,
    boost::no_property,boost::property<boost::edge_weight_t,I,boost::property<boost::edge_index_t,std::size_t>>>;
std::string option(const json::object& args,const char* key,const char* fallback) {
  return args.contains(key) ? string(args.at(key),key) : fallback;
}
void supported(bool value,const char* message) { if(!value) throw Failure("unsupported_input",message); }
I integral(double x) {
  supported(std::isfinite(x) && std::trunc(x)==x && std::abs(x)<double(I(1)<<50),
            "This Boost profile requires integer normalized weights with absolute sum below 2^50/(n+1)");
  return static_cast<I>(x);
}
struct Add {
  Work* work;
  I operator()(I a,I b) const { work->tick(); return a==infinity || b==infinity ? infinity : a+b; }
};
Directed paths_input(const Graph& graph,bool weighted,bool nonnegative,Work& work) {
  const auto input=weighted_graph(graph,weighted,nonnegative,"min","outgoing",work);
  Directed g(graph.vertex_count()); long double bound=0;
  for(VertexIndex u=0;u<input.rows.size();++u) for(const auto& a:input.rows[u]) {
    const auto w=integral(a.weight); bound+=std::abs(static_cast<long double>(w));
    boost::add_edge(u,a.target,w,g);
  }
  supported(bound*(graph.vertex_count()+1)<static_cast<long double>(I(1)<<50),"Boost integer path bound exceeds supported range");
  return g;
}
Directed simple_directed(const Graph& graph,Work& work,bool strict=false) {
  Directed g(graph.vertex_count()); std::set<std::pair<VertexIndex,VertexIndex>> seen;
  for(const auto& e:graph.canonical().edges) {
    work.tick(); const auto u=graph.dense_index(e.source),v=graph.dense_index(e.target);
    if(u==v) { supported(!strict,"Boost VF2 profile requires loopless simple topology"); continue; }
    auto key=std::make_pair(u,v);
    supported(!strict || !seen.count(key),"Boost VF2 profile requires simple topology without parallel arcs");
    if(seen.insert(key).second) boost::add_edge(u,v,1,g);
    if(!graph.directed() && seen.insert({v,u}).second) boost::add_edge(v,u,1,g);
  }
  return g;
}
Undirected simple_undirected(const Graph& graph,bool weighted,Work& work) {
  std::map<std::pair<VertexIndex,VertexIndex>,I> edges; long double total=0;
  for(const auto& e:graph.canonical().edges) {
    work.tick(); auto u=graph.dense_index(e.source),v=graph.dense_index(e.target);
    if(u==v) continue; if(u>v) std::swap(u,v);
    const auto w=weighted?integral(e.weight.value_or(1)):1;
    require(w>=0,"Cut capacities must be nonnegative");
    total+=w; supported(total<static_cast<long double>(I(1)<<50),"Boost cut capacity sum must be below 2^50");
    if(weighted) edges[{u,v}]+=w; else edges[{u,v}]=1;
  }
  Undirected g(graph.vertex_count()); std::size_t index=0;
  for(const auto& [ends,w]:edges) {const auto e=boost::add_edge(ends.first,ends.second,w,g).first;put(boost::edge_index,g,e,index++);}
  return g;
}
json::object result(const json::object& args,json::object data,json::object ports,const char* solver,bool complete=true) {
  return {{"parameters",args},{"result",data},{"ports",ports},{"complete",complete},{"quality","exact"},
      {"diagnostics",{{"solver",solver},{"upstream","unchanged pinned Boost.Graph"}}}};
}
json::object graph_json(const Graph& original,const Directed& g,const std::vector<std::size_t>& to_original) {
  json::array vs,es;
  for(std::size_t v=0;v<num_vertices(g);++v) vs.push_back(json::object{{"id",id_json(original.external_id(to_original.at(v)))}});
  for(auto [it,end]=edges(g);it!=end;++it) es.push_back(json::object{{"id",es.size()},
      {"source",id_json(original.external_id(to_original.at(source(*it,g))))},
      {"target",id_json(original.external_id(to_original.at(target(*it,g))))}});
  return {{"graph",{{"id","boost-derived"},{"directed",true},{"allows_self_loops",false},{"allows_parallel_edges",false}}},{"vertices",vs},{"edges",es}};
}
json::object many_paths(const Graph& graph,const json::object& args,const std::string& backend,Work& work) {
  fields(args,{"origins","destinations","weight_mode","weight_policy"});
  const auto mode=option(args,"weight_mode","edge_weight"),policy=option(args,"weight_policy","nonnegative");
  require(mode=="edge_weight" || mode=="unweighted","Unknown weight_mode");
  require(policy=="nonnegative" || policy=="allow_negative","Unknown weight_policy");
  auto g=paths_input(graph,mode=="edge_weight",policy=="nonnegative",work); const auto n=graph.vertex_count();
  work.tick_product({n,n});
  std::vector<std::vector<I>> distance(n,std::vector<I>(n,infinity));
  bool okay=true;
  if(n && backend=="boost-johnson-s-all") okay=boost::johnson_all_pairs_shortest_paths(g,distance,get(boost::vertex_index,g),get(boost::edge_weight,g),std::less<I>(),Add{&work},infinity,I(0));
  else if(n) {
    // Reject cycles before Floyd-Warshall can repeatedly amplify their weights.
    std::vector<I> probe(n,0);std::vector<std::size_t> parent(n);const auto index=get(boost::vertex_index,g);
    okay=boost::bellman_ford_shortest_paths(g,n,get(boost::edge_weight,g),boost::make_iterator_property_map(parent.begin(),index),boost::make_iterator_property_map(probe.begin(),index),Add{&work},std::less<I>(),boost::default_bellman_visitor());
    if(okay)okay=boost::floyd_warshall_all_pairs_shortest_paths(g,distance,get(boost::edge_weight,g),std::less<I>(),Add{&work},infinity,I(0));
  }
  supported(okay,"A normalized negative cycle makes all-pairs shortest paths undefined");
  const auto from=(!args.contains("origins") || args.at("origins").is_null()) ? family_util::all_vertices(graph) : family_util::vertices(graph,args.at("origins"),"origins");
  const auto to=(!args.contains("destinations") || args.at("destinations").is_null()) ? family_util::all_vertices(graph) : family_util::vertices(graph,args.at("destinations"),"destinations");
  json::array rows;
  for(auto u:from)for(auto v:to){work.tick();json::object row{{"source",id_json(graph.external_id(u))},{"target",id_json(graph.external_id(v))}};if(distance[u][v]==infinity)row["distance"]=nullptr;else exact_field(row,"distance",Exact(distance[u][v]));rows.push_back(row);}
  work.output(rows.size());return result(args,{{"distances",rows}},{{"distances",result_port("table",rows)}},backend=="boost-johnson-s-all"?"boost::johnson_all_pairs_shortest_paths":"boost::floyd_warshall_all_pairs_shortest_paths");
}
struct ZeroHeuristic {template<class V>I operator()(V)const{return 0;}};
json::object astar_paths(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"source","cutoff","return_predecessors","weight_policy"},{"source"});
  supported(option(args,"weight_policy","nonnegative")=="nonnegative","A* requires nonnegative weights");
  const auto s=graph.dense_index(external_id(args.at("source")));auto g=paths_input(graph,true,true,work);const auto n=graph.vertex_count();
  std::vector<I> distance(n,infinity);std::vector<std::size_t> parent(n);std::iota(parent.begin(),parent.end(),0);
  const auto index=get(boost::vertex_index,g);
  boost::astar_search(g,s,ZeroHeuristic(),boost::distance_map(boost::make_iterator_property_map(distance.begin(),index)).predecessor_map(boost::make_iterator_property_map(parent.begin(),index)).distance_inf(infinity).distance_zero(I(0)).distance_combine(Add{&work}).visitor(boost::default_astar_visitor()));
  std::optional<Exact> cutoff;if(args.contains("cutoff")&&!args.at("cutoff").is_null()){cutoff=exact_number(args.at("cutoff"),"cutoff");require(*cutoff>=0,"cutoff must be nonnegative");}
  json::array rows;const bool parents=boolean(args,"return_predecessors",true);
  for(VertexIndex v=0;v<n;++v){work.tick();bool missing=distance[v]==infinity ||(cutoff&&Exact(distance[v])>*cutoff);json::object row{{"vertex",id_json(graph.external_id(v))}};if(missing)row["distance"]=nullptr;else exact_field(row,"distance",Exact(distance[v]));if(parents)row["predecessor"]=(missing||v==s)?json::value(nullptr):id_json(graph.external_id(parent[v]));rows.push_back(row);}
  auto p=result_port("vertex_scores",rows);p["score_field"]="distance";p["exact_score_field"]="distance_exact";work.output(rows.size());
  auto out=result(args,{{"distances",rows}},{{"distances",p}},"boost::astar_search");out.at("diagnostics").as_object()["heuristic"]="zero admissible heuristic; complete source distances, no bidirectional-search claim";return out;
}
json::object dominators(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"source"},{"source"});require(graph.directed(),"Dominators require directed input");const auto s=graph.dense_index(external_id(args.at("source")));auto g=simple_directed(graph,work);const auto null=boost::graph_traits<Directed>::null_vertex();std::vector<std::size_t> parents(graph.vertex_count(),null);
  boost::lengauer_tarjan_dominator_tree(g,s,boost::make_iterator_property_map(parents.begin(),get(boost::vertex_index,g)));parents[s]=s;
  json::array rows;for(VertexIndex v=0;v<parents.size();++v){work.tick();rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"immediate_dominator",parents[v]==null?json::value(nullptr):id_json(graph.external_id(parents[v]))}});}work.output(rows.size());
  return result(args,{{"dominators",rows}},{{"dominators",result_port("table",rows)}},"boost::lengauer_tarjan_dominator_tree");
}
json::object negative_cycle(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"source"});supported(!args.contains("source")||args.at("source").is_null(),"Boost negative-cycle profile supports global detection only, without source witness extraction");auto g=paths_input(graph,true,false,work);std::vector<I> distances(graph.vertex_count(),0);std::vector<std::size_t> parents(graph.vertex_count());auto index=get(boost::vertex_index,g);
  const bool found=num_vertices(g)&&!boost::bellman_ford_shortest_paths(g,num_vertices(g),get(boost::edge_weight,g),boost::make_iterator_property_map(parents.begin(),index),boost::make_iterator_property_map(distances.begin(),index),Add{&work},std::less<I>(),boost::default_bellman_visitor());
  return result(args,{{"detected",found}},{{"detected",result_port("scalar",found)}},"boost::bellman_ford_shortest_paths");
}
json::object reduction(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"mode"});require(graph.directed(),"Reduction and condensation require directed input");auto g=simple_directed(graph,work);const auto n=graph.vertex_count();const auto mode=option(args,"mode","reduction");
  if(mode=="reduction") {
    Directed reduced;std::vector<std::size_t> mapping(n),reverse(n);work.tick_product({n,n});
    try{if(n)boost::transitive_reduction(g,reduced,boost::make_iterator_property_map(mapping.begin(),get(boost::vertex_index,g)),get(boost::vertex_index,g));}catch(const boost::not_a_dag&){throw Failure("invalid_input","Transitive reduction requires a DAG");}
    for(std::size_t v=0;v<n;++v)reverse[mapping[v]]=v;auto data=graph_json(graph,reduced,reverse);work.output(n+num_edges(reduced));return result(args,{{"graph",data}},{{"graph",result_port("graph",data)}},"boost::transitive_reduction");
  }
  require(mode=="condensation","Unknown condensation mode");std::vector<int> component(n);const auto k=n?boost::strong_components(g,boost::make_iterator_property_map(component.begin(),get(boost::vertex_index,g))):0;
  json::array vs,es,mapping;for(int i=0;i<k;++i)vs.push_back(json::object{{"id","component:"+std::to_string(i)}});std::set<std::pair<int,int>> seen;
  for(auto [it,end]=edges(g);it!=end;++it){int u=component[source(*it,g)],v=component[target(*it,g)];if(u!=v&&seen.insert({u,v}).second)es.push_back(json::object{{"id",es.size()},{"source","component:"+std::to_string(u)},{"target","component:"+std::to_string(v)}});}
  for(VertexIndex v=0;v<n;++v)mapping.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"component","component:"+std::to_string(component[v])}});
  json::object data{{"graph",{{"id","condensation"},{"directed",true},{"allows_self_loops",false},{"allows_parallel_edges",false}}},{"vertices",vs},{"edges",es}};work.output(n+es.size());return result(args,{{"graph",data},{"mapping",mapping}},{{"graph",result_port("graph",data)},{"mapping",result_port("table",mapping)}},"boost::strong_components");
}
json::object mincut(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"mode","weight_mode"});supported(option(args,"mode","edge")=="edge","Boost global cut supports edge cuts only");require(!graph.directed()&&graph.vertex_count()>=2,"Global cut requires undirected input and at least two vertices");const auto mode=option(args,"weight_mode","unweighted");require(mode=="unweighted"||mode=="edge_weight","Unknown weight_mode");auto g=simple_undirected(graph,mode=="edge_weight",work);
  std::vector<int> component(num_vertices(g)),side(num_vertices(g));require(boost::connected_components(g,component.data())==1,"Global minimum cut requires connected input");
  const auto value=boost::stoer_wagner_min_cut(g,get(boost::edge_weight,g),boost::parity_map(boost::make_iterator_property_map(side.begin(),get(boost::vertex_index,g))));json::array left,right;
  I check=0;for(auto [it,end]=edges(g);it!=end;++it)if(side[source(*it,g)]!=side[target(*it,g)])check+=get(boost::edge_weight,g,*it);supported(check==value,"Boost cut certificate disagrees with its objective");
  for(VertexIndex v=0;v<side.size();++v)(side[v]?right:left).push_back(id_json(graph.external_id(v)));require(!left.empty()&&!right.empty(),"Boost cut must have two nonempty sides");json::array groups{json::object{{"group",0},{"vertices",left}},json::object{{"group",1},{"vertices",right}}};work.output(graph.vertex_count());return result(args,{{"value",value},{"groups",groups}},{{"value",result_port("scalar",value)},{"groups",result_port("vertex_groups",groups)}},"boost::stoer_wagner_min_cut");
}
json::object planarity(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"counterexample"});auto g=simple_undirected(graph,false,work);using Edge=boost::graph_traits<Undirected>::edge_descriptor;std::vector<std::vector<Edge>> embedding(num_vertices(g));std::vector<Edge> obstruction;
  bool planar=true;if(num_vertices(g))planar=boost::boyer_myrvold_planarity_test(boost::boyer_myrvold_params::graph=g,boost::boyer_myrvold_params::embedding=embedding.data(),boost::boyer_myrvold_params::kuratowski_subgraph=std::back_inserter(obstruction));
  json::object data{{"planar",planar}},ports{{"planar",result_port("scalar",planar)}};
  if(planar){json::array rows;for(VertexIndex v=0;v<embedding.size();++v){json::array neighbors;for(const auto e:embedding[v])neighbors.push_back(id_json(graph.external_id(source(e,g)==v?target(e,g):source(e,g))));rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"clockwise_neighbors",neighbors}});}data["embedding"]=rows;ports["embedding"]=result_port("table",rows);}
  else if(boolean(args,"counterexample",false)){json::array rows;for(auto e:obstruction)rows.push_back(json::object{{"source",id_json(graph.external_id(source(e,g)))},{"target",id_json(graph.external_id(target(e,g)))}});data["counterexample"]=rows;ports["counterexample"]=result_port("edge_set",rows);}
  work.output(graph.vertex_count()+graph.edge_count());return result(args,data,ports,"boost::boyer_myrvold_planarity_test");
}
json::object vf2(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"query_graph","induced","vertex_predicates","edge_predicates","result_limit"},{"query_graph"});const auto query=parse_graph(args.at("query_graph"));require(graph.directed()==query.directed(),"Query direction must match input");
  for(const auto key:{"vertex_predicates","edge_predicates"})supported(!args.contains(key)||(args.at(key).is_array()&&args.at(key).as_array().empty()),"Boost VF2 profile supports unlabeled matching only");
  auto g=simple_directed(graph,work,true),q=simple_directed(query,work,true);const auto cap=family_util::limit(args);bool complete=true;json::array matches;
  auto callback=[&](auto map,auto){work.tick();if(cap&&matches.size()==*cap){complete=false;return false;}std::vector<VertexIndex> mapping(query.vertex_count());for(VertexIndex v=0;v<mapping.size();++v)mapping[v]=get(map,v);matches.push_back(mapping_rows(graph,query,mapping));work.output(matches.size()*std::max<std::size_t>(1,query.vertex_count()));return true;};
  supported(query.vertex_count()<=128,"Boost VF2 limits query depth to128 vertices");
  const auto equivalent=[&](auto,auto){work.tick();return true;};
  const auto predicates=boost::vertices_equivalent(equivalent).edges_equivalent(equivalent);
  if(boolean(args,"induced",false))boost::vf2_subgraph_iso(q,g,callback,boost::vertex_order_by_mult(q),predicates);else boost::vf2_subgraph_mono(q,g,callback,boost::vertex_order_by_mult(q),predicates);
  auto port=result_port("vertex_mappings",matches,complete);port["query_graph_fingerprint"]=input_fingerprint(args.at("query_graph"));return result(args,{{"matches",matches},{"returned_count",matches.size()},{"complete",complete}},{{"matches",port}},boolean(args,"induced",false)?"boost::vf2_subgraph_iso":"boost::vf2_subgraph_mono",complete);
}
struct CircuitVisitor {
  std::function<void(const std::vector<std::size_t>&)> emit;
  template<class Path,class G>void cycle(const Path& path,const G&)const{emit(std::vector<std::size_t>(path.begin(),path.end()));}
};
json::object circuits(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"task","source","target","anchor_edge","max_hops","result_limit","chronological_order_required","parallel_edge_policy"},{"task","max_hops"});require(graph.directed(),"Cycles require directed input");supported(option(args,"task","")=="all_cycles","Boost Hawick profile supports all_cycles only");supported(!boolean(args,"chronological_order_required",false)&&option(args,"parallel_edge_policy","collapse_first")=="collapse_first","Boost Hawick profile requires nonchronological collapsed topology");for(const auto key:{"source","target","anchor_edge"})require(!args.contains(key)||args.at(key).is_null(),"All-cycles task takes no endpoints or anchor");
  const auto hops=uint(args.at("max_hops"),"max_hops");require(hops>0&&hops<=1024,"Boost Hawick max_hops must be in1..1024");const auto cap=family_util::limit(args);auto g=simple_directed(graph,work);std::map<std::pair<std::size_t,std::size_t>,std::size_t> original;
  for(std::size_t i=0;i<graph.edge_count();++i){const auto&e=graph.canonical().edges[i];const auto u=graph.dense_index(e.source),v=graph.dense_index(e.target);if(u!=v)original.emplace(std::make_pair(u,v),i);}
  auto less=[](const std::vector<std::size_t>&a,const std::vector<std::size_t>&b){return a.size()==b.size()?a<b:a.size()<b.size();};std::set<std::vector<std::size_t>,decltype(less)> kept(less);std::uint64_t count=0;
  CircuitVisitor visitor{[&](const auto&path){work.tick(path.size());if(path.size()<2||path.size()>hops)return;std::vector<std::size_t> sequence;for(std::size_t i=0;i<path.size();++i)sequence.push_back(original.at({path[i],path[(i+1)%path.size()]}));std::rotate(sequence.begin(),std::min_element(sequence.begin(),sequence.end()),sequence.end());if(count==UINT64_MAX)throw Failure("resource_limit","Cycle count exceeds uint64");++count;kept.insert(sequence);if(cap&&kept.size()>*cap)kept.erase(std::prev(kept.end()));work.output(kept.size()*(hops+1));}};
  boost::hawick_unique_circuits(g,visitor,static_cast<unsigned int>(hops));json::array rows,vertex_rows;for(const auto&sequence:kept){json::array row,vertices{id_json(graph.canonical().edges[sequence.front()].source)};for(const auto i:sequence){row.push_back(id_json(graph.canonical().edges[i].id));vertices.push_back(id_json(graph.canonical().edges[i].target));}rows.push_back(row);vertex_rows.push_back(vertices);}const bool complete=count==rows.size();return result(args,{{"paths_or_cycles",rows},{"vertex_sequences",vertex_rows},{"result_count",rows.size()},{"total_count",count},{"complete",complete},{"shortest_length_found",kept.empty()?json::value(nullptr):json::value(kept.begin()->size())}},{{"sequences",result_port("edge_sequence_collection",rows,complete)}},"boost::hawick_unique_circuits",complete);
}

json::object reorder(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"method"});require(option(args,"method","rcm")=="rcm","Only reverse Cuthill-McKee is supported");auto g=simple_undirected(graph,false,work);std::vector<std::size_t> order(graph.vertex_count()),position(graph.vertex_count());
  boost::cuthill_mckee_ordering(g,order.rbegin());json::array rows,mapping;
  for(std::size_t i=0;i<order.size();++i){work.tick();position[order[i]]=i;rows.push_back(json::object{{"position",i},{"vertex",id_json(graph.external_id(order[i]))}});}
  for(VertexIndex v=0;v<order.size();++v)mapping.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"position",position[v]}});
  std::size_t before=0,after=0;for(auto [it,end]=edges(g);it!=end;++it){const auto u=source(*it,g),v=target(*it,g);before=std::max(before,u>v?u-v:v-u);const auto a=position[u],b=position[v];after=std::max(after,a>b?a-b:b-a);}
  work.output(2*order.size());auto out=result(args,{{"ordering",rows},{"mapping",mapping},{"bandwidth_before",before},{"bandwidth_after",after},{"optimal",false}},{{"ordering",result_port("table",rows)},{"mapping",result_port("table",mapping)},{"bandwidth",result_port("scalar",after)}},"boost::cuthill_mckee_ordering");out["quality"]="approximate";return out;
}
struct LayoutDone {
  Work* work;std::uint64_t* global_steps;std::uint64_t limit;boost::layout_tolerance<double> tolerance;
  template<class G>bool operator()(double delta,typename boost::graph_traits<G>::vertex_descriptor p,const G& g,bool global) {
    work->tick(num_vertices(g));supported(std::isfinite(delta),"Upstream Kamada-Kawai produced a nonfinite gradient");
    if(global){if(*global_steps>=limit || delta==0 || tolerance(delta,p,g,true))return true;++*global_steps;return false;}
    return tolerance(delta,p,g,false);
  }
};
json::object kamada(const Graph& graph,const json::object& args,Work& work) {
  fields(args,{"dimensions","force_model","weight_mode","iterations","random_seed","initial_positions","optimal_distance","force_tolerance","solution_quality"});
  supported(option(args,"force_model","fruchterman_reingold")=="kamada_kawai","Boost layout requires explicit force_model=kamada_kawai");
  supported(!args.contains("dimensions")||uint(args.at("dimensions"),"dimensions")==2,"Boost layout supports two dimensions only");
  supported(!args.contains("random_seed")||uint(args.at("random_seed"),"random_seed")==0,"Boost layout uses deterministic circle initialization; random_seed must be zero");
  supported(!args.contains("force_tolerance")||number(args.at("force_tolerance"),"force_tolerance")==1e-6,"Boost layout exposes its fixed upstream relative stopping rule; force_tolerance must retain its default");
  supported(option(args,"solution_quality","approximate")=="approximate","Boost layout provides approximate quality only");
  const auto iterations=args.contains("iterations")?uint(args.at("iterations"),"iterations"):50;require(iterations>=1,"iterations must be positive");
  const double ideal=args.contains("optimal_distance")&&!args.at("optimal_distance").is_null()?number(args.at("optimal_distance"),"optimal_distance"):1;require(std::isfinite(ideal)&&ideal>0,"optimal_distance must be positive");
  const auto mode=option(args,"weight_mode","unweighted");require(mode=="unweighted"||mode=="edge_weight","Unknown weight_mode");
  const auto input=weighted_graph(graph,mode=="edge_weight",true,mode=="edge_weight"?"sum":"first","undirected_projection",work);
  using G=boost::adjacency_list<boost::vecS,boost::vecS,boost::undirectedS,boost::no_property,boost::property<boost::edge_weight_t,double>>;
  G g(graph.vertex_count());const auto n=graph.vertex_count();supported(n>=3,"Boost Kamada-Kawai profile requires at least three vertices");
  for(VertexIndex u=0;u<n;++u)for(const auto&a:input.rows[u])if(u<a.target){require(a.weight>0,"Kamada-Kawai edge lengths must be positive");boost::add_edge(u,a.target,a.weight,g);}
  std::vector<int> component(n);require(boost::connected_components(g,component.data())==1,"Boost Kamada-Kawai requires connected input");
  boost::square_topology<> topology(2);using Point=boost::square_topology<>::point_type;std::vector<Point> positions(n);auto index=get(boost::vertex_index,g);auto position_map=boost::make_iterator_property_map(positions.begin(),index);
  if(args.contains("initial_positions")&&!args.at("initial_positions").is_null()){
    require(args.at("initial_positions").is_array(),"initial_positions must be an array");std::vector<bool> seen(n);
    for(const auto& raw:args.at("initial_positions").as_array()){const auto row=object(raw,"position");fields(row,{"vertex","coordinates"},{"vertex","coordinates"});const auto v=graph.dense_index(external_id(row.at("vertex")));require(!seen[v],"Duplicate initial position");seen[v]=true;require(row.at("coordinates").is_array()&&row.at("coordinates").as_array().size()==2,"Position needs two coordinates");for(int j=0;j<2;++j){const auto x=number(row.at("coordinates").as_array()[j],"coordinate");require(std::isfinite(x),"Coordinates must be finite");positions[v][j]=x;}}
    require(std::all_of(seen.begin(),seen.end(),[](bool b){return b;}),"Initial positions must cover every vertex");
  }else boost::circle_graph_layout(g,position_map,1.0);
  for(std::size_t u=0;u<n;++u)for(std::size_t v=u+1;v<n;++v)require(positions[u][0]!=positions[v][0]||positions[u][1]!=positions[v][1],"Kamada-Kawai requires distinct initial coordinates");
  std::uint64_t steps=0;work.tick_product({n,n});const bool okay=boost::kamada_kawai_spring_layout(g,position_map,get(boost::edge_weight,g),topology,boost::edge_length(ideal),LayoutDone{&work,&steps,iterations,boost::layout_tolerance<double>()},1.0);
  supported(okay,"Upstream Kamada-Kawai failed its distance preconditions");
  std::vector<std::vector<double>> distance(n,std::vector<double>(n));supported(boost::floyd_warshall_all_pairs_shortest_paths(g,distance,boost::weight_map(get(boost::edge_weight,g))),"Invalid layout path distances");
  long double energy=0;json::array rows;
  for(VertexIndex u=0;u<n;++u){for(int j=0;j<2;++j)supported(std::isfinite(positions[u][j]),"Upstream Kamada-Kawai produced nonfinite positions");rows.push_back(json::object{{"vertex",id_json(graph.external_id(u))},{"coordinates",json::array{positions[u][0],positions[u][1]}}});for(VertexIndex v=u+1;v<n;++v){const auto actual=std::hypot(positions[u][0]-positions[v][0],positions[u][1]-positions[v][1]);const auto delta=actual-ideal*distance[u][v];energy+=.5L*delta*delta/(distance[u][v]*distance[u][v]);}}
  supported(std::isfinite(double(energy)),"Layout energy exceeds finite output range");work.output(2*n);auto out=result(args,{{"vertex_positions",rows},{"dimensions",2},{"final_energy",double(energy)},{"iterations_run",std::min(steps,iterations)},{"converged",false},{"max_force_norm",nullptr}},{{"positions",result_port("vertex_positions",rows)}},"boost::kamada_kawai_spring_layout");out["quality"]="approximate";out.at("diagnostics").as_object()["energy_convention"]="one half sum over unordered pairs of (EuclideanDistance-optimal_distance*graph_distance)^2/graph_distance^2; no post-solve rescaling";out.at("diagnostics").as_object()["convergence"]="upstream relative layout_tolerance(0.001) with capped global optimization steps; no absolute force or optimality certificate";return out;
}
} // namespace
json::object boost_extension(const std::string& problem,const Graph& graph,const json::object& args,const std::string& backend,Work& work) {
  if(problem=="graph-reordering")return reorder(graph,args,work);
  if(problem=="force-directed-layout")return kamada(graph,args,work);
  if(problem=="many-source-shortest-paths")return many_paths(graph,args,backend,work);
  if(problem=="single-source-shortest-paths")return astar_paths(graph,args,work);
  if(problem=="dominator-tree")return dominators(graph,args,work);
  if(problem=="negative-cycles-min-mean-cycle")return negative_cycle(graph,args,work);
  if(problem=="transitive-reduction-condensation")return reduction(graph,args,work);
  if(problem=="global-min-cut")return mincut(graph,args,work);
  if(problem=="planarity")return planarity(graph,args,work);
  if(problem=="subgraph-isomorphism")return vf2(graph,args,work);
  if(problem=="bounded-paths-cycles")return circuits(graph,args,work);
  throw Failure("unsupported_problem","Unknown Boost extension profile");
}
std::vector<I> boost_flow(std::size_t n,const std::vector<IntegerFlowArc>& input,VertexIndex s,VertexIndex t,const std::string& backend,Work& work) {
  using Traits=boost::adjacency_list_traits<boost::vecS,boost::vecS,boost::directedS>;
  using G=boost::adjacency_list<boost::vecS,boost::vecS,boost::directedS,boost::no_property,
      boost::property<boost::edge_capacity_t,I,boost::property<boost::edge_residual_capacity_t,I,boost::property<boost::edge_reverse_t,Traits::edge_descriptor>>>>;
  G g(n);auto capacity=get(boost::edge_capacity,g);auto residual=get(boost::edge_residual_capacity,g);auto reverse=get(boost::edge_reverse,g);std::vector<Traits::edge_descriptor> arcs;
  for(const auto&a:input){work.tick();const auto e=boost::add_edge(a.source,a.target,g).first,r=boost::add_edge(a.target,a.source,g).first;put(capacity,e,a.capacity);put(capacity,r,0);put(reverse,e,r);put(reverse,r,e);arcs.push_back(e);}
  if (backend == "boost-push-relabel") boost::push_relabel_max_flow(g, s, t);
  else if (backend == "boost-boykov-kolmogorov")
    boost::boykov_kolmogorov_max_flow(g, capacity, residual, reverse, get(boost::vertex_index, g), s, t);
  else boost::edmonds_karp_max_flow(g, s, t);
  std::vector<I> flows;for(auto e:arcs){work.tick();flows.push_back(get(capacity,e)-get(residual,e));}return flows;
}
std::vector<VertexIndex> boost_cardinality_matching(std::size_t n,const std::vector<std::pair<VertexIndex,VertexIndex>>& input,Work& work) {
  Undirected g(n);for(const auto& [u,v]:input){work.tick();boost::add_edge(u,v,1,g);}
  std::vector<std::size_t> mate(n,boost::graph_traits<Undirected>::null_vertex());
  auto map=boost::make_iterator_property_map(mate.begin(),get(boost::vertex_index,g));
  if(n && !boost::checked_edmonds_maximum_cardinality_matching(g,map))throw Failure("correctness_mismatch","Boost maximum-cardinality matching certificate failed");
  std::vector<VertexIndex> out(n,UINT32_MAX);for(std::size_t v=0;v<n;++v)if(mate[v]!=boost::graph_traits<Undirected>::null_vertex())out[v]=mate[v];return out;
}
} // namespace graphmine::runtime
