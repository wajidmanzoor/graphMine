#include <format>

#include "binder/binder.h"
#include "binder/expression/expression_util.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression_binder.h"
#include "common/exception/binder.h"
#include "function/rewrite_function.h"
#include "function/schema/vector_node_rel_functions.h"
#include "function/struct/vector_struct_functions.h"

using namespace lbug::common;
using namespace lbug::binder;

namespace lbug {
namespace function {

// The start (or end) node of a relationship pattern. The relationship of a recursive pattern's
// predicate, (r, n | WHERE ...), has no endpoints in the pattern: there start_node(r) and
// end_node(r) are the stored source and destination of each edge the search scans (G3).
static std::shared_ptr<Expression> getEndpoint(const RewriteFunctionBindInput& input, bool start) {
    auto& rel = input.arguments[0]->constCast<RelExpression>();
    if (rel.getSrcNode() == nullptr) {
        auto& mutableRel = input.arguments[0]->cast<RelExpression>();
        input.expressionBinder->getBinder()->bindScanEndpoints(mutableRel);
        return start ? rel.getScanSrcNode() : rel.getScanDstNode();
    }
    return start ? rel.getSrcNode() : rel.getDstNode();
}

static std::shared_ptr<Expression> startRewriteFunc(const RewriteFunctionBindInput& input) {
    DASSERT(input.arguments.size() == 1);
    auto param = input.arguments[0].get();
    if (ExpressionUtil::isRelPattern(*param)) {
        return getEndpoint(input, true /* start */);
    }
    auto extractKey = input.expressionBinder->createLiteralExpression(InternalKeyword::SRC);
    return input.expressionBinder->bindScalarFunctionExpression({input.arguments[0], extractKey},
        StructExtractFunctions::name);
}

function_set StartNodeFunction::getFunctionSet() {
    function_set set;
    auto function = std::make_unique<RewriteFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::REL}, startRewriteFunc);
    set.push_back(std::move(function));
    return set;
}

static std::shared_ptr<Expression> endRewriteFunc(const RewriteFunctionBindInput& input) {
    DASSERT(input.arguments.size() == 1);
    auto param = input.arguments[0].get();
    if (ExpressionUtil::isRelPattern(*param)) {
        return getEndpoint(input, false /* start */);
    }
    auto extractKey = input.expressionBinder->createLiteralExpression(InternalKeyword::DST);
    return input.expressionBinder->bindScalarFunctionExpression({input.arguments[0], extractKey},
        StructExtractFunctions::name);
}

function_set EndNodeFunction::getFunctionSet() {
    function_set set;
    auto function = std::make_unique<RewriteFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::REL}, endRewriteFunc);
    set.push_back(std::move(function));
    return set;
}

static std::shared_ptr<Expression> previousRewriteFunc(const RewriteFunctionBindInput& input) {
    DASSERT(input.arguments.size() == 1);
    auto& argument = input.arguments[0];
    // Only the relationship of a recursive pattern's predicate has no endpoints in the pattern.
    if (!ExpressionUtil::isRelPattern(*argument) ||
        argument->constCast<RelExpression>().getSrcNode() != nullptr) {
        throw BinderException(std::format("previous({}): the argument must be the relationship "
                                          "of a recursive pattern's predicate, as r in "
                                          "[e* 1..3 (r, n | WHERE ...)].",
            argument->toString()));
    }
    return input.expressionBinder->getBinder()->bindPreviousRel(argument->cast<RelExpression>());
}

function_set PreviousRelFunction::getFunctionSet() {
    function_set set;
    auto function = std::make_unique<RewriteFunction>(name,
        std::vector<LogicalTypeID>{LogicalTypeID::REL}, previousRewriteFunc);
    set.push_back(std::move(function));
    return set;
}

} // namespace function
} // namespace lbug
