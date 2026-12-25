set(_gunrock_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gunrock")
set(_gunrock_source "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/gunrock-748f79e66cc2")
set(GRAPHMINE_GUNROCK_ARCHITECTURE "89" CACHE STRING "Gunrock worker CUDA architecture")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_gunrock_root}/PROVENANCE.json" "${_gunrock_root}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/gunrock_worker.cu")
if(GRAPHMINE_WITH_GUNROCK)
  enable_language(CUDA)
  file(READ "${_gunrock_root}/SOURCE_LOCK.json" _gunrock_lock)
  string(JSON _gunrock_n LENGTH "${_gunrock_lock}" files)
  math(EXPR _gunrock_last "${_gunrock_n}-1")
  foreach(i RANGE ${_gunrock_last})
    string(JSON _name MEMBER "${_gunrock_lock}" files ${i})
    string(JSON _expected GET "${_gunrock_lock}" files "${_name}")
    set(_file "${_gunrock_source}/${_name}")
    file(SHA256 "${_file}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "Gunrock source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_file}")
  endforeach()
  add_executable(graphmine_gunrock_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/gunrock_worker.cu")
  set_target_properties(graphmine_gunrock_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-gunrock CUDA_ARCHITECTURES "${GRAPHMINE_GUNROCK_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  target_include_directories(graphmine_gunrock_worker PRIVATE "${_gunrock_source}/include")
  target_compile_definitions(graphmine_gunrock_worker PRIVATE SM_TARGET=${GRAPHMINE_GUNROCK_ARCHITECTURE}
      __HIP_PLATFORM_NVIDIA__ HIP_BACKEND=1 ESSENTIALS_BACKEND="NVIDIA")
  target_compile_options(graphmine_gunrock_worker PRIVATE --extended-lambda --expt-relaxed-constexpr)
  install(TARGETS graphmine_gunrock_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_gunrock_source}/LICENSE" "${_gunrock_root}/PROVENANCE.json" "${_gunrock_root}/SOURCE_LOCK.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/gunrock")
endif()
