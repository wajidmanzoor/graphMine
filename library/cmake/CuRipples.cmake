set(_cr_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/curipples")
set(_cr_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/curipples-82b20dc261ea")
set(GRAPHMINE_CURIPPLES_ARCHITECTURE "89" CACHE STRING "CUDA architecture for cuRipples")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_cr_dir}/PROVENANCE.json" "${_cr_dir}/SOURCE_LOCK.json" "${_cr_src}/LICENSE.rst"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/curipples_worker.cu")
if(GRAPHMINE_WITH_CURIPPLES)
  enable_language(CUDA)
  file(READ "${_cr_dir}/SOURCE_LOCK.json" _cr_lock)
  string(JSON _cr_count LENGTH "${_cr_lock}" files)
  math(EXPR _cr_last "${_cr_count} - 1")
  foreach(i RANGE ${_cr_last})
    string(JSON _name MEMBER "${_cr_lock}" files ${i})
    string(JSON _expected GET "${_cr_lock}" files "${_name}")
    file(SHA256 "${_cr_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "cuRipples source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_cr_src}/${_name}")
  endforeach()
  string(JSON _expected GET "${_cr_lock}" dependency_lock_sha256)
  file(SHA256 "${_ripples_source}/SOURCE_LOCK.json" _actual)
  if(NOT _expected STREQUAL _actual)
    message(FATAL_ERROR "cuRipples requires matching pinned Ripples dependencies")
  endif()
  # Avoid forming an iterator past one-past-the-end in the final partial
  # batch. Keep the same begin and end for the GPU worker in both models.
  set(_cr_header "ripples/streaming_rrr_generator.h")
  file(READ "${_cr_src}/include/${_cr_header}" _cr_code)
  foreach(inc IN ITEMS "batch_size_lt" "batch_size - num_paused")
    string(REPLACE "std::advance(last, ${inc});"
      "std::advance(last, std::min<size_t>(std::distance(first, end), ${inc}));"
      _cr_code "${_cr_code}")
  endforeach()
  set(_cr_stage "${CMAKE_CURRENT_BINARY_DIR}/curipples-include")
  file(GENERATE OUTPUT "${_cr_stage}/${_cr_header}" CONTENT "${_cr_code}")
  # Direct initialization also considers the host-only explicit seeding
  # constructor of TRNG. Copy-initialize the per-lane state on CUDA.
  set(_cr_bfs "ripples/gpu/bfs_kernels.h")
  file(READ "${_cr_src}/include/${_cr_bfs}" _cr_kernels)
  foreach(idx IN ITEMS "vertex_id" "bid")
    string(REPLACE "auto generator(d_trng_states[${idx}]);" "auto generator = d_trng_states[${idx}];"
      _cr_kernels "${_cr_kernels}")
  endforeach()
  file(GENERATE OUTPUT "${_cr_stage}/${_cr_bfs}" CONTENT "${_cr_kernels}")
  set(_cr_units "")
  foreach(name IN ITEMS gpu_graph.cc lt_kernel.cc find_most_influential.cc generate_rrr_sets.cc cuda_utils.cu)
    list(APPEND _cr_units "${_cr_src}/src/gpu/${name}")
  endforeach()
  set_source_files_properties(${_cr_units} PROPERTIES LANGUAGE CUDA)
  add_executable(graphmine_curipples_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/curipples_worker.cu" ${_cr_units})
  target_include_directories(graphmine_curipples_worker PRIVATE
      "${_cr_stage}" "${_cr_src}/include" "${_ripples_source}/CLI11/include" "${_ripples_source}/json/single_include"
      "${_ripples_prefix}/trng4-16a7aa2f5b8e404fcf77da2fcab0b652678a43b5" "${_ripples_prefix}/generated"
      "${_ripples_prefix}/spdlog-ad0e89cbfb4d0c1ce4d097e134eb7be67baebb36/include"
      "${_ripples_prefix}/fmt-a33701196adfad74917046096bf5a2aa0ab0bb50/include")
  target_compile_definitions(graphmine_curipples_worker PRIVATE RIPPLES_ENABLE_CUDA=1
      RIPPLES_ENABLE_FLOAT_WEIGHTS=1 REORDERING=1 SORTING=1 SPDLOG_COMPILED_LIB SPDLOG_FMT_EXTERNAL)
  target_compile_options(graphmine_curipples_worker PRIVATE
      --expt-relaxed-constexpr --extended-lambda -Xcompiler=-fopenmp)
  target_link_libraries(graphmine_curipples_worker PRIVATE "${_ripples_prefix}/lib/libtrng4.a"
      "${_ripples_prefix}/lib/libspdlog.a" "${_ripples_prefix}/lib/libfmt.a" OpenMP::OpenMP_CXX)
  set_target_properties(graphmine_curipples_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-curipples CUDA_ARCHITECTURES "${GRAPHMINE_CURIPPLES_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON CUDA_SEPARABLE_COMPILATION ON)
  add_dependencies(graphmine_curipples_worker graphmine_ripples_dependency)
  install(TARGETS graphmine_curipples_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_cr_dir}/PROVENANCE.json" "${_cr_dir}/SOURCE_LOCK.json" "${_cr_src}/LICENSE.rst"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/curipples")
endif()
