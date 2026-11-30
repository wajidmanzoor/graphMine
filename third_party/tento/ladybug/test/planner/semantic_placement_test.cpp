#include <string>

#include "binder/expression_visitor.h"
#include "graph_test/private_graph_test.h"
#include "planner/operator/logical_filter.h"
#include "planner/operator/logical_plan.h"
#include "test_helper/test_helper.h"
#include "test_runner/test_runner.h"

namespace lbug {
namespace testing {

// Placement of predicates that call llm() under semantic_placement = COST (see
// plan_semantic_placement.cpp). The 'mock' model needs no network.
// 499 movies with about 10 reviews each; REVIEWS is MANY_ONE, so a review has exactly one movie.
// Each of the 50 critics wrote 100 reviews, of 100 different movies. Every fifth review is
// negative for the mock model (it contains 'bad').
class SemanticPlacementTest : public DBTest {
public:
    std::string getInputDir() override { return TestHelper::appendLbugRootPath("dataset/empty/"); }

    void SetUp() override {
        BaseGraphTest::SetUp(); // NOLINT
        createDBAndConn();
        run("CREATE NODE TABLE Movie(id INT64 PRIMARY KEY, title STRING, plot STRING)");
        run("CREATE NODE TABLE Review(id INT64 PRIMARY KEY, critic STRING, text STRING)");
        run("CREATE REL TABLE REVIEWS(FROM Review TO Movie, MANY_ONE)");
        run("UNWIND range(1, 499) AS i CREATE (:Movie {id: i, title: 'movie ' + CAST(i AS STRING), "
            "plot: 'plot ' + CAST(i AS STRING)})");
        run("UNWIND range(1, 5000) AS i CREATE (:Review {id: i, critic: 'critic ' + "
            "CAST(i % 50 AS STRING), text: CASE WHEN i % 5 = 0 THEN 'a bad review ' ELSE "
            "'review ' END + CAST(i AS STRING)})");
        run("MATCH (r:Review), (m:Movie) WHERE m.id = r.id % 499 + 1 CREATE (r)-[:REVIEWS]->(m)");
        // These tests check the placement under the fixed default selectivity, and model usage
        // without answers kept from earlier statements; sampling and the answer store (M3 phases 4
        // and 5) are tested separately.
        run("CALL semantic_selectivity_samples=0");
        run("CALL llm_persistent_cache=false");
    }

    void run(const std::string& query) {
        auto result = conn->query(query);
        ASSERT_TRUE(result->isSuccess()) << query << ": " << result->getErrorMessage();
    }

    // Runs the query and returns a column of llm_usage(), e.g. how many rows reached llm().
    int64_t getLlmUsage(const std::string& query, const std::string& column) {
        run("CALL llm_usage() RETURN calls");
        run(query);
        auto result = conn->query("CALL llm_usage() RETURN " + column);
        EXPECT_TRUE(result->isSuccess()) << result->getErrorMessage();
        return result->getNext()->getValue(0)->getValue<int64_t>();
    }
    int64_t getLlmInputRows(const std::string& query) { return getLlmUsage(query, "input_rows"); }
    int64_t getLlmCalls(const std::string& query) { return getLlmUsage(query, "calls"); }

    enum class Placement { ON_SCAN, AFTER_JOIN, MISSING };

    static const planner::LogicalOperator* findExpensiveFilter(const planner::LogicalOperator* op) {
        if (op->getOperatorType() == planner::LogicalOperatorType::FILTER &&
            binder::ExpressionVisitor::isExpensive(
                *op->constCast<planner::LogicalFilter>().getPredicate())) {
            return op;
        }
        for (auto i = 0u; i < op->getNumChildren(); ++i) {
            if (auto filter = findExpensiveFilter(op->getChild(i).get())) {
                return filter;
            }
        }
        return nullptr;
    }

