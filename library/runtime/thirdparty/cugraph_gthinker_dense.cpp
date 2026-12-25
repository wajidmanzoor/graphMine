#include "internal.hpp"
#include "family_util.hpp"
#include <cmath>
#include <algorithm>
#include <limits>
#include <set>
namespace graphmine::runtime {
json::object kplex_count(const Graph& graph, const json::object& args, const std::string&, int device, Work& work) {
  using namespace family_util;
  fields(args,{"k","minimum_size"},{"k","minimum_size"});
  require(!graph.directed(),"Maximal k-plex counting requires undirected input");
  const auto k=natural(args,"k",2,2),minimum=natural(args,"minimum_size",3,3);
  if(k>8 || minimum<2*k-1)throw Failure("unsupported_input","CuPlex requires 2<=k<=8 and minimum_size>=2*k-1");
  const auto n=graph.vertex_count();
  if(n>static_cast<std::uint64_t>(std::numeric_limits<int>::max()))throw Failure("unsupported_input","CuPlex uses signed 32-bit vertices");
  // Maximal sets form an antichain. This conservative combinatorial bound
  // prevents silent overflow of upstream's unchecked uint64_t counters.
  if(minimum<=n) {
    const auto level=std::max<std::uint64_t>(minimum,n/2);
    const auto r=std::min<std::uint64_t>(level,n-level);
    Exact bound=1;
    for(std::uint64_t i=1;i<=r;++i) {
      work.tick();bound=bound*(n-i+1)/i;
      if(bound>Exact(std::numeric_limits<std::uint64_t>::max()))
        throw Failure("unsupported_input","The maximal-set bound exceeds upstream's 64-bit count range");
    }
  }
  const auto input=weighted_graph(graph,false,true,"min","outgoing",work);
  const auto response=cugraph_gthinker_call(input,"kplex",{{"k",k},{"minimum_size",minimum}},device,work);
  const auto count=uint(response.at("count"),"maximal k-plex count");
  auto result=output({{"k",k},{"minimum_size",minimum}},{{"count",count},{"complete",true}},
      {{"count",result_port("scalar",count)}});
  result["diagnostics"]=json::object{{"solver","CuPlex-v2 unchanged private-fork driver"},
      {"gpu_used",response.at("gpu_used")},{"gpu_count",response.at("gpu_count")},
      {"cpu_count",response.at("cpu_count")},{"cpu_fallback","upstream fallback for large roots and k=6..8"},
      {"count_overflow_guard","maximal-set antichain bound <= UINT64_MAX"}};
  return result;
}
namespace {
json::object fork_quasi(const Graph& graph, const json::object& args, int device, Work& work, bool quick) {
  using namespace family_util;
  fields(args,{"gamma","minimum_size","maximum_size","maximal_only"},{"gamma","minimum_size"});
  require(!graph.directed(),"Quasi-cliques require undirected input");
  const auto gamma=decimal_number(args.at("gamma"),"gamma");
  const auto floating=number(args.at("gamma"),"gamma");
  const auto minimum=natural(args,"minimum_size",2,2),n=graph.vertex_count();
  const auto upper = limit(args, "maximum_size", 2);
  require(!upper || *upper >= minimum, "maximum_size is below minimum_size");
  if (quick && n > 16) throw Failure("unsupported_input", "Quick+ supports at most 16 vertices");
  if(gamma<Exact(1)/2 || gamma>1 || !boolean(args,"maximal_only",true) ||
     (upper && *upper<n))
    throw Failure("unsupported_input","The private quasi-clique solvers require gamma in [0.5,1], maximal_only=true and an unbounded maximum_size");
  if(n>static_cast<std::uint64_t>(std::numeric_limits<int>::max()) || minimum>static_cast<std::uint64_t>(std::numeric_limits<int>::max()))
    throw Failure("unsupported_input","The private quasi-clique solvers use signed 32-bit vertices");
  for(std::uint64_t size=minimum;size<=n;++size) {
    work.tick();const auto threshold=std::ceil(floating*static_cast<double>(size-1));
    const Exact exact=gamma*(size-1);
    if(Exact(threshold)<exact || (threshold>0 && Exact(threshold-1)>=exact))
      throw Failure("unsupported_input","Floating-point and decimal-rational degree thresholds differ for this graph size");
  }
  const auto input=weighted_graph(graph,false,true,"min","outgoing",work);
  const auto response=cugraph_gthinker_call(input,quick ? "quickplus" : "fastqc",{{"gamma",args.at("gamma")},{"minimum_size",minimum}},device,work);
  if(!response.at("maximality_complete").as_bool())throw Failure("correctness_mismatch","Incomplete upstream maximality filtering");
  std::set<Vertices> accepted;json::array rows;std::uint64_t items=0;
  for(const auto& group:response.at("groups").as_array()) {
    Vertices selected;
    for(const auto& value:group.as_array()) {
      work.tick();auto v=uint(value,"quasi-clique vertex");
      if(v>=n)throw Failure("correctness_mismatch","Unknown upstream vertex");
      selected.push_back(v);
    }
    std::sort(selected.begin(),selected.end());
    if(selected.size()<minimum || std::adjacent_find(selected.begin(),selected.end())!=selected.end() || !accepted.insert(selected).second)
      throw Failure("correctness_mismatch","Invalid or duplicate upstream quasi-clique");
    items+=1+selected.size();work.output(items);
    std::uint64_t degree_sum=0,minimum_degree=selected.size();
    for(auto v:selected) {
      std::uint64_t degree=0;
      for(const auto& arc:input.rows[v]) {work.tick();degree+=std::binary_search(selected.begin(),selected.end(),arc.target);}
      if(Exact(degree)<gamma*(selected.size()-1))throw Failure("correctness_mismatch","Upstream set violates the exact quasi-clique threshold");
      degree_sum+=degree;minimum_degree=std::min(minimum_degree,degree);
    }
    rows.push_back(json::object{{"vertices",ids(graph,selected)},{"size",selected.size()},
        {"induced_edge_count",degree_sum/2},{"density",static_cast<double>(degree_sum)/(selected.size()*(selected.size()-1))},
        {"minimum_internal_degree",minimum_degree}});
  }
  auto result=output({{"gamma",args.at("gamma")},{"minimum_size",minimum},
      {"maximum_size",args.contains("maximum_size")?args.at("maximum_size"):json::value(nullptr)},{"maximal_only",true}},
      {{"quasi_cliques",rows},{"count",rows.size()},{"complete",true}},{{"groups",result_port("vertex_groups",rows)}});
  result["diagnostics"]=json::object{{"solver","unchanged FastQC search and global maximality filtering"},
      {"threshold_arithmetic","decimal-rational thresholds checked against upstream float64"},
      {"maximality_scope","qualifying_sets_within_size_bounds"},{"gpu_results",response.at("gpu_results")},
      {"cpu_results",response.at("cpu_results")},{"cpu_fallback","upstream hybrid task scheduling"}};
  if (quick) {
    // Compare whole sets, including absence, without substituting CPU groups.
    const auto reference = quasi_cliques(graph, args, "cpp", -1, work);
    std::set<Vertices> expected;
    for (const auto& item : reference.at("result").at("quasi_cliques").as_array()) {
      auto members = vertices(graph, item.at("vertices"), "quasi-clique vertices");
      std::sort(members.begin(), members.end());
      expected.insert(std::move(members));
    }
    if (expected != accepted)
      throw Failure("correctness_mismatch", "Quick+ differs from exact maximal quasi-clique enumeration");
    auto& diagnostics = result.at("diagnostics").as_object();
    diagnostics["solver"] = "G-ThinkerCG Quick+ GPU search with global maximality filtering";
    diagnostics["cpu_fallback"] = false;
    diagnostics["memberships_verified"] = true;
  }
  return result;
}
}  // namespace
json::object private_fastqc(const Graph& graph, const json::object& args, int device, Work& work) {
  return fork_quasi(graph, args, device, work, false);
}
json::object private_quickplus(const Graph& graph, const json::object& args, int device, Work& work) {
  return fork_quasi(graph, args, device, work, true);
}
}
