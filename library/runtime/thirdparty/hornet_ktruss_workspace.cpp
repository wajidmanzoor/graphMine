// Adapt only the host workspace allocator used by cuStinger::initialize.
// BatchUpdate::bind mirrors every arc before markUniqueKernel de-duplicates
// the batch. Its flag array needs space for both entries, even if every
// original directed arc is deleted. CUB scans also read the trailing degree.
#include "Core/cuStinger.hpp"
namespace xlib {
namespace detail {
inline void cuMallocAux(const char* file, int line, const char* fn, bool*& ptr, size_t count) {
  cuMallocAux<bool>(file, line, fn, ptr, count * 2);
}
inline void cuMallocAux(const char* file, int line, const char* fn, int*& ptr, size_t count) {
  cuMallocAux<int>(file, line, fn, ptr, count);
  xlib::__cudaErrorHandler(cudaMemset(ptr, 0, count * sizeof(int)), "cudaMemset", file, line, fn);
}
}  // namespace detail
}  // namespace xlib
#include "custinger/src/Core/cuStinger.cpp"
