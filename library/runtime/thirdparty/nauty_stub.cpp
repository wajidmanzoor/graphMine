#include "internal.hpp"
namespace graphmine::runtime {
bool nauty_compiled() noexcept { return false; }
json::object nauty_call(std::size_t,const json::array&,const json::array&,bool,bool,Work&){throw Failure("backend_unavailable","Nauty was not compiled");}
}
