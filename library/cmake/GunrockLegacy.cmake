set(_gl_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gunrock-legacy")
file(GLOB _gl_entries CONFIGURE_DEPENDS
     "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/gunrock_legacy-386d04450b9a/gunrock/app/cc/*"
     "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/gunrock_legacy-386d04450b9a/LICENSE.TXT")
file(GLOB_RECURSE _gl_salsa CONFIGURE_DEPENDS
     "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/gunrock-0c9a96dd64dd/*")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_gl_dir}/NOTICES.json" "${_gl_dir}/JSON-SPIRIT-LICENSE.txt"
     ${_gl_entries} ${_gl_salsa} "${CMAKE_CURRENT_LIST_FILE}"
     "${_gl_dir}/SOURCE_LOCK.json" "${_gl_dir}/PROVENANCE.json" "${_gl_dir}/build_worker.py"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/gunrock_legacy_worker.cu")
if(GRAPHMINE_WITH_GUNROCK_LEGACY)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
    message(FATAL_ERROR "Legacy Gunrock's pinned CUDA 10.2 worker requires Linux x86_64")
  endif()
  find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
      "GraphMine verified native dependency cache")
  set(_gl_worker "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-gunrock-legacy")
  set(_gl_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/gunrock-legacy")
  # Check the cached input and executable bytes even on an incremental build.
  add_custom_target(graphmine_gunrock_legacy_worker
      COMMAND "${Python3_EXECUTABLE}" "${_gl_dir}/build_worker.py"
              --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --output "${_gl_worker}"
              --host "${CMAKE_CXX_COMPILER}"
      BYPRODUCTS "${_gl_worker}" "${_gl_worker}.build.json"
      VERBATIM)
  install(PROGRAMS "${_gl_worker}" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/gunrock-legacy-notices/" DESTINATION "${_gl_licenses}")
  install(FILES "${_gl_dir}/NOTICES.json" "${_gl_dir}/JSON-SPIRIT-LICENSE.txt"
                "${_gl_dir}/PROVENANCE.json" "${_gl_dir}/SOURCE_LOCK.json"
                "${_gl_worker}.build.json" DESTINATION "${_gl_licenses}")
endif()
