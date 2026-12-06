# Optional isolated C-library worker. A verified package cache is reusable across
# worktrees and runtime configurations; a build never downloads dependencies.
set(_graphmine_metis_provenance "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/metis/PROVENANCE.json")
set(_graphmine_gklib_provenance "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gklib/PROVENANCE.json")
set(_graphmine_metis_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_metis_dependencies.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_graphmine_metis_provenance}" "${_graphmine_gklib_provenance}"
     "${_graphmine_metis_builder}" "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_METIS)
  enable_language(C)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH
      "Reusable verified native dependency packages")
  set(_graphmine_metis_arguments --source-root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party"
      --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --cc "${CMAKE_C_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_graphmine_metis_builder}"
                  ${_graphmine_metis_arguments} --print-prefix
                  OUTPUT_VARIABLE _graphmine_metis_prefix OUTPUT_STRIP_TRAILING_WHITESPACE
                  COMMAND_ERROR_IS_FATAL ANY)
  set(_graphmine_metis_libraries "${_graphmine_metis_prefix}/lib/libmetis.a" "${_graphmine_metis_prefix}/lib/libGKlib.a")
  add_custom_target(graphmine_metis_dependencies
      COMMAND "${Python3_EXECUTABLE}" "${_graphmine_metis_builder}" ${_graphmine_metis_arguments}
      BYPRODUCTS ${_graphmine_metis_libraries} "${_graphmine_metis_prefix}/graphmine-build.json"
      COMMENT "Build or reuse verified pinned METIS dependencies" VERBATIM)
  add_executable(graphmine_metis_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/metis_worker.cpp")
  set_target_properties(graphmine_metis_worker PROPERTIES OUTPUT_NAME graphmine-worker-metis)
  target_compile_features(graphmine_metis_worker PRIVATE cxx_std_17)
  target_include_directories(graphmine_metis_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}"
      "${_graphmine_metis_prefix}/include")
  target_link_libraries(graphmine_metis_worker PRIVATE ${_graphmine_metis_libraries} ${CMAKE_DL_LIBS} m)
  add_dependencies(graphmine_metis_worker graphmine_metis_dependencies)
  install(TARGETS graphmine_metis_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_graphmine_metis_prefix}/share/graphmine/licenses/"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_graphmine_metis_prefix}/graphmine-build.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME metis.json)
  foreach(name IN ITEMS metis gklib)
    set(root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/${name}/upstream")
    if(NOT EXISTS "${root}/CMakeLists.txt")
      message(FATAL_ERROR "Initialize the pinned ${name} submodule before enabling METIS")
    endif()
    file(GLOB_RECURSE inputs CONFIGURE_DEPENDS "${root}/*.c" "${root}/*.h"
         "${root}/*.cmake" "${root}/CMakeLists.txt")
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${inputs})
  endforeach()
endif()
