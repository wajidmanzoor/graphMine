#pragma once
#include <cugraph/graph_view.hpp>
#include <raft/core/handle.hpp>
#include <rmm/device_uvector.hpp>
#include <cuda_runtime.h>
#include <limits>
#include <stdexcept>
#include <vector>

namespace graphmine::fork_worker {
// The graph_view borrows both spans. Keep the backing storage and RAFT
// stream alive until enumeration and all batch copies have finished.
class DeviceGraph {
 public:
  using View = cugraph::graph_view_t<int, int, false, false>;
  raft::handle_t handle;
  DeviceGraph(const std::vector<std::uint64_t>& offsets, const std::vector<int>& indices)
      : offsets_(offsets.size(), handle.get_stream()), indices_(indices.size(), handle.get_stream()) {
    if (offsets.empty() || offsets.back() != indices.size() ||
        indices.size() > std::numeric_limits<int>::max())
      throw std::invalid_argument("Invalid 32-bit private worker CSR");
    std::vector<int> starts(offsets.begin(), offsets.end());
    copy(offsets_.data(), starts.data(), starts.size(), cudaMemcpyHostToDevice);
    copy(indices_.data(), indices.data(), indices.size(), cudaMemcpyHostToDevice);
    handle.sync_stream();
  }
  View view() const {
    return View({offsets_.data(), offsets_.size()}, {indices_.data(), indices_.size()},
                {static_cast<int>(offsets_.size() - 1), static_cast<int>(indices_.size()), {true, false}});
  }
  void copy(int* dst, const int* src, std::size_t size, cudaMemcpyKind kind) const {
    if (!size) return;
    auto error = cudaMemcpyAsync(dst, src, sizeof(int) * size, kind, handle.get_stream().get());
    if (error != cudaSuccess) throw std::runtime_error(cudaGetErrorString(error));
  }

 private:
  rmm::device_uvector<int> offsets_, indices_;
};
}  // namespace graphmine::fork_worker
