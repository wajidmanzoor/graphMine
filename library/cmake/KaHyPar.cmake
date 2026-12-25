set(_graphmine_kahypar_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/kahypar")
set(_graphmine_kahypar_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_kahypar_dependencies.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_graphmine_kahypar_root}/PROVENANCE.json" "${_graphmine_kahypar_builder}")
if(GRAPHMINE_WITH_KAHYPAR)
  enable_language(C)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH "Reusable verified native packages")
  set(_graphmine_kahypar_args --source-root "${_graphmine_kahypar_root}" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}"
      --cc "${CMAKE_C_COMPILER}" --cxx "${CMAKE_CXX_COMPILER}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_graphmine_kahypar_builder}" ${_graphmine_kahypar_args} --print-prefix
                  OUTPUT_VARIABLE _graphmine_kahypar_prefix OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_kahypar_dependencies
      COMMAND "${Python3_EXECUTABLE}" "${_graphmine_kahypar_builder}" ${_graphmine_kahypar_args}
      BYPRODUCTS "${_graphmine_kahypar_prefix}/lib/libkahypar.so" "${_graphmine_kahypar_prefix}/graphmine-build.json"
      COMMENT "Build or reuse verified pinned KaHyPar package" VERBATIM)
  file(READ "${_graphmine_kahypar_root}/upstream/config/cut_kKaHyPar_sea20.ini" _graphmine_kahypar_cut)
  file(READ "${_graphmine_kahypar_root}/upstream/config/km1_kKaHyPar_sea20.ini" _graphmine_kahypar_km1)
  file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/generated/kahypar_configs.hpp"
       "#pragma once\ninline constexpr char kahypar_cut_configuration[] = R\"GM(${_graphmine_kahypar_cut})GM\";\ninline constexpr char kahypar_km1_configuration[] = R\"GM(${_graphmine_kahypar_km1})GM\";\n")
  add_executable(graphmine_kahypar_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/kahypar_worker.cpp")
  set_target_properties(graphmine_kahypar_worker PROPERTIES OUTPUT_NAME graphmine-worker-kahypar
      BUILD_RPATH "${_graphmine_kahypar_prefix}/lib" INSTALL_RPATH "$ORIGIN/kahypar")
  target_compile_features(graphmine_kahypar_worker PRIVATE cxx_std_17)
  target_include_directories(graphmine_kahypar_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}" "${_graphmine_kahypar_prefix}/include" "${CMAKE_CURRENT_BINARY_DIR}/generated")
  target_link_libraries(graphmine_kahypar_worker PRIVATE "${_graphmine_kahypar_prefix}/lib/libkahypar.so")
  add_dependencies(graphmine_kahypar_worker graphmine_kahypar_dependencies)
  install(TARGETS graphmine_kahypar_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_graphmine_kahypar_prefix}/lib/" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine/kahypar"
          FILES_MATCHING PATTERN "*.so*")
  install(DIRECTORY "${_graphmine_kahypar_prefix}/share/graphmine/licenses/" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_graphmine_kahypar_prefix}/graphmine-build.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME kahypar.json)
  file(GLOB_RECURSE inputs CONFIGURE_DEPENDS "${_graphmine_kahypar_root}/upstream/*.cpp" "${_graphmine_kahypar_root}/upstream/*.h"
       "${_graphmine_kahypar_root}/upstream/*.ini" "${_graphmine_kahypar_root}/upstream/*.hpp" "${_graphmine_kahypar_root}/upstream/*.cmake" "${_graphmine_kahypar_root}/upstream/CMakeLists.txt")
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${inputs})
endif()
