#include <algorithm>
#include <cmath>
#include <limits>
#include <map>
#include <set>
#include "exact_number.hpp"
#include "internal.hpp"
#include "family_util.hpp"

namespace graphmine::runtime {
namespace {
std::string option(const json::object& p,const char* key,const char* initial) {return p.contains(key)?string(p.at(key),key):initial;}
void supported(bool value,const char* message) {if(!value)throw Failure("unsupported_input",message);}
json::object output(const json::object& args,json::object data,json::object ports,const char* quality="numerical") {
 return {{"parameters",args},{"result",std::move(data)},{"ports",std::move(ports)},{"complete",true},{"quality",quality},
  {"diagnostics",{{"execution","isolated native NetworKit worker"},{"upstream_threads",1},{"arithmetic","float64"}}}};
}
json::array score_rows(const Graph& graph,const json::array& values,double factor=1.) {
 require(values.size()==graph.vertex_count(),"Incomplete upstream score vector");json::array rows;
 for(VertexIndex v=0;v<values.size();++v)rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"score",number(values[v],"score")*factor}});
 return rows;
}
struct GroundedInverse {
  std::vector<std::vector<Exact>> entries;
  Exact norm, residual;
};

GroundedInverse check_grounded_inverse(const WeightedGraph& input, const json::object& response, Work& work) {
  const auto n = input.rows.size();
  const auto& columns = response.at("potentials").as_array();
  const auto ground = n - 1;
  require(columns.size() == ground, "Incomplete NetworKit voltage columns");
  // With the last node grounded, each column of the inverse is the
  // corresponding voltage minus the voltage at ground. Pad with zeros.
  std::vector<std::vector<Exact>> inverse(n, std::vector<Exact>(n));
  for (std::size_t j = 0; j < ground; ++j) {
    const auto& column = columns[j].as_array();
    require(column.size() == n, "Incomplete NetworKit voltage column");
    const Exact gauge(number(column[ground], "ground potential"));
    for (std::size_t i = 0; i < ground; ++i)
      inverse[i][j] = Exact(number(column[i], "potential")) - gauge;
  }

  Exact norm = 0, residual = 0;
  for (std::size_t i = 0; i < ground; ++i) {
    Exact row = 0;
    for (std::size_t j = 0; j < ground; ++j) row += abs(inverse[i][j]);
    norm = std::max(norm, row);
  }
  for (std::size_t i = 0; i < ground; ++i) {
    work.tick(0);
    Exact row = 0;
    for (std::size_t j = 0; j < ground; ++j) {
      Exact diff = i == j ? 1 : 0;
      for (const auto& e : input.rows[i])
        diff -= Exact(e.weight) * (inverse[i][j] - inverse[e.target][j]);
      row += abs(diff);
    }
    residual = std::max(residual, row);
  }
  // If r = ||I-AY||_inf < 1 then ||X-Y||_inf <= ||Y||_inf r/(1-r).
  if (residual >= 1)
    throw Failure("correctness_mismatch", "NetworKit grounded inverse residual too large");
  return {std::move(inverse), norm, residual};
}

