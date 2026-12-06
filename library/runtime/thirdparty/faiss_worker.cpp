// JSON/row-major tensor conversion only; HNSW insertion/search remain upstream.
#include <boost/json/src.hpp>
#include <faiss/IndexHNSW.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <set>
#include <stdexcept>
#include <vector>
#include "faiss_protocol.hpp"
namespace {
namespace json=boost::json;
using namespace graphmine::runtime;
json::object execute(const json::object& request) {
  if(request.at("protocol").to_number<unsigned>()!=faiss_protocol_version || request.at("source_commit").as_string()!=faiss_source_commit)
    throw std::invalid_argument("FAISS protocol or source pin mismatch");
  const auto& rows=request.at("vectors").as_array();
  const auto n=rows.size(),dimension=request.at("dimension").to_number<std::size_t>(),k=request.at("k").to_number<std::size_t>();
  if(n==0 || n>INT32_MAX || k>=n || dimension==0 || dimension>65536)
    throw std::invalid_argument("Unsupported FAISS tensor dimensions");
  if(k==0)return {{"neighbors",json::array(n,json::array{})},{"ef_search",0},{"hnsw_m",32},{"ef_construction",80}};
  std::vector<float> input;input.reserve(n*dimension);
  for(const auto& row:rows) {
    if(!row.is_array() || row.as_array().size()!=dimension)throw std::invalid_argument("Invalid feature width");
    for(const auto& value:row.as_array()) {
      const double x=value.to_number<double>();
      if(!std::isfinite(x) || std::abs(x)>1e15)throw std::invalid_argument("FAISS feature magnitude exceeds 1e15");
      input.push_back(static_cast<float>(x));
    }
  }
  faiss::IndexHNSWFlat index(dimension,32,faiss::METRIC_L2);
  index.hnsw.efConstruction=80;
  index.hnsw.efSearch=std::max<std::size_t>(32,k+1);
  index.add(n,input.data());
  const auto width=k+1;
  std::vector<faiss::idx_t> neighbors(n*width);
  std::vector<float> distances(n*width);
  json::array result;
  for(;;) {
    index.search(n,input.data(),width,distances.data(),neighbors.data());
    result.clear();bool complete=true;
    for(std::size_t i=0;i<n;++i) {
      std::set<faiss::idx_t> seen;json::array row;
      for(std::size_t j=0;j<width;++j) {
        const auto id=neighbors[i*width+j];
        if(id>=0 && static_cast<std::size_t>(id)<n && id!=static_cast<faiss::idx_t>(i) && seen.insert(id).second)row.push_back(id);
      }
      if(row.size()<k)complete=false;
      result.push_back(row);
    }
    if(complete)break;
    if(static_cast<std::size_t>(index.hnsw.efSearch)>=n)throw std::runtime_error("FAISS returned too few distinct non-self neighbors");
    index.hnsw.efSearch=std::min<std::size_t>(n,2ull*index.hnsw.efSearch);
  }
  return {{"neighbors",result},{"ef_search",index.hnsw.efSearch},{"hnsw_m",32},{"ef_construction",80}};
}
}
int main(int argc,char** argv) {
  if(argc!=3)return 2;
  json::object response{{"protocol",faiss_protocol_version},{"source_commit",faiss_source_commit}};
  try {std::ifstream input(argv[1]);if(!input)throw std::runtime_error("Cannot read FAISS request");
    const std::string text((std::istreambuf_iterator<char>(input)),{});
    response["result"]=execute(json::parse(text).as_object());response["ok"]=true;
  }catch(const std::bad_alloc&){response["ok"]=false;response["error_code"]="resource_limit";response["error"]="FAISS allocation failed";
  }catch(const std::invalid_argument& error){response["ok"]=false;response["error_code"]="unsupported_input";response["error"]=error.what();
  }catch(const std::exception& error){response["ok"]=false;response["error_code"]="backend_failure";response["error"]=error.what();}
  std::ofstream output(argv[2]);output<<json::serialize(response);return output?0:2;
}
