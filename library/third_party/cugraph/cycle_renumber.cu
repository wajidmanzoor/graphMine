// Instantiate only the two single-device helpers the distribution hides.
#include "structure/renumber_utils_impl.cuh"

namespace cugraph {
template void renumber_ext_vertices<int32_t, false>(
    raft::handle_t const&, int32_t*, size_t, int32_t const*, int32_t, int32_t, bool);
template void unrenumber_int_vertices<int32_t, false>(
    raft::handle_t const&, int32_t*, size_t, int32_t const*, raft::host_span<int32_t const>, bool);
}  // namespace cugraph
