// Graph serialization and original CLI output conversion only.
#include <charconv>
#include <dlfcn.h>
#include <fstream>
#include "internal.hpp"
#include "worker_process.hpp"

namespace graphmine::runtime {
bool ligra_compiled() noexcept { return true; }
std::uint64_t ligra_triangle_count(const Graph& graph, Work& work) {
  using namespace detail::isolated;
  require(!graph.directed(),"Ligra triangle counting requires undirected input");
  if(graph.vertex_count()>1000000)throw Failure("unsupported_input","Ligra signed-count profile is bounded to one million vertices");
  const auto input=weighted_graph(graph,false,false,"collapse","outgoing",work);
  // Exact base case; the benchmark reader does not need a zero-sized allocation.
  if(input.rows.size()<3)return 0;
  TempDirectory temp;const auto path=temp.path/"graph.adj";
  std::uint64_t arcs=0;for(const auto& row:input.rows)arcs+=row.size();
  {
    std::ofstream output(path);output<<"AdjacencyGraph\n"<<input.rows.size()<<'\n'<<arcs<<'\n';
    std::uint64_t offset=0;for(const auto& row:input.rows){output<<offset<<'\n';offset+=row.size();}
    for(const auto& row:input.rows)for(const auto& arc:row){work.tick();output<<arc.target<<'\n';}
    if(!output)throw Failure("backend_failure","Cannot write normalized Ligra graph");
  }
  IsolatedBackendOptions options;options.execution.device_ids.clear();
  if(!std::getenv("GRAPHMINE_WORKER_DIR")) {
    Dl_info location{};
    if(dladdr(reinterpret_cast<const void*>(&ligra_compiled),&location)&&location.dli_fname) {
      const auto directory=fs::path(location.dli_fname).parent_path();
      for(const auto& candidate:{directory/"../libexec/graphmine",directory})
        if(fs::is_regular_file(candidate/"graphmine-worker-ligra")){options.worker_directory=candidate.string();break;}
    }
  }
  std::string result;
  try {
    // Original CLI performs one initial Compute; zero timed rounds avoids reruns.
    result=invoke_worker("ligra",{"-s","-rounds","0",path.string()},options,temp,{},work.deadline());
  } catch(const BackendError& error) {
    throw Failure(error.code==StatusCode::resource_exhausted?"resource_limit":error.code==StatusCode::backend_unavailable?"backend_unavailable":"backend_failure",error.what());
  }
  work.tick(0);
  const std::string prefix="triangle count = ";const auto begin=result.find(prefix);
  if(begin==std::string::npos || result.find(prefix,begin+prefix.size())!=std::string::npos)
    throw Failure("backend_failure","Original Ligra CLI did not emit exactly one triangle count");
  const auto first=result.data()+begin+prefix.size();std::uint64_t count=0;
  const auto parsed=std::from_chars(first,result.data()+result.size(),count);
  if(parsed.ec!=std::errc{} || parsed.ptr==first || (parsed.ptr!=result.data()+result.size()&&*parsed.ptr!='\n'&&*parsed.ptr!='\r'))
    throw Failure("backend_failure","Invalid original Ligra triangle count");
  return count;
}
}
