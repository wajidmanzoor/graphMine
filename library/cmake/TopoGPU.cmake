set(_tg_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/topogpu")
set(_tg_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/topogpu-0f39a80e874d")
set(GRAPHMINE_TOPOGPU_ARCHITECTURE "89" CACHE STRING "CUDA architecture for TopoGPU")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_tg_dir}/PROVENANCE.json" "${_tg_dir}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/topogpu_worker.cu")
if(GRAPHMINE_WITH_TOPOGPU)
  enable_language(CUDA)
  find_package(CUDAToolkit REQUIRED)
  file(READ "${_tg_dir}/SOURCE_LOCK.json" _tg_lock)
  string(JSON _tg_n LENGTH "${_tg_lock}" files)
  math(EXPR _tg_last "${_tg_n} - 1")
  foreach(i RANGE ${_tg_last})
    string(JSON _name MEMBER "${_tg_lock}" files ${i})
    string(JSON _expected GET "${_tg_lock}" files "${_name}")
    file(SHA256 "${_tg_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "TopoGPU source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_tg_src}/${_name}")
  endforeach()
  add_executable(graphmine_topogpu_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/topogpu_worker.cu")
  target_include_directories(graphmine_topogpu_worker PRIVATE "${_tg_src}/src" "${_tg_src}/third_party")
  target_compile_options(graphmine_topogpu_worker PRIVATE -lineinfo)
  target_link_libraries(graphmine_topogpu_worker PRIVATE CUDA::cudart)
  set_target_properties(graphmine_topogpu_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-topogpu CUDA_ARCHITECTURES "${GRAPHMINE_TOPOGPU_ARCHITECTURE}"
      CUDA_RUNTIME_LIBRARY Shared CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_topogpu_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_tg_dir}/PROVENANCE.json" "${_tg_dir}/SOURCE_LOCK.json" "${_tg_src}/LICENSE"
          "${_tg_src}/third_party/CTPL_LICENSE" "${_tg_src}/THIRD_PARTY_LICENSES.md" "${_tg_src}/CITATION.cff"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/topogpu")
endif()
