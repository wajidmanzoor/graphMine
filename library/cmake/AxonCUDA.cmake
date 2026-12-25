set(_axon_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/axoncuda")
get_filename_component(_axon_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/axon_cuda-48bf283f7a37" ABSOLUTE)
set(_axon_stage "${CMAKE_CURRENT_BINARY_DIR}/axoncuda")
set(GRAPHMINE_AXONCUDA_ARCHITECTURE "89" CACHE STRING "CUDA architecture for AxonCUDA")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_axon_dir}/PROVENANCE.json" "${_axon_dir}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/axoncuda_worker.cu"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/axoncuda_init.cpp")
if(GRAPHMINE_WITH_AXONCUDA)
  enable_language(CUDA)
  find_package(CUDAToolkit REQUIRED)
  find_package(OpenMP REQUIRED COMPONENTS CXX)
  file(READ "${_axon_dir}/SOURCE_LOCK.json" _axon_lock)
  string(JSON _axon_count LENGTH "${_axon_lock}" files)
  math(EXPR _axon_last "${_axon_count} - 1")
  set(_axon_units)
  foreach(i RANGE ${_axon_last})
    string(JSON _name MEMBER "${_axon_lock}" files ${i})
    string(JSON _expected GET "${_axon_lock}" files "${_name}")
    file(SHA256 "${_axon_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "AxonCUDA source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_axon_src}/${_name}")
    if(_name STREQUAL "sources/init_part.cu")
      file(READ "${_axon_src}/${_name}" _axon_init)
      string(REPLACE "std::system(command.str().c_str())" "graphmine_axoncuda_initialize(command.str())"
             _axon_init "${_axon_init}")
      file(CONFIGURE OUTPUT "${_axon_stage}/init_part.cu"
           CONTENT "#include <string>\nint graphmine_axoncuda_initialize(const std::string&);\n${_axon_init}" @ONLY)
      list(APPEND _axon_units "${_axon_stage}/init_part.cu")
    elseif(_name MATCHES "^(kernels|sources)/.*[.](cu|cpp)$" AND NOT _name STREQUAL "sources/main.cu")
      list(APPEND _axon_units "${_axon_src}/${_name}")
    endif()
  endforeach()
  add_executable(graphmine_axoncuda_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/axoncuda_worker.cu"
    "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/axoncuda_init.cpp" ${_axon_units})
  target_include_directories(graphmine_axoncuda_worker PRIVATE
    "${_axon_src}" "${_axon_src}/headers" "${_axon_src}/includes")
  target_compile_options(graphmine_axoncuda_worker PRIVATE -UNDEBUG
    "$<$<COMPILE_LANGUAGE:CUDA>:--extended-lambda;--pre-include=iomanip;-Xcompiler=-fopenmp>")
  target_link_libraries(graphmine_axoncuda_worker PRIVATE CUDA::cudart OpenMP::OpenMP_CXX)
  set_target_properties(graphmine_axoncuda_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-axoncuda CUDA_ARCHITECTURES "${GRAPHMINE_AXONCUDA_ARCHITECTURE}"
      CXX_STANDARD 20 CUDA_STANDARD 20 CUDA_STANDARD_REQUIRED ON CUDA_SEPARABLE_COMPILATION ON)
  # Run only the verified initializer, colocated with its own TBB dependencies.
  set(_axon_cli_files mtkahypar libtbb.so.12 libtbbmalloc.so.2)
  set(_axon_paths)
  foreach(_file IN LISTS _axon_cli_files)
    list(APPEND _axon_paths "${_graphmine_mt_prefix}/lib/${_file}")
  endforeach()
  add_custom_target(graphmine_axoncuda_cli
      COMMAND "${CMAKE_COMMAND}" -E make_directory "${_axon_stage}"
      COMMAND "${CMAKE_COMMAND}" -E copy_if_different ${_axon_paths} "${_axon_stage}"
      VERBATIM)
  add_dependencies(graphmine_axoncuda_cli graphmine_mt_dependencies)
  add_dependencies(graphmine_axoncuda_worker graphmine_axoncuda_cli)
  install(TARGETS graphmine_axoncuda_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(PROGRAMS ${_axon_paths} DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine/axoncuda")
  install(FILES "${_axon_dir}/PROVENANCE.json" "${_axon_dir}/SOURCE_LOCK.json" "${_axon_src}/LICENSE"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/axoncuda")
endif()
