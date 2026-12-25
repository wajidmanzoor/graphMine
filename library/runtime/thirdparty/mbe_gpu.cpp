#include "mbe_gpu.hpp"
#include "isolated_gpu.hpp"
#include <fstream>
#include <set>

namespace graphmine::runtime {
bool mbe_gpu_compiled() noexcept { return true; }

bool mbe_gpu_memberships(const BipartiteInput& input, int device, Work& work,
                         const BicliqueVisitor& visit) {
  const auto reason = mbe_gpu_limit(input);
  if (!reason.empty()) throw Failure("unsupported_input", reason);
  std::vector<VertexIndex> rows, cols;
  for (VertexIndex i = 0; i < input.left.size(); ++i)
    if (!input.adjacency[i].empty()) (input.left[i] ? rows : cols).push_back(i);
  const bool transpose = rows.size() > cols.size();
  if (transpose) rows.swap(cols);
  std::vector<unsigned> masks;
  for (auto v : cols) {
    unsigned mask = 0;
    for (auto u : input.adjacency[v]) {
      work.tick();
      const auto it = std::lower_bound(rows.begin(), rows.end(), u);
      if (it == rows.end() || *it != u)
        throw Failure("correctness_mismatch", "Invalid MBE-GPU side map");
      mask |= 1u << (it - rows.begin());
    }
    masks.push_back(mask);
  }
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out << rows.size() << ' ' << cols.size() << '\n';
    for (const auto mask : masks) out << mask << '\n';
    if (!out.flush()) throw Failure("backend_failure", "Could not write MBE-GPU request");
  }
  invoke_gpu_worker("mbe-gpu-bitset", mbe_gpu_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::string pin;
  unsigned count;
  const unsigned full = (1u << rows.size()) - 1;
  if (!(in >> pin >> count) || pin != graphmine_mbe_gpu::pin || count > full || (!count && full))
    throw Failure("backend_failure", "Invalid MBE-GPU header");
  std::set<unsigned> seen;
  bool complete = true;
  for (unsigned k = 0; k < count; ++k) {
    work.tick(rows.size() + cols.size());
    unsigned mask;
    if (!(in >> mask) || !mask || mask > full || !seen.insert(mask).second)
      throw Failure("correctness_mismatch", "Invalid or repeated MBE-GPU membership");
    std::vector<VertexIndex> side, opposite;
    for (std::size_t i = 0; i < rows.size(); ++i)
      if ((mask >> i) & 1u) side.push_back(rows[i]);
    // All common neighbors belong to the other side. Their intersection
    // must recover exactly the bitmap emitted by the original search.
    unsigned closure = full;
    for (std::size_t j = 0; j < cols.size(); ++j)
      if ((mask & masks[j]) == mask) {
        opposite.push_back(cols[j]);
        closure &= masks[j];
      }
    if (opposite.empty() || closure != mask)
      throw Failure("correctness_mismatch", "Non-maximal MBE-GPU membership");
    if (transpose) side.swap(opposite);
    if (complete) complete = visit(side, opposite);
  }
  if (!(in >> std::ws).eof()) throw Failure("backend_failure", "Trailing MBE-GPU data");
  return complete;
}
}  // namespace graphmine::runtime