// Validate the incident-current totals returned by the upstream incidence
// products and include both the LAMG error and final rounding in the bound.
json::object electrical_betweenness(const Graph& graph, const WeightedGraph& input,
                                    const std::string& mode, bool normalized, Work& work) {
  const auto n = input.rows.size();
  const auto pairs = (n - 1) * (n - 2) / 2;
  work.output(n);
  work.tick_product({n, n, n});
  const auto response = networkit_call(input, true, "current_flow", {}, work);
  const auto& values = response.at("throughflow").as_array();
  require(values.size() == n, "Incomplete NetworKit current vector");
  const auto certificate = check_grounded_inverse(input, response, work);
  const auto& inverse = certificate.entries;
  const auto& residual = certificate.residual;
  // R = I - AY is the missed current injection for each grounded column.
  // For a unit injection, incoming and outgoing current at a vertex are
  // each <= 1 by the cuts just above and below its potential. Thus the
  // error in half the absolute incident sum for pair s,t is bounded by
  // sum_i |R[i,s] - R[i,t]|. Each column occurs in <= n-2 non-endpoint
  // pairs, and each of the n-1 residual row sums is <= ||R||_infinity.
  const Exact current_error = (n - 1) * (n - 2) * residual;
  std::vector<Exact> reference(n);
  for (std::size_t v = 0; v < n; ++v) {
    for (const auto& e : input.rows[v]) {
      const auto w = e.target;
      const Exact conductance(e.weight);
      if (v >= w) continue;
      work.tick_product({n, n});
      std::vector<Exact> drop(n);
      for (std::size_t i = 0; i < n; ++i) drop[i] = inverse[v][i] - inverse[w][i];
      for (std::size_t s = 0; s < n; ++s) {
        for (std::size_t t = s + 1; t < n; ++t) {
          const Exact half = conductance * abs(drop[s] - drop[t]) / 2;
          if (v != s && v != t) reference[v] += half;
          if (w != s && w != t) reference[w] += half;
        }
      }
    }
  }
  const Exact divisor = normalized ? pairs : 1;
  double maximum_bound = 0;
  json::array rows;
  for (VertexIndex v = 0; v < n; ++v) {
    const double value = number(values[v], "current") / (normalized ? pairs : 1);
    if (!std::isfinite(value) || value < 0)
      throw Failure("correctness_mismatch", "Invalid current-flow betweenness");
    const Exact bound = current_error / divisor +
                        abs(Exact(value) - reference[v] / divisor);
    if (bound * 1000000 > 1)
      throw Failure("correctness_mismatch", "NetworKit current-flow error certificate exceeds 1e-6");
    double limit = bound.convert_to<double>();
    if (Exact(limit) < bound) limit = std::nextafter(limit, std::numeric_limits<double>::infinity());
    maximum_bound = std::max(maximum_bound, limit);
    rows.push_back(json::object{{"vertex", id_json(graph.external_id(v))}, {"score", value}});
  }
  auto port = result_port("vertex_scores", rows);
  port["score_field"] = "score";
  auto out = output({{"mode", "betweenness"}, {"normalized", normalized}, {"weight_mode", mode}},
                    {{"scores", rows}}, {{"scores", port}});
  auto& diag = out["diagnostics"].as_object();
  diag["solver"] = "NetworKit::Lamg<CSRMatrix>::solve";
  diag["statistic"] = "half absolute incident currents, internal vertices only";
  diag["incidence"] = "NetworKit::CSRMatrix::incidenceMatrix and mTvMultiply";
  diag["voltage_solves"] = n - 1;
  diag["pair_count"] = n * (n - 1) / 2;
  diag["normalization_divisor"] = normalized ? pairs : 1;
  diag["grounded_inverse_residual_inf"] = residual.convert_to<double>();
  diag["absolute_error_bound"] = maximum_bound;
  diag["arithmetic"] = "NetworKit float64 voltages and currents, rational error certificate";
  return out;
}

