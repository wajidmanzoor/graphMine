#include <atomic>
#include <format>
#include <limits>

#include "binder/binder.h"
#include "binder/query/reading_clause/bound_table_function_call.h"
#include "catalog/catalog.h"
#include "catalog/catalog_entry/index_catalog_entry.h"
#include "catalog/catalog_entry/node_table_catalog_entry.h"
#include "catalog/catalog_entry/rel_group_catalog_entry.h"
#include "catalog/hnsw_index_catalog_entry.h"
#include "common/exception/binder.h"
#include "common/mask.h"
#include "common/string_utils.h"
#include "common/types/value/value.h"
#include "function/hnsw_index_functions.h"
#include "function/hnsw_query_utils.h"
#include "function/table/bind_input.h"
#include "index/hnsw_index_utils.h"
#include "main/client_context.h"
#include "planner/operator/logical_hash_join.h"
#include "planner/operator/logical_projection.h"
#include "planner/operator/logical_table_function_call.h"
#include "planner/operator/sip/logical_semi_masker.h"
#include "planner/planner.h"
#include "processor/execution_context.h"
#include "processor/operator/table_function_call.h"
#include "processor/plan_mapper.h"
#include "storage/buffer_manager/memory_manager.h"
#include "storage/storage_manager.h"
#include "storage/table/node_table.h"

using namespace lbug::common;
using namespace lbug::binder;
using namespace lbug::function;
using namespace lbug::planner;
using namespace lbug::catalog;
using namespace lbug::processor;

namespace lbug {
namespace vector_extension {

// VECTOR_KNN_JOIN(source, source_property, target, target_index, k [, max_distance, exclude_self,
// efs, ...]): for every node of the source table (or projected graph) whose source_property is
// not NULL, the k nearest nodes of the target table (or projected graph) in its HNSW index
// target_index, as rows (src, dst, distance).
struct VectorKnnJoinBindData final : TableFuncBindData {
    NodeTableCatalogEntry* sourceEntry = nullptr;
    property_id_t sourcePropertyID = INVALID_PROPERTY_ID;
    column_id_t sourceColumnID = INVALID_COLUMN_ID;
    NodeTableCatalogEntry* targetEntry = nullptr;
    IndexCatalogEntry* indexEntry = nullptr;
    column_id_t indexColumnID = INVALID_COLUMN_ID;
    uint64_t k = 0;
    double maxDistance = std::numeric_limits<double>::infinity();
    // Leave a node out of its own neighbours (same table on both sides only).
    bool excludeSelf = false;
    QueryHNSWConfig config;
    std::shared_ptr<NodeExpression> srcNode;
    std::shared_ptr<NodeExpression> dstNode;
    // The queries of the projected graphs, if any: they fill the semi masks of the source and the
    // target table. With the same table on both sides there is at most one, used by both sides.
    std::shared_ptr<BoundStatement> sourceFilter;
    std::shared_ptr<BoundStatement> targetFilter;
    // Whether the search uses the target table's mask: the target is a projected graph (with the
    // same table on both sides, the source's graph).
    bool targetMasked = false;

    VectorKnnJoinBindData(expression_vector columns, row_idx_t numRows)
        : TableFuncBindData{std::move(columns), numRows} {}

    bool sameTable() const { return sourceEntry->getTableID() == targetEntry->getTableID(); }

    std::unique_ptr<TableFuncBindData> copy() const override {
        auto result = std::make_unique<VectorKnnJoinBindData>(columns, numRows);
        result->sourceEntry = sourceEntry;
        result->sourcePropertyID = sourcePropertyID;
        result->sourceColumnID = sourceColumnID;
        result->targetEntry = targetEntry;
        result->indexEntry = indexEntry;
        result->indexColumnID = indexColumnID;
        result->k = k;
        result->maxDistance = maxDistance;
        result->excludeSelf = excludeSelf;
        result->config = config;
        result->srcNode = srcNode;
        result->dstNode = dstNode;
        result->sourceFilter = sourceFilter;
        result->targetFilter = targetFilter;
        result->targetMasked = targetMasked;
        return result;
    }
};

struct VectorKnnJoinSharedState final : TableFuncSharedState {
    storage::NodeTable* sourceTable;
    storage::NodeTable* targetTable;
    offset_t numSourceRows;
    offset_t numTargetRows;
    // The next source offset to search from; threads take SOURCE_CHUNK sources at a time.
    std::atomic<offset_t> nextSource{0};

