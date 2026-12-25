set(_mb_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/mbe-gpu-bitset")
set(_mb_src "${_mb_dir}/upstream")
set(GRAPHMINE_MBE_GPU_ARCHITECTURE "89" CACHE STRING "CUDA architecture for MBE-GPU")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_mb_dir}/PROVENANCE.json" "${_mb_dir}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/mbe_gpu_worker.cu")
if(GRAPHMINE_WITH_MBE_GPU)
  enable_language(CUDA)
  file(READ "${_mb_dir}/SOURCE_LOCK.json" _mb_lock)
  string(JSON _mb_count LENGTH "${_mb_lock}" files)
  math(EXPR _mb_last "${_mb_count} - 1")
  foreach(i RANGE ${_mb_last})
    string(JSON _name MEMBER "${_mb_lock}" files ${i})
    string(JSON _expected GET "${_mb_lock}" files "${_name}")
    file(SHA256 "${_mb_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "MBE-GPU source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_mb_src}/${_name}")
  endforeach()
  # Import just the bitmap search. The CLI and the unrelated, count-only
  # scheduler have their own dependencies and are deliberately out of scope.
  function(_mb_slice file start stop var)
    file(READ "${_mb_src}/src/${file}" body)
    string(FIND "${body}" "${start}" first)
    string(FIND "${body}" "${stop}" last)
    if(first LESS 0 OR last LESS_EQUAL first)
      message(FATAL_ERROR "Cannot locate pinned bitmap section in ${file}")
    endif()
    math(EXPR len "${last} - ${first}")
    string(SUBSTRING "${body}" ${first} ${len} section)
    set(${var} "${section}" PARENT_SCOPE)
  endfunction()
  _mb_slice(GpuUtil.cuh "__device__ __forceinline__ unsigned get_lane_id" "__device__ __forceinline__ unsigned count_bit" _mb_lane)
  _mb_slice(IterFinderGpu.h "class bitset_t" "class IterFinderGpu :" _mb_bits)
  _mb_slice(IterFinderGpu.cu "__device__ bool finder_push_bitset" "__device__ void bitset_adapter" _mb_search)
  # Repair a missing return in operator=, without changing the copy.
  string(REPLACE "    memcpy(_bits, b._bits, bitset_size * sizeof(unit_type));\n  }\n\n  __device__ bitset_t operator&("
    "    memcpy(_bits, b._bits, bitset_size * sizeof(unit_type));\n    return *this;\n  }\n\n  __device__ bitset_t operator&("
    _mb_bits "${_mb_bits}")
  string(REPLACE "        local_mb_counter++;" "        observe_membership(L_stack, local_mb_counter);\n        local_mb_counter++;"
    _mb_search "${_mb_search}")
  if(NOT _mb_bits MATCHES "return [*]this" OR NOT _mb_search MATCHES "observe_membership")
    message(FATAL_ERROR "MBE-GPU build-copy adaptation failed")
  endif()
  file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/mbe_bitset.cuh"
       CONTENT "${_mb_lane}\n#ifdef NN\n${_mb_bits}\n${_mb_search}")
  add_executable(graphmine_mbe_gpu_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/mbe_gpu_worker.cu")
  target_include_directories(graphmine_mbe_gpu_worker PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
  set_target_properties(graphmine_mbe_gpu_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-mbe-gpu-bitset CUDA_ARCHITECTURES "${GRAPHMINE_MBE_GPU_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_mbe_gpu_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_mb_dir}/PROVENANCE.json" "${_mb_dir}/SOURCE_LOCK.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/mbe-gpu-bitset")
endif()
