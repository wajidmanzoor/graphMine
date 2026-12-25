#include "graphminer.hpp"
#include "graphminer_fsm_protocol.hpp"
#include "frequent_input.hpp"
#include "isolated_gpu.hpp"

#include <algorithm>
#include <fstream>
#include <locale>

namespace graphmine::runtime {
std::vector<GraphMinerImages> graphminer_patterns(const FrequentInput& host, std::uint64_t maximum,
                                                 std::uint64_t support, const std::string& backend,
                                                 int device, Work& work) {
  namespace wire = graphmine_graphminer;
  const auto n = host.labels.size(), m = host.edges.size();
  if (!wire::supported(backend) || host.directed || n < 2 || n > wire::fsm_vertices ||
      !m || m > wire::fsm_edges || !support || !maximum || maximum > 2)
    throw Failure("unsupported_input", "GPU pattern mining needs 2..64 undirected vertices, "
                  "1..256 simple edges and max_pattern_edges of 1 or 2");
  work.tick(n + m);
  std::map<std::string, std::size_t> lookup;
  std::vector<json::value> labels;
  std::vector<std::size_t> codes;
  for (const auto& label : host.labels) {
    const auto index = lookup.emplace(label.as_string(), labels.size());
    if (index.second) labels.push_back(label);
    codes.push_back(index.first->second);
  }
  const auto q = labels.size();
  if (q > wire::fsm_labels)
    throw Failure("unsupported_input", "GPU pattern mining accepts at most six vertex labels");
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    // Any threshold above n is unattainable. Keep the public value unchanged.
    out << wire::fsm_version << ' ' << wire::pin << ' ' << n << ' ' << m << ' ' << q
        << ' ' << maximum << ' ' << std::min<std::uint64_t>(n + 1, support) << '\n';
    for (auto c : codes) out << c << '\n';
    for (const auto& e : host.edges) out << std::min(e.u, e.v) << ' ' << std::max(e.u, e.v) << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write GraphMiner pattern request");
  }
  invoke_gpu_worker(wire::fsm_worker(backend), graphminer_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  int version;
  std::size_t vertices, edges, classes;
  std::string pin, method, tail;
  if (!(in >> version >> pin >> method >> vertices >> edges >> classes) ||
      version != wire::fsm_version || pin != wire::pin || method != backend ||
      vertices != n || edges != m || classes != q)
    throw Failure("backend_failure", "Invalid GPU pattern header");
  std::vector<GraphMinerImages> result;
  std::set<std::vector<std::size_t>> seen;
  for (;;) {
    std::size_t length;
    if (!(in >> length) || length > maximum + 1)
      throw Failure("backend_failure", "Invalid GPU pattern size");
    if (!length) break;
    GraphMinerImages pattern;
    std::vector<std::size_t> key;
    for (std::size_t i = 0; i < length; ++i) {
      std::uint64_t mask;
      std::size_t label;
      if (!(in >> label >> mask) || label >= q || !mask || (n < 64 && (mask >> n)))
        throw Failure("correctness_mismatch", "Invalid GPU pattern image set");
      key.push_back(label);
      pattern.labels.push_back(labels[label]);
      auto& domain = pattern.domains.emplace_back();
      for (VertexIndex v = 0; v < n; ++v) {
        work.tick();
        if (!(mask & (std::uint64_t(1) << v))) continue;
        if (codes[v] != label) throw Failure("correctness_mismatch", "Image has the wrong label");
        domain.insert(v);
      }
      if (domain.size() < support) throw Failure("correctness_mismatch", "Insufficient pattern support");
    }
    if (key.front() > key.back() || !seen.insert(key).second ||
        (key.front() == key.back() && pattern.domains.front() != pattern.domains.back()))
      throw Failure("correctness_mismatch", "Inconsistent symmetric GPU pattern");
    result.push_back(std::move(pattern));
  }
  if (in >> tail || !in.eof()) throw Failure("backend_failure", "Unexpected GPU pattern data");
  return result;
}
}  // namespace graphmine::runtime
