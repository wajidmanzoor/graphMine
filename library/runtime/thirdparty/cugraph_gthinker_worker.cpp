// Native transport and CSR conversion; search routines remain upstream code.
#include <boost/json/src.hpp>
#include "kplexes/kplex_driver.hpp"
#include "cugraph_gthinker_protocol.hpp"
#include "cugraph_gthinker_solver.hpp"
#include <algorithm>
#include <fstream>
#include <limits>
#include <stdexcept>
namespace {
namespace json=boost::json;
using namespace graphmine::runtime;
std::uint64_t natural(const json::value& v) {
  if(v.is_uint64())return v.as_uint64();
  if(v.is_int64() && v.as_int64()>=0)return v.as_int64();
  throw std::invalid_argument("Expected an unsigned integer");
}
json::object execute(const json::object& request) {
  if(natural(request.at("protocol"))!=cugraph_gthinker_protocol_version ||
     request.at("source_commit").as_string()!=cugraph_gthinker_source_commit)
    throw std::invalid_argument("Private fork worker protocol/pin mismatch");
  const auto n=natural(request.at("n"));
  if(n>static_cast<std::uint64_t>(std::numeric_limits<int>::max()))throw std::invalid_argument("32-bit vertex limit exceeded");
  std::vector<std::vector<int>> rows(n);
  for(const auto& item:request.at("edges").as_array()) {
    const auto& edge=item.as_array();const auto u=natural(edge.at(0)),v=natural(edge.at(1));
    if(u>=v || v>=n || edge.at(2).to_number<double>()!=1.)throw std::invalid_argument("Invalid normalized private-fork edge");
    rows[u].push_back(v);rows[v].push_back(u);
  }
  std::vector<std::uint64_t> offsets(1,0);std::vector<int> indices;
  for(auto& row:rows) {
    std::sort(row.begin(),row.end());
    if(std::adjacent_find(row.begin(),row.end())!=row.end())throw std::invalid_argument("Duplicate normalized edge");
    indices.insert(indices.end(),row.begin(),row.end());offsets.push_back(indices.size());
  }
  const auto& args=request.at("parameters").as_object();
  const auto minimum=natural(args.at("minimum_size"));
  const auto operation=request.at("operation").as_string();
  if(operation=="kplex") {
    const auto k=natural(args.at("k"));
    if(k<2 || k>8 || minimum<2*k-1)throw std::invalid_argument("Unsupported k-plex parameters");
    if(n<minimum)return {{"count",0},{"gpu_count",0},{"cpu_count",0},{"gpu_used",false}};
    raft::handle_t handle;
    auto graph=cugraph::detail::kplex::host_graph_create(n,indices.size(),1);
    std::copy(offsets.begin(),offsets.end(),cugraph::detail::kplex::host_graph_offsets(*graph));
    std::copy(indices.begin(),indices.end(),cugraph::detail::kplex::host_graph_indices(*graph));
    cugraph::maximal_kplex_options_t options;options.num_threads=1;
    const auto result=cugraph::detail::kplex::count(handle,std::move(graph),k,minimum,options,0);
    return {{"count",result.count},{"gpu_count",result.stats.count_gpu},
            {"cpu_count",result.stats.count_cpu},{"gpu_used",result.stats.gpu_used}};
  }
  if (operation == "fastqc"
#ifdef GRAPHMINE_GTHINKER_ENUMERATION
      || operation == "quickplus" || operation == "gthinker-mce"
#endif
  ) {
    const bool mce = operation == "gthinker-mce";
    const double gamma = mce ? 1.0 : args.at("gamma").to_number<double>();
    if (!(gamma >= .5 && gamma <= 1) || minimum < (mce ? 1u : 2u) ||
        minimum > static_cast<std::uint64_t>(std::numeric_limits<int>::max()) ||
        (mce && n > 24) || (operation == "quickplus" && n > 16))
      throw std::invalid_argument("Unsupported clique enumeration parameters");
    if (n < minimum)
      return {{"groups",json::array{}},{"gpu_results",0},{"cpu_results",0},{"maximality_complete",true}};
    graphmine::fork_worker::QuasiResult result;
#ifdef GRAPHMINE_GTHINKER_ENUMERATION
    if (mce) result = graphmine::fork_worker::gthinker_mce(offsets, indices, minimum);
    else if (operation == "quickplus")
      result = graphmine::fork_worker::quickplus(offsets, indices, gamma, minimum);
    else
#endif
      result = graphmine::fork_worker::fastqc(offsets, indices, gamma, minimum);
    if (!result.complete) throw std::runtime_error("Incomplete upstream enumeration or maximality filtering");
    json::array groups;
    for(auto& group:result.groups) {
      std::sort(group.begin(),group.end());json::array row;
      for(auto v:group){if(v>=n)throw std::runtime_error("Invalid upstream vertex");row.push_back(v);}
      groups.push_back(std::move(row));
    }
    return {{"groups",std::move(groups)},{"gpu_results",result.gpu_results},
            {"cpu_results",result.cpu_results},{"maximality_complete",true}};
  }
  throw std::invalid_argument("Unknown private fork operation");
}
}
int main(int argc,char** argv) {
  if(argc!=3)return 2;
  json::object response{{"protocol",graphmine::runtime::cugraph_gthinker_protocol_version},
      {"source_commit",graphmine::runtime::cugraph_gthinker_source_commit}};
  try {
    std::ifstream input(argv[1]);if(!input)throw std::runtime_error("Cannot read request");
    const std::string text((std::istreambuf_iterator<char>(input)),{});
    response["result"]=execute(json::parse(text).as_object());response["ok"]=true;
  } catch(const std::bad_alloc&) {
    response["ok"]=false;response["error_code"]="resource_limit";response["error"]="Private fork allocation failed";
  } catch(const std::exception& e) {
    response["ok"]=false;response["error_code"]="backend_failure";response["error"]=e.what();
  }
  std::ofstream output(argv[2]);output<<json::serialize(response);return output?0:2;
}
