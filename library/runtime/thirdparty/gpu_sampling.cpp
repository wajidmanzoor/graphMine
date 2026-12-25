#include "gpu_sampling.hpp"
#include "isolated_gpu.hpp"
#include <fstream>
#include <iomanip>
#include <limits>
#include <random>

namespace graphmine::runtime {
bool skywalker_compiled() noexcept {
#ifdef GRAPHMINE_WITH_SKYWALKER
  return true;
#else
  return false;
#endif
}
bool csaw_compiled() noexcept {
#ifdef GRAPHMINE_WITH_CSAW
  return true;
#else
  return false;
#endif
}
bool nextdoor_compiled() noexcept {
#ifdef GRAPHMINE_WITH_NEXTDOOR
  return true;
#else
  return false;
#endif
}

namespace {
namespace sw = graphmine_skywalker;
namespace nd = graphmine_nextdoor;
namespace cs = graphmine_csaw;
struct Choice {
  VertexIndex target;
  VertexIndex position;
  Exact weight;
};
using Rows = std::vector<std::vector<Choice>>;

struct Sampler {
  const char* name;
  const char* pin;
  bool (*compiled)() noexcept;
  unsigned vertices, degree, jobs, steps, fanout, offsets;
};

Sampler profile(const std::string& backend, std::size_t n, std::size_t jobs,
                std::uint64_t steps, bool walk) {
  const Sampler sw_profile{"skywalker", sw::pin, skywalker_compiled, sw::vertices,
      sw::degree, sw::jobs, sw::steps, sw::steps, sw::stream_offsets};
  const Sampler nd_profile{"nextdoor", nd::pin, nextdoor_compiled, nd::vertices,
      nd::degree, nd::jobs, nd::steps, nd::fanout, nd::stream_offsets};
  if (!gpu_sampling_backend(backend)) throw Failure("invalid_input", "Unknown sampling worker");
  const Sampler cs_profile{"c-saw", cs::pin, csaw_compiled, cs::vertices,
      cs::degree, cs::jobs, cs::steps, cs::steps, 0};
  const auto solver = backend == "skywalker" ? sw_profile : backend == "nextdoor" ? nd_profile : cs_profile;
  if (!solver.compiled()) throw Failure("backend_unavailable", backend + " is disabled");
  if (!n || n > solver.vertices || !jobs || jobs > solver.jobs ||
      !steps || steps > (walk ? solver.steps : solver.fanout))
    throw Failure("unsupported_input", backend + " dimensions exceed the sampling profile");
  return solver;
}

void write_alias_masses(std::ostream& out, const std::vector<Choice>& row, Work& work) {
  Exact total = 0;
  for (const auto& arc : row) total += arc.weight;
  unsigned light = 0, heavy = 0;
  for (const auto& arc : row) {
    work.tick();
    const Exact scaled = arc.weight * row.size() * sw::scale / total;
    const unsigned mass = scaled.convert_to<unsigned>();
    if (scaled != mass || !mass)
      throw Failure("unsupported_input", "Skywalker requires exact 16-bit fractional alias masses");
    light += mass < sw::scale;
    heavy += mass > sw::scale;
    out << ' ' << arc.target << ' ' << mass;
  }
  if (light > 1 || heavy > 1)
    throw Failure("unsupported_input", "Skywalker permits at most one light and one heavy column per row");
}

void write_csaw_masses(std::ostream& out, const std::vector<Choice>& row, Work& work) {
  Exact total = 0;
  bool uniform = true;
  for (const auto& arc : row) {
    total += arc.weight;
    uniform = uniform && arc.weight == row.front().weight;
  }
  for (const auto& arc : row) {
    work.tick();
    const Exact scaled = uniform ? Exact(1) : Exact(arc.weight * cs::scale / total);
    const auto mass = scaled.convert_to<unsigned>();
    if (!mass || mass != scaled)
      throw Failure("unsupported_input", "C-SAW probabilities must be uniform or integer multiples of 1/65536");
    out << ' ' << arc.target << ' ' << mass;
  }
}

void write_nextdoor_weights(std::ostream& out, const std::vector<Choice>& row, Work& work) {
  for (const auto& arc : row) {
    work.tick();
    if (arc.weight < Exact(1) / 65536 || arc.weight > 65536)
      throw Failure("unsupported_input", "NextDoor requires positive weights in [1/65536,65536]");
    const auto weight = arc.weight.convert_to<float>();
    if (arc.weight != Exact(weight))
      throw Failure("unsupported_input", "NextDoor requires exactly representable float32 weights");
    out << ' ' << arc.target << ' ' << std::setprecision(std::numeric_limits<float>::max_digits10) << weight;
  }
}

GpuSamplingResult sampling_call(const Sampler& solver, const Rows& rows, const std::vector<VertexIndex>& starts,
                               std::uint64_t steps, std::uint64_t seed, bool walk,
                               int device, Work& work) {
  detail::isolated::TempDirectory temp;
  const char* mode = walk ? "walk" : "sample";
  std::vector<std::size_t> offsets{0};
  for (const auto& row : rows) {
    if (row.size() > solver.degree)
      throw Failure("unsupported_input", "Row exceeds the GPU sampler degree limit");
    offsets.push_back(offsets.back() + row.size());
  }
  if (!offsets.back()) throw Failure("unsupported_input", "GPU sampling requires at least one eligible arc");
  if (!walk)
    for (auto u : starts)
      if (rows.at(u).empty())
        throw Failure("unsupported_input", "GPU sampling requires positive mass for every seed");
  work.output(starts.size() * (steps + (walk ? 1 : 0)));
  work.tick(starts.size() * steps);
  {
    std::ofstream out(temp.path / "request");
    // Skywalker and NextDoor initialize streams by thread index.
    // C-SAW accepts the original 64-bit seed directly.
    const auto offset = solver.offsets ? std::mt19937_64(seed)() % solver.offsets : seed;
    out << mode << ' ' << rows.size() << ' ' << offsets.back() << ' ' << starts.size()
        << ' ' << steps << ' ' << offset << '\n';
    for (const auto& row : rows) {
      out << row.size();
      if (std::string_view(solver.name) == "skywalker") write_alias_masses(out, row, work);
      else if (std::string_view(solver.name) == "c-saw") write_csaw_masses(out, row, work);
      else write_nextdoor_weights(out, row, work);
      out << '\n';
    }
    for (const auto start : starts) out << start << '\n';
    if (!out.flush()) throw Failure("backend_failure", "Could not write GPU sampling starts");
  }
  invoke_gpu_worker(solver.name, solver.compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::string pin, operation, trailing;
  std::size_t batches, arcs;
  if (!(in >> pin >> operation) || pin != solver.pin)
    throw Failure("backend_failure", "Invalid GPU sampling worker response");
  if (operation == "endpoint")
    throw Failure("unsupported_input", "GPU sampling stream reached a forbidden upper endpoint");
  if (operation != mode || !(in >> batches >> arcs) || batches != starts.size() || arcs != offsets.back())
    throw Failure("backend_failure", "Mismatched GPU sampling dimensions");
  GpuSamplingResult result;
  for (const auto u : starts) {
    work.tick();
    std::size_t count, start;
    if (!(in >> count >> start) || start != u || count > steps || (!walk && count != steps))
      throw Failure("correctness_mismatch", "Invalid GPU sampling batch or length");
    auto& row = result.emplace_back();
    if (walk) row.push_back(u);
    for (std::size_t j = 0; j < count; ++j) {
      std::size_t choice;
      if (!(in >> choice)) throw Failure("backend_failure", "Missing GPU sampling draw");
      if (walk) {
        if (choice >= rows.size()) throw Failure("correctness_mismatch", "Invalid GPU sampling vertex");
        row.push_back(choice);
      } else {
        if (choice < offsets[u] || choice >= offsets[u+1])
          throw Failure("correctness_mismatch", "Invalid GPU sampling edge instance");
        row.push_back(rows[u][choice - offsets[u]].position);
      }
    }
  }
  if (in >> trailing) throw Failure("backend_failure", "Unexpected GPU sampling output");
  return result;
}
}  // namespace

GpuSamplingResult gpu_walks(const std::string& backend, const WalkAdjacency& adjacency, const std::vector<VertexIndex>& starts,
                                std::uint64_t length, std::uint64_t seed, int device, Work& work) {
  const auto solver = profile(backend, adjacency.size(), starts.size(), length, true);
  Rows rows(adjacency.size());
  for (VertexIndex u = 0; u < rows.size(); ++u)
    for (const auto& [v, weight] : adjacency[u]) {
      work.tick();
      if (weight > 0) rows[u].push_back({v, 0, weight});
    }
  return sampling_call(solver, rows, starts, length, seed, true, device, work);
}

GpuSamplingResult gpu_sample(const std::string& backend, const SamplingInput& input, const std::vector<VertexIndex>& seeds,
                                 std::uint64_t fanout, std::uint64_t seed, int device, Work& work) {
  const auto solver = profile(backend, input.adjacency.size(), seeds.size(), fanout, false);
  Rows rows(input.adjacency.size());
  for (const auto u : seeds) {
    if (!rows[u].empty()) continue;
    const auto& choices = input.adjacency[u];
    if (choices.size() > UINT32_MAX)
      throw Failure("unsupported_input", "GPU sampling requires 32-bit local edge indices");
    for (std::size_t i = 0; i < choices.size(); ++i) {
      work.tick();
      if (choices[i].weight > 0) rows[u].push_back({choices[i].vertex, static_cast<VertexIndex>(i), choices[i].weight});
    }
  }
  return sampling_call(solver, rows, seeds, fanout, seed, false, device, work);
}
}  // namespace graphmine::runtime
