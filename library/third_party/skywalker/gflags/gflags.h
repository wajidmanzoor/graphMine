#pragma once
// The embedded kernels never enter the gflags-based command-line frontend.
// The unused host utility methods in the original headers require declarations.
#include <string>
#include <cstdint>
#define DECLARE_bool(name) extern bool FLAGS_##name
#define DECLARE_double(name) extern double FLAGS_##name
#define DECLARE_int32(name) extern std::int32_t FLAGS_##name
#define DECLARE_string(name) extern std::string FLAGS_##name
#define DEFINE_bool(name, initial, help) bool FLAGS_##name = initial
