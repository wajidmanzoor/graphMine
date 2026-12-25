// GraphBLAST's examples expose descriptor internals when instantiating the
// CUDA algorithms. Keep that convention confined to this translation unit.
#include <bits/stdc++.h>
#include <boost/program_options.hpp>
#include "graphblast_protocol.hpp"
#define GRB_USE_CUDA
#define private public
#include "graphblas/graphblas.hpp"
#include "graphblas/algorithm/bfs.hpp"
#include "graphblas/algorithm/sssp.hpp"
#include "graphblas/algorithm/cc.hpp"
#include "graphblas/algorithm/lgc.hpp"
#include "graphblas/algorithm/tc.hpp"
#include "graphblas/algorithm/gc.hpp"
#include "graphblas/algorithm/mis.hpp"
#undef private

bool debug_ = false;
bool memory_ = false;

namespace {
using namespace graphblas;
namespace wire = graphmine_graphblast;

template<typename T>
void extract(Vector<T>& vector, Index n, std::vector<double>& result) {
  std::vector<T> values;
  Index size = n;
  if (vector.extractTuples(&values, &size) != GrB_SUCCESS || size != n || values.size() != size)
    throw std::runtime_error("Incomplete GraphBLAST vector");
  result.assign(values.begin(), values.end());
}

// lgc exposes the final iteration and active frontier in its timing summary.
struct Capture {
  std::ostringstream log;
  std::streambuf* previous = std::cout.rdbuf(log.rdbuf());
  ~Capture() { std::cout.rdbuf(previous); }
};

int run(const char* input, const char* output) {
  std::ifstream in(input);
  int protocol, n, m, source, seed, limit;
  std::string pin, op, extra;
  double restart, epsilon;
  if (!(in >> protocol >> pin >> op >> n >> m >> source >> seed >> limit >> restart >> epsilon) ||
      protocol != wire::version || pin != wire::pin || n < 2 || n > wire::max_vertices ||
      m < 1 || m > wire::max_arcs || source < 0 || source >= n || seed < 0 ||
      limit < 1 || limit > wire::max_steps ||
      (op == "lgc" && !(restart > 0 && restart < 1 && epsilon > 0 && epsilon < 1))) return 2;
  std::vector<Index> rows(m), cols(m);
  std::vector<float> weights(m);
  for (int k = 0; k < m; ++k) {
    int u, v, w;
    if (!(in >> u >> v >> w) || u < 0 || v < 0 || u >= n || v >= n || u == v ||
        w < 1 || w > wire::exact_float / n || (op != "sssp" && w != 1)) return 2;
    if (k && (u < rows[k-1] || (u == rows[k-1] && v <= cols[k-1]))) return 2;
    rows[k] = u;
    cols[k] = v;
    weights[k] = w;
  }
  if (in >> extra) return 2;
  for (auto key : {"GRB_SEED", "GRB_UNIFORM_START", "GRB_UNIFORM_END",
                   "GRB_LOAD_BALANCE_MODE", "GRB_SPARSE_MATRIX_FORMAT"}) unsetenv(key);
  if (cudaSetDevice(0) != cudaSuccess) return 3;
  std::vector<std::string> args{"graphblast", "--max_niter=" + std::to_string(limit),
      op == "lgc" ? "--timing=1" : "--timing=0",
      op == "mis" || op == "gc" ? "--mxvmode=2" : "--mxvmode=0"};
  if (op == "bfs") {
    args.emplace_back("--struconly=1");
    args.emplace_back("--opreuse=1");
  }
  std::vector<char*> argv;
  for (auto& arg : args) argv.push_back(&arg[0]);
  po::variables_map vm;
  parseArgs(argv.size(), argv.data(), &vm);
  Descriptor desc;
  CHECK(desc.loadArgs(vm));
  std::vector<double> result;
  int iterations = 0, pending = 0;
  if (op == "bfs" || op == "sssp" || op == "lgc") {
    Matrix<float> a(n, n);
    CHECK(a.build(&rows, &cols, &weights, m, GrB_NULL));
    Vector<float> v(n);
    if (op == "bfs") algorithm::bfs(&v, &a, source, &desc);
    else if (op == "sssp") algorithm::sssp(&v, &a, source, &desc);
    else {
      Capture capture;
      algorithm::lgc(&v, &a, source, restart / (2.0 - restart), epsilon, &desc);
      std::istringstream log(capture.log.str());
      std::string line;
      while (std::getline(log, line)) {
        int step, active, size;
        char comma, slash;
        std::istringstream fields(line);
        if (fields >> step >> comma >> active >> slash >> size &&
            comma == ',' && slash == '/' && size == n) {
          iterations = step;
          pending = active;
        }
      }
      if (iterations < 1 || iterations > limit || pending < 0 || pending > n) return 4;
    }
    extract(v, n, result);
    for (auto& value : result) {
      if (op == "bfs") value -= 1;
      if (op == "sssp" && value == std::numeric_limits<float>::max()) value = -1;
    }
  } else {
    std::vector<int> ones(m, 1);
    Matrix<int> a(n, n);
    CHECK(a.build(&rows, &cols, &ones, m, GrB_NULL));
    if (op == "tc") {
      CHECK(desc.set(GrB_BACKEND, GrB_SEQUENTIAL));
      tril<int, int>(&a, &a, &desc);
      CHECK(desc.set(GrB_BACKEND, GrB_CUDA));
      Matrix<int> b(n, n);
      int total = 0;
      algorithm::tc(&total, &a, &b, &desc);
      result.push_back(total);
    } else {
      Vector<int> v(n);
      if (op == "cc") algorithm::cc(&v, &a, seed, &desc);
      else if (op == "mis") algorithm::mis(&v, &a, seed, &desc);
      else if (op == "gc") algorithm::gcJP(&v, &a, seed, n + 1, &desc);
      else return 2;
      extract(v, n, result);
    }
  }
  if (cudaDeviceSynchronize() != cudaSuccess || cudaGetLastError() != cudaSuccess) return 3;
  std::ofstream out(output);
  out << wire::version << ' ' << wire::pin << ' ' << op << ' ' << result.size()
      << ' ' << iterations << ' ' << pending << '\n' << std::setprecision(17);
  for (auto value : result) out << value << '\n';
  out.close();
  return out ? 0 : 5;
}
}  // namespace

int main(int argc, char** argv) try {
  return argc == 3 ? run(argv[1], argv[2]) : 2;
} catch (const std::exception& ex) {
  std::cerr << ex.what() << '\n';
  return 1;
}
