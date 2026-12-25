# Called from library/runtime. Never fetch dependencies implicitly during a build.
set(_graphmine_networkit_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/networkit/upstream")
set(_graphmine_networkit_provenance "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/networkit/PROVENANCE.json")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_graphmine_networkit_provenance}" "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")

if(GRAPHMINE_WITH_NETWORKIT)
  find_package(Git REQUIRED)
  file(READ "${_graphmine_networkit_provenance}" _graphmine_networkit_manifest)
  foreach(part IN ITEMS "." "extlibs/tlx" "extlibs/ttmath" "extlibs/dhb")
    if(part STREQUAL ".")
      string(JSON expected GET "${_graphmine_networkit_manifest}" commit)
    else()
      string(JSON expected GET "${_graphmine_networkit_manifest}" dependencies "${part}" commit)
    endif()
    execute_process(COMMAND "${GIT_EXECUTABLE}" -C "${_graphmine_networkit_root}/${part}" rev-parse HEAD
                    OUTPUT_VARIABLE actual OUTPUT_STRIP_TRAILING_WHITESPACE RESULT_VARIABLE result
                    ERROR_QUIET)
    if(NOT result EQUAL 0 OR NOT actual STREQUAL expected)
      message(FATAL_ERROR "NetworKit ${part} must be initialized at ${expected}; see third_party/networkit/PROVENANCE.json")
    endif()
    execute_process(COMMAND "${GIT_EXECUTABLE}" -C "${_graphmine_networkit_root}/${part}"
                    status --porcelain --untracked-files=all -- .
                    OUTPUT_VARIABLE changes OUTPUT_STRIP_TRAILING_WHITESPACE RESULT_VARIABLE status_result)
    if(NOT status_result EQUAL 0 OR NOT changes STREQUAL "")
      message(FATAL_ERROR "NetworKit ${part} has changed or untracked sources; this integration requires the unchanged pin")
    endif()
  endforeach()
  set(NETWORKIT_STATIC ON CACHE BOOL "Static NetworKit worker dependency" FORCE)
  set(NETWORKIT_BUILD_TESTS OFF CACHE BOOL "Do not build upstream test programs" FORCE)
  set(NETWORKIT_NATIVE OFF CACHE BOOL "Keep the worker portable across supported CPUs" FORCE)
  set(NETWORKIT_QUIET_LOGGING ON CACHE BOOL "Keep the worker protocol separate from upstream logging" FORCE)
  set(NETWORKIT_PYTHON "" CACHE STRING "Native NetworKit only" FORCE)
  set(TLX_BUILD_TESTS OFF CACHE BOOL "Do not build TLX test programs" FORCE)
  set(DHB_BUILD_TESTS OFF CACHE BOOL "Do not build DHB test programs" FORCE)
  # Upstream's NETWORKIT_STATIC path uses BUILD_SHARED_LIBS to select the target
  # type. Scope that setting to this directory while preserving the caller's value.
  set(_graphmine_previous_shared "${BUILD_SHARED_LIBS}")
  set(BUILD_SHARED_LIBS OFF)
  add_subdirectory("${_graphmine_networkit_root}" "${CMAKE_CURRENT_BINARY_DIR}/networkit" EXCLUDE_FROM_ALL)
  set(BUILD_SHARED_LIBS "${_graphmine_previous_shared}")
  add_executable(graphmine_networkit_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/networkit_worker.cpp")
  set_target_properties(graphmine_networkit_worker PROPERTIES OUTPUT_NAME graphmine-worker-networkit)
  target_compile_features(graphmine_networkit_worker PRIVATE cxx_std_20)
  target_include_directories(graphmine_networkit_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_networkit_worker PRIVATE networkit)
  install(TARGETS graphmine_networkit_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_graphmine_networkit_root}/License.txt"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/networkit")
  install(FILES "${_graphmine_networkit_root}/extlibs/tlx/LICENSE"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/networkit/tlx")
  install(FILES "${_graphmine_networkit_root}/extlibs/ttmath/COPYRIGHT"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/networkit/ttmath")
  install(FILES "${_graphmine_networkit_root}/extlibs/dhb/LICENSE"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/networkit/dhb")
  file(GLOB_RECURSE _graphmine_networkit_inputs CONFIGURE_DEPENDS
       "${_graphmine_networkit_root}/include/*.hpp" "${_graphmine_networkit_root}/networkit/cpp/*.cpp"
       "${_graphmine_networkit_root}/networkit/cpp/*.hpp" "${_graphmine_networkit_root}/extlibs/*.h"
       "${_graphmine_networkit_root}/extlibs/*.hpp" "${_graphmine_networkit_root}/extlibs/*.cpp"
       "${_graphmine_networkit_root}/*.cmake" "${_graphmine_networkit_root}/CMakeLists.txt"
       "${_graphmine_networkit_root}/extlibs/*/CMakeLists.txt")
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${_graphmine_networkit_inputs})
endif()