    static bool contains(const planner::LogicalOperator* op, planner::LogicalOperatorType type) {
        if (op->getOperatorType() == type) {
            return true;
        }
        for (auto i = 0u; i < op->getNumChildren(); ++i) {
            if (contains(op->getChild(i).get(), type)) {
                return true;
            }
        }
        return false;
    }

    // Where the optimized plan evaluates the predicate that calls llm().
    Placement getPlacement(const std::string& query) {
        auto plan = TestRunner::getLogicalPlan(query, *conn);
        auto filter = findExpensiveFilter(plan->getLastOperator().get());
        if (filter == nullptr) {
            return Placement::MISSING;
        }
        auto input = filter->getChild(0).get();
        return contains(input, planner::LogicalOperatorType::HASH_JOIN) ||
                       contains(input, planner::LogicalOperatorType::EXTEND) ?
                   Placement::AFTER_JOIN :
                   Placement::ON_SCAN;
    }

    // How many rows the predicate that calls llm() lets through before it stops (see
    // LogicalFilter::getLimitNum); INVALID_LIMIT if it does not stop early.
    common::offset_t getFilterLimit(const std::string& query) {
        auto plan = TestRunner::getLogicalPlan(query, *conn);
        auto filter = findExpensiveFilter(plan->getLastOperator().get());
        EXPECT_NE(filter, nullptr);
        return filter == nullptr ? common::INVALID_LIMIT :
                                   filter->constCast<planner::LogicalFilter>().getLimitNum();
    }

    // Where the optimized plan evaluates the llm() predicate whose text contains `marker`.
    Placement getPlacementOf(const std::string& query, const std::string& marker) {
        auto plan = TestRunner::getLogicalPlan(query, *conn);
        std::vector<const planner::LogicalOperator*> filters;
        collectExpensiveFilters(plan->getLastOperator().get(), filters);
        for (auto filter : filters) {
            auto text = filter->constCast<planner::LogicalFilter>().getPredicate()->toString();
            if (text.find(marker) == std::string::npos) {
                continue;
            }
            auto input = filter->getChild(0).get();
            return contains(input, planner::LogicalOperatorType::HASH_JOIN) ||
                           contains(input, planner::LogicalOperatorType::EXTEND) ?
                       Placement::AFTER_JOIN :
                       Placement::ON_SCAN;
        }
        return Placement::MISSING;
    }

    static void collectExpensiveFilters(const planner::LogicalOperator* op,
        std::vector<const planner::LogicalOperator*>& filters) {
        if (op->getOperatorType() == planner::LogicalOperatorType::FILTER &&
            binder::ExpressionVisitor::isExpensive(
                *op->constCast<planner::LogicalFilter>().getPredicate())) {
            filters.push_back(op);
        }
        for (auto i = 0u; i < op->getNumChildren(); ++i) {
            collectExpensiveFilters(op->getChild(i).get(), filters);
        }
    }

