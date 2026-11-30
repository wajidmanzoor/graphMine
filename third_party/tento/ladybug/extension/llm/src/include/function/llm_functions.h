#pragma once

#include "function/function.h"

namespace lbug {
namespace llm_extension {

struct CreateEmbedding {
    static constexpr const char* name = "CREATE_EMBEDDING";

    static function::function_set getFunctionSet();
};

// The embedding of an image, in the vector space a multimodal model shares with CREATE_EMBEDDING's
// text embeddings.
struct CreateImageEmbedding {
    static constexpr const char* name = "CREATE_IMAGE_EMBEDDING";

    static function::function_set getFunctionSet();
};

struct AIExtract {
    static constexpr const char* name = "AI_EXTRACT";

    static function::function_set getFunctionSet();
};

} // namespace llm_extension
} // namespace lbug
