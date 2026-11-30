#include "binder/binder.h"
#include "binder/expression/node_expression.h"
#include "common/exception/runtime.h"
#include "common/string_utils.h"
#include "common/types/value/nested.h"
#include "function/gds/gds_utils.h"
#include "function/gpu/gpu_functions.h"
#include "function/gpu/gpu_graph.h"
#include "function/table/bind_input.h"
#include "processor/execution_context.h"
#include "storage/buffer_manager/memory_manager.h"
#include "transaction/transaction.h"

using namespace lbug::binder;
using namespace lbug::common;

namespace lbug {
namespace function {

// Same names, types and defaults as the algo extension's PAGE_RANK.
struct GpuDampingFactor {
    static constexpr const char* NAME = "dampingfactor";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::DOUBLE;
    static constexpr double DEFAULT_VALUE = 0.85;
    static void validate(double dampingFactor) {
        if (dampingFactor < 0 || dampingFactor >= 1) {
            throw BinderException("Damping factor must be in the [0, 1).");
        }
    }
};

struct GpuMaxIterations {
    static constexpr const char* NAME = "maxiterations";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::INT64;
    static constexpr int64_t DEFAULT_VALUE = 20;
    static void validate(int64_t maxIterations) {
        if (maxIterations < 1) {
            throw BinderException("maxIterations must be a positive integer.");
        }
    }
};

struct GpuTolerance {
    static constexpr const char* NAME = "tolerance";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::DOUBLE;
    static constexpr double DEFAULT_VALUE = 0.0000001;
};

struct GpuNormalizeInitial {
    static constexpr const char* NAME = "normalizeinitial";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::BOOL;
    static constexpr bool DEFAULT_VALUE = true;
};

// Personalized PageRank only: the node table that the source offsets refer to; may be omitted when
// the projected graph has a single node table.
struct GpuSourceTable {
    static constexpr const char* NAME = "sourcetable";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::STRING;
    static constexpr const char* DEFAULT_VALUE = "";
};

struct GpuPageRankOptionalParams final : public GpuOptionalParams {
    OptionalParam<GpuDampingFactor> dampingFactor;
    OptionalParam<GpuMaxIterations> maxIterations;
    OptionalParam<GpuTolerance> tolerance;
    OptionalParam<GpuNormalizeInitial> normalizeInitial;
    OptionalParam<GpuSourceTable> sourceTable;

    GpuPageRankOptionalParams() = default;

    GpuPageRankOptionalParams(const expression_vector& params, bool personalized) {
        for (auto& param : params) {
            if (tryParse(param)) {
                continue;
            }
            auto name = StringUtils::getLower(param->getAlias());
            if (personalized && name == GpuSourceTable::NAME) {
                sourceTable = OptionalParam<GpuSourceTable>(param);
            } else if (!personalized && name == GpuNormalizeInitial::NAME) {
                normalizeInitial = OptionalParam<GpuNormalizeInitial>(param);
            } else if (name == GpuDampingFactor::NAME) {
                dampingFactor = OptionalParam<GpuDampingFactor>(param);
            } else if (name == GpuMaxIterations::NAME) {
                maxIterations = OptionalParam<GpuMaxIterations>(param);
            } else if (name == GpuTolerance::NAME) {
                tolerance = OptionalParam<GpuTolerance>(param);
            } else {
                throw BinderException("Unknown optional parameter: " + param->getAlias());
            }
        }
    }

    void evaluateParams(main::ClientContext* context) override {
        GpuOptionalParams::evaluateParams(context);
        dampingFactor.evaluateParam(context);
        maxIterations.evaluateParam(context);
        tolerance.evaluateParam(context);
        normalizeInitial.evaluateParam(context);
        sourceTable.evaluateParam(context);
    }

    std::unique_ptr<OptionalParams> copy() override {
        return std::make_unique<GpuPageRankOptionalParams>(*this);
    }
};

static offset_t tableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto clientContext = input.context->clientContext;
    auto transaction = transaction::Transaction::Get(*clientContext);
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto graph = sharedState->graph.get();
    auto& params = input.bindData->optionalParams->constCast<GpuPageRankOptionalParams>();

