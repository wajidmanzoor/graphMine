// Structural GPU procedures: connected components, k-core and triangle counting.
#include "function/gpu/gpu_functions.h"
#include "function/gpu/gpu_graph.h"
#include "common/string_utils.h"
#include "function/table/bind_input.h"

using namespace lbug::common;

namespace lbug {
namespace function {

static constexpr char GROUP_ID_COLUMN_NAME[] = "group_id";
static constexpr char K_DEGREE_COLUMN_NAME[] = "k_degree";
static constexpr char TRIANGLES_COLUMN_NAME[] = "triangles";

template<typename T>
static std::vector<int64_t> toInt64(const std::vector<T>& values) {
    return std::vector<int64_t>(values.begin(), values.end());
}

static const GpuOptionalParams& gpuParams(const TableFuncInput& input) {
    return input.bindData->optionalParams->constCast<GpuOptionalParams>();
}

template<const char* COLUMN>
static std::unique_ptr<TableFuncBindData> bindInt64Output(main::ClientContext* context,
    const TableFuncBindInput* input) {
    return bindGpuNodeProcedure(context, input, COLUMN, LogicalType::INT64(),
        std::make_unique<GpuBasicOptionalParams>(input->optionalParamsLegacy));
}

// Edges are taken in both directions; group_id is the smallest dense node index of the component.
static offset_t wccTableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto graph = buildGpuGraph(input.context, *sharedState);
    const auto undirected = graph.out.simpleUndirected(graph.out.transpose());
    std::vector<uint32_t> component(graph.index.numVertices());
    runGpuOrCpu(
        gpuParams(input), GpuWccFunction::name,
        [&](int32_t device) { gpu::wccCuda(device, undirected.view(), component.data()); },
        [&] { gpu::wccCpu(undirected.view(), component.data()); });
    writeNodeValues(input, graph, toInt64(component), LogicalType::INT64());
    return 0;
}

static offset_t sccTableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto graph = buildGpuGraph(input.context, *sharedState);
    const auto in = graph.out.transpose();
    std::vector<uint32_t> component(graph.index.numVertices());
    runGpuOrCpu(
        gpuParams(input), GpuSccFunction::name,
        [&](int32_t device) {
            gpu::sccCuda(device, graph.out.view(), in.view(), component.data());
        },
        [&] { gpu::sccCpu(graph.out.view(), in.view(), component.data()); });
    writeNodeValues(input, graph, toInt64(component), LogicalType::INT64());
    return 0;
}

static offset_t kCoreTableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto graph = buildGpuGraph(input.context, *sharedState);
    const auto in = graph.out.transpose();
    std::vector<uint32_t> core(graph.index.numVertices());
    runGpuOrCpu(
        gpuParams(input), GpuKCoreFunction::name,
        [&](int32_t device) {
            gpu::kCoreCuda(device, graph.out.view(), in.view(), graph.activeData(), core.data());
        },
        [&] { gpu::kCoreCpu(graph.out.view(), in.view(), graph.activeData(), core.data()); });
    writeNodeValues(input, graph, toInt64(core), LogicalType::INT64());
    return 0;
}

// Direction, parallel edges and self-loops are ignored.
static offset_t triangleCountTableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto graph = buildGpuGraph(input.context, *sharedState);
    const auto undirected = graph.out.simpleUndirected(graph.out.transpose());
    std::vector<uint64_t> triangles(graph.index.numVertices());
    runGpuOrCpu(
        gpuParams(input), GpuTriangleCountFunction::name,
        [&](int32_t device) {
            gpu::triangleCountCuda(device, undirected.view(), triangles.data());
        },
        [&] { gpu::triangleCountCpu(undirected.view(), triangles.data()); });
    writeNodeValues(input, graph, toInt64(triangles), LogicalType::INT64());
    return 0;
}

function_set GpuWccFunction::getFunctionSet() {
    return gpuNodeProcedureSet(name, bindInt64Output<GROUP_ID_COLUMN_NAME>, wccTableFunc);
}

function_set GpuSccFunction::getFunctionSet() {
    return gpuNodeProcedureSet(name, bindInt64Output<GROUP_ID_COLUMN_NAME>, sccTableFunc);
}

