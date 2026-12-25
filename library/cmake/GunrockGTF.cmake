# Both legacy applications use a single archive cache and compile independently.
function(graphmine_gunrock_application profile)
  string(TOUPPER "${profile}" flag)
  set(recipe "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gunrock-gtf/build_worker.py")
  set(_app_dir "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/gunrock-${profile}")
  file(READ "${_app_dir}/SOURCE_LOCK.json" _app_lock)
  string(JSON _app_n LENGTH "${_app_lock}" files)
  math(EXPR _app_last "${_app_n}-1")
  foreach(i RANGE ${_app_last})
    string(JSON _file MEMBER "${_app_lock}" files ${i})
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS
         "${CMAKE_CURRENT_SOURCE_DIR}/../../problems/_sources/gunrock_legacy-386d04450b9a/${_file}")
  endforeach()
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_LIST_FILE}"
       "${_app_dir}/SOURCE_LOCK.json" "${_app_dir}/PROVENANCE.json"
       "${recipe}" "${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/gunrock_${profile}_worker.cu")
  if(GRAPHMINE_WITH_GUNROCK_${flag})
    if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
      message(FATAL_ERROR "Gunrock ${flag}'s pinned CUDA 10.2 worker requires Linux x86_64")
    endif()
    find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
    set(GRAPHMINE_NATIVE_DEPENDENCY_CACHE "${CMAKE_BINARY_DIR}/native-dependencies" CACHE PATH
        "GraphMine verified native dependency cache")
    set(_app_worker "${CMAKE_CURRENT_BINARY_DIR}/graphmine-worker-gunrock-${profile}")
    set(_app_licenses "${CMAKE_INSTALL_DATADIR}/graphmine/licenses/gunrock-${profile}")
    # Check the cached input and executable bytes even on an incremental build.
    add_custom_target(graphmine_gunrock_${profile}_worker
        COMMAND "${Python3_EXECUTABLE}" "${recipe}"
                --profile "${profile}" --cache "${GRAPHMINE_NATIVE_DEPENDENCY_CACHE}" --output "${_app_worker}"
                --host "${CMAKE_CXX_COMPILER}"
        BYPRODUCTS "${_app_worker}" "${_app_worker}.build.json"
        VERBATIM)
    install(PROGRAMS "${_app_worker}" DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
    install(DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/gunrock-${profile}-notices/" DESTINATION "${_app_licenses}")
    install(FILES "${_app_dir}/PROVENANCE.json" "${_app_dir}/SOURCE_LOCK.json"
                  "${_app_worker}.build.json" DESTINATION "${_app_licenses}")
  endif()
  set(GRAPHMINE_RUNTIME_HASH_INPUTS "${GRAPHMINE_RUNTIME_HASH_INPUTS}" PARENT_SCOPE)
endfunction()
graphmine_gunrock_application(gtf)
graphmine_gunrock_application(hits)
