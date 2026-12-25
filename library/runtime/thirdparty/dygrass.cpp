#include "dygrass.hpp"
#include "isolated_gpu.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <locale>
#include <map>
#include <set>

namespace graphmine::runtime {
bool dygrass_compiled() noexcept { return true; }

namespace {
using Pair = std::pair<VertexIndex, VertexIndex>;
struct Entry {
  ExternalId id;
  double weight;
};
using Index = std::map<Pair, Entry>;

Pair endpoints(const Graph& graph, const EdgeRecord& e) {
  const auto u = graph.dense_index(e.source), v = graph.dense_index(e.target);
  require(u != v, "dyGRASS rejects self loops");
  require(e.weight && *e.weight >= 1.e-4 && *e.weight <= 1.e4,
          "dyGRASS requires explicit weights in [0.0001,10000]");
  return std::minmax(u, v);
}

Index normalized(const Graph& graph, const Graph& record_order, Work& work) {
  const auto n = graph.vertex_count();
  require(!graph.directed() && graph.edge_count() <= n * (n-1) / 2,
          "dyGRASS needs simple undirected input");
  Index result;
  std::vector<VertexIndex> parents(n);
  for (VertexIndex i = 0; i < n; ++i) parents[i] = i;
  const auto root = [&](VertexIndex v) {
    while (parents[v] != v) v = parents[v];
    return v;
  };
  std::size_t components = n;
  for (const auto& edge : graph.canonical().edges) {
    work.tick();
    const auto key = endpoints(record_order, edge);
    require(result.emplace(key, Entry{edge.id, *edge.weight}).second, "dyGRASS rejects parallel edges");
    const auto a = root(key.first), b = root(key.second);
    if (a != b) {
      parents[a] = b;
      --components;
    }
  }
  require(components == 1, "dyGRASS needs connected base and sparsifier inputs");
  return result;
}

void write_edges(std::ostream& out, const Index& edges) {
  for (const auto& [pair, entry] : edges)
    out << pair.first << ' ' << pair.second << ' ' << entry.weight << '\n';
}

struct Change {
  char kind;
  Pair edge;
  Entry entry;
};
}  // namespace

DyGrassResult dygrass_updates(const Graph& graph, const json::object& args, std::uint64_t budget,
                              int device, Work& work) {
  namespace wire = graphmine_dygrass;
  const auto n = graph.vertex_count();
  require(n >= 3 && n <= wire::max_vertices, "dyGRASS needs 3..64 vertices");
  require(args.contains("initial_sparsifier") && args.contains("update_stream") &&
          args.at("update_stream").is_array(), "Supply initial_sparsifier and update_stream");
  const auto& stream = args.at("update_stream").as_array();
  require(!stream.empty() && stream.size() <= wire::max_updates, "dyGRASS needs 1..32 ordered updates");
  const auto start = std::chrono::steady_clock::now();
  const auto initial = parse_graph(args.at("initial_sparsifier"));
  require(initial.vertex_count() == n, "Sparsifier must preserve all vertex IDs");
  std::set<ExternalId> vertices;
  json::array vertex_rows;
  for (const auto& row : graph.canonical().vertices) {
    vertices.insert(row.id);
    vertex_rows.push_back(json::object{{"id", id_json(row.id)}});
  }
  for (const auto& row : initial.canonical().vertices)
    require(vertices.count(row.id), "Sparsifier vertex outside base graph");
  const auto dense = normalized(graph, graph, work);
  const auto sparse = normalized(initial, graph, work);
  for (const auto& [key, e] : sparse)
    require(dense.count(key) && dense.at(key).id == e.id, "Sparsifier edge ID and endpoints must match");
  require(budget >= n - 1, "dyGRASS edge_budget cannot cover a connected spanning graph");
  auto updated = graph.canonical();
  Index current = dense;
  std::map<ExternalId, Pair> ids;
  for (const auto& [key, entry] : dense) ids.emplace(entry.id, key);
  json::object frame{{"graph", json::object{{"id", "dygrass-update"}, {"directed", false},
                                              {"allows_self_loops", false}, {"allows_parallel_edges", false}}},
                     {"vertices", std::move(vertex_rows)}};
  std::vector<Change> steps;
  for (const auto& raw : stream) {
    work.tick(current.size() + n);
    const auto change = object(raw, "update");
    require(change.contains("operation"), "Update needs operation");
    const auto operation = string(change.at("operation"), "operation");
    if (operation == "insert") {
      fields(change, {"operation", "edge"}, {"operation", "edge"});
      frame["edges"] = json::array{change.at("edge")};
      const auto single = parse_graph(frame);
      const auto& e = single.canonical().edges.front();
      const auto pair = endpoints(graph, e);
      require(!ids.count(e.id) && !current.count(pair), "Insert needs a new ID and a new pair");
      steps.push_back({'+', pair, {e.id, *e.weight}});
      current.emplace(pair, steps.back().entry);
      ids.emplace(e.id, pair);
      updated.edges.push_back(e);
    } else {
      require(operation == "delete", "Update must be insert or delete");
      fields(change, {"operation", "edge_id"}, {"operation", "edge_id"});
      const auto id = external_id(change.at("edge_id"));
      require(ids.count(id), "Cannot delete an absent edge");
      const auto pair = ids.at(id);
      steps.push_back({'-', pair, current.at(pair)});
      ids.erase(id);
      current.erase(pair);
      auto& rows = updated.edges;
      rows.erase(std::remove_if(rows.begin(), rows.end(),
                                [&](const auto& edge) { return edge.id == id; }), rows.end());
    }
  }
  work.tick_product({steps.size(), wire::walkers, wire::steps});
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << std::setprecision(17) << n << ' ' << dense.size() << ' ' << sparse.size() << ' '
        << steps.size() << '\n';
    write_edges(out, dense);
    write_edges(out, sparse);
    for (const auto& step : steps)
      out << step.kind << ' ' << step.edge.first << ' ' << step.edge.second << ' ' << step.entry.weight << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write dyGRASS request");
  }
  const auto prepare = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  invoke_gpu_worker("dygrass", dygrass_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string pin, status;
  if (!(in >> pin >> status) || pin != wire::pin)
    throw Failure("backend_failure", "Invalid dyGRASS worker identity");
  if (status == "disconnect") throw Failure("unsupported_input", "dyGRASS update disconnects the graph");
  if (status == "capacity") throw Failure("resource_limit", "dyGRASS recovery exceeds the spare bin capacity");
  if (status == "no_path") throw Failure("unsupported_input", "dyGRASS found no safe replacement walk");
  std::size_t vertices_out, m, count, updates;
  double setup, seconds;
  if (status != "ok" || !(in >> vertices_out >> m >> count >> updates >> setup >> seconds) ||
      vertices_out != n || m != current.size() || count < n-1 || count > m || updates != steps.size() ||
      !std::isfinite(setup) || setup < 0 || !std::isfinite(seconds) || seconds < 0)
    throw Failure("backend_failure", "Invalid dyGRASS result header");
  json::array history;
  Index required = sparse;
  std::size_t walks = 0;
  for (const auto& step : steps) {
    int flag;
    if (!(in >> flag) || flag < -2 || flag >= static_cast<int>(wire::steps) ||
        (step.kind == '+' && flag == -2) || (step.kind == '-' && flag == -1))
      throw Failure("correctness_mismatch", "Invalid dyGRASS walk outcome");
    if (flag != -2) ++walks;
    if (step.kind == '-') required.erase(step.edge);
    else if (flag == -1) required.emplace(step.edge, step.entry);
    history.push_back(json::object{
        {"edge", id_json(step.entry.id)}, {"operation", step.kind == '+' ? "insert" : "delete"},
        {"walk_steps", flag >= 0 ? json::value(flag+1) : json::value(nullptr)},
        {"action", step.kind == '+' ? (flag < 0 ? "retain" : "omit")
                                    : (flag == -2 ? "dense_only" : "repair")}});
  }
  if (!walks) throw Failure("unsupported_input", "No update touches the sparsifier or triggers a GPU walk");
  if (count > budget) throw Failure("unsupported_input", "dyGRASS result exceeds edge_budget");
  std::map<Pair, double> weights;
  for (std::size_t i = 0; i < count; ++i) {
    work.tick();
    Pair key;
    double received;
    if (!(in >> key.first >> key.second >> received) || !current.count(key))
      throw Failure("correctness_mismatch", "dyGRASS returned a foreign edge");
    const auto value = required.count(key) ? required.at(key).weight : current.at(key).weight;
    if (received != static_cast<float>(value) || !weights.emplace(key, value).second)
      throw Failure("correctness_mismatch", "dyGRASS returned a duplicate edge or changed weight");
    required.erase(key);
  }
  if (!required.empty() || in >> status || !in.eof())
    throw Failure("correctness_mismatch", "dyGRASS lost a retained edge or returned extra data");
  std::vector<double> retained;
  retained.reserve(m);
  for (const auto& e : updated.edges) {
    const auto key = endpoints(graph, e);
    retained.push_back(weights.count(key) ? weights.at(key) : 0);
  }
  work.output(n + count + steps.size());
  return {Graph(std::move(updated)), std::move(retained),
          {{"method", "dyGRASS dynamic_update"}, {"updates", std::move(history)},
           {"walk_batches", walks}, {"walkers", wire::walkers}, {"max_steps", wire::steps},
           {"distortion_threshold", wire::distortion}, {"preparation_seconds", prepare},
           {"worker_setup_seconds", setup}, {"worker_update_seconds", seconds},
           {"initial_edge_count", dense.size()}, {"initial_sparsifier_edge_count", sparse.size()},
           {"arithmetic", "CUDA float32 walk decisions, original edge weights, float64 spectral verification"}}};
}
}  // namespace graphmine::runtime
