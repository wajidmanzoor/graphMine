# Build-only launch configuration and printf fixes. Never edit the snapshot.
# The generated reduction uses TB_SIZE independently of kernel_sizing. Match
# the one-lane GGC launch in the adapter, including the CUB reduction width.
file(READ "${_gl_gpu}/spanningtree/mst.cu" _gl_mst)
foreach(_replacement IN ITEMS
    "#define TB_SIZE 256|#define TB_SIZE 1"
    "nmstedges = %d|nmstedges = %zu"
    "final mstwt: %llu|final mstwt: %lu"
    "total edges: %llu, total components: %llu|total edges: %zu, total components: %u")
  string(REPLACE "|" ";" _pair "${_replacement}")
  list(GET _pair 0 _before)
  list(GET _pair 1 _after)
  string(FIND "${_gl_mst}" "${_before}" _at)
  if(_at LESS 0)
    message(FATAL_ERROR "Unknown Galois launch configuration")
  endif()
  string(REPLACE "${_before}" "${_after}" _gl_mst "${_gl_mst}")
endforeach()
file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/galois_mst.cuh" CONTENT "${_gl_mst}")
