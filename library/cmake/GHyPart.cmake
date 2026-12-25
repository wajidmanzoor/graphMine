set(_ghy_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/ghypart")
get_filename_component(_ghy_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/ghypart-97b517195c16" ABSOLUTE)
set(_ghy_stage "${CMAKE_CURRENT_BINARY_DIR}/ghypart")
set(GRAPHMINE_GHYPART_ARCHITECTURE "89" CACHE STRING "CUDA architecture for gHyPart")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_ghy_dir}/PROVENANCE.json" "${_ghy_dir}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/ghypart_worker.cu"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/ghypart_zero.cuh")
if(GRAPHMINE_WITH_GHYPART)
  enable_language(CUDA)
  find_package(CUDAToolkit REQUIRED)
  find_package(OpenMP REQUIRED COMPONENTS CXX)
  file(READ "${_ghy_dir}/SOURCE_LOCK.json" _ghy_lock)
  string(JSON _ghy_count LENGTH "${_ghy_lock}" files)
  math(EXPR _ghy_last "${_ghy_count} - 1")
  set(_ghy_units)
  foreach(i RANGE ${_ghy_last})
    string(JSON _name MEMBER "${_ghy_lock}" files ${i})
    string(JSON _expected GET "${_ghy_lock}" files "${_name}")
    file(SHA256 "${_ghy_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "gHyPart source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_ghy_src}/${_name}")
    if(_name STREQUAL "include/graph.h")
      # The four unused statistics have a different long double ABI in device code,
      # causing kernels to read null/invalid pointers from the following fields.
      file(READ "${_ghy_src}/${_name}" _ghy_header)
      foreach(field avgHedgeSize sdHedgeSize avgHNdegree sdHNdegree)
        string(REPLACE "long double ${field} =" "double ${field} =" _ghy_header "${_ghy_header}")
      endforeach()
      file(CONFIGURE OUTPUT "${_ghy_stage}/${_name}" CONTENT "${_ghy_header}" @ONLY)
    else()
      configure_file("${_ghy_src}/${_name}" "${_ghy_stage}/${_name}" COPYONLY)
    endif()
    if(_name MATCHES "^(kernels|use_uvm_impl|utility)/.*[.]c[uc]$")
      list(APPEND _ghy_units "${_ghy_stage}/${_name}")
    endif()
  endforeach()
  add_executable(graphmine_ghypart_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/ghypart_worker.cu" ${_ghy_units})
  target_include_directories(graphmine_ghypart_worker PRIVATE
    "${_ghy_stage}" "${_ghy_stage}/kernels" "${_ghy_stage}/include" "${_ghy_stage}/utility"
    "${_ghy_stage}/no_uvm_impl" "${_ghy_stage}/use_uvm_impl")
  target_compile_options(graphmine_ghypart_worker PRIVATE
    "$<$<COMPILE_LANGUAGE:CUDA>:--pre-include=${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/ghypart_zero.cuh>")
  target_link_libraries(graphmine_ghypart_worker PRIVATE stdc++fs CUDA::cusparse OpenMP::OpenMP_CXX)
  set_target_properties(graphmine_ghypart_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-ghypart CUDA_ARCHITECTURES "${GRAPHMINE_GHYPART_ARCHITECTURE}"
      CXX_STANDARD 17 CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_ghypart_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_ghy_dir}/PROVENANCE.json" "${_ghy_dir}/SOURCE_LOCK.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/ghypart")
endif()
