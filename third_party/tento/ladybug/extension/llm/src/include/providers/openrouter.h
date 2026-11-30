#pragma once

#include "common/copy_constructors.h"
#include "httplib.h"
#include "provider.h"

namespace lbug {
namespace llm_extension {

// OpenRouter's OpenAI-compatible embeddings API (POST <base>/embeddings), key OPENROUTER_API_KEY.
// Text and images; whether a model takes images is OpenRouter's to say (a text-only model answers
// 404 "No endpoints found that support image input").
class OpenRouterEmbedding final : public EmbeddingProvider {
public:
    OpenRouterEmbedding() = default;
    DELETE_COPY_DEFAULT_MOVE(OpenRouterEmbedding);
    ~OpenRouterEmbedding() override = default;
    static std::shared_ptr<EmbeddingProvider> getInstance();
    std::string getClient() const override;
    std::string getPath(const std::string& model) const override;
    httplib::Headers getHeaders(const std::string& model, const JsonMutDoc& payload) const override;
    JsonMutDoc getPayload(const std::string& model, const std::string& text) const override;
    std::vector<float> parseResponse(const httplib::Result& res) const override;
    // The optional string argument is a base URL replacing https://openrouter.ai/api/v1, e.g. a
    // local proxy that counts the requests.
    void configure(const std::optional<uint64_t>& dimensions,
        const std::optional<std::string>& endpoint) override;
    bool supportsImages(const std::string& model) const override;
    JsonMutDoc getImagePayload(const std::string& model, const ImageInput& image) const override;

private:
    std::optional<uint64_t> dimensions;
    std::string baseURL = "https://openrouter.ai/api/v1";
};

} // namespace llm_extension
} // namespace lbug
