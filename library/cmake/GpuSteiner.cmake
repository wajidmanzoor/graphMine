set(_gst_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gpusteiner")
set(_gst_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/gpu_steiner-61e2c94def74")
set(GRAPHMINE_GPUSTEINER_ARCHITECTURE "89" CACHE STRING "CUDA architecture for gpuSteiner")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_gst_dir}/PROVENANCE.json" "${_gst_dir}/SOURCE_LOCK.json" "${_gst_dir}/LICENSE" "${_gst_dir}/IIIT-H-NOTICES.txt"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/gpusteiner_worker.cu")
if(GRAPHMINE_WITH_GPUSTEINER)
  enable_language(CUDA)
  file(READ "${_gst_dir}/SOURCE_LOCK.json" _gst_lock)
  string(JSON _gst_count LENGTH "${_gst_lock}" files)
  math(EXPR _gst_last "${_gst_count} - 1")
  foreach(i RANGE ${_gst_last})
    string(JSON _name MEMBER "${_gst_lock}" files ${i})
    string(JSON _expected GET "${_gst_lock}" files "${_name}")
    file(SHA256 "${_gst_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "gpuSteiner source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_gst_src}/${_name}")
  endforeach()
  add_executable(graphmine_gpusteiner_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/gpusteiner_worker.cu")
  target_include_directories(graphmine_gpusteiner_worker PRIVATE "${_gst_src}")
  set_target_properties(graphmine_gpusteiner_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-gpusteiner CUDA_ARCHITECTURES "${GRAPHMINE_GPUSTEINER_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_gpusteiner_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_gst_dir}/PROVENANCE.json" "${_gst_dir}/SOURCE_LOCK.json" "${_gst_dir}/LICENSE" "${_gst_dir}/IIIT-H-NOTICES.txt"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/gpusteiner")
endif()
