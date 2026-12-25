#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <locale>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <string>
#include <tuple>
#include <unordered_map>
#include <vector>
#include <cuda_runtime.h>
#include "core/data_structures/rule.h"
#include "core/common/yaml_config.h"
#include "core/gpu/global_func.cuh"
#include "hyperblocker_protocol.hpp"

namespace {
namespace wire = graphmine_hyperblocker;
namespace hb = sics::hyperblocker::core;
namespace fs = std::filesystem;
using Cells = std::vector<std::vector<std::string>>;
using Pairs = std::set<std::pair<unsigned,unsigned>>;

void check(bool condition, const char* message) {
  if (!condition) throw std::runtime_error(message);
}
void gpu(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}

template<class T> struct DeviceBuffer {
  T* data = nullptr;
  explicit DeviceBuffer(std::size_t size) { gpu(cudaMalloc(&data, size * sizeof(T))); }
  DeviceBuffer(const T* source, std::size_t size) : DeviceBuffer(size) {
    gpu(cudaMemcpy(data, source, size * sizeof(T), cudaMemcpyHostToDevice));
  }
  ~DeviceBuffer() { cudaFree(data); }
  DeviceBuffer(const DeviceBuffer&) = delete;
  DeviceBuffer& operator=(const DeviceBuffer&) = delete;
};

// Use only dense column numbers in the rule file. All caller data stays
// in the fixed-width table, separate from the upstream YAML parser.
void rule(const fs::path& folder, std::size_t columns) {
  check(fs::create_directory(folder), "Cannot create private rule directory");
  std::ofstream out(folder / "0.yaml");
  out.imbue(std::locale::classic());
  out << "Preconditions:\n  Relations:\n";
  for (int side : {0, 1}) {
    out << "    - [" << side;
    for (unsigned j = 0; j <= columns; ++j) out << ", " << j;
    out << "]\n";
  }
  out << "  Equalities:\n    - [0, 1";
  for (unsigned j = 1; j <= columns; ++j) out << ", " << j << ", " << j;
  out << "]\n  Sim:\n    - [0, 1]\n  Threshold:\n    - [0, 1]\n"
         "Conseq:\n  Option: Equality\n  Equality: [0, 1, 0, 0]\n";
  out.close();
  check(out.good(), "Cannot write HyperBlocker rule");
}

Pairs launch(const Cells& cells, const fs::path& folder) {
  static_assert(wire::records * wire::records <= MAX_CANDIDATE_COUNT);
  const auto n = cells.size(), columns = cells.front().size();
  rule(folder, columns);
  hb::components::ExecutionPlanGenerator generator(folder.string());
  auto plan = generator.GetExecutionPlan();
  check(plan.n_rules == 1 && plan.length == 2 * columns + 1 && plan.pred_index &&
        plan.pred_type && plan.pred_threshold && plan.pred_index[2 * columns] == CHECK_POINT,
        "Invalid HyperBlocker execution plan");
  for (unsigned j = 0; j < 2 * columns; ++j)
    check(plan.pred_type[j] == EQUALITIES && plan.pred_index[j] == 1 + j / 2,
          "Unexpected HyperBlocker predicate");
  DeviceBuffer<int> index(plan.pred_index, plan.length);
  DeviceBuffer<char> type(plan.pred_type, plan.length);
  DeviceBuffer<float> threshold(plan.pred_threshold, plan.length);
  gpu(cudaFreeHost(plan.pred_index));
  gpu(cudaFreeHost(plan.pred_type));
  gpu(cudaFreeHost(plan.pred_threshold));
  plan.pred_index = index.data;
  plan.pred_type = type.data;
  plan.pred_threshold = threshold.data;
  constexpr std::size_t eid = MAX_EID_COL_SIZE;
  constexpr std::size_t stride = (wire::bytes + 8) / 8 * 8;
  const auto width = eid + columns * stride;
  std::vector<std::size_t> sizes(columns+1, stride), offsets(columns+1);
  sizes[0] = eid;
  for (unsigned j = 1; j <= columns; ++j) offsets[j] = eid + (j-1)*stride;
  std::vector<char> table(n*width);
  std::map<std::string,unsigned> ids;
  for (unsigned i = 0; i < n; ++i) {
    const auto label = std::to_string(i);
    ids.emplace(label,i);
    auto* row = table.data() + width*i;
    std::memcpy(row, label.data(), label.size());
    for (unsigned j = 0; j < columns; ++j)
      std::memcpy(row + offsets[j+1], cells[i][j].data(), cells[i][j].size());
  }
  DeviceBuffer<char> values(table.data(), table.size()), output(2*eid*n*n);
  DeviceBuffer<std::size_t> sizes_d(sizes.data(), sizes.size()), offsets_d(offsets.data(), offsets.size());
  DeviceBuffer<int> count(1);
  gpu(cudaMemset(count.data, 0, sizeof(int)));
  hb::gpu::blocking_kernel<<<(n+63)/64,64>>>(n, n, width, width, values.data, values.data,
      sizes_d.data, sizes_d.data, offsets_d.data, offsets_d.data, plan, count.data, output.data);
  gpu(cudaGetLastError());
  gpu(cudaDeviceSynchronize());
  int total;
  gpu(cudaMemcpy(&total, count.data, sizeof(total), cudaMemcpyDeviceToHost));
  check(total >= static_cast<int>(n) && total <= static_cast<int>(n*n), "Invalid HyperBlocker pair count");
  std::vector<char> raw(2*eid*total);
  gpu(cudaMemcpy(raw.data(), output.data, raw.size(), cudaMemcpyDeviceToHost));
  const auto read = [&](const char* id) {
    const auto len = strnlen(id, eid);
    check(len < eid, "Unterminated HyperBlocker record ID");
    return ids.at(std::string(id, len));
  };
  Pairs ordered;
  for (int i = 0; i < total; ++i) {
    const auto* p = raw.data() + i*2*eid;
    check(ordered.emplace(read(p), read(p+eid)).second, "Duplicate ordered candidate");
  }
  for (unsigned i = 0; i < n; ++i) check(ordered.count({i,i}), "Missing self join record");
  Pairs result;
  for (auto [i,j] : ordered) {
    check(ordered.count({j,i}), "Asymmetric HyperBlocker join");
    if (i < j) result.emplace(i,j);
  }
  return result;
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::ofstream out(argv[2]);
  in.imbue(std::locale::classic());
  out.imbue(std::locale::classic());
  std::size_t n, rules;
  if (!(in >> n >> rules) || !n || n > wire::records || !rules || rules > wire::rules) return 2;
  out << wire::pin << ' ' << n << ' ' << rules << '\n';
  for (unsigned r = 0; r < rules; ++r) {
    std::size_t columns;
    if (!(in >> columns) || !columns || columns > wire::predicates || in.get() != '\n') return 2;
    Cells cells(n, std::vector<std::string>(columns));
    for (auto& row : cells) for (auto& field : row)
      if (!std::getline(in, field) || field.empty() || field.size() > wire::bytes ||
          field.find('\0') != std::string::npos) return 2;
    const auto pairs = launch(cells, fs::path(argv[2]).parent_path() / ("rule-" + std::to_string(r)));
    out << pairs.size() << '\n';
    for (auto [u, v] : pairs) out << u << ' ' << v << '\n';
  }
  out.close();
  return out ? 0 : 3;
} catch (const std::exception& error) {
  std::cerr << error.what() << '\n';
  return 4;
}
