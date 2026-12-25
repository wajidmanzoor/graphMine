#pragma once
#include "graphvite_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
bool graphvite_compiled() noexcept;
json::object graphvite_embedding(const Graph&, const json::object&, int, Work&);
}  // namespace graphmine::runtime
