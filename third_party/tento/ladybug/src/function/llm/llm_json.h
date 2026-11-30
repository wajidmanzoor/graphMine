#pragma once

#include <memory>
#include <string>

#include "common/types/types.h"
#include "common/types/value/value.h"
#include "yyjson.h"

// Internal JSON helpers shared by the llm function sources.
namespace lbug {
namespace function {
namespace llm {

std::string jsonQuote(const std::string& str);

// JSON-schema fragment and prompt wording for an output type.
std::string typeToJsonSchema(const common::LogicalType& type);
std::string typeToPromptName(const common::LogicalType& type);

// Converts a model-produced JSON value to a value of the requested type. Returns a null value of
// that type when the JSON cannot be interpreted as it.
std::unique_ptr<common::Value> jsonToValue(yyjson_val* val, const common::LogicalType& type);

// Parses the first JSON object (or array) found in a model reply, tolerating code fences and
// surrounding prose. Returns nullptr when nothing parses; the caller owns the document.
yyjson_doc* parseModelReply(const std::string& reply);

} // namespace llm
} // namespace function
} // namespace lbug
