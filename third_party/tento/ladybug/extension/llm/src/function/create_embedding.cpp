#include <chrono>
#include <format>
#include <thread>

#include "binder/expression/expression_util.h"
#include "common/exception/binder.h"
#include "common/exception/connection.h"
#include "common/string_utils.h"
#include "common/types/blob.h"
#include "function/built_in_function_utils.h"
#include "function/image_input.h"
#include "function/llm_functions.h"
#include "function/scalar_function.h"
#include "httplib.h"
#include "main/client_context.h"
#include "providers/amazon-bedrock.h"
#include "providers/google-gemini.h"
#include "providers/google-vertex.h"
#include "providers/ollama.h"
#include "providers/open-ai.h"
#include "providers/openrouter.h"
#include "providers/provider.h"
#include "providers/voyage-ai.h"

using namespace lbug::common;
using namespace lbug::binder;
using namespace lbug::function;
using namespace lbug::catalog;
using namespace lbug::processor;

namespace lbug {
namespace llm_extension {

class EmbeddingProviderFactory {
public:
    static std::shared_ptr<EmbeddingProvider> getProvider(std::string& provider) {
        StringUtils::toLower(provider);
        static const std::unordered_map<std::string,
            std::function<std::shared_ptr<EmbeddingProvider>()>>
            providerInstanceMap = {{"openai", &OpenAIEmbedding::getInstance},
                // Accepted for backward compatibility.
                {"open-ai", &OpenAIEmbedding::getInstance},
                {"voyageai", &VoyageAIEmbedding::getInstance},
                // Accepted for backward compatibility.
                {"voyage-ai", &VoyageAIEmbedding::getInstance},
                {"google-vertex", &GoogleVertexEmbedding::getInstance},
                {"google-gemini", &GoogleGeminiEmbedding::getInstance},
                {"amazon-bedrock", &BedrockEmbedding::getInstance},
                {"ollama", &OllamaEmbedding::getInstance},
                {"openrouter", &OpenRouterEmbedding::getInstance}};
        auto providerInstanceIter = providerInstanceMap.find(provider);
        if (providerInstanceIter == providerInstanceMap.end()) {
            throw BinderException("Provider not found: " + provider + "\n" +
                                  std::string(EmbeddingProvider::referenceLbugDocs));
        }
        return providerInstanceIter->second();
    };
};

struct CreateEmbeddingBindData : public FunctionBindData {
    std::shared_ptr<EmbeddingProvider> provider;
    std::string model;

    CreateEmbeddingBindData(std::vector<common::LogicalType> paramTypes,
        common::LogicalType resultType, std::shared_ptr<EmbeddingProvider> provider,
        std::string model)
        : FunctionBindData{std::move(paramTypes), std::move(resultType)},
          provider{std::move(provider)}, model{std::move(model)} {}

