// Keep each complete EGSM join stage in the original device pool.
#include <algorithm>
#include <cstdint>
#include <fstream>
#include <locale>
#include "egsm_protocol.hpp"
#include <string>
#include <unordered_map>
#include <vector>
#include <cuda_runtime.h>

#include "utils/config.h"
#include "utils/globals.h"
#include "utils/cuda_helpers.h"
#include "utils/mem_pool.h"
#include "graph/graph.h"
#include "structures/hashed_tries.h"
#include "structures/hashed_trie_manager.h"
#include "processing/plan.h"
#include "execution/execution.h"

int main(int argc, char** argv) {
  if (argc != 4) return 2;
  cudaErrorCheck(cudaSetDevice(0));
  copyConfig(true, false);
  std::unordered_map<uint32_t, uint32_t> labels;
  Graph query(argv[1], labels);
  Graph data(argv[2], labels);
  // GraphGPU copies a one-element lookahead even after the final CSR row.
  query.neighbors_[query.ecount_*2] = UINT32_MAX;
  data.neighbors_[data.ecount_*2] = UINT32_MAX;
  if (data.vcount_ < query.vcount_ ||
      !graphmine_egsm::bounded(data.vcount_ - query.vcount_, query.vcount_)) return 3;
  GraphGPU query_gpu(query), data_gpu(data);
  GraphUtils meta{};
  meta.Set(query);
  copyGraphMeta(query, data, meta);
  HashedTries tries{};
  HashedTrieManager manager(query, query_gpu, data_gpu, tries);
  copyTries(tries);
  manager.Filter(tries, false, UINT32_MAX);
  manager.Deallocate();
  query_gpu.Deallocate();
  data_gpu.Deallocate();
  // Zero-initialize the tree mask before the upstream GSI constructor ORs
  // in leaf bits. This constructor emits one vertex per join group.
  static Plan plan(query, manager.h_compacted_vs_sizes_, uint32_t{1});
  MemPool pool;
  pool.Alloc(graphmine_egsm::pool_words);
  PoolElem result = pool.TryMax();
  unsigned long long count = 0;
  matchDFSGroup(manager, plan, pool, result, count);
  const auto width = query.vcount_;
  if (!count || count > graphmine_egsm::max_maps + graphmine_egsm::max_self ||
      result + count*width >= pool.capability_) return 4;
  std::vector<uint32_t> rows(count * width);
  cudaErrorCheck(cudaMemcpy(rows.data(), pool.array_ + result,
                            rows.size()*sizeof(uint32_t), cudaMemcpyDeviceToHost));
  std::ofstream out(argv[3]);
  out.imbue(std::locale::classic());
  out << graphmine_egsm::pin << ' ' << count << " " << width << "\n";
  for (unsigned long long i = 0; i < count; ++i) {
    for (uint32_t j = 0; j < width; ++j) {
      if (plan.res_pos[j] >= width) return 5;
      if (j) out << ' ';
      out << rows[i*width + plan.res_pos[j]];
    }
    out << '\n';
  }
  pool.Free();
  manager.DeallocateTries(tries);
  out.close();
  return out ? 0 : 5;
}
