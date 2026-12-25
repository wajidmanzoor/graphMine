#include "internal.hpp"
namespace graphmine::runtime {
bool gbolt_compiled() noexcept { return false; }
std::string gbolt_call(const std::string&, double, Work&) { throw Failure("backend_unavailable", "gBolt was not compiled"); }
}
