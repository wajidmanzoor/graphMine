#include "gpusteiner_protocol.hpp"

#define main gpusteiner_original_main
#include "gpuSteiner6-oddAgainWithKtimer2Sh3.cu"
#undef main

int main(int argc, char** argv) {
  if (argc != 3 || !freopen(argv[1], "r", stdin) || !freopen(argv[2], "w", stdout))
    return 2;
  if (cudaSetDevice(0) != cudaSuccess) return 3;
  // Use the published CSR reader, two parallel SSSPs and verbose edge output.
  char name[] = "gpuSteiner", width[] = "2", verbose[] = "-v";
  char* args[] = {name, width, verbose, nullptr};
  printf("%s\n", graphmine_gpusteiner::pin);
  const int rc = gpusteiner_original_main(3, args);
  if (rc || cudaDeviceSynchronize() != cudaSuccess || fflush(stdout)) return 4;
  return 0;
}
