#include <dlfcn.h>
#include <fstream>
#include <sstream>
#include "ripser.hpp"
#include "family_util.hpp"
#include "worker_process.hpp"
namespace graphmine::runtime {
bool ripser_compiled() noexcept {return GRAPHMINE_WITH_RIPSER;}
bool ripserpp_compiled() noexcept {return GRAPHMINE_WITH_RIPSER_PLUSPLUS;}
json::object ripser_persistence(std::size_t n,const std::map<std::pair<VertexIndex,VertexIndex>,Exact>& weights,
    std::uint64_t maximum,std::uint64_t prime,const std::optional<Exact>& cutoff,const std::string& backend,int device,Work& work) {
  using namespace detail::isolated;
  const bool gpu=backend=="ripserpp";
  if((gpu && !ripserpp_compiled()) || (!gpu && !ripser_compiled()))throw Failure("backend_unavailable","Requested Ripser worker is not compiled");
  if(n<2 || n>64 || maximum>2 || prime>(gpu?2:251))
    throw Failure("unsupported_input","Ripser profiles require 2..64 vertices, homology dimension0..2 and prime<=251 (Ripser++: prime2 only)");
  const auto integral=[](const Exact& x){
    if(x<0 || x>1000000 || denominator(x)!=1)
      throw Failure("unsupported_input","Ripser profiles require integral filtration values/cutoff in[0,1000000] for exact float32 input and original text output");
    return x.convert_to<std::uint32_t>();
  };
  std::uint32_t threshold=0;std::map<std::pair<VertexIndex,VertexIndex>,std::uint32_t> admitted;
  for(const auto& [edge,value]:weights){const auto v=integral(value);threshold=std::max(threshold,v);admitted.emplace(edge,v);}
  if(cutoff)threshold=integral(*cutoff);
  // This dense transport preserves absent edges: their sentinel exceeds every
  // admitted cutoff, and the original CLI receives an explicit threshold.
  work.tick_product({n,n,n,maximum==2?n:1});
  TempDirectory temp;const auto filename=temp.path/"distances.txt";
  {std::ofstream file(filename);
    for(VertexIndex u=0;u<n;++u){for(VertexIndex v=0;v<n;++v){
      if(v)file<<' ';if(u==v)file<<0;else {const auto it=admitted.find(std::minmax(u,v));if(it==admitted.end())file<<"1e30";else file<<it->second;}
    }file<<'\n';}if(!file)throw Failure("backend_failure","Cannot write original Ripser matrix input");
  }
  IsolatedBackendOptions options;if(gpu)options.execution.device_ids={device};else options.execution.device_ids.clear();
  if(!std::getenv("GRAPHMINE_WORKER_DIR")){
    Dl_info location{};if(dladdr(reinterpret_cast<const void*>(&ripser_compiled),&location) && location.dli_fname){
      const auto directory=fs::path(location.dli_fname).parent_path();
      for(const auto& candidate:{directory/"../libexec/graphmine",directory})if(fs::is_regular_file(candidate/("graphmine-worker-"+backend))){options.worker_directory=candidate.string();break;}
    }
  }
  std::vector<std::string> arguments{"--format","distance","--dim",std::to_string(maximum),"--threshold",std::to_string(threshold),"--ratio","1"};
  if(!gpu){arguments.push_back("--modulus");arguments.push_back(std::to_string(prime));}arguments.push_back(filename.string());
  std::string text;
  try{text=invoke_worker(backend,arguments,options,temp,{{"OMP_NUM_THREADS","1"},{"OMP_DYNAMIC","FALSE"}},work.deadline());}
  catch(const BackendError& error){throw Failure(error.code==StatusCode::resource_exhausted?"resource_limit":error.code==StatusCode::backend_unavailable?"backend_unavailable":"backend_failure",error.what());}
  work.tick(0);if(text.size()>16*1024*1024)throw Failure("resource_limit","Ripser barcode output exceeds16MiB");
  const auto scalar=[&](std::string token){std::size_t used=0;const auto value=std::stod(token,&used);
    if(token.find_first_not_of(" \t\r",used)!=std::string::npos || !std::isfinite(value) || value<0 || value>threshold || std::floor(value)!=value)
      throw Failure("correctness_mismatch","Original Ripser returned an invalid filtration endpoint");return static_cast<std::uint64_t>(value);
  };
  std::istringstream lines(text);std::string line;std::int64_t dimension=-1;bool h0=false;json::array rows;
  const std::string heading="persistence intervals in dim ";
  while(std::getline(lines,line)){
    work.tick();const auto at=line.find(heading);
    if(at!=std::string::npos){dimension=std::stoll(line.substr(at+heading.size()));if(dimension<0 || static_cast<std::uint64_t>(dimension)>maximum)throw Failure("correctness_mismatch","Invalid Ripser barcode dimension");h0|=dimension==0;continue;}
    const auto first=line.find_first_not_of(" \t\r");if(dimension<0 || first==std::string::npos || line[first]!='[')continue;
    const auto comma=line.find(',',first),close=line.find(')',comma);
    if(comma==std::string::npos || close==std::string::npos)throw Failure("backend_failure","Malformed original Ripser interval");
    const auto birth=scalar(line.substr(first+1,comma-first-1));const auto tail=line.substr(comma+1,close-comma-1);json::value death=nullptr;
    if(tail.find_first_not_of(" \t\r")!=std::string::npos){death=scalar(tail);if(death.to_number<std::uint64_t>()<=birth)throw Failure("correctness_mismatch","Ripser returned a nonpositive interval");}
    rows.push_back(json::object{{"dimension",dimension},{"birth",birth},{"death",death}});work.output(rows.size());
  }
  if(!h0 || std::none_of(rows.begin(),rows.end(),[](const auto& row){const auto& r=row.as_object();return r.at("dimension")==0 && r.at("birth")==0 && r.at("death").is_null();}))
    throw Failure("correctness_mismatch","Original Ripser output omitted essential H0 intervals");
  std::sort(rows.begin(),rows.end(),[](const auto& a,const auto& b){const auto& x=a.as_object();const auto& y=b.as_object();
    if(x.at("dimension")!=y.at("dimension"))return x.at("dimension").template to_number<std::uint64_t>()<y.at("dimension").template to_number<std::uint64_t>();
    if(x.at("birth")!=y.at("birth"))return x.at("birth").template to_number<std::uint64_t>()<y.at("birth").template to_number<std::uint64_t>();
    return !x.at("death").is_null() && (y.at("death").is_null() || x.at("death").template to_number<std::uint64_t>()<y.at("death").template to_number<std::uint64_t>());
  });
  auto result=family_util::output({{"max_homology_dimension",maximum},{"field_prime",prime},{"max_filtration",cutoff?display_number(*cutoff):json::value(nullptr)}},
    {{"intervals",rows},{"essential_interval_convention",cutoff?"right_censored_at_max_filtration; may be essential or die after cutoff":"essential_in_complete_flag_filtration"},{"coefficient_field",prime},{"interval_convention","[birth, death); zero-length intervals omitted"},{"complete",true}},
    {{"intervals",result_port("persistence_intervals",rows)}});
  result["diagnostics"]=json::object{{"solver",gpu?"Original Ripser++ CLI with PRINT_PERSISTENCE_PAIRS":"Original Ripser CLI with USE_COEFFICIENTS"},{"vertex_filtration",0},{"vertices",n},{"explicit_upstream_threshold",threshold},{"missing_edge_sentinel",1e30},{"input_arithmetic","exact integral float32 filtration"},{"representative_cycles",false}};return result;
}
}
