#include <cerrno>
#include <filesystem>
#include <spawn.h>
#include <sstream>
#include <string>
#include <sys/wait.h>
#include <unistd.h>
#include <vector>

// Translate the two old Boolean switches to the Mt-KaHyPar 1.7.1 CLI.
// AxonCUDA constructs the arguments internally from validated numeric data.
// Use the packaged executable directly, without a shell or a PATH lookup.
int graphmine_axoncuda_initialize(const std::string& command) {
  const auto cli = std::filesystem::canonical("/proc/self/exe").parent_path() / "axoncuda/mtkahypar";
  std::istringstream in(command);
  std::vector<std::string> args{cli.string()};
  std::string token;
  if (!(in >> token) || token != "mtkahypar") return -1;
  while (in >> token) {
    if (token == "-v") {
      if (!(in >> token) || token != "0") return -1;
      args.emplace_back("--verbose=false");
    } else if (token == "--write-partition-file") {
      if (!(in >> token) || token != "1") return -1;
      args.emplace_back("--write-partition-file");
    } else {
      args.push_back(token);
    }
  }
  std::vector<char*> argv;
  for (auto& arg : args) argv.push_back(arg.data());
  argv.push_back(nullptr);
  pid_t child;
  if (posix_spawn(&child, cli.c_str(), nullptr, nullptr, argv.data(), environ)) return -1;
  int status;
  while (waitpid(child, &status, 0) < 0)
    if (errno != EINTR) return -1;
  return status;
}
