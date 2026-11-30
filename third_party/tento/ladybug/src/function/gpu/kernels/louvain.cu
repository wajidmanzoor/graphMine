#include <thrust/binary_search.h>
#include <thrust/device_ptr.h>
#include <thrust/device_vector.h>
#include <thrust/iterator/counting_iterator.h>
#include <thrust/iterator/transform_iterator.h>
#include <thrust/reduce.h>
#include <thrust/sort.h>

#include "kernel_utils.cuh"

namespace lbug {
namespace gpu {

// The GPU version of louvainLocalMoveCpu (see gpu_kernels.h for the rule). Each iteration builds
// one key (v << 32 | community[u]) per edge (v, u), u != v, sorts the keys, sums the weights of
// equal keys, and lets one thread per vertex scan its segment, whose communities come in
// increasing order exactly as in the CPU loop. All weights are integers, so the sums are exact.

static constexpr uint32_t SELF_LOOP = 0xFFFFFFFFu;

__global__ void louvainKeys(uint64_t n, const uint64_t* offsets, const uint32_t* nbrs,
    const uint64_t* weights, const uint32_t* community, unsigned long long* keys,
    unsigned long long* values) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v >= n) {
        return;
    }
    for (auto e = offsets[v]; e < offsets[v + 1]; ++e) {
        const auto u = nbrs[e];
        // Self-loops get a key that sorts last in v's segment and is ignored.
        const uint32_t c = u == v ? SELF_LOOP : community[u];
        keys[e] = (static_cast<unsigned long long>(v) << 32) | c;
        values[e] = weights[e];
    }
}

struct SegmentStart {
    __host__ __device__ unsigned long long operator()(uint64_t v) const {
        return static_cast<unsigned long long>(v) << 32;
    }
};

__global__ void louvainDecide(uint64_t n, const unsigned long long* keys,
    const unsigned long long* sums, const uint64_t* segment, const uint64_t* degree,
    const unsigned long long* tot, double twoM, bool down, const uint32_t* community,
    uint32_t* next, unsigned long long* moves) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v >= n) {
        return;
    }
    const auto cur = community[v];
    unsigned long long kCur = 0;
    for (auto i = segment[v]; i < segment[v + 1]; ++i) {
        if (static_cast<uint32_t>(keys[i] & 0xFFFFFFFFu) == cur) {
            kCur = sums[i];
        }
    }
    const auto kv = static_cast<double>(degree[v]);
    auto best = cur;
    double bestGain =
        static_cast<double>(kCur) - kv * static_cast<double>(tot[cur] - degree[v]) / twoM;
    for (auto i = segment[v]; i < segment[v + 1]; ++i) {
        const auto c = static_cast<uint32_t>(keys[i] & 0xFFFFFFFFu);
        if (c == SELF_LOOP || c == cur || (down ? c > cur : c < cur)) {
            continue;
        }
        const double gain = static_cast<double>(sums[i]) - kv * static_cast<double>(tot[c]) / twoM;
        if (gain > bestGain) {
            best = c;
            bestGain = gain;
        }
    }
    next[v] = best;
    if (best != cur) {
        atomicAdd(moves, 1ULL);
    }
}

__global__ void louvainTotals(uint64_t n, const uint32_t* community, const uint64_t* degree,
    unsigned long long* tot) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v < n) {
        atomicAdd(&tot[community[v]], static_cast<unsigned long long>(degree[v]));
    }
}

static void louvainLocalMoveCuda(const WeightedGraph& g, int64_t maxIterations,
    std::vector<uint32_t>& community) {
    const auto n = g.numVertices();
    const auto m = g.neighbors.size();
    std::vector<uint64_t> degree(n, 0);
    uint64_t twoM = 0;
    for (uint64_t v = 0; v < n; ++v) {
        for (auto e = g.offsets[v]; e < g.offsets[v + 1]; ++e) {
            degree[v] += g.weights[e];
        }
        twoM += degree[v];
    }
    community.resize(n);
    for (uint64_t v = 0; v < n; ++v) {
        community[v] = static_cast<uint32_t>(v);
    }
    if (twoM == 0 || n == 0) {
        return;
    }
    DeviceArray<uint64_t> dOffsets(g.offsets.data(), n + 1);
    DeviceArray<uint32_t> dNbrs(g.neighbors.data(), m);
    DeviceArray<uint64_t> dWeights(g.weights.data(), m);
    DeviceArray<uint64_t> dDegree(degree.data(), n);
    DeviceArray<uint32_t> dCommunity(community.data(), n);
    DeviceArray<uint32_t> dNext(n);
    DeviceArray<unsigned long long> dTot(n);
    thrust::device_vector<unsigned long long> keys(m), values(m), uniqueKeys(m), sums(m);
    thrust::device_vector<uint64_t> segment(n + 1);
    DeviceCounter moves;

    const auto recomputeTotals = [&] {
        cudaCheck(cudaMemset(dTot.get(), 0, n * sizeof(unsigned long long)), "cudaMemset");
        louvainTotals<<<numBlocks(n), BLOCK_SIZE>>>(n, dCommunity.get(), dDegree.get(),
            dTot.get());
        checkLaunch("louvainTotals");
    };
    recomputeTotals();
    bool previousMoved = true;
    for (int64_t iter = 0; iter < maxIterations; ++iter) {
        louvainKeys<<<numBlocks(n), BLOCK_SIZE>>>(n, dOffsets.get(), dNbrs.get(), dWeights.get(),
            dCommunity.get(), thrust::raw_pointer_cast(keys.data()),
            thrust::raw_pointer_cast(values.data()));
        checkLaunch("louvainKeys");
        thrust::sort_by_key(keys.begin(), keys.end(), values.begin());
        const auto ends = thrust::reduce_by_key(keys.begin(), keys.end(), values.begin(),
            uniqueKeys.begin(), sums.begin());
        const auto numUnique = ends.first - uniqueKeys.begin();
        // segment[v] = first unique key of vertex v; segment[n] = numUnique.
        auto starts = thrust::make_transform_iterator(thrust::counting_iterator<uint64_t>(0),
            SegmentStart{});
        thrust::lower_bound(uniqueKeys.begin(), uniqueKeys.begin() + numUnique, starts,
            starts + n + 1, segment.begin());
        moves.reset();
        louvainDecide<<<numBlocks(n), BLOCK_SIZE>>>(n, thrust::raw_pointer_cast(uniqueKeys.data()),
            thrust::raw_pointer_cast(sums.data()), thrust::raw_pointer_cast(segment.data()),
            dDegree.get(), dTot.get(), static_cast<double>(twoM), iter % 2 == 0,
            dCommunity.get(), dNext.get(), moves.get());
        checkLaunch("louvainDecide");
        cudaCheck(cudaMemcpy(dCommunity.get(), dNext.get(), n * sizeof(uint32_t),
                      cudaMemcpyDeviceToDevice),
            "cudaMemcpy communities");
        recomputeTotals();
        const auto numMoves = moves.read();
        if (numMoves == 0 && !previousMoved) {
            break;
        }
        previousMoved = numMoves > 0;
    }
    dCommunity.copyTo(community.data());
}

void louvainCuda(int32_t device, const CsrView& simpleUndirected, const LouvainParams& params,
    uint32_t* community) {
    cudaCheck(cudaSetDevice(device), "cudaSetDevice");
    louvainDriver(simpleUndirected, params, louvainLocalMoveCuda, community);
}

} // namespace gpu
} // namespace lbug