    auto gpuGraph = buildGpuGraph(input.context, *sharedState);
    const auto inEdges = gpuGraph.out.transpose();
    const auto outDegrees = gpuGraph.out.degrees();
    const auto numNodes = graph->getNumNodes(transaction);
    gpu::PageRankParams pageRankParams;
    pageRankParams.dampingFactor = params.dampingFactor.getParamVal();
    pageRankParams.tolerance = params.tolerance.getParamVal();
    pageRankParams.maxIterations = params.maxIterations.getParamVal();
    pageRankParams.initialValue =
        params.normalizeInitial.getParamVal() && numNodes > 0 ? 1.0 / numNodes : 1.0;
    std::vector<double> ranks(gpuGraph.index.numVertices());
    runGpuOrCpu(
        params, GpuPageRankFunction::name,
        [&](int32_t device) {
            gpu::pageRankCuda(device, inEdges.view(), outDegrees.data(), gpuGraph.activeData(),
                nullptr, pageRankParams, ranks.data());
        },
        [&] {
            gpu::pageRankCpu(inEdges.view(), outDegrees.data(), gpuGraph.activeData(), nullptr,
                pageRankParams, ranks.data());
        });

    writeNodeValues(input, gpuGraph, ranks, LogicalType::DOUBLE());
    return 0;
}

static constexpr char RANK_COLUMN_NAME[] = "rank";

static std::unique_ptr<TableFuncBindData> bindFunc(main::ClientContext* context,
    const TableFuncBindInput* input) {
    return bindGpuNodeProcedure(context, input, RANK_COLUMN_NAME, LogicalType::DOUBLE(),
        std::make_unique<GpuPageRankOptionalParams>(input->optionalParamsLegacy,
            false /* personalized */));
}

function_set GpuPageRankFunction::getFunctionSet() {
    return gpuNodeProcedureSet(name, bindFunc, tableFunc);
}

// ---------------------------------------------------------------------------------------------
// Personalized PageRank: CALL gpu_personalized_page_rank('G', [offset, ...]). Teleportation (and
// the initial rank) is spread uniformly over the source nodes, given as node offsets in
// `sourceTable` like GDS_PPR's rowids.

struct GpuPprBindData final : public GDSBindData {
    std::vector<uint64_t> sourceOffsets;

    GpuPprBindData(GDSBindData base, std::vector<uint64_t> sourceOffsets)
        : GDSBindData{std::move(base)}, sourceOffsets{std::move(sourceOffsets)} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<GpuPprBindData>(*this);
    }
};

static std::vector<double> teleportVector(const GpuPprBindData& bindData,
    const GpuPageRankOptionalParams& params, const GpuGraph& graph, graph::Graph* projected,
    transaction::Transaction* transaction) {
    const auto& nodeEntries = bindData.graphEntry.getNodeEntries();
    auto tableName = params.sourceTable.getParamVal();
    catalog::TableCatalogEntry* sourceEntry = nullptr;
    if (tableName.empty()) {
        if (nodeEntries.size() != 1) {
            throw RuntimeException(std::string(GpuPersonalizedPageRankFunction::name) +
                                   ": the graph has several node tables; set sourceTable.");
        }
        sourceEntry = nodeEntries[0];
    } else {
        for (auto* entry : nodeEntries) {
            if (StringUtils::caseInsensitiveEquals(entry->getName(), tableName)) {
                sourceEntry = entry;
            }
        }
        if (sourceEntry == nullptr) {
            throw RuntimeException(std::string(GpuPersonalizedPageRankFunction::name) +
                                   ": node table " + tableName + " is not in the graph.");
        }
    }
    const auto tableID = sourceEntry->getTableID();
    const auto maxOffset = projected->getMaxOffset(transaction, tableID);
    std::vector<uint64_t> dense;
    for (auto offset : bindData.sourceOffsets) {
        if (offset >= maxOffset) {
            throw RuntimeException(std::string(GpuPersonalizedPageRankFunction::name) +
                                   ": source offset " + std::to_string(offset) + " is out of range.");
        }
        const auto v = graph.index.base(tableID) + offset;
        if (graph.activeData() != nullptr && graph.active[v] == 0) {
            throw RuntimeException(std::string(GpuPersonalizedPageRankFunction::name) +
                                   ": source offset " + std::to_string(offset) +
                                   " is not in the projected graph.");
        }
        dense.push_back(v);
    }
    std::sort(dense.begin(), dense.end());
    dense.erase(std::unique(dense.begin(), dense.end()), dense.end());
    std::vector<double> teleport(graph.index.numVertices(), 0.0);
    for (auto v : dense) {
        teleport[v] = 1.0 / dense.size();
    }
    return teleport;
}

