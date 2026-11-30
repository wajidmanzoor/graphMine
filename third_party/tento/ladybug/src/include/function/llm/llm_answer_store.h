#pragma once

#include <cstdint>
#include <mutex>
#include <optional>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace lbug {
namespace function {
namespace llm {

// What a question is, for listing and clearing the kept answers.
struct LlmQuestionInfo {
    std::string model;
    // The canonical instruction (inputs as positions) and the outputs.
    std::string instruction;
};

// One question's kept answers, for CALL llm_answers().
struct LlmAnswerStoreSummary {
    // Empty for answers written by version 1 of the file format, which kept no question.
    std::string questionID;
    LlmQuestionInfo question;
    uint64_t numAnswers = 0;
    // Unix seconds; 0 when unknown (version 1).
    uint64_t oldest = 0;
    uint64_t newest = 0;
};

// Model answers kept across statements and processes (M3 phase 5): each answer is stored under a
// key made of the question and the serialized inputs it was given, so a later statement asking
// the same question about the same inputs reuses it. Changed inputs make a different key, so an
// answer never outlives the data it was about. A database on disk keeps the answers in an
// append-only file next to it, `<database>.llm_answers`:
//   lbug-llm-answers 2
//   Q\t<question id>\t{"model": ..., "instruction": ...}      once per question
//   <key>\t<unix seconds>\t<question id>\t<answer as JSON>      one per answer
// Version 1 lines, `<key>\t<answer as JSON>`, are still read. An in-memory database keeps the
// answers in memory only.
class LlmAnswerStore {
public:
    // An empty path keeps the answers in memory only; readOnly reads the file but never writes.
    LlmAnswerStore(std::string path, bool readOnly);

    // The key under which an answer is stored: a 128-bit hash, in hex, of the question (prefix)
    // and the inputs.
    static std::string makeKey(const std::string& questionPrefix, const std::string& inputs);
    // A 64-bit hash, in hex, of the question alone.
    static std::string makeQuestionID(const std::string& questionPrefix);

    // The stored answer (JSON text), if any and, with maxAgeSeconds > 0, not older than that.
    std::optional<std::string> get(const std::string& key, uint64_t maxAgeSeconds = 0);
    // Stores answers (key, JSON text) to one question and appends them to the file in one write.
    void put(const std::string& questionID, const LlmQuestionInfo& question,
        const std::vector<std::pair<std::string, std::string>>& answers);

    uint64_t size();
    std::vector<LlmAnswerStoreSummary> summarize();
    const std::string& getPath() const { return path; }
    // Forgets every answer and removes the file. Returns how many answers were forgotten.
    uint64_t clear();
    // Forgets the answers to one question (by its id) or to every question of a model (by its
    // name), and rewrites the file. Returns how many answers were forgotten.
    uint64_t clear(const std::string& questionIDOrModel);
    // Rewrites the file with the latest answer per key and, with maxAgeSeconds > 0, without answers
    // older than that. Returns how many lines of answers were dropped.
    uint64_t compact(uint64_t maxAgeSeconds);

private:
    struct Answer {
        std::string answer;
        uint64_t time = 0;
        std::string questionID;
    };

    void loadIfNeeded();
    void addAnswerLine(const std::string& line);
    // Writes the answers kept in memory to a new file and replaces the old one.
    void rewriteFile();
    static uint64_t now();

private:
    std::string path;
    bool readOnly;
    std::mutex mtx;
    bool loaded = false;
    std::unordered_map<std::string, Answer> answers;
    std::unordered_map<std::string, LlmQuestionInfo> questions;
    // Questions that have a Q line in the file.
    std::unordered_set<std::string> questionsInFile;
    // Answer lines in the file, including keys answered more than once.
    uint64_t numAnswerLines = 0;
};

} // namespace llm
} // namespace function
} // namespace lbug
