set(_ort_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/ortools")
set(_ort_snapshot "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/ortools-8dc64bbc69a7")
file(GLOB_RECURSE _ort_files CONFIGURE_DEPENDS
     "${_ort_snapshot}/*" "${_ort_dir}/licenses/*.txt")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
     "${_ort_dir}/SOURCE_LOCK.json" "${_ort_dir}/PROVENANCE.json"
     "${_ort_dir}/build_worker.py" ${_ort_files})
if(GRAPHMINE_WITH_ORTOOLS)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
    message(FATAL_ERROR "The OR-Tools worker requires Linux x86-64")
  endif()
  find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
  set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
      "GraphMine verified native dependency cache")
  set(GRAPHMINE_ORTOOLS_JOBS "8" CACHE STRING "Parallel compiler jobs for the OR-Tools dependency build")
  set(_ort_worker "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-ortools")
  set(_ort_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/ortools")
  add_custom_target(graphmine_ortools_worker
      COMMAND "${Python3_EXECUTABLE}" "${_ort_dir}/build_worker.py"
              --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --output "${_ort_worker}"
              --host "${CMAKE_CXX_COMPILER}" --jobs "${GRAPHMINE_ORTOOLS_JOBS}"
      BYPRODUCTS "${_ort_worker}" "${_ort_worker}.build.json"
      VERBATIM)
  install(PROGRAMS "${_ort_worker}" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/ortools-libs"
          DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  install(DIRECTORY "${_ort_dir}/licenses/" DESTINATION "${_ort_licenses}/dependencies")
  install(FILES "${_ort_snapshot}/LICENSE" "${_ort_dir}/PROVENANCE.json"
                "${_ort_dir}/SOURCE_LOCK.json" "${_ort_worker}.build.json" DESTINATION "${_ort_licenses}")
endif()
