set(_igraph_source "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/igraph")
set(_igraph_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_igraph_dependency.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}" "${_igraph_builder}"
     "${_igraph_source}/PROVENANCE.json" "${_igraph_source}/igraph-1.0.0.tar.gz"
     "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_IGRAPH)
  enable_language(C)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH "Verified native packages")
  set(_igraph_args --source "${_igraph_source}" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}"
                  --cc "${CMAKE_C_COMPILER}" --cxx "${CMAKE_CXX_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_igraph_builder}" ${_igraph_args} --print-prefix
      OUTPUT_VARIABLE _igraph_prefix OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_igraph_dependency
      COMMAND "${Python3_EXECUTABLE}" "${_igraph_builder}" ${_igraph_args}
      BYPRODUCTS "${_igraph_prefix}/lib/libigraph.a" "${_igraph_prefix}/include/igraph/igraph.h"
      COMMENT "Build or reuse verified pinned igraph" VERBATIM)
  add_executable(graphmine_igraph_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/igraph_worker.cpp")
  set_target_properties(graphmine_igraph_worker PROPERTIES OUTPUT_NAME graphmine-worker-igraph)
  target_compile_features(graphmine_igraph_worker PRIVATE cxx_std_17)
  target_include_directories(graphmine_igraph_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}" "${_igraph_prefix}/include/igraph")
  target_link_libraries(graphmine_igraph_worker PRIVATE "${_igraph_prefix}/lib/libigraph.a" m)
  add_dependencies(graphmine_igraph_worker graphmine_igraph_dependency)
  install(TARGETS graphmine_igraph_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_igraph_prefix}/share/graphmine/licenses/" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_igraph_prefix}/graphmine-build.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME igraph.json)
endif()
