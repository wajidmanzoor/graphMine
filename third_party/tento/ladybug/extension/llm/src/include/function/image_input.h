#pragma once

#include <string>

#include "providers/provider.h"

namespace lbug {
namespace llm_extension {

// Reads an image for CREATE_IMAGE_EMBEDDING. `source` is a local path (with or without file://),
// an http(s) URL, a gs:// URI (handed to the provider as is) or a base64 data URI. Throws a
// RuntimeException naming the source when it cannot be read or is not an image.
ImageInput loadImage(const std::string& source);

// An image given as its bytes (a BLOB value); `what` names it in error messages.
ImageInput imageFromBytes(const std::string& bytes, const std::string& what);

} // namespace llm_extension
} // namespace lbug
