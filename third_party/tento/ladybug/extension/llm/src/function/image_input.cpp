#include "function/image_input.h"

#include <format>
#include <fstream>
#include <sstream>
#include <string_view>

#include "common/exception/runtime.h"
#include "httplib.h"

using namespace lbug::common;

namespace lbug {
namespace llm_extension {

static constexpr const char* functionName = "CREATE_IMAGE_EMBEDDING";

// The MIME type of the formats recognised by their first bytes, or "" for anything else (a text
// file, an HTML error page), which is refused here rather than sent. Whether the provider accepts
// a recognised format is its call.
static std::string imageMimeType(std::string_view bytes) {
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

static std::string checkImage(std::string_view bytes, const std::string& what) {
    if (bytes.empty()) {
        throw RuntimeException(std::format("{}: {} is empty.", functionName, what));
    }
    auto mimeType = imageMimeType(bytes);
    if (mimeType.empty()) {
        throw RuntimeException(std::format(
            "{}: {} is not a PNG, JPEG, GIF, BMP, WebP or TIFF image.", functionName, what));
    }
    return mimeType;
}

// The bytes that the first `numChars` characters of a base64 string encode (enough to check the
// format of a data URI without decoding all of it).
static std::string decodeBase64Prefix(std::string_view base64, size_t numChars) {
    static constexpr std::string_view alphabet =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string bytes;
    uint32_t bits = 0;
    int numBits = 0;
    for (auto i = 0u; i < base64.size() && i < numChars; ++i) {
        auto index = alphabet.find(base64[i]);
        if (index == std::string_view::npos) {
            break;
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
        throw RuntimeException(
            std::format("{}: could not open the image file '{}'.", functionName, path));
    }
    std::ostringstream buffer;
    buffer << in.rdbuf();
    return buffer.str();
}

static std::string download(const std::string& url) {
    auto hostEnd = url.find('/', url.find("://") + 3);
    httplib::Client client(url.substr(0, hostEnd));
    client.set_follow_location(true);
    client.set_connection_timeout(30);
    client.set_read_timeout(60);
    auto res = client.Get(hostEnd == std::string::npos ? "/" : url.substr(hostEnd));
    if (!res) {
        throw RuntimeException(std::format("{}: could not download '{}' ({}).", functionName, url,
            httplib::to_string(res.error())));
    }
    if (res->status != 200) {
        throw RuntimeException(std::format("{}: downloading '{}' returned HTTP {}.", functionName,
            url, res->status));
    }
    return res->body;
}

ImageInput imageFromBytes(const std::string& bytes, const std::string& what) {
    auto mimeType = checkImage(bytes, what);
    return ImageInput{httplib::detail::base64_encode(bytes), std::move(mimeType), ""};
}

ImageInput loadImage(const std::string& source) {
    if (source.starts_with("gs://")) {
        return ImageInput{"", "", source};
    }
    if (source.starts_with("data:")) {
        auto comma = source.find(',');
        if (comma == std::string::npos ||
            std::string_view(source).substr(0, comma).find(";base64") == std::string_view::npos) {
            throw RuntimeException(std::format(
                "{}: only base64 data URIs (data:<type>;base64,<data>) are supported.",
                functionName));
        }
        auto payload = source.substr(comma + 1);
        auto mimeType = checkImage(decodeBase64Prefix(payload, 16), "the data URI");
        return ImageInput{std::move(payload), std::move(mimeType), ""};
    }
    auto isURL = source.starts_with("http://") || source.starts_with("https://");
    return imageFromBytes(isURL ? download(source) : readFile(source), "'" + source + "'");
}

} // namespace llm_extension
} // namespace lbug
