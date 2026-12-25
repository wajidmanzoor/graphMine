#include <algorithm>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <thread>
#include <vector>
#include "Graph.h"

// This upstream release has no thread-count argument. Limit its thread
// pools inside the standalone process without changing any clustering code.
extern "C" unsigned __wrap__ZNSt6thread20hardware_concurrencyEv() noexcept { return 1; }

int main(int argc, char** argv) try {
  if (argc != 3 || std::thread::hardware_concurrency() != 1) return 2;
  std::ifstream input(argv[1]);
  int n, count, mu, hundredths;
  if (!(input >> n >> count >> mu >> hundredths) || n < 1 || n > 4096 ||
      count < 0 || count > 131072 || mu < 1 || mu > 4096 ||
      hundredths < 1 || hundredths > 100) return 3;
  std::vector<std::vector<int>> rows(n);
  for (int i = 0; i < count; ++i) {
    int u, v;
    if (!(input >> u >> v) || u < 0 || u >= v || v >= n) return 4;
    rows[u].push_back(v);
    rows[v].push_back(u);
  }
  const auto directory = std::filesystem::path(argv[1]).parent_path();
  {
    // Upstream binary layout stores directed arc count and open degrees.
    static_assert(sizeof(int) == 4);
    std::ofstream deg(directory / "b_degree.bin", std::ios::binary);
    std::ofstream adj(directory / "b_adj.bin", std::ios::binary);
    const int header[] = {4, n, count * 2};
    deg.write(reinterpret_cast<const char*>(header), sizeof(header));
    for (auto& row : rows) {
      std::sort(row.begin(), row.end());
      if (std::adjacent_find(row.begin(), row.end()) != row.end()) return 5;
      const int degree = static_cast<int>(row.size());
      deg.write(reinterpret_cast<const char*>(&degree), sizeof(int));
      if (degree) adj.write(reinterpret_cast<const char*>(row.data()), sizeof(int) * degree);
    }
    if (!deg.flush() || !adj.flush()) return 6;
  }
  const std::string epsilon = hundredths == 100 ? "1.00" : "0." + std::to_string(100 + hundredths).substr(1);
  // ppSCAN counts similar neighbors other than the center vertex.
  const auto min_neighbors = std::to_string(mu - 1);
  Graph graph(directory.c_str(), epsilon.c_str(), mu - 1);
  graph.pSCAN();
  graph.Output(epsilon.c_str(), min_neighbors.c_str());
  const auto result = directory / ("result-" + epsilon + "-" + min_neighbors + ".txt");
  std::ifstream raw(result);
  std::string header;
  if (!std::getline(raw, header) || header != "c/n vertex_id cluster_id") return 7;
  std::ofstream out(argv[2]);
  out << "691b39309da1c6b5df46b264b5a300a35d644f70" << '\n';
  std::string line;
  while (std::getline(raw, line)) out << line << '\n';
  if (!raw.eof()) return 8;
  out << "end\n";
  return out.flush() ? 0 : 9;
} catch (const std::exception& error) {
  std::cerr << error.what() << '\n';
  return 10;
}