    std::unique_ptr<FunctionBindData> copy() const override {
        return std::make_unique<CreateEmbeddingBindData>(common::LogicalType::copy(paramTypes),
            resultType.copy(), provider, model);
    }
};

static void execFunc(const std::vector<std::shared_ptr<common::ValueVector>>& parameters,
    const std::vector<common::SelectionVector*>& parameterSelVectors,
    common::ValueVector& result, common::SelectionVector* resultSelVector, void* dataPtr) {
    auto& bindData = ((FunctionBindData*)(dataPtr))->cast<CreateEmbeddingBindData>();
    auto& provider = bindData.provider;
    auto model = bindData.model;
    httplib::Client client(provider->getClient());
    client.set_connection_timeout(30);
    client.set_read_timeout(30);
    client.set_write_timeout(30);
    std::string path = provider->getPath(model);

    result.resetAuxiliaryBuffer();
    auto& input = *parameters[0];
    for (auto selectedPos = 0u; selectedPos < resultSelVector->getSelSize(); ++selectedPos) {
        // The input's own position: a flat input (one row per call, as in MATCH ... SET) is not
        // at position 0 of its vector. Upstream read position selectedPos, so every row of such
        // a statement got the first row's embedding.
        auto inputPos = (*parameterSelVectors[0])[input.state->isFlat() ? 0 : selectedPos];
        if (input.isNull(inputPos)) {
            result.setNull((*resultSelVector)[selectedPos], true);
            continue;
        }
        result.setNull((*resultSelVector)[selectedPos], false);
        auto text = input.getValue<string_t>(inputPos).getAsString();
        JsonMutDoc payload = provider->getPayload(model, text);
        httplib::Headers headers = provider->getHeaders(model, payload);
        auto res = client.Post(path, headers, payload.toString(), "application/json");
        if (!res) {
            throw ConnectionException("Request failed: Could not connect to server <" +
                                      provider->getClient() + "> \n" +
                                      std::string(EmbeddingProvider::referenceLbugDocs));
        } else if (res->status != 200) {
            throw ConnectionException("Request failed with status " + std::to_string(res->status) +
                                      "\n Body: " + res->body + "\n" +
                                      std::string(EmbeddingProvider::referenceLbugDocs));
        }
        auto embeddingVec = provider->parseResponse(res);
        auto pos = (*resultSelVector)[selectedPos];
        auto resultEntry = ListVector::addList(&result, embeddingVec.size());
        result.setValue(pos, resultEntry);
        auto resultDataVector = ListVector::getDataVector(&result);
        auto resultPos = resultEntry.offset;
        for (auto i = 0u; i < embeddingVec.size(); i++) {
            resultDataVector->copyFromValue(resultPos++, Value(embeddingVec[i]));
        }
    }
}

void validateValAsPositive(int64_t val) {
    if (val <= 0) {
        throw(BinderException(std::format("Dimensions should be greater than 0. Got: {}.\n{}", val,
            std::string(EmbeddingProvider::referenceLbugDocs))));
    }
}

static void throwArgumentMismatch(const ScalarBindFuncInput& input, const std::string& name,
    const function_set& functionSet) {
    std::string supportedArgs;
    for (const auto& signature : functionSet) {
        supportedArgs += signature->signatureToString() + '\n';
    }
    throw(BinderException(BuiltInFunctionsUtils::getFunctionMatchFailureMsg(name,
        ExpressionUtil::getDataTypes(input.arguments), supportedArgs)));
}

// What arguments 1 onwards name: the provider, the model, and the optional dimensions and region
// or endpoint. Shared by CREATE_EMBEDDING and CREATE_IMAGE_EMBEDDING.
struct EmbeddingTarget {
    std::shared_ptr<EmbeddingProvider> provider;
    std::string providerName;
    std::string modelName;
    std::optional<uint64_t> dimensions;
    std::optional<std::string> regionOrEndpoint;
};

static EmbeddingTarget bindTarget(const ScalarBindFuncInput& input) {
    EmbeddingTarget target;
    auto clientContext = input.context;
    auto providerNameExpr = ExpressionUtil::applyImplicitCastingIfNecessary(input.context,
        input.arguments[1], LogicalType::STRING());
    target.providerName = ExpressionUtil::evaluateLiteral<std::string>(clientContext,
        providerNameExpr, LogicalType::STRING());
    target.provider = EmbeddingProviderFactory::getProvider(target.providerName);
    auto modelNameExpr = ExpressionUtil::applyImplicitCastingIfNecessary(input.context,
        input.arguments[2], LogicalType::STRING());
    target.modelName = ExpressionUtil::evaluateLiteral<std::string>(clientContext, modelNameExpr,
        LogicalType::STRING());
    if (input.arguments.size() == 5) {
        auto numConfigExpr = ExpressionUtil::applyImplicitCastingIfNecessary(input.context,
            input.arguments[3], LogicalType::INT64());
        target.dimensions = ExpressionUtil::evaluateLiteral<int64_t>(clientContext, numConfigExpr,
            LogicalType::INT64(), validateValAsPositive);
        auto stringConfigExpr = ExpressionUtil::applyImplicitCastingIfNecessary(input.context,
            input.arguments[4], LogicalType::STRING());
        target.regionOrEndpoint = ExpressionUtil::evaluateLiteral<std::string>(clientContext,
            stringConfigExpr, LogicalType::STRING());
    } else if (input.arguments.size() == 4) {
        if (input.arguments[3]->dataType == LogicalType(LogicalTypeID::STRING)) {
            auto stringConfigExpr = ExpressionUtil::applyImplicitCastingIfNecessary(input.context,
                input.arguments[3], LogicalType::STRING());
            target.regionOrEndpoint = ExpressionUtil::evaluateLiteral<std::string>(clientContext,
                stringConfigExpr, LogicalType::STRING());
        } else {
            auto numConfigExpr = ExpressionUtil::applyImplicitCastingIfNecessary(input.context,
                input.arguments[3], LogicalType::INT64());
            target.dimensions = ExpressionUtil::evaluateLiteral<int64_t>(clientContext,
                numConfigExpr, LogicalType::INT64(), validateValAsPositive);
        }
    }
    if (target.regionOrEndpoint.has_value()) {
        StringUtils::toLower(target.regionOrEndpoint.value());
    }
    return target;
}

static void configureProvider(EmbeddingTarget& target, const ScalarBindFuncInput& input,
    const std::string& functionName) {
    try {
        target.provider->configure(target.dimensions, target.regionOrEndpoint);
    } catch (const std::string& supportedInputs) {
        // Providers list CREATE_EMBEDDING's signatures; name the function that was called.
        auto supported = supportedInputs;
        StringUtils::replaceAll(supported, CreateEmbedding::name, functionName);
        throw(BinderException(
            StringUtils::rtrimNewlines(BuiltInFunctionsUtils::getFunctionMatchFailureMsg(
                functionName + " for " + target.providerName,
                ExpressionUtil::getDataTypes(input.arguments), supported)) +
            '\n' + EmbeddingProvider::referenceLbugDocs));
    }
}

static std::unique_ptr<FunctionBindData> bindFunc(const ScalarBindFuncInput& input) {
    if (input.arguments[0]->getDataType() != LogicalType::STRING()) {
        static const auto fcnSet = CreateEmbedding::getFunctionSet();
        throwArgumentMismatch(input, CreateEmbedding::name, fcnSet);
    }
    auto target = bindTarget(input);
    configureProvider(target, input, CreateEmbedding::name);
    return std::make_unique<CreateEmbeddingBindData>(ExpressionUtil::getDataTypes(input.arguments),
        LogicalType::LIST(LogicalType(LogicalTypeID::FLOAT)), std::move(target.provider),
        std::move(target.modelName));
}

// The first argument of each signature, then the optional ones.
static void addSignatures(function_set& functionSet, const char* name,
    const std::vector<LogicalTypeID>& inputTypes, scalar_func_exec_t execFunc,
    scalar_bind_func bindFunc) {
    static const std::vector<std::vector<LogicalTypeID>> optionalArgs = {{},
        // Region/Endpoint
        {LogicalTypeID::STRING},
        // Dimensions
        {LogicalTypeID::INT64},
        // Dimensions, Region/Endpoint
        {LogicalTypeID::INT64, LogicalTypeID::STRING}};
    for (auto inputType : inputTypes) {
        for (auto& optional : optionalArgs) {
            std::vector<LogicalTypeID> parameterTypes{inputType, LogicalTypeID::STRING,
                LogicalTypeID::STRING};
            parameterTypes.insert(parameterTypes.end(), optional.begin(), optional.end());
            auto function = std::make_unique<ScalarFunction>(name, std::move(parameterTypes),
                LogicalTypeID::LIST, execFunc);
            function->bindFunc = bindFunc;
            functionSet.push_back(std::move(function));
        }
    }
}

function_set CreateEmbedding::getFunctionSet() {
    // Prompt, Provider, Model [, Dimensions] [, Region/Endpoint] -> Vector Embedding. The order
    // matters: providers name signatures by their index in their error messages.
    function_set functionSet;
    addSignatures(functionSet, name, {LogicalTypeID::STRING}, execFunc, bindFunc);
    return functionSet;
}

// CREATE_IMAGE_EMBEDDING

// Requests refused for load (429) or failing on the provider's side (5xx), and requests that got
// no answer, are sent again after 1, 2, 4 and 8 seconds.
static constexpr uint32_t maxImageAttempts = 5;

static bool shouldRetry(const httplib::Result& res) {
    return !res || res->status == 429 || res->status >= 500;
}

static void execImageFunc(const std::vector<std::shared_ptr<ValueVector>>& parameters,
    const std::vector<SelectionVector*>& parameterSelVectors, ValueVector& result,
    SelectionVector* resultSelVector, void* dataPtr) {
    auto& bindData = ((FunctionBindData*)(dataPtr))->cast<CreateEmbeddingBindData>();
    auto& provider = bindData.provider;
    httplib::Client client(provider->getClient());
    client.set_connection_timeout(30);
    client.set_read_timeout(60);
    client.set_write_timeout(60);
    const auto path = provider->getPath(bindData.model);
    auto& input = *parameters[0];
    const bool isBlob = input.dataType.getLogicalTypeID() == LogicalTypeID::BLOB;
    result.resetAuxiliaryBuffer();
    for (sel_t i = 0; i < resultSelVector->getSelSize(); ++i) {
        auto resultPos = (*resultSelVector)[i];
        auto inputPos = (*parameterSelVectors[0])[input.state->isFlat() ? 0 : i];
        if (input.isNull(inputPos)) {
            result.setNull(resultPos, true);
            continue;
        }
        result.setNull(resultPos, false);
        // The payload may point into `image`, so it is declared first.
        auto image = isBlob ?
                         imageFromBytes(input.getValue<blob_t>(inputPos).value.getAsString(),
                             "the BLOB value") :
                         loadImage(input.getValue<string_t>(inputPos).getAsString());
        auto payload = provider->getImagePayload(bindData.model, image);
        auto headers = provider->getHeaders(bindData.model, payload);
        const auto body = payload.toString();
        auto res = client.Post(path, headers, body, "application/json");
        for (uint32_t attempt = 1; attempt < maxImageAttempts && shouldRetry(res); ++attempt) {
            std::this_thread::sleep_for(std::chrono::seconds(1u << (attempt - 1)));
            res = client.Post(path, headers, body, "application/json");
        }
        if (!res) {
            throw ConnectionException(std::format("{}: could not connect to <{}> ({}).\n{}",
                CreateImageEmbedding::name, provider->getClient(), httplib::to_string(res.error()),
                EmbeddingProvider::referenceLbugDocs));
        }
        if (res->status != 200) {
            throw ConnectionException(std::format("{}: request failed with status {}\n Body: {}\n{}",
                CreateImageEmbedding::name, res->status, res->body,
                EmbeddingProvider::referenceLbugDocs));
        }
        auto embedding = provider->parseImageResponse(res);
        auto entry = ListVector::addList(&result, embedding.size());
        result.setValue(resultPos, entry);
        auto dataVector = ListVector::getDataVector(&result);
        for (auto j = 0u; j < embedding.size(); ++j) {
            dataVector->setValue<float>(entry.offset + j, embedding[j]);
        }
    }
}

static std::unique_ptr<FunctionBindData> bindImageFunc(const ScalarBindFuncInput& input) {
    auto inputType = input.arguments[0]->getDataType().getLogicalTypeID();
    if (inputType != LogicalTypeID::STRING && inputType != LogicalTypeID::BLOB) {
        static const auto fcnSet = CreateImageEmbedding::getFunctionSet();
        throwArgumentMismatch(input, CreateImageEmbedding::name, fcnSet);
    }
    auto target = bindTarget(input);
    if (!target.provider->supportsImages(target.modelName)) {
        throw BinderException(std::format(
            "{}: provider '{}' with model '{}' does not embed images. Use 'openrouter' with a "
            "model that takes images (e.g. 'google/gemini-embedding-2') or 'google-vertex' with "
            "'multimodalembedding@001'.\n{}",
            CreateImageEmbedding::name, target.providerName, target.modelName,
            EmbeddingProvider::referenceLbugDocs));
    }
    configureProvider(target, input, CreateImageEmbedding::name);
    return std::make_unique<CreateEmbeddingBindData>(ExpressionUtil::getDataTypes(input.arguments),
        LogicalType::LIST(LogicalType(LogicalTypeID::FLOAT)), std::move(target.provider),
        std::move(target.modelName));
}

function_set CreateImageEmbedding::getFunctionSet() {
    // Image (a path, an http(s) URL, a gs:// URI or a data URI; or the bytes as a BLOB), Provider,
    // Model [, Dimensions] [, Region/Endpoint] -> Vector Embedding
    function_set functionSet;
    addSignatures(functionSet, name, {LogicalTypeID::STRING, LogicalTypeID::BLOB}, execImageFunc,
        bindImageFunc);
    return functionSet;
}

} // namespace llm_extension
} // namespace lbug
