// CALL llm_build_graph(model, description) and CALL llm_graph_plan(model, description).
//
// The model designs the schema of a graph for a description (node tables with a STRING key and
// typed properties, relationship tables between them, and how each table is reached), and the
// engine turns the design into statements: CREATE NODE/REL TABLE, then llm_generate for the tables
// listed directly from the description, then, relationship by relationship, one llm() question per
// node that names the related entities (MERGE creates them and the relationship), and finally
// llm() questions that fill the remaining properties. llm_build_graph is a standalone call that is
// rewritten into these statements (TableFunction::rewriteFunc), so later statements bind against
// the tables the earlier ones created; llm_graph_plan returns them without running them.
//
// The design is kept in the answer store under the description, so running the call again, after
// a failure or after llm_graph_plan, asks the model nothing new; the statements use
// CREATE ... IF NOT EXISTS and MERGE, so a second run fills in what the first one left out.

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <format>
#include <unordered_map>
#include <unordered_set>

#include "binder/binder.h"
#include "binder/expression/node_expression.h"
#include "binder/expression_binder.h"
#include "catalog/catalog_entry/node_table_catalog_entry.h"
#include "common/types/blob.h"
#include "common/types/string_t.h"
#include "common/vector/value_vector.h"
#include "catalog/catalog.h"
#include "catalog/catalog_entry/table_catalog_entry.h"
#include "common/exception/binder.h"
#include "common/exception/runtime.h"
#include "common/string_utils.h"
#include "function/llm/llm_answer_store.h"
#include "function/llm/llm_functions.h"
#include "function/llm/llm_runtime.h"
#include "function/table/bind_data.h"
#include "function/table/bind_input.h"
#include "function/table/simple_table_function.h"
#include "llm_json.h"
#include "main/client_context.h"
#include "main/database.h"
#include "processor/execution_context.h"
#include "processor/operator/lazy_node_predicate.h"
#include "storage/buffer_manager/memory_manager.h"
#include "storage/storage_manager.h"
#include "storage/table/table.h"
#include "transaction/transaction.h"

using namespace lbug::common;

