#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>

#include "embedding_input.hpp"
#include "graphvite.hpp"
#include "isolated_gpu.hpp"
#include "native_random.hpp"

namespace graphmine::runtime {
namespace wire = graphmine_graphvite;
bool graphvite_compiled() noexcept { return true; }

namespace {
using Table = std::vector<std::vector<float>>;
[[noreturn]] void invalid() {
  throw Failure("backend_failure", "Invalid GraphVite training response");
}
double pair_loss(const Table& vertices, const Table& contexts, VertexIndex u, VertexIndex v, int sign) {
  double dot = 0;
  for (std::size_t j = 0; j < vertices[u].size(); ++j)
    dot += static_cast<double>(vertices[u][j]) * contexts[v][j];
  const auto logit = sign * dot;
  const auto prob = logit >= 0 ? 1 / (1 + std::exp(-logit)) : std::exp(logit) / (1 + std::exp(logit));
  return -std::log(prob + 1e-15);
}
}  // namespace

json::object graphvite_embedding(const Graph& graph, const json::object& args, int device, Work& work) {
  using namespace family_util;
  const auto model = choice(args, "model", "line", {"line", "deepwalk", "node2vec"});
  const std::string method = model == "line" ? "LINE" : model == "deepwalk" ? "DeepWalk" : "node2vec";
  const auto dim = natural(args, "dimensions", 1, 1), n = graph.vertex_count();
  const auto seed = NativeRandom::resolve(args);
  const auto options = object(args.at("training_parameters"), "training_parameters");
  fields(options, {"loss", "optimizer", "epochs", "learning_rate", "walk_length", "window", "p", "q",
                   "negative_samples", "batch_size", "direction", "self_loops", "parallel_edges"}, {"loss"});
  choice(options, "loss", "", {"graphvite_sgns"});
  choice(options, "optimizer", "sgd", {"sgd"});
  choice(options, "parallel_edges", "sum", {"sum"});
  const auto loops = choice(options, "self_loops", "reject", {"reject", "drop"});
  const auto direction = choice(options, "direction", "preserve", {"preserve", "undirected_projection"});
  if (!wire::dimension(dim) || n < 2 || n > wire::max_vertices ||
      (graph.directed() && direction != "undirected_projection"))
    throw Failure("unsupported_input", "GraphVite requires undirected or projected input, 2..4096 vertices and dimensions 8, 32, 64 or 128");
  if (model == "line")
    require(!options.contains("walk_length") && !options.contains("window"), "LINE uses one-hop positives");
  if (model != "node2vec")
    require(!options.contains("p") && !options.contains("q"), "GraphVite p and q require node2vec");
  const auto epochs = natural(options, "epochs", 8, 1);
  const auto negative = natural(options, "negative_samples", 5, 1);
  const auto length = natural(options, "walk_length", 10, 2);
  const auto window = model == "line" ? 1 : natural(options, "window", 2, 2);
  auto parameter = [&](const char* name, double initial, double low, double high) {
    const double value = options.contains(name) ? number(options.at(name), name) : initial;
    require(value >= low && value <= high, std::string(name) + " outside GraphVite range");
    return static_cast<float>(value);
  };
  const auto rate = parameter("learning_rate", .025, 1e-6, .25);
  const auto p = parameter("p", 1, 1. / 64, 64), q = parameter("q", 1, 1. / 64, 64);
  if (epochs > wire::max_epochs || negative > wire::max_negative || length > 80 || window > length)
    throw Failure("unsupported_input", "GraphVite requires epochs <=2048, negatives <=16 and 2 <= window <= walk_length <= 80");
  auto adj = embedding_adjacency(graph, loops, direction, work);
  struct EdgeRecord { VertexIndex u, v; float weight; };
  std::vector<EdgeRecord> edges;
  std::vector<std::size_t> degree(n);
  for (VertexIndex u = 0; u < n; ++u) {
    for (const auto& [v, value] : adj[u]) {
      work.tick();
      if (u >= v || value == 0) continue;
      if (value < Exact(1.e-6) || value > 1000000 || edges.size() >= wire::max_edges)
        throw Failure("unsupported_input", "GraphVite supports at most 32768 positive pairs of summed weight 1e-6..1e6");
      edges.push_back({u, v, value.convert_to<float>()});
      ++degree[u];
      ++degree[v];
    }
  }
  const auto m = edges.size();
  if (!m) throw Failure("unsupported_input", "GraphVite needs at least one positive non-loop pair");
  std::size_t transitions = 0;
  for (auto d : degree) transitions += d * d;
  if (model == "node2vec" && transitions > wire::max_transitions)
    throw Failure("unsupported_input", "GraphVite node2vec transition tables exceed their size limit");
  const auto batch = natural(options, "batch_size", std::min<std::size_t>(wire::max_batch_size, m), 1);
  const auto steps = epochs * m / batch;
  if (batch > wire::max_batch_size || !steps || steps > wire::max_batches)
    throw Failure("unsupported_input", "GraphVite needs batch_size <=512 and 1..512 complete batches");
  work.tick_product({steps, batch, negative + 1, dim});
  work.output(2 * n * dim + batch * (2 + negative));
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out.imbue(std::locale::classic());
    out << std::setprecision(std::numeric_limits<float>::max_digits10)
        << wire::pin << ' ' << method << ' ' << n << ' ' << m << ' ' << dim << ' ' << seed << ' '
        << epochs << ' ' << batch << ' ' << negative << ' ' << rate << ' ' << length << ' '
        << window << ' ' << p << ' ' << q << '\n';
    for (const auto& edge : edges) out << edge.u << ' ' << edge.v << ' ' << edge.weight << '\n';
    out.close();
    if (!out) throw Failure("backend_failure", "Cannot write GraphVite request");
  }
  invoke_gpu_worker("graphvite", graphvite_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  in.imbue(std::locale::classic());
  std::string revision, returned, extra;
  std::size_t count, width, updates, size, negatives;
  if (!(in >> revision >> returned >> count >> width >> updates >> size >> negatives) ||
      revision != wire::pin || returned != method || count != n || width != dim ||
      updates != steps || size != batch || negatives != negative) invalid();
  Table vertex(n, std::vector<float>(dim)), context = vertex;
  json::array embeddings, contexts, diagnostic;
  const auto external = [&](VertexIndex v) { return id_json(graph.external_id(v)); };
  for (VertexIndex v = 0; v < n; ++v) {
    work.tick();
    const auto read_vector = [&](Table& table, json::array& rows) {
      json::array values;
      for (float& x : table[v]) {
        if (!(in >> x) || !std::isfinite(x)) invalid();
        values.push_back(static_cast<double>(x));
      }
      rows.push_back(json::object{{"vertex", external(v)}, {"values", values}});
    };
    read_vector(vertex, embeddings);
    read_vector(context, contexts);
  }
  const auto sample = [&]() {
    VertexIndex v;
    if (!(in >> v) || v >= n || !degree[v]) invalid();
    return v;
  };
  double attained = 0, training = 0;
  for (std::size_t i = 0; i < batch; ++i) {
    work.tick();
    const auto u = sample(), v = sample();
    if (model == "line" && (!adj[u].count(v) || adj[u].at(v) <= 0)) invalid();
    auto loss = pair_loss(vertex, context, u, v, 1);
    json::array negatives_out;
    for (std::size_t j = 0; j < negative; ++j) {
      const auto w = sample();
      negatives_out.push_back(external(w));
      loss += pair_loss(vertex, context, u, w, -1);
    }
    float online;
    if (!(in >> online) || !std::isfinite(online)) invalid();
    training += online;
    attained += loss / (negative + 1);
    diagnostic.push_back(json::object{{"vertex", external(u)}, {"positive", external(v)}, {"negatives", negatives_out}});
  }
  if (in >> extra || !in.eof() || !std::isfinite(attained)) invalid();
  json::object configuration{{"loss", "graphvite_sgns"}, {"optimizer", "sgd"}, {"epochs", epochs},
      {"learning_rate", static_cast<double>(rate)}, {"negative_samples", negative}, {"batch_size", batch},
      {"self_loops", loops}, {"parallel_edges", "sum"}, {"direction", direction}};
  if (model != "line") {
    configuration["walk_length"] = length;
    configuration["window"] = window;
  }
  if (model == "node2vec") {
    configuration["p"] = static_cast<double>(p);
    configuration["q"] = static_cast<double>(q);
  }
  json::object summary{{"model", model}, {"upstream_model", method}, {"loss", "graphvite_sgns"},
      {"loss_formula", "Mean -log(sigmoid(sign * source dot context) + 1e-15) over positive (+1) and negative (-1) pairs"},
      {"configuration", configuration}, {"random_seed", seed}, {"epochs", epochs},
      {"positive_pairs_processed", steps * batch}, {"batches", steps}, {"normalized_edges", m},
      {"last_online_batch_loss", training / batch}, {"attained_sample_loss", attained / batch},
      {"diagnostic_scope", "Final embeddings evaluated on the original last training batch"},
      {"diagnostic_batch", diagnostic}, {"negative_sample_exponent", .75}, {"negative_weight", 1},
      {"optimizer", "SGD with linear learning rate schedule and zero weight decay"},
      {"isolate_policy", "Retain seeded source and zero context vectors. Isolates have zero sampling mass."},
      {"termination", "fixed complete minibatches"}, {"convergence_claimed", false},
      {"optimality_claimed", false}, {"bitwise_replay_guaranteed", false}};
  return output({{"model", model}, {"dimensions", dim}, {"training_parameters", configuration}, {"random_seed", seed}},
      {{"embeddings", embeddings}, {"context_embeddings", contexts}, {"training_summary", summary}},
      {{"embeddings", result_port("vertex_embeddings", embeddings)},
       {"context_embeddings", result_port("vertex_embeddings", contexts)}}, true, "learned_estimate");
}
}  // namespace graphmine::runtime
