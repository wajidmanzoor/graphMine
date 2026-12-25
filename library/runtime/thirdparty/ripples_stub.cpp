#include "internal.hpp"
namespace graphmine::runtime {
bool ripples_compiled() noexcept{return false;}
json::object ripples_call(std::size_t,const json::array&,bool,bool,const std::string&,const json::object&,Work&){throw Failure("backend_unavailable","ripples was not compiled");}
}
