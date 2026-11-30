#pragma once

#include <functional>
#include <string>
#include <vector>

#include "common/exception/binder.h"
#include "function/gds/gds_utils.h"
#include "function/gds/gds_vertex_compute.h"
#include "function/gpu/gpu_kernels.h"
#include "function/table/optional_params.h"
#include "function/table/table_function.h"
#include "processor/execution_context.h"
#include "storage/buffer_manager/memory_manager.h"

namespace lbug {
namespace processor {
struct ExecutionContext;
}

namespace function {

// Dense vertex numbering of a projected graph: its node tables one after another, each over the
// offsets [0, maxOffset).
class GpuVertexIndex {
public:
    GpuVertexIndex() = default;
    GpuVertexIndex(graph::Graph* graph, transaction::Transaction* transaction);

    uint64_t numVertices() const { return total; }
    uint64_t base(common::table_id_t tableID) const { return bases.at(tableID); }
    uint64_t toDense(common::nodeID_t nodeID) const { return bases.at(nodeID.tableID) + nodeID.offset; }

private:
    common::table_id_map_t<uint64_t> bases;
    uint64_t total = 0;
};

struct GpuHostCsr {
    std::vector<uint64_t> offsets{0};
    std::vector<uint32_t> neighbors;

    uint64_t numVertices() const { return offsets.size() - 1; }
    gpu::CsrView view() const { return {numVertices(), offsets.data(), neighbors.data()}; }
    std::vector<uint32_t> degrees() const;
    // The reverse graph; each in-neighbor list is sorted by source.
    GpuHostCsr transpose() const;
    // The simple undirected graph of this graph and its transpose `in`: each list is the sorted
    // union of out- and in-neighbors, without the vertex itself and without duplicates.
    GpuHostCsr simpleUndirected(const GpuHostCsr& in) const;
    // This graph without self-loops and parallel edges.
    GpuHostCsr simplified() const;
};

// A projected graph copied into host memory. Only edges whose two endpoints belong to the
// projected graph (pass its node predicates) are kept; every adjacency list is sorted.
struct GpuGraph {
    GpuVertexIndex index;
    // active[v] == 1 if vertex v belongs to the projected graph; empty when all vertices do.
    std::vector<uint8_t> active;
    // Edges in their stored direction.
    GpuHostCsr out;

    const uint8_t* activeData() const { return active.empty() ? nullptr : active.data(); }
};

GpuGraph buildGpuGraph(processor::ExecutionContext* context, GDSFuncSharedState& sharedState);

// Writes one (node, value) row per vertex of the projected graph.
template<typename T>
class GpuNodeValueOutput : public GDSResultVertexCompute {
public:
    GpuNodeValueOutput(storage::MemoryManager* mm, GDSFuncSharedState* sharedState,
        const GpuVertexIndex& index, const std::vector<T>& values, const common::LogicalType& type)
        : GDSResultVertexCompute{mm, sharedState}, index{index}, values{values},
          type{type.copy()} {
        nodeIDVector = createVector(common::LogicalType::INTERNAL_ID());
        valueVector = createVector(this->type);
    }

    void beginOnTableInternal(common::table_id_t) override {}

    void vertexCompute(common::offset_t startOffset, common::offset_t endOffset,
        common::table_id_t tableID) override {
        // Per call, not in beginOnTableInternal: the framework copies this object per thread
        // after beginOnTable, so state set there does not reach the copies.
        const auto base = index.base(tableID);
        for (auto i = startOffset; i < endOffset; ++i) {
            if (skip(i)) {
                continue;
            }
            nodeIDVector->setValue<common::nodeID_t>(0, common::nodeID_t{i, tableID});
            valueVector->setValue<T>(0, values[base + i]);
            localFT->append(vectors);
        }
    }

    std::unique_ptr<VertexCompute> copy() override {
        return std::make_unique<GpuNodeValueOutput<T>>(mm, sharedState, index, values, type);
    }

private:
    const GpuVertexIndex& index;
    const std::vector<T>& values;
    common::LogicalType type;
    std::unique_ptr<common::ValueVector> nodeIDVector;
    std::unique_ptr<common::ValueVector> valueVector;
};

// Optional parameters shared by every GPU procedure.
struct GpuBackend {
    // 'gpu' requires CUDA, 'cpu' runs the reference implementation, 'auto' uses the GPU when this
    // build has CUDA and the device exists, and the CPU otherwise.
    static constexpr const char* NAME = "backend";
    static constexpr common::LogicalTypeID TYPE = common::LogicalTypeID::STRING;
    static constexpr const char* DEFAULT_VALUE = "auto";
    static void validate(std::string backend);
};

struct GpuDevice {
    static constexpr const char* NAME = "device";
    static constexpr common::LogicalTypeID TYPE = common::LogicalTypeID::INT64;
    static constexpr int64_t DEFAULT_VALUE = 0;
    static void validate(int64_t device);
};

struct GpuOptionalParams : public OptionalParams {
    OptionalParam<GpuBackend> backend;
    OptionalParam<GpuDevice> device;

    // Consumes the backend and device parameters; returns false for any other name.
    bool tryParse(const std::shared_ptr<binder::Expression>& param);
    void evaluateParams(main::ClientContext* context) override;
};

// Optional parameters of the procedures that only take backend and device.
struct GpuBasicOptionalParams final : public GpuOptionalParams {
    GpuBasicOptionalParams() = default;
    explicit GpuBasicOptionalParams(const binder::expression_vector& params);

    std::unique_ptr<OptionalParams> copy() override {
        return std::make_unique<GpuBasicOptionalParams>(*this);
    }
};

// Binds CALL procedure('G', ...) with output columns (node, valueColumn).
std::unique_ptr<TableFuncBindData> bindGpuNodeProcedure(main::ClientContext* context,
    const TableFuncBindInput* input, const std::string& valueColumn,
    const common::LogicalType& valueType, std::unique_ptr<OptionalParams> optionalParams);

// A table function over a projected graph, planned like the GDS algorithms.
// `parameterTypes` are the positional arguments, starting with the graph name.
function_set gpuNodeProcedureSet(const char* name, table_func_bind_t bindFunc,
    table_func_t tableFunc,
    std::vector<common::LogicalTypeID> parameterTypes = {common::LogicalTypeID::ANY});

// Writes one (node, value) row per vertex of the projected graph.
template<typename T>
void writeNodeValues(const TableFuncInput& input, const GpuGraph& graph,
    const std::vector<T>& values, const common::LogicalType& type) {
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto mm = storage::MemoryManager::Get(*input.context->clientContext);
    auto output = GpuNodeValueOutput<T>(mm, sharedState, graph.index, values, type);
    GDSUtils::runVertexCompute(input.context, GDSDensityState::DENSE, sharedState->graph.get(),
        output);
    sharedState->factorizedTablePool.mergeLocalTables();
}

// Runs `gpuRun` or `cpuRun` according to the backend parameter and turns kernel errors into
// RuntimeExceptions. Returns true if the GPU ran.
bool runGpuOrCpu(const GpuOptionalParams& params, const std::string& procedure,
    const std::function<void(int32_t device)>& gpuRun, const std::function<void()>& cpuRun);

} // namespace function
} // namespace lbug
