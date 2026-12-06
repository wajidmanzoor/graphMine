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
  if(problem=="degree-assortativity-distribution") {
    fields(args,{"mode"});require(option(args,"mode","histogram")=="assortativity","NetworKit supports explicit mode=assortativity only");
    require(!graph.directed(),"NetworKit degree assortativity supports undirected input only");
    const auto input=weighted_graph(graph,false,true,"min","outgoing",work);
    const auto response=networkit_call(input,false,"assortativity",{},work);const auto value=response.at("value");
    if(!value.is_null()) require(std::abs(number(value,"assortativity"))<=1.+1e-12,"Invalid correlation");
    work.output(1);return output({{"value",value}},{{"value",result_port("scalar",value)}},args);
  }
  if(problem=="group-centrality") {
    fields(args,{"mode","vertices","k","normalized","weight_mode"});
    require(option(args,"mode","closeness")=="closeness","NetworKit supports supplied-group closeness only");
    require(!graph.directed(),"NetworKit supplied-group closeness supports undirected input");
    std::set<VertexIndex> chosen;
    if(args.contains("vertices")) for(const auto& value:args.at("vertices").as_array()) chosen.insert(graph.dense_index(external_id(value)));
    require(!chosen.empty() && chosen.size()<n,"A nonempty proper group is required");
    json::array dense,vertices;for(const auto v:chosen) {dense.push_back(v);vertices.push_back(id_json(graph.external_id(v)));}
    const auto input=weighted_graph(graph,weighted,true,"min","outgoing",work);
    for(const auto& row:input.rows) for(const auto& arc:row) {work.tick();require(arc.weight>0,"Group closeness requires positive lengths");}
    const auto response=networkit_call(input,weighted,"group_closeness",{{"vertices",dense}},work);
    const auto value=number(response.at("value"),"group closeness");require(value>=0,"Negative group closeness");work.output(vertices.size()+1);
    return output({{"value",value},{"vertices",vertices}},{{"value",result_port("scalar",value)},{"vertices",result_port("vertex_set",vertices)}},args);
  }
  fields(args,{"mode","partition","vertices","resolution","weight_mode"});
  require(problem=="community-quality-metrics","Unknown NetworKit profile");
  require(!graph.directed(),"Partition quality requires undirected input");
  require(option(args,"mode","partition")=="partition" && !weighted,"NetworKit supports unweighted partition quality only");
  require(!args.contains("resolution") || number(args.at("resolution"),"resolution")==1.,"NetworKit modularity requires resolution=1");
  std::vector<std::size_t> assignment(n,n);std::vector<std::size_t> sizes;
  if(args.contains("partition")) for(const auto& group:args.at("partition").as_array()) {
    std::set<VertexIndex> unique;for(const auto& value:group.as_array()) unique.insert(graph.dense_index(external_id(value)));
    if(unique.empty()) continue;
    for(const auto v:unique) {require(assignment[v]==n,"Partition groups overlap");assignment[v]=sizes.size();}
    sizes.push_back(unique.size());
  }
  require(std::find(assignment.begin(),assignment.end(),n)==assignment.end(),"Partition must cover every vertex");
  json::array labels;for(const auto v:assignment) labels.push_back(v);
  const auto input=weighted_graph(graph,false,true,"min","outgoing",work);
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
