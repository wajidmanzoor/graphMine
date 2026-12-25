set(_graphmine_gbolt_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gbolt/upstream")
set(_graphmine_gbolt_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_gbolt_dependency.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gbolt/PROVENANCE.json"
     "${_graphmine_gbolt_builder}" "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_GBOLT)
  enable_language(C)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH
      "Reusable verified native dependency packages")
  if(NOT EXISTS "${_graphmine_gbolt_root}/CMakeLists.txt")
    message(FATAL_ERROR "Initialize the pinned GBolt submodule before enabling GBolt")
  endif()
  set(_graphmine_gbolt_arguments --source "${_graphmine_gbolt_root}"
      --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --cc "${CMAKE_C_COMPILER}" --cxx "${CMAKE_CXX_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_graphmine_gbolt_builder}"
                  ${_graphmine_gbolt_arguments} --print-prefix
                  OUTPUT_VARIABLE _graphmine_gbolt_prefix OUTPUT_STRIP_TRAILING_WHITESPACE
                  COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_gbolt_worker
      COMMAND "${Python3_EXECUTABLE}" "${_graphmine_gbolt_builder}" ${_graphmine_gbolt_arguments}
      COMMAND "${CMAKE_COMMAND}" -E copy_if_different
          "${_graphmine_gbolt_prefix}/bin/graphmine-worker-gbolt"
          "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-gbolt"
      BYPRODUCTS "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-gbolt"
      COMMENT "Build or reuse verified pinned GBolt executable" VERBATIM)
  install(PROGRAMS "${_graphmine_gbolt_prefix}/bin/graphmine-worker-gbolt"
          DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_graphmine_gbolt_prefix}/share/graphmine/licenses/"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_graphmine_gbolt_prefix}/graphmine-build.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME gbolt.json)
  file(GLOB_RECURSE inputs CONFIGURE_DEPENDS "${_graphmine_gbolt_root}/*.cpp" "${_graphmine_gbolt_root}/*.cc" "${_graphmine_gbolt_root}/*.hpp"
       "${_graphmine_gbolt_root}/*.h" "${_graphmine_gbolt_root}/*.c"
       "${_graphmine_gbolt_root}/*.cmake" "${_graphmine_gbolt_root}/CMakeLists.txt")
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${inputs})
endif()
