#include "frequent_input.hpp"
#include "structured_input.hpp"
#include <sstream>
#include <numeric>
namespace graphmine::runtime {
json::object gbolt_frequent_subgraphs(const json::value& input, const json::object& args, Work& work) {
  using namespace family_util;
  fields(args, {"minimum_support_fraction", "minimum_edges", "maximum_edges", "minimum_vertices",
    "maximum_vertices", "induced", "label_semantics", "self_loops", "parallel_edges",
    "include_supporting_graph_ids", "connected_only"}, {"minimum_support_fraction", "maximum_edges"});
  if (!boolean(args,"connected_only",false) || boolean(args,"induced",false))
    throw Failure("unsupported_input", "gBolt requires connected_only=true and induced=false");
  const auto collection = graph_collection(input, work);
  const auto support = decimal_number(args.at("minimum_support_fraction"), "minimum_support_fraction");
  require(support > 0 && support <= 1, "Support fraction must be in (0,1]");
  const auto minimum_edges=natural(args,"minimum_edges",1), maximum_edges=natural(args,"maximum_edges",0),
             minimum_vertices=natural(args,"minimum_vertices",1);
  const auto maximum_vertices=limit(args,"maximum_vertices",0);
  require(minimum_edges <= maximum_edges && (!maximum_vertices || minimum_vertices <= *maximum_vertices),
          "Minimum pattern bounds must not exceed maximum bounds");
  const auto semantics=choice(args,"label_semantics","vertex_and_edge_type",{"unlabeled","vertex_type","edge_type","vertex_and_edge_type"}),
             loops=choice(args,"self_loops","reject",{"reject","drop"}),
             parallel=choice(args,"parallel_edges","reject",{"reject","collapse"});
  const bool include_ids=boolean(args,"include_supporting_graph_ids",false);
  const std::string vf=(semantics=="vertex_type" || semantics=="vertex_and_edge_type") ? "type" : "",
                    ef=(semantics=="edge_type" || semantics=="vertex_and_edge_type") ? "type" : "";
  if (collection.size()>INT32_MAX) throw Failure("unsupported_input","gBolt requires INT32_MAX transaction count");
  const auto built=frequent_collection_view(input,work);
  const auto& views=std::get<CollectionView>(built->view);
  std::vector<json::value> vertex_labels, edge_labels;
  std::map<std::string,int> vertex_codes, edge_codes;
  auto encode=[&](const json::value& value, auto& values, auto& codes) {
    const auto key=json::serialize(value);
    auto [it,inserted]=codes.emplace(key,values.size());
    if(inserted) values.push_back(value);
    return it->second;
  };
  std::ostringstream encoded;
  std::vector<std::string> transaction_ids;
  for(std::size_t member=0;member<collection.size();++member) {
    const auto& graph=collection[views.member_indices[member]];
    if(graph.directed()) throw Failure("unsupported_input","gBolt requires undirected transactions");
    const auto host=frequent_member_input(graph,views.members[member],vf,ef,loops,parallel,work);
    if(host.labels.size()>INT32_MAX || host.edges.size()>INT32_MAX)
      throw Failure("unsupported_input","gBolt requires INT32_MAX vertices/edges per transaction");
    transaction_ids.push_back(graph.canonical().graph.id);
    encoded << "t # " << member << '\n';
    for(std::size_t i=0;i<host.labels.size();++i) {
      work.tick(); encoded << "v " << i << ' ' << encode(host.labels[i],vertex_labels,vertex_codes) << '\n';
    }
    for(const auto& edge:host.edges) {
      work.tick(); encoded << "e " << edge.u << ' ' << edge.v << ' ' << encode(edge.label,edge_labels,edge_codes) << '\n';
    }
  }
  // Upstream truncates its support count. Request a safely lower threshold,
  // then apply the existing exact decimal-rational contract to returned support.
  std::size_t required=1;
  const Exact threshold=support*collection.size();
  required=threshold.convert_to<std::size_t>();
  if(Exact(required)<threshold) ++required;
  const auto raw=gbolt_call(encoded.str(),(static_cast<double>(required)-.25)/collection.size(),work);
  struct Record { json::object graph; std::vector<std::string> ids; };
  std::map<std::string,Record> records;
  FrequentInput pattern{false,vf,ef,{},{}};
  std::vector<std::string> ids;
  std::set<std::size_t> support_indices;
  std::size_t count=0;
  bool active=false, saw_ids=false;
  auto save=[&] {
    if(!active) return;
    if(!saw_ids || count!=ids.size() || count==0 || count>collection.size() || pattern.labels.empty())
      throw Failure("backend_failure","Invalid gBolt support or empty pattern");
    const auto n=pattern.labels.size(),m=pattern.edges.size();
    if(Exact(count)<threshold || n<minimum_vertices || (maximum_vertices && n>*maximum_vertices) || m<minimum_edges || m>maximum_edges) return;
    Vertices vertices(n),edges(m); std::iota(vertices.begin(),vertices.end(),0);std::iota(edges.begin(),edges.end(),0);
    const auto canonical=canonical_pattern(pattern,vertices,edges,work);
    std::sort(ids.begin(),ids.end());
    if(!records.emplace(canonical.key,Record{canonical.graph,ids}).second)
      throw Failure("backend_failure","gBolt returned duplicate canonical patterns");
  };
  std::istringstream lines(raw); std::string line;
  while(std::getline(lines,line)) {
    work.tick(); if(line.empty()) continue;
    std::istringstream stream(line); std::string type;stream>>type;
    if(type=="t") {
      save(); pattern.labels.clear();pattern.edges.clear();ids.clear();support_indices.clear();saw_ids=false;
      std::string hash,star;std::size_t serial;
      if(!(stream>>hash>>serial>>star>>count) || hash!="#" || star!="*")
        throw Failure("backend_failure","Invalid gBolt pattern header");
      active=true;
    } else if(type=="v") {
      std::size_t vertex,label;
      if(!active || !(stream>>vertex>>label) || vertex!=pattern.labels.size() || label>=vertex_labels.size())
        throw Failure("backend_failure","Invalid gBolt vertex label");
      pattern.labels.push_back(vertex_labels[label]);
    } else if(type=="e") {
      std::size_t u,v,label;
      if(!active || !(stream>>u>>v>>label) || u>=pattern.labels.size() || v>=pattern.labels.size() || u==v || label>=edge_labels.size())
        throw Failure("backend_failure","Invalid gBolt edge");
      if(u>v) std::swap(u,v);
      for(const auto& edge:pattern.edges) if(edge.u==u && edge.v==v)
        throw Failure("backend_failure","Duplicate gBolt edge");
      pattern.edges.push_back({static_cast<VertexIndex>(u),static_cast<VertexIndex>(v),edge_labels[label]});
    } else if(type=="x:") {
      if(!active || saw_ids) throw Failure("backend_failure","Repeated gBolt supporting IDs");
      saw_ids=true;std::size_t id;
      while(stream>>id) {
        if(id>=transaction_ids.size() || !support_indices.insert(id).second)
          throw Failure("backend_failure","Invalid gBolt supporting transaction");
        ids.push_back(transaction_ids[id]);
      }
      if(!stream.eof()) throw Failure("backend_failure","Malformed gBolt supporting IDs");
    } else throw Failure("backend_failure","Unexpected gBolt output line");
    std::string extra;
    if(stream>>extra) throw Failure("backend_failure","Trailing gBolt output data");
  }
  save();
  json::array patterns;std::uint64_t materialized=0;
  for(const auto& [key,record]:records) {
    const auto n=record.graph.at("vertices").as_array().size(),m=record.graph.at("edges").as_array().size();
    json::object row{{"pattern_id",record.graph.at("graph").as_object().at("id")},{"pattern",record.graph},
      {"vertex_count",n},{"edge_count",m},{"support_graph_count",record.ids.size()},
      {"support_fraction",display_number(Exact(record.ids.size())/collection.size())}};
    if(include_ids) { json::array values;for(const auto& id:record.ids)values.push_back(json::value(id));row["supporting_graph_ids"]=values;materialized+=values.size(); }
    materialized+=1+n+m;work.output(materialized);patterns.push_back(row);
  }
  auto result=output({{"minimum_support_fraction",args.at("minimum_support_fraction")},{"minimum_edges",minimum_edges},
    {"maximum_edges",maximum_edges},{"minimum_vertices",minimum_vertices},{"maximum_vertices",maximum_vertices ? json::value(*maximum_vertices):json::value(nullptr)},
    {"induced",false},{"connected_only",true},{"label_semantics",semantics},{"self_loops",loops},{"parallel_edges",parallel},{"include_supporting_graph_ids",include_ids}},
    {{"patterns",patterns},{"complete",true},{"frequent_pattern_count",patterns.size()},{"transaction_count",collection.size()}},
    {{"patterns",result_port("pattern_collection",patterns)},{"count",result_port("scalar",patterns.size())}});
  result["diagnostics"]=json::object{{"support","transaction_presence"},{"canonicalization","native-lexicographic-v1"},
    {"pattern_vertex_namespace","local to each canonical pattern"},{"threshold_comparison","exact decimal rational"},
    {"algorithm","unchanged upstream gSpan; connected non-induced patterns"}};
  return result;
}
}
