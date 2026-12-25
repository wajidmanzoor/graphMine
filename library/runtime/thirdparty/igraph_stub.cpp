#include "internal.hpp"
namespace graphmine::runtime {
bool igraph_compiled() noexcept{return false;}
json::object igraph_call(std::size_t,const json::array&,bool,bool,const std::string&,const json::object&,Work&){throw Failure("backend_unavailable","igraph was not compiled");}
}