function_set GpuKCoreFunction::getFunctionSet() {
    return gpuNodeProcedureSet(name, bindInt64Output<K_DEGREE_COLUMN_NAME>, kCoreTableFunc);
}

function_set GpuTriangleCountFunction::getFunctionSet() {
    return gpuNodeProcedureSet(name, bindInt64Output<TRIANGLES_COLUMN_NAME>,
        triangleCountTableFunc);
}

// ---------------------------------------------------------------------------------------------
// Betweenness centrality (Brandes): unweighted, on the simple graph (parallel edges and self-loops
// ignored), following edge direction unless undirected := true. samples := k > 0 accumulates
// shortest paths from k sources spread evenly over the nodes and scales by numNodes / k.

struct GpuSamples {
    static constexpr const char* NAME = "samples";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::INT64;
    static constexpr int64_t DEFAULT_VALUE = 0;
    static void validate(int64_t samples) {
        if (samples < 0) {
            throw BinderException("samples must be >= 0 (0 means every node is a source).");
        }
    }
};

struct GpuUndirected {
    static constexpr const char* NAME = "undirected";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::BOOL;
    static constexpr bool DEFAULT_VALUE = false;
};

struct GpuBetweennessOptionalParams final : public GpuOptionalParams {
    OptionalParam<GpuSamples> samples;
    OptionalParam<GpuUndirected> undirected;

    GpuBetweennessOptionalParams() = default;

    explicit GpuBetweennessOptionalParams(const binder::expression_vector& params) {
        for (auto& param : params) {
            if (tryParse(param)) {
                continue;
            }
            auto name = StringUtils::getLower(param->getAlias());
            if (name == GpuSamples::NAME) {
                samples = OptionalParam<GpuSamples>(param);
            } else if (name == GpuUndirected::NAME) {
                undirected = OptionalParam<GpuUndirected>(param);
            } else {
                throw BinderException("Unknown optional parameter: " + param->getAlias());
            }
        }
    }

    void evaluateParams(main::ClientContext* context) override {
        GpuOptionalParams::evaluateParams(context);
        samples.evaluateParam(context);
        undirected.evaluateParam(context);
    }

    std::unique_ptr<OptionalParams> copy() override {
        return std::make_unique<GpuBetweennessOptionalParams>(*this);
    }
};

static constexpr char CENTRALITY_COLUMN_NAME[] = "centrality";

static offset_t betweennessTableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto& params = input.bindData->optionalParams->constCast<GpuBetweennessOptionalParams>();
    auto graph = buildGpuGraph(input.context, *sharedState);
    const bool undirected = params.undirected.getParamVal();
    const auto simple =
        undirected ? graph.out.simpleUndirected(graph.out.transpose()) : graph.out.simplified();
    std::vector<uint32_t> nodes;
    for (uint64_t v = 0; v < graph.index.numVertices(); ++v) {
        if (graph.activeData() == nullptr || graph.active[v] != 0) {
            nodes.push_back(static_cast<uint32_t>(v));
        }
    }
    const auto samples = static_cast<uint64_t>(params.samples.getParamVal());
    std::vector<uint32_t> sources;
    double scale = undirected ? 0.5 : 1.0;
    if (samples == 0 || samples >= nodes.size()) {
        sources = nodes;
    } else {
        for (uint64_t i = 0; i < samples; ++i) {
            sources.push_back(nodes[i * nodes.size() / samples]);
        }
        scale *= static_cast<double>(nodes.size()) / static_cast<double>(samples);
    }
    std::vector<double> centrality(graph.index.numVertices());
    runGpuOrCpu(
        params, GpuBetweennessFunction::name,
        [&](int32_t device) {
            gpu::betweennessCuda(device, simple.view(), sources, scale, centrality.data());
        },
        [&] { gpu::betweennessCpu(simple.view(), sources, scale, centrality.data()); });
    writeNodeValues(input, graph, centrality, LogicalType::DOUBLE());
    return 0;
}

static std::unique_ptr<TableFuncBindData> betweennessBindFunc(main::ClientContext* context,
    const TableFuncBindInput* input) {
    return bindGpuNodeProcedure(context, input, CENTRALITY_COLUMN_NAME, LogicalType::DOUBLE(),
        std::make_unique<GpuBetweennessOptionalParams>(input->optionalParamsLegacy));
}

