set(_faiss_source "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/faiss/upstream")
set(_faiss_builder "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_faiss_dependency.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}" "${_faiss_builder}"
     "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/faiss/PROVENANCE.json" "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp")
if(GRAPHMINE_WITH_FAISS)
  enable_language(C)
  find_package(OpenMP REQUIRED COMPONENTS CXX)
  find_library(GRAPHMINE_FAISS_BLAS NAMES blas libblas.so.3 REQUIRED)
  find_library(GRAPHMINE_FAISS_LAPACK NAMES lapack liblapack.so.3 REQUIRED)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH "Verified native packages")
  set(_faiss_args --source "${_faiss_source}" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}"
      --cc "${CMAKE_C_COMPILER}" --cxx "${CMAKE_CXX_COMPILER}" --blas "${GRAPHMINE_FAISS_BLAS}" --lapack "${GRAPHMINE_FAISS_LAPACK}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${_faiss_builder}" ${_faiss_args} --print-prefix
      OUTPUT_VARIABLE _faiss_prefix OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_faiss_dependency
      COMMAND "${Python3_EXECUTABLE}" "${_faiss_builder}" ${_faiss_args}
      BYPRODUCTS "${_faiss_prefix}/lib/libfaiss.a" "${_faiss_prefix}/include/faiss/IndexHNSW.h"
      COMMENT "Build or reuse verified pinned FAISS CPU package" VERBATIM)
  add_executable(graphmine_faiss_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/faiss_worker.cpp")
  set_target_properties(graphmine_faiss_worker PROPERTIES OUTPUT_NAME graphmine-worker-faiss)
  target_compile_features(graphmine_faiss_worker PRIVATE cxx_std_20)
  target_include_directories(graphmine_faiss_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}" "${_faiss_prefix}/include")
  target_link_libraries(graphmine_faiss_worker PRIVATE "${_faiss_prefix}/lib/libfaiss.a"
      OpenMP::OpenMP_CXX "${GRAPHMINE_FAISS_LAPACK}" "${GRAPHMINE_FAISS_BLAS}")
  add_dependencies(graphmine_faiss_worker graphmine_faiss_dependency)
  install(TARGETS graphmine_faiss_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_faiss_prefix}/share/graphmine/licenses/" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_faiss_prefix}/graphmine-build.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME faiss.json)
  file(GLOB_RECURSE inputs CONFIGURE_DEPENDS "${_faiss_source}/faiss/*.cpp" "${_faiss_source}/faiss/*.h" "${_faiss_source}/*.cmake" "${_faiss_source}/CMakeLists.txt")
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${inputs})
endif()
