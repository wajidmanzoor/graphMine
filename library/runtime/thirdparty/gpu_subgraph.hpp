#pragma once

#include "pattern_match.hpp"
#include "isolated_gpu.hpp"

#include <algorithm>
#include <fstream>
#include <locale>

namespace graphmine::runtime::gpu_subgraph {
using namespace family_util;

struct Solver {
  const char* backend;
  const char* pin;
  bool (*compiled)() noexcept;
  bool (*bounded)(std::size_t, std::size_t);
  std::size_t max_rows;
  bool allow_label_equality;
};

[[noreturn]] inline void invalid() {
  throw Failure("correctness_mismatch", "GPU tuple set differs from the complete mapping certificate");
}

struct Simple {
  std::vector<std::size_t> colors;
  std::vector<std::pair<VertexIndex, VertexIndex>> links;
  std::vector<int> degrees;

  Simple(const Graph& graph, const std::string& field, std::map<std::string, std::size_t>& labels,
         Work& work, const ViewProfile& profile) : degrees(graph.vertex_count()) {
    const PatternRecords data(graph, work, profile);
    for (const auto& v : data.vertices) {
      work.tick();
      if (field.empty()) {
        colors.push_back(0);
        continue;
      }
      if (!v.contains(field) || !v.at(field).is_string())
        throw Failure("unsupported_input", "EGSM needs the selected string field on all vertices");
      colors.push_back(labels.emplace(string(v.at(field), field), labels.size()).first->second);
    }
    for (const auto& [edge, bundle] : data.bundles) {
      if (edge.first == edge.second || bundle.size() != 1)
        throw Failure("unsupported_input", "GPU joins require simple input and query graphs");
      links.push_back(edge);
      ++degrees[edge.first];
      ++degrees[edge.second];
    }
  }

  bool connected() const {
    std::vector<bool> seen(colors.size());
    seen.front() = true;
    for (std::size_t i = 1; i < seen.size(); ++i)
      for (auto [u, v] : links)
        if (seen[u] || seen[v]) seen[u] = seen[v] = true;
    return std::all_of(seen.begin(), seen.end(), [](bool x) { return x; });
  }

  void vertices(std::ofstream& out, std::size_t offset) const {
    for (std::size_t i = 0; i < colors.size(); ++i)
      out << "v " << i + offset << ' ' << colors[i] << ' ' << degrees[i] << '\n';
  }

  void edges(std::ofstream& out, std::size_t offset) const {
    for (auto [u, v] : links) out << "e " << u + offset << ' ' << v + offset << '\n';
  }

  void write(const std::filesystem::path& name, const Simple* control = nullptr) const {
    std::ofstream out(name);
    out.imbue(std::locale::classic());
    out << "t " << colors.size() + (control ? control->colors.size() : 0) << ' '
        << links.size() + (control ? control->links.size() : 0) << '\n';
    vertices(out, 0);
    if (control) control->vertices(out, colors.size());
    edges(out, 0);
    if (control) control->edges(out, colors.size());
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write GPU query or data graph");
  }
};

inline void certify(const Graph& graph, const Graph& query, const json::array& specs,
             std::vector<Vertices>& rows, Work& work, const ViewProfile& profile) {
  std::sort(rows.begin(), rows.end());
  std::size_t i = 0;
  pattern_mappings(graph, query, false, specs, {}, [&](const Vertices& mapping) {
    if (i == rows.size() || mapping != rows[i++]) invalid();
    return true;
  }, work, profile);
  if (i != rows.size()) invalid();
}

inline std::vector<Vertices> mappings(const Solver& solver,
    const Graph& graph, const Graph& query, const json::array& specs, int device,
    Work& work, const ViewProfile& profile) {
  const auto n = graph.vertex_count(), k = query.vertex_count();
  if (graph.directed() || query.directed() || !solver.bounded(n, k))
    throw Failure("unsupported_input", "GPU joins require simple undirected graphs within the injection bound");
  const AttributePredicates validate(specs, query, false);
  std::string field;
  if (!specs.empty()) {
    if (!solver.allow_label_equality)
      throw Failure("unsupported_input", "SubgraphMatchGPU does not support vertex predicates");
    const auto& predicate = specs.front().as_object();
    field = string(predicate.at("field"), "field");
    if (specs.size() != 1 || predicate.size() != 2 || predicate.at("operator") != "eq_query" ||
        (field != "label" && field != "type"))
      throw Failure("unsupported_input", "EGSM supports a single label or type eq_query predicate");
  }
  std::map<std::string, std::size_t> labels;
  Simple pattern(query, field, labels, work, profile);
  if (!pattern.connected()) throw Failure("unsupported_input", "GPU joins require a connected query");
  Simple data(graph, field, labels, work, profile);
  detail::isolated::TempDirectory temp;
  const auto q = temp.path / "query", d = temp.path / "data", response = temp.path / "response";
  // The disconnected query copy guarantees at least one match for every
  // join stage. Connected patterns cannot straddle the two components.
  pattern.write(q);
  data.write(d, &pattern);
  invoke_gpu_worker(solver.backend, solver.compiled, device, temp, work, {q.string(), d.string(), response.string()});
  std::ifstream in(response);
  in.imbue(std::locale::classic());
  std::string pin, extra;
  std::size_t count, width;
  if (!(in >> pin >> count >> width) || pin != solver.pin || width != k || !count ||
      count > solver.max_rows) invalid();
  std::vector<Vertices> real, control;
  for (std::size_t i = 0; i < count; ++i) {
    work.tick(k);
    Vertices row(k);
    for (auto& v : row)
      if (!(in >> v) || v >= n + k) invalid();
    const bool copy = row.front() >= n;
    for (auto& v : row) {
      if ((v >= n) != copy) invalid();
      if (copy) v -= n;
    }
    (copy ? control : real).push_back(std::move(row));
  }
  if (control.empty() || in >> extra || !in.eof()) invalid();
  certify(query, query, specs, control, work, profile);
  certify(graph, query, specs, real, work, profile);
  return real;
}
}  // namespace graphmine::runtime::gpu_subgraph
