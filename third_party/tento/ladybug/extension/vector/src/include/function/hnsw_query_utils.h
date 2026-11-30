#pragma once

#include <algorithm>
#include <cmath>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

#include "binder/bound_statement.h"
#include "index/hnsw_graph.h"
#include "index/hnsw_index_utils.h"

namespace lbug {
namespace main {
class ClientContext;
}
namespace binder {
class Binder;
}
namespace vector_extension {

// The node table that the name of a table or of a projected graph stands for. For a projected
// graph, also the bound query that returns its nodes (e.g. MATCH (n:T) WHERE <predicate> RETURN n),
// which the search uses as a filter (a semi mask on the table).
struct BoundTableOrGraph {
    std::string tableName;
    std::shared_ptr<binder::BoundStatement> filterStatement;
};

// Two filters planned together (VECTOR_KNN_JOIN) must be bound by one binder, so that their
// expressions get different names; nullptr binds with a binder of its own.
BoundTableOrGraph bindTableOrGraph(main::ClientContext* context, const std::string& name,
    binder::Binder* filterBinder = nullptr);

// A Cypher query that returns the nodes of one table (MATCH (n:T) WHERE ... RETURN n), bound as
// the filter of a projected graph is; tableName is the table of the nodes it returns.
BoundTableOrGraph bindFilterQuery(main::ClientContext* context, const std::string& cypherQuery,
    binder::Binder* filterBinder = nullptr);

template<ScalarQuantizationInputType T>
void quantizeQueryVector(const std::vector<T>& src, QuantizationType quantization,
    MetricType metric, uint8_t* payloadDst, float& scaleDst, float& normSqDst) {
    constexpr float zeroScale = 0.0f;
    constexpr float zeroNormSq = 0.0f;
    double maxAbs = 0.0;
    for (const auto value : src) {
        maxAbs = std::max(maxAbs, std::abs(static_cast<double>(value)));
    }
    if (maxAbs == 0.0) {
        scaleDst = zeroScale;
        normSqDst = zeroNormSq;
        std::memset(payloadDst, 0,
            HNSWIndexUtils::getQuantizedCachedEmbeddingPayloadBytes(src.size(), quantization));
        return;
    }
    const auto maxQuantizedValue = quantization == QuantizationType::SQ8 ? 127.0 : 32767.0;
    const auto scale = static_cast<float>(maxAbs / maxQuantizedValue);
    float normSq = 0.0f;
    if (quantization == QuantizationType::SQ8) {
        for (auto i = 0u; i < src.size(); ++i) {
            const auto quantized =
                static_cast<int64_t>(std::llround(static_cast<double>(src[i]) / scale));
            const auto clamped = static_cast<int8_t>(std::clamp<int64_t>(quantized, -127, 127));
            payloadDst[i] = static_cast<uint8_t>(clamped);
            normSq += static_cast<float>(clamped) * static_cast<float>(clamped);
        }
        normSqDst = normSq;
        scaleDst = metric == MetricType::Cosine && normSq > 0.0f ? 1.0f / std::sqrt(normSq) :
                                                                    scale;
        return;
    }
    auto* payloadValues = reinterpret_cast<int16_t*>(payloadDst);
    for (auto i = 0u; i < src.size(); ++i) {
        const auto quantized =
            static_cast<int64_t>(std::llround(static_cast<double>(src[i]) / scale));
        const auto clamped = static_cast<int16_t>(std::clamp<int64_t>(quantized, -32767, 32767));
        normSq += static_cast<float>(clamped) * static_cast<float>(clamped);
        payloadValues[i] = clamped;
    }
    normSqDst = normSq;
    scaleDst = metric == MetricType::Cosine && normSq > 0.0f ? 1.0f / std::sqrt(normSq) : scale;
}

// A query vector held in memory, behind the interface the search reads embeddings through.
template<typename T>
struct InMemQueryVector final : GetEmbeddingsScanState {
    explicit InMemQueryVector(std::vector<T> data) : data{std::move(data)} {}

    void* getEmbeddingPtr(const EmbeddingHandle&) override {
        return reinterpret_cast<void*>(data.data());
    }
    void addEmbedding(const EmbeddingHandle&) override {}
    void reclaimEmbedding(const EmbeddingHandle&) override {}

    std::vector<T> data;
};

// The quantized form of a query vector, for an index with SQ8 or SQ16 embeddings.
template<ScalarQuantizationInputType T>
struct InMemQuantizedQueryVector final : GetEmbeddingsScanState {
    InMemQuantizedQueryVector(const std::vector<T>& rawVector, QuantizationType quantization,
        MetricType metric)
        : data(HNSWIndexUtils::getQuantizedCachedEmbeddingStride(rawVector.size(), quantization) +
               31),
          view{nullptr, 0.0f, 0.0f} {
        auto aligned = reinterpret_cast<uint8_t*>(
            common::ceilDiv<uintptr_t>(reinterpret_cast<uintptr_t>(data.data()),
                static_cast<uintptr_t>(32)) *
            32);
        quantizeQueryVector(rawVector, quantization, metric, aligned, view.scale, view.normSq);
        view.payload = aligned;
    }

    void* getEmbeddingPtr(const EmbeddingHandle&) override { return &view; }
    void addEmbedding(const EmbeddingHandle&) override {}
    void reclaimEmbedding(const EmbeddingHandle&) override {}

    std::vector<uint8_t> data;
    QuantizedEmbeddingView view;
};

} // namespace vector_extension
} // namespace lbug
