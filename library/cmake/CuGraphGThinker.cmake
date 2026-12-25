# Build original private solver entrypoints in a separate process.
set(_fork_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/cugraph-gthinker/upstream")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/cugraph-gthinker/PROVENANCE.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/cugraph_gthinker_fastqc.cu"
     "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_CUGRAPH_GTHINKER)
  if(NOT EXISTS "${_fork_root}/cpp/src/kplexes/kplex_driver.cpp")
    message(FATAL_ERROR "Initialize the approved private cugraph-gthinker submodule before enabling it")
  endif()
  execute_process(COMMAND git -C "${_fork_root}" rev-parse HEAD OUTPUT_VARIABLE revision OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  if(NOT revision STREQUAL "5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e")
    message(FATAL_ERROR "Unexpected private fork source revision")
  endif()
  execute_process(COMMAND git -C "${_fork_root}" status --porcelain --untracked-files=all OUTPUT_VARIABLE changes COMMAND_ERROR_IS_FATAL ANY)
  if(changes)
    message(FATAL_ERROR "Private fork source must remain unchanged")
  endif()
  enable_language(CUDA)
  find_package(CUDAToolkit REQUIRED)
  find_package(OpenMP REQUIRED)
  find_package(Threads REQUIRED)
  set(GRAPHMINE_PRIVATE_FORK_ARCHITECTURES "89-real;89-virtual" CACHE STRING "Private worker CUDA architectures")
  foreach(name IN ITEMS librmm libraft)
    if(NOT EXISTS "${GRAPHMINE_RAPIDS_ROOT}/${name}/GIT_COMMIT")
      message(FATAL_ERROR "Supply GRAPHMINE_RAPIDS_ROOT with pinned RMM and RAFT native distributions")
    endif()
  endforeach()
  file(READ "${GRAPHMINE_RAPIDS_ROOT}/librmm/GIT_COMMIT" rmm_pin)
  file(READ "${GRAPHMINE_RAPIDS_ROOT}/libraft/GIT_COMMIT" raft_pin)
  string(STRIP "${rmm_pin}" rmm_pin)
  string(STRIP "${raft_pin}" raft_pin)
  if(NOT rmm_pin STREQUAL "5ab042503a8c01efa3dba058cbdc9405b84aacfb" OR NOT raft_pin STREQUAL "2f4f4470d80445fc06a1393199609dfe00608145")
    message(FATAL_ERROR "Private worker currently validates RMM/RAFT 26.10 pins only")
  endif()
  set(fork_sources "${_fork_root}/cpp/src/kplexes/kplex_driver.cpp")
  foreach(k RANGE 2 8)
    list(APPEND fork_sources "${_fork_root}/cpp/src/kplexes/kplex_cpu_k${k}.cpp")
  endforeach()
  foreach(k RANGE 2 5)
    list(APPEND fork_sources "${_fork_root}/cpp/src/kplexes/kplex_gpu_k${k}.cu")
  endforeach()
  add_library(graphmine_private_fork_solvers STATIC ${fork_sources})
  add_executable(graphmine_private_fork_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/cugraph_gthinker_worker.cpp"
      "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/cugraph_gthinker_fastqc.cu")
  set_target_properties(graphmine_private_fork_worker PROPERTIES OUTPUT_NAME graphmine-worker-cugraph-gthinker)
  if(GRAPHMINE_WITH_GTHINKER_ENUMERATION)
    # This worker uses the fork's original enumerators on graph_view_t.
    # Match the public core and CSR interfaces to the reviewed 26.10 build.
    set(_fork_cugraph "${GRAPHMINE_LIBCUGRAPH_ROOT}/lib64/libcugraph.so")
    file(READ "${GRAPHMINE_LIBCUGRAPH_ROOT}/GIT_COMMIT" _fork_cugraph_pin)
    string(STRIP "${_fork_cugraph_pin}" _fork_cugraph_pin)
    file(SHA256 "${_fork_cugraph}" _fork_so_hash)
    file(SHA256 "${GRAPHMINE_LIBCUGRAPH_ROOT}/include/cugraph/graph_view.hpp" _sdk_view_hash)
    file(SHA256 "${_fork_root}/cpp/include/cugraph/graph_view.hpp" _fork_view_hash)
    if(NOT _fork_cugraph_pin STREQUAL "8ff922fabf4521cf540a7ac3cfae857f7edc6f10" OR
       NOT _fork_so_hash STREQUAL "fa287858d8838079897efe86adf1e849ba8d7f6d397d8bc355090783d57c7acf" OR
       NOT _sdk_view_hash STREQUAL _fork_view_hash)
      message(FATAL_ERROR "G-ThinkerCG enumeration requires the reviewed RAPIDS 26.10 graph-view ABI")
    endif()
    target_compile_definitions(graphmine_private_fork_worker PRIVATE GRAPHMINE_GTHINKER_ENUMERATION=1)
    target_sources(graphmine_private_fork_worker PRIVATE
        "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/cugraph_gthinker_mce.cu")
    target_link_libraries(graphmine_private_fork_worker PRIVATE "${_fork_cugraph}")
    target_link_options(graphmine_private_fork_worker PRIVATE "LINKER:--disable-new-dtags")
    file(GLOB_RECURSE _fork_clique_inputs CONFIGURE_DEPENDS "${_fork_root}/cpp/src/cliques/*")
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${_fork_clique_inputs}
        "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/cugraph_gthinker_mce.cu"
        "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/cugraph_gthinker_view.cuh"
        "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/cugraph_gthinker_quickplus.cuh")
    install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/cugraph-gthinker/PROVENANCE.json"
                  "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/cugraph-gthinker/SOURCE_LOCK.json"
            DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/cugraph-gthinker")
  endif()
  file(GLOB cuda_includes LIST_DIRECTORIES TRUE "${GRAPHMINE_RAPIDS_ROOT}/nvidia/*/include")
  list(REMOVE_ITEM cuda_includes "${GRAPHMINE_RAPIDS_ROOT}/nvidia/cuda_runtime/include")
  set(fork_includes "${_fork_root}/cpp/include" "${_fork_root}/cpp/src" "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}"
      "${GRAPHMINE_RAPIDS_ROOT}/librmm/include" "${GRAPHMINE_RAPIDS_ROOT}/librmm/include/rapids"
      "${GRAPHMINE_RAPIDS_ROOT}/libraft/include" "${GRAPHMINE_RAPIDS_ROOT}/libraft/include/rapids"
      "${GRAPHMINE_RAPIDS_ROOT}/rapids_logger/include" ${cuda_includes})
  foreach(target IN ITEMS graphmine_private_fork_solvers graphmine_private_fork_worker)
    target_compile_features(${target} PRIVATE cxx_std_20 cuda_std_20)
    set_target_properties(${target} PROPERTIES CUDA_ARCHITECTURES "${GRAPHMINE_PRIVATE_FORK_ARCHITECTURES}")
    target_include_directories(${target} PRIVATE ${fork_includes})
    target_compile_options(${target} PRIVATE $<$<COMPILE_LANGUAGE:CUDA>:--extended-lambda;--expt-relaxed-constexpr>
        $<$<COMPILE_LANGUAGE:CXX>:-mpopcnt;-mbmi;-mbmi2;-mlzcnt>)
    target_link_libraries(${target} PRIVATE CUDA::cudart OpenMP::OpenMP_CXX Threads::Threads)
  endforeach()
  set(fork_libraries)
  foreach(name IN ITEMS librmm libraft rapids_logger)
    file(GLOB libraries "${GRAPHMINE_RAPIDS_ROOT}/${name}/lib64/*.so")
    list(APPEND fork_libraries ${libraries})
  endforeach()
  target_link_libraries(graphmine_private_fork_worker PRIVATE graphmine_private_fork_solvers ${fork_libraries})
  set_target_properties(graphmine_private_fork_worker PROPERTIES BUILD_RPATH "${GRAPHMINE_RAPIDS_LIBRARY_DIRS}"
      INSTALL_RPATH "${GRAPHMINE_RAPIDS_LIBRARY_DIRS}")
  install(TARGETS graphmine_private_fork_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_fork_root}/LICENSE" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/cugraph-gthinker")
  file(GLOB_RECURSE fork_inputs CONFIGURE_DEPENDS "${_fork_root}/cpp/include/*.hpp" "${_fork_root}/cpp/include/*.h"
       "${_fork_root}/cpp/src/kplexes/*" "${_fork_root}/cpp/src/quasi_cliques/*" "${_fork_root}/cpp/src/subgraph_engine/*")
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${fork_inputs} "${_fork_root}/LICENSE")
endif()
