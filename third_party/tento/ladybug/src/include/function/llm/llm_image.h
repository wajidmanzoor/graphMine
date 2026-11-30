#pragma once

#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>

namespace lbug {
namespace function {
namespace llm {

// An image input of llm(), {{x, IMAGE}}: the MIME type and the base64 encoding of its bytes, as an
// image part of a chat-completions request carries them (a data URI).
struct LlmImage {
    std::string mimeType;
    std::string base64;
};

// The MIME type of the formats recognised by their first bytes (PNG, JPEG, GIF, WebP, BMP, TIFF),
// or "" for anything else (a text file, an HTML error page).
std::string imageMimeType(std::string_view bytes);

// The bytes of an image source: a local path (optionally file://), an http(s) URL, which is
// downloaded, or a base64 data URI. Throws when the source cannot be read.
std::string readImageSource(const std::string& source);

// The image of the given bytes; throws when they are not an image of a recognised format. `what`
// names the source in the message.
LlmImage makeImage(const std::string& bytes, const std::string& what);

// "sha256:" and the first 128 bits of the SHA-256 of the bytes, in hex.
std::string imageHash(const std::string& bytes);

// The serialized form of an image input in a row: {"image":"sha256:..."}. Caches and the answer
// store key rows by it, so an image is known by its bytes, not by its path.
std::string imageInputJson(const std::string& hash);
// The hash of a serialized image input, or nothing for any other input.
std::optional<std::string> imageHashOf(const std::string& inputJson);

// The images of the rows one resolve() call receives, by hash. An image the expression has already
// hashed (LlmRuntime::imageInput) is known only by its source until load() reads it, which
// resolve() does for the rows it sends to the model.
class LlmImages {
public:
    void add(const std::string& hash, LlmImage image);
    void addSource(const std::string& hash, const std::string& source);
    // Reads the image of the hash if it is known only by its source.
    void load(const std::string& hash);
    // nullptr if the hash is unknown or not loaded.
    const LlmImage* get(const std::string& hash) const;

private:
    std::unordered_map<std::string, LlmImage> images;
    std::unordered_map<std::string, std::string> sources;
};

} // namespace llm
} // namespace function
} // namespace lbug
