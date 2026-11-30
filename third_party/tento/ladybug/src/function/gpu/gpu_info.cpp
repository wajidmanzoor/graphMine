#include "binder/binder.h"
#include "common/exception/runtime.h"
#include "function/gpu/gpu_functions.h"
#include "function/gpu/gpu_kernels.h"
#include "function/table/bind_data.h"
#include "function/table/bind_input.h"
#include "function/table/simple_table_function.h"

using namespace lbug::common;

namespace lbug {
namespace function {

struct GpuInfoBindData final : TableFuncBindData {
    bool builtWithCuda;
    std::vector<gpu::DeviceInfo> devices;

    GpuInfoBindData(bool builtWithCuda, std::vector<gpu::DeviceInfo> devices,
        binder::expression_vector columns, row_idx_t numRows)
        : TableFuncBindData{std::move(columns), numRows}, builtWithCuda{builtWithCuda},
          devices{std::move(devices)} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<GpuInfoBindData>(builtWithCuda, devices, columns, numRows);
    }
};

static offset_t internalTableFunc(const TableFuncMorsel& morsel, const TableFuncInput& input,
    DataChunk& output) {
    const auto bindData = input.bindData->constPtrCast<GpuInfoBindData>();
    const auto numRows = morsel.endOffset - morsel.startOffset;
    for (auto i = 0u; i < numRows; ++i) {
        output.getValueVectorMutable(0).setValue(i, bindData->builtWithCuda);
        if (bindData->devices.empty()) {
            // One row reporting the build, without a device.
            for (auto col = 1u; col < 6; ++col) {
                output.getValueVectorMutable(col).setNull(i, true);
            }
            continue;
        }
        const auto& device = bindData->devices[morsel.startOffset + i];
        output.getValueVectorMutable(1).setValue<int64_t>(i, device.id);
        output.getValueVectorMutable(2).setValue(i, device.name);
        output.getValueVectorMutable(3).setValue<int64_t>(i,
            static_cast<int64_t>(device.totalMemoryBytes / (1024 * 1024)));
        output.getValueVectorMutable(4).setValue(i,
            std::to_string(device.computeMajor) + "." + std::to_string(device.computeMinor));
        output.getValueVectorMutable(5).setValue<int64_t>(i, device.multiprocessors);
    }
    return numRows;
}

static std::unique_ptr<TableFuncBindData> bindFunc(const main::ClientContext*,
    const TableFuncBindInput* input) {
    std::vector<std::string> columnNames{"built_with_cuda", "device_id", "name", "memory_mb",
        "compute_capability", "multiprocessors"};
    std::vector<LogicalType> columnTypes;
    columnTypes.push_back(LogicalType::BOOL());
    columnTypes.push_back(LogicalType::INT64());
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::INT64());
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::INT64());
    std::vector<gpu::DeviceInfo> devices;
    try {
        devices = gpu::listDevices();
    } catch (const std::runtime_error& e) {
        throw RuntimeException(std::string("GPU_INFO: ") + e.what());
    }
    const auto numRows = devices.empty() ? 1 : devices.size();
    columnNames = TableFunction::extractYieldVariables(columnNames, input->yieldVariables);
    auto columns = input->binder->createVariables(columnNames, columnTypes);
    return std::make_unique<GpuInfoBindData>(gpu::isBuiltWithCuda(), std::move(devices),
        std::move(columns), numRows);
}

function_set GpuInfoFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<TableFunction>(name, std::vector<LogicalTypeID>{});
    function->tableFunc = SimpleTableFunc::getTableFunc(internalTableFunc);
    function->bindFunc = bindFunc;
    function->initSharedStateFunc = SimpleTableFunc::initSharedState;
    function->initLocalStateFunc = TableFunction::initEmptyLocalState;
    functionSet.push_back(std::move(function));
    return functionSet;
}

} // namespace function
} // namespace lbug
