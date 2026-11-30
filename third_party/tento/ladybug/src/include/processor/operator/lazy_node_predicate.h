#pragma once

#include <deque>
#include <functional>
#include <mutex>
#include <optional>
#include <random>
#include <shared_mutex>
#include <tuple>
#include <unordered_map>
#include <unordered_set>

#include "binder/expression/expression.h"
#include "common/enums/extend_direction.h"
#include "common/mask.h"
#include "graph/graph.h"
#include "planner/operator/schema.h"
#include "processor/operator/scan/scan_node_table.h"
#include "processor/result/result_set.h"

namespace lbug {
namespace evaluator {
class ExpressionEvaluator;
} // namespace evaluator
namespace graph {
class Graph;
} // namespace graph
namespace binder {
class RelExpression;
} // namespace binder

namespace processor {

// Scans of the edges of nodes in one direction, reading the given relationship properties after
// the relationship ID.
class EdgeScans {
public:
    EdgeScans(graph::Graph& graph, common::ExtendDirection direction,
        const std::vector<std::string>& properties)
        : graph{graph} {
        for (auto tableID : graph.getNodeTableIDs()) {
            for (auto& relInfo : graph.getRelInfos(tableID)) {
                if (direction != common::ExtendDirection::BWD) {
                    scans[relInfo.srcTableID].push_back({true,
                        graph.prepareRelScan(*relInfo.relGroupEntry, relInfo.relTableID,
                            relInfo.dstTableID, properties)});
                }
                if (direction != common::ExtendDirection::FWD) {
                    scans[relInfo.dstTableID].push_back({false,
                        graph.prepareRelScan(*relInfo.relGroupEntry, relInfo.relTableID,
                            relInfo.srcTableID, properties)});
                }
            }
        }
    }

    // Calls f(nbrNodeIDs, propertyVectors, i, fwd) for every edge of nodeID.
    template<typename F>
    void forEachEdge(common::nodeID_t nodeID, F&& f) {
        auto it = scans.find(nodeID.tableID);
        if (it == scans.end()) {
            return;
        }
        for (auto& scan : it->second) {
            auto visit = [&](auto nbrNodeIDs, auto propertyVectors, auto i) {
                f(nbrNodeIDs, propertyVectors, i, scan.fwd);
            };
            if (scan.fwd) {
                for (auto chunk : graph.scanFwd(nodeID, *scan.state)) {
                    chunk.forEach(visit);
                }
            } else {
                for (auto chunk : graph.scanBwd(nodeID, *scan.state)) {
                    chunk.forEach(visit);
                }
            }
        }
    }

private:
    struct Scan {
        bool fwd;
        std::unique_ptr<graph::NbrScanState> state;
    };
    graph::Graph& graph;
    common::table_id_map_t<std::vector<Scan>> scans;
};

// A predicate on one node variable that calls an expensive function such as llm(), judged only for
// the nodes a caller asks about, e.g. the nodes a variable-length path search actually reaches,
// instead of for the whole node table up front. Each node is judged at most once per execution;
// later questions about it reuse the stored answer.
class LazyNodePredicate {
    static constexpr uint8_t UNKNOWN = 0;
    static constexpr uint8_t PASS = 1;
    static constexpr uint8_t FAIL = 2;
    static constexpr uint8_t PENDING = 3;

public:
    // properties are the node properties the predicates read, and tableInfos read them, one per
    // node table, in the same order.
    LazyNodePredicate(main::ClientContext* context, const binder::Expression& node,
        binder::expression_vector predicates, const binder::expression_vector& properties,
        std::vector<ScanNodeTableInfo> tableInfos);
    ~LazyNodePredicate();

    // Reads, for each table of the node, the properties the predicates need, the same way a node
    // table scan of these properties would (see PlanMapper::mapScanNodeTable).
    static std::shared_ptr<LazyNodePredicate> create(main::ClientContext* context,
        const binder::Expression& node, const binder::expression_vector& predicates);

