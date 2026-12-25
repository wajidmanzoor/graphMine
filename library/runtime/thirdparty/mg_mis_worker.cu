#include "mg_mis_protocol.hpp"
#include <algorithm>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>
#include "mg_mis_original.cuh"

namespace mg = graphmine_mg_mis;

namespace {
void checked(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}

template<typename T>
class Device {
 public:
  explicit Device(long count) {
    checked(cudaMalloc(&ptr, sizeof(T) * std::max(1L, count)));
  }
  Device(const Device&) = delete;
  Device& operator=(const Device&) = delete;
  ~Device() { cudaFree(ptr); }
  T* get() { return ptr; }
  void load(const T* src, long count) {
    if (count) checked(cudaMemcpy(ptr, src, count * sizeof(T), cudaMemcpyHostToDevice));
  }

 private:
  T* ptr = nullptr;
};
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream request(argv[1]);
  long n, arcs;
  std::string pin;
  if (!(request >> pin >> n >> arcs) || pin != mg::pin ||
      n < 1 || n > mg::vertices || arcs < 0 || arcs > mg::arcs || arcs % 2) return 2;
  std::vector<long> offsets(n+1), edges(arcs);
  for (long u = 0; u < n; ++u) {
    long count;
    if (!(request >> count) || count < 0 || count >= n || count > arcs - offsets[u]) return 2;
    offsets[u+1] = offsets[u] + count;
    for (long i = offsets[u]; i < offsets[u+1]; ++i) {
      if (!(request >> edges[i]) || edges[i] < 0 || edges[i] >= n || edges[i] == u ||
          (i > offsets[u] && edges[i] <= edges[i-1])) return 2;
    }
  }
  if (offsets.back() != arcs) return 2;
  checked(cudaSetDevice(0));
  Device<long> start(1), end(1), nidx(n+1), nlist(arcs), remote(n), sizes(1);
  Device<long*> buffers(1);
  Device<stattype> status(n);
  Device<bool> again(1);
  const long zero = 0;
  long* empty = nullptr;
  start.load(&zero, 1);
  end.load(&n, 1);
  buffers.load(&empty, 1);
  nidx.load(offsets.data(), n+1);
  nlist.load(edges.data(), arcs);
  const int blocks = (n + ThreadsPerBlock - 1) / ThreadsPerBlock;
  init<<<blocks, ThreadsPerBlock>>>(status.get(), n);
  checked(cudaGetLastError());
  initRemoteNbrIndxArr<<<blocks, ThreadsPerBlock>>>(remote.get(), n, nidx.get(), 0);
  checked(cudaGetLastError());

  // Original devices=1 path. Every neighbor is local, so there are no
  // transfers to peer devices. Preserve two computeMIS1 calls per round.
  long rounds = 0;
  bool flag;
  do {
    if (++rounds > n + 1) throw std::runtime_error("MG-MIS failed to converge");
    runLocalRound(0, 1, 2, sizes.get(), blocks, start.get(), end.get(), nidx.get(), nlist.get(),
                  status.get(), again.get(), buffers.get(), remote.get(), 0, 0, n);
    checked(cudaGetLastError());
    checked(cudaMemcpy(&flag, again.get(), sizeof(bool), cudaMemcpyDeviceToHost));
  } while (checkIfWorkLeft(&flag, 1));

  std::vector<stattype> flags(n);
  checked(cudaMemcpy(flags.data(), status.get(), n * sizeof(stattype), cudaMemcpyDeviceToHost));
  std::ofstream response(argv[2]);
  response << mg::pin << ' ' << n << ' ' << rounds << '\n';
  for (auto value : flags) {
    if (value != in && value != out) throw std::runtime_error("Unresolved MG-MIS vertex");
    response << (value == in ? '1' : '0');
  }
  return (response << '\n').flush() ? 0 : 3;
} catch (const std::exception& error) {
  std::cerr << "MG-MIS worker failed. " << error.what() << '\n';
  return 1;
}
