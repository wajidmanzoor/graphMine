set(_bcc_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/fast-bcc-on-gpus")
set(_bcc_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/fast_bcc-147db5965350")
set(GRAPHMINE_FAST_BCC_ARCHITECTURE "89" CACHE STRING "CUDA architecture for Fast-BCC-Filter")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_bcc_dir}/PROVENANCE.json" "${_bcc_dir}/SOURCE_LOCK.json" "${_bcc_dir}/NOTICE.txt"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/fast_bcc_worker.cu")
if(GRAPHMINE_WITH_FAST_BCC)
  enable_language(CUDA)
  file(READ "${_bcc_dir}/SOURCE_LOCK.json" _bcc_lock)
  string(JSON _bcc_count LENGTH "${_bcc_lock}" files)
  math(EXPR _bcc_last "${_bcc_count} - 1")
  foreach(i RANGE ${_bcc_last})
    string(JSON _name MEMBER "${_bcc_lock}" files ${i})
    string(JSON _expected GET "${_bcc_lock}" files "${_name}")
    file(SHA256 "${_bcc_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "Fast-BCC source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_bcc_src}/${_name}")
  endforeach()
  set(_bcc_code "${_bcc_src}/gpu/with_filter")
  add_executable(graphmine_fast_bcc_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/fast_bcc_worker.cu"
      "${_bcc_code}/euler.cu" "${_bcc_code}/tags.cu"
      "${_bcc_code}/sparse_table_min.cu" "${_bcc_code}/sparse_table_max.cu")
  target_include_directories(graphmine_fast_bcc_worker PRIVATE "${_bcc_code}")
  set_target_properties(graphmine_fast_bcc_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-fast-bcc-on-gpus CUDA_ARCHITECTURES "${GRAPHMINE_FAST_BCC_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_fast_bcc_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_bcc_dir}/PROVENANCE.json" "${_bcc_dir}/SOURCE_LOCK.json" "${_bcc_dir}/NOTICE.txt"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/fast-bcc-on-gpus")
endif()