    // Judge the given nodes that were not judged before, in batches. A node outside the prefilter
    // (the cheap part of the predicate, if any) fails without being judged.
    void resolve(const std::vector<common::nodeID_t>& nodeIDs,
        const common::NodeOffsetMaskMap* prefilter = nullptr);
    // Whether a node was judged and passed.
    bool passes(common::nodeID_t nodeID) const;

    // Forget all answers, for another execution of a cached plan.
    void resetForReuse();

    const binder::expression_vector& getPredicates() const { return predicates; }

private:
    void resolveTable(common::table_id_t tableID, const std::vector<common::offset_t>& offsets);

private:
    main::ClientContext* context;
    binder::expression_vector predicates;
    planner::Schema schema;
    std::unique_ptr<ResultSet> resultSet;
    common::ValueVector* nodeIDVector = nullptr;
    std::vector<common::ValueVector*> outVectors;
    // One evaluator per conjunct, applied in order to the rows the previous ones kept.
    std::vector<std::unique_ptr<evaluator::ExpressionEvaluator>> evaluators;
    std::vector<ScanNodeTableInfo> tableInfos;
    common::table_id_map_t<common::idx_t> tableIdxMap;
    // Created on first use in an execution, under that execution's transaction.
    std::vector<std::unique_ptr<storage::TableScanState>> scanStates;
    common::table_id_map_t<std::vector<uint8_t>> status;
    std::mutex mtx;
};

// Reads properties of nodes given by internal ID, for nodes of any table of a node variable, the
// same way a node table scan of these properties would (see PlanMapper::mapScanNodeTable).
class NodePropertyReader {
public:
    NodePropertyReader(main::ClientContext* context, const binder::Expression& node,
        const binder::expression_vector& properties);
    ~NodePropertyReader();

    // Writes property k of nodeIDs[i] to position i of targets[k]; NULL for a node outside the
    // variable's tables.
    void read(const std::vector<common::nodeID_t>& nodeIDs,
        const std::vector<common::ValueVector*>& targets);

    // Drop the scan states, for another execution of a cached plan.
    void resetForReuse();

private:
    main::ClientContext* context;
    planner::Schema schema;
    std::unique_ptr<ResultSet> resultSet;
    common::ValueVector* nodeIDVector = nullptr;
    std::vector<common::ValueVector*> outVectors;
    std::vector<ScanNodeTableInfo> tableInfos;
    common::table_id_map_t<common::idx_t> tableIdxMap;
    std::vector<std::unique_ptr<storage::TableScanState>> scanStates;
};

// Selectivity estimation at plan time: draws visible nodes of `node`'s tables at random, without
// repeats (the seed decides the order). With conditions (cheap predicates that read only `node`),
// only nodes passing them are drawn. Each call to next() continues the same sequence, so a sample
// can be extended.
class NodeSampler {
public:
    NodeSampler(main::ClientContext* context, const binder::Expression& node,
        const binder::expression_vector& conditions, uint64_t seed);
    ~NodeSampler();

