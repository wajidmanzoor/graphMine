// Conversion and result transport only; all graph algorithms call unchanged igraph.
#include <boost/json/src.hpp>
#include <igraph.h>
#include <cmath>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <string>
#include "igraph_protocol.hpp"
namespace {
namespace json=boost::json;
using namespace graphmine::runtime;
void checked(igraph_error_t code) {
  if(code==IGRAPH_ENOMEM)throw std::bad_alloc();
  if(code!=IGRAPH_SUCCESS)throw std::runtime_error(igraph_strerror(code));
}
struct Integers {
  igraph_vector_int_t value;
  explicit Integers(igraph_int_t n=0){checked(igraph_vector_int_init(&value,n));}
  ~Integers(){igraph_vector_int_destroy(&value);}
};
struct Reals {
  igraph_vector_t value;
  explicit Reals(igraph_int_t n=0){checked(igraph_vector_init(&value,n));}
  ~Reals(){igraph_vector_destroy(&value);}
};
struct Matrix {
  igraph_matrix_int_t value;
  Matrix(){checked(igraph_matrix_int_init(&value,0,0));}
  ~Matrix(){igraph_matrix_int_destroy(&value);}
};
struct Graph {
  igraph_t value;bool initialized=false;
  ~Graph(){if(initialized)igraph_destroy(&value);}
};
json::array integers(const igraph_vector_int_t& values) {
  json::array result;
  for(igraph_int_t i=0;i<igraph_vector_int_size(&values);++i)result.push_back(VECTOR(values)[i]);
  return result;
}
json::object execute(const json::object& request) {
  if(request.at("protocol").to_number<unsigned>()!=igraph_protocol_version || request.at("source_commit").as_string()!=igraph_source_commit)
    throw std::invalid_argument("igraph protocol or source pin mismatch");
  const auto n=request.at("n").to_number<std::uint64_t>();
  if(n>static_cast<std::uint64_t>(IGRAPH_INTEGER_MAX))throw std::invalid_argument("igraph integer vertex limit");
  const auto& rows=request.at("edges").as_array();
  if(rows.size()>static_cast<std::uint64_t>(IGRAPH_INTEGER_MAX)/2)throw std::invalid_argument("igraph integer edge limit");
  const bool directed=request.at("directed").as_bool(),weighted=request.at("weighted").as_bool();
  Integers edges(rows.size()*2);Reals weights(rows.size());
  for(std::size_t i=0;i<rows.size();++i) {
    const auto& row=rows[i].as_array();
    if(row.size()!=3)throw std::invalid_argument("Invalid igraph edge record");
    auto u=row[0].to_number<std::uint64_t>(),v=row[1].to_number<std::uint64_t>();
    if(u>=n || v>=n || u==v)throw std::invalid_argument("Invalid igraph endpoint");
    VECTOR(edges.value)[2*i]=u;VECTOR(edges.value)[2*i+1]=v;
    VECTOR(weights.value)[i]=row[2].to_number<double>();
  }
  Graph graph;checked(igraph_create(&graph.value,&edges.value,n,directed));graph.initialized=true;
  const std::string operation(request.at("operation").as_string());
  const auto& parameters=request.at("parameters").as_object();
  if(operation=="canonical") {
    const auto& values=parameters.at("colors").as_array();
    if(values.size()!=n)throw std::invalid_argument("Invalid igraph color dimensions");
    Integers colors(n),labeling,canonical_edges;
    for(std::size_t i=0;i<n;++i)VECTOR(colors.value)[i]=values[i].to_number<igraph_int_t>();
    checked(igraph_canonical_permutation(&graph.value,&colors.value,&labeling.value));
    // igraph 1.0.0's public API inverts the internal BLISS permutation:
    // labeling[new] is the original vertex, matching igraph_permute_vertices.
    Graph canonical;checked(igraph_permute_vertices(&graph.value,&canonical.value,&labeling.value));canonical.initialized=true;
    checked(igraph_get_edgelist(&canonical.value,&canonical_edges.value,false));
    json::array result_edges;
    for(igraph_int_t i=0;i<igraph_vector_int_size(&canonical_edges.value);i+=2) {
      auto u=VECTOR(canonical_edges.value)[i],v=VECTOR(canonical_edges.value)[i+1];
      if(!directed && u>v)std::swap(u,v);
      result_edges.push_back(json::array{u,v});
    }
    return {{"order",integers(labeling.value)},{"canonical_edges",result_edges}};
  }
  if(operation=="dominators") {
    Integers result;
    checked(igraph_dominator_tree(&graph.value,parameters.at("source").to_number<igraph_int_t>(),
                                  &result.value,nullptr,nullptr,IGRAPH_OUT));
    return {{"dominators",integers(result.value)}};
  }
  if (operation == "effective_size") {
    if (directed || weighted || n > 4096 || rows.size() > 32768)
      throw std::invalid_argument("Invalid igraph effective size input");
    Integers degree;
    Reals triangles, clustering;
    checked(igraph_degree(&graph.value, &degree.value, igraph_vss_all(), IGRAPH_ALL, IGRAPH_NO_LOOPS));
    checked(igraph_count_adjacent_triangles(&graph.value, &triangles.value, igraph_vss_all()));
    checked(igraph_transitivity_local_undirected(&graph.value, &clustering.value, igraph_vss_all(),
                                               IGRAPH_TRANSITIVITY_ZERO));
    if (igraph_vector_size(&triangles.value) != static_cast<igraph_int_t>(n) ||
        igraph_vector_size(&clustering.value) != static_cast<igraph_int_t>(n))
      throw std::runtime_error("Incomplete igraph local statistics");
    json::array counts, coefficients;
    for (std::size_t i = 0; i < n; ++i) {
      const double count = VECTOR(triangles.value)[i], coefficient = VECTOR(clustering.value)[i];
      if (!std::isfinite(count) || !std::isfinite(coefficient))
        throw std::runtime_error("Nonfinite igraph local statistics");
      counts.push_back(count);
      coefficients.push_back(coefficient);
    }
    return {{"degrees", integers(degree.value)}, {"triangles", counts}, {"clustering", coefficients}};
  }
  if(operation=="constraint") {
    Reals result;
    checked(igraph_constraint(&graph.value,&result.value,igraph_vss_all(),weighted?&weights.value:nullptr));
    json::array scores;
    for(igraph_int_t i=0;i<igraph_vector_size(&result.value);++i) {
      const double x=VECTOR(result.value)[i];scores.push_back(std::isfinite(x)?json::value(x):json::value(nullptr));
    }
    return {{"scores",scores}};
  }
  if(operation=="triads") {
    if(static_cast<long double>(n)*(n? n-1:0)*(n>1? n-2:0)/6>9007199254740991.L)
      throw std::invalid_argument("Triad census count may exceed exact float64 integers");
    Reals result;checked(igraph_triad_census(&graph.value,&result.value));
    json::array counts;
    for(igraph_int_t i=0;i<igraph_vector_size(&result.value);++i) {
      const double x=VECTOR(result.value)[i];
      if(!std::isfinite(x) || x<0 || std::floor(x)!=x)throw std::runtime_error("Invalid upstream triad count");
      counts.push_back(static_cast<std::uint64_t>(x));
    }
    return {{"counts",counts}};
  }
  if(operation=="fastgreedy" || operation=="girvan_newman" || operation=="walktrap") {
    if(directed)throw std::invalid_argument("igraph community profiles require undirected input");
    Integers membership;Reals modularity;Matrix merges;
    if(operation=="fastgreedy") {
      checked(igraph_community_fastgreedy(&graph.value,weighted?&weights.value:nullptr,&merges.value,&modularity.value,&membership.value));
      // At this pin the membership shortcut omits the last hierarchy cut from
      // its best-join comparison (a triangle exposes this). Use the upstream
      // trajectory and upstream conversion APIs; the algorithm stays unchanged.
      if(igraph_vector_size(&modularity.value)>0)
        checked(igraph_community_to_membership(&merges.value,n,
          igraph_vector_which_max(&modularity.value),&membership.value,nullptr));
    } else if(operation=="walktrap")
      checked(igraph_community_walktrap(&graph.value,weighted?&weights.value:nullptr,4,&merges.value,&modularity.value,&membership.value));
    else {
      igraph_bool_t connected=false;checked(igraph_is_connected(&graph.value,&connected,IGRAPH_WEAK));
      if(!connected || n<2)throw std::invalid_argument("igraph Girvan-Newman requires connected input with at least two vertices");
      checked(igraph_community_edge_betweenness(&graph.value,nullptr,nullptr,&merges.value,nullptr,&modularity.value,&membership.value,false,nullptr,nullptr));
    }
    if(parameters.contains("community_count") && !parameters.at("community_count").is_null()) {
      const auto count=parameters.at("community_count").to_number<igraph_int_t>();
      if(count<1 || count>static_cast<igraph_int_t>(n) || static_cast<igraph_int_t>(n)-count>igraph_matrix_int_nrow(&merges.value))
        throw std::invalid_argument("The upstream hierarchy has no partition at the requested community count");
      checked(igraph_community_to_membership(&merges.value,n,n-count,&membership.value,nullptr));
    }
    return {{"assignment",integers(membership.value)}};
  }
  throw std::invalid_argument("Unknown igraph operation");
}
}
int main(int argc,char** argv) {
  if(argc!=3)return 2;
  igraph_set_error_handler(&igraph_error_handler_ignore);
  igraph_set_warning_handler(&igraph_warning_handler_ignore);
  json::object response{{"protocol",igraph_protocol_version},{"source_commit",igraph_source_commit}};
  try {
    std::ifstream input(argv[1]);if(!input)throw std::runtime_error("Cannot read igraph request");
    const std::string text((std::istreambuf_iterator<char>(input)),{});
    response["result"]=execute(json::parse(text).as_object());response["ok"]=true;
  } catch(const std::bad_alloc&){response["ok"]=false;response["error_code"]="resource_limit";response["error"]="igraph allocation failed";
  } catch(const std::invalid_argument& error){response["ok"]=false;response["error_code"]="unsupported_input";response["error"]=error.what();
  } catch(const std::exception& error){response["ok"]=false;response["error_code"]="backend_failure";response["error"]=error.what();}
  std::ofstream output(argv[2]);output<<json::serialize(response);return output?0:2;
}
