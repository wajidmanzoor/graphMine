#include "family_util.hpp"
#include "igraph_statistics.hpp"
#include "structured_input.hpp"
#include "pattern_match.hpp"
namespace graphmine::runtime {
namespace {
using namespace family_util;
json::array edge_rows(const WeightedGraph& input,Work& work) {
  json::array rows;
  for(std::size_t u=0;u<input.rows.size();++u)for(const auto& arc:input.rows[u]) {
    work.tick();if(input.directed || u<arc.target)rows.push_back(json::array{u,arc.target,arc.weight});
  }
  return rows;
}
json::object call(const Graph& graph,bool weighted,const std::string& operation,const json::object& parameters,Work& work) {
  const auto input=weighted_graph(graph,weighted,true,weighted?"sum":"min","outgoing",work);
  if(operation=="walktrap" && weighted)
    for(const auto& row:input.rows) {
      work.tick(row.size());
      require(row.empty() || std::any_of(row.begin(),row.end(),[](const auto& arc){return arc.weight>0;}),
        "igraph Walktrap requires positive weighted strength at every nonisolated vertex");
    }
  return igraph_call(graph.vertex_count(),edge_rows(input,work),graph.directed(),weighted,operation,parameters,work);
}
}
json::object igraph_effective_size(const Graph& graph, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"mode", "weight_mode"});
  const auto n = graph.vertex_count();
  if (!args.contains("mode") || args.at("mode") != "effective_size" ||
      (args.contains("weight_mode") && args.at("weight_mode") != "unweighted") ||
      graph.directed() || n > 4096 || graph.edge_count() > 32768)
    throw Failure("unsupported_input", "igraph effective size requires undirected unit topology, mode=effective_size, up to 4096 vertices and 32768 records");
  work.output(n);
  const auto input = weighted_graph(graph, false, true, "min", "outgoing", work);
  const auto response = igraph_call(n, edge_rows(input, work), false, false, "effective_size", {}, work);
  const auto& degree = response.at("degrees").as_array();
  const auto& triangles = response.at("triangles").as_array();
  const auto& coefficients = response.at("clustering").as_array();
  if (degree.size() != n || triangles.size() != n || coefficients.size() != n)
    throw Failure("backend_failure", "Incomplete igraph local counts");
  json::array rows;
  std::size_t isolates = 0;
  std::uint64_t incidence = 0;
  for (VertexIndex v = 0; v < n; ++v) {
    work.tick();
    const auto k = uint(degree[v], "degree");
    const auto t = number(triangles[v], "adjacent triangles");
    const auto c = number(coefficients[v], "clustering");
    if (k != input.rows[v].size() || t < 0 || t != std::floor(t) ||
        t > (k > 1 ? k * (k - 1) / 2 : 0) ||
        std::abs(c - (k > 1 ? 2 * t / (k * (k - 1)) : 0.)) > 1e-12)
      throw Failure("correctness_mismatch", "Inconsistent igraph triangle count or degree");
    const auto count = static_cast<std::uint64_t>(t);
    incidence += count;
    json::object row{{"vertex", id_json(graph.external_id(v))}};
    // The number of ties among the neighbors of v is exactly the number
    // of triangles at v. The unweighted undirected score is k - 2t/k.
    if (k) exact_field(row, "score", Exact(k * k - 2 * count) / k);
    else {
      row["score"] = nullptr;
      row["score_exact"] = nullptr;
      ++isolates;
    }
    rows.push_back(std::move(row));
  }
  if (incidence % 3 != 0)
    throw Failure("correctness_mismatch", "Invalid total igraph triangle incidence");
  auto port = result_port("vertex_scores", rows);
  port["score_field"] = "score";
  port["exact_score_field"] = "score_exact";
  auto result = output({{"mode", "effective_size"}, {"weight_mode", "unweighted"}},
                       {{"scores", rows}}, {{"scores", port}});
  result["diagnostics"] = json::object{{"solver", "igraph_degree and igraph_count_adjacent_triangles"},
      {"verification", "igraph_transitivity_local_undirected and normalized input degrees"},
      {"isolates", isolates}, {"triangles", incidence / 3},
      {"statistic", "Burt effective size, unweighted undirected degree minus twice adjacent triangles divided by degree"}};
  return result;
}
json::object igraph_extension(const std::string& problem,const Graph& graph,const json::object& args,Work& work) {
  using namespace family_util;
  if(problem=="dominator-tree") {
    fields(args,{"source"},{"source"});require(graph.directed(),"Dominator tree requires directed input");
    const auto root=graph.dense_index(external_id(args.at("source")));
    const auto response=call(graph,false,"dominators",{{"source",root}},work);
    const auto& values=response.at("dominators").as_array();
    if(values.size()!=graph.vertex_count())throw Failure("backend_failure","igraph omitted dominators");
    json::array rows;
    for(std::size_t v=0;v<values.size();++v) {
      work.tick();const auto parent=values[v].to_number<std::int64_t>();
      if(parent>=static_cast<std::int64_t>(values.size()) || parent< -2)throw Failure("backend_failure","Invalid igraph dominator index");
      rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},
        {"immediate_dominator",v==root?id_json(graph.external_id(v)):parent<0?json::value(nullptr):id_json(graph.external_id(parent))}});
    }
    work.output(rows.size());return output(args,{{"dominators",rows}},{{"dominators",result_port("table",rows)}});
  }
  if(problem=="structural-holes") {
    fields(args,{"mode","weight_mode"});
    require(choice(args,"mode","constraint",{"constraint","effective_size"})=="constraint","Select igraph-effective-size explicitly for undirected unweighted effective size");
    const auto weighted=choice(args,"weight_mode","unweighted",{"unweighted","edge_weight"})=="edge_weight";
    const auto response=call(graph,weighted,"constraint",{},work);
    const auto& values=response.at("scores").as_array();
    if(values.size()!=graph.vertex_count())throw Failure("backend_failure","igraph omitted constraint scores");
    json::array rows;
    for(std::size_t v=0;v<values.size();++v) {
      work.tick();if(!values[v].is_null())require(number(values[v],"constraint")>=0,"Invalid igraph constraint score");
      rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"score",values[v]}});
    }
    work.output(rows.size());return output({{"mode","constraint"},{"weight_mode",weighted?"edge_weight":"unweighted"}},
      {{"scores",rows}},{{"scores",result_port("vertex_scores",rows)}});
  }
  if(problem=="motif-counting") {
    fields(args,{"motifs","induced","allow_disconnected_triads","occurrence_identity","list_instances","result_limit_per_motif"},{"motifs"});
    require(graph.directed() && boolean(args,"induced",false),"igraph triad census requires directed induced motifs");
    require(!boolean(args,"list_instances",false),"igraph triad census returns counts only");
    require(!limit(args,"result_limit_per_motif"),"result_limit_per_motif applies only to instance lists");
    require(choice(args,"occurrence_identity","unique_vertex_set_and_mapping_class",{"unique_vertex_set_and_mapping_class","all_embeddings"})=="unique_vertex_set_and_mapping_class",
      "igraph triad census counts vertex sets, not all embeddings");
    require(args.at("motifs").is_array() && !args.at("motifs").as_array().empty(),"At least one triad is required");
    const bool all_triads = boolean(args, "allow_disconnected_triads", false);
    const auto counts=call(graph,false,"triads",{},work).at("counts").as_array();
    if(counts.size()!=16)throw Failure("backend_failure","igraph triad census lost classes");
    json::object by_name,complete,instances;json::array rows;
    for(const auto& value:args.at("motifs").as_array()) {
      const auto query=parse_graph(value);require(query.directed() && query.vertex_count()==3,"igraph triad motifs require three directed vertices");
      const auto input=weighted_graph(query,false,true,"min","outgoing",work);
      std::set<std::size_t> reached{0};
      // Fixed three-vertex input validation, not a motif-counting algorithm.
      for(unsigned pass=0;pass<3;++pass)for(std::size_t u=0;u<3;++u)for(const auto& arc:input.rows[u])
        if(reached.count(u) || reached.count(arc.target)){reached.insert(u);reached.insert(arc.target);}
      require(all_triads || reached.size()==3,"Disconnected motifs require allow_disconnected_triads=true");
      const auto classified=igraph_call(3,edge_rows(input,work),true,false,"triads",{},work).at("counts").as_array();
      std::optional<std::size_t> index;
      for(std::size_t i=0;i<classified.size();++i)if(uint(classified[i],"triad class")) {
        if(index || uint(classified[i],"triad class")!=1)throw Failure("backend_failure","Invalid upstream triad classification");
        index=i;
      }
      if(!index || *index>=counts.size())throw Failure("backend_failure","Missing upstream triad classification");
      const auto name=query.canonical().graph.id;require(!by_name.contains(name),"Motif graph IDs must be unique");
      by_name[name]=counts[*index];complete[name]=uint(counts[*index],"triad count")==0;
      rows.push_back(json::object{{"motif",name},{"count",counts[*index]}});
    }
    work.output(rows.size());
    return output(args,{{"count_by_motif",by_name},{"instances_complete_by_motif",complete}},
      {{"counts",result_port("table",rows)}});
  }
  throw Failure("unsupported_input","Unknown igraph profile");
}
std::vector<std::size_t> igraph_communities(const Graph& graph,const json::object& args,const std::string& backend,Work& work) {
  using namespace family_util;
  const std::map<std::string,std::pair<std::string,std::string>> profiles{
    {"igraph-greedy-modularity-clauset",{"objective_optimization","fastgreedy"}},
    {"igraph-girvan-newman-edge",{"girvan_newman","girvan_newman"}},
    {"igraph-walktrap",{"walktrap","walktrap"}}};
  const auto found=profiles.find(backend);require(found!=profiles.end(),"Unknown igraph community backend");
  const auto method=args.contains("method")?string(args.at("method"),"method"):"objective_optimization";
  require(method==found->second.first,"Explicit method must match the igraph community backend");
  require(!graph.directed(),"igraph communities require undirected input");
  require(!args.contains("quality_function") || args.at("quality_function")=="modularity","igraph communities require modularity diagnostics");
  require(!args.contains("solution_quality") || args.at("solution_quality")=="heuristic","igraph community methods do not certify optimality");
  require(!args.contains("resolution") || number(args.at("resolution"),"resolution")==1.,"igraph community hierarchy requires resolution=1");
  require(!args.contains("seed") || uint(args.at("seed"),"seed")==0,"These deterministic igraph profiles require seed=0");
  require(!args.contains("label_propagation_iterations"),"Label iteration limit requires label propagation");
  const bool weighted=choice(args,"weight_mode","unweighted",{"unweighted","edge_weight"})=="edge_weight";
  const auto count=args.contains("num_communities")?args.at("num_communities"):json::value(nullptr);
  require(found->second.second!="fastgreedy" || count.is_null(),"Fastgreedy selects its upstream maximum-modularity hierarchy cut");
  require(found->second.second!="girvan_newman" || !weighted,"Girvan-Newman profile uses unweighted edge betweenness");
  json::value requested=count;
  if(found->second.second=="girvan_newman") {
    if(count.is_null())requested=2;
    else require(uint(count,"num_communities")>=2,"Girvan-Newman first split has at least two communities");
  }
  const auto response=call(graph,weighted,found->second.second,{{"community_count",requested}},work);
  const auto& values=response.at("assignment").as_array();
  if(values.size()!=graph.vertex_count())throw Failure("backend_failure","igraph omitted community assignments");
  std::map<std::uint64_t,std::size_t> labels;std::vector<std::size_t> result;
  for(const auto& value:values) {
    work.tick();const auto raw=uint(value,"igraph membership");
    if(raw>=values.size())throw Failure("backend_failure","Invalid igraph community label");
    result.push_back(labels.emplace(raw,labels.size()).first->second);
  }
  return result;
}
}
