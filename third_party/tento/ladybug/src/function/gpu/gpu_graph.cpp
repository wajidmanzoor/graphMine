#include "function/gpu/gpu_graph.h"

#include <algorithm>
#include <atomic>
#include <limits>
#include <stdexcept>

#include "binder/binder.h"
#include "binder/expression/node_expression.h"
#include "common/exception/runtime.h"
#include "common/string_utils.h"
#include "function/gds/auxiliary_state/gds_auxilary_state.h"
#include "function/gds/gds_frontier.h"
#include "function/gds/gds_state.h"
#include "function/gds/gds_utils.h"
#include "function/table/bind_input.h"
#include "processor/execution_context.h"
#include "transaction/transaction.h"

using namespace lbug::common;
using namespace lbug::graph;

namespace lbug {
namespace function {

GpuVertexIndex::GpuVertexIndex(Graph* graph, transaction::Transaction* transaction) {
    for (auto tableID : graph->getNodeTableIDs()) {
        bases[tableID] = total;
        total += graph->getMaxOffset(transaction, tableID);
    }
    if (total >= std::numeric_limits<uint32_t>::max()) {
        throw RuntimeException("GPU procedures support at most 2^32 - 1 nodes, the graph has " +
                               std::to_string(total) + ".");
    }
}

std::vector<uint32_t> GpuHostCsr::degrees() const {
    std::vector<uint32_t> result(numVertices());
    for (auto v = 0u; v < result.size(); ++v) {
        result[v] = static_cast<uint32_t>(offsets[v + 1] - offsets[v]);
    }
    return result;
}

GpuHostCsr GpuHostCsr::transpose() const {
    const auto n = numVertices();
    GpuHostCsr result;
    result.offsets.assign(n + 1, 0);
    for (auto target : neighbors) {
        result.offsets[target + 1]++;
    }
    for (auto v = 0u; v < n; ++v) {
        result.offsets[v + 1] += result.offsets[v];
    }
    result.neighbors.resize(neighbors.size());
    auto cursor = std::vector<uint64_t>(result.offsets.begin(), result.offsets.end() - 1);
    // Sources are visited in increasing order, so each in-neighbor list comes out sorted.
    for (auto u = 0u; u < n; ++u) {
        for (auto e = offsets[u]; e < offsets[u + 1]; ++e) {
            result.neighbors[cursor[neighbors[e]]++] = u;
        }
    }
    return result;
}

GpuHostCsr GpuHostCsr::simpleUndirected(const GpuHostCsr& in) const {
    const auto n = numVertices();
    GpuHostCsr result;
    result.offsets.assign(n + 1, 0);
    result.neighbors.reserve(neighbors.size() + in.neighbors.size());
    for (auto v = 0u; v < n; ++v) {
        // Merge two sorted lists, dropping duplicates and the vertex itself.
        auto i = offsets[v], iEnd = offsets[v + 1];
        auto j = in.offsets[v], jEnd = in.offsets[v + 1];
        uint32_t last = std::numeric_limits<uint32_t>::max();
        while (i < iEnd || j < jEnd) {
            uint32_t next;
            if (j >= jEnd || (i < iEnd && neighbors[i] <= in.neighbors[j])) {
                next = neighbors[i++];
            } else {
                next = in.neighbors[j++];
            }
            if (next != v && next != last) {
                result.neighbors.push_back(next);
                last = next;
            }
        }
        result.offsets[v + 1] = result.neighbors.size();
    }
    return result;
}

GpuHostCsr GpuHostCsr::simplified() const {
    const auto n = numVertices();
    GpuHostCsr result;
    result.offsets.assign(n + 1, 0);
    result.neighbors.reserve(neighbors.size());
    for (auto v = 0u; v < n; ++v) {
        uint32_t last = std::numeric_limits<uint32_t>::max();
        for (auto e = offsets[v]; e < offsets[v + 1]; ++e) {
            // Lists are sorted, so parallel edges are adjacent.
            if (neighbors[e] != v && neighbors[e] != last) {
                result.neighbors.push_back(neighbors[e]);
                last = neighbors[e];
            }
        }
        result.offsets[v + 1] = result.neighbors.size();
    }
    return result;
}

namespace {

// Counts (pass 1) or stores (pass 2) the forward edges of every bound node. The frontier holds
// all nodes of the projected graph, so each edge is seen once, with its source as the bound node.
class CollectEdgesCompute : public EdgeCompute {
public:
    CollectEdgesCompute(const GpuVertexIndex& index, const uint8_t* active,
        std::atomic<uint64_t>* counters, uint32_t* neighbors)
        : index{index}, active{active}, counters{counters}, neighbors{neighbors} {}

