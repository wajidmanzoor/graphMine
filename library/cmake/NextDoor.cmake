set(_nd_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/nextdoor")
set(_nd_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/nextdoor-dcbc46d60bb9")
set(GRAPHMINE_NEXTDOOR_ARCHITECTURE "89" CACHE STRING "CUDA architecture for NextDoor")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_nd_dir}/PROVENANCE.json" "${_nd_dir}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/nextdoor_worker.cu")
if(GRAPHMINE_WITH_NEXTDOOR)
  enable_language(CUDA)
  file(READ "${_nd_dir}/SOURCE_LOCK.json" _nd_lock)
  string(JSON _nd_count LENGTH "${_nd_lock}" files)
  math(EXPR _nd_last "${_nd_count} - 1")
  foreach(i RANGE ${_nd_last})
    string(JSON _name MEMBER "${_nd_lock}" files ${i})
    string(JSON _expected GET "${_nd_lock}" files "${_name}")
    file(SHA256 "${_nd_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "NextDoor source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_nd_src}/${_name}")
  endforeach()
  find_package(CUDAToolkit REQUIRED)
  # Use the upstream declarations through the complete samplingKernel,
  # close its include guard and append the original RNG initializer.
  file(READ "${_nd_src}/src/nextdoor.cu" _original)
  string(FIND "${_original}" "template<class SampleType, typename App, int THREADS, bool COALESCE_CURAND_LOAD, bool HAS_EXPLICIT_TRANSITS>" _end)
  string(FIND "${_original}" "__global__ void init_curand_states(" _init)
  string(FIND "${_original}" "CSR* loadGraph(Graph& graph," _cli)
  if(_end LESS 0 OR _init LESS_EQUAL _end OR _cli LESS_EQUAL _init)
    message(FATAL_ERROR "Cannot identify pinned NextDoor sampling and initialization functions")
  endif()
  string(SUBSTRING "${_original}" 0 ${_end} _first)
  math(EXPR _len "${_cli} - ${_init}")
  string(SUBSTRING "${_original}" ${_init} ${_len} _last)
  file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/nextdoor/nextdoor_kernel.cuh"
       CONTENT "${_first}#endif\n${_last}")
  add_executable(graphmine_nextdoor_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/nextdoor_worker.cu")
  target_include_directories(graphmine_nextdoor_worker PRIVATE
      "${CMAKE_CURRENT_BINARY_DIR}/nextdoor" "${_nd_src}/src")
  target_link_libraries(graphmine_nextdoor_worker PRIVATE CUDA::curand)
  target_compile_options(graphmine_nextdoor_worker PRIVATE --expt-relaxed-constexpr -lineinfo)
  set_target_properties(graphmine_nextdoor_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-nextdoor CUDA_ARCHITECTURES "${GRAPHMINE_NEXTDOOR_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_nextdoor_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_nd_dir}/PROVENANCE.json" "${_nd_dir}/SOURCE_LOCK.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/nextdoor")
endif()