    // False if a table of the node is not in this database's storage (e.g. an attached table).
    bool isValid() const { return valid; }
    // Up to n more nodes; fewer when the tables, or the draws allowed for one call, run out.
    std::vector<common::nodeID_t> next(uint64_t n);

private:
    // The next row position of the sequence, if any.
    std::optional<common::offset_t> draw();

private:
    main::ClientContext* context;
    bool valid = true;
    // Each table with the position of its first row.
    std::vector<std::pair<storage::NodeTable*, common::offset_t>> tables;
    common::offset_t numRows = 0;
    std::mt19937_64 random;
    // Small tables: a shuffled list of all positions; large ones: random draws, without repeats.
    std::vector<common::offset_t> permutation;
    std::unordered_set<common::offset_t> drawn;
    uint64_t numDrawn = 0;
    uint64_t drawBudget = 0;
    std::shared_ptr<LazyNodePredicate> conditions;
    // Nodes that passed the conditions but were not returned yet.
    std::deque<common::nodeID_t> pending;
};

// Judges a predicate that reads only `node` for the nodes and returns how many passed. The
// predicate is evaluated as it is, so an llm() call goes through the statement's runtime and the
// answers stay in its cache.
uint64_t judgeNodePredicate(main::ClientContext* context, const binder::Expression& node,
    std::shared_ptr<binder::Expression> predicate, const std::vector<common::nodeID_t>& nodeIDs);

// A predicate on the relationships of a variable-length path that calls an expensive function
// such as llm(), judged in batches for all edges a search level is about to follow, instead of
// one frontier node's edges at a time while scanning. Each edge is judged at most once per
// execution.
class LazyRelPredicate {
    static constexpr uint8_t UNKNOWN = 0;
    static constexpr uint8_t PASS = 1;
    static constexpr uint8_t FAIL = 2;
    static constexpr uint8_t PENDING = 3;

public:
    // properties are the properties the predicates read: of the relationship, and of srcNode and
    // dstNode, the hidden variables for the stored endpoints of the scanned edges ({{r, INC}}),
    // if the predicates use them (see RelExpression::getScanSrcNode).
    LazyRelPredicate(main::ClientContext* context, binder::expression_vector predicates,
        const binder::expression_vector& properties,
        std::shared_ptr<binder::Expression> srcNode = nullptr,
        std::shared_ptr<binder::Expression> dstNode = nullptr);
    ~LazyRelPredicate();

    // Scan the edges of the given nodes in the given direction (through the graph's own scans, so
    // cheap relationship predicates and neighbour masks apply), and judge the ones not judged
    // before. If scannedEdges is given, every scanned edge is appended as (edge, neighbour).
    void resolve(graph::Graph& graph, const std::vector<common::nodeID_t>& boundNodeIDs,
        common::ExtendDirection direction,
        std::vector<std::pair<common::relID_t, common::nodeID_t>>* scannedEdges = nullptr);
    // Whether an edge was judged and passed.
    bool passes(common::relID_t relID) const;

    // Forget all answers, for another execution of a cached plan.
    void resetForReuse();

    const binder::expression_vector& getPredicates() const { return predicates; }

private:
    void judgeBuffered();

    // A stored endpoint of the buffered edges: its internal ID and the other properties the
    // predicates read, filled before judging.
    struct Endpoint {
        common::ValueVector* idVector = nullptr;
        binder::expression_vector properties;
        std::vector<common::ValueVector*> propertyVectors;
        std::unique_ptr<NodePropertyReader> reader;
        std::vector<common::nodeID_t> bufferedIDs;
    };

private:
    main::ClientContext* context;
    binder::expression_vector predicates;
    // Properties read by the scans, after the relationship ID; propertyIdx[k] is the scan
    // property of buffer vector k (0 for the relationship's internal ID).
    std::vector<std::string> scanProperties;
    std::vector<int64_t> propertyIdx;
    planner::Schema schema;
    std::unique_ptr<ResultSet> resultSet;
    std::vector<common::ValueVector*> bufferVectors;
    std::vector<common::relID_t> bufferedRelIDs;
    Endpoint src;
    Endpoint dst;
    std::vector<std::unique_ptr<evaluator::ExpressionEvaluator>> evaluators;
    common::table_id_map_t<std::vector<uint8_t>> status;
    std::mutex mtx;
};

// A condition on consecutive relationships of a variable-length path (it uses previous(r)), judged
// per search level for pairs (an edge that reached a node, an edge leaving that node), in batches.
// Each pair is judged at most once per execution (G3 step 2).
class LazyRelPairPredicate {
    static constexpr uint8_t PASS = 1;
    static constexpr uint8_t FAIL = 2;
    static constexpr uint8_t PENDING = 3;

public:
    // An edge a search follows: the node it leaves, the edge and the node it reaches.
    using Step = std::tuple<common::nodeID_t, common::relID_t, common::nodeID_t>;

