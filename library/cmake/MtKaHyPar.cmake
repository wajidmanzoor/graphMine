set(_graphmine_mt_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/mt-kahypar")
set(_graphmine_mt_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_mt_kahypar_dependencies.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_graphmine_mt_root}/PROVENANCE.json" "${_graphmine_mt_builder}")
if(GRAPHMINE_WITH_MT_KAHYPAR OR GRAPHMINE_WITH_AXONCUDA)
  enable_language(C)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH "Reusable verified native packages")
  set(_graphmine_mt_args --source-root "${_graphmine_mt_root}" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}"
      --cc "${CMAKE_C_COMPILER}" --cxx "${CMAKE_CXX_COMPILER}")
  if(GRAPHMINE_WITH_AXONCUDA)
    list(APPEND _graphmine_mt_args --with-cli)
  endif()
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_graphmine_mt_builder}" ${_graphmine_mt_args} --print-prefix
                  OUTPUT_VARIABLE _graphmine_mt_prefix OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_mt_dependencies
      COMMAND "${Python3_EXECUTABLE}" "${_graphmine_mt_builder}" ${_graphmine_mt_args}
      BYPRODUCTS "${_graphmine_mt_prefix}/lib/libmtkahypar.so" "${_graphmine_mt_prefix}/graphmine-build.json"
      COMMENT "Build or reuse verified pinned Mt-KaHyPar package" VERBATIM)
  if(GRAPHMINE_WITH_MT_KAHYPAR)
    add_executable(graphmine_mt_kahypar_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/mt_kahypar_worker.cpp")
    set_target_properties(graphmine_mt_kahypar_worker PROPERTIES OUTPUT_NAME graphmine-worker-mt-kahypar
        BUILD_RPATH "${_graphmine_mt_prefix}/lib" INSTALL_RPATH "$ORIGIN/mt-kahypar")
    target_compile_features(graphmine_mt_kahypar_worker PRIVATE cxx_std_17)
    target_include_directories(graphmine_mt_kahypar_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}" "${_graphmine_mt_prefix}/include")
    target_link_libraries(graphmine_mt_kahypar_worker PRIVATE "${_graphmine_mt_prefix}/lib/libmtkahypar.so")
    add_dependencies(graphmine_mt_kahypar_worker graphmine_mt_dependencies)
    install(TARGETS graphmine_mt_kahypar_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
    install(DIRECTORY "${_graphmine_mt_prefix}/lib/" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine/mt-kahypar"
            FILES_MATCHING PATTERN "*.so*")
  endif()
  install(DIRECTORY "${_graphmine_mt_prefix}/share/graphmine/licenses/" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_graphmine_mt_prefix}/graphmine-build.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME mt-kahypar.json)
  file(GLOB_RECURSE inputs CONFIGURE_DEPENDS "${_graphmine_mt_root}/upstream/*.cpp" "${_graphmine_mt_root}/upstream/*.h"
       "${_graphmine_mt_root}/upstream/*.hpp" "${_graphmine_mt_root}/upstream/*.cmake" "${_graphmine_mt_root}/upstream/CMakeLists.txt")
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${inputs})
endif()