    std::vector<nodeID_t> edgeCompute(nodeID_t boundNodeID, NbrScanState::Chunk& chunk,
        bool) override {
        const auto u = index.toDense(boundNodeID);
        if (!isActive(u)) {
            return {};
        }
        chunk.forEach([&](auto nbrs, auto, auto i) {
            const auto v = index.toDense(nbrs[i]);
            if (!isActive(v)) {
                return;
            }
            const auto slot = counters[u].fetch_add(1, std::memory_order_relaxed);
            if (neighbors != nullptr) {
                neighbors[slot] = static_cast<uint32_t>(v);
            }
        });
        return {};
    }

    std::unique_ptr<EdgeCompute> copy() override {
        return std::make_unique<CollectEdgesCompute>(index, active, counters, neighbors);
    }

private:
    bool isActive(uint64_t v) const { return active == nullptr || active[v] != 0; }

    const GpuVertexIndex& index;
    const uint8_t* active;
    // Pass 1: out-degree per vertex. Pass 2: next free slot in `neighbors` per vertex.
    std::atomic<uint64_t>* counters;
    uint32_t* neighbors;
};

void scanAllEdges(processor::ExecutionContext* context, GDSFuncSharedState& sharedState,
    std::unique_ptr<EdgeCompute> edgeCompute) {
    auto graph = sharedState.graph.get();
    auto mask = sharedState.getGraphNodeMaskMap();
    auto frontierPair =
        std::make_unique<DenseFrontierPair>(DenseFrontier::getVisitedFrontier(context, graph, mask),
            DenseFrontier::getVisitedFrontier(context, graph, mask));
    auto computeState = GDSComputeState(std::move(frontierPair), std::move(edgeCompute),
        std::make_unique<EmptyGDSAuxiliaryState>());
    computeState.frontierPair->resetCurrentIter();
    computeState.frontierPair->setActiveNodesForNextIter();
    GDSUtils::runAlgorithmEdgeCompute(context, computeState, graph, ExtendDirection::FWD, 1);
}

} // namespace

GpuGraph buildGpuGraph(processor::ExecutionContext* context, GDSFuncSharedState& sharedState) {
    auto graph = sharedState.graph.get();
    auto transaction = transaction::Transaction::Get(*context->clientContext);
    GpuGraph result;
    result.index = GpuVertexIndex(graph, transaction);
    const auto n = result.index.numVertices();

    if (auto mask = sharedState.getGraphNodeMaskMap(); mask != nullptr) {
        result.active.assign(n, 1);
        for (auto tableID : graph->getNodeTableIDs()) {
            if (!mask->containsTableID(tableID)) {
                continue;
            }
            auto semiMask = mask->getOffsetMask(tableID);
            const auto base = result.index.base(tableID);
            const auto maxOffset = graph->getMaxOffset(transaction, tableID);
            for (offset_t offset = 0; offset < maxOffset; ++offset) {
                result.active[base + offset] = semiMask->isMasked(offset) ? 1 : 0;
            }
        }
    }

    // Pass 1: out-degrees.
    std::vector<std::atomic<uint64_t>> counters(n);
    for (auto& counter : counters) {
        counter.store(0, std::memory_order_relaxed);
    }
    scanAllEdges(context, sharedState,
        std::make_unique<CollectEdgesCompute>(result.index, result.activeData(), counters.data(),
            nullptr));
    auto& out = result.out;
    out.offsets.assign(n + 1, 0);
    for (auto v = 0u; v < n; ++v) {
        out.offsets[v + 1] = out.offsets[v] + counters[v].load(std::memory_order_relaxed);
        counters[v].store(out.offsets[v], std::memory_order_relaxed);
    }
    // Pass 2: neighbors, each vertex filling its own range.
    out.neighbors.resize(out.offsets[n]);
    scanAllEdges(context, sharedState,
        std::make_unique<CollectEdgesCompute>(result.index, result.activeData(), counters.data(),
            out.neighbors.data()));
    for (auto v = 0u; v < n; ++v) {
        std::sort(out.neighbors.begin() + out.offsets[v], out.neighbors.begin() + out.offsets[v + 1]);
    }
    return result;
}

void GpuBackend::validate(std::string backend) {
    backend = StringUtils::getLower(backend);
    if (backend != "auto" && backend != "gpu" && backend != "cpu") {
        throw BinderException("backend must be 'auto', 'gpu' or 'cpu', got '" + backend + "'.");
    }
}

void GpuDevice::validate(int64_t device) {
    if (device < 0) {
        throw BinderException("device must be a non-negative CUDA device id.");
    }
}

bool GpuOptionalParams::tryParse(const std::shared_ptr<binder::Expression>& param) {
    auto name = StringUtils::getLower(param->getAlias());
    if (name == GpuBackend::NAME) {
        backend = OptionalParam<GpuBackend>(param);
        return true;
    }
    if (name == GpuDevice::NAME) {
        device = OptionalParam<GpuDevice>(param);
        return true;
    }
    return false;
}

void GpuOptionalParams::evaluateParams(main::ClientContext* context) {
    backend.evaluateParam(context);
    device.evaluateParam(context);
}

GpuBasicOptionalParams::GpuBasicOptionalParams(const binder::expression_vector& params) {
    for (auto& param : params) {
        if (!tryParse(param)) {
            throw BinderException("Unknown optional parameter: " + param->getAlias());
        }
    }
}

std::unique_ptr<TableFuncBindData> bindGpuNodeProcedure(main::ClientContext* context,
    const TableFuncBindInput* input, const std::string& valueColumn, const LogicalType& valueType,
    std::unique_ptr<OptionalParams> optionalParams) {
    auto graphName = input->getLiteralVal<std::string>(0);
    auto graphEntry = GDSFunction::bindGraphEntry(*context, graphName);
    auto nodeOutput = GDSFunction::bindNodeOutput(*input, graphEntry.getNodeEntries());
    binder::expression_vector columns;
    columns.push_back(nodeOutput->constCast<binder::NodeExpression>().getInternalID());
    columns.push_back(input->binder->createVariable(valueColumn, valueType.copy()));
    auto bindData = std::make_unique<GDSBindData>(std::move(columns), std::move(graphEntry),
        binder::expression_vector{nodeOutput});
    bindData->optionalParams = std::move(optionalParams);
    return bindData;
}

function_set gpuNodeProcedureSet(const char* name, table_func_bind_t bindFunc,
    table_func_t tableFunc, std::vector<LogicalTypeID> parameterTypes) {
    function_set result;
    auto func = std::make_unique<TableFunction>(name, std::move(parameterTypes));
    func->bindFunc = std::move(bindFunc);
    func->tableFunc = std::move(tableFunc);
    func->initSharedStateFunc = GDSFunction::initSharedState;
    func->initLocalStateFunc = TableFunction::initEmptyLocalState;
    func->canParallelFunc = [] { return false; };
    func->getLogicalPlanFunc = GDSFunction::getLogicalPlan;
    func->getPhysicalPlanFunc = GDSFunction::getPhysicalPlan;
    result.push_back(std::move(func));
    return result;
}

bool runGpuOrCpu(const GpuOptionalParams& params, const std::string& procedure,
    const std::function<void(int32_t device)>& gpuRun, const std::function<void()>& cpuRun) {
    const auto backend = StringUtils::getLower(params.backend.getParamVal());
    const auto device = params.device.getParamVal();
    bool useGpu = false;
    if (backend != "cpu") {
        if (!gpu::isBuiltWithCuda()) {
            if (backend == "gpu") {
                throw RuntimeException(procedure + ": backend 'gpu' requested, but this build of "
                                                   "Ladybug has no CUDA support (LBUG_ENABLE_GPU).");
            }
        } else {
            std::vector<gpu::DeviceInfo> devices;
            try {
                devices = gpu::listDevices();
            } catch (const std::exception& e) {
                throw RuntimeException(procedure + ": " + e.what());
            }
            if (device < static_cast<int64_t>(devices.size())) {
                useGpu = true;
            } else if (backend == "gpu") {
                throw RuntimeException(procedure + ": CUDA device " + std::to_string(device) +
                                       " not found (" + std::to_string(devices.size()) +
                                       " visible).");
            }
        }
    }
    try {
        if (useGpu) {
            gpuRun(static_cast<int32_t>(device));
        } else {
            cpuRun();
        }
    } catch (const std::runtime_error& e) {
        throw RuntimeException(procedure + ": " + e.what());
    }
    return useGpu;
}

} // namespace function
} // namespace lbug