    // rel and previousRel are r and previous(r); properties are the properties the predicates
    // read, of both and of their hidden endpoints. flip: the search runs from the right end of
    // the pattern, so of two consecutive edges it follows, the first is r and the second
    // previous(r).
    LazyRelPairPredicate(main::ClientContext* context, binder::expression_vector predicates,
        const binder::expression_vector& properties, const binder::RelExpression& rel,
        const binder::RelExpression& previousRel, bool flip);
    ~LazyRelPairPredicate();

    // The edges the given nodes can follow in the given direction (through the graph's own scans,
    // so cheap relationship predicates apply), without the ones relPredicate (if any, already
    // resolved for these nodes) fails.
    std::vector<Step> scanSteps(graph::Graph& graph, const std::vector<common::nodeID_t>& nodeIDs,
        common::ExtendDirection direction, const LazyRelPredicate* relPredicate);
    // For each node with the edges that reached it, judge the pairs (reaching edge, edge the node
    // can follow) not judged before. If steps is given, the edges the nodes can follow are
    // appended to it, as scanSteps gives them.
    void resolve(graph::Graph& graph,
        const std::vector<std::pair<common::nodeID_t, std::vector<common::relID_t>>>& nodes,
        common::ExtendDirection direction, const LazyRelPredicate* relPredicate,
        std::vector<Step>* steps = nullptr);
    // Whether the pair (edge followed first, edge followed next) was judged and passed.
    bool passes(common::relID_t first, common::relID_t second) const;

    // Forget all answers, for another execution of a cached plan.
    void resetForReuse();

    const binder::expression_vector& getPredicates() const { return predicates; }

private:
    struct PairKey {
        common::relID_t first;
        common::relID_t second;
        bool operator==(const PairKey& other) const {
            return first == other.first && second == other.second;
        }
    };
    struct PairKeyHash {
        size_t operator()(const PairKey& key) const;
    };
    // A scanned edge: its stored endpoints and the values of the scanned properties.
    struct Edge {
        common::relID_t relID;
        common::nodeID_t src;
        common::nodeID_t dst;
        std::vector<std::unique_ptr<common::Value>> values;
    };
    // A pair to judge: r, previous(r) and the key the answer is kept under.
    struct Pending {
        const Edge* rEdge;
        const Edge* previousEdge;
        PairKey key;
    };
    // A property the predicates read: of r (side 0) or previous(r) (side 1), or of one of its
    // hidden endpoints (1: stored source, 2: stored destination; 0: the relationship itself).
    struct PropertyInfo {
        std::shared_ptr<binder::Expression> property;
        uint8_t side;
        uint8_t endpoint;
        bool isInternalID;
        // For a relationship property, its position in scanProperties.
        uint64_t scanIdx;
    };
    // The vectors and evaluators of one thread.
    struct Buffers;

    std::unique_ptr<Buffers> createBuffers();
    // Judges the pending pairs, several vectors at a time (see runChunks).
    void judgePending();

private:
    main::ClientContext* context;
    binder::expression_vector predicates;
    bool flip;
    std::vector<std::string> scanProperties;
    std::vector<PropertyInfo> properties;
    // The hidden endpoints of r and previous(r), by side and endpoint - 1; null if not bound.
    std::shared_ptr<binder::Expression> endpointNodes[2][2];
    planner::Schema schema;
    std::vector<std::unique_ptr<Buffers>> workers;
    std::deque<Edge> edgePool;
    std::vector<Pending> pending;
    std::unordered_map<PairKey, uint8_t, PairKeyHash> status;
    std::mutex mtx;
    mutable std::shared_mutex statusMtx;
};

} // namespace processor
} // namespace lbug
