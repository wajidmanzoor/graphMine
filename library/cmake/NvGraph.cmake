set(_nvg_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/nvgraph")
set(_nvg_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/nvgraph-1ea93b51387b")
file(GLOB_RECURSE _nvg_files CONFIGURE_DEPENDS
     "${_nvg_src}/cpp/include/*" "${_nvg_src}/external/cub_semiring/*")
foreach(_nvg_unit csr_graph.cpp valued_csr_graph.cpp nvgraph_error.cu nvgraph_vector_kernels.cu
                  nvgraph_cublas.cpp csrmv_cub.cu widest_path.cu)
  list(APPEND _nvg_files "${_nvg_src}/cpp/src/${_nvg_unit}")
endforeach()
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_nvg_src}/LICENSE" "${_nvg_src}/Acknowledgements.md"
     "${_nvg_src}/.gitmodules" ${_nvg_files} "${CMAKE_CURRENT_LIST_FILE}"
     "${_nvg_dir}/SOURCE_LOCK.json" "${_nvg_dir}/PROVENANCE.json" "${_nvg_dir}/build_worker.py"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/nvgraph_worker.cu")
if(GRAPHMINE_WITH_NVGRAPH)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
    message(FATAL_ERROR "nvGRAPH's pinned CUDA 10.2 worker requires Linux x86_64")
  endif()
  find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
      "GraphMine verified native dependency cache")
  set(_nvg_worker "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-nvgraph")
  set(_nvg_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/nvgraph")
  # Check the cached input and executable bytes even on an incremental build.
  add_custom_target(graphmine_nvgraph_worker
      COMMAND "${Python3_EXECUTABLE}" "${_nvg_dir}/build_worker.py"
              --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --output "${_nvg_worker}"
              --host "${CMAKE_CXX_COMPILER}"
      BYPRODUCTS "${_nvg_worker}" "${_nvg_worker}.build.json"
      VERBATIM)
  install(PROGRAMS "${_nvg_worker}" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/nvgraph-notices/" DESTINATION "${_nvg_licenses}")
  install(FILES "${_nvg_dir}/PROVENANCE.json" "${_nvg_dir}/SOURCE_LOCK.json"
                "${_nvg_worker}.build.json" DESTINATION "${_nvg_licenses}")
endif()
