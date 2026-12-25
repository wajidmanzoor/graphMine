#include "matchmaker2.hpp"
#include "isolated_gpu.hpp"
#include <fstream>
#include <map>

namespace graphmine::runtime {
bool matchmaker2_compiled() noexcept { return true; }

MatchmakerResult matchmaker2_cardinality(const std::vector<bool>& left, const MatchingEdges& edges,
                                        int device, Work& work) {
  namespace mm = graphmine_matchmaker2;
  int cols = 0, rows = 0;
  std::vector<int> dense(left.size());
  for (std::size_t v = 0; v < left.size(); ++v) dense[v] = left[v] ? cols++ : rows++;
  if (cols < 1 || cols > mm::max_side || rows < 1 || rows > mm::max_side || edges.size() > mm::max_edges)
    throw Failure("unsupported_input", "Matchmaker2 requires 1..256 per side and at most 8192 simple edges");
  std::map<std::pair<int, int>, std::size_t> original;
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out << mm::pin << ' ' << cols << ' ' << rows << ' ' << edges.size() << '\n';
    for (std::size_t i = 0; i < edges.size(); ++i) {
      work.tick();
      const auto& edge = edges[i];
      int c = dense[edge.u], r = dense[edge.v];
      original.emplace(std::make_pair(c, r), i);
      out << c << ' ' << r << '\n';
    }
    if (!out.flush()) throw Failure("backend_failure", "Cannot write Matchmaker2 request");
  }
  invoke_gpu_worker("matchmaker2", matchmaker2_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::string revision;
  int nc, nr;
  if (!(in >> revision >> nc >> nr) || revision != mm::pin || cols != nc || rows != nr)
    throw Failure("backend_failure", "Invalid Matchmaker2 response header");
  std::vector<int> column(cols), row(rows), level(cols);
  for (int c = 0; c < cols; ++c)
    if (!(in >> column[c] >> level[c]) || column[c] < -1 || column[c] >= rows ||
        level[c] < -cols || level[c] >= rows)
      throw Failure("backend_failure", "Invalid Matchmaker2 column");
  for (int r = 0; r < rows; ++r)
    if (!(in >> row[r]) || row[r] < -1 || row[r] >= cols)
      throw Failure("backend_failure", "Invalid Matchmaker2 row");
  if (!(in >> std::ws).eof()) throw Failure("backend_failure", "Trailing Matchmaker2 data");
  MatchmakerResult result;
  for (int c = 0; c < cols; ++c) {
    work.tick();
    if (column[c] == -1) continue;
    auto found = original.find({c, column[c]});
    if (found == original.end() || row[column[c]] != c)
      throw Failure("correctness_mismatch", "Matchmaker2 returned a nonedge or nonmutual match");
    result.chosen.push_back(found->second);
  }
  for (int r = 0; r < rows; ++r)
    if (row[r] >= 0 && column[row[r]] != r)
      throw Failure("correctness_mismatch", "Matchmaker2 returned an inconsistent reverse match");

  // The final upstream search marks reached columns with negative levels.
  // Unreached columns and all neighbors of reached columns cover every edge.
  // Equal cover and matching cardinalities certify both witnesses.
  std::vector<bool> covered(left.size(), false);
  for (VertexIndex v = 0; v < left.size(); ++v)
    if (left[v] && level[dense[v]] >= 0) covered[v] = true;
  for (const auto& e : edges) {
    work.tick();
    if (!covered[e.u]) covered[e.v] = true;
  }
  for (VertexIndex v = 0; v < left.size(); ++v)
    if (covered[v]) result.cover.push_back(v);
  if (result.cover.size() != result.chosen.size())
    throw Failure("correctness_mismatch", "Matchmaker2 cover failed the maximum cardinality check");
  work.output(result.cover.size());
  return result;
}
}  // namespace graphmine::runtime
