#include "family_util.hpp"
#include "structured_input.hpp"
#include "pattern_match.hpp"
namespace graphmine::runtime {
namespace {
using namespace family_util;
const ViewProfile topology{"graph-isomorphism-canonical-labeling:canonical:simple", {"graph-isomorphism-canonical-labeling"},
  R"({"kind":"csr","direction":"keep","self_loops":"drop","parallel_edges":"collapse:first","weights":"none"})"};
const char* canonical_namespace(const std::string& backend) {
  if (backend == "igraph") return "igraph-1.0.0-bliss-fl-v1";
  if (backend == "nauty-traces") return "nauty-2.9.3-traces-v1";
  return "nauty-2.9.3-dense-v1";
}
struct Canonical { json::object graph; json::array mapping; std::vector<VertexIndex> order; std::string key; };
Canonical canonicalize(const Graph& graph,const std::string& semantics,const json::value& root,bool tree,const std::string& backend,Work& work) {
  const bool traces = backend == "nauty-traces";
  if (traces && (graph.directed() || graph.vertex_count() < 2 || graph.vertex_count() > 4096 ||
                 graph.canonical().edges.size() > 131072))
    throw Failure("unsupported_input", "Traces supports 2..4096 undirected vertices and up to 131072 input edges");
  const auto built=consume_view(graph,topology,work,ViewBudget::algorithm_owned);
  const auto& view=std::get<CsrView>(built->view);
  const auto n=view.vertices.to_original.size();
  if(n>INT32_MAX)throw Failure("unsupported_input","Canonical-labeling profiles support at most INT32_MAX vertices");
  json::array edges,colors;
  std::set<std::pair<std::size_t,std::size_t>> pairs;
  for(std::size_t u=0;u<n;++u)for(auto p=view.offsets[u];p<view.offsets[u+1];++p) {
    work.tick();const auto v=view.indices[p];
    if(view.directed || u<v) { pairs.emplace(u,v);edges.push_back(json::array{u,v}); }
  }
  if(tree) {
    require(!graph.directed() && n>0 && pairs.size()==n-1,"Tree modes require nonempty undirected trees");
    const auto reachable=cpu_bfs(adjacency_layout(view),0,{},work);
    require(std::all_of(reachable.distances.begin(),reachable.distances.end(),[](auto d){return d>=0;}),
            "Tree modes require connected inputs");
  }
  std::optional<VertexIndex> selected_root;
  if(!root.is_null()) selected_root=graph.dense_index(external_id(root));
  std::vector<json::value> labels;
  std::vector<std::string> color_keys;
  std::map<std::string,int> palette;
  for(std::size_t i=0;i<n;++i) {
    const auto original=view.vertices.to_original[i];
    const auto record=vertex_record_json(graph.canonical().vertices[original],work);
    const auto label=semantics=="vertex_type" && record.contains("type")?record.at("type"):json::value(nullptr);
    labels.push_back(label);
    color_keys.push_back(json::serialize(json::array{label,selected_root && *selected_root==original}));
    palette.emplace(color_keys.back(),0);
  }
  int color=0;for(auto& entry:palette)entry.second=color++;
  for(const auto& key:color_keys)colors.push_back(palette.at(key));
  json::object response;
  if(backend=="igraph") {
    json::array weighted_edges;for(const auto& edge:edges){auto row=edge.as_array();row.push_back(1.0);weighted_edges.push_back(row);}
    response=igraph_call(n,weighted_edges,graph.directed(),false,"canonical",{{"colors",colors}},work);
  } else response=nauty_call(n,edges,colors,graph.directed(),traces,work);
  const auto& raw_order=response.at("order").as_array();
  if(raw_order.size()!=n)throw Failure("backend_failure","Canonical-labeling backend lost a vertex");
  std::vector<VertexIndex> order,inverse(n);
  std::vector<bool> seen(n,false);
  json::array vertices,mapping,canonical_colors;
  for(std::size_t i=0;i<n;++i) {
    const auto old=uint(raw_order[i],"canonical order");
    if(old>=n || seen[old])throw Failure("backend_failure","Invalid canonical permutation");
    seen[old]=true;inverse[old]=i;order.push_back(view.vertices.to_original[old]);
    json::object vertex{{"id",i}};
    if(semantics=="vertex_type" && !labels[old].is_null())vertex["type"]=labels[old];
    vertices.push_back(vertex);
    mapping.push_back(json::object{{"source",id_json(graph.external_id(order.back()))},{"target",i}});
    canonical_colors.push_back(json::value(color_keys[old]));
  }
  std::set<std::pair<std::size_t,std::size_t>> expected,actual;
  for(auto [u,v]:pairs) {
    auto a=inverse[u],b=inverse[v];if(!graph.directed() && a>b)std::swap(a,b);expected.emplace(a,b);
  }
  for(const auto& value:response.at("canonical_edges").as_array()) {
    const auto& row=value.as_array();
    if(row.size()!=2)throw Failure("backend_failure","Invalid canonical edge");
    auto u=uint(row[0],"canonical source"),v=uint(row[1],"canonical target");
    if(u>=n || v>=n || u==v || (!graph.directed() && u>v) || !actual.emplace(u,v).second)
      throw Failure("backend_failure","Invalid or repeated canonical edge");
  }
  if(expected!=actual)throw Failure("backend_failure","Canonical edges disagree with the returned permutation");
  json::array canonical_edges,edge_key;
  for(const auto& [u,v]:actual) {
    edge_key.push_back(json::array{u,v});
    canonical_edges.push_back(json::object{{"id",canonical_edges.size()},{"source",u},{"target",v}});
  }
  const auto key=json::serialize(json::array{canonical_namespace(backend),graph.directed(),semantics,canonical_colors,edge_key});
  json::object result{{"graph",{{"id","canonical:"+backend+":"+input_fingerprint(json::value(key))},
        {"directed",graph.directed()},{"allows_self_loops",false},{"allows_parallel_edges",false}}},
      {"vertices",vertices},{"edges",canonical_edges}};
  work.output(vertices.size()+mapping.size()+canonical_edges.size());
  return {result,mapping,order,key};
}
}
json::object nauty_similarity(const Graph& graph,const json::object& args,const std::string& backend,int,Work& work) {
  using namespace family_util;
  fields(args,{"mode","other_graph","root","other_root","label_semantics"});
  const auto mode=choice(args,"mode","tree",{"tree","rooted_tree","canonical_labeling","isomorphism"}),
             semantics=choice(args,"label_semantics","unlabeled",{"unlabeled","vertex_type"});
  const bool tree=mode=="tree" || mode=="rooted_tree";
  const auto root=args.contains("root")?args.at("root"):json::value(nullptr),
             other_root=args.contains("other_root")?args.at("other_root"):json::value(nullptr),
             other_input=args.contains("other_graph")?args.at("other_graph"):json::value(nullptr);
  require(root.is_null()==other_root.is_null(),"Both roots are required for rooted comparison");
  require(mode!="rooted_tree" || !root.is_null(),"Rooted tree mode requires both roots");
  if(!tree && !root.is_null())throw Failure("unsupported_input","Roots are supported in tree modes only");
  require(mode=="canonical_labeling" || !other_input.is_null(),"Comparison mode requires other_graph");
  require(mode!="canonical_labeling" || other_input.is_null(),"Canonical labeling takes one graph");
  const auto first=canonicalize(graph,semantics,root,tree,backend,work);
  json::object data{{"canonical_graph",first.graph},{"canonical_mapping",first.mapping},
      {"canonical_id",first.graph.at("graph").as_object().at("id")}};
  auto canonical_mapping=result_port("cross_graph_mapping",first.mapping);
  canonical_mapping["other_graph_fingerprint"]=input_fingerprint(first.graph);
  json::object ports{{"canonical_graph",result_port("graph",first.graph)},{"canonical_mapping",canonical_mapping}};
  if(!other_input.is_null()) {
    const auto other=parse_graph(other_input);
    const auto second=canonicalize(other,semantics,other_root,tree,backend,work);
    const bool same=first.key==second.key;
    json::array mapping;
    if(same)for(std::size_t i=0;i<first.order.size();++i)
      mapping.push_back(json::object{{"source",id_json(graph.external_id(first.order[i]))},
                                    {"target",id_json(other.external_id(second.order[i]))}});
    data["isomorphic"]=same;data["mapping"]=mapping;
    ports["isomorphic"]=result_port("scalar",same);
    auto mapped=result_port("cross_graph_mapping",mapping);mapped["other_graph_fingerprint"]=input_fingerprint(other_input);
    ports["mapping"]=mapped;
    work.output(first.order.size()*3+first.graph.at("edges").as_array().size()+mapping.size());
  }
  auto result=output({{"mode",mode},{"other_graph",other_input},{"root",root},{"other_root",other_root},{"label_semantics",semantics}},data,ports);
  result["diagnostics"]=json::object{{"canonical_namespace",canonical_namespace(backend)},
      {"normalization","drop loops; collapse parallel edges; ignore weights and edge labels; optional vertex type colors"},
      {"canonical_vertex_namespace","synthetic 0..n-1; canonical_mapping source IDs retain original types"},
      {"mapping_uniqueness","automorphisms can produce different valid vertex correspondences"}};
  return result;
}
}
