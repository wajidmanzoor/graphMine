#include "function/llm/llm_image.h"

#include <format>
#include <fstream>
#include <sstream>

#include "common/exception/runtime.h"
#include "common/sha256.h"
#include "extension/extension.h"
#include "httplib.h"

using namespace lbug::common;

namespace lbug {
namespace function {
namespace llm {

std::string imageMimeType(std::string_view bytes) {
    auto startsWith = [&](std::string_view magic, size_t at = 0) {
        return bytes.size() >= at + magic.size() && bytes.substr(at, magic.size()) == magic;
    };
    if (startsWith("\x89PNG\r\n\x1a\n")) {
        return "image/png";
    }
    if (startsWith("\xFF\xD8\xFF")) {
        return "image/jpeg";
    }
    if (startsWith("GIF87a") || startsWith("GIF89a")) {
        return "image/gif";
    }
    if (startsWith("RIFF") && startsWith("WEBP", 8)) {
        return "image/webp";
    }
    if (startsWith("BM")) {
        return "image/bmp";
    }
    if (startsWith(std::string_view("II*\0", 4)) || startsWith(std::string_view("MM\0*", 4))) {
        return "image/tiff";
    }
    return "";
}

static std::string decodeBase64(std::string_view text) {
    static constexpr std::string_view alphabet =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string bytes;
    bytes.reserve(text.size() / 4 * 3);
    uint32_t bits = 0;
    int numBits = 0;
    for (auto c : text) {
        if (c == '=') {
            break;
        }
        if (c == '\n' || c == '\r' || c == ' ' || c == '\t') {
            continue;
        }
        auto index = alphabet.find(c);
        if (index == std::string_view::npos) {
            throw RuntimeException("llm: the data URI of an image input is not valid base64.");
        }
        bits = (bits << 6) | static_cast<uint32_t>(index);
        numBits += 6;
        if (numBits >= 8) {
            numBits -= 8;
            bytes.push_back(static_cast<char>((bits >> numBits) & 0xFF));
        }
    }
    return bytes;
}

static std::string readFile(const std::string& source) {
    auto path = source.starts_with("file://") ? source.substr(7) : source;
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        throw RuntimeException(std::format("llm: could not open the image file '{}'.", path));
    }
    std::ostringstream buffer;
    buffer << in.rdbuf();
    return buffer.str();
}

static std::string download(const std::string& url) {
    auto hostEnd = url.find('/', url.find("://") + 3);
    const bool isHttps = url.starts_with("https://");
#ifndef CPPHTTPLIB_OPENSSL_SUPPORT
    if (isHttps) {
        throw RuntimeException("llm: this build of Ladybug has no HTTPS support.");
    }
#endif
    httplib::Client client(url.substr(0, hostEnd));
#ifdef CPPHTTPLIB_OPENSSL_SUPPORT
    if (isHttps) {
        if (auto caCertPath = extension::ExtensionUtils::getCaCertPath()) {
            client.set_ca_cert_path(caCertPath->caCertFilePath, caCertPath->caCertDirPath);
        }
    }
#endif
    client.set_follow_location(true);
    client.set_connection_timeout(30, 0);
    client.set_read_timeout(60, 0);
    auto res = client.Get(hostEnd == std::string::npos ? "/" : url.substr(hostEnd));
    if (!res) {
        throw RuntimeException(std::format("llm: could not download the image '{}' ({}).", url,
            httplib::to_string(res.error())));
    }
    if (res->status != 200) {
        throw RuntimeException(
            std::format("llm: downloading the image '{}' returned HTTP {}.", url, res->status));
    }
    return res->body;
}

std::string readImageSource(const std::string& source) {
    if (source.starts_with("data:")) {
        auto comma = source.find(',');
        if (comma == std::string::npos ||
            std::string_view(source).substr(0, comma).find(";base64") == std::string_view::npos) {
            throw RuntimeException(
                "llm: only base64 data URIs (data:<type>;base64,<data>) can be image inputs.");
        }
        return decodeBase64(std::string_view(source).substr(comma + 1));
    }
    if (source.starts_with("http://") || source.starts_with("https://")) {
        return download(source);
    }
    return readFile(source);
}

LlmImage makeImage(const std::string& bytes, const std::string& what) {
    if (bytes.empty()) {
        throw RuntimeException(std::format("llm: the image {} is empty.", what));
    }
    auto mimeType = imageMimeType(bytes);
    if (mimeType.empty()) {
        throw RuntimeException(
            std::format("llm: {} is not a PNG, JPEG, GIF, BMP, WebP or TIFF image.", what));
    }
    return LlmImage{std::move(mimeType), httplib::detail::base64_encode(bytes)};
}

std::string imageHash(const std::string& bytes) {
    common::SHA256 sha;
    sha.addString(bytes);
    char hex[common::SHA256::SHA256_HASH_LENGTH_TEXT];
    sha.finishSHA256(hex);
    return "sha256:" + std::string(hex, 32);
}

static constexpr std::string_view IMAGE_PREFIX = R"({"image":")";
static constexpr std::string_view IMAGE_SUFFIX = R"("})";

std::string imageInputJson(const std::string& hash) {
    return std::string(IMAGE_PREFIX) + hash + std::string(IMAGE_SUFFIX);
}

std::optional<std::string> imageHashOf(const std::string& inputJson) {
    if (!inputJson.starts_with(IMAGE_PREFIX) || !inputJson.ends_with(IMAGE_SUFFIX) ||
        !std::string_view(inputJson).substr(IMAGE_PREFIX.size()).starts_with("sha256:")) {
        return std::nullopt;
    }
    return inputJson.substr(IMAGE_PREFIX.size(),
        inputJson.size() - IMAGE_PREFIX.size() - IMAGE_SUFFIX.size());
}

void LlmImages::add(const std::string& hash, LlmImage image) {
    sources.erase(hash);
    images.try_emplace(hash, std::move(image));
}

void LlmImages::addSource(const std::string& hash, const std::string& source) {
    if (!images.contains(hash)) {
        sources.try_emplace(hash, source);
    }
}

void LlmImages::load(const std::string& hash) {
    auto it = sources.find(hash);
    if (it == sources.end()) {
        return;
    }
    // The source was hashed earlier in the statement; if the file has changed since, the model
    // sees the new bytes under the old key.
    auto image = makeImage(readImageSource(it->second), "'" + it->second + "'");
    sources.erase(it);
    images.try_emplace(hash, std::move(image));
}

const LlmImage* LlmImages::get(const std::string& hash) const {
    auto it = images.find(hash);
    return it == images.end() ? nullptr : &it->second;
}

} // namespace llm
} // namespace function
} // namespace lbug
