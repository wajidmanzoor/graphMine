set(_hn_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/hornet")
set(_hn_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/hornet-2441ccabd44a")
file(GLOB_RECURSE _hn_files CONFIGURE_DEPENDS
     "${_hn_src}/hornet/include/*" "${_hn_src}/hornetsnest/include/*"
     "${_hn_src}/hornetsnest/src/Static/*" "${_hn_src}/xlib/include/*"
     "${_hn_src}/xlib/src/*" "${_hn_src}/primitives/*" "${_hn_src}/externals/*")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_hn_src}/LICENSE" "${_hn_src}/xlib/LICENSE"
     ${_hn_files} "${CMAKE_CURRENT_LIST_FILE}"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/hornet_weighted.cu"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/hornet_core.cu"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/hornet_buffers.cuh"
     "${_hn_dir}/SOURCE_LOCK.json" "${_hn_dir}/PROVENANCE.json" "${_hn_dir}/build_worker.py"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/hornet_worker.cu")
if(GRAPHMINE_WITH_HORNET)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
    message(FATAL_ERROR "Hornet's pinned CUDA 10.2 worker requires Linux x86_64")
  endif()
  find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
      "GraphMine verified native dependency cache")
  set(_hn_worker "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-hornet")
  set(_hn_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/hornet")
  # Check the cached input and executable bytes even on an incremental build.
  add_custom_target(graphmine_hornet_worker
      COMMAND "${Python3_EXECUTABLE}" "${_hn_dir}/build_worker.py"
              --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --output "${_hn_worker}"
              --host "${CMAKE_CXX_COMPILER}"
      BYPRODUCTS "${_hn_worker}" "${_hn_worker}.build.json"
      VERBATIM)
  install(PROGRAMS "${_hn_worker}" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/hornet-notices/" DESTINATION "${_hn_licenses}")
  install(FILES "${_hn_dir}/PROVENANCE.json" "${_hn_dir}/SOURCE_LOCK.json"
                "${_hn_worker}.build.json" DESTINATION "${_hn_licenses}")
endif()