namespace lbug {
namespace function {

namespace {

// Part of the key under which a design is kept: a new version asks the model again.
constexpr const char* PLAN_VERSION = "llm_build_graph v1";
constexpr uint64_t MAX_NODE_TABLES = 12;
constexpr uint64_t MAX_REL_TABLES = 16;
constexpr uint64_t MAX_SEED_COUNT = 50;
constexpr uint64_t MAX_PER_NODE = 20;

constexpr const char* SYSTEM_MESSAGE =
    "You design the schema of a property graph that a graph database will create and then fill "
    "with your own knowledge. The database is strict: every node belongs to exactly one node "
    "table, which has a fixed list of typed properties and a STRING primary key (the key) holding "
    "the full official name of the entity or another identifier that is unique within the table; "
    "every relationship belongs to one relationship table that connects one FROM node table to "
    "one TO node table.\n"
    "Rules:\n"
    "- Use few tables: only what the description asks for, at most 8 node tables and 10 "
    "relationship tables.\n"
    "- An entity belongs to one node table only. Do not make overlapping tables (such as Person "
    "and Professor); keep a role as a property or as a relationship instead.\n"
    "- Names: node tables in PascalCase (University), relationship tables in UPPER_SNAKE_CASE "
    "(FACULTY_AT), properties in snake_case (founded_year); letters, digits and underscores "
    "only, starting with a letter.\n"
    "- Property types: STRING, INT64, DOUBLE, BOOLEAN or STRING[]. The key is a STRING property "
    "and is listed among the properties. Add only properties that can usually be answered.\n"
    "- The graph is filled in steps. A node table with seed_count > 0 is listed directly from "
    "the description (seed_count entities, at most 50). Every other node table has seed_count 0 "
    "and is reached through a relationship table: for each node of the table on its expand_from "
    "side (\"from\" or \"to\"), the database asks expand_question and creates the named entities "
    "of the other side together with the relationships, at most max_per_node of them per node "
    "(at most 20). So every node table must be a seed or be reached, step by step, from a seed.\n"
    "- expand_question is asked about one given entity of the expand_from side and asks for the "
    "related entities of the other side, e.g. \"Which computer science professors are on the "
    "faculty of this university?\".\n"
    "- The description of a node table is a plural noun phrase saying what its entities are, "
    "e.g. \"research universities in Indiana\"; the description of a relationship table says "
    "what it means, e.g. \"the professor is on the faculty of the university\".\n"
    "- reason: one or two sentences on the design.";

constexpr const char* PROPERTIES_SCHEMA =
    R"({"type":"array","items":{"type":"object","properties":{"name":{"type":"string"},)"
    R"("type":{"type":"string","enum":["STRING","INT64","DOUBLE","BOOLEAN","STRING[]"]},)"
    R"("description":{"type":"string"}},"required":["name","type","description"],)"
    R"("additionalProperties":false}})";

std::string responseSchema() {
    return std::string(R"({"type":"object","properties":{"reason":{"type":"string"},)") +
           R"("node_tables":{"type":"array","items":{"type":"object","properties":{)" +
           R"("name":{"type":"string"},"description":{"type":"string"},)" +
           R"("key":{"type":"string"},"properties":)" + PROPERTIES_SCHEMA +
           R"(,"seed_count":{"type":"integer"}},)" +
           R"("required":["name","description","key","properties","seed_count"],)" +
           R"("additionalProperties":false}},)" +
           R"("rel_tables":{"type":"array","items":{"type":"object","properties":{)" +
           R"("name":{"type":"string"},"from":{"type":"string"},"to":{"type":"string"},)" +
           R"("description":{"type":"string"},"properties":)" + PROPERTIES_SCHEMA +
           R"(,"expand_from":{"type":"string","enum":["from","to"]},)" +
           R"("expand_question":{"type":"string"},"max_per_node":{"type":"integer"}},)" +
           R"("required":["name","from","to","description","properties","expand_from",)" +
           R"("expand_question","max_per_node"],"additionalProperties":false}}},)" +
           R"("required":["reason","node_tables","rel_tables"],"additionalProperties":false})";
}

// ----------------------------------------------------------------------- from images
// CALL llm_build_graph(model, description, images := 'Table.property' [, samples := n]): the
// model designs the schema from the description and a few sample images, then one llm() question
// per image lists what it shows; every entity is linked to its image by IN_IMAGE.

constexpr const char* IMAGE_PLAN_VERSION = "llm_build_graph images v1";
constexpr uint64_t DEFAULT_SAMPLES = 4;
constexpr uint64_t MAX_SAMPLES = 16;
constexpr uint64_t MAX_IMAGE_NODE_TABLES = 8;
constexpr uint64_t MAX_IMAGE_REL_TABLES = 10;
constexpr const char* IN_IMAGE = "IN_IMAGE";

constexpr const char* IMAGE_SYSTEM_MESSAGE =
    "You design the schema of a property graph that a graph database will fill from a collection "
    "of images: for each image, a vision model lists the entities of each node table and the "
    "relationships of each relationship table that the image shows, and the database links every "
    "entity to the image it was seen in. The database is strict: every node belongs to exactly "
    "one node table, which has a fixed list of typed properties and a STRING primary key (the "
    "key); every relationship belongs to one relationship table that connects one FROM node table "
    "to one TO node table.\n"
    "Rules:\n"
    "- Use few tables: only what the description asks for, at most 8 node tables and 10 "
    "relationship tables. Do not add a table for the images themselves.\n"
    "- An entity belongs to one node table only. Do not make overlapping tables; keep a kind or a "
    "role as a property instead.\n"
    "- scope of a node table: \"global\" for named, identifiable entities that can appear in "
    "several images (a landmark, a brand, a famous person); the key is the full proper name, and "
    "the same entity in two images becomes one node. \"per_image\" for generic things (a man, a "
    "car, a tree); the key is a short name unique within one image, such as \"man 1\", and each "
    "image gets its own nodes.\n"
    "- Names: node tables in PascalCase (Person), relationship tables in UPPER_SNAKE_CASE "
    "(HOLDS), properties in snake_case (main_color); letters, digits and underscores only, "
    "starting with a letter. Do not use the names IN_IMAGE, source or target.\n"
    "- Property types: STRING, INT64, DOUBLE, BOOLEAN or STRING[]. The key is a STRING property "
    "and is listed among the properties. Add only properties that can be read off an image (a "
    "colour, a material, a count, a pose).\n"
    "- Relationship tables connect entities seen in the same image: how they are placed, what one "
    "does to the other, what belongs to what.\n"
    "- The description of a node table is a plural noun phrase saying what its entities are; the "
    "description of a relationship table says what it means, e.g. \"the person holds the "
    "object\".\n"
    "- reason: one or two sentences on the design.";

std::string imageResponseSchema() {
    return std::string(R"({"type":"object","properties":{"reason":{"type":"string"},)") +
           R"("node_tables":{"type":"array","items":{"type":"object","properties":{)" +
           R"("name":{"type":"string"},"description":{"type":"string"},)" +
           R"("key":{"type":"string"},"properties":)" + PROPERTIES_SCHEMA +
           R"(,"scope":{"type":"string","enum":["global","per_image"]}},)" +
           R"("required":["name","description","key","properties","scope"],)" +
           R"("additionalProperties":false}},)" +
           R"("rel_tables":{"type":"array","items":{"type":"object","properties":{)" +
           R"("name":{"type":"string"},"from":{"type":"string"},"to":{"type":"string"},)" +
           R"("description":{"type":"string"},"properties":)" + PROPERTIES_SCHEMA + R"(},)" +
           R"("required":["name","from","to","description","properties"],)" +
           R"("additionalProperties":false}}},)" +
           R"("required":["reason","node_tables","rel_tables"],"additionalProperties":false})";
}

constexpr const char* MOCK_IMAGE_DESIGN =
    R"({"reason":"mock image design","node_tables":[)"
    R"({"name":"Thing","description":"things in the image","key":"name","properties":[)"
    R"({"name":"name","type":"STRING","description":"short name"},)"
    R"({"name":"color","type":"STRING","description":"main colour"}],"scope":"per_image"},)"
    R"({"name":"Kind","description":"kinds of things","key":"name","properties":[)"
    R"({"name":"name","type":"STRING","description":"the kind"}],"scope":"global"}],)"
    R"("rel_tables":[{"name":"IS_A","from":"Thing","to":"Kind",)"
    R"("description":"the thing is of the kind","properties":[]}]})";

// The design the offline "mock" model returns, so that tests run without a provider.
constexpr const char* MOCK_DESIGN =
    R"({"reason":"mock design","node_tables":[)"
    R"({"name":"University","description":"universities","key":"name","properties":[)"
    R"({"name":"name","type":"STRING","description":"full name"},)"
    R"({"name":"city","type":"STRING","description":"city"}],"seed_count":3},)"
    R"({"name":"Professor","description":"professors","key":"name","properties":[)"
    R"({"name":"name","type":"STRING","description":"full name"},)"
    R"({"name":"field","type":"STRING","description":"research field"}],"seed_count":0}],)"
    R"("rel_tables":[{"name":"FACULTY_AT","from":"Professor","to":"University",)"
    R"("description":"the professor is on the faculty of the university","properties":[)"
    R"({"name":"since","type":"INT64","description":"year the professor joined"}],)"
    R"("expand_from":"to","expand_question":"Which professors work at this university?",)"
    R"("max_per_node":2}]})";

struct PropertySpec {
    std::string name;
    std::string type;
    std::string description;
};

struct NodeTableSpec {
    std::string name;
    std::string description;
    std::string key;
    std::vector<PropertySpec> properties; // the key first
    uint64_t seedCount = 0;
    // From images: keys are unique within one image only (scope "per_image").
    bool perImage = false;
};

struct RelTableSpec {
    std::string name;
    std::string from;
    std::string to;
    std::string description;
    std::vector<PropertySpec> properties;
    bool expandFromSource = true;
    std::string expandQuestion;
    uint64_t maxPerNode = 1;
};

struct GraphDesign {
    std::string reason;
    std::vector<NodeTableSpec> nodes;
    std::vector<RelTableSpec> rels;
};

struct PlanStep {
    std::string kind;
    std::string name;
    std::string statement;
};

struct GraphPlan {
    std::string reason;
    std::vector<PlanStep> steps;
};

// ------------------------------------------------------------------ reading the design

std::string lower(const std::string& text) {
    return StringUtils::getLower(text);
}

bool isIdentifier(const std::string& text) {
    if (text.empty() || text.size() > 64 || !std::isalpha(static_cast<unsigned char>(text[0]))) {
        return false;
    }
    return std::all_of(text.begin(), text.end(),
        [](char c) { return std::isalnum(static_cast<unsigned char>(c)) || c == '_'; });
}

[[noreturn]] void invalid(const std::string& message) {
    throw RuntimeException("llm_build_graph: the model's design cannot be used: " + message);
}

std::string getString(yyjson_val* object, const char* field) {
    auto value = yyjson_obj_get(object, field);
    return yyjson_is_str(value) ? std::string(yyjson_get_str(value)) : std::string();
}

int64_t getInteger(yyjson_val* object, const char* field) {
    auto value = yyjson_obj_get(object, field);
    if (yyjson_is_int(value)) {
        return yyjson_get_sint(value);
    }
    if (yyjson_is_num(value)) {
        return static_cast<int64_t>(yyjson_get_num(value));
    }
    return 0;
}

uint64_t clampCount(int64_t value, uint64_t low, uint64_t high) {
    return static_cast<uint64_t>(
        std::clamp<int64_t>(value, static_cast<int64_t>(low), static_cast<int64_t>(high)));
}

std::vector<PropertySpec> readProperties(yyjson_val* array, const std::string& table) {
    std::vector<PropertySpec> result;
    std::unordered_set<std::string> seen;
    if (!yyjson_is_arr(array)) {
        return result;
    }
    size_t idx = 0, max = 0;
    yyjson_val* item = nullptr;
    yyjson_arr_foreach(array, idx, max, item) {
        PropertySpec property{getString(item, "name"), StringUtils::getUpper(getString(item, "type")),
            getString(item, "description")};
        if (!isIdentifier(property.name)) {
            invalid(std::format("table {} has a property named '{}'.", table, property.name));
        }
        if (!seen.insert(lower(property.name)).second) {
            continue; // a repeated property
        }
        if (property.type != "STRING" && property.type != "INT64" && property.type != "DOUBLE" &&
            property.type != "BOOLEAN" && property.type != "STRING[]") {
            property.type = "STRING";
        }
        result.push_back(std::move(property));
    }
    return result;
}

GraphDesign readDesign(const std::string& reply, bool fromImages = false) {
    auto doc = llm::parseModelReply(reply);
    if (doc == nullptr) {
        invalid("the reply is not JSON.");
    }
    std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> guard{doc, yyjson_doc_free};
    auto root = yyjson_doc_get_root(doc);
    GraphDesign design;
    design.reason = getString(root, "reason");
    std::unordered_map<std::string, size_t> nodeIndex; // lower-case name -> position
    std::unordered_set<std::string> tableNames;
    size_t idx = 0, max = 0;
    yyjson_val* item = nullptr;
    yyjson_arr_foreach(yyjson_obj_get(root, "node_tables"), idx, max, item) {
        NodeTableSpec node;
        node.name = getString(item, "name");
        node.description = getString(item, "description");
        node.key = getString(item, "key");
        if (!isIdentifier(node.name)) {
            invalid(std::format("a node table is named '{}'.", node.name));
        }
        if (!tableNames.insert(lower(node.name)).second) {
            invalid(std::format("two tables are named {}.", node.name));
        }
        auto properties = readProperties(yyjson_obj_get(item, "properties"), node.name);
        if (!isIdentifier(node.key)) {
            invalid(std::format("node table {} has the key '{}'.", node.name, node.key));
        }
        // The key comes first and is a STRING.
        node.properties.push_back(PropertySpec{node.key, "STRING", "the name"});
        for (auto& property : properties) {
            if (lower(property.name) == lower(node.key)) {
                node.properties[0].name = property.name;
                node.properties[0].description = property.description;
                node.key = property.name;
            } else {
                node.properties.push_back(std::move(property));
            }
        }
        node.seedCount = clampCount(getInteger(item, "seed_count"), 0, MAX_SEED_COUNT);
        node.perImage = lower(getString(item, "scope")) == "per_image";
        nodeIndex.emplace(lower(node.name), design.nodes.size());
        design.nodes.push_back(std::move(node));
    }
    if (design.nodes.empty()) {
        invalid("it has no node table.");
    }
    const auto maxNodeTables = fromImages ? MAX_IMAGE_NODE_TABLES : MAX_NODE_TABLES;
    if (design.nodes.size() > maxNodeTables) {
        invalid(std::format("it has {} node tables, more than {}.", design.nodes.size(),
            maxNodeTables));
    }
    yyjson_arr_foreach(yyjson_obj_get(root, "rel_tables"), idx, max, item) {
        RelTableSpec rel;
        rel.name = getString(item, "name");
        rel.description = getString(item, "description");
        if (!isIdentifier(rel.name)) {
            invalid(std::format("a relationship table is named '{}'.", rel.name));
        }
        if (!tableNames.insert(lower(rel.name)).second) {
            invalid(std::format("two tables are named {}.", rel.name));
        }
        for (auto [field, target] : {std::pair{"from", &rel.from}, std::pair{"to", &rel.to}}) {
            auto name = getString(item, field);
            auto it = nodeIndex.find(lower(name));
            if (it == nodeIndex.end()) {
                invalid(std::format("relationship table {} connects '{}', which is not a node "
                                    "table.",
                    rel.name, name));
            }
            *target = design.nodes[it->second].name;
        }
        rel.properties = readProperties(yyjson_obj_get(item, "properties"), rel.name);
        if (fromImages) {
            // source and target name the endpoints in the per-image answer.
            std::erase_if(rel.properties, [](const PropertySpec& property) {
                return lower(property.name) == "source" || lower(property.name) == "target";
            });
        }
        rel.expandFromSource = lower(getString(item, "expand_from")) != "to";
        rel.expandQuestion = getString(item, "expand_question");
        if (rel.expandQuestion.empty()) {
            rel.expandQuestion = rel.description;
        }
        rel.maxPerNode = clampCount(getInteger(item, "max_per_node"), 1, MAX_PER_NODE);
        design.rels.push_back(std::move(rel));
    }
    const auto maxRelTables = fromImages ? MAX_IMAGE_REL_TABLES : MAX_REL_TABLES;
    if (design.rels.size() > maxRelTables) {
        invalid(std::format("it has {} relationship tables, more than {}.", design.rels.size(),
            maxRelTables));
    }
    if (fromImages && tableNames.contains(lower(IN_IMAGE))) {
        invalid(std::format("a table is named {}, which links entities to images.", IN_IMAGE));
    }
    return design;
}

// The order in which the relationship tables are expanded: a relationship is expanded once the
// table on its expand_from side has nodes, which adds nodes to the table on its other side.
std::vector<size_t> expansionOrder(const GraphDesign& design) {
    std::unordered_set<std::string> reached;
    for (auto& node : design.nodes) {
        if (node.seedCount > 0) {
            reached.insert(node.name);
        }
    }
    if (reached.empty()) {
        invalid("no node table has a seed_count, so nothing can be listed first.");
    }
    std::vector<size_t> order;
    std::vector<bool> scheduled(design.rels.size(), false);
    for (bool progress = true; progress;) {
        progress = false;
        for (auto i = 0u; i < design.rels.size(); ++i) {
            auto& rel = design.rels[i];
            auto& side = rel.expandFromSource ? rel.from : rel.to;
            auto& other = rel.expandFromSource ? rel.to : rel.from;
            if (!scheduled[i] && reached.contains(side)) {
                scheduled[i] = true;
                order.push_back(i);
                reached.insert(other);
                progress = true;
            }
        }
    }
    std::vector<std::string> missing;
    for (auto& node : design.nodes) {
        if (!reached.contains(node.name)) {
            missing.push_back(node.name);
        }
    }
    for (auto i = 0u; i < design.rels.size(); ++i) {
        if (!scheduled[i]) {
            missing.push_back(design.rels[i].name);
        }
    }
    if (!missing.empty()) {
        invalid(std::format("no seed table leads to {}.", StringUtils::join(missing, ", ")));
    }
    return order;
}

// ---------------------------------------------------------------- writing the statements

// Model and user text inside a prompt: no braces, which would read as placeholders, and one line.
std::string promptText(const std::string& text) {
    std::string result;
    result.reserve(text.size());
    for (auto c : text) {
        if (c == '{') {
            result += '(';
        } else if (c == '}') {
            result += ')';
        } else if (c == '\n' || c == '\r' || c == '\t') {
            result += ' ';
        } else {
            result += c;
        }
    }
    return result;
}

std::string cypherString(const std::string& text) {
    std::string result = "'";
    for (auto c : text) {
        if (c == '\\' || c == '\'') {
            result += '\\';
        }
        result += (c == '\n' || c == '\r') ? ' ' : c;
    }
    return result + "'";
}

std::string quoted(const std::string& identifier) {
    return "`" + identifier + "`";
}

std::string outputList(const std::vector<PropertySpec>& properties, size_t from) {
    std::vector<std::string> parts;
    for (auto i = from; i < properties.size(); ++i) {
        auto& property = properties[i];
        parts.push_back(std::format("{{{} {}}}", property.name, property.type) +
                        (property.description.empty() ?
                                "" :
                                " (" + promptText(property.description) + ")"));
    }
    return StringUtils::join(parts, ", ");
}

std::string tableDefinitions(const std::vector<PropertySpec>& properties) {
    std::vector<std::string> parts;
    for (auto& property : properties) {
        parts.push_back(quoted(property.name) + " " + property.type);
    }
    return StringUtils::join(parts, ", ");
}

// seeded: seed tables that already have nodes, which are not listed again (a second run of the same
// call fills in what the first left out; llm_generate keeps no answers, so listing again would add
// other spellings of the same entities).
GraphPlan makePlan(const GraphDesign& design, const std::string& model,
    const std::string& description, const std::unordered_set<std::string>& seeded) {
    GraphPlan plan;
    plan.reason = design.reason;
    auto order = expansionOrder(design);
    // Framed as general knowledge: asked "which ... are on the faculty of this university?" with
    // "give at most k", a model answered empty lists for every university (2026-11-15, Haiku 5.5).
    auto context = "We are building a knowledge graph from general knowledge. Context: " +
                   promptText(description) + ".";
    auto modelLiteral = cypherString(model);
    std::unordered_map<std::string, const NodeTableSpec*> nodes;
    for (auto& node : design.nodes) {
        nodes.emplace(node.name, &node);
    }
    for (auto& node : design.nodes) {
        plan.steps.push_back({"node_table", node.name,
            std::format("CREATE NODE TABLE IF NOT EXISTS {}({}, PRIMARY KEY({}));",
                quoted(node.name), tableDefinitions(node.properties), quoted(node.key))});
    }
    for (auto& rel : design.rels) {
        auto properties = tableDefinitions(rel.properties);
        plan.steps.push_back({"rel_table", rel.name,
            std::format("CREATE REL TABLE IF NOT EXISTS {}(FROM {} TO {}{});", quoted(rel.name),
                quoted(rel.from), quoted(rel.to), properties.empty() ? "" : ", " + properties)});
    }
    // Seed tables: one llm_generate each, with every property.
    for (auto& node : design.nodes) {
        if (node.seedCount == 0 || seeded.contains(node.name)) {
            continue;
        }
        auto prompt = std::format("{} List {} different {} (node table {}), the best known first. "
                                  "For each one give {}. Use full official names.",
            context, node.seedCount, promptText(node.description), node.name,
            outputList(node.properties, 0));
        std::vector<std::string> renames, sets;
        for (auto i = 0u; i < node.properties.size(); ++i) {
            renames.push_back(std::format("{} AS lbg_v{}", quoted(node.properties[i].name), i));
            if (i > 0) {
                sets.push_back(std::format("lbg_n.{} = lbg_v{}", quoted(node.properties[i].name), i));
            }
        }
        plan.steps.push_back({"seed", node.name,
            std::format("CALL llm_generate({}, {}) WITH {} WHERE lbg_v0 IS NOT NULL AND lbg_v0 <> "
                        "'' MERGE (lbg_n:{} {{{}: lbg_v0}}){};",
                modelLiteral, cypherString(prompt), StringUtils::join(renames, ", "),
                quoted(node.name), quoted(node.key),
                sets.empty() ? "" : " SET " + StringUtils::join(sets, ", "))});
    }
    // Relationships in expansion order: one question per node of the expand_from side.
    for (auto i : order) {
        auto& rel = design.rels[i];
        auto& side = *nodes.at(rel.expandFromSource ? rel.from : rel.to);
        auto& other = *nodes.at(rel.expandFromSource ? rel.to : rel.from);
        auto prompt = std::format("{} Entity: {{{{lbg_s.{}}}}} (one of the {}, node table {}). "
                                  "Question: {} List up to {} of them ({}, node table {}) by "
                                  "full official name, the best known first: "
                                  "{{lbg_names STRING[]}}",
            context, side.key, promptText(side.description), side.name,
            promptText(rel.expandQuestion), rel.maxPerNode, promptText(other.description),
            other.name);
        auto edge = rel.expandFromSource ?
                        std::format("(lbg_s)-[:{}]->(lbg_o)", quoted(rel.name)) :
                        std::format("(lbg_o)-[:{}]->(lbg_s)", quoted(rel.name));
        plan.steps.push_back({"expand", rel.name,
            std::format("MATCH (lbg_s:{}) UNWIND llm({}, {}) AS lbg_t WITH lbg_s, lbg_t WHERE "
                        "lbg_t IS NOT NULL AND lbg_t <> '' MERGE (lbg_o:{} {{{}: lbg_t}}) MERGE "
                        "{};",
                quoted(side.name), modelLiteral, cypherString(prompt), quoted(other.name),
                quoted(other.key), edge)});
    }
    // The properties the steps above left empty: nodes reached through a relationship.
    for (auto& node : design.nodes) {
        if (node.properties.size() < 2) {
            continue;
        }
        std::vector<std::string> empty, sets;
        for (auto i = 1u; i < node.properties.size(); ++i) {
            auto name = quoted(node.properties[i].name);
            empty.push_back(std::format("lbg_n.{} IS NULL", name));
            sets.push_back(node.properties.size() == 2 ?
                               std::format("lbg_n.{} = lbg_r", name) :
                               std::format("lbg_n.{} = lbg_r.{}", name, name));
        }
        auto prompt = std::format("{} Entity: {{{{lbg_n.{}}}}} (one of the {}, node table {}). Give {}.",
            context, node.key, promptText(node.description), node.name,
            outputList(node.properties, 1));
        plan.steps.push_back({"fill", node.name,
            std::format("MATCH (lbg_n:{}) WHERE {} WITH lbg_n, llm({}, {}) AS lbg_r SET {};",
                quoted(node.name), StringUtils::join(empty, " AND "), modelLiteral,
                cypherString(prompt), StringUtils::join(sets, ", "))});
    }
    for (auto& rel : design.rels) {
        if (rel.properties.empty()) {
            continue;
        }
        auto& from = *nodes.at(rel.from);
        auto& to = *nodes.at(rel.to);
        std::vector<std::string> empty, sets;
        for (auto& property : rel.properties) {
            auto name = quoted(property.name);
            empty.push_back(std::format("lbg_e.{} IS NULL", name));
            sets.push_back(rel.properties.size() == 1 ?
                               std::format("lbg_e.{} = lbg_r", name) :
                               std::format("lbg_e.{} = lbg_r.{}", name, name));
        }
        auto prompt = std::format("{} The {} {{{{lbg_a.{}}}}} and the {} {{{{lbg_b.{}}}}} are "
                                  "related ({}: {}). Give {}.",
            context, from.name, from.key, to.name, to.key, rel.name, promptText(rel.description),
            outputList(rel.properties, 0));
        plan.steps.push_back({"rel_fill", rel.name,
            std::format("MATCH (lbg_a:{})-[lbg_e:{}]->(lbg_b:{}) WHERE {} WITH lbg_a, lbg_e, "
                        "lbg_b, llm({}, {}) AS lbg_r SET {};",
                quoted(rel.from), quoted(rel.name), quoted(rel.to),
                StringUtils::join(empty, " AND "), modelLiteral, cypherString(prompt),
                StringUtils::join(sets, ", "))});
    }
    // What was built: the visible result of llm_build_graph. OPTIONAL MATCH keeps a row for an
    // empty table (with MATCH, the literal columns group an empty input into no row).
    std::vector<std::string> counts;
    for (auto& node : design.nodes) {
        counts.push_back(std::format("OPTIONAL MATCH (lbg_n:{}) RETURN {} AS table_name, "
                                     "'NODE' AS kind, count(lbg_n) AS num_rows",
            quoted(node.name), cypherString(node.name)));
    }
    for (auto& rel : design.rels) {
        counts.push_back(std::format("OPTIONAL MATCH ()-[lbg_e:{}]->() RETURN {} AS table_name, "
                                     "'REL' AS kind, count(lbg_e) AS num_rows",
            quoted(rel.name), cypherString(rel.name)));
    }
    plan.steps.push_back({"summary", "", StringUtils::join(counts, " UNION ALL ") + ";"});
    return plan;
}

// The images a graph is built from: a node table and its STRING (path, URL, data URI) or BLOB
// property.
struct ImageSource {
    std::string table;
    std::string property;
    std::string key; // the table's primary key
    bool isBlob = false;
    uint64_t samples = DEFAULT_SAMPLES;

