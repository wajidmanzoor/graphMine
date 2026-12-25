set(_ripples_source "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/ripples")
set(_ripples_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_ripples_dependencies.py")
file(GLOB_RECURSE _ripples_inputs CONFIGURE_DEPENDS "${_ripples_source}/*")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}" "${_ripples_builder}" ${_ripples_inputs}
     "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_RIPPLES OR GRAPHMINE_WITH_CURIPPLES)
  enable_language(C)
  find_package(OpenMP REQUIRED COMPONENTS CXX)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH "Verified native packages")
  set(_ripples_args --source "${_ripples_source}" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}"
                   --cc "${CMAKE_C_COMPILER}" --cxx "${CMAKE_CXX_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_ripples_builder}" ${_ripples_args} --print-prefix
      OUTPUT_VARIABLE _ripples_prefix OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_ripples_dependency
      COMMAND "${Python3_EXECUTABLE}" "${_ripples_builder}" ${_ripples_args}
      BYPRODUCTS "${_ripples_prefix}/lib/libtrng4.a" "${_ripples_prefix}/lib/libspdlog.a" "${_ripples_prefix}/lib/libfmt.a")
  if(GRAPHMINE_WITH_RIPPLES)
    add_executable(graphmine_ripples_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/ripples_worker.cpp")
    set_target_properties(graphmine_ripples_worker PROPERTIES OUTPUT_NAME graphmine-worker-ripples)
    target_compile_features(graphmine_ripples_worker PRIVATE cxx_std_17)
    target_compile_definitions(graphmine_ripples_worker PRIVATE SPDLOG_COMPILED_LIB SPDLOG_FMT_EXTERNAL)
    target_include_directories(graphmine_ripples_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}"
      "${_ripples_source}/upstream/include" "${_ripples_source}/CLI11/include" "${_ripples_source}/json/single_include"
      "${_ripples_prefix}/trng4-16a7aa2f5b8e404fcf77da2fcab0b652678a43b5" "${_ripples_prefix}/generated"
      "${_ripples_prefix}/spdlog-ad0e89cbfb4d0c1ce4d097e134eb7be67baebb36/include"
      "${_ripples_prefix}/fmt-a33701196adfad74917046096bf5a2aa0ab0bb50/include")
    target_link_libraries(graphmine_ripples_worker PRIVATE "${_ripples_prefix}/lib/libtrng4.a"
      "${_ripples_prefix}/lib/libspdlog.a" "${_ripples_prefix}/lib/libfmt.a" OpenMP::OpenMP_CXX)
    add_dependencies(graphmine_ripples_worker graphmine_ripples_dependency)
    install(TARGETS graphmine_ripples_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  endif()
  install(DIRECTORY "${_ripples_prefix}/licenses/" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_ripples_prefix}/graphmine-build.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME ripples.json)
endif()
