#pragma once

#include <optional>

#include "common/exception/runtime.h"
#include "common/json.h"
#include "httplib.h"

namespace lbug {
namespace llm_extension {

// An image for CREATE_IMAGE_EMBEDDING: its bytes, base64-encoded, with their MIME type
// (image/png, ...), or a Cloud Storage URI (gs://...) that the provider reads itself. Either
// base64 or gcsUri is set.
struct ImageInput {
    std::string base64;
    std::string mimeType;
    std::string gcsUri;
};

class EmbeddingProvider {
public:
    static constexpr const char* referenceLbugDocs =
        "For more information, please refer to the official Lbug documentation: "
        "https://docs.ladybugdb.com/extensions/llm/\n";
    virtual ~EmbeddingProvider() = default;
    virtual std::string getClient() const = 0;
    virtual std::string getPath(const std::string& model) const = 0;
    virtual httplib::Headers getHeaders(const std::string& model,
        const JsonMutDoc& payload) const = 0;
    virtual JsonMutDoc getPayload(const std::string& model, const std::string& text) const = 0;
    virtual std::vector<float> parseResponse(const httplib::Result& res) const = 0;
    virtual void configure(const std::optional<uint64_t>& dimensions,
        const std::optional<std::string>& regionOrEndpoint) = 0;

    // Image input (CREATE_IMAGE_EMBEDDING). A provider that embeds images overrides all three.
    // A multimodal model puts the embeddings of its text input (CREATE_EMBEDDING) and of its image
    // input in one vector space, so text can search images. The payload may point into `image`,
    // which must outlive it.
    virtual bool supportsImages(const std::string& /*model*/) const { return false; }
    virtual JsonMutDoc getImagePayload(const std::string& /*model*/,
        const ImageInput& /*image*/) const {
        throw common::RuntimeException("This provider does not embed images.");
    }
    virtual std::vector<float> parseImageResponse(const httplib::Result& res) const {
        return parseResponse(res);
    }
};

} // namespace llm_extension
} // namespace lbug
