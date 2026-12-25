set(_sm_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/sgmgpu")
file(GLOB_RECURSE _sm_files CONFIGURE_DEPENDS "${_sm_dir}/upstream/*")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${_sm_files} "${CMAKE_CURRENT_LIST_FILE}"
     "${_sm_dir}/SOURCE_LOCK.json" "${_sm_dir}/PROVENANCE.json" "${_sm_dir}/build_worker.py"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/sgmgpu_worker.cu")
if(GRAPHMINE_WITH_SUBGRAPHMATCHGPU)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
    message(FATAL_ERROR "SubgraphMatchGPU's pinned CUDA 10.2 worker requires Linux x86_64")
  endif()
  find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
      "GraphMine verified native dependency cache")
  set(_sm_worker "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-sgmgpu")
  set(_sm_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/sgmgpu")
  # Check the cached input and executable bytes even on an incremental build.
  add_custom_target(graphmine_sgmgpu_worker
      COMMAND "${Python3_EXECUTABLE}" "${_sm_dir}/build_worker.py"
              --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --output "${_sm_worker}"
              --host "${CMAKE_CXX_COMPILER}"
      BYPRODUCTS "${_sm_worker}" "${_sm_worker}.build.json"
      VERBATIM)
  install(PROGRAMS "${_sm_worker}" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/sgmgpu-notices/" DESTINATION "${_sm_licenses}")
  install(FILES "${_sm_dir}/PROVENANCE.json" "${_sm_dir}/SOURCE_LOCK.json"
                "${_sm_worker}.build.json" DESTINATION "${_sm_licenses}")
endif()