    bool empty() const { return table.empty(); }
};

// A field of an output struct, e.g. "main_color STRING".
std::string structField(const PropertySpec& property) {
    return property.name + " " + property.type;
}

// What the fields mean, e.g. "`main_color`: the main colour", without braces (which would read as
// outputs).
std::string fieldNotes(const std::vector<PropertySpec>& properties, size_t from) {
    std::vector<std::string> parts;
    for (auto i = from; i < properties.size(); ++i) {
        parts.push_back("`" + properties[i].name + "`" +
                        (properties[i].description.empty() ?
                                "" :
                                ": " + promptText(properties[i].description)));
    }
    return StringUtils::join(parts, ", ");
}

// From images: tables, IN_IMAGE, then one statement per table that lists, for every image, what
// the image shows. All of them ask the same llm() question, so with the answer store (the
// default) each image is asked once; the later statements read the kept answers.
GraphPlan makeImagePlan(const GraphDesign& design, const std::string& model,
    const std::string& description, const ImageSource& images) {
    GraphPlan plan;
    plan.reason = design.reason;
    auto modelLiteral = cypherString(model);
    std::unordered_map<std::string, const NodeTableSpec*> nodes;
    for (auto& node : design.nodes) {
        nodes.emplace(node.name, &node);
        plan.steps.push_back({"node_table", node.name,
            std::format("CREATE NODE TABLE IF NOT EXISTS {}({}, PRIMARY KEY({}));",
                quoted(node.name), tableDefinitions(node.properties), quoted(node.key))});
    }
    for (auto& rel : design.rels) {
        auto properties = tableDefinitions(rel.properties);
        plan.steps.push_back({"rel_table", rel.name,
            std::format("CREATE REL TABLE IF NOT EXISTS {}(FROM {} TO {}{});", quoted(rel.name),
                quoted(rel.from), quoted(rel.to), properties.empty() ? "" : ", " + properties)});
    }
    std::vector<std::string> pairs;
    for (auto& node : design.nodes) {
        pairs.push_back(std::format("FROM {} TO {}", quoted(node.name), quoted(images.table)));
    }
    plan.steps.push_back({"rel_table", IN_IMAGE,
        std::format("CREATE REL TABLE IF NOT EXISTS {}({});", quoted(std::string(IN_IMAGE)),
            StringUtils::join(pairs, ", "))});
    // The question about one image: an output per table, a list of objects.
    std::string kinds;
    for (auto& node : design.nodes) {
        std::vector<std::string> fields;
        for (auto& property : node.properties) {
            fields.push_back(structField(property));
        }
        kinds += std::format(" {{{} STRUCT({})[]}}: {}, one object each; `{}` is {}{}.",
            node.name, StringUtils::join(fields, ", "), promptText(node.description), node.key,
            node.perImage ? "a short name unique within this image, such as 'man 1'" :
                            "the full proper name",
            node.properties.size() > 1 ? "; " + fieldNotes(node.properties, 1) : "");
    }
    for (auto& rel : design.rels) {
        std::vector<std::string> fields{"source STRING", "target STRING"};
        for (auto& property : rel.properties) {
            fields.push_back(structField(property));
        }
        kinds += std::format(" {{{} STRUCT({})[]}}: {} (`source` is the key of a {} and `target` "
                             "the key of a {}, both listed above){}.",
            rel.name, StringUtils::join(fields, ", "), promptText(rel.description), rel.from,
            rel.to, rel.properties.empty() ? "" : "; " + fieldNotes(rel.properties, 0));
    }
    // Framed as building a knowledge graph, as for the graph from a description.
    auto prompt = std::format(
        "We are building a knowledge graph from a collection of images. Context: {}. Image: "
        "{{{{lbg_img.{}, IMAGE}}}}. List what this image shows, by kind:{} Use the same key "
        "for the same entity everywhere in your answer. Leave a list empty when the image shows "
        "nothing of that kind.",
        promptText(description), images.property, kinds);
    const auto numOutputs = design.nodes.size() + design.rels.size();
    auto outputOf = [&](const std::string& name) {
        return numOutputs == 1 ? std::string("lbg_g") : "lbg_g." + quoted(name);
    };
    auto question = std::format("MATCH (lbg_img:{}) WITH lbg_img, llm({}, {}) AS lbg_g",
        quoted(images.table), modelLiteral, cypherString(prompt));
    // The key of an entity: per-image entities are prefixed with the image's key.
    auto keyOf = [&](const NodeTableSpec& node, const std::string& name) {
        return node.perImage ? std::format("concat(CAST(lbg_img.{} AS STRING), '/', {})",
                                   quoted(images.key), name) :
                               name;
    };
    // Entities are merged by key in one statement and linked to their images in another, with
    // CREATE where no link exists: in a statement that goes on after a node MERGE, Ladybug's
    // UNWIND_DEDUP optimization keeps one row per merged key, so an entity seen in several images
    // was linked to one of them only (2026-11-15; unwind_dedup_optimizer.cpp).
    for (auto& node : design.nodes) {
        std::vector<std::string> sets;
        for (auto i = 1u; i < node.properties.size(); ++i) {
            auto name = quoted(node.properties[i].name);
            sets.push_back(std::format("lbg_n.{} = coalesce(lbg_n.{}, lbg_e.{})", name, name, name));
        }
        auto key = std::format("lbg_e.{}", quoted(node.key));
        auto rows = std::format("{} UNWIND {} AS lbg_e WITH lbg_img, lbg_e WHERE {} IS NOT NULL AND "
                                "{} <> ''",
            question, outputOf(node.name), key, key);
        plan.steps.push_back({"extract", node.name,
            std::format("{} WITH lbg_e, {} AS lbg_k MERGE (lbg_n:{} {{{}: lbg_k}}){};", rows,
                keyOf(node, key), quoted(node.name), quoted(node.key),
                sets.empty() ? "" : " SET " + StringUtils::join(sets, ", "))});
        plan.steps.push_back({"link", node.name,
            std::format("{} WITH DISTINCT lbg_img, {} AS lbg_k MATCH (lbg_n:{}) WHERE lbg_n.{} = "
                        "lbg_k AND NOT EXISTS {{ MATCH (lbg_n)-[:{}]->(lbg_img) }} CREATE "
                        "(lbg_n)-[:{}]->(lbg_img);",
                rows, keyOf(node, key), quoted(node.name), quoted(node.key),
                quoted(std::string(IN_IMAGE)), quoted(std::string(IN_IMAGE)))});
    }
    // A relationship once per pair of entities (several images may show it), with the properties
    // of the first image that does.
    for (auto& rel : design.rels) {
        auto& from = *nodes.at(rel.from);
        auto& to = *nodes.at(rel.to);
        std::vector<std::string> properties;
        for (auto& property : rel.properties) {
            auto name = quoted(property.name);
            properties.push_back(std::format("{}: lbg_r.{}", name, name));
        }
        plan.steps.push_back({"extract", rel.name,
            std::format("{} UNWIND {} AS lbg_r WITH lbg_img, lbg_r WHERE lbg_r.source IS NOT NULL "
                        "AND lbg_r.target IS NOT NULL WITH lbg_r, {} AS lbg_ka, {} AS lbg_kb "
                        "WITH lbg_ka, lbg_kb, collect(lbg_r)[1] AS lbg_r "
                        "MATCH (lbg_a:{}) WHERE lbg_a.{} = lbg_ka MATCH (lbg_b:{}) WHERE "
                        "lbg_b.{} = lbg_kb AND NOT EXISTS {{ MATCH (lbg_a)-[:{}]->(lbg_b) }} "
                        "CREATE (lbg_a)-[:{}{}]->(lbg_b);",
                question, outputOf(rel.name), keyOf(from, "lbg_r.source"),
                keyOf(to, "lbg_r.target"), quoted(from.name), quoted(from.key), quoted(to.name),
                quoted(to.key), quoted(rel.name), quoted(rel.name),
                properties.empty() ? "" : " {" + StringUtils::join(properties, ", ") + "}")});
    }
    std::vector<std::string> counts;
    for (auto& node : design.nodes) {
        counts.push_back(std::format("OPTIONAL MATCH (lbg_n:{}) RETURN {} AS table_name, "
                                     "'NODE' AS kind, count(lbg_n) AS num_rows",
            quoted(node.name), cypherString(node.name)));
    }
    std::vector<std::string> relNames;
    for (auto& rel : design.rels) {
        relNames.push_back(rel.name);
    }
    relNames.emplace_back(IN_IMAGE);
    for (const std::string& relName : relNames) {
        counts.push_back(std::format("OPTIONAL MATCH ()-[lbg_e:`{}`]->() RETURN {} AS table_name, "
                                     "'REL' AS kind, count(lbg_e) AS num_rows",
            relName, cypherString(relName)));
    }
    plan.steps.push_back({"summary", "", StringUtils::join(counts, " UNION ALL ") + ";"});
    return plan;
}

// ------------------------------------------------------------------ asking for the design

struct BuildGraphBindData final : TableFuncBindData {
    std::string model;
    std::string description;
    llm::LlmModelConfig config;
    ImageSource images;

