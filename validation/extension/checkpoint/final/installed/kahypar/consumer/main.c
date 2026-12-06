#define _POSIX_C_SOURCE 200809L
#include <graphmine/runtime_c.h>
#include <stdio.h>
#include <stdlib.h>
int main(void) {
  if (graphmine_runtime_abi_version() != 2) return 2;
  char *request = NULL;
  size_t capacity = 0;
  ssize_t length;
  while ((length = getline(&request, &capacity, stdin)) >= 0) {
    char *response = NULL;
    size_t response_length = 0;
    if (graphmine_runtime_request(request, (size_t)length, &response, &response_length)) return 3;
    fwrite(response, 1, response_length, stdout);
    fputc('\n', stdout);
    graphmine_runtime_free(response);
  }
  free(request);
  return 0;
}
