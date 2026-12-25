set(_nauty_source "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/nauty")
set(_nauty_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_nauty_dependency.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}" "${_nauty_builder}"
     "${_nauty_source}/PROVENANCE.json" "${_nauty_source}/nauty2_9_3.tar.gz"
     "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_NAUTY)
  enable_language(C)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH "Verified native packages")
  set(_nauty_args --source "${_nauty_source}" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --cc "${CMAKE_C_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_nauty_builder}" ${_nauty_args} --print-prefix
      OUTPUT_VARIABLE _nauty_prefix OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_nauty_dependency
      COMMAND "${Python3_EXECUTABLE}" "${_nauty_builder}" ${_nauty_args}
      BYPRODUCTS "${_nauty_prefix}/lib/libnauty.a" "${_nauty_prefix}/include/nauty.h" "${_nauty_prefix}/include/traces.h"
      COMMENT "Build or reuse verified pinned nauty" VERBATIM)
  add_executable(graphmine_nauty_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/nauty_worker.cpp")
  set_target_properties(graphmine_nauty_worker PROPERTIES OUTPUT_NAME graphmine-worker-nauty)
  target_compile_features(graphmine_nauty_worker PRIVATE cxx_std_17)
  target_include_directories(graphmine_nauty_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}" "${_nauty_prefix}/include")
  target_link_libraries(graphmine_nauty_worker PRIVATE "${_nauty_prefix}/lib/libnauty.a" m)
  add_dependencies(graphmine_nauty_worker graphmine_nauty_dependency)
  install(TARGETS graphmine_nauty_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_nauty_prefix}/share/graphmine/licenses/" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_nauty_prefix}/graphmine-build.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME nauty.json)
endif()
