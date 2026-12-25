set(_hkt_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/hornet-ktruss")
file(GLOB_RECURSE _hkt_files CONFIGURE_DEPENDS "${_hkt_dir}/upstream/*")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${_hkt_files} "${CMAKE_CURRENT_LIST_FILE}"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/hornet_ktruss_workspace.cpp"
     "${_hkt_dir}/patches/cub-call.patch" "${_hkt_dir}/SOURCE_LOCK.json" "${_hkt_dir}/PROVENANCE.json"
     "${_hkt_dir}/build_worker.py" "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/hornet_ktruss_worker.cu")
if(GRAPHMINE_WITH_HORNET_KTRUSS)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
    message(FATAL_ERROR "Hornet's pinned CUDA 10.2 worker requires Linux x86_64")
  endif()
  find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
      "GraphMine verified native dependency cache")
  set(_hkt_worker "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-hornet-ktruss")
  set(_hkt_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/hornet-ktruss")
  # Check the cached input and executable bytes even on an incremental build.
  add_custom_target(graphmine_hornet_ktruss_worker
      COMMAND "${Python3_EXECUTABLE}" "${_hkt_dir}/build_worker.py"
              --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --output "${_hkt_worker}"
              --host "${CMAKE_CXX_COMPILER}"
      BYPRODUCTS "${_hkt_worker}" "${_hkt_worker}.build.json"
      VERBATIM)
  install(PROGRAMS "${_hkt_worker}" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/hornet-ktruss-notices/" DESTINATION "${_hkt_licenses}")
  install(FILES "${_hkt_dir}/PROVENANCE.json" "${_hkt_dir}/SOURCE_LOCK.json"
                "${_hkt_worker}.build.json" DESTINATION "${_hkt_licenses}")
endif()
