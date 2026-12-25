set(_cs_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/c-saw")
set(_cs_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/csaw-d91ff3ac896a")
set(GRAPHMINE_CSAW_ARCHITECTURE "89" CACHE STRING "CUDA architecture for C-SAW")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_cs_dir}/descriptors.patch" "${_cs_dir}/PROVENANCE.json" "${_cs_dir}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/csaw_worker.cu")
if(GRAPHMINE_WITH_CSAW)
  enable_language(CUDA)
  file(READ "${_cs_dir}/SOURCE_LOCK.json" _cs_lock)
  string(JSON _cs_count LENGTH "${_cs_lock}" files)
  math(EXPR _cs_last "${_cs_count} - 1")
  foreach(i RANGE ${_cs_last})
    string(JSON _name MEMBER "${_cs_lock}" files ${i})
    string(JSON _expected GET "${_cs_lock}" files "${_name}")
    file(SHA256 "${_cs_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "C-SAW source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_cs_src}/${_name}")
  endforeach()
  find_program(GRAPHMINE_CSAW_PATCH patch REQUIRED)
  set(_descriptors "${CMAKE_CURRENT_BINARY_DIR}/csaw")
  file(MAKE_DIRECTORY "${_descriptors}")
  foreach(_file IN ITEMS gpu_graph.cuh sample_class.cuh)
    configure_file("${_cs_src}/non-stream/${_file}" "${_descriptors}/${_file}" COPYONLY)
  endforeach()
  execute_process(COMMAND "${GRAPHMINE_CSAW_PATCH}" --batch --fuzz=0 -p1 -i "${_cs_dir}/descriptors.patch"
      WORKING_DIRECTORY "${_descriptors}" COMMAND_ERROR_IS_FATAL ANY)
  add_executable(graphmine_csaw_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/csaw_worker.cu")
  target_include_directories(graphmine_csaw_worker PRIVATE
      "${CMAKE_CURRENT_BINARY_DIR}/csaw" "${_cs_src}/non-stream")
  target_compile_options(graphmine_csaw_worker PRIVATE --expt-relaxed-constexpr -lineinfo)
  set_target_properties(graphmine_csaw_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-c-saw CUDA_ARCHITECTURES "${GRAPHMINE_CSAW_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_csaw_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_cs_dir}/descriptors.patch" "${_cs_dir}/PROVENANCE.json" "${_cs_dir}/SOURCE_LOCK.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/c-saw")
endif()
