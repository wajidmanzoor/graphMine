set(_mm_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/matchmaker2")
set(_mm_src "${_mm_dir}/upstream")
set(GRAPHMINE_MATCHMAKER2_ARCHITECTURE "89" CACHE STRING "CUDA architecture for MATCHMAKER2")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_mm_dir}/PROVENANCE.json" "${_mm_dir}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/matchmaker2_worker.cpp")
if(GRAPHMINE_WITH_MATCHMAKER2)
  enable_language(CUDA)
  file(READ "${_mm_dir}/SOURCE_LOCK.json" _mm_lock)
  string(JSON _mm_count LENGTH "${_mm_lock}" files)
  math(EXPR _mm_last "${_mm_count} - 1")
  foreach(i RANGE ${_mm_last})
    string(JSON _name MEMBER "${_mm_lock}" files ${i})
    string(JSON _expected GET "${_mm_lock}" files "${_name}")
    file(SHA256 "${_mm_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "MATCHMAKER2 source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_mm_src}/${_name}")
  endforeach()
  string(JSON _expected GET "${_mm_lock}" gpl_text)
  file(SHA256 "${_mm_dir}/GPL-3" _actual)
  if(NOT _expected STREQUAL _actual)
    message(FATAL_ERROR "Matchmaker2 license text mismatch")
  endif()
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_mm_dir}/GPL-3")
  find_package(CUDAToolkit REQUIRED)
  add_executable(graphmine_matchmaker2_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/matchmaker2_worker.cpp"
                 "${_mm_src}/main.cpp" "${_mm_src}/cudaBFS.cu")
  # Retain the APFB routine from the authors' driver, dropping the dormant
  # experiment main, file readers and unused CPU and GPU entrypoints.
  set_source_files_properties("${_mm_src}/main.cpp" PROPERTIES
      COMPILE_DEFINITIONS "main=matchmaker_example_main"
      COMPILE_OPTIONS "-ffunction-sections;-fdata-sections")
  target_compile_options(graphmine_matchmaker2_worker PRIVATE "$<$<COMPILE_LANGUAGE:CUDA>:-lineinfo>")
  target_link_libraries(graphmine_matchmaker2_worker PRIVATE CUDA::cudart)
  target_link_options(graphmine_matchmaker2_worker PRIVATE "-Wl,--gc-sections")
  set_target_properties(graphmine_matchmaker2_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-matchmaker2 CUDA_ARCHITECTURES "${GRAPHMINE_MATCHMAKER2_ARCHITECTURE}"
      LINKER_LANGUAGE CXX CUDA_RUNTIME_LIBRARY Shared CXX_STANDARD 17 CXX_STANDARD_REQUIRED YES
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_matchmaker2_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_mm_dir}/PROVENANCE.json" "${_mm_dir}/SOURCE_LOCK.json" "${_mm_src}/LICENSE.txt"
          "${_mm_src}/README.txt" "${_mm_dir}/GPL-3"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/matchmaker2")
endif()