// Average the pairwise commute times under stationary endpoint probabilities.
// The unchanged NetworKit solver supplies all voltage columns.
json::object kemeny_statistic(const WeightedGraph& input, Work& work) {
  const auto n = input.rows.size();
  work.tick_product({n, n, n});
  std::vector<Exact> degree(n);
  Exact volume = 0;
  for (std::size_t i = 0; i < n; ++i) {
    for (const auto& edge : input.rows[i]) degree[i] += Exact(edge.weight);
    require(degree[i] > 0, "Kemeny requires positive weighted degrees");
    volume += degree[i];
  }
  const auto response = networkit_call(input, true, "kemeny_resistance", {}, work);
  const auto [inverse, norm, residual] = check_grounded_inverse(input, response, work);
  const auto ground = n - 1;
  Exact statistic = 0, scale = 0;
  for (std::size_t i = 0; i < ground; ++i) {
    for (std::size_t j = i + 1; j < n; ++j) {
      const Exact resistance = inverse[i][i] + inverse[j][j] - inverse[i][j] - inverse[j][i];
      if (resistance <= 0)
        throw Failure("correctness_mismatch", "Nonpositive NetworKit resistance");
      statistic += degree[i] * degree[j] * resistance;
      scale += degree[i] * degree[j];
    }
  }
  statistic /= volume;
  // Each resistance uses at most four signed entries of the inverse.
  // Include final rounding into the output scalar in the error budget.
  const double value = statistic.convert_to<double>();
  if (!std::isfinite(value)) throw Failure("correctness_mismatch", "Nonfinite Kemeny statistic");
  const Exact bound = 4 * scale * norm * residual / ((1 - residual) * volume) +
                      abs(Exact(value) - statistic);
  if (bound * 1000000 > 1)
    throw Failure("correctness_mismatch", "NetworKit Kemeny error certificate exceeds 1e-6");
  double limit = bound.convert_to<double>();
  if (Exact(limit) < bound) limit = std::nextafter(limit, std::numeric_limits<double>::infinity());
  auto out = output({{"mode", "kemeny"}, {"pairs", nullptr}}, {{"value", value}},
                    {{"value", result_port("scalar", value)}});
  auto& diagnostics = out["diagnostics"].as_object();
  diagnostics["solver"] = "NetworKit::Lamg<CSRMatrix>::solve";
  diagnostics["normalization"] = "stationary weighted mean of unordered pair commute times";
  diagnostics["pair_count"] = n * (n - 1) / 2;
  diagnostics["voltage_solves"] = ground;
  diagnostics["grounded_inverse_residual_inf"] = residual.convert_to<double>();
  diagnostics["absolute_error_bound"] = limit;
  diagnostics["arithmetic"] = "original LAMG float64, exact rational reduction and residual, float64 output";
  return out;
}
}
json::object networkit_remaining(const std::string& problem,const Graph& graph,const json::object& args,const std::string& backend,Work& work) {
 const auto n=graph.vertex_count();
 supported(n<=4096 && graph.canonical().edges.size()<=100000,"NetworKit remaining profiles allow at most4096 vertices and100000 input edges");
 if(problem=="single-source-shortest-paths") {
  fields(args,{"source","cutoff","return_predecessors","weight_policy"},{"source"});
  supported(n<=2048,"Repeated upstream point queries allow at most2048 vertices");
  supported(option(args,"weight_policy","nonnegative")=="nonnegative","NetworKit point queries require positive integral lengths");
  const auto source=graph.dense_index(external_id(args.at("source")));
  auto input=weighted_graph(graph,true,true,"min","outgoing",work);
  for(const auto& row:input.rows)for(const auto& arc:row)supported(arc.weight>=1 && arc.weight<=1000000 && std::floor(arc.weight)==arc.weight,"Point queries require integral lengths in[1,1000000]");
  work.tick_product({n,n});work.output(n);
  const auto response=networkit_call(input,true,backend=="networkit-astar"?"astar":"bidirectional",{{"source",source}},work);
  const auto& distances=response.at("distances").as_array();const auto& previous=response.at("predecessors").as_array();
  require(distances.size()==n && previous.size()==n,"Incomplete point-query result");
  const bool predecessors=boolean(args,"return_predecessors",true);
  std::optional<Exact> cutoff;
  if(args.contains("cutoff")&&!args.at("cutoff").is_null()){cutoff=exact_number(args.at("cutoff"),"cutoff");require(*cutoff>=0,"cutoff must be nonnegative");}
  json::array rows;
  for(VertexIndex v=0;v<n;++v) {
   json::object row{{"vertex",id_json(graph.external_id(v))},{"distance",nullptr}};
   bool kept=!distances[v].is_null();
   if(kept) {const double d=number(distances[v],"distance");require(d>=0 && d<=2048000000. && std::floor(d)==d,"Invalid integral distance");const Exact value(d);if(cutoff && value>*cutoff)kept=false;else exact_field(row,"distance",value);}
   if(predecessors){row["predecessor"]=nullptr;if(kept&&!previous[v].is_null()){const auto pred=uint(previous[v],"predecessor");require(pred<n,"Invalid predecessor");row["predecessor"]=id_json(graph.external_id(pred));}}
   rows.push_back(std::move(row));
  }
  auto port=result_port("vertex_scores",rows);port["score_field"]="distance";port["exact_score_field"]="distance_exact";
  auto result=output(args,{{"distances",rows}},{{"distances",port}},"exact");
  result.at("diagnostics").as_object()["solver"]=backend=="networkit-astar"?"AStar with zero admissible heuristic, once per target":"BidirectionalDijkstra, once per target";
  result.at("diagnostics").as_object()["arithmetic"]="bounded positive integral costs represented exactly in binary64";return result;
 }
 if (problem == "current-flow-centrality" && backend == "networkit-current-flow") {
  fields(args, {"mode", "normalized", "weight_mode"});
  supported(!graph.directed() && n >= 3 && n <= 32 && graph.edge_count() <= 8192 &&
            option(args, "mode", "betweenness") == "betweenness",
            "NetworKit current-flow betweenness needs 3..32 undirected vertices and at most 8192 edges");
  const auto mode = option(args, "weight_mode", "unweighted");
  require(mode == "unweighted" || mode == "edge_weight", "Unknown current-flow weight mode");
  if (mode == "edge_weight") {
    for (const auto& edge : graph.canonical().edges) {
      work.tick();
      if (edge.source != edge.target && edge.weight)
        require(*edge.weight > 0, "Current flow requires positive conductances");
    }
  }
  // The shared view checks nonnegativity before dropping loops. Validate
  // retained records above instead, then check every merged conductance.
  auto input = weighted_graph(graph, mode == "edge_weight", false, "sum", "outgoing", work);
  for (const auto& row : input.rows)
    for (const auto& arc : row)
      supported(arc.weight >= 1e-6 && arc.weight <= 1e6, "Conductances must be in [1e-6,1e6]");
  return electrical_betweenness(graph, input, mode, boolean(args, "normalized", true), work);
 }
 if(problem=="resistance-distance" || problem=="current-flow-centrality") {
  const bool closeness=problem=="current-flow-centrality";
  if(closeness)fields(args,{"mode","normalized","weight_mode"});else fields(args,{"mode","pairs"});
  supported(!graph.directed() && n>= (closeness?3u:2u) && n<=256,"Electrical profiles require2..256 connected undirected vertices (closeness>=3)");
  const bool kemeny = backend == "networkit-kemeny";
  if (kemeny) {
    supported(!closeness && n <= 32 && option(args, "mode", "") == "kemeny" &&
              (!args.contains("pairs") || args.at("pairs").is_null()),
              "networkit-kemeny requires mode=kemeny, no pairs and 2..32 vertices");
    for (const auto& edge : graph.canonical().edges) {
      work.tick();
      if (edge.source != edge.target && edge.weight)
        require(*edge.weight > 0, "Kemeny requires positive conductances");
    }
  } else {
    supported(option(args, "mode", closeness ? "betweenness" : "resistance") ==
                  (closeness ? "closeness" : "resistance"),
              "Choose networkit-kemeny for the Kemeny statistic. For current-flow betweenness choose networkit-current-flow.");
  }
  const auto mode=option(args,"weight_mode","unweighted");require(mode=="unweighted"||mode=="edge_weight","Invalid weight_mode");
  auto input=weighted_graph(graph,!closeness||mode=="edge_weight",true,"sum","outgoing",work);
  for(const auto& row:input.rows)for(const auto& arc:row)supported(arc.weight>=1e-6&&arc.weight<=1e6,"Conductances must be in[1e-6,1e6]");
  if (kemeny) {
    work.output(1);
    return kemeny_statistic(input, work);
  }
  json::array pairs;
  if(closeness || !args.contains("pairs") || args.at("pairs").is_null()) {
   work.output(n*(n-1)/2);
   for(VertexIndex u=0;u<n;++u)for(VertexIndex v=u+1;v<n;++v)pairs.push_back(json::array{u,v});
  } else {
   require(args.at("pairs").is_array(),"pairs must be an array");supported(args.at("pairs").as_array().size()<=65536,"At most65536 resistance pairs");work.output(args.at("pairs").as_array().size());
   for(const auto& pair:args.at("pairs").as_array()){require(pair.is_array()&&pair.as_array().size()==2,"Each pair needs two vertex IDs");pairs.push_back(json::array{graph.dense_index(external_id(pair.as_array()[0])),graph.dense_index(external_id(pair.as_array()[1]))});}
  }
  work.tick_product({n,static_cast<std::uint64_t>(pairs.size())});
  const auto response=networkit_call(input,true,"resistance",{{"pairs",pairs}},work);const auto& values=response.at("values").as_array();require(values.size()==pairs.size(),"Incomplete resistance values");
  json::array rows;std::vector<double> totals(n,0.);
  for(std::size_t i=0;i<pairs.size();++i){const auto u=uint(pairs[i].as_array()[0],"source"),v=uint(pairs[i].as_array()[1],"target");const auto value=number(values[i],"resistance");require(value>=0,"Negative resistance");totals[u]+=value;totals[v]+=value;rows.push_back(json::object{{"source",id_json(graph.external_id(u))},{"target",id_json(graph.external_id(v))},{"resistance",value}});}
  json::object result;
  if(closeness){rows.clear();for(VertexIndex v=0;v<n;++v){require(totals[v]>0,"Invalid resistance sum");rows.push_back(json::object{{"vertex",id_json(graph.external_id(v))},{"score",1./totals[v]}});}auto port=result_port("vertex_scores",rows);port["score_field"]="score";result=output(args,{{"scores",rows}},{{"scores",port}});}
  else result=output(args,{{"pairs",rows}},{{"pairs",result_port("table",rows)}});
  result.at("diagnostics").as_object()["solver"]="Original CommuteTimeDistance.runSinglePair; resistance=distance^2/weighted_volume; upstream fixed LAMG tolerance1e-5";return result;
 }
 if(problem=="effective-diameter") {
  fields(args,{"ratio","sketches","extra_bits","seed","method"});
  supported(option(args,"method","anf")=="anf","NetworKit effective diameter requires method=anf");
  supported(!graph.directed() && n>=2,"ANF requires at least two connected undirected vertices");
  const double ratio=args.contains("ratio")?number(args.at("ratio"),"ratio"):.9;
  const auto k=args.contains("sketches")?uint(args.at("sketches"),"sketches"):64,r=args.contains("extra_bits")?uint(args.at("extra_bits"),"extra_bits"):7,seed=args.contains("seed")?uint(args.at("seed"),"seed"):0;
  require(ratio>0&&ratio<=1&&k>=1&&k<=256&&r>=1&&r<=16,"Invalid ANF ratio/sketch/bit parameters");
  supported(std::ceil(std::log2(static_cast<double>(n)))+r<=31,"ANF bitmask must fit31 bits");work.tick_product({n,k});work.output(1);
  auto input=weighted_graph(graph,false,true,"min","outgoing",work);
  const auto response=networkit_call(input,false,"effective_diameter",{{"ratio",ratio},{"sketches",k},{"extra_bits",r},{"seed",seed}},work);
  const auto value=response.at("value");auto result=output(args,{{"value",value}},{{"value",result_port("scalar",value)}},"approximate");
  result.at("diagnostics").as_object()["method"]="Original Palmer-Gibbons-Faloutsos ANF per-node radius average; not HyperANF or an exact pair-distance quantile";return result;
 }
 if(problem=="seeded-local-community") {
  fields(args,{"seeds","maximum_volume","method_parameters","solution_quality"},{"seeds"});supported(!graph.directed(),"Nibble requires undirected input");
  supported(option(args,"solution_quality","heuristic")=="heuristic","Nibble is heuristic");supported(!args.contains("maximum_volume")||args.at("maximum_volume").is_null(),"Upstream Nibble has no maximum_volume parameter");
  const auto p=args.contains("method_parameters")?args.at("method_parameters").as_object():json::object{};fields(p,{"method","alpha","epsilon"});supported(option(p,"method","")=="networkit_pagerank_nibble","Select explicit method_parameters.method=networkit_pagerank_nibble");
  const double alpha=p.contains("alpha")?number(p.at("alpha"),"alpha"):.15,epsilon=p.contains("epsilon")?number(p.at("epsilon"),"epsilon"):1e-4;require(alpha>0&&alpha<1&&epsilon>=1e-8&&epsilon<=1,"Nibble requires0<alpha<1 and1e-8<=epsilon<=1");
  auto input=weighted_graph(graph,true,true,"sum","outgoing",work);for(const auto& e:graph.canonical().edges)supported(e.source!=e.target,"Nibble rejects self-loops");
  for(const auto& row:input.rows){supported(!row.empty(),"Nibble excludes isolated vertices");for(const auto& arc:row)supported(arc.weight==1,"Nibble supports simple unit-weight topology only");}
  std::set<VertexIndex> seeds;for(const auto& x:args.at("seeds").as_array())seeds.insert(graph.dense_index(external_id(x)));require(!seeds.empty(),"seeds must be nonempty");json::array dense;for(auto v:seeds)dense.push_back(v);work.output(n);
  const auto response=networkit_call(input,false,"nibble",{{"seeds",dense},{"alpha",alpha},{"epsilon",epsilon}},work);std::set<VertexIndex> chosen;json::array selected;
  for(const auto& x:response.at("vertices").as_array()){const auto v=uint(x,"selected vertex");require(v<n,"Invalid selected vertex");chosen.insert(v);selected.push_back(id_json(graph.external_id(v)));}
  for(auto v:seeds)supported(chosen.count(v),"Original Nibble returned a set without every required seed; no replacement solver is used");
  double volume=0,total=0,cut=0;for(VertexIndex u=0;u<n;++u)for(const auto& arc:input.rows[u]){++total;if(chosen.count(u)){++volume;if(!chosen.count(arc.target))++cut;}}
  const double denominator=std::min(volume,total-volume);require(denominator>0,"Nibble returned no nontrivial conductance set");
  auto result=output(args,{{"vertices",selected},{"volume",volume},{"cut_weight",cut},{"conductance",cut/denominator},{"optimal",false}},{{"vertices",result_port("vertex_set",selected)}},"heuristic");result.at("diagnostics").as_object()["method"]="Unchanged ApproximatePageRank push and PageRankNibble sweep; required seeds checked after upstream return";return result;
 }
 if(problem=="dynamic-graph-updates") {
  fields(args,{"mode","updates"},{"updates"});const auto mode=option(args,"mode","connected_components");require(mode=="connected_components"||mode=="weakly_connected_components"||mode=="betweenness","Unknown dynamic mode");
  supported(n>=1&&n<=256,"Dynamic profiles allow1..256 vertices");supported(mode=="weakly_connected_components"||!graph.directed(),"This dynamic mode requires undirected input");
  const auto& events=args.at("updates").as_array();supported(events.size()<=256 && n*(events.size()+1)<=65536,"Dynamic snapshot output exceeds65536 vertex observations");
  auto input=weighted_graph(graph,false,true,"min","outgoing",work);json::array updates;
  for(const auto& raw:events){const auto& e=raw.as_object();fields(e,{"operation","source","target"},{"operation","source","target"});const auto op=string(e.at("operation"),"operation");require(op=="insert"||op=="delete","Unknown edge update");supported(mode!="betweenness"||op=="insert","Dynamic betweenness supports insertions only");auto u=graph.dense_index(external_id(e.at("source"))),v=graph.dense_index(external_id(e.at("target")));require(u!=v,"Dynamic updates reject loops");updates.push_back(json::object{{"operation",op},{"source",u},{"target",v}});}
  work.output(n*(events.size()+1));work.tick_product({n,n});const auto response=networkit_call(input,false,mode=="betweenness"?"dynamic_betweenness":"dynamic_components",{{"updates",updates}},work);json::array states;
  for(const auto& raw:response.at("states").as_array()) {const auto& state=raw.as_object();json::object row{{"step",states.size()}};
   if(mode=="betweenness")row["scores"]=score_rows(graph,state.at("scores").as_array(),.5);
   else {const auto& assignment=state.at("assignment").as_array();require(assignment.size()==n,"Incomplete dynamic partition");std::map<std::uint64_t,json::array> groups;for(VertexIndex v=0;v<n;++v)groups[uint(assignment[v],"component")].push_back(id_json(graph.external_id(v)));json::array rows;for(auto& [label,ids]:groups)rows.push_back(json::object{{"group",rows.size()},{"vertices",std::move(ids)}});row["groups"]=std::move(rows);}
   states.push_back(std::move(row));
  }
  require(states.size()==events.size()+1,"Incomplete dynamic snapshots");auto result=output(args,{{"states",states}},{{"states",result_port("table",states)}},mode=="betweenness"?"numerical":"exact");result.at("diagnostics").as_object()["updates"]="One original run then original update after each ordered edge edit; no static recomputation";return result;
 }
 if (problem == "graph-generators") {
  fields(args, {"model", "n", "probability", "attachment_edges", "directed", "seed", "tau1", "tau2",
                "mixing", "average_degree", "min_community", "max_iterations", "rmat_edge_factor",
                "rmat_probabilities", "rmat_scramble", "rmat_edge_policy", "gnm_edges"}, {"n"});
  require(!args.contains("gnm_edges") || args.at("gnm_edges").is_null(), "gnm_edges requires fixed-edge generation");
  const auto size = uint(args.at("n"), "n");
  const auto model = option(args, "model", "erdos_renyi");
  const auto seed = args.contains("seed") ? uint(args.at("seed"), "seed") : 0;
  const bool directed = boolean(args, "directed", false);
  const auto m = args.contains("attachment_edges") ? uint(args.at("attachment_edges"), "attachment_edges") : 1;
  const auto param = [&](const char* key, double fallback) {
    return args.contains(key) ? number(args.at(key), key) : fallback;
  };
  const auto probability = param("probability", .1);
  const auto factor = args.contains("rmat_edge_factor") ? uint(args.at("rmat_edge_factor"), "rmat_edge_factor") : 16;
  const bool scramble = boolean(args, "rmat_scramble", true);
  const auto policy = option(args, "rmat_edge_policy", "simple");
  const json::array standard{.57, .19, .19, .05};
  const auto& quadrants = args.contains("rmat_probabilities") ? args.at("rmat_probabilities").as_array() : standard;
  const bool rmat = model == "rmat", lfr = model == "lfr";
  const bool preserve = rmat && policy == "preserve";
  supported(size <= 256, "Generator allows at most 256 vertices");
  require(model == "erdos_renyi" || model == "barabasi_albert" || rmat || lfr, "Unknown graph generator");
  require(probability >= 0 && probability <= 1, "probability must be in [0,1]");
  supported(model != "barabasi_albert" || (!directed && m >= 1 && m < size),
            "BA requires undirected input and 1 <= attachment_edges < n");
  supported(rmat || (factor == 16 && scramble && policy == "simple" && quadrants == standard),
            "R-MAT controls require model=rmat");
  std::string operation = "generator";
  json::object params{{"model", model}, {"probability", probability}, {"attachment_edges", m},
                      {"directed", directed}, {"seed", seed}};
  const auto minimum = args.contains("min_community") ? uint(args.at("min_community"), "min_community") : 20;
  const auto avg = param("average_degree", 5), mixing = param("mixing", .1);
  const auto tau1 = param("tau1", 3), tau2 = param("tau2", 1.5);
  if (rmat || lfr) {
    supported(!directed && probability == .1 && m == 1 && param("max_iterations", 500) == 500,
              "NetworKit R-MAT and LFR require undirected input and default unrelated generator controls");
  }
  if (rmat) {
    supported(size >= 2 && (size & (size - 1)) == 0 && factor >= 1 && factor <= 65536 / size,
              "R-MAT requires a power of two from 2 to 256 and at most 65536 draws");
    supported(!scramble, "NetworKit R-MAT requires rmat_scramble=false");
    require(policy == "simple" || preserve, "Unknown R-MAT edge policy");
    supported(minimum == 20 && avg == 5 && mixing == .1 && tau1 == 3 && tau2 == 1.5,
              "R-MAT requires default LFR controls");
    require(quadrants.size() == 4, "R-MAT requires four probabilities");
    double total = 0;
    for (const auto& q : quadrants) {
      const auto value = number(q, "probability");
      require(value > 0 && value < 1, "NetworKit R-MAT requires positive quadrant probabilities");
      total += value;
    }
    require(std::abs(total - 1.) <= 1e-12, "R-MAT probabilities must sum to one");
    unsigned scale = 0;
    for (auto count = size; count > 1; count >>= 1) ++scale;
    params["scale"] = scale;
    params["factor"] = factor;
    params["quadrants"] = quadrants;
    operation = "rmat_draws";
  } else if (lfr) {
    supported(size >= 32 && minimum >= 8 && minimum <= size / 2 &&
              avg >= 3 && avg <= minimum - 2 && avg == std::trunc(avg),
              "LFR needs 32..256 vertices, 8 <= min_community <= n/2, and integer average_degree in [3,min_community-2]");
    supported(tau1 >= 2 && tau1 <= 5 && tau2 >= 1.1 && tau2 <= 5 && mixing >= 0 && mixing <= 1,
              "LFR requires tau1 in [2,5], tau2 in [1.1,5] and mixing in [0,1]");
    params["min_community"] = minimum;
    params["average_degree"] = static_cast<std::uint64_t>(avg);
    params["tau1"] = tau1;
    params["tau2"] = tau2;
    params["mixing"] = mixing;
    operation = "lfr";
  }
  work.tick_product({size, rmat ? factor : size});
  WeightedGraph empty{std::vector<std::vector<Arc>>(size), directed};
  const auto response = networkit_call(empty, false, operation, params, work);
  json::array vertices, edges;
  for (std::uint64_t v = 0; v < size; ++v) vertices.push_back(json::object{{"id", v}});
  std::set<std::pair<std::uint64_t, std::uint64_t>> seen;
  std::uint64_t draws = 0;
  const auto& items = response.at(rmat ? "counts" : "edges").as_array();
  for (const auto& raw : items) {
    auto u = uint(raw.as_array().at(0), "source"), v = uint(raw.as_array().at(1), "target");
    require(u < size && v < size && (rmat || u != v), "Invalid generated edge");
    if (!directed && v < u) std::swap(u, v);
    require(seen.insert({u, v}).second, "Duplicate generated pair");
    const auto count = rmat ? uint(raw.as_array().at(2), "multiplicity") : 1;
    require(count && (!rmat || count <= size * factor - draws), "Invalid R-MAT multiplicity");
    draws += count;
    if (u == v && !preserve) continue;
    for (std::uint64_t i = 0; i < (preserve ? count : 1); ++i) {
      work.tick();
      edges.push_back(json::object{{"id", edges.size()}, {"source", u}, {"target", v}});
    }
  }
  require(!rmat || draws == size * factor, "R-MAT draw count mismatch");
  work.output(size + edges.size());
  json::object generated{{"graph", {{"id", "networkit-generated"}, {"directed", directed},
                                    {"allows_self_loops", preserve}, {"allows_parallel_edges", preserve}}},
                         {"vertices", vertices}, {"edges", edges}};
  json::object data{{"graph", generated}}, ports{{"graph", result_port("graph", generated)}};
  if (lfr) {
    const auto& assignment = response.at("assignment").as_array();
    require(assignment.size() == size, "LFR omitted vertices");
    std::map<std::uint64_t, json::array> groups;
    for (std::uint64_t v = 0; v < size; ++v) {
      const auto label = uint(assignment[v], "community");
      require(label < size, "Invalid LFR label");
      groups[label].push_back(v);
    }
    json::array rows;
    for (const auto& [label, members] : groups) {
      require(members.size() >= minimum, "LFR produced an undersized community");
      rows.push_back(json::object{{"group", label}, {"vertices", members}});
    }
    work.output(size + rows.size());
    data["groups"] = rows;
    ports["groups"] = result_port("vertex_groups", rows);
  }
  auto result = output(args, data, ports, "exact");
  auto& diag = result.at("diagnostics").as_object();
  if (rmat) {
    diag["solver"] = "NetworKit::RmatGenerator";
    diag["draws"] = draws;
    diag["order"] = "Undirected draws grouped by endpoint pair";
  } else if (lfr) {
    diag["solver"] = "NetworKit::LFRGenerator";
    diag["degree_sequence_max"] = minimum - 1;
    diag["community_draw_max"] = size / 2;
    diag["parameters"] = "Requested mean and mixing are stochastic targets";
    diag["iteration_control"] = "No upstream limit parameter. The isolated worker enforces the request deadline";
  }
  return result;
 }
 throw Failure("unsupported_input","Unknown remaining NetworKit profile");
}
}