    VectorKnnJoinSharedState(storage::NodeTable* sourceTable, storage::NodeTable* targetTable,
        offset_t numSourceRows, offset_t numTargetRows)
        : TableFuncSharedState{numSourceRows}, sourceTable{sourceTable}, targetTable{targetTable},
          numSourceRows{numSourceRows}, numTargetRows{numTargetRows} {}
};

struct KnnPair {
    offset_t src;
    offset_t dst;
    double distance;
};

struct VectorKnnJoinLocalState final : TableFuncLocalState {
    HNSWSearchState searchState;
    std::unique_ptr<OnDiskEmbeddings> sourceEmbeddings;
    std::unique_ptr<GetEmbeddingsScanState> sourceScanState;
    SemiMask* sourceMask = nullptr;
    std::vector<KnnPair> buffer;
    size_t numOutput = 0;

    VectorKnnJoinLocalState(HNSWSearchState searchState,
        std::unique_ptr<OnDiskEmbeddings> sourceEmbeddings)
        : searchState{std::move(searchState)}, sourceEmbeddings{std::move(sourceEmbeddings)} {
        sourceScanState = this->sourceEmbeddings->constructScanState();
    }
};

static constexpr offset_t SOURCE_CHUNK = 64;
static constexpr const char* MAX_DISTANCE = "max_distance";
static constexpr const char* EXCLUDE_SELF = "exclude_self";
static constexpr const char* SOURCE_FILTER = "source_filter";
static constexpr const char* TARGET_FILTER = "target_filter";

static std::unique_ptr<TableFuncBindData> bindFunc(main::ClientContext* context,
    const TableFuncBindInput* input) {
    const auto name = VectorKnnJoinFunction::name;
    auto catalog = Catalog::Get(*context);
    auto transaction = transaction::Transaction::Get(*context);
    context->setUseInternalCatalogEntry(true /* useInternalCatalogEntry */);
    const auto sourceName = input->getLiteralVal<std::string>(0);
    const auto sourceProperty = input->getLiteralVal<std::string>(1);
    const auto targetName = input->getLiteralVal<std::string>(2);
    const auto indexName = input->getLiteralVal<std::string>(3);
    const auto k = input->getLiteralVal<int64_t>(4);
    if (k <= 0) {
        throw BinderException(std::format("{}: k must be greater than 0.", name));
    }
    auto filterBinder = Binder(context);
    auto source = bindTableOrGraph(context, sourceName, &filterBinder);
    auto target = bindTableOrGraph(context, targetName, &filterBinder);
    // source_filter / target_filter (2026-11-15): a Cypher query that returns the nodes of the
    // side's table to use, as a projected graph would, without creating one. semantic_join_knn
    // passes the WHERE's own conditions on each side this way, so that the search runs on the
    // nodes that pass them instead of filtering its candidates afterwards.
    std::string sourceFilterQuery, targetFilterQuery;
    for (auto& [paramName, value] : input->optionalParams) {
        auto lowerName = StringUtils::getLower(paramName);
        if (lowerName != SOURCE_FILTER && lowerName != TARGET_FILTER) {
            continue;
        }
        value.validateType(LogicalTypeID::STRING);
        (lowerName == SOURCE_FILTER ? sourceFilterQuery : targetFilterQuery) =
            value.getValue<std::string>();
    }
    auto applyFilter = [&](BoundTableOrGraph& side, const std::string& query,
                           const char* paramName) {
        if (query.empty()) {
            return;
        }
        if (side.filterStatement != nullptr) {
            throw BinderException(std::format(
                "{}: give either a projected graph or {} for a side, not both.", name, paramName));
        }
        auto filter = bindFilterQuery(context, query, &filterBinder);
        if (filter.tableName != side.tableName) {
            throw BinderException(std::format("{}: {} must return nodes of {}, not of {}.", name,
                paramName, side.tableName, filter.tableName));
        }
        side.filterStatement = filter.filterStatement;
    };
    applyFilter(source, sourceFilterQuery, SOURCE_FILTER);
    applyFilter(target, targetFilterQuery, TARGET_FILTER);
    // What filters a side: its projected graph or its filter query; equal keys are one filter.
    auto filterKey = [](const std::string& graphName, const std::string& query,
                         const BoundTableOrGraph& side) -> std::string {
        if (!query.empty()) {
            return "query:" + query;
        }
        return side.filterStatement != nullptr ? "graph:" + graphName : "";
    };
    const auto sameFilter = filterKey(sourceName, sourceFilterQuery, source) ==
                            filterKey(targetName, targetFilterQuery, target);
    auto sourceEntry = HNSWIndexUtils::bindNodeTable(*context, source.tableName);
    auto targetEntry = HNSWIndexUtils::bindNodeTable(*context, target.tableName);
    (void)HNSWIndexUtils::validateIndexExistence(*context, targetEntry, indexName,
        HNSWIndexUtils::IndexOperation::QUERY);
    auto indexEntry = catalog->getIndex(transaction, targetEntry->getTableID(), indexName);
    const auto indexPropertyID = indexEntry->getPropertyIDs()[0];
    const auto& indexType = targetEntry->getProperty(indexPropertyID).getType();
    if (!sourceEntry->containsProperty(sourceProperty)) {
        throw BinderException(std::format("{}: table {} has no property {}.", name,
            sourceEntry->getName(), sourceProperty));
    }
    const auto& sourceType = sourceEntry->getProperty(sourceProperty).getType();
    if (sourceType != indexType) {
        throw BinderException(std::format(
            "{}: {}.{} is {}, but the index {} is on {} vectors. Both sides must have the same "
            "type.",
            name, sourceEntry->getName(), sourceProperty, sourceType.toString(), indexName,
            indexType.toString()));
    }
    const bool sameTable = sourceEntry->getTableID() == targetEntry->getTableID();
    if (sameTable && source.filterStatement != nullptr && target.filterStatement != nullptr &&
        !sameFilter) {
        throw BinderException(std::format(
            "{}: with the same node table on both sides, the source and the target can be "
            "filtered only by the same projected graph or the same filter query.",
            name));
    }
    // Our options, then the search options QUERY_VECTOR_INDEX takes.
    optional_params_t searchParams;
    double maxDistance = std::numeric_limits<double>::infinity();
    bool excludeSelf = sameTable;
    for (auto& [paramName, value] : input->optionalParams) {
        auto lowerName = StringUtils::getLower(paramName);
        if (lowerName == MAX_DISTANCE) {
            switch (value.getDataType().getLogicalTypeID()) {
            case LogicalTypeID::DOUBLE:
                maxDistance = value.getValue<double>();
                break;
            case LogicalTypeID::FLOAT:
                maxDistance = value.getValue<float>();
                break;
            case LogicalTypeID::INT64:
                maxDistance = static_cast<double>(value.getValue<int64_t>());
                break;
            default:
                throw BinderException(std::format("{}: {} must be a number.", name, MAX_DISTANCE));
            }
        } else if (lowerName == EXCLUDE_SELF) {
            value.validateType(LogicalTypeID::BOOL);
            excludeSelf = value.getValue<bool>() && sameTable;
        } else if (lowerName == SOURCE_FILTER || lowerName == TARGET_FILTER) {
            continue; // Bound above.
        } else {
            searchParams.emplace(paramName, value);
        }
    }
    auto columnNames = std::vector<std::string>{"src", "dst", "distance"};
    columnNames = TableFunction::extractYieldVariables(columnNames, input->yieldVariables);
    // A node of the right table already in scope under the yielded name is the output itself:
    // the call then gives the pairs of a MATCH's nodes (semantic_join_knn binds it so, before the
    // MATCH, which joins on them).
    auto bindOutputNode = [&](const std::string& varName, NodeTableCatalogEntry* entry) {
        auto existing = input->binder->getScopeExpression(varName);
        if (existing != nullptr && existing->expressionType == ExpressionType::PATTERN &&
            existing->getDataType().getLogicalTypeID() == LogicalTypeID::NODE) {
            auto node = std::static_pointer_cast<NodeExpression>(existing);
            if (node->getNumEntries() == 1 &&
                node->getEntry(0)->getTableID() == entry->getTableID()) {
                return node;
            }
        }
        auto node = input->binder->createQueryNode(varName, {entry});
        input->binder->addToScope(node->toString(), node);
        return node;
    };
    auto srcNode = bindOutputNode(columnNames[0], sourceEntry);
    auto dstNode = bindOutputNode(columnNames[1], targetEntry);
    expression_vector columns{srcNode->getInternalID(), dstNode->getInternalID(),
        input->binder->createVariable(columnNames[2], LogicalType::DOUBLE())};
    auto numSourceRows = storage::StorageManager::Get(*context)
                             ->getTable(sourceEntry->getTableID())
                             ->getNumTotalRows(transaction);
    auto bindData = std::make_unique<VectorKnnJoinBindData>(std::move(columns), numSourceRows);
    bindData->sourceEntry = sourceEntry;
    bindData->sourcePropertyID = sourceEntry->getPropertyID(sourceProperty);
    bindData->sourceColumnID = sourceEntry->getColumnID(bindData->sourcePropertyID);
    bindData->targetEntry = targetEntry;
    bindData->indexEntry = indexEntry;
    bindData->indexColumnID = targetEntry->getColumnID(indexPropertyID);
    bindData->k = static_cast<uint64_t>(k);
    bindData->maxDistance = maxDistance;
    bindData->excludeSelf = excludeSelf;
    try {
        bindData->config = QueryHNSWConfig{searchParams};
    } catch (BinderException& e) {
        auto message = std::string(e.what());
        auto pos = message.find(QueryVectorIndexFunction::name);
        if (pos != std::string::npos) {
            message.replace(pos, std::string(QueryVectorIndexFunction::name).size(), name);
        }
        throw BinderException(message.substr(message.find(':') + 2));
    }
    bindData->srcNode = srcNode;
    bindData->dstNode = dstNode;
    bindData->sourceFilter = source.filterStatement;
    // One filter for one table: with the same graph on both sides it is planned once.
    if (!(sameTable && source.filterStatement != nullptr)) {
        bindData->targetFilter = target.filterStatement;
    }
    bindData->targetMasked = target.filterStatement != nullptr;
    context->setUseInternalCatalogEntry(false /* useInternalCatalogEntry */);
    return bindData;
}

static std::unique_ptr<TableFuncSharedState> initSharedState(
    const TableFuncInitSharedStateInput& input) {
    const auto bindData = input.bindData->constPtrCast<VectorKnnJoinBindData>();
    auto context = input.context->clientContext;
    auto transaction = transaction::Transaction::Get(*context);
    auto storageManager = storage::StorageManager::Get(*context);
    auto sourceTable = storageManager->getTable(bindData->sourceEntry->getTableID())
                           ->ptrCast<storage::NodeTable>();
    auto targetTable = storageManager->getTable(bindData->targetEntry->getTableID())
                           ->ptrCast<storage::NodeTable>();
    return std::make_unique<VectorKnnJoinSharedState>(sourceTable, targetTable,
        sourceTable->getNumTotalRows(transaction), targetTable->getNumTotalRows(transaction));
}

static std::unique_ptr<TableFuncLocalState> initLocalState(
    const TableFuncInitLocalStateInput& input) {
    const auto bindData = input.bindData.constPtrCast<VectorKnnJoinBindData>();
    auto& sharedState = *input.sharedState.ptrCast<VectorKnnJoinSharedState>();
    auto context = input.clientContext;
    auto transaction = transaction::Transaction::Get(*context);
    auto catalog = Catalog::Get(*context);
    const auto targetTableID = bindData->targetEntry->getTableID();
    const auto& indexName = bindData->indexEntry->getIndexName();
    auto upperRelTableEntry =
        catalog
            ->getTableCatalogEntry(transaction,
                HNSWIndexUtils::getUpperGraphTableName(targetTableID, indexName), true)
            ->ptrCast<RelGroupCatalogEntry>();
    auto lowerRelTableEntry =
        catalog
            ->getTableCatalogEntry(transaction,
                HNSWIndexUtils::getLowerGraphTableName(targetTableID, indexName), true)
            ->ptrCast<RelGroupCatalogEntry>();
    const auto& indexConfig = bindData->indexEntry->getAuxInfo().cast<HNSWIndexAuxInfo>().config;
    auto indexOpt = sharedState.targetTable->getIndex(indexName);
    DASSERT(indexOpt.has_value());
    auto& index = indexOpt.value()->cast<OnDiskHNSWIndex>();
    auto quantizedEmbeddings =
        index.getOrCreateQuantizedEmbeddings(context, sharedState.numTargetRows);
    // One more neighbour when the source itself will be among them.
    const auto k = bindData->k + (bindData->excludeSelf ? 1 : 0);
    HNSWSearchState searchState{context, bindData->targetEntry, upperRelTableEntry,
        lowerRelTableEntry, *sharedState.targetTable, bindData->indexColumnID,
        sharedState.numTargetRows, k, bindData->config, indexConfig, true,
        std::move(quantizedEmbeddings)};
    auto& semiMasks = sharedState.semiMasks;
    if (bindData->targetMasked && semiMasks.containsTableID(targetTableID)) {
        searchState.semiMask = semiMasks.getOffsetMask(targetTableID);
    }
    const auto& sourceType =
        bindData->sourceEntry->getProperty(bindData->sourcePropertyID).getType();
    auto sourceEmbeddings = std::make_unique<OnDiskEmbeddings>(transaction,
        storage::MemoryManager::Get(*context),
        ArrayTypeInfo{ArrayType::getChildType(sourceType).copy(),
            ArrayType::getNumElements(sourceType)},
        *sharedState.sourceTable, bindData->sourceColumnID);
    auto localState =
        std::make_unique<VectorKnnJoinLocalState>(std::move(searchState), std::move(sourceEmbeddings));
    const auto sourceTableID = bindData->sourceEntry->getTableID();
    if (bindData->sourceFilter != nullptr && semiMasks.containsTableID(sourceTableID)) {
        localState->sourceMask = semiMasks.getOffsetMask(sourceTableID);
    }
    return localState;
}

// Searches the neighbours of the sources of one chunk into the local buffer.
static void searchChunk(const VectorKnnJoinBindData& bindData, VectorKnnJoinLocalState& localState,
    OnDiskHNSWIndex& index, transaction::Transaction* transaction, offset_t begin, offset_t end) {
    const auto dimension = localState.sourceEmbeddings->getDimension();
    for (auto src = begin; src < end; ++src) {
        if (localState.sourceMask != nullptr && !localState.sourceMask->isMasked(src)) {
            continue;
        }
        std::vector<NodeWithDistance> result;
        TypeUtils::visit(
            index.getElementType(),
            [&]<VectorElementType T>(T) {
                std::vector<T> vector(dimension);
                {
                    auto handle =
                        localState.sourceEmbeddings->getEmbedding(src, *localState.sourceScanState);
                    if (handle.isNull()) {
                        return;
                    }
                    std::memcpy(vector.data(), handle.getPtr(), dimension * sizeof(T));
                }
                auto exact = InMemQueryVector<T>(vector);
                auto exactHandle = EmbeddingHandle{0, &exact};
                if (index.getQuantization() == QuantizationType::NONE) {
                    result = index.search(transaction, exactHandle, exactHandle,
                        localState.searchState);
                    return;
                }
                if constexpr (ScalarQuantizationInputType<T>) {
                    auto quantized = InMemQuantizedQueryVector<T>(vector, index.getQuantization(),
                        index.getMetric());
                    auto quantizedHandle = EmbeddingHandle{0, &quantized};
                    result = index.search(transaction, quantizedHandle, exactHandle,
                        localState.searchState);
                } else {
                    UNREACHABLE_CODE;
                }
            },
            [&](auto) { UNREACHABLE_CODE; });
        uint64_t numKept = 0;
        for (auto& [dst, distance] : result) {
            if (numKept >= bindData.k) {
                break;
            }
            if (bindData.excludeSelf && dst == src) {
                continue;
            }
            if (distance > bindData.maxDistance) {
                break; // The results are sorted by distance.
            }
            localState.buffer.push_back(KnnPair{src, dst, distance});
            numKept++;
        }
    }
}

static offset_t tableFunc(const TableFuncInput& input, TableFuncOutput& output) {
    auto& localState = *input.localState->ptrCast<VectorKnnJoinLocalState>();
    auto& sharedState = *input.sharedState->ptrCast<VectorKnnJoinSharedState>();
    const auto& bindData = *input.bindData->constPtrCast<VectorKnnJoinBindData>();
    auto transaction = transaction::Transaction::Get(*input.context->clientContext);
    while (localState.numOutput >= localState.buffer.size()) {
        localState.buffer.clear();
        localState.numOutput = 0;
        const auto begin = sharedState.nextSource.fetch_add(SOURCE_CHUNK);
        if (begin >= sharedState.numSourceRows) {
            return 0;
        }
        const auto end = std::min(begin + SOURCE_CHUNK, sharedState.numSourceRows);
        auto indexOpt = sharedState.targetTable->getIndex(bindData.indexEntry->getIndexName());
        DASSERT(indexOpt.has_value());
        searchChunk(bindData, localState, indexOpt.value()->cast<OnDiskHNSWIndex>(), transaction,
            begin, end);
    }
    const auto numToOutput =
        std::min<offset_t>(localState.buffer.size() - localState.numOutput, DEFAULT_VECTOR_CAPACITY);
    const auto sourceTableID = bindData.sourceEntry->getTableID();
    const auto targetTableID = bindData.targetEntry->getTableID();
    for (auto i = 0u; i < numToOutput; i++) {
        const auto& pair = localState.buffer[localState.numOutput + i];
        output.dataChunk.getValueVectorMutable(0).setValue<internalID_t>(i,
            internalID_t{pair.src, sourceTableID});
        output.dataChunk.getValueVectorMutable(1).setValue<internalID_t>(i,
            internalID_t{pair.dst, targetTableID});
        output.dataChunk.getValueVectorMutable(2).setValue<double>(i, pair.distance);
    }
    localState.numOutput += numToOutput;
    output.dataChunk.state->getSelVectorUnsafe().setToUnfiltered(numToOutput);
    return numToOutput;
}

// The plan of a projected graph's query, ending in a semi mask on the node it returns, as the
// child of the call (as QUERY_VECTOR_INDEX does for its filter).
static void addFilterPlan(Planner* planner, LogicalTableFunctionCall& op,
    const BoundStatement& filterStatement) {
    auto& node = filterStatement.getSingleColumnExpr()->constCast<NodeExpression>();
    auto filterPlan = planner->planStatement(filterStatement);
    auto root = filterPlan.getLastOperator();
    DASSERT(root->getOperatorType() == LogicalOperatorType::PROJECTION);
    auto projection = root->ptrCast<LogicalProjection>();
    auto expr = projection->getExpressionsToProject()[0];
    projection->setExpressionsToProject({expr->constCast<NodeExpression>().getInternalID()});
    filterPlan.setLastOperator(projection->getChild(0));
    planner->appendNodeSemiMask(SemiMaskTargetType::SCAN_NODE, node, filterPlan);
    filterPlan.getLastOperator()->cast<LogicalSemiMasker>().addTarget(&op);
    projection->setChild(0, filterPlan.getLastOperator());
    projection->computeFactorizedSchema();
    filterPlan.setLastOperator(root);
    planner->appendDummySink(filterPlan);
    op.addChild(filterPlan.getLastOperator());
}

static void getLogicalPlan(Planner* planner, const BoundReadingClause& readingClause,
    const expression_vector& predicates, LogicalPlan& plan) {
    auto& call = readingClause.constCast<BoundTableFunctionCall>();
    auto bindData = call.getBindData()->constPtrCast<VectorKnnJoinBindData>();
    auto op = std::make_shared<LogicalTableFunctionCall>(call.getTableFunc(), bindData->copy());
    for (auto& filter : {bindData->sourceFilter, bindData->targetFilter}) {
        if (filter != nullptr) {
            addFilterPlan(planner, *op, *filter);
        }
    }
    op->computeFactorizedSchema();
    // The predicates of the call (a WHERE on CALL, or the WHERE of the MATCH the call replaces
    // under semantic_join_knn) read properties of src and dst: they are applied once the
    // properties are joined in below.
    planner->planReadOp(op, expression_vector{}, plan);
    // The properties of both ends, joined on their internal ids.
    for (auto& node : {bindData->srcNode, bindData->dstNode}) {
        planner->getCardinliatyEstimatorUnsafe().init(*node);
        auto scanPlan = planner->getNodePropertyScanPlan(*node);
        if (scanPlan.isEmpty()) {
            continue;
        }
        expression_vector joinConditions{node->getInternalID()};
        planner->appendHashJoin(joinConditions, JoinType::INNER, scanPlan, plan, plan);
        plan.getLastOperator()->cast<LogicalHashJoin>().getSIPInfoUnsafe().direction =
            SIPDirection::FORCE_BUILD_TO_PROBE;
    }
    if (!predicates.empty()) {
        planner->appendFilters(predicates, plan);
    }
}

static std::unique_ptr<PhysicalOperator> getPhysicalPlan(PlanMapper* planMapper,
    const LogicalOperator* logicalOp) {
    auto op = TableFunction::getPhysicalPlan(planMapper, logicalOp);
    auto sharedState = op->constCast<TableFunctionCall>().getSharedState();
    auto bindData = logicalOp->constPtrCast<LogicalTableFunctionCall>()
                        ->getBindData()
                        ->constPtrCast<VectorKnnJoinBindData>();
    if (logicalOp->getNumChildren() == 0) {
        return op;
    }
    // A mask per filtered table, filled by the children before the call runs.
    std::vector<NodeTableCatalogEntry*> filtered;
    if (bindData->sourceFilter != nullptr) {
        filtered.push_back(bindData->sourceEntry);
    }
    if (bindData->targetFilter != nullptr) {
        filtered.push_back(bindData->targetEntry);
    }
    auto transaction = transaction::Transaction::Get(*planMapper->clientContext);
    for (auto entry : filtered) {
        auto numRows = storage::StorageManager::Get(*planMapper->clientContext)
                           ->getTable(entry->getTableID())
                           ->getNumTotalRows(transaction);
        sharedState->semiMasks.addMask(entry->getTableID(), SemiMaskUtil::createMask(numRows));
    }
    planMapper->addOperatorMapping(logicalOp, op.get());
    for (auto i = 0u; i < logicalOp->getNumChildren(); ++i) {
        op->addChild(planMapper->mapOperator(logicalOp->getChild(i).get()));
    }
    planMapper->eraseOperatorMapping(logicalOp);
    return op;
}

function_set VectorKnnJoinFunction::getFunctionSet() {
    function_set functionSet;
    std::vector inputTypes{LogicalTypeID::STRING, LogicalTypeID::STRING, LogicalTypeID::STRING,
        LogicalTypeID::STRING, LogicalTypeID::INT64};
    auto tableFunction = std::make_unique<TableFunction>(name, inputTypes);
    tableFunction->tableFunc = tableFunc;
    tableFunction->bindFunc = bindFunc;
    tableFunction->initSharedStateFunc = initSharedState;
    tableFunction->initLocalStateFunc = initLocalState;
    // The sources are split into chunks that threads take in turn, but the search does not get
    // faster with threads: the HNSW neighbour scan checks every neighbour with
    // NodeTable::isVisible, which takes the node table's locks (1 thread 5.8 s, 2 threads 6.3 s,
    // 8 threads 14.2 s for 20,000 searches, 2026-11-15). Until that check stops locking, one thread.
    tableFunction->canParallelFunc = [] { return false; };
    tableFunction->getLogicalPlanFunc = getLogicalPlan;
    tableFunction->getPhysicalPlanFunc = getPhysicalPlan;
    functionSet.push_back(std::move(tableFunction));
    return functionSet;
}

} // namespace vector_extension
} // namespace lbug
