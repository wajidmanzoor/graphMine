#include <algorithm>
#include <cmath>
#include <limits>
#include <utility>
#include <vector>

#include "function/gpu/gpu_kernels.h"

namespace lbug {
namespace gpu {

static bool isActive(const uint8_t* active, uint64_t v) {
    return active == nullptr || active[v] != 0;
}

PageRankStats pageRankCpu(const CsrView& inEdges, const uint32_t* outDegrees,
    const uint8_t* active, const double* teleport, const PageRankParams& params, double* ranks) {
    const auto n = inEdges.numVertices;
    std::vector<double> buffer1(n), buffer2(n, 0.0);
    for (auto v = 0u; v < n; ++v) {
        const auto start = teleport == nullptr ? params.initialValue : teleport[v];
        buffer1[v] = isActive(active, v) ? start : 0.0;
    }
    auto* cur = &buffer1;
    auto* next = &buffer2;
    const auto constant = (1 - params.dampingFactor) * params.initialValue;
    PageRankStats stats;
    for (int64_t iter = 1; iter < params.maxIterations; ++iter) {
        double diff = 0;
        for (auto v = 0u; v < n; ++v) {
            if (!isActive(active, v)) {
                continue;
            }
            double sum = 0;
            for (auto e = inEdges.offsets[v]; e < inEdges.offsets[v + 1]; ++e) {
                const auto u = inEdges.neighbors[e];
                sum += (*cur)[u] / outDegrees[u];
            }
            (*next)[v] = sum * params.dampingFactor +
                         (teleport == nullptr ? constant
                                              : (1 - params.dampingFactor) * teleport[v]);
            diff += std::abs((*next)[v] - (*cur)[v]);
        }
        std::swap(cur, next);
        stats.iterations = iter;
        stats.lastDiff = diff;
        if (diff < params.tolerance) {
            break;
        }
    }
    for (auto v = 0u; v < n; ++v) {
        ranks[v] = (*cur)[v];
    }
    return stats;
}

void wccCpu(const CsrView& undirected, uint32_t* component) {
    const auto n = undirected.numVertices;
    constexpr auto UNSET = std::numeric_limits<uint32_t>::max();
    std::fill(component, component + n, UNSET);
    std::vector<uint32_t> queue;
    // Vertices are visited in increasing order, so each component is labeled by its smallest one.
    for (uint64_t root = 0; root < n; ++root) {
        if (component[root] != UNSET) {
            continue;
        }
        component[root] = root;
        queue.assign(1, root);
        for (size_t i = 0; i < queue.size(); ++i) {
            const auto v = queue[i];
            for (auto e = undirected.offsets[v]; e < undirected.offsets[v + 1]; ++e) {
                const auto u = undirected.neighbors[e];
                if (component[u] == UNSET) {
                    component[u] = root;
                    queue.push_back(u);
                }
            }
        }
    }
}

void sccCpuSubset(const CsrView& out, const uint8_t* include, uint32_t* component) {
    // Iterative Tarjan over the subgraph induced by `include`.
    const auto n = out.numVertices;
    constexpr auto UNSET = std::numeric_limits<uint32_t>::max();
    std::vector<uint32_t> index(n, UNSET), lowLink(n, 0), stack;
    std::vector<uint8_t> onStack(n, 0);
    std::vector<std::pair<uint32_t, uint64_t>> callStack; // (vertex, next edge)
    uint32_t nextIndex = 0;
    for (uint64_t root = 0; root < n; ++root) {
        if (index[root] != UNSET || !isActive(include, root)) {
            continue;
        }
        callStack.emplace_back(root, out.offsets[root]);
        index[root] = lowLink[root] = nextIndex++;
        stack.push_back(root);
        onStack[root] = 1;
        while (!callStack.empty()) {
            auto& [v, e] = callStack.back();
            if (e < out.offsets[v + 1]) {
                const auto w = out.neighbors[e++];
                if (!isActive(include, w)) {
                    continue;
                }
                if (index[w] == UNSET) {
                    index[w] = lowLink[w] = nextIndex++;
                    stack.push_back(w);
                    onStack[w] = 1;
                    callStack.emplace_back(w, out.offsets[w]);
                } else if (onStack[w]) {
                    lowLink[v] = std::min(lowLink[v], index[w]);
                }
                continue;
            }
            const auto finished = v;
            callStack.pop_back();
            if (!callStack.empty()) {
                const auto parent = callStack.back().first;
                lowLink[parent] = std::min(lowLink[parent], lowLink[finished]);
            }
            if (lowLink[finished] == index[finished]) {
                // Pop the component and label it with its smallest vertex.
                auto begin = stack.size();
                uint32_t smallest = UNSET;
                do {
                    --begin;
                    smallest = std::min(smallest, stack[begin]);
                } while (stack[begin] != finished);
                for (auto i = begin; i < stack.size(); ++i) {
                    component[stack[i]] = smallest;
                    onStack[stack[i]] = 0;
                }
                stack.resize(begin);
            }
        }
    }
}

void sccCpu(const CsrView& out, const CsrView&, uint32_t* component) {
    sccCpuSubset(out, nullptr, component);
}

void kCoreCpu(const CsrView& out, const CsrView& in, const uint8_t* active, uint32_t* core) {
    const auto n = out.numVertices;
    std::vector<int64_t> degree(n);
    std::vector<uint8_t> done(n, 0);
    uint64_t remaining = 0;
    for (uint64_t v = 0; v < n; ++v) {
        core[v] = 0;
        if (!isActive(active, v)) {
            done[v] = 1;
            continue;
        }
        degree[v] = static_cast<int64_t>((out.offsets[v + 1] - out.offsets[v]) +
                                         (in.offsets[v + 1] - in.offsets[v]));
        remaining++;
    }
    std::vector<uint32_t> queue;
    const auto removeEdges = [&](const CsrView& csr, uint32_t v, uint32_t k) {
        for (auto e = csr.offsets[v]; e < csr.offsets[v + 1]; ++e) {
            const auto u = csr.neighbors[e];
            if (--degree[u] <= k && !done[u]) {
                done[u] = 1;
                core[u] = k;
                queue.push_back(u);
            }
        }
    };
    for (uint32_t k = 0; remaining > 0; ++k) {
        queue.clear();
        for (uint64_t v = 0; v < n; ++v) {
            if (!done[v] && degree[v] <= k) {
                done[v] = 1;
                core[v] = k;
                queue.push_back(v);
            }
        }
        for (size_t i = 0; i < queue.size(); ++i) {
            removeEdges(out, queue[i], k);
            removeEdges(in, queue[i], k);
        }
        remaining -= queue.size();
    }
}

void triangleCountCpu(const CsrView& g, uint64_t* triangles) {
    const auto n = g.numVertices;
    std::fill(triangles, triangles + n, 0);
    // Each triangle a < b < c is found once, from edge (a, b), by intersecting the neighbors of a
    // and b that are greater than b.
    for (uint64_t a = 0; a < n; ++a) {
        for (auto e = g.offsets[a]; e < g.offsets[a + 1]; ++e) {
            const auto b = g.neighbors[e];
            if (b <= a) {
                continue;
            }
            auto i = std::upper_bound(g.neighbors + g.offsets[a], g.neighbors + g.offsets[a + 1], b);
            auto j = std::upper_bound(g.neighbors + g.offsets[b], g.neighbors + g.offsets[b + 1], b);
            const auto iEnd = g.neighbors + g.offsets[a + 1];
            const auto jEnd = g.neighbors + g.offsets[b + 1];
            while (i < iEnd && j < jEnd) {
                if (*i < *j) {
                    ++i;
                } else if (*j < *i) {
                    ++j;
                } else {
                    triangles[a]++;
                    triangles[b]++;
                    triangles[*i]++;
                    ++i;
                    ++j;
                }
            }
        }
    }
}

void betweennessCpu(const CsrView& out, const std::vector<uint32_t>& sources, double scale,
    double* centrality) {
    const auto n = out.numVertices;
    std::fill(centrality, centrality + n, 0.0);
    std::vector<int32_t> dist(n);
    std::vector<double> sigma(n), delta(n);
    std::vector<uint32_t> order;
    for (const auto s : sources) {
        std::fill(dist.begin(), dist.end(), -1);
        std::fill(sigma.begin(), sigma.end(), 0.0);
        std::fill(delta.begin(), delta.end(), 0.0);
        order.assign(1, s);
        dist[s] = 0;
        sigma[s] = 1;
        for (size_t i = 0; i < order.size(); ++i) {
            const auto v = order[i];
            for (auto e = out.offsets[v]; e < out.offsets[v + 1]; ++e) {
                const auto w = out.neighbors[e];
                if (dist[w] < 0) {
                    dist[w] = dist[v] + 1;
                    order.push_back(w);
                }
                if (dist[w] == dist[v] + 1) {
                    sigma[w] += sigma[v];
                }
            }
        }
        // Vertices in non-increasing distance; successors are complete before their predecessors.
        for (auto i = order.size(); i-- > 0;) {
            const auto v = order[i];
            double d = 0;
            for (auto e = out.offsets[v]; e < out.offsets[v + 1]; ++e) {
                const auto w = out.neighbors[e];
                if (dist[w] == dist[v] + 1) {
                    d += sigma[v] / sigma[w] * (1 + delta[w]);
                }
            }
            delta[v] = d;
            if (v != s) {
                centrality[v] += d;
            }
        }
    }
    for (uint64_t v = 0; v < n; ++v) {
        centrality[v] *= scale;
    }
}

// ---------------------------------------------------------------------------------------------
// Louvain

static constexpr uint32_t NO_COMMUNITY = std::numeric_limits<uint32_t>::max();

static std::vector<uint64_t> weightedDegrees(const WeightedGraph& g) {
    std::vector<uint64_t> degree(g.numVertices(), 0);
    for (uint64_t v = 0; v < g.numVertices(); ++v) {
        for (auto e = g.offsets[v]; e < g.offsets[v + 1]; ++e) {
            degree[v] += g.weights[e];
        }
    }
    return degree;
}

void louvainLocalMoveCpu(const WeightedGraph& g, int64_t maxIterations,
    std::vector<uint32_t>& community) {
    const auto n = g.numVertices();
    const auto degree = weightedDegrees(g);
    uint64_t twoM = 0;
    for (auto k : degree) {
        twoM += k;
    }
    community.resize(n);
    for (uint64_t v = 0; v < n; ++v) {
        community[v] = static_cast<uint32_t>(v);
    }
    if (twoM == 0) {
        return;
    }
    std::vector<uint64_t> tot(degree);
    std::vector<uint32_t> next(n);
    std::vector<std::pair<uint32_t, uint64_t>> nbrComms;
    bool previousMoved = true;
    for (int64_t iter = 0; iter < maxIterations; ++iter) {
        const bool down = iter % 2 == 0;
        uint64_t moves = 0;
        for (uint64_t v = 0; v < n; ++v) {
            // k(v, C) for each neighboring community C, in increasing C.
            nbrComms.clear();
            for (auto e = g.offsets[v]; e < g.offsets[v + 1]; ++e) {
                if (g.neighbors[e] != v) {
                    nbrComms.emplace_back(community[g.neighbors[e]], g.weights[e]);
                }
            }
            std::sort(nbrComms.begin(), nbrComms.end());
            const auto cur = community[v];
            uint64_t kCur = 0;
            for (auto& [c, w] : nbrComms) {
                if (c == cur) {
                    kCur += w;
                }
            }
            const auto kv = static_cast<double>(degree[v]);
            auto best = cur;
            double bestGain = static_cast<double>(kCur) -
                              kv * static_cast<double>(tot[cur] - degree[v]) / static_cast<double>(twoM);
            for (size_t i = 0; i < nbrComms.size();) {
                const auto c = nbrComms[i].first;
                uint64_t k = 0;
                for (; i < nbrComms.size() && nbrComms[i].first == c; ++i) {
                    k += nbrComms[i].second;
                }
                if (c == cur || (down ? c > cur : c < cur)) {
                    continue;
                }
                const double gain = static_cast<double>(k) -
                                    kv * static_cast<double>(tot[c]) / static_cast<double>(twoM);
                if (gain > bestGain) {
                    best = c;
                    bestGain = gain;
                }
            }
            next[v] = best;
            moves += best != cur ? 1 : 0;
        }
        community.swap(next);
        std::fill(tot.begin(), tot.end(), 0);
        for (uint64_t v = 0; v < n; ++v) {
            tot[community[v]] += degree[v];
        }
        if (moves == 0 && !previousMoved) {
            break;
        }
        previousMoved = moves > 0;
    }
}

// Merges each community of `g` into one vertex; `newId` maps a community label to its new index.
static WeightedGraph aggregate(const WeightedGraph& g, const std::vector<uint32_t>& community,
    const std::vector<uint32_t>& newId, uint32_t numCommunities) {
    std::vector<std::pair<uint64_t, uint64_t>> entries; // ((from << 32) | to, weight)
    entries.reserve(g.neighbors.size());
    for (uint64_t v = 0; v < g.numVertices(); ++v) {
        const uint64_t from = newId[community[v]];
        for (auto e = g.offsets[v]; e < g.offsets[v + 1]; ++e) {
            entries.emplace_back((from << 32) | newId[community[g.neighbors[e]]], g.weights[e]);
        }
    }
    std::sort(entries.begin(), entries.end());
    WeightedGraph result;
    result.offsets.assign(numCommunities + 1, 0);
    for (size_t i = 0; i < entries.size();) {
        const auto key = entries[i].first;
        uint64_t weight = 0;
        for (; i < entries.size() && entries[i].first == key; ++i) {
            weight += entries[i].second;
        }
        result.neighbors.push_back(static_cast<uint32_t>(key & 0xFFFFFFFFu));
        result.weights.push_back(weight);
        result.offsets[(key >> 32) + 1]++;
    }
    for (uint32_t c = 0; c < numCommunities; ++c) {
        result.offsets[c + 1] += result.offsets[c];
    }
    return result;
}

void louvainDriver(const CsrView& simpleUndirected, const LouvainParams& params,
    const LouvainLocalMove& localMove, uint32_t* community) {
    const auto n = simpleUndirected.numVertices;
    WeightedGraph g;
    g.offsets.assign(simpleUndirected.offsets, simpleUndirected.offsets + n + 1);
    g.neighbors.assign(simpleUndirected.neighbors,
        simpleUndirected.neighbors + simpleUndirected.numEdges());
    g.weights.assign(g.neighbors.size(), 1);
    // assignment[v]: the vertex of the current level that original vertex v belongs to.
    std::vector<uint32_t> assignment(n);
    for (uint64_t v = 0; v < n; ++v) {
        assignment[v] = static_cast<uint32_t>(v);
    }
    std::vector<uint32_t> levelCommunity;
    for (int64_t phase = 0; phase < params.maxPhases; ++phase) {
        localMove(g, params.maxIterations, levelCommunity);
        // Communities are labeled by vertex indices; number them in increasing label order.
        std::vector<uint32_t> newId(g.numVertices(), NO_COMMUNITY);
        for (auto c : levelCommunity) {
            newId[c] = 0;
        }
        uint32_t numCommunities = 0;
        for (auto& id : newId) {
            if (id != NO_COMMUNITY) {
                id = numCommunities++;
            }
        }
        if (numCommunities == g.numVertices()) {
            break; // no vertex moved
        }
        for (auto& a : assignment) {
            a = newId[levelCommunity[a]];
        }
        g = aggregate(g, levelCommunity, newId, numCommunities);
    }
    std::copy(assignment.begin(), assignment.end(), community);
}

void louvainCpu(const CsrView& simpleUndirected, const LouvainParams& params, uint32_t* community) {
    louvainDriver(simpleUndirected, params, louvainLocalMoveCpu, community);
}

} // namespace gpu
} // namespace lbug
