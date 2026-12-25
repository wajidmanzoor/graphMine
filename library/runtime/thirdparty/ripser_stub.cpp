#include "ripser.hpp"
namespace graphmine::runtime {
bool ripser_compiled() noexcept {return false;}
bool ripserpp_compiled() noexcept {return false;}
json::object ripser_persistence(std::size_t,const std::map<std::pair<VertexIndex,VertexIndex>,Exact>&,
    std::uint64_t,std::uint64_t,const std::optional<Exact>&,const std::string&,int,Work&) {
  throw Failure("backend_unavailable","Original Ripser workers are not compiled");
}
}
