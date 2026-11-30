#include "processor/operator/lazy_node_predicate.h"

#include <algorithm>
#include <random>
#include <unordered_set>

#include "binder/binder.h"
#include "binder/expression/expression_util.h"
#include "binder/expression/node_expression.h"
#include "binder/expression/property_expression.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression_visitor.h"
#include "catalog/catalog.h"
#include "catalog/catalog_entry/table_catalog_entry.h"
#include "common/constants.h"
#include "common/types/internal_id_util.h"
#include "expression_evaluator/expression_evaluator.h"
#include "graph/graph.h"
#include "processor/expression_mapper.h"
#include "processor/operator/step_evaluator.h"
#include "processor/result/result_set_descriptor.h"
#include "storage/buffer_manager/memory_manager.h"
#include "storage/storage_manager.h"
#include "storage/table/node_table.h"
#include "transaction/transaction.h"

using namespace lbug::binder;
using namespace lbug::common;
using namespace lbug::storage;

namespace lbug {
namespace processor {

LazyNodePredicate::LazyNodePredicate(main::ClientContext* context, const Expression& node,
    expression_vector predicates, const expression_vector& properties,
    std::vector<ScanNodeTableInfo> tableInfos)
    : context{context}, predicates{std::move(predicates)}, tableInfos{std::move(tableInfos)} {
    // One unflat group holding the node IDs to judge and the properties the predicates read.
    auto nodeID = node.constCast<NodeExpression>().getInternalID();
    schema.createGroup();
    schema.insertToGroupAndScope(nodeID, 0);
    for (auto& property : properties) {
        schema.insertToGroupAndScope(property, 0);
    }
    auto descriptor = ResultSetDescriptor(&schema);
    resultSet = std::make_unique<ResultSet>(&descriptor, MemoryManager::Get(*context));
    nodeIDVector = resultSet->getValueVector(DataPos(schema.getExpressionPos(*nodeID))).get();
    nodeIDVector->state->setToUnflat();
    for (auto& property : properties) {
        outVectors.push_back(
            resultSet->getValueVector(DataPos(schema.getExpressionPos(*property))).get());
    }
    auto mapper = ExpressionMapper(&schema);
    for (auto& predicate : this->predicates) {
        auto evaluator = mapper.getEvaluator(predicate);
        evaluator->init(*resultSet, context);
        evaluators.push_back(std::move(evaluator));
    }
    for (auto i = 0u; i < this->tableInfos.size(); ++i) {
        tableIdxMap.insert({this->tableInfos[i].table->getTableID(), i});
    }
    scanStates.resize(this->tableInfos.size());
}

LazyNodePredicate::~LazyNodePredicate() = default;

// For each table of the node, how a scan of it reads the given properties (none of them the
// internal ID), as PlanMapper::mapScanNodeTable would set it up.
static std::vector<ScanNodeTableInfo> createScanNodeTableInfos(main::ClientContext* context,
    const Expression& node, const expression_vector& properties) {
    auto transaction = transaction::Transaction::Get(*context);
    auto catalog = catalog::Catalog::Get(*context);
    auto storageManager = storage::StorageManager::Get(*context);
    auto binder = binder::Binder(context);
    auto expressionBinder = ExpressionBinder(&binder, context);
    std::vector<ScanNodeTableInfo> tableInfos;
    for (auto tableID : node.constCast<NodeExpression>().getTableIDs()) {
        auto entry = catalog->getTableCatalogEntry(transaction, tableID);
        auto table = storageManager->getTable(tableID)->ptrCast<storage::NodeTable>();
        auto tableInfo = ScanNodeTableInfo(table, {} /* columnPredicates */);
        for (auto& expr : properties) {
            auto& property = expr->constCast<PropertyExpression>();
            if (!property.hasProperty(tableID)) {
                tableInfo.addColumnInfo(INVALID_COLUMN_ID, ColumnCaster(LogicalType::ANY()));
                continue;
            }
            auto propertyName = property.getPropertyName();
            if (!entry->containsProperty(propertyName) && entry->containsProperty("data")) {
                auto columnCaster = ColumnCaster(LogicalType::JSON());
                columnCaster.setJSONExtract(propertyName);
                tableInfo.addColumnInfo(entry->getColumnID("data"), std::move(columnCaster));
                continue;
            }
            auto& columnType = entry->getProperty(propertyName).getType();
            auto columnCaster = ColumnCaster(columnType.copy());
            if (property.getDataType() != columnType) {
                auto columnExpr = std::make_shared<PropertyExpression>(property);
                columnExpr->dataType = columnType.copy();
                columnCaster.setCastExpr(
                    expressionBinder.forceCast(columnExpr, property.getDataType()));
            }
            tableInfo.addColumnInfo(entry->getColumnID(propertyName), std::move(columnCaster));
        }
        tableInfos.push_back(std::move(tableInfo));
    }
    return tableInfos;
}

std::shared_ptr<LazyNodePredicate> LazyNodePredicate::create(main::ClientContext* context,
    const Expression& node, const expression_vector& predicates) {
    auto collector = PropertyExprCollector();
    for (auto& predicate : predicates) {
        collector.visit(predicate);
    }
    expression_vector properties;
    for (auto& expr : ExpressionUtil::removeDuplication(collector.getPropertyExprs())) {
        if (!expr->constCast<PropertyExpression>().isInternalID()) {
            properties.push_back(expr);
        }
    }
    return std::make_shared<LazyNodePredicate>(context, node, predicates, properties,
        createScanNodeTableInfos(context, node, properties));
}

NodePropertyReader::NodePropertyReader(main::ClientContext* context, const Expression& node,
    const expression_vector& properties)
    : context{context}, tableInfos{createScanNodeTableInfos(context, node, properties)} {
    auto nodeID = node.constCast<NodeExpression>().getInternalID();
    schema.createGroup();
    schema.insertToGroupAndScope(nodeID, 0);
    for (auto& property : properties) {
        schema.insertToGroupAndScope(property, 0);
    }
    auto descriptor = ResultSetDescriptor(&schema);
    resultSet = std::make_unique<ResultSet>(&descriptor, MemoryManager::Get(*context));
    nodeIDVector = resultSet->getValueVector(DataPos(schema.getExpressionPos(*nodeID))).get();
    nodeIDVector->state->setToUnflat();
    for (auto& property : properties) {
        outVectors.push_back(
            resultSet->getValueVector(DataPos(schema.getExpressionPos(*property))).get());
    }
    for (auto i = 0u; i < tableInfos.size(); ++i) {
        tableIdxMap.insert({tableInfos[i].table->getTableID(), i});
    }
    scanStates.resize(tableInfos.size());
}

NodePropertyReader::~NodePropertyReader() = default;

void NodePropertyReader::read(const std::vector<nodeID_t>& nodeIDs,
    const std::vector<ValueVector*>& targets) {
    auto transaction = transaction::Transaction::Get(*context);
    table_id_map_t<std::vector<idx_t>> positionsByTable;
    for (auto i = 0u; i < nodeIDs.size(); ++i) {
        positionsByTable[nodeIDs[i].tableID].push_back(i);
    }
    auto& selVector = nodeIDVector->state->getSelVectorUnsafe();
    for (auto& [tableID, positions] : positionsByTable) {
        auto it = tableIdxMap.find(tableID);
        if (it == tableIdxMap.end()) {
            for (auto target : targets) {
                for (auto pos : positions) {
                    target->setNull(pos, true);
                }
            }
            continue;
        }
        auto tableIdx = it->second;
        auto& tableInfo = tableInfos[tableIdx];
        auto table = tableInfo.table->ptrCast<NodeTable>();
        if (scanStates[tableIdx] == nullptr) {
            scanStates[tableIdx] = createNodeTableScanState(table, nodeIDVector, outVectors,
                MemoryManager::Get(*context));
            tableInfo.initScanState(*scanStates[tableIdx], outVectors, context);
        }
        for (size_t start = 0; start < positions.size(); start += DEFAULT_VECTOR_CAPACITY) {
            auto numNodes = std::min<size_t>(DEFAULT_VECTOR_CAPACITY, positions.size() - start);
            for (auto vector : outVectors) {
                vector->resetAuxiliaryBuffer();
            }
            for (auto i = 0u; i < numNodes; ++i) {
                nodeIDVector->setValue<nodeID_t>(i, nodeIDs[positions[start + i]]);
            }
            selVector.setToUnfiltered(numNodes);
            table->lookupMultiple(transaction, *scanStates[tableIdx]);
            tableInfo.castColumns();
            for (auto k = 0u; k < targets.size(); ++k) {
                for (auto i = 0u; i < numNodes; ++i) {
                    auto pos = positions[start + i];
                    if (outVectors[k]->isNull(i)) {
                        targets[k]->setNull(pos, true);
                        continue;
                    }
                    targets[k]->copyFromVectorData(pos, outVectors[k], i);
                    targets[k]->setNull(pos, false);
                }
            }
        }
    }
}

void NodePropertyReader::resetForReuse() {
    for (auto& scanState : scanStates) {
        scanState.reset();
    }
}

NodeSampler::NodeSampler(main::ClientContext* context, const Expression& node,
    const expression_vector& conditions, uint64_t seed)
    : context{context}, random{seed} {
    auto transaction = transaction::Transaction::Get(*context);
    auto storageManager = StorageManager::Get(*context);
    for (auto tableID : node.constCast<NodeExpression>().getTableIDs()) {
        if (!storageManager->containsTable(tableID)) {
            valid = false;
            return;
        }
        auto table = storageManager->getTable(tableID)->ptrCast<NodeTable>();
        tables.emplace_back(table, numRows);
        numRows += table->getNumTotalRows(transaction);
    }
    // Up to this many rows, the order is a shuffle of all of them, so that a sample can grow to
    // the whole table; larger tables are drawn from at random.
    static constexpr offset_t MAX_SHUFFLED_ROWS = 65536;
    if (numRows <= MAX_SHUFFLED_ROWS) {
        permutation.resize(numRows);
        for (offset_t i = 0; i < numRows; ++i) {
            permutation[i] = i;
        }
        // Not std::shuffle or std::uniform_int_distribution, whose results differ between
        // standard libraries.
        for (offset_t i = numRows; i > 1; --i) {
            std::swap(permutation[i - 1], permutation[random() % i]);
        }
    }
    if (!conditions.empty()) {
        this->conditions = LazyNodePredicate::create(context, node, conditions);
    }
}

NodeSampler::~NodeSampler() = default;

std::optional<offset_t> NodeSampler::draw() {
    if (!permutation.empty() || numRows == 0) {
        if (numDrawn >= permutation.size()) {
            return std::nullopt;
        }
        return permutation[numDrawn++];
    }
    // A bounded number of draws, so that a table of mostly deleted rows, or rows that mostly fail
    // the conditions, cannot loop for long.
    while (numDrawn < drawBudget && drawn.size() < numRows) {
        numDrawn++;
        auto position = random() % numRows;
        if (drawn.insert(position).second) {
            return position;
        }
    }
    return std::nullopt;
}

std::vector<nodeID_t> NodeSampler::next(uint64_t n) {
    std::vector<nodeID_t> result;
    if (!valid) {
        return result;
    }
    drawBudget = numDrawn + (conditions == nullptr ? 4 * n : 64 * n + 4096);
    auto transaction = transaction::Transaction::Get(*context);
    auto exhausted = false;
    while (result.size() < n) {
        if (!pending.empty()) {
            result.push_back(pending.front());
            pending.pop_front();
            continue;
        }
        if (exhausted) {
            break;
        }
        // Without conditions, draw just what is missing; with them, a vector of candidates at a
        // time, judged together.
        const auto numCandidates =
            conditions == nullptr ? n - result.size() : uint64_t{DEFAULT_VECTOR_CAPACITY};
        std::vector<nodeID_t> candidates;
        while (candidates.size() < numCandidates) {
            auto position = draw();
            if (!position.has_value()) {
                exhausted = true;
                break;
            }
            auto it = std::upper_bound(tables.begin(), tables.end(), position.value(),
                [](offset_t pos, const auto& entry) { return pos < entry.second; });
            auto [table, firstPosition] = *(it - 1);
            auto offset = position.value() - firstPosition;
            if (table->isVisible(transaction, offset)) {
                candidates.push_back(nodeID_t{offset, table->getTableID()});
            }
        }
        if (conditions != nullptr) {
            conditions->resolve(candidates);
        }
        for (auto& nodeID : candidates) {
            if (conditions == nullptr || conditions->passes(nodeID)) {
                pending.push_back(nodeID);
            }
        }
    }
    return result;
}

uint64_t judgeNodePredicate(main::ClientContext* context, const Expression& node,
    std::shared_ptr<Expression> predicate, const std::vector<nodeID_t>& nodeIDs) {
    if (nodeIDs.empty()) {
        return 0;
    }
    auto lazyPredicate = LazyNodePredicate::create(context, node, {std::move(predicate)});
    lazyPredicate->resolve(nodeIDs);
    uint64_t numPassed = 0;
    for (auto& nodeID : nodeIDs) {
        numPassed += lazyPredicate->passes(nodeID);
    }
    return numPassed;
}

void LazyNodePredicate::resolve(const std::vector<nodeID_t>& nodeIDs,
    const NodeOffsetMaskMap* prefilter) {
    std::unique_lock lck{mtx};
    table_id_map_t<std::vector<offset_t>> offsetsToJudge;
    for (auto& nodeID : nodeIDs) {
        auto& tableStatus = status[nodeID.tableID];
        if (nodeID.offset >= tableStatus.size()) {
            tableStatus.resize(std::max<size_t>(nodeID.offset + 1, tableStatus.size() * 2),
                UNKNOWN);
        }
        auto& nodeStatus = tableStatus[nodeID.offset];
        if (nodeStatus != UNKNOWN) {
            continue;
        }
        if (!tableIdxMap.contains(nodeID.tableID)) {
            nodeStatus = FAIL;
            continue;
        }
        if (prefilter != nullptr && prefilter->containsTableID(nodeID.tableID) &&
            !prefilter->getOffsetMask(nodeID.tableID)->isMasked(nodeID.offset)) {
            nodeStatus = FAIL;
            continue;
        }
        // Marked so that a node listed twice is judged once.
        nodeStatus = PENDING;
        offsetsToJudge[nodeID.tableID].push_back(nodeID.offset);
    }
    for (auto& [tableID, offsets] : offsetsToJudge) {
        resolveTable(tableID, offsets);
    }
}

void LazyNodePredicate::resolveTable(table_id_t tableID, const std::vector<offset_t>& offsets) {
    auto transaction = transaction::Transaction::Get(*context);
    auto tableIdx = tableIdxMap.at(tableID);
    auto& tableInfo = tableInfos[tableIdx];
    auto table = tableInfo.table->ptrCast<NodeTable>();
    if (scanStates[tableIdx] == nullptr) {
        scanStates[tableIdx] = createNodeTableScanState(table, nodeIDVector, outVectors,
            MemoryManager::Get(*context));
        tableInfo.initScanState(*scanStates[tableIdx], outVectors, context);
    }
    auto& scanState = *scanStates[tableIdx];
    auto& tableStatus = status.at(tableID);
    auto& selVector = nodeIDVector->state->getSelVectorUnsafe();
    for (size_t start = 0; start < offsets.size(); start += DEFAULT_VECTOR_CAPACITY) {
        auto numNodes = std::min<size_t>(DEFAULT_VECTOR_CAPACITY, offsets.size() - start);
        for (auto vector : outVectors) {
            vector->resetAuxiliaryBuffer();
        }
        for (auto i = 0u; i < numNodes; ++i) {
            nodeIDVector->setValue<nodeID_t>(i, nodeID_t{offsets[start + i], tableID});
            tableStatus[offsets[start + i]] = FAIL;
        }
        selVector.setToUnfiltered(numNodes);
        table->lookupMultiple(transaction, scanState);
        tableInfo.castColumns();
        auto hasSelected = true;
        for (auto& evaluator : evaluators) {
            if (!evaluator->select(selVector, true /* shouldSetSelVectorToFiltered */)) {
                hasSelected = false;
                break;
            }
        }
        if (!hasSelected) {
            continue;
        }
        for (auto i = 0u; i < selVector.getSelSize(); ++i) {
            tableStatus[offsets[start + selVector[i]]] = PASS;
        }
    }
}

bool LazyNodePredicate::passes(nodeID_t nodeID) const {
    auto it = status.find(nodeID.tableID);
    if (it == status.end() || nodeID.offset >= it->second.size()) {
        return false;
    }
    return it->second[nodeID.offset] == PASS;
}

void LazyNodePredicate::resetForReuse() {
    std::unique_lock lck{mtx};
    status.clear();
    for (auto& scanState : scanStates) {
        scanState.reset();
    }
}

LazyRelPredicate::LazyRelPredicate(main::ClientContext* context, expression_vector predicates,
    const expression_vector& properties, std::shared_ptr<Expression> srcNode,
    std::shared_ptr<Expression> dstNode)
    : context{context}, predicates{std::move(predicates)} {
    // The scans always read the relationship ID first; an internal ID property of the predicate
    // is read from there.
    scanProperties.push_back(InternalKeyword::ID);
    schema.createGroup();
    for (auto& property : properties) {
        schema.insertToGroupAndScope(property, 0);
    }
    auto descriptor = ResultSetDescriptor(&schema);
    resultSet = std::make_unique<ResultSet>(&descriptor, MemoryManager::Get(*context));
    resultSet->getDataChunk(0)->state->setToUnflat();
    auto endpointOf = [&](const PropertyExpression& property) -> Endpoint* {
        auto varName = property.getVariableName();
        if (srcNode != nullptr && varName == srcNode->getUniqueName()) {
            return &src;
        }
        if (dstNode != nullptr && varName == dstNode->getUniqueName()) {
            return &dst;
        }
        return nullptr;
    };
    for (auto& property : properties) {
        auto vector = resultSet->getValueVector(DataPos(schema.getExpressionPos(*property))).get();
        auto& propertyExpr = property->constCast<PropertyExpression>();
        if (auto endpoint = endpointOf(propertyExpr)) {
            if (propertyExpr.isInternalID()) {
                endpoint->idVector = vector;
            } else {
                endpoint->properties.push_back(property);
                endpoint->propertyVectors.push_back(vector);
            }
            continue;
        }
        bufferVectors.push_back(vector);
        if (propertyExpr.isInternalID()) {
            propertyIdx.push_back(0);
            continue;
        }
        propertyIdx.push_back(scanProperties.size());
        scanProperties.push_back(propertyExpr.getPropertyName());
    }
    if (!src.properties.empty()) {
        src.reader = std::make_unique<NodePropertyReader>(context, *srcNode, src.properties);
    }
    if (!dst.properties.empty()) {
        dst.reader = std::make_unique<NodePropertyReader>(context, *dstNode, dst.properties);
    }
    auto mapper = ExpressionMapper(&schema);
    for (auto& predicate : this->predicates) {
        auto evaluator = mapper.getEvaluator(predicate);
        evaluator->init(*resultSet, context);
        evaluators.push_back(std::move(evaluator));
    }
    bufferedRelIDs.reserve(DEFAULT_VECTOR_CAPACITY);
}

LazyRelPredicate::~LazyRelPredicate() = default;

void LazyRelPredicate::resolve(graph::Graph& graph, const std::vector<nodeID_t>& boundNodeIDs,
    ExtendDirection direction, std::vector<std::pair<relID_t, nodeID_t>>* scannedEdges) {
    std::unique_lock lck{mtx};
    struct NbrScan {
        bool fwd;
        std::unique_ptr<graph::NbrScanState> state;
    };
    table_id_map_t<std::vector<NbrScan>> nbrScans;
    for (auto tableID : graph.getNodeTableIDs()) {
        for (auto& relInfo : graph.getRelInfos(tableID)) {
            if (direction != ExtendDirection::BWD) {
                nbrScans[relInfo.srcTableID].push_back({true,
                    graph.prepareRelScan(*relInfo.relGroupEntry, relInfo.relTableID,
                        relInfo.dstTableID, scanProperties)});
            }
            if (direction != ExtendDirection::FWD) {
                nbrScans[relInfo.dstTableID].push_back({false,
                    graph.prepareRelScan(*relInfo.relGroupEntry, relInfo.relTableID,
                        relInfo.srcTableID, scanProperties)});
            }
        }
    }
    // The node whose edges are being scanned, and whether it is their stored source.
    nodeID_t boundNodeID;
    bool fwd = true;
    auto visitEdge = [&](auto nbrNodeIDs, auto propertyVectors, auto i) {
        auto relID = propertyVectors[0]->template getValue<relID_t>(i);
        if (scannedEdges != nullptr) {
            scannedEdges->emplace_back(relID, nbrNodeIDs[i]);
        }
        auto& tableStatus = status[relID.tableID];
        if (relID.offset >= tableStatus.size()) {
            tableStatus.resize(std::max<size_t>(relID.offset + 1, tableStatus.size() * 2),
                UNKNOWN);
        }
        if (tableStatus[relID.offset] != UNKNOWN) {
            return;
        }
        // Marked so that an edge scanned twice (e.g. from both ends) is judged once.
        tableStatus[relID.offset] = PENDING;
        auto pos = bufferedRelIDs.size();
        for (auto k = 0u; k < bufferVectors.size(); ++k) {
            auto srcVector = propertyVectors[propertyIdx[k]].get();
            bufferVectors[k]->copyFromVectorData(pos, srcVector, i);
            bufferVectors[k]->setNull(pos, srcVector->isNull(i));
        }
        auto addEndpoint = [&](Endpoint& endpoint, nodeID_t nodeID) {
            if (endpoint.idVector != nullptr) {
                endpoint.idVector->setValue<nodeID_t>(pos, nodeID);
                endpoint.idVector->setNull(pos, false);
            }
            if (endpoint.reader != nullptr) {
                endpoint.bufferedIDs.push_back(nodeID);
            }
        };
        addEndpoint(src, fwd ? boundNodeID : nbrNodeIDs[i]);
        addEndpoint(dst, fwd ? nbrNodeIDs[i] : boundNodeID);
        bufferedRelIDs.push_back(relID);
        if (bufferedRelIDs.size() == DEFAULT_VECTOR_CAPACITY) {
            judgeBuffered();
        }
    };
    for (auto& nodeID : boundNodeIDs) {
        auto it = nbrScans.find(nodeID.tableID);
        if (it == nbrScans.end()) {
            continue;
        }
        boundNodeID = nodeID;
        for (auto& scan : it->second) {
            fwd = scan.fwd;
            if (scan.fwd) {
                for (auto chunk : graph.scanFwd(nodeID, *scan.state)) {
                    chunk.forEach(visitEdge);
                }
            } else {
                for (auto chunk : graph.scanBwd(nodeID, *scan.state)) {
                    chunk.forEach(visitEdge);
                }
            }
        }
    }
    if (!bufferedRelIDs.empty()) {
        judgeBuffered();
    }
}

void LazyRelPredicate::judgeBuffered() {
    for (auto endpoint : {&src, &dst}) {
        if (endpoint->reader != nullptr) {
            endpoint->reader->read(endpoint->bufferedIDs, endpoint->propertyVectors);
            endpoint->bufferedIDs.clear();
        }
    }
    auto& selVector = resultSet->getDataChunk(0)->state->getSelVectorUnsafe();
    selVector.setToUnfiltered(bufferedRelIDs.size());
    for (auto relID : bufferedRelIDs) {
        status.at(relID.tableID)[relID.offset] = FAIL;
    }
    auto hasSelected = true;
    for (auto& evaluator : evaluators) {
        if (!evaluator->select(selVector, true /* shouldSetSelVectorToFiltered */)) {
            hasSelected = false;
            break;
        }
    }
    if (hasSelected) {
        for (auto i = 0u; i < selVector.getSelSize(); ++i) {
            auto relID = bufferedRelIDs[selVector[i]];
            status.at(relID.tableID)[relID.offset] = PASS;
        }
    }
    bufferedRelIDs.clear();
    for (auto vector : bufferVectors) {
        vector->resetAuxiliaryBuffer();
    }
    for (auto endpoint : {&src, &dst}) {
        for (auto vector : endpoint->propertyVectors) {
            vector->resetAuxiliaryBuffer();
        }
    }
}

bool LazyRelPredicate::passes(relID_t relID) const {
    auto it = status.find(relID.tableID);
    if (it == status.end() || relID.offset >= it->second.size()) {
        return false;
    }
    return it->second[relID.offset] == PASS;
}

void LazyRelPredicate::resetForReuse() {
    std::unique_lock lck{mtx};
    status.clear();
    bufferedRelIDs.clear();
    for (auto endpoint : {&src, &dst}) {
        endpoint->bufferedIDs.clear();
        if (endpoint->reader != nullptr) {
            endpoint->reader->resetForReuse();
        }
    }
}

} // namespace processor
} // namespace lbug

