set(_fp_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/fastpartitioner")
set(_fp_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/fastpartitioner-6697fcbe5bd9")
set(GRAPHMINE_FASTPARTITIONER_ARCHITECTURE "89" CACHE STRING "CUDA architecture for FastPartitioner")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_fp_dir}/PROVENANCE.json" "${_fp_dir}/SOURCE_LOCK.json" "${_fp_src}/LICENSE"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/fastpartitioner_worker.cu")
if(GRAPHMINE_WITH_FASTPARTITIONER)
  enable_language(CUDA)
  file(READ "${_fp_dir}/SOURCE_LOCK.json" _fp_lock)
  string(JSON _fp_count LENGTH "${_fp_lock}" files)
  math(EXPR _fp_last "${_fp_count} - 1")
  foreach(i RANGE ${_fp_last})
    string(JSON _name MEMBER "${_fp_lock}" files ${i})
    string(JSON _expected GET "${_fp_lock}" files "${_name}")
    file(SHA256 "${_fp_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "FastPartitioner source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_fp_src}/${_name}")
  endforeach()
  add_executable(graphmine_fastpartitioner_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/fastpartitioner_worker.cu")
  target_include_directories(graphmine_fastpartitioner_worker PRIVATE "${_fp_src}")
  set_target_properties(graphmine_fastpartitioner_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-fastpartitioner CUDA_ARCHITECTURES "${GRAPHMINE_FASTPARTITIONER_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_fastpartitioner_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_fp_dir}/PROVENANCE.json" "${_fp_dir}/SOURCE_LOCK.json" "${_fp_src}/LICENSE"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/fastpartitioner")
endif()
