#pragma once
#include <cstdint>
#include <vector>
namespace graphmine::fork_worker {
struct QuasiResult {
  std::vector<std::vector<std::uint64_t>> groups;
  std::uint64_t gpu_results = 0, cpu_results = 0;
  bool complete = false;
};
QuasiResult quickplus(const std::vector<std::uint64_t>&, const std::vector<int>&, double, int);
QuasiResult gthinker_mce(const std::vector<std::uint64_t>&, const std::vector<int>&, int);
QuasiResult fastqc(const std::vector<std::uint64_t>& offsets, const std::vector<int>& indices,
                   double gamma, int minimum_size);
}