namespace lbug {
namespace processor {

namespace {

ExtendDirection reverse(ExtendDirection direction) {
    switch (direction) {
    case ExtendDirection::FWD:
        return ExtendDirection::BWD;
    case ExtendDirection::BWD:
        return ExtendDirection::FWD;
    default:
        return ExtendDirection::BOTH;
    }
}

} // namespace

size_t LazyRelPairPredicate::PairKeyHash::operator()(const PairKey& key) const {
    auto h = std::hash<uint64_t>()(key.first.offset);
    h = h * 31 + std::hash<uint64_t>()(key.first.tableID);
    h = h * 31 + std::hash<uint64_t>()(key.second.offset);
    return h * 31 + std::hash<uint64_t>()(key.second.tableID);
}

// The vectors and evaluators of one thread.
struct LazyRelPairPredicate::Buffers {
    struct Endpoint {
        ValueVector* idVector = nullptr;
        expression_vector properties;
        std::vector<ValueVector*> propertyVectors;
        std::unique_ptr<NodePropertyReader> reader;
    };
    // r or previous(r): vector k holds scan property propertyIdx[k] (0: the internal ID).
    struct Side {
        std::vector<ValueVector*> vectors;
        std::vector<uint64_t> propertyIdx;
        // The stored source and destination.
        Endpoint endpoints[2];
    };

