# Optional, separate from the CPU FAISS build. The GPU ABI requires RAPIDS
# 26.06 while the cuVS C worker in this repository uses version 26.10.
set(_fg_root "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/faiss")
set(_fg_recipe "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/build_faiss_gpu_dependency.py")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}" "${_fg_recipe}"
     "${CMAKE_CURRENT_LIST_DIR}/FaissRapids.cmake" "${_fg_root}/GPU_LOCK.json"
     "${_fg_root}/patches/offline-rapids.patch")
if(GRAPHMINE_WITH_FAISS_GPU)
  enable_language(C)
  find_package(OpenMP REQUIRED COMPONENTS CXX)
  find_package(CUDAToolkit 12 REQUIRED)
  find_library(GRAPHMINE_FAISS_BLAS NAMES blas libblas.so.3 REQUIRED)
  find_library(GRAPHMINE_FAISS_LAPACK NAMES lapack liblapack.so.3 REQUIRED)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependency-cache" CACHE PATH "Verified native packages")
  set(GRAPHMINE_FAISS_GPU_ARCHITECTURES "89" CACHE STRING "Explicit CUDA architectures for FAISS")
  set(GRAPHMINE_FAISS_RAPIDS_ROOT "" CACHE PATH "Directory of locked RAPIDS 26.06 packages for FAISS")
  set(GRAPHMINE_FAISS_CCCL "${GRAPHMINE_RAPIDS_ROOT}/nvidia/cuda_cccl/include" CACHE PATH "CUDA CCCL include directory")
  if(NOT EXISTS "${GRAPHMINE_FAISS_RAPIDS_ROOT}/libcuvs/GIT_COMMIT" OR NOT EXISTS "${GRAPHMINE_FAISS_CCCL}/thrust/version.h")
    message(FATAL_ERROR "FAISS GPU needs GRAPHMINE_FAISS_RAPIDS_ROOT and GRAPHMINE_FAISS_CCCL. See library/docs/faiss-gpu.md")
  endif()
  string(REPLACE ";" "\\;" _fg_arch "${GRAPHMINE_FAISS_GPU_ARCHITECTURES}")
  set(_fg_args --source "${_fg_root}/upstream" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}"
      --cc "${CMAKE_C_COMPILER}" --cxx "${CMAKE_CXX_COMPILER}" --nvcc "${CUDAToolkit_NVCC_EXECUTABLE}"
      --architectures "${_fg_arch}" --blas "${GRAPHMINE_FAISS_BLAS}" --lapack "${GRAPHMINE_FAISS_LAPACK}"
      --rapids "${GRAPHMINE_FAISS_RAPIDS_ROOT}" --cccl "${GRAPHMINE_FAISS_CCCL}")
  execute_process(COMMAND "${Python3_EXECUTABLE}" -B "${_fg_recipe}" ${_fg_args} --print-prefix
      OUTPUT_VARIABLE _fg_prefix OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  add_custom_target(graphmine_faiss_gpu_dependency
      COMMAND "${Python3_EXECUTABLE}" -B "${_fg_recipe}" ${_fg_args}
      BYPRODUCTS "${_fg_prefix}/lib/libfaiss.a" "${_fg_prefix}/include/faiss/gpu/GpuIndexCagra.h"
      COMMENT "Build or reuse verified FAISS GPU and RAPIDS 26.06 inputs" VERBATIM)
  set(_fg_libs "")
  set(_fg_rpath "")
  set(_fg_includes "")
  foreach(name IN ITEMS libcuvs libraft librmm libkvikio rapids_logger)
    set(_dir "${GRAPHMINE_FAISS_RAPIDS_ROOT}/${name}")
    list(APPEND _fg_includes "${_dir}/include")
    list(APPEND _fg_rpath "${_dir}/lib64")
    if(name STREQUAL "rapids_logger")
      list(APPEND _fg_libs "${_dir}/lib64/librapids_logger.so")
    else()
      list(APPEND _fg_libs "${_dir}/lib64/${name}.so")
    endif()
  endforeach()
  list(APPEND _fg_includes "${GRAPHMINE_FAISS_RAPIDS_ROOT}/libraft/include/rapids"
       "${GRAPHMINE_FAISS_RAPIDS_ROOT}/librmm/include/rapids")
  file(GLOB _fg_cuda_libdirs LIST_DIRECTORIES TRUE "${GRAPHMINE_RAPIDS_ROOT}/nvidia/*/lib")
  # RAPIDS 26.06 needs the CUDA 12.9 JIT linker even with a 12.8 compiler.
  find_library(GRAPHMINE_FAISS_NVJITLINK NAMES libnvJitLink.so.12
      HINTS "${GRAPHMINE_RAPIDS_ROOT}/nvidia/nvjitlink/lib" REQUIRED)
  # Use the same cuBLAS as the CUDA toolkit packages loaded by cuSOLVER.
  find_library(GRAPHMINE_FAISS_CUBLAS NAMES libcublas.so.12
      HINTS "${GRAPHMINE_RAPIDS_ROOT}/nvidia/cublas/lib" REQUIRED)
  find_library(GRAPHMINE_FAISS_CUBLASLT NAMES libcublasLt.so.12
      HINTS "${GRAPHMINE_RAPIDS_ROOT}/nvidia/cublas/lib" REQUIRED)
  get_filename_component(_fg_jitdir "${GRAPHMINE_FAISS_NVJITLINK}" DIRECTORY)
  list(APPEND _fg_rpath "${_fg_jitdir}" ${_fg_cuda_libdirs})
  add_executable(graphmine_faiss_gpu_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/faiss_gpu_worker.cpp")
  set_target_properties(graphmine_faiss_gpu_worker PROPERTIES OUTPUT_NAME graphmine-worker-faiss-gpu
      BUILD_RPATH "${_fg_rpath}" INSTALL_RPATH "${_fg_rpath}")
  target_compile_features(graphmine_faiss_gpu_worker PRIVATE cxx_std_20)
  target_compile_definitions(graphmine_faiss_gpu_worker PRIVATE USE_NVIDIA_CUVS=1 RAFT_SYSTEM_LITTLE_ENDIAN=1)
  target_include_directories(graphmine_faiss_gpu_worker PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}"
      "${_fg_prefix}/include" ${_fg_includes} "${GRAPHMINE_FAISS_CCCL}")
  # Resolve the FAISS worker's own RAPIDS dependencies before any inherited version.
  target_link_options(graphmine_faiss_gpu_worker PRIVATE "LINKER:--disable-new-dtags")
  target_link_libraries(graphmine_faiss_gpu_worker PRIVATE "${_fg_prefix}/lib/libfaiss.a"
      OpenMP::OpenMP_CXX "${GRAPHMINE_FAISS_LAPACK}" "${GRAPHMINE_FAISS_BLAS}" ${_fg_libs}
      "-Wl,--no-as-needed" "${GRAPHMINE_FAISS_NVJITLINK}" "-Wl,--as-needed"
      CUDA::cudart "${GRAPHMINE_FAISS_CUBLAS}" "${GRAPHMINE_FAISS_CUBLASLT}" CUDA::curand)
  add_dependencies(graphmine_faiss_gpu_worker graphmine_faiss_gpu_dependency)
  install(TARGETS graphmine_faiss_gpu_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_fg_prefix}/share/graphmine/licenses/" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses")
  install(FILES "${_fg_prefix}/graphmine-build.json" DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/dependency-builds" RENAME faiss-gpu.json)
endif()
