set(_gt_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gbbs-ktruss")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_gt_root}/PROVENANCE.json" "${_gt_root}/SOURCE_LOCK.json")
if(GRAPHMINE_WITH_GBBS_KTRUSS)
  file(READ "${_gt_root}/SOURCE_LOCK.json" _gt_lock)
  foreach(_part IN ITEMS files parlay_files)
    set(_gt_dir "${_gt_root}/upstream")
    if(_part STREQUAL "parlay_files")
      set(_gt_dir "${_gt_root}/parlaylib")
    endif()
    string(JSON _gt_count LENGTH "${_gt_lock}" "${_part}")
    math(EXPR _gt_last "${_gt_count} - 1")
    foreach(_i RANGE ${_gt_last})
      string(JSON _name MEMBER "${_gt_lock}" "${_part}" ${_i})
      string(JSON _expected GET "${_gt_lock}" "${_part}" "${_name}")
      file(SHA256 "${_gt_dir}/${_name}" _actual)
      if(NOT _expected STREQUAL _actual)
        message(FATAL_ERROR "GBBS KTruss source mismatch for ${_name}")
      endif()
      list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_gt_dir}/${_name}")
    endforeach()
  endforeach()
  find_package(Threads REQUIRED)
  set(_gt_truss "${_gt_root}/upstream/benchmarks/KTruss")
  set(_gt_stage "${CMAKE_CURRENT_BINARY_DIR}/gbbs-ktruss-source")
  file(MAKE_DIRECTORY "${_gt_stage}")
  # Observe bucket membership without changing how a bucket is chosen,
  # decremented or processed. Release the raw arrays after the last use.
  file(READ "${_gt_truss}/KTruss.h" _gt_source)
  # make_buckets takes D by value but buckets stores D&. Use the same
  # constructor on get_bkt directly so the delayed sequence stays alive.
  string(REPLACE "auto b = make_buckets<edge_t, bucket_t>("
      "gbbs::buckets<decltype(get_bkt), edge_t, bucket_t> b("
      _gt_source "${_gt_source}")
  string(REPLACE "    uintE k = bkt.id;" [=[    uintE k = bkt.id;
    for (size_t j = 0; j < rem_edges.size(); ++j) {
      auto id = rem_edges[j];
      ::removed_edges.push_back({trussness_multi.u_for_id(id),
                                 std::get<0>(trussness_multi.big_table[id]), k});
    }]=] _gt_source "${_gt_source}")
  string(REPLACE "  peeling_t.stop();" [=[  gbbs::free_array(trussness_multi.tables, trussness_multi.n);
  gbbs::free_array(trussness_multi.big_table, trussness_multi.big_size);
  peeling_t.stop();]=] _gt_source "${_gt_source}")
  file(CONFIGURE OUTPUT "${_gt_stage}/KTruss.h" CONTENT "${_gt_source}" @ONLY)
  # parlay::log2_up(0) is 64 on this toolchain. Avoid a shift by 64 for
  # vertices that have no higher-numbered neighbour.
  file(READ "${_gt_truss}/truss_utils.h" _gt_source)
  string(REPLACE "1 << parlay::log2_up((size_t)(table_elms * 1.2))"
      "table_elms ? (size_t{1} << parlay::log2_up((size_t)(table_elms * 1.2))) : size_t{1}"
      _gt_source "${_gt_source}")
  file(CONFIGURE OUTPUT "${_gt_stage}/truss_utils.h" CONTENT "${_gt_source}" @ONLY)
  add_executable(graphmine_gbbs_ktruss_worker thirdparty/gbbs_ktruss_worker.cpp)
  set_target_properties(graphmine_gbbs_ktruss_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-gbbs-ktruss CXX_STANDARD 17 CXX_STANDARD_REQUIRED ON)
  target_include_directories(graphmine_gbbs_ktruss_worker PRIVATE
      "${_gt_stage}" "${_gt_root}/upstream" "${_gt_root}/parlaylib/include")
  target_compile_definitions(graphmine_gbbs_ktruss_worker PRIVATE PARLAY_SEQUENTIAL PARLAY_USE_STD_ALLOC LONG AMORTIZEDPD USEMALLOC NDEBUG)
  target_compile_options(graphmine_gbbs_ktruss_worker PRIVATE -mcx16 -fvisibility=hidden)
  target_link_libraries(graphmine_gbbs_ktruss_worker PRIVATE Threads::Threads atomic)
  install(TARGETS graphmine_gbbs_ktruss_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  set(_gt_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/gbbs-ktruss")
  install(FILES "${_gt_root}/upstream/LICENSE" "${_gt_root}/PROVENANCE.json" "${_gt_root}/SOURCE_LOCK.json"
          DESTINATION "${_gt_licenses}")
  install(FILES "${_gt_root}/parlaylib/LICENSE" DESTINATION "${_gt_licenses}" RENAME LICENSE-ParlayLib)
endif()
