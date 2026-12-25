set(_bcm_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/bootcmatchg")
set(_bcm_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/bootcmatch-e4636be91890")
set(GRAPHMINE_BOOTCMATCHG_ARCHITECTURE "89" CACHE STRING "CUDA architecture for BootCMatchG")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_bcm_dir}/PROVENANCE.json" "${_bcm_dir}/SOURCE_LOCK.json" "${_bcm_src}/LICENSE.txt"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/bootcmatchg_worker.cu")
if(GRAPHMINE_WITH_BOOTCMATCHG)
  enable_language(CUDA)
  file(READ "${_bcm_dir}/SOURCE_LOCK.json" _bcm_lock)
  string(JSON _bcm_count LENGTH "${_bcm_lock}" files)
  math(EXPR _bcm_last "${_bcm_count} - 1")
  foreach(i RANGE ${_bcm_last})
    string(JSON _name MEMBER "${_bcm_lock}" files ${i})
    string(JSON _expected GET "${_bcm_lock}" files "${_name}")
    file(SHA256 "${_bcm_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "BootCMatchG source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_bcm_src}/${_name}")
  endforeach()
  add_executable(graphmine_bootcmatchg_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/bootcmatchg_worker.cu")
  target_include_directories(graphmine_bootcmatchg_worker PRIVATE "${_bcm_src}/src")
  # Keep the original kernel's implicit warp-synchronous shared memory
  # assumptions by generating Pascal virtual instructions for this target.
  target_compile_options(graphmine_bootcmatchg_worker PRIVATE
      "--generate-code=arch=compute_60,code=sm_${GRAPHMINE_BOOTCMATCHG_ARCHITECTURE}")
  set_target_properties(graphmine_bootcmatchg_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-bootcmatchg CUDA_ARCHITECTURES OFF
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_bootcmatchg_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_bcm_dir}/PROVENANCE.json" "${_bcm_dir}/SOURCE_LOCK.json" "${_bcm_src}/LICENSE.txt"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/bootcmatchg")
endif()
