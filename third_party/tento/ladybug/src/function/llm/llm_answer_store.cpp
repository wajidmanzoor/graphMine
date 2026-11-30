#include "function/llm/llm_answer_store.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <cerrno>
#include "common/exception/runtime.h"
#include "function/llm/graphmine_contract.h"

#include "common/sha256.h"
#include "llm_json.h"
#include "yyjson.h"

#ifndef _WIN32
#include <fcntl.h>
#include <unistd.h>
#endif

using namespace lbug::common;

namespace lbug {
namespace function {
namespace llm {

static constexpr const char* VERSION_LINE = "lbug-llm-answers 2";
static constexpr const char* VERSION_1_LINE = "lbug-llm-answers 1";
// Hex digits of a key (the first 128 bits of the SHA-256) and of a question id (64 bits).
static constexpr size_t KEY_LENGTH = 32;
static constexpr size_t QUESTION_ID_LENGTH = 16;

static std::string sha256Hex(const std::string& prefix, const std::string& inputs) {
    SHA256 sha;
    sha.addString(prefix);
    sha.addString(std::string(1, '\0'));
    sha.addString(inputs);
    // finishSHA256 writes the hash as hex text.
    char hex[SHA256::SHA256_HASH_LENGTH_TEXT];
    sha.finishSHA256(hex);
    return std::string(hex, SHA256::SHA256_HASH_LENGTH_TEXT);
}

static bool isHex(const std::string& text, size_t length) {
    return text.size() == length && std::all_of(text.begin(), text.end(), [](char c) {
        return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f');
    });
}

static std::vector<std::string> splitTabs(const std::string& line, size_t maxParts) {
    std::vector<std::string> parts;
    size_t start = 0;
    while (parts.size() + 1 < maxParts) {
        auto tab = line.find('\t', start);
        if (tab == std::string::npos) {
            break;
        }
        parts.push_back(line.substr(start, tab - start));
        start = tab + 1;
    }
    parts.push_back(line.substr(start));
    return parts;
}

static std::string questionLine(const std::string& questionID, const LlmQuestionInfo& question) {
    return std::string("Q\t") + questionID + "\t{\"model\":" + jsonQuote(question.model) +
           ",\"instruction\":" + jsonQuote(question.instruction) + "}\n";
}

LlmAnswerStore::LlmAnswerStore(std::string path, bool readOnly)
    : path{std::move(path)}, readOnly{readOnly} {}

std::string LlmAnswerStore::makeKey(const std::string& questionPrefix, const std::string& inputs) {
    return sha256Hex(questionPrefix, inputs).substr(0, KEY_LENGTH);
}

std::string LlmAnswerStore::makeQuestionID(const std::string& questionPrefix) {
    return sha256Hex(questionPrefix, "").substr(0, QUESTION_ID_LENGTH);
}

uint64_t LlmAnswerStore::now() {
    return static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::seconds>(
        std::chrono::system_clock::now().time_since_epoch())
                                     .count());
}

void LlmAnswerStore::addAnswerLine(const std::string& line) {
    auto parts = splitTabs(line, 4);
    if (!isHex(parts[0], KEY_LENGTH)) {
        return;
    }
    if (parts.size() == 4 && !parts[1].empty() &&
        std::all_of(parts[1].begin(), parts[1].end(), [](char c) { return c >= '0' && c <= '9'; }) &&
        isHex(parts[2], QUESTION_ID_LENGTH)) {
        answers[parts[0]] = Answer{parts[3], std::stoull(parts[1]), parts[2]};
    } else {
        // Version 1: key and answer only.
        answers[parts[0]] = Answer{line.substr(KEY_LENGTH + 1), 0, ""};
    }
    numAnswerLines++;
}

void LlmAnswerStore::loadIfNeeded() {
    if (loaded) {
        return;
    }
    loaded = true;
    if (path.empty()) {
        return;
    }
    std::ifstream file(path);
    if (!file.is_open()) {
        return;
    }
    std::string line;
    if (!std::getline(file, line) || (line != VERSION_LINE && line != VERSION_1_LINE)) {
        // Not a file this version wrote; leave it alone.
        return;
    }
    while (std::getline(file, line)) {
        // A line cut short by a process that stopped while writing does not have the shape of
        // either kind of line and is skipped.
        if (line.size() > 2 && line[0] == 'Q' && line[1] == '\t') {
            auto parts = splitTabs(line, 3);
            if (parts.size() != 3 || !isHex(parts[1], QUESTION_ID_LENGTH)) {
                continue;
            }
            auto doc = yyjson_read(parts[2].c_str(), parts[2].size(), 0);
            if (doc == nullptr) {
                continue;
            }
            auto root = yyjson_doc_get_root(doc);
            auto model = yyjson_obj_get(root, "model");
            auto instruction = yyjson_obj_get(root, "instruction");
            questions[parts[1]] =
                LlmQuestionInfo{yyjson_is_str(model) ? yyjson_get_str(model) : "",
                    yyjson_is_str(instruction) ? yyjson_get_str(instruction) : ""};
            questionsInFile.insert(parts[1]);
            yyjson_doc_free(doc);
            continue;
        }
        if (line.size() > KEY_LENGTH + 1 && line[KEY_LENGTH] == '\t') {
            addAnswerLine(line);
        }
    }
}

std::optional<std::string> LlmAnswerStore::get(const std::string& key, uint64_t maxAgeSeconds) {
    std::unique_lock lck{mtx};
    loadIfNeeded();
    if (const auto* reuse = std::getenv("GRAPHMINE_TENTO_REUSE");
        reuse != nullptr && std::string(reuse) == "0") { return std::nullopt; }
    auto it = answers.find(key);
    if (it == answers.end()) {
        return std::nullopt;
    }
    // An answer of unknown age (version 1) counts as too old when there is a limit.
    if (maxAgeSeconds > 0 && (it->second.time == 0 || it->second.time + maxAgeSeconds < now())) {
        return std::nullopt;
    }
    return it->second.answer;
}

void LlmAnswerStore::put(const std::string& questionID, const LlmQuestionInfo& question,
    const std::vector<std::pair<std::string, std::string>>& newAnswers) {
    if (newAnswers.empty()) {
        return;
    }
    std::unique_lock lck{mtx};
    loadIfNeeded();
    questions[questionID] = question;
    const auto time = now();
    std::string text;
    if (!questionsInFile.contains(questionID)) {
        text += questionLine(questionID, question);
    }
    auto numLines = 0u;
    for (auto& [key, answer] : newAnswers) {
        // Answers are compact JSON; a newline inside one would break the file format.
        if (key.size() != KEY_LENGTH || answer.find('\n') != std::string::npos) {
            continue;
        }
        answers[key] = Answer{answer, time, questionID};
        text += key + "\t" + std::to_string(time) + "\t" + questionID + "\t" + answer + "\n";
        numLines++;
    }
    if (path.empty() || readOnly || numLines == 0) {
        return;
    }
#ifndef _WIN32
    auto fd = ::open(path.c_str(), O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW, 0600);
    if (fd < 0) {
        if (graphmineStrict()) { throw RuntimeException("graphmine_cache_write_failed"); }
        return;
    }
    if (::lseek(fd, 0, SEEK_END) == 0) {
        text = std::string(VERSION_LINE) + "\n" + text;
    }
    // One write, so that answers appended by several processes do not interleave.
    size_t written = 0;
    while (written < text.size()) {
        auto count = ::write(fd, text.data() + written, text.size() - written);
        if (count < 0 && errno == EINTR) { continue; }
        if (count <= 0) { break; }
        written += count;
    }
    const bool durable = !graphmineStrict() || ::fsync(fd) == 0;
    ::close(fd);
    if (written != text.size() || !durable) {
        if (graphmineStrict()) { throw RuntimeException("graphmine_cache_write_failed"); }
        return;
    }
#else
    std::ofstream file(path, std::ios::app | std::ios::binary);
    if (!file.is_open()) {
        return;
    }
    if (file.tellp() == 0) {
        text = std::string(VERSION_LINE) + "\n" + text;
    }
    file << text;
#endif
    questionsInFile.insert(questionID);
    numAnswerLines += numLines;
}

uint64_t LlmAnswerStore::size() {
    std::unique_lock lck{mtx};
    loadIfNeeded();
    return answers.size();
}

std::vector<LlmAnswerStoreSummary> LlmAnswerStore::summarize() {
    std::unique_lock lck{mtx};
    loadIfNeeded();
    std::unordered_map<std::string, LlmAnswerStoreSummary> byQuestion;
    for (auto& [_, answer] : answers) {
        auto& summary = byQuestion[answer.questionID];
        if (summary.numAnswers == 0) {
            summary.questionID = answer.questionID;
            if (auto it = questions.find(answer.questionID); it != questions.end()) {
                summary.question = it->second;
            }
            summary.oldest = answer.time;
            summary.newest = answer.time;
        }
        summary.numAnswers++;
        summary.oldest = std::min(summary.oldest, answer.time);
        summary.newest = std::max(summary.newest, answer.time);
    }
    std::vector<LlmAnswerStoreSummary> result;
    for (auto& [_, summary] : byQuestion) {
        result.push_back(std::move(summary));
    }
    std::sort(result.begin(), result.end(), [](const auto& a, const auto& b) {
        if (a.question.model != b.question.model) {
            return a.question.model < b.question.model;
        }
        return a.question.instruction < b.question.instruction;
    });
    return result;
}

uint64_t LlmAnswerStore::clear() {
    std::unique_lock lck{mtx};
    loadIfNeeded();
    auto numAnswers = answers.size();
    answers.clear();
    questions.clear();
    questionsInFile.clear();
    numAnswerLines = 0;
    if (!path.empty() && !readOnly) {
        std::remove(path.c_str());
    }
    return numAnswers;
}

uint64_t LlmAnswerStore::clear(const std::string& questionIDOrModel) {
    std::unique_lock lck{mtx};
    loadIfNeeded();
    uint64_t numRemoved = 0;
    for (auto it = answers.begin(); it != answers.end();) {
        auto question = questions.find(it->second.questionID);
        auto matches =
            it->second.questionID == questionIDOrModel ||
            (question != questions.end() && question->second.model == questionIDOrModel);
        if (matches) {
            it = answers.erase(it);
            numRemoved++;
        } else {
            ++it;
        }
    }
    if (numRemoved > 0) {
        rewriteFile();
    }
    return numRemoved;
}

uint64_t LlmAnswerStore::compact(uint64_t maxAgeSeconds) {
    std::unique_lock lck{mtx};
    loadIfNeeded();
    // Lines of the file that repeat a key (none for answers kept in memory only), plus answers
    // that are too old.
    const uint64_t numRepeated =
        numAnswerLines > answers.size() ? numAnswerLines - answers.size() : 0;
    uint64_t numExpired = 0;
    if (maxAgeSeconds > 0) {
        const auto cutoff = now();
        for (auto it = answers.begin(); it != answers.end();) {
            if (it->second.time == 0 || it->second.time + maxAgeSeconds < cutoff) {
                it = answers.erase(it);
                numExpired++;
            } else {
                ++it;
            }
        }
    }
    rewriteFile();
    return numRepeated + numExpired;
}

void LlmAnswerStore::rewriteFile() {
    // Questions without answers are dropped along with their lines.
    std::unordered_set<std::string> used;
    for (auto& [_, answer] : answers) {
        used.insert(answer.questionID);
    }
    for (auto it = questions.begin(); it != questions.end();) {
        it = used.contains(it->first) ? std::next(it) : questions.erase(it);
    }
    questionsInFile.clear();
    if (path.empty() || readOnly) {
        return;
    }
    numAnswerLines = answers.size();
    std::string text = std::string(VERSION_LINE) + "\n";
    for (auto& [id, question] : questions) {
        if (!id.empty()) {
            text += questionLine(id, question);
            questionsInFile.insert(id);
        }
    }
    for (auto& [key, answer] : answers) {
        if (answer.questionID.empty()) {
            text += key + "\t" + answer.answer + "\n";
        } else {
            text += key + "\t" + std::to_string(answer.time) + "\t" + answer.questionID + "\t" +
                    answer.answer + "\n";
        }
    }
    auto tmpPath = path + ".tmp";
    {
        std::ofstream file(tmpPath, std::ios::trunc | std::ios::binary);
        if (!file.is_open()) {
            return;
        }
        file << text;
        if (!file.good()) {
            return;
        }
    }
    std::rename(tmpPath.c_str(), path.c_str());
}

} // namespace llm
} // namespace function
} // namespace lbug
