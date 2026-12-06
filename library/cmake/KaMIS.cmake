set(_graphmine_kamis_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/kamis/upstream")
set(_graphmine_kamis_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_kamis_dependency.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/kamis/PROVENANCE.json"
     "${_graphmine_kamis_builder}" "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_KAMIS)
  enable_language(C)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH
      "Reusable verified native dependency packages")
  if(NOT EXISTS "${_graphmine_kamis_root}/CMakeLists.txt")
    message(FATAL_ERROR "Initialize the pinned KaMIS submodule before enabling KaMIS")
  endif()
  set(_graphmine_kamis_arguments --source "${_graphmine_kamis_root}"
      --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --cc "${CMAKE_C_COMPILER}" --cxx "${CMAKE_CXX_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_graphmine_kamis_builder}"
                  ${_graphmine_kamis_arguments} --print-prefix
                  OUTPUT_VARIABLE _graphmine_kamis_prefix OUTPUT_STRIP_TRAILING_WHITESPACE
                  COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_kamis_worker
      COMMAND "${Python3_EXECUTABLE}" "${_graphmine_kamis_builder}" ${_graphmine_kamis_arguments}
      COMMAND "${CMAKE_COMMAND}" -E copy_if_different
          "${_graphmine_kamis_prefix}/bin/graphmine-worker-kamis"
          "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-kamis"
      BYPRODUCTS "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-kamis"
      COMMENT "Build or reuse verified pinned KaMIS executable" VERBATIM)
  install(PROGRAMS "${_graphmine_kamis_prefix}/bin/graphmine-worker-kamis"
          DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_graphmine_kamis_prefix}/share/graphmine/licenses/"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_graphmine_kamis_prefix}/graphmine-build.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME kamis.json)
  file(GLOB_RECURSE inputs CONFIGURE_DEPENDS "${_graphmine_kamis_root}/*.cpp"
       "${_graphmine_kamis_root}/*.h" "${_graphmine_kamis_root}/*.c"
       "${_graphmine_kamis_root}/*.cmake" "${_graphmine_kamis_root}/CMakeLists.txt")
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${inputs})
endif()
