set(_gbbs_source "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gbbs")
file(GLOB_RECURSE _gbbs_inputs CONFIGURE_DEPENDS "${_gbbs_source}/*")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}" ${_gbbs_inputs}
     "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_GBBS)
  # Include non-build inputs in the pin check. Upstream ignore rules can
  # otherwise hide missing files while the worker still builds successfully.
  file(READ "${_gbbs_source}/SOURCE_LOCK.json" _gbbs_lock)
  string(JSON _gbbs_files GET "${_gbbs_lock}" files)
  string(JSON _gbbs_count LENGTH "${_gbbs_files}")
  math(EXPR _gbbs_last "${_gbbs_count} - 1")
  foreach(_idx RANGE ${_gbbs_last})
    string(JSON _name MEMBER "${_gbbs_files}" ${_idx})
    string(JSON _expected GET "${_gbbs_files}" "${_name}")
    file(SHA256 "${_gbbs_source}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "GBBS source verification failed for ${_name}")
    endif()
  endforeach()
  find_package(Threads REQUIRED)
  add_executable(graphmine_gbbs_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/gbbs_worker.cpp"
    "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/gbbs_trace.cpp"
    "${_gbbs_source}/upstream/gbbs/helpers/undirected_edge.cc"
    "${_gbbs_source}/upstream/benchmarks/SCAN/Naive/scan_helpers.cc")
  set_target_properties(graphmine_gbbs_worker PROPERTIES OUTPUT_NAME graphmine-worker-gbbs)
  target_compile_features(graphmine_gbbs_worker PRIVATE cxx_std_17)
  target_compile_definitions(graphmine_gbbs_worker PRIVATE PARLAY_SEQUENTIAL)
  target_include_directories(graphmine_gbbs_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}"
    "${_gbbs_source}/upstream" "${_gbbs_source}/parlaylib/include")
  target_link_libraries(graphmine_gbbs_worker PRIVATE Threads::Threads atomic)
  install(TARGETS graphmine_gbbs_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_gbbs_source}/upstream/LICENSE" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses" RENAME GBBS-MIT.txt)
  install(FILES "${_gbbs_source}/parlaylib/LICENSE" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses" RENAME ParlayLib-MIT.txt)
  install(FILES "${_gbbs_source}/SOURCE_LOCK.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME gbbs-sources.json)
endif()
