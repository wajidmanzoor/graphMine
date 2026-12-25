#pragma once
#include "internal.hpp"
namespace graphmine::runtime {
json::object gpu_paths(const std::string&, bool, const Graph&, const json::object&, int, Work&);
}
