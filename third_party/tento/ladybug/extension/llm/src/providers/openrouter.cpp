#include "providers/openrouter.h"

#include "common/exception/runtime.h"
#include "main/client_context.h"

using namespace lbug::common;

namespace lbug {
namespace llm_extension {

std::shared_ptr<EmbeddingProvider> OpenRouterEmbedding::getInstance() {
    return std::make_shared<OpenRouterEmbedding>();
}

// baseURL is scheme://host[:port][/path]; the client takes the first part, getPath the rest.
static size_t pathStart(const std::string& baseURL) {
    return baseURL.find('/', baseURL.find("://") + 3);
}

std::string OpenRouterEmbedding::getClient() const {
    return baseURL.substr(0, pathStart(baseURL));
}

std::string OpenRouterEmbedding::getPath(const std::string& /*model*/) const {
    auto start = pathStart(baseURL);
    return (start == std::string::npos ? "" : baseURL.substr(start)) + "/embeddings";
}

httplib::Headers OpenRouterEmbedding::getHeaders(const std::string& /*model*/,
    const JsonMutDoc& /*payload*/) const {
    static const std::string envVar = "OPENROUTER_API_KEY";
    auto key = main::ClientContext::getEnvVariable(envVar);
    if (key.empty()) {
        throw(RuntimeException("Could not read environmental variable: " + envVar + '\n' +
                               std::string(referenceLbugDocs)));
    }
    return httplib::Headers{{"Content-Type", "application/json"},
        {"Authorization", "Bearer " + key}, {"HTTP-Referer", "https://github.com/LadybugDB/ladybug"},
        {"X-Title", "Ladybug semantic operators"}};
}

static void addCommonFields(JsonMutDoc& doc, yyjson_mut_val* root, const std::string& model,
    const std::optional<uint64_t>& dimensions) {
    yyjson_mut_obj_add_strcpy(doc.doc_, root, "model", model.c_str());
    yyjson_mut_obj_add_str(doc.doc_, root, "encoding_format", "float");
    if (dimensions.has_value()) {
        yyjson_mut_obj_add_uint(doc.doc_, root, "dimensions", dimensions.value());
    }
}

JsonMutDoc OpenRouterEmbedding::getPayload(const std::string& model,
    const std::string& text) const {
    JsonMutDoc doc;
    auto root = doc.addRoot();
    addCommonFields(doc, root.val_, model, dimensions);
    yyjson_mut_obj_add_strcpy(doc.doc_, root.val_, "input", text.c_str());
    return doc;
}

bool OpenRouterEmbedding::supportsImages(const std::string& /*model*/) const {
    return true;
}

// {"input":[{"content":[{"type":"image_url","image_url":{"url":"data:<type>;base64,..."}}]}]}
JsonMutDoc OpenRouterEmbedding::getImagePayload(const std::string& model,
    const ImageInput& image) const {
    if (!image.gcsUri.empty()) {
        throw RuntimeException("CREATE_IMAGE_EMBEDDING: openrouter cannot read " + image.gcsUri +
                               "; give a local path, an http(s) URL, a data URI or the bytes.");
    }
    JsonMutDoc doc;
    auto root = doc.addRoot();
    addCommonFields(doc, root.val_, model, dimensions);
    auto input = yyjson_mut_obj_add_arr(doc.doc_, root.val_, "input");
    auto content = yyjson_mut_obj_add_arr(doc.doc_, yyjson_mut_arr_add_obj(doc.doc_, input),
        "content");
    auto part = yyjson_mut_arr_add_obj(doc.doc_, content);
    yyjson_mut_obj_add_str(doc.doc_, part, "type", "image_url");
    auto url = "data:" + image.mimeType + ";base64," + image.base64;
    yyjson_mut_obj_add_strncpy(doc.doc_, yyjson_mut_obj_add_obj(doc.doc_, part, "image_url"), "url",
        url.data(), url.size());
    return doc;
}

// {"data":[{"embedding":[...]}], ...}; an error can come back as {"error":{"message":...}}.
std::vector<float> OpenRouterEmbedding::parseResponse(const httplib::Result& res) const {
    auto doc = parseJson(res->body);
    auto root = doc.getRoot();
    auto embedding = root.getObjKey("data").getArr(0).getObjKey("embedding");
    if (!embedding.isArr()) {
        auto message = root.getObjKey("error").getObjKey("message");
        throw RuntimeException("OpenRouter returned no embedding: " +
                               (message.isStr() ? std::string(message.getStr()) :
                                                  res->body.substr(0, 500)));
    }
    std::vector<float> result;
    result.reserve(embedding.getArrSize());
    for (size_t i = 0; i < embedding.getArrSize(); i++) {
        result.push_back(static_cast<float>(yyjson_get_num(embedding.getArr(i).val_)));
    }
    return result;
}

void OpenRouterEmbedding::configure(const std::optional<uint64_t>& dimensions,
    const std::optional<std::string>& endpoint) {
    this->dimensions = dimensions;
    if (endpoint.has_value()) {
        auto url = endpoint.value();
        if (!url.starts_with("http://") && !url.starts_with("https://")) {
            throw RuntimeException(
                "openrouter: the endpoint must be an http(s) base URL such as "
                "https://openrouter.ai/api/v1, got '" +
                url + "'.");
        }
        while (url.ends_with('/')) {
            url.pop_back();
        }
        baseURL = std::move(url);
    }
}

} // namespace llm_extension
} // namespace lbug
