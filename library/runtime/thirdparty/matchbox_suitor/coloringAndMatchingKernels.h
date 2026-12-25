#pragma once
#include <stdio.h>
#include <stdlib.h>
#include <sys/time.h>

// The serial entry point only needs SNAP's elapsed time interface.
static inline double get_seconds(void) {
  struct timeval t;
  gettimeofday(&t, NULL);
  return (double)t.tv_sec + 1e-6 * (double)t.tv_usec;
}