    // The operators below the predicate that calls llm(), as a string of operator types.
    std::string getInputOperators(const std::string& query) {
        auto plan = TestRunner::getLogicalPlan(query, *conn);
        auto op = findExpensiveFilter(plan->getLastOperator().get());
        std::string result;
        while (op != nullptr && op->getNumChildren() == 1) {
            op = op->getChild(0).get();
            result +=
                planner::LogicalOperatorUtils::logicalOperatorTypeToString(op->getOperatorType()) +
                " ";
        }
        return result;
    }
};

// The joins keep the 11 reviews of one movie.
static constexpr auto ONE_MOVIE_NEGATIVE_REVIEWS =
    "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'movie 7' AND "
    "llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN r.id";
// The joins keep the 100 reviews of one critic, of 100 movies.
static constexpr auto ONE_CRITIC_CRIME_MOVIES =
    "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.critic = 'critic 7' AND "
    "llm('mock', 'is {{m.plot}} about {crime BOOLEAN}') RETURN m.title";
// The join keeps every review.
static constexpr auto ALL_NEGATIVE_REVIEWS = "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE "
                                             "llm('mock', 'is {{r.text}} {negative BOOLEAN}') "
                                             "RETURN m.title";
// The join keeps every movie.
static constexpr auto ALL_CRIME_MOVIES = "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE "
                                         "llm('mock', 'is {{m.plot}} about {crime BOOLEAN}') "
                                         "RETURN m.title, r.id";

TEST_F(SemanticPlacementTest, FixedPlacements) {
    run("CALL semantic_placement='pushdown'");
    EXPECT_EQ(getPlacement(ONE_MOVIE_NEGATIVE_REVIEWS), Placement::ON_SCAN);
    run("CALL semantic_placement='pullup'");
    EXPECT_EQ(getPlacement(ONE_MOVIE_NEGATIVE_REVIEWS), Placement::AFTER_JOIN);
}

// The review scan sits on the probe side of the join with the movie's reviews, so the semi-mask
// narrows it to those 11 reviews: pushing down costs no extra model inputs.
TEST_F(SemanticPlacementTest, CostKeepsPushdownWhenTheSemiMaskNarrowsTheScan) {
    EXPECT_EQ(getPlacement(ONE_MOVIE_NEGATIVE_REVIEWS), Placement::ON_SCAN);
    EXPECT_EQ(getLlmInputRows(ONE_MOVIE_NEGATIVE_REVIEWS), 11);
}

// Without a semi-mask on its scan, a pushed-down predicate sees every node; after the joins it
// sees only those the joins keep.
TEST_F(SemanticPlacementTest, CostPullsUpWhenTheScanIsNotNarrowed) {
    // The movie scan is the build side of the join, so the semi-mask goes the other way.
    run("CALL semantic_placement='pushdown'");
    EXPECT_EQ(getLlmInputRows(ONE_CRITIC_CRIME_MOVIES), 499);
    run("CALL semantic_placement='cost'");
    EXPECT_EQ(getPlacement(ONE_CRITIC_CRIME_MOVIES), Placement::AFTER_JOIN);
    EXPECT_EQ(getLlmInputRows(ONE_CRITIC_CRIME_MOVIES), 100);
    run("CALL enable_semi_mask=false");
    EXPECT_EQ(getPlacement(ONE_MOVIE_NEGATIVE_REVIEWS), Placement::AFTER_JOIN);
    EXPECT_EQ(getLlmInputRows(ONE_MOVIE_NEGATIVE_REVIEWS), 11);
}

// Without semantic batching, rows after a join reach llm() one per request, so pulling up the
// critic's 100 movies costs more requests than 499 movies on the scan in batches of 16.
TEST_F(SemanticPlacementTest, CostAccountsForUnbatchedRows) {
    run("CALL semantic_batching=false");
    EXPECT_EQ(getPlacement(ONE_CRITIC_CRIME_MOVIES), Placement::ON_SCAN);
    EXPECT_EQ(getLlmCalls(ONE_CRITIC_CRIME_MOVIES), 32);
    run("CALL semantic_placement='pullup'");
    EXPECT_EQ(getLlmCalls(ONE_CRITIC_CRIME_MOVIES), 100);
}

// A join that keeps every node cannot save model inputs: stay on the scan, on both sides of the
// MANY_ONE relationship.
TEST_F(SemanticPlacementTest, CostKeepsPushdownWhenJoinsDoNotFilter) {
    run("CALL enable_semi_mask=false");
    EXPECT_EQ(getPlacement(ALL_NEGATIVE_REVIEWS), Placement::ON_SCAN);
    EXPECT_EQ(getPlacement(ALL_CRIME_MOVIES), Placement::ON_SCAN);
}

// When some movies have no review, the join removes them although every review has a movie. With
// 5,000 reviews over 600 movies, assuming uniformly drawn movies predicts that the joins reach
// nearly all 600; the degree statistics (nodes with at least one edge) say only the 499 reviewed
// ones can, so the cost pulls the predicate up.
TEST_F(SemanticPlacementTest, CostCountsOnlyConnectedNodes) {
    run("UNWIND range(500, 600) AS i CREATE (:Movie {id: i, title: 'unreviewed ' + "
        "CAST(i AS STRING), plot: 'plot ' + CAST(i AS STRING)})");
    run("CALL enable_semi_mask=false");
    EXPECT_EQ(getPlacement(ALL_CRIME_MOVIES), Placement::AFTER_JOIN);
    EXPECT_EQ(getLlmUsage(ALL_CRIME_MOVIES, "llm_rows"), 499);
    run("CALL semantic_placement='pushdown'");
    EXPECT_EQ(getLlmUsage(ALL_CRIME_MOVIES, "llm_rows"), 600);
}

// Two llm() predicates, one per side of the join: the movie predicate on the movie scan shrinks the
// join, so the review predicate after the join only judges the reviews of the movies that passed.
// Judging each predicate between the two extremes (all pushed down, all pulled up) keeps the review
// predicate on the review scan, which reads every review.
TEST_F(SemanticPlacementTest, CostMixesPlacementsOfSeveralPredicates) {
    run("CALL enable_semi_mask=false");
    auto query = "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE llm('mock', 'is {{r.text}} "
                 "{negative BOOLEAN}') AND llm('mock', 'is {{m.plot}} about {crime BOOLEAN}') "
                 "RETURN r.id";
    EXPECT_EQ(getPlacementOf(query, "m.plot"), Placement::ON_SCAN);
    EXPECT_EQ(getPlacementOf(query, "r.text"), Placement::AFTER_JOIN);
}

// Under a LIMIT, the predicate right below it stops once enough rows passed it. The cost model
// then pulls it up even though the join keeps every review, and a few dozen reviews reach llm()
// instead of whole vectors of 2048.
TEST_F(SemanticPlacementTest, CostStopsEarlyUnderLimit) {
    auto query = "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE llm('mock', 'is {{r.text}} "
                 "{negative BOOLEAN}') RETURN r.id, m.title LIMIT 10";
    EXPECT_EQ(getPlacement(query), Placement::AFTER_JOIN);
    EXPECT_EQ(getFilterLimit(query), 10u);
    EXPECT_LT(getLlmInputRows(query), 500);
    run("CALL semantic_limit=false");
    EXPECT_EQ(getPlacement(query), Placement::ON_SCAN);
    EXPECT_EQ(getFilterLimit(query), common::INVALID_LIMIT);
    EXPECT_GE(getLlmInputRows(query), 2048);
}

// Cheap predicates run first, even an expensive equality that looks more selective.
TEST_F(SemanticPlacementTest, CheapPredicatesFirst) {
    EXPECT_EQ(getInputOperators("MATCH (r:Review) WHERE llm('mock', 'is {{r.text}} {negative "
                                "BOOLEAN}') = true AND r.critic = 'critic 7' RETURN r.id"),
        "FILTER SCAN_NODE_TABLE ");
}

// Two predicates that call llm() on the same node, one reading a text of about 340 characters, the
// other a short code (G2). The code passes more rows (25% against 20%), but its inputs cost about a
// third as much, so it runs first, however the query orders them. The input lengths come from the
// plan-time sample and are listed by semantic_selectivity().
TEST_F(SemanticPlacementTest, ShortInputsFirst) {
    run("CREATE NODE TABLE Doc(id INT64 PRIMARY KEY, code STRING, body STRING)");
    run("UNWIND range(1, 1000) AS i CREATE (:Doc {id: i, code: 'c' + CAST(i AS STRING) + CASE "
        "WHEN i % 4 = 0 THEN ' bad' ELSE '' END, body: repeat('lorem ipsum ', 28) + CAST(i AS "
        "STRING) + CASE WHEN i % 5 = 0 THEN ' bad' ELSE '' END})");
    run("CALL semantic_selectivity_samples=1000");
    const std::string body = "llm('mock', 'is {{d.body}} {relevant BOOLEAN}')";
    const std::string code = "llm('mock', 'is {{d.code}} {valid BOOLEAN}')";
    for (auto& [first, second] : {std::pair{body, code}, std::pair{code, body}}) {
        auto query = "MATCH (d:Doc) WHERE " + first + " AND " + second + " RETURN count(*)";
        auto plan = TestRunner::getLogicalPlan(query, *conn);
        std::vector<const planner::LogicalOperator*> filters;
        collectExpensiveFilters(plan->getLastOperator().get(), filters);
        ASSERT_EQ(filters.size(), 2u) << query;
        // The lower filter runs first.
        auto firstRun = filters[1]->constCast<planner::LogicalFilter>().getPredicate()->toString();
        EXPECT_NE(firstRun.find("d.code"), std::string::npos) << query;
    }
    auto result =
        conn->query("CALL semantic_selectivity() RETURN input_tokens ORDER BY input_tokens");
    ASSERT_TRUE(result->isSuccess()) << result->getErrorMessage();
    ASSERT_EQ(result->getNumTuples(), 2u);
    EXPECT_LT(result->getNext()->getValue(0)->getValue<double>(), 5);
    EXPECT_GT(result->getNext()->getValue(0)->getValue<double>(), 50);
}

// A search from the end nodes judges the start nodes it reaches (M3 phase 2); the planner counts
// them from the search's paths (G2). With out-degree 4, 1 to 3 hops back from 500 end nodes reach
// every one of the 1,000 start nodes: judging them all first and searching from the 1% that pass
// is cheaper. From 5 end nodes the search reaches about 400, fewer than judging all of them.
TEST_F(SemanticPlacementTest, CostCountsTheNodesASearchReaches) {
    run("CREATE NODE TABLE N(id INT64 PRIMARY KEY, name STRING)");
    run("CREATE REL TABLE L(FROM N TO N)");
    run("UNWIND range(0, 999) AS i CREATE (:N {id: i, name: 'node ' + CAST(i AS STRING) + CASE "
        "WHEN i % 100 = 0 THEN ' bad' ELSE '' END})");
    // Scrambled, so that the paths do not keep meeting the same nodes as on a ring.
    run("UNWIND range(0, 999) AS i UNWIND [1, 2, 3, 4] AS k MATCH (a:N {id: i}), (b:N {id: (i * "
        "919 + k * 729) % 1000}) CREATE (a)-[:L]->(b)");
    run("CALL semantic_selectivity_samples=32");
    auto query = [](uint64_t numEnds) {
        std::string ids;
        for (auto i = 0u; i < numEnds; ++i) {
            ids += (i == 0 ? "" : ", ") + std::to_string(i);
        }
        return "MATCH (a:N)-[:L*1..3]->(b:N) WHERE b.id IN [" + ids +
               "] AND llm('mock', 'is {{a.name}} {bad BOOLEAN}') RETURN count(DISTINCT a)";
    };
    EXPECT_EQ(getPlacement(query(500)), Placement::ON_SCAN);
    // The search judges the predicate: no filter is left for it.
    EXPECT_EQ(getPlacement(query(5)), Placement::MISSING);
    EXPECT_LT(getLlmUsage(query(5), "llm_rows"), 500);
}

// The column statistics' distinct values estimate what judging every node asks; judging part of
// the nodes asks part of the values, not as many (G2). Here two nodes share each of 500 names. One
// hop back from 150 end nodes reaches about 400 names, so the search judges them; two hops reach
// all 500, so judging first and searching from the 1% that pass is cheaper.
TEST_F(SemanticPlacementTest, SearchReachingPartOfTheValues) {
    run("CREATE NODE TABLE N(id INT64 PRIMARY KEY, name STRING)");
    run("CREATE REL TABLE L(FROM N TO N)");
    run("UNWIND range(0, 999) AS i CREATE (:N {id: i, name: 'node ' + CAST(i % 500 AS STRING) + "
        "CASE WHEN i % 100 = 0 THEN ' bad' ELSE '' END})");
    run("UNWIND range(0, 999) AS i UNWIND [1, 2, 3, 4] AS k MATCH (a:N {id: i}), (b:N {id: (i * "
        "919 + k * 729) % 1000}) CREATE (a)-[:L]->(b)");
    run("CALL semantic_selectivity_samples=32");
    std::string ids;
    for (auto i = 0u; i < 150; ++i) {
        ids += (i == 0 ? "" : ", ") + std::to_string(i);
    }
    auto query = [&](uint64_t maxHops) {
        return "MATCH (a:N)-[:L*1.." + std::to_string(maxHops) + "]->(b:N) WHERE b.id IN [" + ids +
               "] AND llm('mock', 'is {{a.name}} {bad BOOLEAN}') RETURN count(DISTINCT a)";
    };
    EXPECT_EQ(getPlacement(query(1)), Placement::MISSING);
    EXPECT_LT(getLlmUsage(query(1), "llm_rows"), 450);
    EXPECT_EQ(getPlacement(query(2)), Placement::ON_SCAN);
}

// A cheap condition the statistics do not estimate, such as STARTS WITH, is sampled when the
// pattern has a semantic predicate (G2): it decides how many nodes a search from that end reaches.
// 11 names start with 'node 99' (estimated at 10% without the sample, 100 nodes, from which three
// hops reach every node), and the search from them reaches about 650; 111 start with 'node 9'.
TEST_F(SemanticPlacementTest, CostSamplesCheapConditions) {
    run("CREATE NODE TABLE N(id INT64 PRIMARY KEY, name STRING)");
    run("CREATE REL TABLE L(FROM N TO N)");
    run("UNWIND range(0, 999) AS i CREATE (:N {id: i, name: 'node ' + CAST(i AS STRING) + CASE "
        "WHEN i % 100 = 0 THEN ' bad' ELSE '' END})");
    run("UNWIND range(0, 999) AS i UNWIND [1, 2, 3, 4] AS k MATCH (a:N {id: i}), (b:N {id: (i * "
        "919 + k * 729) % 1000}) CREATE (a)-[:L]->(b)");
    run("CALL semantic_selectivity_samples=32");
    auto query = [](const std::string& prefix) {
        return "MATCH (s:N)-[:L*1..3]->(t:N) WHERE s.name STARTS WITH '" + prefix +
               "' AND llm('mock', 'is {{t.name}} {bad BOOLEAN}') RETURN count(DISTINCT t)";
    };
    EXPECT_EQ(getPlacement(query("node 99")), Placement::MISSING);
    EXPECT_LT(getLlmUsage(query("node 99"), "llm_rows"), 800);
    EXPECT_EQ(getPlacement(query("node 9")), Placement::ON_SCAN);
}

// A predicate on a grouping key stays above the aggregate: once per group instead of once per
// row, and after the filters on aggregate values.
TEST_F(SemanticPlacementTest, ExpensivePredicateStaysAboveAggregate) {
    // Without semantic batching, so that no ACCUMULATE separates the predicate from the aggregate.
    run("CALL semantic_batching=false");
    auto operators = getInputOperators(
        "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WITH m.plot AS plot, count(*) AS n "
        "WHERE llm('mock', 'is {{plot}} about {crime BOOLEAN}') RETURN plot, n");
    EXPECT_NE(operators.find("AGGREGATE"), std::string::npos) << operators;
    EXPECT_EQ(operators.find("FILTER"), std::string::npos) << operators;
    // A conjunction is split, so the cheap conjunct filters the groups first.
    operators = getInputOperators(
        "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WITH m.plot AS plot, count(*) AS n "
        "WHERE n > 5 AND llm('mock', 'is {{plot}} about {crime BOOLEAN}') RETURN plot");
    EXPECT_NE(operators.find("FILTER"), std::string::npos) << operators;
    EXPECT_LT(operators.find("FILTER"), operators.find("AGGREGATE")) << operators;
}

} // namespace testing
} // namespace lbug