    BuildGraphBindData(binder::expression_vector columns, std::string model,
        std::string description, llm::LlmModelConfig config, ImageSource images)
        : TableFuncBindData{std::move(columns), 0 /* known once the model has answered */},
          model{std::move(model)}, description{std::move(description)},
          config{std::move(config)}, images{std::move(images)} {}

    std::unique_ptr<TableFuncBindData> copy() const override {
        return std::make_unique<BuildGraphBindData>(columns, model, description, config, images);
    }
};

// Up to images.samples images of the table, drawn at random (always the same draw), for the
// design question. Nodes whose image is NULL are skipped.
std::vector<llm::LlmImage> sampleImages(main::ClientContext& context, const ImageSource& images) {
    auto transaction = transaction::Transaction::Get(context);
    auto entry = catalog::Catalog::Get(context)->getTableCatalogEntry(transaction, images.table);
    binder::Binder binder(&context);
    auto node = binder.createQueryNode("lbg_img", {entry});
    auto property =
        binder.getExpressionBinder()->bindNodeOrRelPropertyExpression(*node, images.property);
    processor::NodeSampler sampler(&context, *node, {}, 0x1b9 /* fixed seed */);
    auto nodeIDs = sampler.next(std::min<uint64_t>(images.samples * 4, DEFAULT_VECTOR_CAPACITY));
    processor::NodePropertyReader reader(&context, *node, {property});
    ValueVector values(property->getDataType().copy(), storage::MemoryManager::Get(context));
    values.setState(std::make_shared<DataChunkState>());
    reader.read(nodeIDs, {&values});
    std::vector<llm::LlmImage> result;
    for (auto i = 0u; i < nodeIDs.size() && result.size() < images.samples; ++i) {
        if (values.isNull(i)) {
            continue;
        }
        if (images.isBlob) {
            result.push_back(llm::makeImage(values.getValue<blob_t>(i).value.getAsString(),
                "a BLOB image of " + images.table));
        } else {
            auto source = values.getValue<string_t>(i).getAsString();
            result.push_back(llm::makeImage(llm::readImageSource(source), "'" + source + "'"));
        }
    }
    if (result.empty()) {
        throw RuntimeException(std::format("llm_build_graph: {}.{} has no image to show the model.",
            images.table, images.property));
    }
    return result;
}

// The seed tables of the design that exist and have nodes.
std::unordered_set<std::string> seededTables(main::ClientContext& context, const GraphDesign& design) {
    std::unordered_set<std::string> result;
    auto transaction = transaction::Transaction::Get(context);
    auto catalog = catalog::Catalog::Get(context);
    for (auto& node : design.nodes) {
        if (node.seedCount == 0 || !catalog->containsTable(transaction, node.name)) {
            continue;
        }
        auto entry = catalog->getTableCatalogEntry(transaction, node.name);
        if (entry->getTableType() != TableType::NODE) {
            continue;
        }
        auto table = storage::StorageManager::Get(context)->getTable(entry->getTableID());
        if (table->getNumTotalRows(transaction) > 0) {
            result.insert(node.name);
        }
    }
    return result;
}

GraphPlan planFor(main::ClientContext& context, const GraphDesign& design,
    const BuildGraphBindData& bindData) {
    if (!bindData.images.empty()) {
        return makeImagePlan(design, bindData.model, bindData.description, bindData.images);
    }
    return makePlan(design, bindData.model, bindData.description, seededTables(context, design));
}

// The model's design for the description, from the answer store when it was asked before.
GraphPlan planGraph(main::ClientContext& context, const BuildGraphBindData& bindData) {
    if (StringUtils::getLower(bindData.description).find_first_not_of(" \t\n") ==
        std::string::npos) {
        throw RuntimeException("llm_build_graph: the description is empty.");
    }
    auto& config = bindData.config;
    const bool fromImages = !bindData.images.empty();
    // From images, the question also names the image property and the number of samples.
    auto questionPrefix =
        fromImages ? std::format("{}\n{}\n{}.{}\n{}", IMAGE_PLAN_VERSION, config.model,
                         bindData.images.table, bindData.images.property, bindData.images.samples) :
                     std::string(PLAN_VERSION) + "\n" + config.model;
    auto key = llm::LlmAnswerStore::makeKey(questionPrefix, bindData.description);
    std::shared_ptr<llm::LlmAnswerStore> store;
    if (context.getClientConfig()->llmPersistentCache) {
        store = context.getDatabase()->getLlmAnswerStore();
    }
    if (store != nullptr) {
        if (auto kept = store->get(key, context.getClientConfig()->llmAnswerMaxAge)) {
            return planFor(context, readDesign(*kept, fromImages), bindData);
        }
    }
    std::string reply;
    if (config.isMock()) {
        reply = fromImages ? MOCK_IMAGE_DESIGN : MOCK_DESIGN;
    } else if (fromImages) {
        auto samples = sampleImages(context, bindData.images);
        std::vector<std::pair<std::string, const llm::LlmImage*>> labelled;
        for (auto i = 0u; i < samples.size(); ++i) {
            labelled.emplace_back("[sample image " + std::to_string(i + 1) + "]", &samples[i]);
        }
        llm::LlmRuntime runtime(config, llm::LlmPromptTemplate::parse("design {answer STRING}"),
            llm::LlmTaskKind::ROW);
        reply = runtime.ask(IMAGE_SYSTEM_MESSAGE,
            std::format("Description of the graph to build: {}\nThe graph is filled from the "
                        "images of the node table {}, one image at a time. {} sample images of "
                        "the collection follow.",
                bindData.description, bindData.images.table, samples.size()),
            imageResponseSchema(), labelled);
    } else {
        llm::LlmRuntime runtime(config, llm::LlmPromptTemplate::parse("design {answer STRING}"),
            llm::LlmTaskKind::ROW);
        reply = runtime.ask(SYSTEM_MESSAGE,
            "Description of the graph to build: " + bindData.description, responseSchema());
    }
    auto plan = planFor(context, readDesign(reply, fromImages), bindData);
    if (store != nullptr) {
        // Kept as compact JSON on one line of the answer file.
        auto doc = llm::parseModelReply(reply);
        if (doc != nullptr) {
            size_t length = 0;
            char* json = yyjson_write(doc, 0, &length);
            if (json != nullptr) {
                store->put(llm::LlmAnswerStore::makeQuestionID(questionPrefix),
                    llm::LlmQuestionInfo{config.model,
                        fromImages ? "llm_build_graph: design a graph schema for images" :
                                     "llm_build_graph: design a graph schema"},
                    {{key, std::string(json, length)}});
                free(json); // NOLINT(cppcoreguidelines-no-malloc): yyjson allocates with malloc.
            }
            yyjson_doc_free(doc);
        }
    }
    return plan;
}

std::unique_ptr<BuildGraphBindData> bindBuildGraphData(const main::ClientContext* context,
    const TableFuncBindInput* input, binder::expression_vector columns) {
    auto model = input->getLiteralVal<std::string>(0);
    auto description = input->getLiteralVal<std::string>(1);
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-const-cast): macro lookup binds an expression.
    auto clientContext = const_cast<main::ClientContext*>(context);
    auto config =
        llm::resolveModelConfig(clientContext, input->binder->getExpressionBinder(), model);
    config.loadApiKey();
    // images := 'Table.property' and samples := n.
    ImageSource images;
    std::optional<uint64_t> samples;
    for (auto& [name, value] : input->optionalParams) {
        auto lowerName = StringUtils::getLower(name);
        if (lowerName == "images") {
            value.validateType(LogicalTypeID::STRING);
            auto spec = value.getValue<std::string>();
            auto dot = spec.find('.');
            if (dot == std::string::npos) {
                throw BinderException("llm_build_graph: images must name a node table and its "
                                      "image property, as in images := 'Photo.file'.");
            }
            images.table = spec.substr(0, dot);
            images.property = spec.substr(dot + 1);
        } else if (lowerName == "samples") {
            value.validateType(LogicalTypeID::INT64);
            auto n = value.getValue<int64_t>();
            if (n < 1 || n > static_cast<int64_t>(MAX_SAMPLES)) {
                throw BinderException(std::format(
                    "llm_build_graph: samples must be between 1 and {}.", MAX_SAMPLES));
            }
            samples = static_cast<uint64_t>(n);
        } else {
            throw BinderException(std::format(
                "llm_build_graph: unknown option {}; the options are images and samples.", name));
        }
    }
    if (samples.has_value() && images.empty()) {
        throw BinderException("llm_build_graph: samples needs images.");
    }
    if (!images.empty()) {
        auto transaction = transaction::Transaction::Get(*clientContext);
        auto catalog = catalog::Catalog::Get(*clientContext);
        if (!catalog->containsTable(transaction, images.table) ||
            catalog->getTableCatalogEntry(transaction, images.table)->getTableType() !=
                TableType::NODE) {
            throw BinderException(
                std::format("llm_build_graph: {} is not a node table.", images.table));
        }
        auto entry = catalog->getTableCatalogEntry(transaction, images.table)
                         ->ptrCast<catalog::NodeTableCatalogEntry>();
        if (!isIdentifier(images.property) || !entry->containsProperty(images.property)) {
            throw BinderException(std::format("llm_build_graph: {} has no property {}.",
                images.table, images.property));
        }
        auto typeID = entry->getProperty(images.property).getType().getLogicalTypeID();
        if (typeID != LogicalTypeID::STRING && typeID != LogicalTypeID::BLOB) {
            throw BinderException(std::format("llm_build_graph: {}.{} must be a STRING (a path, "
                                              "URL or data URI) or a BLOB.",
                images.table, images.property));
        }
        images.table = entry->getName();
        images.property = entry->getProperty(images.property).getName();
        images.key = entry->getPrimaryKeyName();
        images.isBlob = typeID == LogicalTypeID::BLOB;
        images.samples = samples.value_or(DEFAULT_SAMPLES);
    }
    return std::make_unique<BuildGraphBindData>(std::move(columns), std::move(model),
        std::move(description), std::move(config), std::move(images));
}

// --------------------------------------------------------------------- llm_build_graph

std::unique_ptr<TableFuncBindData> bindBuildGraph(const main::ClientContext* context,
    const TableFuncBindInput* input) {
    return bindBuildGraphData(context, input, binder::expression_vector{});
}

// The standalone call becomes the plan's statements; only the last one (the summary) is shown.
std::string rewriteBuildGraph(main::ClientContext& context, const TableFuncBindData& bindData) {
    auto plan = planGraph(context, *bindData.constPtrCast<BuildGraphBindData>());
    std::string query;
    for (auto& step : plan.steps) {
        query += step.statement + "\n";
    }
    return query;
}

// ---------------------------------------------------------------------- llm_graph_plan

struct GraphPlanSharedState final : SimpleTableFuncSharedState {
    GraphPlan plan;

