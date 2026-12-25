// Transport for the original CPU IMM, TIM+ and diffusion simulation APIs.
#include <boost/json/src.hpp>
#include "ripples/graph.h"
#include "ripples/imm.h"
#include "ripples/imm_configuration.h"
#include "ripples/diffusion_simulation.h"
#include "spdlog/sinks/stdout_color_sinks.h"
#include "ripples_protocol.hpp"
#include "ripples_tim_compat.hpp"
#include <fstream>
#include <stdexcept>
namespace {
namespace json=boost::json;
using namespace graphmine::runtime;
json::object execute(const json::object& request) {
  if(request.at("protocol").to_number<unsigned>()!=ripples_protocol_version ||
     request.at("source_commit").as_string()!=ripples_source_commit)
    throw std::invalid_argument("Ripples protocol/source pin mismatch");
  using Vertex=std::uint32_t;
  using Graph=ripples::Graph<Vertex,ripples::WeightedDestination<Vertex,double>,ripples::BackwardDirection<Vertex>>;
  const auto n=request.at("n").to_number<std::size_t>();
  const auto& args=request.at("parameters").as_object();
  const auto k=args.at("k").to_number<std::size_t>(),samples=args.at("sample_count").to_number<std::size_t>();
  if(n<2 || n>4096 || k<1 || k>=n || k>64 || samples<1 || samples>4096)
    throw std::invalid_argument("Ripples CPU profile dimensions exceed limits");
  const auto& values=request.at("edges").as_array();
  if(values.empty() || values.size()>65536)throw std::invalid_argument("Ripples requires 1..65536 normalized edges");
  std::vector<ripples::Edge<Vertex,double>> edges;
  for(const auto& item:values) {
    const auto& row=item.as_array();
    const auto u=row[0].to_number<Vertex>(),v=row[1].to_number<Vertex>();const auto p=row[2].to_number<double>();
    if(u>=n || v>=n || u==v || !std::isfinite(p) || p<0 || p>1)throw std::invalid_argument("Invalid Ripples edge");
    edges.push_back({u,v,p});
  }
  Graph graph(edges.begin(),edges.end(),false);
  if(graph.num_nodes()!=n)throw std::invalid_argument("Ripples graph lost vertices");
  ripples::IMMConfiguration config;config.k=k;config.epsilon=.2;
  trng::lcg64 training,holdout;training.seed(args.at("random_seed").to_number<unsigned long>());
  holdout=training;training.split(2,0);holdout.split(2,1);
  const bool lt = args.at("linear_threshold").as_bool();
  const bool tim = request.at("operation") == "tim-plus";
  if (!tim && request.at("operation") != "imm") throw std::invalid_argument("Unknown Ripples operation");
  std::vector<Vertex> seeds;
  std::size_t theta = 0;
  if (tim) {
    if (n > 128 || k > 8) throw std::invalid_argument("TIM+ requires n<=128 and k<=8");
    auto selected = lt
        ? ripples::TIM(graph, k, config.epsilon, training, ripples::linear_threshold_tag{}, ripples::sequential_tag{})
        : ripples::TIM(graph, k, config.epsilon, training, ripples::independent_cascade_tag{}, ripples::sequential_tag{});
    seeds = std::move(selected.first);
    theta = selected.second.Theta;
  } else {
    ripples::IMMExecutionRecord record;
    seeds = lt ? ripples::IMM(graph,config,1.0,training,record,ripples::linear_threshold_tag{},ripples::sequential_tag{})
               : ripples::IMM(graph,config,1.0,training,record,ripples::independent_cascade_tag{},ripples::sequential_tag{});
    theta = record.Theta;
  }
  if (seeds.size() != k || !theta)
    throw std::runtime_error("Ripples returned an incomplete seed set or no coverage samples");
  const auto forward=graph.get_transpose();std::uint64_t sum=0;
  for(std::size_t i=0;i<samples;++i)
    sum+=lt ? ripples::simulate(forward,seeds.begin(),seeds.end(),holdout,ripples::linear_threshold_tag{}).first
            : ripples::simulate(forward,seeds.begin(),seeds.end(),holdout,ripples::independent_cascade_tag{}).first;
  json::array selected;for(const auto v:seeds)selected.push_back(v);
  return {{"seeds",selected},{"expected_spread",static_cast<double>(sum)/samples},{"rr_set_count",theta},{"holdout_sum",sum},{"algorithm",tim ? "TIM+" : "IMM"}};
}
}
int main(int argc,char** argv) {
  if(argc!=3)return 2;
  omp_set_num_threads(1);
  auto logger=spdlog::stdout_color_st("console");logger->set_level(spdlog::level::off);
  json::object response{{"protocol",ripples_protocol_version},{"source_commit",ripples_source_commit}};
  try {
    std::ifstream input(argv[1]);if(!input)throw std::runtime_error("Cannot read Ripples input");
    const std::string text((std::istreambuf_iterator<char>(input)),{});
    response["result"]=execute(json::parse(text).as_object());response["ok"]=true;
  } catch(const std::bad_alloc&){response["ok"]=false;response["error_code"]="resource_limit";response["error"]="Ripples allocation failed";
  } catch(const std::invalid_argument& e){response["ok"]=false;response["error_code"]="unsupported_input";response["error"]=e.what();
  } catch(const std::exception& e){response["ok"]=false;response["error_code"]="backend_failure";response["error"]=e.what();}
  std::ofstream output(argv[2]);output<<json::serialize(response);return output?0:2;
}
