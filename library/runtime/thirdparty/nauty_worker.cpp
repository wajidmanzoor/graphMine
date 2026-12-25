// Canonical search uses the original densenauty or Traces entry point.
#include <boost/json/src.hpp>
#include <nauty.h>
#include <nautinv.h>
#include <traces.h>
#include <algorithm>
#include <fstream>
#include <numeric>
#include <stdexcept>
#include <vector>
#include "nauty_protocol.hpp"
namespace {
namespace json=boost::json;
using namespace graphmine::runtime;
// The worker owns both sparse graphs. The upstream call allocates the
// canonical one, possibly resizing its adjacency buffers.
struct SparseGraph {
  sparsegraph data{};
  ~SparseGraph() { SG_FREE(data); }
};
json::object canonical_traces(const json::array& input, std::vector<int>& lab,
                              std::vector<int>& ptn, std::vector<int>& orbits) {
  const auto n = lab.size();
  if (n < 2 || n > 4096 || input.size() > 131072)
    throw std::invalid_argument("Invalid Traces dimensions");
  SparseGraph original, canonical;
  auto& g = original.data;
  auto& c = canonical.data;
  const std::size_t arcs = 2 * input.size();
  SG_ALLOC(g, n, std::max<std::size_t>(arcs, 1), "Traces input");
  g.nv = static_cast<int>(n);
  g.nde = arcs;
  std::fill_n(g.d, n, 0);
  for (const auto& edge : input) {
    const auto& row = edge.as_array();
    if (row.size() != 2) throw std::invalid_argument("Invalid Traces edge");
    const auto u = row[0].to_number<std::size_t>(), v = row[1].to_number<std::size_t>();
    if (u >= v || v >= n) throw std::invalid_argument("Invalid Traces endpoints");
    ++g.d[u];
    ++g.d[v];
  }
  g.v[0] = 0;
  for (std::size_t i = 1; i < n; ++i) g.v[i] = g.v[i - 1] + g.d[i - 1];
  std::vector<std::size_t> next(g.v, g.v + n);
  for (const auto& edge : input) {
    const auto& row = edge.as_array();
    const auto u = row[0].to_number<int>(), v = row[1].to_number<int>();
    g.e[next[u]++] = v;
    g.e[next[v]++] = u;
  }
  DEFAULTOPTIONS_TRACES(options);
  options.getcanon = TRUE;
  options.defaultptn = FALSE;
  TracesStats stats{};
  nauty_check(WORDSIZE, SETWORDSNEEDED(n), g.nv, NAUTYVERSIONID);
  Traces(&g, lab.data(), ptn.data(), orbits.data(), &options, &stats, &c);
  if (stats.errstatus || c.nv != g.nv || c.nde != arcs || !c.v || !c.d || (arcs && !c.e))
    throw std::runtime_error("Traces failed to produce a canonical graph");
  json::array order, edges;
  for (int v : lab) order.push_back(v);
  for (int u = 0; u < c.nv; ++u) {
    if (c.d[u] < 0 || c.v[u] > c.elen || static_cast<std::size_t>(c.d[u]) > c.elen - c.v[u])
      throw std::runtime_error("Invalid Traces canonical row");
    for (int i = 0; i < c.d[u]; ++i) {
      const auto v = c.e[c.v[u] + i];
      if (v < 0 || v >= c.nv || v == u) throw std::runtime_error("Invalid Traces canonical vertex");
      if (u < v) edges.push_back(json::array{u, v});
    }
  }
  return {{"order", order}, {"canonical_edges", edges}};
}
json::object execute(const json::object& request) {
  if(request.at("protocol").to_number<unsigned>()!=nauty_protocol_version || request.at("source_commit").as_string()!=nauty_source_commit)
    throw std::invalid_argument("Nauty protocol or source pin mismatch");
  const auto n=request.at("n").to_number<std::uint64_t>();
  if(n>INT32_MAX)throw std::invalid_argument("Nauty requires INT32_MAX vertices");
  const bool traces = request.at("traces").as_bool();
  if (traces && (request.at("directed").as_bool() || n < 2 || n > 4096))
    throw std::invalid_argument("Traces needs an undirected graph with 2..4096 vertices");
  if(!n)return {{"order",json::array{}},{"canonical_edges",json::array{}}};
  const int m=SETWORDSNEEDED(n);
  if(n*static_cast<std::uint64_t>(m)*sizeof(graph)>128*1024*1024)
    throw std::bad_alloc();
  const auto& colors=request.at("colors").as_array();
  if(colors.size()!=n)throw std::invalid_argument("Nauty color dimensions differ");
  const bool directed=request.at("directed").as_bool();
  std::vector<int> lab(n),ptn(n),orbits(n),codes;
  for(const auto& value:colors)codes.push_back(value.to_number<int>());
  std::iota(lab.begin(),lab.end(),0);
  std::stable_sort(lab.begin(),lab.end(),[&](int a,int b){return codes[a]<codes[b];});
  for(std::size_t i=0;i<n;++i)ptn[i]=(i+1<n && codes[lab[i]]==codes[lab[i+1]])?1:0;
  if (traces) return canonical_traces(request.at("edges").as_array(), lab, ptn, orbits);
  std::vector<graph> data(n*m),canon(n*m);
  EMPTYGRAPH(data.data(),m,n);
  for(const auto& value:request.at("edges").as_array()) {
    const auto& row=value.as_array();
    if(row.size()!=2)throw std::invalid_argument("Invalid nauty edge");
    auto u=row[0].to_number<std::uint64_t>(),v=row[1].to_number<std::uint64_t>();
    if(u>=n || v>=n || u==v)throw std::invalid_argument("Invalid nauty endpoint");
    if(directed)ADDONEARC(data.data(),u,v,m);else ADDONEEDGE(data.data(),u,v,m);
  }
  DEFAULTOPTIONS_GRAPH(undirected_options);
  DEFAULTOPTIONS_DIGRAPH(directed_options);
  auto options=directed?directed_options:undirected_options;
  options.getcanon=TRUE;options.defaultptn=FALSE;options.writeautoms=FALSE;
  statsblk stats{};nauty_check(WORDSIZE,m,n,NAUTYVERSIONID);
  densenauty(data.data(),lab.data(),ptn.data(),orbits.data(),&options,&stats,m,n,canon.data());
  if(stats.errstatus)throw std::runtime_error("Nauty canonical labeling failed");
  json::array order,edges;
  for(int value:lab)order.push_back(value);
  for(std::size_t u=0;u<n;++u)for(std::size_t v=0;v<n;++v)
    if((directed || u<v) && ISELEMENT(GRAPHROW(canon.data(),u,m),v))edges.push_back(json::array{u,v});
  return {{"order",order},{"canonical_edges",edges}};
}
}
int main(int argc,char** argv) {
  if(argc!=3)return 2;
  json::object response{{"protocol",nauty_protocol_version},{"source_commit",nauty_source_commit}};
  try { std::ifstream input(argv[1]);if(!input)throw std::runtime_error("Cannot read nauty request");
    const std::string text((std::istreambuf_iterator<char>(input)),{});
    response["result"]=execute(json::parse(text).as_object());response["ok"]=true;
  } catch(const std::bad_alloc&){response["ok"]=false;response["error_code"]="resource_limit";response["error"]="Nauty dense matrix exceeds 128 MiB per matrix or allocation failed";
  } catch(const std::invalid_argument& error){response["ok"]=false;response["error_code"]="unsupported_input";response["error"]=error.what();
  } catch(const std::exception& error){response["ok"]=false;response["error_code"]="backend_failure";response["error"]=error.what();}
  std::ofstream output(argv[2]);output<<json::serialize(response);return output?0:2;
}
