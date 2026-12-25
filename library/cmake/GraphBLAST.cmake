set(_gb_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/graphblast")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_gb_dir}/SOURCE_LOCK.json" "${_gb_dir}/PROVENANCE.json" "${_gb_dir}/build_worker.py"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/graphblast_worker.cu")
if(GRAPHMINE_WITH_GRAPHBLAST)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
    message(FATAL_ERROR "GraphBLAST's pinned CUDA 10.2 worker requires Linux x86_64")
  endif()
  find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
      "GraphMine verified native dependency cache")
  set(_gb_worker "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-graphblast")
  set(_gb_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/graphblast")
  # Check the cached input and executable bytes even on an incremental build.
  add_custom_target(graphmine_graphblast_worker
      COMMAND "${Python3_EXECUTABLE}" "${_gb_dir}/build_worker.py"
              --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --output "${_gb_worker}"
              --host "${CMAKE_CXX_COMPILER}"
      BYPRODUCTS "${_gb_worker}" "${_gb_worker}.build.json"
      VERBATIM)
  install(PROGRAMS "${_gb_worker}" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/graphblast-notices/" DESTINATION "${_gb_licenses}")
  install(FILES "${_gb_dir}/PROVENANCE.json" "${_gb_dir}/SOURCE_LOCK.json"
                "${_gb_worker}.build.json" DESTINATION "${_gb_licenses}")
endif()