function_set GpuBetweennessFunction::getFunctionSet() {
    return gpuNodeProcedureSet(name, betweennessBindFunc, betweennessTableFunc);
}

// ---------------------------------------------------------------------------------------------
// Louvain on the simple undirected graph; parameters and output column as the algo extension's
// LOUVAIN (see gpu_kernels.h for the deterministic local-moving rule).

struct GpuMaxPhases {
    static constexpr const char* NAME = "maxphases";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::INT64;
    static constexpr int64_t DEFAULT_VALUE = 20;
    static void validate(int64_t maxPhases) {
        if (maxPhases < 0) {
            throw BinderException("maxPhases must be a non-negative integer.");
        }
    }
};

struct GpuLouvainMaxIterations {
    static constexpr const char* NAME = "maxiterations";
    static constexpr LogicalTypeID TYPE = LogicalTypeID::INT64;
    static constexpr int64_t DEFAULT_VALUE = 20;
    static void validate(int64_t maxIterations) {
        if (maxIterations < 1) {
            throw BinderException("maxIterations must be a positive integer.");
        }
    }
};

struct GpuLouvainOptionalParams final : public GpuOptionalParams {
    OptionalParam<GpuMaxPhases> maxPhases;
    OptionalParam<GpuLouvainMaxIterations> maxIterations;

    GpuLouvainOptionalParams() = default;

    explicit GpuLouvainOptionalParams(const binder::expression_vector& params) {
        for (auto& param : params) {
            if (tryParse(param)) {
                continue;
            }
            auto name = StringUtils::getLower(param->getAlias());
            if (name == GpuMaxPhases::NAME) {
                maxPhases = OptionalParam<GpuMaxPhases>(param);
            } else if (name == GpuLouvainMaxIterations::NAME) {
                maxIterations = OptionalParam<GpuLouvainMaxIterations>(param);
            } else {
                throw BinderException("Unknown optional parameter: " + param->getAlias());
            }
        }
    }

    void evaluateParams(main::ClientContext* context) override {
        GpuOptionalParams::evaluateParams(context);
        maxPhases.evaluateParam(context);
        maxIterations.evaluateParam(context);
    }

    std::unique_ptr<OptionalParams> copy() override {
        return std::make_unique<GpuLouvainOptionalParams>(*this);
    }
};

static constexpr char LOUVAIN_ID_COLUMN_NAME[] = "louvain_id";

static offset_t louvainTableFunc(const TableFuncInput& input, TableFuncOutput&) {
    auto sharedState = input.sharedState->ptrCast<GDSFuncSharedState>();
    auto& params = input.bindData->optionalParams->constCast<GpuLouvainOptionalParams>();
    auto graph = buildGpuGraph(input.context, *sharedState);
    const auto undirected = graph.out.simpleUndirected(graph.out.transpose());
    gpu::LouvainParams louvainParams;
    louvainParams.maxPhases = params.maxPhases.getParamVal();
    louvainParams.maxIterations = params.maxIterations.getParamVal();
    std::vector<uint32_t> community(graph.index.numVertices());
    runGpuOrCpu(
        params, GpuLouvainFunction::name,
        [&](int32_t device) {
            gpu::louvainCuda(device, undirected.view(), louvainParams, community.data());
        },
        [&] { gpu::louvainCpu(undirected.view(), louvainParams, community.data()); });
    writeNodeValues(input, graph, toInt64(community), LogicalType::INT64());
    return 0;
}

static std::unique_ptr<TableFuncBindData> louvainBindFunc(main::ClientContext* context,
    const TableFuncBindInput* input) {
    return bindGpuNodeProcedure(context, input, LOUVAIN_ID_COLUMN_NAME, LogicalType::INT64(),
        std::make_unique<GpuLouvainOptionalParams>(input->optionalParamsLegacy));
}

function_set GpuLouvainFunction::getFunctionSet() {
    return gpuNodeProcedureSet(name, louvainBindFunc, louvainTableFunc);
}

} // namespace function
} // namespace lbug