static offset_t pprTableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto transaction = transaction::Transaction::Get(*input.context->clientContext);
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    const auto& bindData = *input.bindData->constPtrCast<GpuPprBindData>();
    auto& params = bindData.optionalParams->constCast<GpuPageRankOptionalParams>();

    auto gpuGraph = buildGpuGraph(input.context, *sharedState);
    const auto teleport =
        teleportVector(bindData, params, gpuGraph, sharedState->graph.get(), transaction);
    const auto inEdges = gpuGraph.out.transpose();
    const auto outDegrees = gpuGraph.out.degrees();
    gpu::PageRankParams pageRankParams;
    pageRankParams.dampingFactor = params.dampingFactor.getParamVal();
    pageRankParams.tolerance = params.tolerance.getParamVal();
    pageRankParams.maxIterations = params.maxIterations.getParamVal();
    std::vector<double> ranks(gpuGraph.index.numVertices());
    runGpuOrCpu(
        params, GpuPersonalizedPageRankFunction::name,
        [&](int32_t device) {
            gpu::pageRankCuda(device, inEdges.view(), outDegrees.data(), gpuGraph.activeData(),
                teleport.data(), pageRankParams, ranks.data());
        },
        [&] {
            gpu::pageRankCpu(inEdges.view(), outDegrees.data(), gpuGraph.activeData(),
                teleport.data(), pageRankParams, ranks.data());
        });
    writeNodeValues(input, gpuGraph, ranks, LogicalType::DOUBLE());
    return 0;
}

static std::unique_ptr<TableFuncBindData> pprBindFunc(main::ClientContext* context,
    const TableFuncBindInput* input) {
    const auto& value = input->getValue(1);
    if (value.getDataType().getLogicalTypeID() != LogicalTypeID::LIST) {
        throw BinderException(std::string(GpuPersonalizedPageRankFunction::name) +
                              ": the second argument must be a list of source node offsets.");
    }
    std::vector<uint64_t> sources;
    for (auto i = 0u; i < NestedVal::getChildrenSize(&value); ++i) {
        const auto* child = NestedVal::getChildVal(&value, i);
        if (child->isNull() || child->getDataType().getLogicalTypeID() != LogicalTypeID::INT64 ||
            child->getValue<int64_t>() < 0) {
            throw BinderException(std::string(GpuPersonalizedPageRankFunction::name) +
                                  ": sources must be a list of non-negative node offsets.");
        }
        sources.push_back(static_cast<uint64_t>(child->getValue<int64_t>()));
    }
    if (sources.empty()) {
        throw BinderException(std::string(GpuPersonalizedPageRankFunction::name) +
                              " requires at least one source node.");
    }
    auto base = bindGpuNodeProcedure(context, input, RANK_COLUMN_NAME, LogicalType::DOUBLE(),
        std::make_unique<GpuPageRankOptionalParams>(input->optionalParamsLegacy,
            true /* personalized */));
    return std::make_unique<GpuPprBindData>(std::move(base->cast<GDSBindData>()),
        std::move(sources));
}

function_set GpuPersonalizedPageRankFunction::getFunctionSet() {
    return gpuNodeProcedureSet(name, pprBindFunc, pprTableFunc,
        {LogicalTypeID::ANY, LogicalTypeID::ANY});
}

} // namespace function
} // namespace lbug
