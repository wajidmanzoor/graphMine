// The worker always calls copyConfig(true, false). Resolve the second
// setting here too, so nvcc can omit the inactive device launch path.
#include "utils/globals.h"
#define C_LB_ENABLE false
#include "processing/join_bfs_dfs.cu"
#undef C_LB_ENABLE
