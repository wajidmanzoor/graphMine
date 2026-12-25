set(_gv_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/graphvite")
set(_gv_src "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/graphvite-5aad6dcc5e63")
set(GRAPHMINE_GRAPHVITE_ARCHITECTURE "89" CACHE STRING "CUDA architecture for GraphVite")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_gv_dir}/PROVENANCE.json" "${_gv_dir}/SOURCE_LOCK.json" "${_gv_dir}/LICENSE" "${_gv_dir}/GLOG-COPYING" "${_gv_dir}/standalone.patch"
     "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/graphvite_worker.cu")
if(GRAPHMINE_WITH_GRAPHVITE)
  enable_language(CUDA)
  file(READ "${_gv_dir}/SOURCE_LOCK.json" _gv_lock)
  string(JSON _gv_count LENGTH "${_gv_lock}" files)
  math(EXPR _gv_last "${_gv_count} - 1")
  foreach(i RANGE ${_gv_last})
    string(JSON _name MEMBER "${_gv_lock}" files ${i})
    string(JSON _expected GET "${_gv_lock}" files "${_name}")
    file(SHA256 "${_gv_src}/${_name}" _actual)
    if(NOT _expected STREQUAL _actual)
      message(FATAL_ERROR "GraphVite source verification failed for ${_name}")
    endif()
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${_gv_src}/${_name}")
  endforeach()
  find_package(CUDAToolkit REQUIRED)
  find_program(GRAPHMINE_GRAPHVITE_PATCH patch REQUIRED)
  set(_gv_include "${CMAKE_CURRENT_BINARY_DIR}/generated/graphvite")
  file(MAKE_DIRECTORY "${_gv_include}/core")
  set(_gv_output "${_gv_include}/core/solver.h")
  file(SHA256 "${_gv_dir}/standalone.patch" _actual)
  string(JSON _expected GET "${_gv_lock}" patch_sha256)
  if(NOT _actual STREQUAL _expected)
    message(FATAL_ERROR "GraphVite patch verification failed")
  endif()
  execute_process(COMMAND "${GRAPHMINE_GRAPHVITE_PATCH}" --batch --silent -o "${_gv_output}.tmp"
      "${_gv_src}/include/core/solver.h" "${_gv_dir}/standalone.patch" RESULT_VARIABLE _status)
  file(SHA256 "${_gv_output}.tmp" _actual)
  string(JSON _expected GET "${_gv_lock}" patched_source_sha256)
  if(NOT _status EQUAL 0 OR NOT _actual STREQUAL _expected)
    message(FATAL_ERROR "GraphVite standalone solver verification failed")
  endif()
  configure_file("${_gv_output}.tmp" "${_gv_output}" COPYONLY)

  # Build the pinned logger privately. Do not use GraphVite's upstream
  # network-enabled superbuild or produce a Python extension.
  include(ExternalProject)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
      "GraphMine verified native dependency cache")
  set(_gv_archive "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}/graphvite/glog-0.6.0.tar.gz")
  string(JSON _gv_sha GET "${_gv_lock}" glog sha256)
  string(JSON _expected GET "${_gv_lock}" glog notice_sha256)
  file(SHA256 "${_gv_dir}/GLOG-COPYING" _actual)
  if(NOT _actual STREQUAL _expected OR NOT EXISTS "${_gv_archive}")
    message(FATAL_ERROR "Missing glog archive or incorrect license. See library/docs/graphvite.md")
  endif()
  file(SHA256 "${_gv_archive}" _actual)
  if(NOT _actual STREQUAL _gv_sha)
    message(FATAL_ERROR "GraphVite glog archive failed verification")
  endif()
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${_gv_archive}")
  set(_gv_gl "${CMAKE_CURRENT_BINARY_DIR}/graphvite-glog")
  ExternalProject_Add(graphmine_graphvite_glog
      URL "${_gv_archive}" URL_HASH "SHA256=${_gv_sha}" DOWNLOAD_EXTRACT_TIMESTAMP TRUE
      INSTALL_DIR "${_gv_gl}"
      CMAKE_ARGS "-DCMAKE_INSTALL_PREFIX=<INSTALL_DIR>" -DCMAKE_INSTALL_LIBDIR=lib
          -DBUILD_SHARED_LIBS=OFF -DBUILD_TESTING=OFF -DWITH_GFLAGS=OFF -DWITH_UNWIND=OFF
          -DWITH_GTEST=OFF -DCMAKE_BUILD_TYPE=Release "-DCMAKE_CXX_COMPILER=${CMAKE_CXX_COMPILER}"
      BUILD_BYPRODUCTS "${_gv_gl}/lib/libglog.a" EXCLUDE_FROM_ALL TRUE)
  add_executable(graphmine_graphvite_worker "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/graphvite_worker.cu")
  add_dependencies(graphmine_graphvite_worker graphmine_graphvite_glog)
  target_include_directories(graphmine_graphvite_worker PRIVATE
      "${_gv_include}" "${_gv_src}/include" "${_gv_gl}/include")
  target_link_libraries(graphmine_graphvite_worker PRIVATE "${_gv_gl}/lib/libglog.a" CUDA::curand pthread)
  target_compile_options(graphmine_graphvite_worker PRIVATE --expt-relaxed-constexpr)
  set_target_properties(graphmine_graphvite_worker PROPERTIES
      OUTPUT_NAME graphmine-worker-graphvite CUDA_ARCHITECTURES "${GRAPHMINE_GRAPHVITE_ARCHITECTURE}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
  install(TARGETS graphmine_graphvite_worker RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(FILES "${_gv_dir}/PROVENANCE.json" "${_gv_dir}/SOURCE_LOCK.json" "${_gv_dir}/LICENSE"
          "${_gv_dir}/GLOG-COPYING" "${_gv_dir}/standalone.patch"
          DESTINATION "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/graphvite")
endif()
