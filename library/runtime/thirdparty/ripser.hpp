#pragma once
#include "internal.hpp"
#include "exact_number.hpp"
namespace graphmine::runtime {
bool ripser_compiled() noexcept;
bool ripserpp_compiled() noexcept;
json::object ripser_persistence(std::size_t,const std::map<std::pair<VertexIndex,VertexIndex>,Exact>&,
    std::uint64_t,std::uint64_t,const std::optional<Exact>&,const std::string&,int,Work&);
}
