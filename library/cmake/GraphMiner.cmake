set(_graphminer_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/graphminer")
set(_graphminer_source "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/graphminer-2a76e3f612e4")
set(GRAPHMINE_GRAPHMINER_ARCHITECTURE "89" CACHE STRING "GraphMiner worker CUDA architecture")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_graphminer_root}/PROVENANCE.json" "${_graphminer_root}/SOURCE_LOCK.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/graphminer_worker.cu"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/graphminer_fsm_worker.cu")
if(GRAPHMINE_WITH_GRAPHMINER)
  enable_language(CUDA)
  file(READ "${_graphminer_root}/SOURCE_LOCK.json" _graphminer_lock)
  string(JSON _graphminer_n LENGTH "${_graphminer_lock}" files)
  math(EXPR _graphminer_last "${_graphminer_n}-1")
  foreach(i RANGE ${_graphminer_last})
    string(JSON _name MEMBER "${_graphminer_lock}" files ${i})
    string(JSON _expected GET "${_graphminer_lock}" files "${_name}")
    set(_file "${_graphminer_source}/${_name}")
    file(SHA256 "${_file}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "GraphMiner source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_file}")
  endforeach()
  find_package(OpenMP REQUIRED COMPONENTS CXX)
  foreach(_worker graphminer graphminer-fsm pangolin-fsm)
    string(REPLACE "-" "_" _target "graphmine_${_worker}_worker")
    if(_worker STREQUAL "graphminer")
      set(_adapter graphminer_worker.cu)
    else()
      set(_adapter graphminer_fsm_worker.cu)
    endif()
    add_executable(${_target} "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/${_adapter}"
        "${_graphminer_source}/src/common/graph.cc"
        "${_graphminer_source}/src/common/VertexSet.cc")
    if(_worker STREQUAL "pangolin-fsm")
      target_compile_definitions(${_target} PRIVATE GRAPHMINE_PANGOLIN_FSM=1)
    endif()
    set_target_properties(${_target} PROPERTIES
        OUTPUT_NAME graphmine-worker-${_worker} CUDA_ARCHITECTURES "${GRAPHMINE_GRAPHMINER_ARCHITECTURE}"
        CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
    target_include_directories(${_target} PRIVATE
        "${_graphminer_source}/include" "${_graphminer_source}")
    target_compile_options(${_target} PRIVATE "$<$<COMPILE_LANGUAGE:CUDA>:-Xcompiler=-fopenmp>")
    target_link_libraries(${_target} PRIVATE OpenMP::OpenMP_CXX)
    install(TARGETS ${_target} RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  endforeach()
  install(FILES "${_graphminer_source}/LICENSE" "${_graphminer_root}/PROVENANCE.json" "${_graphminer_root}/SOURCE_LOCK.json"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/graphminer")
endif()
