set(_graphmine_infomap_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/infomap")
set(_graphmine_infomap_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_infomap_dependencies.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}" "${_graphmine_infomap_root}/PROVENANCE.json" "${_graphmine_infomap_builder}")
if(GRAPHMINE_WITH_INFOMAP)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH "Reusable verified native packages")
  set(_graphmine_infomap_args --source-root "${_graphmine_infomap_root}" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --cxx "${CMAKE_CXX_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_graphmine_infomap_builder}" ${_graphmine_infomap_args} --print-prefix
      OUTPUT_VARIABLE _graphmine_infomap_prefix OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_infomap_dependencies
      COMMAND "${Python3_EXECUTABLE}" "${_graphmine_infomap_builder}" ${_graphmine_infomap_args}
      BYPRODUCTS "${_graphmine_infomap_prefix}/lib/libinfomap_core.a" "${_graphmine_infomap_prefix}/graphmine-build.json"
      COMMENT "Build or reuse verified pinned Infomap core" VERBATIM)
  add_executable(graphmine_infomap_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/infomap_worker.cpp")
  set_target_properties(graphmine_infomap_worker PROPERTIES OUTPUT_NAME graphmine-worker-infomap)
  target_compile_features(graphmine_infomap_worker PRIVATE cxx_std_17)
  target_include_directories(graphmine_infomap_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}"
      "${_graphmine_infomap_prefix}/include/infomap/src" "${_graphmine_infomap_prefix}/include/infomap/vendor/fmt/include")
  target_link_libraries(graphmine_infomap_worker PRIVATE "${_graphmine_infomap_prefix}/lib/libinfomap_core.a")
  add_dependencies(graphmine_infomap_worker graphmine_infomap_dependencies)
  install(TARGETS graphmine_infomap_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_graphmine_infomap_prefix}/share/graphmine/licenses/" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_graphmine_infomap_prefix}/graphmine-build.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME infomap.json)
  foreach(directory IN ITEMS src vendor scripts)
    file(GLOB_RECURSE inputs CONFIGURE_DEPENDS "${_graphmine_infomap_root}/upstream/${directory}/*.cpp"
         "${_graphmine_infomap_root}/upstream/${directory}/*.h" "${_graphmine_infomap_root}/upstream/${directory}/*.hpp"
         "${_graphmine_infomap_root}/upstream/${directory}/*.py")
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${inputs})
  endforeach()
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_graphmine_infomap_root}/upstream/CMakeLists.txt")
endif()
