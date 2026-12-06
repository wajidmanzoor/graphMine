#include <graphmine/runtime.hpp>
#include <iostream>
#include <string>
int main() {
  if (graphmine::runtime::abi_version() != 2) return 2;
  std::string request;
  while (std::getline(std::cin, request))
    std::cout << graphmine::runtime::request(request) << '\n';
}
