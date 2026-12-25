#include "thirdparty/curipples.hpp"
#include "family_util.hpp"
#include "influence_input.hpp"
namespace graphmine::runtime {
namespace {
json::object ripples_selection(const Graph& graph,const json::object& args,int gpu,Work& work,bool tim=false) {
  using namespace family_util;
  fields(args,{"diffusion_model","seed_set_size","vertex_thresholds","solution_quality","sample_count","random_seed"},
              {"diffusion_model","seed_set_size"});
  require(graph.directed(),"Ripples requires directed input");
  require(args.contains("solution_quality") && args.at("solution_quality")=="heuristic",
          "Ripples requires explicit solution_quality=heuristic; no approximation guarantee is certified");
  require(!args.contains("vertex_thresholds") || args.at("vertex_thresholds").is_null(),"Ripples supports random LT thresholds only");
  const auto model=choice(args,"diffusion_model","independent_cascade",{"independent_cascade","linear_threshold"});
  const auto n=graph.vertex_count(),k=natural(args,"seed_set_size",1,1),samples=natural(args,"sample_count",256,1),seed=natural(args,"random_seed",42);
  require(n>=2 && n<=4096 && k<n && k<=64 && samples<=4096 && seed<=UINT32_MAX,
          "Ripples requires 2..4096 vertices, 1<=k<min(n,65), 1..4096 holdout samples and uint32 seed");
  const auto input=influence_input(graph,model=="independent_cascade",work);
  require(!input.weights.empty() && input.weights.size()<=65536,"Ripples requires 1..65536 normalized edges; edgeless inputs are unsupported");
  if(model=="linear_threshold")for(const auto& row:input.incoming) {
    Exact sum=0;for(const auto& [u,p]:row){work.tick();sum+=p;}
    require(sum<=1,"Linear-threshold incoming weights exceed one");
  }
  // Original Graph's non-renumbering constructor fills 0..maximum endpoint.
  // Swap an incident vertex to n-1 so existing isolated vertices are preserved.
  const auto incident=input.weights.begin()->first.first;
  const auto remap=[&](std::size_t v){return v==incident?n-1:v==n-1?incident:v;};
  json::array edges;
  for (const auto& [ends, p] : input.weights) {
    work.tick();
    if (gpu >= 0 && Exact(static_cast<double>(p.convert_to<float>())) != p)
      throw Failure("unsupported_input", "cuRipples requires exact float32 probabilities after composition");
    edges.push_back(json::array{remap(ends.first), remap(ends.second), p.convert_to<double>()});
  }
  const json::object params{{"k", k}, {"sample_count", samples}, {"random_seed", seed},
                            {"linear_threshold", model == "linear_threshold"}};
  const auto reply = gpu >= 0 ? curipples_call(n, edges, params, gpu, work)
                              : ripples_call(n, edges, true, true, tim ? "tim-plus" : "imm", params, work);
  if (tim && (reply.at("algorithm") != "TIM+" || !uint(reply.at("rr_set_count"), "TIM+ samples")))
    throw Failure("backend_failure", "Ripples TIM+ worker did not confirm seed selection");
  const auto& seeds=reply.at("seeds").as_array();
  if(seeds.size()!=k)throw Failure("backend_failure","Ripples returned the wrong seed cardinality");
  std::set<std::size_t> seen;json::array selected;
  for(const auto& value:seeds) {
    const auto v=uint(value,"Ripples seed");
    if(v>=n || !seen.insert(v).second)throw Failure("backend_failure","Ripples returned invalid or duplicate seeds");
    selected.push_back(id_json(graph.external_id(remap(v))));
  }
  const auto spread=number(reply.at("expected_spread"),"expected_spread");
  if(spread<k || spread>n)throw Failure("backend_failure","Ripples spread estimate violates graph bounds");
  work.output(selected.size());
  auto resolved=args;resolved["sample_count"]=samples;resolved["random_seed"]=seed;resolved["vertex_thresholds"]=nullptr;
  auto result=output(resolved,{{"seed_set",selected},{"expected_spread",spread},{"guarantee_met",false},{"optimal",false},
      {"sample_count",samples},{"rr_set_count",reply.at("rr_set_count")},{"approximation_ratio",nullptr},{"failure_probability",nullptr}},
      {{"vertices",result_port("vertex_set",selected)},{"spread",result_port("scalar",spread)}},true,"approximate");
  result["diagnostics"]=json::object{{"seed_selection","original Ripples sequential IMM"},{"spread_estimation","original ripples::simulate on a separate TRNG substream"},
    {"sampling_used",true},{"epsilon",.2},{"ell",1.0},{"guarantee_certification","none"},
    {"probability_arithmetic","exact rational parallel composition, then float64 conversion for original upstream APIs"}};
  if (tim) {
    auto& diagnostics = result.at("diagnostics").as_object();
    diagnostics["seed_selection"] = "original Ripples sequential TIM+";
    diagnostics.erase("ell");
    diagnostics["holdout_sum"] = reply.at("holdout_sum");
  }
  if (gpu >= 0) {
    auto& diagnostics = result.at("diagnostics").as_object();
    diagnostics["seed_selection"] = "cuRipples parallel IMM with GPU walks and CPU maximum coverage";
    diagnostics["probability_arithmetic"] = "exact float32 after rational parallel composition";
    diagnostics["gpu_walk_workers"] = 1;
    diagnostics["cpu_walk_workers"] = 0;
    diagnostics["rr_set_bytes"] = reply.at("rr_bytes");
    diagnostics["holdout_sum"] = reply.at("holdout_sum");
  }
  return result;
}
}  // namespace

json::object ripples_influence(const Graph& graph, const json::object& args, Work& work) {
  return ripples_selection(graph, args, -1, work);
}
json::object ripples_tim_influence(const Graph& graph, const json::object& args, Work& work) {
  return ripples_selection(graph, args, -1, work, true);
}
json::object curipples_influence(const Graph& graph, const json::object& args, int device, Work& work) {
  return ripples_selection(graph, args, device, work);
}
}  // namespace graphmine::runtime
