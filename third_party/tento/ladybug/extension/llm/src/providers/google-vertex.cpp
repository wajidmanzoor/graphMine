#include "providers/google-vertex.h"

#include "common/exception/runtime.h"
#include "function/llm_functions.h"
#include "main/client_context.h"

using namespace lbug::common;

namespace lbug {
namespace llm_extension {

std::shared_ptr<EmbeddingProvider> GoogleVertexEmbedding::getInstance() {
    return std::make_shared<GoogleVertexEmbedding>();
}

std::string GoogleVertexEmbedding::getClient() const {
    return "https://aiplatform.googleapis.com";
}

std::string GoogleVertexEmbedding::getPath(const std::string& model) const {
    static const std::string envVar = "GOOGLE_CLOUD_PROJECT_ID";
    auto env_project_id = main::ClientContext::getEnvVariable(envVar);
    if (env_project_id.empty()) {
        throw(RuntimeException(
            "Could not get project id from: " + envVar + '\n' + std::string(referenceLbugDocs)));
    }
    return "/v1/projects/" + env_project_id + "/locations/" + region.value_or("") +
           "/publishers/google/models/" + model + ":predict";
}

httplib::Headers GoogleVertexEmbedding::getHeaders(const std::string& /*model*/,
    const JsonMutDoc& /*payload*/) const {
    static const std::string envVar = "GOOGLE_VERTEX_ACCESS_KEY";
    auto env_key = main::ClientContext::getEnvVariable(envVar);
    if (env_key.empty()) {
        throw(RuntimeException("Could not read environmental variable: " + envVar + '\n' +
                               std::string(referenceLbugDocs)));
    }
    return httplib::Headers{{"Content-Type", "application/json"},
        {"Authorization", "Bearer " + env_key}};
}

// multimodalembedding@001 and its successors embed text and images into one vector space; their
// requests and responses differ from the text-embedding models'.
static bool isMultimodalModel(const std::string& model) {
    return model.starts_with("multimodalembedding");
}

// {"instances":[{}]}, returning the instance object. (JsonMutValue::addArr appends to an array
// rather than adding one to an object, so it cannot build this; with it the request carried no
// instances and Vertex answered 400 "Empty instances.")
static yyjson_mut_val* addInstance(JsonMutDoc& doc, JsonMutValue& root) {
    auto instances = yyjson_mut_obj_add_arr(doc.doc_, root.val_, "instances");
    return yyjson_mut_arr_add_obj(doc.doc_, instances);
}

JsonMutDoc GoogleVertexEmbedding::getPayload(const std::string& model,
    const std::string& text) const {
    JsonMutDoc doc;
    auto root = doc.addRoot();
    auto instance = addInstance(doc, root);
    if (isMultimodalModel(model)) {
        yyjson_mut_obj_add_strcpy(doc.doc_, instance, "text", text.c_str());
        if (dimensions.has_value()) {
            auto paramsObj = root.addObj(doc.doc_, "parameters");
            paramsObj.addSint(doc.doc_, "dimension", dimensions.value());
        }
        return doc;
    }
    yyjson_mut_obj_add_strcpy(doc.doc_, instance, "content", text.c_str());
    yyjson_mut_obj_add_str(doc.doc_, instance, "task_type", "RETRIEVAL_DOCUMENT");
    if (dimensions.has_value()) {
        auto paramsObj = root.addObj(doc.doc_, "parameters");
        paramsObj.addSint(doc.doc_, "outputDimensionality", dimensions.value());
    }
    return doc;
}

bool GoogleVertexEmbedding::supportsImages(const std::string& model) const {
    return isMultimodalModel(model);
}

JsonMutDoc GoogleVertexEmbedding::getImagePayload(const std::string& /*model*/,
    const ImageInput& image) const {
    JsonMutDoc doc;
    auto root = doc.addRoot();
    auto imageObj = yyjson_mut_obj_add_obj(doc.doc_, addInstance(doc, root), "image");
    // Not copied: the base64 string can be megabytes, and the caller keeps `image` alive.
    if (image.gcsUri.empty()) {
        yyjson_mut_obj_add_str(doc.doc_, imageObj, "bytesBase64Encoded", image.base64.c_str());
    } else {
        yyjson_mut_obj_add_str(doc.doc_, imageObj, "gcsUri", image.gcsUri.c_str());
    }
    if (dimensions.has_value()) {
        auto paramsObj = root.addObj(doc.doc_, "parameters");
        paramsObj.addSint(doc.doc_, "dimension", dimensions.value());
    }
    return doc;
}

// Text models answer {"predictions":[{"embeddings":{"values":[...]}}]}, multimodal models
// {"predictions":[{"textEmbedding":[...]}]} or {"predictions":[{"imageEmbedding":[...]}]}.
std::vector<float> GoogleVertexEmbedding::parseResponse(const httplib::Result& res) const {
    auto doc = parseJson(res->body);
    auto root = doc.getRoot();
    auto predictionsArr = root.getObjKey("predictions");
    auto pred0 = predictionsArr.getArr(0);
    auto valuesArr = pred0.getObjKey("embeddings").getObjKey("values");
    if (!valuesArr.isArr()) {
        valuesArr = pred0.getObjKey("textEmbedding");
    }
    if (!valuesArr.isArr()) {
        valuesArr = pred0.getObjKey("imageEmbedding");
    }
    if (!valuesArr.isArr()) {
        throw RuntimeException("Unexpected response from Vertex AI: " + res->body.substr(0, 500));
    }
    std::vector<float> result;
    for (size_t i = 0; i < valuesArr.getArrSize(); i++) {
        // yyjson_get_num, not getReal: a number written without a fraction or exponent (say 1)
        // parses as an integer, and getReal returns 0.0 for integers.
        result.push_back(static_cast<float>(yyjson_get_num(valuesArr.getArr(i).val_)));
    }
    return result;
}

void GoogleVertexEmbedding::configure(const std::optional<uint64_t>& dimensions,
    const std::optional<std::string>& region) {
    if (!region.has_value()) {
        static const auto functionSignatures = CreateEmbedding::getFunctionSet();
        throw(functionSignatures[1]->signatureToString() + '\n' +
              functionSignatures[3]->signatureToString());
    }
    this->dimensions = dimensions;
    this->region = region;
}

} // namespace llm_extension
} // namespace lbug
