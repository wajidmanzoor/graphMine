# This file is included by the isolated FAISS build. The builder verifies
# every RAPIDS header and linked shared object against GPU_LOCK.json.
set(_root "${GRAPHMINE_FAISS_RAPIDS_ROOT}")
find_package(OpenMP REQUIRED COMPONENTS CXX)
add_library(cuvs::cuvs INTERFACE IMPORTED)
add_library(rmm::rmm INTERFACE IMPORTED)
set(_includes "")
foreach(_lib IN ITEMS libcuvs libraft librmm libkvikio rapids_logger)
  list(APPEND _includes "${_root}/${_lib}/include")
endforeach()
list(APPEND _includes "${_root}/libraft/include/rapids" "${_root}/librmm/include/rapids")
if(GRAPHMINE_FAISS_CCCL)
  list(APPEND _includes "${GRAPHMINE_FAISS_CCCL}")
endif()
target_include_directories(cuvs::cuvs INTERFACE ${_includes})
target_compile_definitions(cuvs::cuvs INTERFACE CUVS_BUILD_CAGRA_HNSWLIB
  RAFT_LOG_ACTIVE_LEVEL=RAPIDS_LOGGER_LOG_LEVEL_INFO RAFT_SYSTEM_LITTLE_ENDIAN=1)
