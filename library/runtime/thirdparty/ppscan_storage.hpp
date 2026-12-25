#pragma once
#include <atomic>
#include <cstdint>
#include <cstdlib>

// ppSCAN-release/ThreadSafeDisjointSet.h allocates its uint64_t atomic
// array with new[] but calls unqualified free. Match precisely that type
// without changing the original source or other deallocation functions.
inline void free(std::atomic<std::uint64_t>* data) noexcept { delete[] data; }