    explicit GraphPlanSharedState(GraphPlan plan)
        : SimpleTableFuncSharedState{plan.steps.size() + 1}, plan{std::move(plan)} {}
};

std::unique_ptr<TableFuncBindData> bindGraphPlan(const main::ClientContext* context,
    const TableFuncBindInput* input) {
    std::vector<std::string> columnNames = {"step", "kind", "name", "statement"};
    std::vector<LogicalType> columnTypes;
    columnTypes.push_back(LogicalType::INT64());
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::STRING());
    columnTypes.push_back(LogicalType::STRING());
    columnNames = TableFunction::extractYieldVariables(columnNames, input->yieldVariables);
    auto columns = input->binder->createVariables(columnNames, columnTypes);
    return bindBuildGraphData(context, input, std::move(columns));
}

// The model is asked when the query runs, not when it is bound, so EXPLAIN costs nothing.
std::unique_ptr<TableFuncSharedState> initGraphPlanSharedState(
    const TableFuncInitSharedStateInput& input) {
    auto& bindData = *input.bindData->constPtrCast<BuildGraphBindData>();
    return std::make_unique<GraphPlanSharedState>(
        planGraph(*input.context->clientContext, bindData));
}

// Row 0 is the model's reason for the design; the steps follow.
offset_t graphPlanTableFunc(const TableFuncMorsel& morsel, const TableFuncInput& input,
    DataChunk& output) {
    auto& plan = input.sharedState->ptrCast<GraphPlanSharedState>()->plan;
    const auto numRows = morsel.endOffset - morsel.startOffset;
    for (auto i = 0u; i < numRows; ++i) {
        auto row = morsel.startOffset + i;
        PlanStep reason{"reason", "", plan.reason};
        auto& step = row == 0 ? reason : plan.steps[row - 1];
        output.getValueVectorMutable(0).setValue<int64_t>(i, static_cast<int64_t>(row));
        output.getValueVectorMutable(1).setValue(i, step.kind);
        output.getValueVectorMutable(2).setValue(i, step.name);
        output.getValueVectorMutable(3).setValue(i, step.statement);
    }
    return numRows;
}

} // namespace

function_set LlmBuildGraphFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<TableFunction>(name,
        std::vector{LogicalTypeID::STRING, LogicalTypeID::STRING});
    function->tableFunc = TableFunction::emptyTableFunc;
    function->bindFunc = bindBuildGraph;
    function->rewriteFunc = rewriteBuildGraph;
    function->initSharedStateFunc = TableFunction::initEmptySharedState;
    function->initLocalStateFunc = TableFunction::initEmptyLocalState;
    function->canParallelFunc = []() { return false; };
    function->isReadOnly = false;
    functionSet.push_back(std::move(function));
    return functionSet;
}

function_set LlmGraphPlanFunction::getFunctionSet() {
    function_set functionSet;
    auto function = std::make_unique<TableFunction>(name,
        std::vector{LogicalTypeID::STRING, LogicalTypeID::STRING});
    function->tableFunc = SimpleTableFunc::getTableFunc(graphPlanTableFunc);
    function->bindFunc = bindGraphPlan;
    function->initSharedStateFunc = initGraphPlanSharedState;
    function->initLocalStateFunc = TableFunction::initEmptyLocalState;
    functionSet.push_back(std::move(function));
    return functionSet;
}

} // namespace function
} // namespace lbug
