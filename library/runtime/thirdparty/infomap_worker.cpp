// Canonical edge conversion and unchanged upstream Infomap call only.
#include <boost/json/src.hpp>
#include <Infomap.h>
#include <cmath>
#include <fstream>
#include <limits>
#include <stdexcept>
#include "infomap_protocol.hpp"
namespace {
namespace json = boost::json;
using namespace graphmine::runtime;
unsigned natural(const json::value& value) {
  const auto n = value.is_uint64() ? value.as_uint64() :
      value.is_int64() && value.as_int64() >= 0 ? static_cast<std::uint64_t>(value.as_int64()) :
      throw std::invalid_argument("Expected a nonnegative integer");
  if (n > std::numeric_limits<unsigned>::max()) throw std::invalid_argument("Infomap integer exceeds UINT32_MAX");
  return static_cast<unsigned>(n);
}
json::object execute(const json::object& request) {
  if (natural(request.at("protocol")) != infomap_protocol_version || request.at("source_commit").as_string() != infomap_source_commit)
    throw std::invalid_argument("Infomap source or protocol mismatch");
  if (request.at("directed").as_bool()) throw std::invalid_argument("Undirected Infomap profile only");
  const auto n = natural(request.at("n")), seed = natural(request.at("parameters").as_object().at("seed"));
  if (!n || !seed) throw std::invalid_argument("Positive Infomap vertex count and seed required");
  infomap::InfomapWrapper solver("--two-level --num-trials 1 --flow-model undirected --silent --no-file-output --seed " + std::to_string(seed));
  for (unsigned v=0;v<n;++v) solver.addNode(v);
  long double total = 0;
  for (const auto& value : request.at("edges").as_array()) {
    const auto& edge=value.as_array();const auto u=natural(edge.at(0)),v=natural(edge.at(1));
    const auto w=edge.at(2).to_number<double>();
    if (u>=v || v>=n || !std::isfinite(w) || w<=0) throw std::invalid_argument("Invalid normalized Infomap edge");
    total+=w;
    if (total>std::numeric_limits<double>::max()/2) throw std::invalid_argument("Infomap degree sum overflows float64");
    solver.addLink(u,v,w);
  }
  solver.run();
  const auto modules=solver.getModules();
  if (modules.size()!=n) throw std::runtime_error("Infomap omitted vertices");
  json::array assignment;
  for (unsigned v=0;v<n;++v) assignment.push_back(modules.at(v));
  const auto cost=solver.codelength();
  if (!std::isfinite(cost) || cost < -1e-10) throw std::runtime_error("Invalid Infomap codelength");
  return {{"assignment", std::move(assignment)}, {"codelength_bits",cost}};
}
}
int main(int argc,char** argv) {
  if (argc!=3) return 2;
  json::object response{{"protocol",graphmine::runtime::infomap_protocol_version},{"source_commit",graphmine::runtime::infomap_source_commit}};
  try {
    std::ifstream input(argv[1]);if (!input) throw std::runtime_error("Cannot read Infomap request");
    const std::string text((std::istreambuf_iterator<char>(input)),{});
    response["result"]=execute(json::parse(text).as_object());response["ok"]=true;
  } catch (const std::bad_alloc&) {
    response["ok"]=false;response["error_code"]="resource_limit";response["error"]="Infomap allocation failed";
  } catch (const std::exception& error) {
    response["ok"]=false;response["error_code"]="backend_failure";response["error"]=error.what();
  }
  std::ofstream output(argv[2],std::ios::binary|std::ios::trunc);output<<json::serialize(response);return output?0:2;
}
