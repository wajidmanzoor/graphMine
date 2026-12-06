# Optional isolated C-library worker. A verified package cache is reusable across
# worktrees and runtime configurations; a build never downloads dependencies.
set(_graphmine_lagraph_provenance "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/lagraph/PROVENANCE.json")
set(_graphmine_graphblas_provenance "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/graphblas/PROVENANCE.json")
set(_graphmine_lagraph_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_lagraph_dependencies.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_graphmine_lagraph_provenance}" "${_graphmine_graphblas_provenance}"
     "${_graphmine_lagraph_builder}" "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_LAGRAPH)
  enable_language(C)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH
      "Reusable verified native dependency packages")
  set(_graphmine_lagraph_arguments --source-root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party"
      --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --cc "${CMAKE_C_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_graphmine_lagraph_builder}"
                  ${_graphmine_lagraph_arguments} --print-prefix
                  OUTPUT_VARIABLE _graphmine_lagraph_prefix OUTPUT_STRIP_TRAILING_WHITESPACE
                  COMMAND_ERROR_IS_FATAL ANY)
  set(_graphmine_lagraph_libraries "${_graphmine_lagraph_prefix}/lib/liblagraphx.a"
      "${_graphmine_lagraph_prefix}/lib/liblagraph.a" "${_graphmine_lagraph_prefix}/lib/libgraphblas.a")
  add_custom_target(graphmine_lagraph_dependencies
      COMMAND "${Python3_EXECUTABLE}" "${_graphmine_lagraph_builder}" ${_graphmine_lagraph_arguments}
      BYPRODUCTS ${_graphmine_lagraph_libraries} "${_graphmine_lagraph_prefix}/graphmine-build.json"
      COMMENT "Build or reuse verified pinned LAGraph dependencies" VERBATIM)
  add_executable(graphmine_lagraph_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/lagraph_worker.cpp")
  set_target_properties(graphmine_lagraph_worker PROPERTIES OUTPUT_NAME graphmine-worker-lagraph)
  target_compile_features(graphmine_lagraph_worker PRIVATE cxx_std_17)
  target_include_directories(graphmine_lagraph_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}"
      "${_graphmine_lagraph_prefix}/include/suitesparse")
  target_link_libraries(graphmine_lagraph_worker PRIVATE ${_graphmine_lagraph_libraries} ${CMAKE_DL_LIBS} m)
  add_dependencies(graphmine_lagraph_worker graphmine_lagraph_dependencies)
  install(TARGETS graphmine_lagraph_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_graphmine_lagraph_prefix}/share/graphmine/licenses/"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_graphmine_lagraph_prefix}/graphmine-build.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME lagraph.json)
  foreach(name IN ITEMS lagraph graphblas)
    set(root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/${name}/upstream")
    if(NOT EXISTS "${root}/CMakeLists.txt")
      message(FATAL_ERROR "Initialize the pinned ${name} submodule before enabling LAGraph")
    endif()
    if(name STREQUAL "lagraph")
      set(directories src experimental include Config cmake_modules deps)
    else()
      set(directories Source Include Config cmake_modules PreJIT cpu_features lz4 zstd xxHash)
    endif()
    foreach(directory IN LISTS directories)
      file(GLOB_RECURSE inputs CONFIGURE_DEPENDS "${root}/${directory}/*.c" "${root}/${directory}/*.h"
           "${root}/${directory}/*.cmake" "${root}/${directory}/*.in" "${root}/${directory}/CMakeLists.txt")
      list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${inputs})
    endforeach()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${root}/CMakeLists.txt" "${root}/LICENSE")
  endforeach()
endif()
