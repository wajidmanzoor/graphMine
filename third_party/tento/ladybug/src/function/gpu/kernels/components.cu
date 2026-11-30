#include <vector>

#include "kernel_utils.cuh"

namespace lbug {
namespace gpu {

// ---------------------------------------------------------------------------------------------
// Weakly connected components: min-label propagation with pointer jumping. Labels only decrease
// and always name a vertex of the same component, so the fixpoint is the smallest index of each
// component.

__global__ void wccInit(uint64_t n, uint32_t* label) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v < n) {
        label[v] = static_cast<uint32_t>(v);
    }
}

__global__ void wccPropagate(uint64_t n, const uint64_t* offsets, const uint32_t* neighbors,
    uint32_t* label, unsigned long long* changed) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v >= n) {
        return;
    }
    auto smallest = label[v];
    for (auto e = offsets[v]; e < offsets[v + 1]; ++e) {
        smallest = min(smallest, label[neighbors[e]]);
    }
    if (smallest < label[v]) {
        label[v] = smallest;
        *changed = 1;
    }
}

__global__ void wccJump(uint64_t n, uint32_t* label) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v >= n) {
        return;
    }
    auto l = label[v];
    auto next = label[l];
    while (next < l) {
        l = next;
        next = label[l];
    }
    label[v] = l;
}

void wccCuda(int32_t device, const CsrView& undirected, uint32_t* component) {
    cudaCheck(cudaSetDevice(device), "cudaSetDevice");
    const auto n = undirected.numVertices;
    if (n == 0) {
        return;
    }
    DeviceCsr g(undirected);
    DeviceArray<uint32_t> label(n);
    DeviceCounter changed;
    wccInit<<<numBlocks(n), BLOCK_SIZE>>>(n, label.get());
    checkLaunch("wccInit");
    do {
        changed.reset();
        wccPropagate<<<numBlocks(n), BLOCK_SIZE>>>(n, g.offsets.get(), g.neighbors.get(),
            label.get(), changed.get());
        checkLaunch("wccPropagate");
        wccJump<<<numBlocks(n), BLOCK_SIZE>>>(n, label.get());
        checkLaunch("wccJump");
    } while (changed.read() != 0);
    label.copyTo(component);
}

// ---------------------------------------------------------------------------------------------
// Strongly connected components by coloring. In each round, every remaining vertex takes the
// smallest index that reaches it (forward min-propagation). A vertex whose color is its own index
// is a root; the remaining vertices of its color that reach it (backward search inside the color)
// form its component, whose smallest index is the root. Long chains make rounds peel few
// vertices, so once a round removes less than 1% of the remaining vertices, the rest is finished
// on the CPU with Tarjan on the induced subgraph.

__global__ void sccInitColors(uint64_t n, const uint8_t* remaining, uint32_t* color,
    uint8_t* reached) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v < n && remaining[v]) {
        color[v] = static_cast<uint32_t>(v);
        reached[v] = 0;
    }
}

__global__ void sccForward(uint64_t n, const uint64_t* offsets, const uint32_t* neighbors,
    const uint8_t* remaining, uint32_t* color, unsigned long long* changed) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v >= n || !remaining[v]) {
        return;
    }
    const auto c = color[v];
    for (auto e = offsets[v]; e < offsets[v + 1]; ++e) {
        const auto w = neighbors[e];
        if (remaining[w] && c < color[w]) {
            atomicMin(&color[w], c);
            *changed = 1;
        }
    }
}

__global__ void sccMarkRoots(uint64_t n, const uint8_t* remaining, const uint32_t* color,
    uint8_t* reached) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v < n && remaining[v] && color[v] == v) {
        reached[v] = 1;
    }
}

// Pull form of the backward search: y joins when one of its out-neighbors of the same color does.
__global__ void sccBackward(uint64_t n, const uint64_t* offsets, const uint32_t* neighbors,
    const uint8_t* remaining, const uint32_t* color, uint8_t* reached,
    unsigned long long* changed) {
    const uint64_t y = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (y >= n || !remaining[y] || reached[y]) {
        return;
    }
    for (auto e = offsets[y]; e < offsets[y + 1]; ++e) {
        const auto x = neighbors[e];
        if (remaining[x] && reached[x] && color[x] == color[y]) {
            reached[y] = 1;
            *changed = 1;
            return;
        }
    }
}

__global__ void sccFinalize(uint64_t n, uint8_t* remaining, const uint32_t* color,
    const uint8_t* reached, uint32_t* component, unsigned long long* removed) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v < n && remaining[v] && reached[v]) {
        component[v] = color[v];
        remaining[v] = 0;
        atomicAdd(removed, 1ULL);
    }
}

void sccCuda(int32_t device, const CsrView& out, const CsrView&, uint32_t* component) {
    cudaCheck(cudaSetDevice(device), "cudaSetDevice");
    const auto n = out.numVertices;
    if (n == 0) {
        return;
    }
    DeviceCsr g(out);
    std::vector<uint8_t> allRemaining(n, 1);
    DeviceArray<uint8_t> remaining(allRemaining.data(), n);
    DeviceArray<uint32_t> color(n);
    DeviceArray<uint8_t> reached(n);
    DeviceArray<uint32_t> dComponent(n);
    DeviceCounter changed, removed;
    uint64_t numRemaining = n;
    while (numRemaining > 0) {
        sccInitColors<<<numBlocks(n), BLOCK_SIZE>>>(n, remaining.get(), color.get(),
            reached.get());
        checkLaunch("sccInitColors");
        do {
            changed.reset();
            sccForward<<<numBlocks(n), BLOCK_SIZE>>>(n, g.offsets.get(), g.neighbors.get(),
                remaining.get(), color.get(), changed.get());
            checkLaunch("sccForward");
        } while (changed.read() != 0);
        sccMarkRoots<<<numBlocks(n), BLOCK_SIZE>>>(n, remaining.get(), color.get(), reached.get());
        checkLaunch("sccMarkRoots");
        do {
            changed.reset();
            sccBackward<<<numBlocks(n), BLOCK_SIZE>>>(n, g.offsets.get(), g.neighbors.get(),
                remaining.get(), color.get(), reached.get(), changed.get());
            checkLaunch("sccBackward");
        } while (changed.read() != 0);
        removed.reset();
        sccFinalize<<<numBlocks(n), BLOCK_SIZE>>>(n, remaining.get(), color.get(), reached.get(),
            dComponent.get(), removed.get());
        checkLaunch("sccFinalize");
        const auto numRemoved = removed.read();
        numRemaining -= numRemoved;
        if (numRemaining > 0 && numRemoved * 100 < numRemaining) {
            break; // stalled: finish on the CPU
        }
    }
    dComponent.copyTo(component);
    if (numRemaining > 0) {
        std::vector<uint8_t> hostRemaining(n);
        remaining.copyTo(hostRemaining.data());
        sccCpuSubset(out, hostRemaining.data(), component);
    }
}

} // namespace gpu
} // namespace lbug