    std::unique_ptr<ResultSet> resultSet;
    Side sides[2];
    std::vector<std::unique_ptr<evaluator::ExpressionEvaluator>> evaluators;

    // Judges pending[begin, end) and writes whether each passed.
    void judge(const std::vector<Pending>& pending, size_t begin, size_t end,
        std::vector<uint8_t>& passed) {
        const auto numPairs = end - begin;
        std::vector<nodeID_t> ids[2][2];
        for (auto pos = 0u; pos < numPairs; ++pos) {
            auto& pair = pending[begin + pos];
            const Edge* edges[] = {pair.rEdge, pair.previousEdge};
            for (auto s = 0u; s < 2; ++s) {
                auto& side = sides[s];
                auto& edge = *edges[s];
                for (auto k = 0u; k < side.vectors.size(); ++k) {
                    auto& value = *edge.values[side.propertyIdx[k]];
                    side.vectors[k]->setNull(pos, value.isNull());
                    if (!value.isNull()) {
                        side.vectors[k]->copyFromValue(pos, value);
                    }
                }
                const nodeID_t nodeIDs[] = {edge.src, edge.dst};
                for (auto e = 0u; e < 2; ++e) {
                    auto& endpoint = side.endpoints[e];
                    if (endpoint.idVector != nullptr) {
                        endpoint.idVector->setValue<nodeID_t>(pos, nodeIDs[e]);
                        endpoint.idVector->setNull(pos, false);
                    }
                    if (endpoint.reader != nullptr) {
                        ids[s][e].push_back(nodeIDs[e]);
                    }
                }
            }
        }
        for (auto s = 0u; s < 2; ++s) {
            for (auto e = 0u; e < 2; ++e) {
                auto& endpoint = sides[s].endpoints[e];
                if (endpoint.reader != nullptr) {
                    endpoint.reader->read(ids[s][e], endpoint.propertyVectors);
                }
            }
        }
        auto& selVector = resultSet->getDataChunk(0)->state->getSelVectorUnsafe();
        selVector.setToUnfiltered(numPairs);
        auto hasSelected = true;
        for (auto& evaluator : evaluators) {
            if (!evaluator->select(selVector, true /* shouldSetSelVectorToFiltered */)) {
                hasSelected = false;
                break;
            }
        }
        if (hasSelected) {
            for (auto i = 0u; i < selVector.getSelSize(); ++i) {
                passed[begin + selVector[i]] = 1;
            }
        }
        for (auto& side : sides) {
            for (auto vector : side.vectors) {
                vector->resetAuxiliaryBuffer();
            }
            for (auto& endpoint : side.endpoints) {
                for (auto vector : endpoint.propertyVectors) {
                    vector->resetAuxiliaryBuffer();
                }
            }
        }
    }
};

LazyRelPairPredicate::LazyRelPairPredicate(main::ClientContext* context,
    expression_vector predicates, const expression_vector& properties, const RelExpression& rel,
    const RelExpression& previousRel, bool flip)
    : context{context}, predicates{std::move(predicates)}, flip{flip} {
    scanProperties.push_back(InternalKeyword::ID);
    schema.createGroup();
    const RelExpression* rels[] = {&rel, &previousRel};
    for (auto s = 0u; s < 2; ++s) {
        endpointNodes[s][0] = rels[s]->getScanSrcNode();
        endpointNodes[s][1] = rels[s]->getScanDstNode();
    }
    for (auto& property : properties) {
        schema.insertToGroupAndScope(property, 0);
        auto& propertyExpr = property->constCast<PropertyExpression>();
        auto varName = propertyExpr.getVariableName();
        auto info = PropertyInfo{property, 0, 0, propertyExpr.isInternalID(), 0};
        [[maybe_unused]] auto found = false;
        for (auto s = 0u; s < 2; ++s) {
            if (varName == rels[s]->getUniqueName()) {
                info.side = s;
                found = true;
            }
            for (auto e = 0u; e < 2; ++e) {
                if (endpointNodes[s][e] != nullptr &&
                    varName == endpointNodes[s][e]->getUniqueName()) {
                    info.side = s;
                    info.endpoint = e + 1;
                    found = true;
                }
            }
        }
        DASSERT(found);
        if (info.endpoint == 0 && !info.isInternalID) {
            auto name = propertyExpr.getPropertyName();
            auto it = std::find(scanProperties.begin(), scanProperties.end(), name);
            info.scanIdx = it - scanProperties.begin();
            if (it == scanProperties.end()) {
                scanProperties.push_back(name);
            }
        }
        this->properties.push_back(std::move(info));
    }
}

LazyRelPairPredicate::~LazyRelPairPredicate() = default;

std::unique_ptr<LazyRelPairPredicate::Buffers> LazyRelPairPredicate::createBuffers() {
    auto buffers = std::make_unique<Buffers>();
    auto descriptor = ResultSetDescriptor(&schema);
    buffers->resultSet = std::make_unique<ResultSet>(&descriptor, MemoryManager::Get(*context));
    buffers->resultSet->getDataChunk(0)->state->setToUnflat();
    for (auto& info : properties) {
        auto vector = buffers->resultSet
                          ->getValueVector(DataPos(schema.getExpressionPos(*info.property)))
                          .get();
        auto& side = buffers->sides[info.side];
        if (info.endpoint != 0) {
            auto& endpoint = side.endpoints[info.endpoint - 1];
            if (info.isInternalID) {
                endpoint.idVector = vector;
            } else {
                endpoint.properties.push_back(info.property);
                endpoint.propertyVectors.push_back(vector);
            }
            continue;
        }
        side.vectors.push_back(vector);
        side.propertyIdx.push_back(info.scanIdx);
    }
    for (auto s = 0u; s < 2; ++s) {
        for (auto e = 0u; e < 2; ++e) {
            auto& endpoint = buffers->sides[s].endpoints[e];
            if (!endpoint.properties.empty()) {
                endpoint.reader = std::make_unique<NodePropertyReader>(context,
                    *endpointNodes[s][e], endpoint.properties);
            }
        }
    }
    auto mapper = ExpressionMapper(&schema);
    for (auto& predicate : predicates) {
        auto evaluator = mapper.getEvaluator(predicate);
        evaluator->init(*buffers->resultSet, context);
        buffers->evaluators.push_back(std::move(evaluator));
    }
    return buffers;
}

std::vector<LazyRelPairPredicate::Step> LazyRelPairPredicate::scanSteps(graph::Graph& graph,
    const std::vector<nodeID_t>& nodeIDs, ExtendDirection direction,
    const LazyRelPredicate* relPredicate) {
    std::vector<Step> result;
    auto scans = EdgeScans(graph, direction, {InternalKeyword::ID});
    for (auto& nodeID : nodeIDs) {
        scans.forEachEdge(nodeID, [&](auto nbrNodeIDs, auto propertyVectors, auto i, bool) {
            auto relID = propertyVectors[0]->template getValue<relID_t>(i);
            if (relPredicate == nullptr || relPredicate->passes(relID)) {
                result.emplace_back(nodeID, relID, nbrNodeIDs[i]);
            }
        });
    }
    return result;
}

void LazyRelPairPredicate::resolve(graph::Graph& graph,
    const std::vector<std::pair<nodeID_t, std::vector<relID_t>>>& nodes,
    ExtendDirection direction, const LazyRelPredicate* relPredicate, std::vector<Step>* steps) {
    std::unique_lock lck{mtx};
    auto outScans = EdgeScans(graph, direction, scanProperties);
    auto inScans = EdgeScans(graph, reverse(direction), scanProperties);
    auto toEdge = [&](nodeID_t nodeID, auto nbrNodeIDs, auto propertyVectors, auto i, bool fwd) {
        Edge edge;
        edge.relID = propertyVectors[0]->template getValue<relID_t>(i);
        edge.src = fwd ? nodeID : nbrNodeIDs[i];
        edge.dst = fwd ? nbrNodeIDs[i] : nodeID;
        for (auto k = 0u; k < scanProperties.size(); ++k) {
            edge.values.push_back(propertyVectors[k]->getAsValue(i));
        }
        return edge;
    };
    for (auto& [nodeID, reachedBy] : nodes) {
        // The edges that reached the node, with their properties, scanned from the node. They
        // stay in the pool until the pairs they are in are judged.
        std::vector<const Edge*> inEdges;
        if (!reachedBy.empty()) {
            internal_id_set_t wanted(reachedBy.begin(), reachedBy.end());
            inScans.forEachEdge(nodeID, [&](auto nbrNodeIDs, auto propertyVectors, auto i,
                                            bool fwd) {
                auto relID = propertyVectors[0]->template getValue<relID_t>(i);
                if (wanted.erase(relID) > 0) {
                    edgePool.push_back(toEdge(nodeID, nbrNodeIDs, propertyVectors, i, fwd));
                    inEdges.push_back(&edgePool.back());
                }
            });
        }
        internal_id_set_t seen;
        outScans.forEachEdge(nodeID, [&](auto nbrNodeIDs, auto propertyVectors, auto i,
                                         bool fwd) {
            auto relID = propertyVectors[0]->template getValue<relID_t>(i);
            if (relPredicate != nullptr && !relPredicate->passes(relID)) {
                return;
            }
            if (steps != nullptr) {
                steps->emplace_back(nodeID, relID, nbrNodeIDs[i]);
            }
            if (inEdges.empty() || !seen.insert(relID).second) {
                return;
            }
            const Edge* outEdge = nullptr;
            for (auto inEdge : inEdges) {
                auto key = PairKey{inEdge->relID, relID};
                {
                    std::unique_lock statusLck{statusMtx};
                    auto [it, inserted] = status.emplace(key, PENDING);
                    if (!inserted) {
                        continue;
                    }
                }
                if (outEdge == nullptr) {
                    edgePool.push_back(toEdge(nodeID, nbrNodeIDs, propertyVectors, i, fwd));
                    outEdge = &edgePool.back();
                }
                // The edge followed first is previous(r), unless the search runs from the right
                // end of the pattern.
                pending.push_back(flip ? Pending{inEdge, outEdge, key} :
                                         Pending{outEdge, inEdge, key});
            }
        });
        // Between nodes: the pool holds the edges of the pending pairs.
        if (pending.size() >= LAZY_EVALUATION_WORKERS * DEFAULT_VECTOR_CAPACITY) {
            judgePending();
        }
    }
    judgePending();
}

void LazyRelPairPredicate::judgePending() {
    if (!pending.empty()) {
        const auto numChunks =
            (pending.size() + DEFAULT_VECTOR_CAPACITY - 1) / DEFAULT_VECTOR_CAPACITY;
        const auto numWorkers = std::min<size_t>(numChunks, LAZY_EVALUATION_WORKERS);
        while (workers.size() < numWorkers) {
            workers.push_back(createBuffers());
        }
        std::vector<uint8_t> passed(pending.size(), 0);
        runChunks(numChunks, numWorkers, [&](size_t worker, size_t chunk) {
            const auto begin = chunk * DEFAULT_VECTOR_CAPACITY;
            const auto end = std::min<size_t>(pending.size(), begin + DEFAULT_VECTOR_CAPACITY);
            workers[worker]->judge(pending, begin, end, passed);
        });
        std::unique_lock statusLck{statusMtx};
        for (auto i = 0u; i < pending.size(); ++i) {
            status[pending[i].key] = passed[i] != 0 ? PASS : FAIL;
        }
    }
    pending.clear();
    edgePool.clear();
}

bool LazyRelPairPredicate::passes(relID_t first, relID_t second) const {
    std::shared_lock lck{statusMtx};
    auto it = status.find(PairKey{first, second});
    return it != status.end() && it->second == PASS;
}

void LazyRelPairPredicate::resetForReuse() {
    std::unique_lock lck{mtx};
    std::unique_lock statusLck{statusMtx};
    status.clear();
    pending.clear();
    edgePool.clear();
    // The scan states of the readers belong to the transaction of the previous execution.
    workers.clear();
}

} // namespace processor
} // namespace lbug
