cmake_minimum_required(VERSION 3.24)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  project(GraphMineRuntime VERSION 2.0.0 LANGUAGES CXX)
  include(GNUInstallDirs)
  include(CTest)
  add_library(graphmine_runtime_core STATIC ../src/core/graph.cpp)
  target_include_directories(graphmine_runtime_core PUBLIC ../include)
  target_compile_features(graphmine_runtime_core PUBLIC cxx_std_17)
  set_target_properties(graphmine_runtime_core PROPERTIES POSITION_INDEPENDENT_CODE ON)
  set(GRAPHMINE_RUNTIME_CORE graphmine_runtime_core)
  set(GRAPHMINE_VIEW_CORE graphmine_runtime_core)
  get_filename_component(GRAPHMINE_LIBRARY_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)
  include(../cmake/GraphViews.cmake)
else()
  set(GRAPHMINE_RUNTIME_CORE graphmine_core)
endif()

option(GRAPHMINE_NATIVE_CUGRAPH "Link native libcugraph without Python" OFF)
option(GRAPHMINE_WITH_NETWORKIT "Build the pinned native NetworKit worker" OFF)
option(GRAPHMINE_WITH_LEMON "Build the pinned native LEMON adapters" ON)
option(GRAPHMINE_WITH_BOOST_GRAPH "Build the pinned Boost.Graph adapters" ON)
option(GRAPHMINE_WITH_CUGRAPH_GTHINKER "Build approved private fork native GPU worker" OFF)
option(GRAPHMINE_WITH_CUVS "Build the pinned native cuVS worker" OFF)
option(GRAPHMINE_WITH_KAHYPAR "Build approved optional native KaHyPar worker" OFF)
option(GRAPHMINE_WITH_KAMIS "Build the pinned isolated KaMIS worker" OFF)
option(GRAPHMINE_WITH_MT_KAHYPAR "Build pinned isolated Mt-KaHyPar hypergraph partitioner" OFF)
option(GRAPHMINE_WITH_METIS "Build the pinned isolated METIS worker" OFF)
option(GRAPHMINE_WITH_LAGRAPH "Build the pinned isolated LAGraph worker" OFF)
option(GRAPHMINE_NATIVE_CUGRAPH_CPP "Link native cuGraph C++ MIS and coloring interfaces" ${GRAPHMINE_NATIVE_CUGRAPH})
if(GRAPHMINE_NATIVE_CUGRAPH_CPP AND NOT GRAPHMINE_NATIVE_CUGRAPH)
  message(FATAL_ERROR "GRAPHMINE_NATIVE_CUGRAPH_CPP requires GRAPHMINE_NATIVE_CUGRAPH")
endif()
option(GRAPHMINE_NATIVE_CUDF "Read CSV files through native libcudf" OFF)
set(GRAPHMINE_LIBCUGRAPH_ROOT "" CACHE PATH "Native libcugraph prefix with include and lib64")
set(GRAPHMINE_LIBCUDF_ROOT "" CACHE PATH "Native libcudf prefix with include and lib64")
set(GRAPHMINE_RAPIDS_INCLUDE_DIRS "" CACHE STRING "Native RAPIDS, RMM and CCCL include directories")
set(GRAPHMINE_RAPIDS_LIBRARY_DIRS "" CACHE STRING "Native RAPIDS dependent shared-library directories")
set(GRAPHMINE_RAPIDS_ROOT "" CACHE PATH "Optional directory containing unpacked native RAPIDS distributions")
if(GRAPHMINE_RAPIDS_ROOT)
  set(GRAPHMINE_LIBCUGRAPH_ROOT "${GRAPHMINE_RAPIDS_ROOT}/libcugraph")
  set(GRAPHMINE_LIBCUDF_ROOT "${GRAPHMINE_RAPIDS_ROOT}/libcudf")
  set(GRAPHMINE_RAPIDS_INCLUDE_DIRS
      "${GRAPHMINE_RAPIDS_ROOT}/libcudf/include/rapids"
      "${GRAPHMINE_RAPIDS_ROOT}/librmm/include/rapids"
      "${GRAPHMINE_RAPIDS_ROOT}/librmm/include"
      "${GRAPHMINE_RAPIDS_ROOT}/libraft/include"
      "${GRAPHMINE_RAPIDS_ROOT}/libraft/include/rapids"
      "${GRAPHMINE_RAPIDS_ROOT}/rapids_logger/include"
      "${GRAPHMINE_RAPIDS_ROOT}/nvidia/cuda_runtime/include")
  file(GLOB GRAPHMINE_RAPIDS_LIBRARY_DIRS LIST_DIRECTORIES TRUE
       "${GRAPHMINE_RAPIDS_ROOT}/nvidia/*/lib"
       "${GRAPHMINE_RAPIDS_ROOT}/nvidia/*/lib64")
  foreach(dependency IN ITEMS libcugraph libcudf librmm libraft libcuvs libkvikio rapids_logger)
    list(APPEND GRAPHMINE_RAPIDS_LIBRARY_DIRS "${GRAPHMINE_RAPIDS_ROOT}/${dependency}/lib64")
  endforeach()
endif()
find_path(GRAPHMINE_RUNTIME_BOOST_INCLUDE boost/json.hpp REQUIRED)
find_package(OpenSSL REQUIRED COMPONENTS Crypto)
find_library(GRAPHMINE_NATIVE_LAPACK NAMES lapack liblapack.so.3 REQUIRED)
find_package(ICU REQUIRED COMPONENTS uc)

# Reuse the pinned research kernels as isolated native executables. Python is
# only a build-time source patch generator; it is absent from execution.
option(GRAPHMINE_NATIVE_OPTIMIZATION "Build native ECL flow and Hungarian CUDA workers" OFF)
set(GRAPHMINE_NATIVE_OPTIMIZATION_ARCHITECTURES "89-real;89-virtual" CACHE STRING "Optimization worker CUDA architectures")
if(GRAPHMINE_NATIVE_OPTIMIZATION)
  enable_language(CUDA)
  find_package(Python3 REQUIRED COMPONENTS Interpreter)
  set(optimization_upstream "${CMAKE_CURRENT_SOURCE_DIR}/../src/backends/expansion/upstream")
  set(optimization_generated "${CMAKE_CURRENT_BINARY_DIR}/optimization-generated")
  file(GLOB_RECURSE optimization_inputs CONFIGURE_DEPENDS "${optimization_upstream}/*")
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
    "${CMAKE_CURRENT_SOURCE_DIR}/../tools/prepare_expansion_workers.py" ${optimization_inputs})
  execute_process(COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../tools/prepare_expansion_workers.py" "${optimization_generated}"
    RESULT_VARIABLE optimization_result ERROR_VARIABLE optimization_error)
  if(NOT optimization_result EQUAL 0)
    message(FATAL_ERROR "Cannot prepare native optimization workers: ${optimization_error}")
  endif()
  foreach(profile IN ITEMS ecl_flow hungarian)
    add_executable(graphmine_native_worker_${profile} "${optimization_generated}/${profile}.cu")
    set_target_properties(graphmine_native_worker_${profile} PROPERTIES
      RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/optimization-workers"
      CUDA_ARCHITECTURES "${GRAPHMINE_NATIVE_OPTIMIZATION_ARCHITECTURES}"
      CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
    install(TARGETS graphmine_native_worker_${profile} RUNTIME DESTINATION "${CMAKE_INSTALL_LIBEXECDIR}/graphmine")
  endforeach()
  set_target_properties(graphmine_native_worker_ecl_flow PROPERTIES OUTPUT_NAME graphmine-worker-ecl-maxflow)
  set_target_properties(graphmine_native_worker_hungarian PROPERTIES OUTPUT_NAME graphmine-worker-hungarian-cuda)
  target_include_directories(graphmine_native_worker_ecl_flow PRIVATE "${optimization_upstream}/ecl_flow/lib" "${optimization_upstream}/ecl_flow/src")
  target_compile_definitions(graphmine_native_worker_hungarian PRIVATE _n_=64 _range_=100)
  install(DIRECTORY "${optimization_upstream}/" DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/graphmine/expansion"
    FILES_MATCHING PATTERN "LICENSE*" PATTERN "PROVENANCE.json")
endif()

# Python is a build-time catalog generator only; the native ABI remains standalone.
find_package(Python3 REQUIRED COMPONENTS Interpreter)
execute_process(
  COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/generate_families.py"
          --native-json "${CMAKE_CURRENT_BINARY_DIR}/family-catalog.json"
  RESULT_VARIABLE GRAPHMINE_CATALOG_RESULT
  ERROR_VARIABLE GRAPHMINE_CATALOG_ERROR)
if(NOT GRAPHMINE_CATALOG_RESULT EQUAL 0)
  message(FATAL_ERROR "Invalid family/problem catalog: ${GRAPHMINE_CATALOG_ERROR}")
endif()
file(READ "${CMAKE_CURRENT_BINARY_DIR}/family-catalog.json" GRAPHMINE_NATIVE_TAXONOMY)
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/../manifests/graphlet_atlas.json" GRAPHMINE_NATIVE_ATLAS)
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/../manifests/native_parameter_schemas.json" GRAPHMINE_NATIVE_PARAMETER_SCHEMAS)
file(GLOB_RECURSE GRAPHMINE_RUNTIME_HASH_INPUTS CONFIGURE_DEPENDS
     "${CMAKE_CURRENT_SOURCE_DIR}/*.cpp" "${CMAKE_CURRENT_SOURCE_DIR}/*.hpp"
     "${CMAKE_CURRENT_SOURCE_DIR}/*.in")
file(GLOB GRAPHMINE_VIEW_CORE_INPUTS CONFIGURE_DEPENDS
     "${CMAKE_CURRENT_SOURCE_DIR}/../src/core/*.cpp" "${CMAKE_CURRENT_SOURCE_DIR}/../src/core/*.hpp")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${GRAPHMINE_VIEW_CORE_INPUTS}
     "${CMAKE_CURRENT_SOURCE_DIR}/../cmake/GraphViews.cmake")
list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS
     "${CMAKE_CURRENT_SOURCE_DIR}/CMakeLists.txt"
     "${CMAKE_CURRENT_SOURCE_DIR}/../../catalog/family.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/../../catalog/problems.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/../../catalog/topics.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/family_catalog.py"
     "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/generate_families.py"
     "${CMAKE_CURRENT_SOURCE_DIR}/../../tools/validate_families.py"
     "${CMAKE_CURRENT_SOURCE_DIR}/../manifests/graphlet_atlas.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/../manifests/native_parameter_schemas.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/cugraph/PROVENANCE.json"
     "${CMAKE_CURRENT_SOURCE_DIR}/../src/core/graph.cpp"
     "${CMAKE_CURRENT_SOURCE_DIR}/../src/core/json.cpp")
foreach(header IN ITEMS graph.hpp views.hpp runtime.hpp runtime_c.h backend.hpp execution.hpp status.hpp)
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_SOURCE_DIR}/../include/graphmine/${header}")
endforeach()
if(TARGET graphmine_triangle_counting)
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS
       "${CMAKE_CURRENT_SOURCE_DIR}/../include/graphmine/problems/triangle_counting.hpp"
       "${CMAKE_CURRENT_SOURCE_DIR}/../src/problems/triangle_counting.cpp"
       "${CMAKE_CURRENT_SOURCE_DIR}/../src/backends/triangle_backend.hpp")
  foreach(backend IN ITEMS tot wetric)
    string(TOUPPER "${backend}" upper)
    if(GRAPHMINE_HAS_${upper})
      list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_SOURCE_DIR}/../src/backends/${backend}.cu")
      file(GLOB_RECURSE upstream_inputs CONFIGURE_DEPENDS
           "${GRAPHMINE_${upper}_ROOT}/*.h" "${GRAPHMINE_${upper}_ROOT}/*.hpp"
           "${GRAPHMINE_${upper}_ROOT}/*.cuh" "${GRAPHMINE_${upper}_ROOT}/*.cu")
      list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${upstream_inputs})
    else()
      list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_SOURCE_DIR}/../src/backends/${backend}_stub.cpp")
    endif()
  endforeach()
endif()
set(GRAPHMINE_RUNTIME_MINING_TARGETS "")
set(GRAPHMINE_RUNTIME_MINING_GPU OFF)
if(TARGET graphmine_backend_rdmce)
  foreach(backend IN ITEMS rdmce mce_gpu g2_aimd cuda_ms gpu_maximum_clique maximum_clique_on_gpu
                           graphset_kclique gamma_kclique kcgpu kcoregpu turbobc)
    list(APPEND GRAPHMINE_RUNTIME_MINING_TARGETS graphmine_backend_${backend})
    get_target_property(backend_sources graphmine_backend_${backend} SOURCES)
    get_target_property(backend_directory graphmine_backend_${backend} SOURCE_DIR)
    foreach(source IN LISTS backend_sources)
      if(NOT IS_ABSOLUTE "${source}")
        set(source "${backend_directory}/${source}")
      endif()
      list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${source}")
    endforeach()
  endforeach()
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_SOURCE_DIR}/../CMakeLists.txt")
  foreach(header IN ITEMS maximal_cliques/backend.hpp maximum_clique_backend.hpp k_clique_backend.hpp k_core_backend.hpp betweenness_centrality_backend.hpp)
    list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS "${CMAKE_CURRENT_SOURCE_DIR}/../src/backends/${header}")
  endforeach()
  foreach(profile IN ITEMS RDMCE MCE_GPU G2_AIMD CUDAMS GPU_MAXIMUM_CLIQUE MAXIMUM_CLIQUE_ON_GPU GRAPHSET_KCLIQUE GAMMA_KCLIQUE KCGPU KCOREGPU TURBOBC)
    if(GRAPHMINE_HAS_${profile})
      set(GRAPHMINE_RUNTIME_MINING_GPU ON)
      set(root_name "${profile}")
      if(profile STREQUAL "GRAPHSET_KCLIQUE")
        set(root_name GRAPHSET)
      elseif(profile STREQUAL "GAMMA_KCLIQUE")
        set(root_name GAMMA)
      endif()
      file(GLOB_RECURSE backend_inputs CONFIGURE_DEPENDS
           "${GRAPHMINE_${root_name}_ROOT}/*.h" "${GRAPHMINE_${root_name}_ROOT}/*.hpp"
           "${GRAPHMINE_${root_name}_ROOT}/*.cuh" "${GRAPHMINE_${root_name}_ROOT}/*.cu"
           "${GRAPHMINE_${root_name}_ROOT}/*.c" "${GRAPHMINE_${root_name}_ROOT}/*.cc"
           "${GRAPHMINE_${root_name}_ROOT}/*.cpp")
      list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${backend_inputs})
    endif()
  endforeach()
endif()
if(GRAPHMINE_NATIVE_OPTIMIZATION)
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${optimization_inputs}
    "${CMAKE_CURRENT_SOURCE_DIR}/../tools/prepare_expansion_workers.py"
    "${CMAKE_CURRENT_SOURCE_DIR}/../src/worker_process.hpp"
    "${CMAKE_CURRENT_SOURCE_DIR}/../include/graphmine/problems/validated_expansion.hpp")
endif()
set(GRAPHMINE_RUNTIME_EXTENSION_TARGETS "")
if(TARGET graphmine_community_detection)
  foreach(problem IN ITEMS community_detection quasi_cliques maximal_bicliques graph_motifs
                           subgraph_isomorphism temporal_motif_mining dynamic_triangle_counting
                           repaired_algorithms validated_expansion)
    list(APPEND GRAPHMINE_RUNTIME_EXTENSION_TARGETS graphmine_${problem})
  endforeach()
  # The runtime now executes these adapters and their research kernels. Include
  # their source/build recipes in the evidence identity, including stubs.
  file(GLOB_RECURSE extension_inputs CONFIGURE_DEPENDS
       "${CMAKE_CURRENT_SOURCE_DIR}/../src/*.cpp" "${CMAKE_CURRENT_SOURCE_DIR}/../src/*.hpp"
       "${CMAKE_CURRENT_SOURCE_DIR}/../src/*.cu" "${CMAKE_CURRENT_SOURCE_DIR}/../src/*.cuh"
       "${CMAKE_CURRENT_SOURCE_DIR}/../src/*.h" "${CMAKE_CURRENT_SOURCE_DIR}/../src/*.c"
       "${CMAKE_CURRENT_SOURCE_DIR}/../include/graphmine/*.hpp"
       "${CMAKE_CURRENT_SOURCE_DIR}/../cmake/*.cmake"
       "${CMAKE_CURRENT_SOURCE_DIR}/../tools/prepare_*workers.py")
  list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${extension_inputs}
       "${CMAKE_CURRENT_SOURCE_DIR}/../CMakeLists.txt")
  foreach(root IN ITEMS GLEIDEN PGGC CUQC CUMBE EDTC G2MINER_MOTIF GRAPHSET_MOTIF
                        DUMATO_MOTIF GMATCH EVEREST MAYURA)
    if(GRAPHMINE_${root}_ROOT)
      file(GLOB_RECURSE extension_upstream CONFIGURE_DEPENDS
           "${GRAPHMINE_${root}_ROOT}/*.h" "${GRAPHMINE_${root}_ROOT}/*.hpp"
           "${GRAPHMINE_${root}_ROOT}/*.cuh" "${GRAPHMINE_${root}_ROOT}/*.cu"
           "${GRAPHMINE_${root}_ROOT}/*.c" "${GRAPHMINE_${root}_ROOT}/*.cpp")
      list(APPEND GRAPHMINE_RUNTIME_HASH_INPUTS ${extension_upstream})
    endif()
  endforeach()
  foreach(profile IN ITEMS GLEIDEN PGGC CUQC CUMBE GRAPHMINER_MOTIF GRAPHSET_MOTIF DUMATO_MOTIF
                           GMATCH EVEREST MAYURA EDTC EXPANSION_WORKERS REPAIRED_WORKERS)
    if(GRAPHMINE_HAS_${profile})
      set(GRAPHMINE_RUNTIME_MINING_GPU ON)
    endif()
  endforeach()
endif()
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/Networkit.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/Lemon.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/BoostGraph.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/LAGraph.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/METIS.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/CuVS.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/KaMIS.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/MtKaHyPar.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/KaHyPar.cmake")
include("${CMAKE_CURRENT_SOURCE_DIR}/../cmake/CuGraphGThinker.cmake")
set(_graphmine_normalized_hash_inputs "")
foreach(path IN LISTS GRAPHMINE_RUNTIME_HASH_INPUTS)
  cmake_path(NORMAL_PATH path OUTPUT_VARIABLE normalized_path)
  list(APPEND _graphmine_normalized_hash_inputs "${normalized_path}")
endforeach()
set(GRAPHMINE_RUNTIME_HASH_INPUTS ${_graphmine_normalized_hash_inputs})
list(REMOVE_DUPLICATES GRAPHMINE_RUNTIME_HASH_INPUTS)
list(SORT GRAPHMINE_RUNTIME_HASH_INPUTS)
set(GRAPHMINE_NATIVE_SOURCE_DIGEST "")
foreach(path IN LISTS GRAPHMINE_RUNTIME_HASH_INPUTS)
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${path}")
  file(SHA256 "${path}" hash)
  file(RELATIVE_PATH relative "${CMAKE_CURRENT_SOURCE_DIR}/.." "${path}")
  string(APPEND GRAPHMINE_NATIVE_SOURCE_DIGEST "${relative}:${hash}\n")
endforeach()
string(SHA256 GRAPHMINE_NATIVE_SOURCE_SHA256 "${GRAPHMINE_NATIVE_SOURCE_DIGEST}")
configure_file(catalog_data.hpp.in generated/catalog_data.hpp @ONLY)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/native-source-hashes.txt" "${GRAPHMINE_NATIVE_SOURCE_DIGEST}")

add_library(graphmine_runtime SHARED runtime.cpp registry.cpp validation.cpp representation_cache.cpp views_input.cpp view_profiles.cpp json_graph.cpp json_input.cpp c_api.cpp original_mining.cpp original_optimization.cpp original_extensions.cpp
            families/traversal.cpp families/patterns.cpp families/common.cpp
            families/weighted_paths.cpp families/connectivity.cpp families/centrality.cpp
            families/similarity.cpp families/cliques.cpp families/structure.cpp families/centrality_measures.cpp families/matching.cpp families/flow.cpp families/coloring.cpp families/subgraphs.cpp families/sampling.cpp
            families/density.cpp families/bipartite.cpp families/reachability.cpp families/partitioning.cpp
            families/path_profiles.cpp families/enumeration.cpp
            families/spectral.cpp families/spectral_centrality.cpp families/simrank.cpp numeric.cpp
            families/topology.cpp families/local_community.cpp families/layout.cpp
            families/influence.cpp families/null_models.cpp
            families/steiner.cpp families/alignment.cpp
            pattern_match.cpp families/pattern_matching.cpp families/graphlets.cpp
            families/temporal_motifs.cpp families/frequent_patterns.cpp families/construction.cpp
            families/comparison.cpp families/sparsification.cpp families/entity_resolution.cpp families/anomalies.cpp
            learning.cpp families/supervised_learning.cpp families/embeddings.cpp families/geolocation.cpp families/condensation.cpp
            record_query.cpp families/queries.cpp thirdparty/networkit_measures.cpp thirdparty/cugraph_gthinker_dense.cpp
            thirdparty/cuvs_preparation.cpp graph_output.cpp io/graph_projection.cpp io/table_projection.cpp ../src/core/json.cpp)
add_library(GraphMine::runtime ALIAS graphmine_runtime)
if(GRAPHMINE_WITH_CUGRAPH_GTHINKER)
  target_sources(graphmine_runtime PRIVATE thirdparty/cugraph_gthinker.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(graphmine_runtime graphmine_private_fork_worker)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/cugraph_gthinker_stub.cpp)
endif()
if(GRAPHMINE_WITH_CUVS)
  target_sources(graphmine_runtime PRIVATE thirdparty/cuvs.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(graphmine_runtime graphmine_cuvs_worker)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/cuvs_stub.cpp)
endif()
if(GRAPHMINE_WITH_KAHYPAR)
  target_sources(graphmine_runtime PRIVATE thirdparty/kahypar.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(graphmine_runtime graphmine_kahypar_worker)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/kahypar_stub.cpp)
endif()
if(GRAPHMINE_WITH_KAMIS)
  target_sources(graphmine_runtime PRIVATE thirdparty/kamis.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(graphmine_runtime graphmine_kamis_worker)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/kamis_stub.cpp)
endif()
if(GRAPHMINE_WITH_MT_KAHYPAR)
  target_sources(graphmine_runtime PRIVATE thirdparty/mt_kahypar.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(graphmine_runtime graphmine_mt_kahypar_worker)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/mt_kahypar_stub.cpp)
endif()
if(GRAPHMINE_WITH_METIS)
  target_sources(graphmine_runtime PRIVATE thirdparty/metis.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(graphmine_runtime graphmine_metis_worker)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/metis_stub.cpp)
endif()
if(GRAPHMINE_WITH_LAGRAPH)
  target_sources(graphmine_runtime PRIVATE thirdparty/lagraph.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(graphmine_runtime graphmine_lagraph_worker)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/lagraph_stub.cpp)
endif()
if(GRAPHMINE_WITH_BOOST_GRAPH)
  target_sources(graphmine_runtime PRIVATE thirdparty/boost_graph.cpp)
  # This pinned Graph implementation must precede the existing Boost foundation.
  target_include_directories(graphmine_runtime BEFORE PRIVATE "${_graphmine_boost_graph_root}/include")
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/boost_graph_stub.cpp)
endif()
if(GRAPHMINE_WITH_LEMON)
  target_sources(graphmine_runtime PRIVATE thirdparty/lemon.cpp)
  target_include_directories(graphmine_runtime SYSTEM PRIVATE "${_graphmine_lemon_root}" "${CMAKE_CURRENT_BINARY_DIR}/lemon/include")
  target_link_libraries(graphmine_runtime PRIVATE graphmine_lemon)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/lemon_stub.cpp)
endif()
if(GRAPHMINE_WITH_NETWORKIT)
  target_sources(graphmine_runtime PRIVATE thirdparty/networkit.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(graphmine_runtime graphmine_networkit_worker)
else()
  target_sources(graphmine_runtime PRIVATE thirdparty/networkit_stub.cpp)
endif()
target_compile_features(graphmine_runtime PUBLIC cxx_std_17)
target_include_directories(graphmine_runtime PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/../include>
  $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>
  PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/generated"
          "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
target_link_libraries(graphmine_runtime PRIVATE ${GRAPHMINE_RUNTIME_CORE} OpenSSL::Crypto "${GRAPHMINE_NATIVE_LAPACK}" ICU::uc)
if(GRAPHMINE_RUNTIME_EXTENSION_TARGETS)
  target_link_libraries(graphmine_runtime PRIVATE ${GRAPHMINE_RUNTIME_EXTENSION_TARGETS})
  target_compile_definitions(graphmine_runtime PRIVATE GRAPHMINE_NATIVE_ORIGINAL_EXTENSIONS=1)
endif()
set_target_properties(graphmine_runtime PROPERTIES VERSION 2.0.0 SOVERSION 1 EXPORT_NAME runtime)
if(GRAPHMINE_WITH_CUVS OR GRAPHMINE_WITH_CUGRAPH_GTHINKER OR GRAPHMINE_NATIVE_CUGRAPH OR GRAPHMINE_NATIVE_CUDF OR GRAPHMINE_HAS_TOT OR GRAPHMINE_HAS_WETRIC OR GRAPHMINE_RUNTIME_MINING_GPU OR GRAPHMINE_NATIVE_OPTIMIZATION)
  find_package(CUDAToolkit REQUIRED)
  target_sources(graphmine_runtime PRIVATE cuda_device.cpp)
  target_link_libraries(graphmine_runtime PRIVATE CUDA::cudart)
else()
  target_sources(graphmine_runtime PRIVATE device_stub.cpp)
endif()
if(GRAPHMINE_NATIVE_OPTIMIZATION)
  add_dependencies(graphmine_runtime graphmine_native_worker_ecl_flow graphmine_native_worker_hungarian)
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_compile_definitions(graphmine_runtime PRIVATE GRAPHMINE_NATIVE_OPTIMIZATION=1
    GRAPHMINE_WORKER_BUILD_DIR="${CMAKE_CURRENT_BINARY_DIR}/optimization-workers"
    GRAPHMINE_WORKER_INSTALL_DIR="${CMAKE_INSTALL_FULL_LIBEXECDIR}/graphmine")
  target_link_libraries(graphmine_runtime PRIVATE ${CMAKE_DL_LIBS})
endif()
if(GRAPHMINE_RUNTIME_MINING_TARGETS)
  target_link_libraries(graphmine_runtime PRIVATE ${GRAPHMINE_RUNTIME_MINING_TARGETS})
  target_include_directories(graphmine_runtime PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../src")
  target_compile_definitions(graphmine_runtime PRIVATE GRAPHMINE_NATIVE_ORIGINAL_MINING=1)
endif()
if(TARGET graphmine_triangle_counting)
  target_link_libraries(graphmine_runtime PRIVATE graphmine_triangle_counting)
  target_compile_definitions(graphmine_runtime PRIVATE GRAPHMINE_NATIVE_ORIGINAL_TRIANGLES=1)
endif()
if(GRAPHMINE_NATIVE_CUGRAPH)
  find_package(CUDAToolkit REQUIRED)
  find_path(GRAPHMINE_CUGRAPH_INCLUDE cugraph_c/graph.h HINTS "${GRAPHMINE_LIBCUGRAPH_ROOT}/include" REQUIRED)
  find_library(GRAPHMINE_CUGRAPH_LIBRARY cugraph_c HINTS "${GRAPHMINE_LIBCUGRAPH_ROOT}/lib64" "${GRAPHMINE_LIBCUGRAPH_ROOT}/lib" REQUIRED)
  # New extension profiles are admitted only for the reviewed upstream build.
  # An unidentifiable installation can still expose the historical profiles.
  set(GRAPHMINE_CUGRAPH_EXTENSION_PIN_MATCH 0)
  set(_graphmine_cugraph_commit_file "${GRAPHMINE_LIBCUGRAPH_ROOT}/GIT_COMMIT")
  if(EXISTS "${_graphmine_cugraph_commit_file}")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${_graphmine_cugraph_commit_file}")
    file(READ "${_graphmine_cugraph_commit_file}" _graphmine_cugraph_commit)
    string(STRIP "${_graphmine_cugraph_commit}" _graphmine_cugraph_commit)
    if(_graphmine_cugraph_commit STREQUAL "8ff922fabf4521cf540a7ac3cfae857f7edc6f10")
      set(GRAPHMINE_CUGRAPH_EXTENSION_PIN_MATCH 1)
    endif()
  endif()
  target_compile_definitions(graphmine_runtime PRIVATE
    GRAPHMINE_CUGRAPH_EXTENSION_PIN_MATCH=${GRAPHMINE_CUGRAPH_EXTENSION_PIN_MATCH})
  target_sources(graphmine_runtime PRIVATE cugraph.cpp cugraph_reference.cpp)
  target_include_directories(graphmine_runtime PRIVATE "${GRAPHMINE_CUGRAPH_INCLUDE}")
  target_link_libraries(graphmine_runtime PRIVATE "${GRAPHMINE_CUGRAPH_LIBRARY}" CUDA::cudart)
  # Native wheels carry normal ELF libraries. Explicit dependency directories
  # support them without importing their Python distributions at runtime.
else()
  target_sources(graphmine_runtime PRIVATE gpu_stub.cpp)
endif()
if(GRAPHMINE_NATIVE_CUGRAPH_CPP)
  find_library(GRAPHMINE_CUGRAPH_CPP_LIBRARY cugraph HINTS "${GRAPHMINE_LIBCUGRAPH_ROOT}/lib64" "${GRAPHMINE_LIBCUGRAPH_ROOT}/lib" REQUIRED)
  target_sources(graphmine_runtime PRIVATE cugraph_cpp.cpp)
  target_compile_features(graphmine_runtime PRIVATE cxx_std_20)
  target_include_directories(graphmine_runtime PRIVATE ${GRAPHMINE_RAPIDS_INCLUDE_DIRS})
  target_link_libraries(graphmine_runtime PRIVATE "${GRAPHMINE_CUGRAPH_CPP_LIBRARY}")
else()
  target_sources(graphmine_runtime PRIVATE cugraph_cpp_stub.cpp)
endif()
if(GRAPHMINE_NATIVE_CUDF)
  find_package(CUDAToolkit REQUIRED)
  find_path(GRAPHMINE_CUDF_INCLUDE cudf/io/csv.hpp HINTS "${GRAPHMINE_LIBCUDF_ROOT}/include" REQUIRED)
  find_library(GRAPHMINE_CUDF_LIBRARY cudf HINTS "${GRAPHMINE_LIBCUDF_ROOT}/lib64" "${GRAPHMINE_LIBCUDF_ROOT}/lib" REQUIRED)
  target_sources(graphmine_runtime PRIVATE io/cudf_csv.cpp)
  target_compile_features(graphmine_runtime PRIVATE cxx_std_20)
  target_include_directories(graphmine_runtime PRIVATE "${GRAPHMINE_CUDF_INCLUDE}" ${GRAPHMINE_RAPIDS_INCLUDE_DIRS})
  target_link_libraries(graphmine_runtime PRIVATE "${GRAPHMINE_CUDF_LIBRARY}" CUDA::cudart)
else()
  target_sources(graphmine_runtime PRIVATE io_stub.cpp)
endif()
if(GRAPHMINE_NATIVE_CUGRAPH OR GRAPHMINE_NATIVE_CUDF)
  # Some native RAPIDS distributions use a local-only RUNPATH. Declare their
  # sibling libraries as direct dependencies so a standalone process finds
  # them through this library's configured search paths, without Python preload.
  set(GRAPHMINE_RAPIDS_DIRECT_DEPENDENCIES "")
  foreach(name IN ITEMS librmm.so librapids_logger.so libraft.so libcuvs.so libkvikio.so libnvcomp.so.5 libnvJitLink.so.12)
    foreach(directory IN LISTS GRAPHMINE_RAPIDS_LIBRARY_DIRS)
      if(EXISTS "${directory}/${name}")
        list(APPEND GRAPHMINE_RAPIDS_DIRECT_DEPENDENCIES "${directory}/${name}")
        break()
      endif()
    endforeach()
  endforeach()
  # Kokkos's nvcc link wrapper moves linker options ahead of library operands.
  # A paired --as-needed would then drop these direct dependencies again.
  target_link_options(graphmine_runtime PRIVATE "LINKER:--no-as-needed")
  target_link_libraries(graphmine_runtime PRIVATE ${GRAPHMINE_RAPIDS_DIRECT_DEPENDENCIES})
  foreach(directory IN LISTS GRAPHMINE_RAPIDS_LIBRARY_DIRS)
    target_link_options(graphmine_runtime PUBLIC "LINKER:-rpath-link,${directory}")
  endforeach()
  set_property(TARGET graphmine_runtime APPEND PROPERTY BUILD_RPATH "${GRAPHMINE_RAPIDS_LIBRARY_DIRS}")
  set_property(TARGET graphmine_runtime APPEND PROPERTY INSTALL_RPATH "${GRAPHMINE_RAPIDS_LIBRARY_DIRS}")
  target_link_options(graphmine_runtime PRIVATE "LINKER:--disable-new-dtags")
endif()

add_executable(graphmine_native_cli cli.cpp ../src/core/json.cpp)
target_include_directories(graphmine_native_cli PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
target_link_libraries(graphmine_native_cli PRIVATE GraphMine::runtime)
set_target_properties(graphmine_native_cli PROPERTIES OUTPUT_NAME graphmine-native INSTALL_RPATH "$ORIGIN/../${CMAKE_INSTALL_LIBDIR}")
install(TARGETS graphmine_runtime graphmine_native_cli EXPORT GraphMineRuntimeTargets
        LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR} RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
install(FILES ../include/graphmine/runtime.hpp ../include/graphmine/runtime_c.h
              ../include/graphmine/graph.hpp ../include/graphmine/views.hpp
        DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/graphmine)
install(FILES ../../catalog/family.json ../../catalog/problems.json ../../catalog/algo.json
        DESTINATION ${CMAKE_INSTALL_DATADIR}/graphmine)
install(EXPORT GraphMineRuntimeTargets NAMESPACE GraphMine:: DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/GraphMineRuntime)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/GraphMineRuntimeConfig.cmake" "include(\"\${CMAKE_CURRENT_LIST_DIR}/GraphMineRuntimeTargets.cmake\")\n")
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/GraphMineRuntimeConfig.cmake" DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/GraphMineRuntime)

if(BUILD_TESTING OR GRAPHMINE_BUILD_TESTS)
  find_package(Threads REQUIRED)
  add_executable(graphmine_cpu_views_golden tests/cpu_views_golden.cpp)
  target_include_directories(graphmine_cpu_views_golden PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_cpu_views_golden PRIVATE GraphMine::runtime)
  add_test(NAME graphmine_cpu_view_declarations COMMAND graphmine_cpu_views_golden --self-test)
  add_executable(graphmine_core_view_test tests/core_view_test.cpp)
  target_link_libraries(graphmine_core_view_test PRIVATE ${GRAPHMINE_RUNTIME_CORE})
  add_test(NAME graphmine_core_views COMMAND graphmine_core_view_test)
  add_test(NAME graphmine_normalizer_edge_cases COMMAND graphmine_normalizer_golden --self-test)
  add_library(graphmine_normalizer_audit SHARED tests/normalizer_audit.cpp)
  target_include_directories(graphmine_normalizer_audit PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_normalizer_audit PRIVATE GraphMine::runtime ${CMAKE_DL_LIBS})
  add_executable(graphmine_normalizer_golden tests/normalizer_golden.cpp)
  target_include_directories(graphmine_normalizer_golden PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_normalizer_golden PRIVATE GraphMine::runtime)
  add_executable(graphmine_views_test tests/views_test.cpp ../src/core/json.cpp)
  target_include_directories(graphmine_views_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_views_test PRIVATE GraphMine::runtime Threads::Threads)
  foreach(suite IN ITEMS spec normalization weights records_exact bipartite structured determinism cache)
    add_test(NAME graphmine_views_${suite} COMMAND graphmine_views_test ${suite})
  endforeach()
  add_executable(graphmine_selection_test tests/selection_test.cpp ../src/core/json.cpp)
  target_include_directories(graphmine_selection_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_selection_test PRIVATE GraphMine::runtime)
  foreach(suite IN ITEMS contracts independent coloring subgraphs walks sampling probability boundaries large)
    add_test(NAME graphmine_selection_${suite}_cpu COMMAND graphmine_selection_test ${suite} cpp)
  endforeach()
  add_executable(graphmine_flow_test tests/flow_test.cpp ../src/core/json.cpp)
  target_include_directories(graphmine_flow_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_flow_test PRIVATE GraphMine::runtime)
  foreach(suite IN ITEMS contracts edges vertices boundaries)
    add_test(NAME graphmine_flow_${suite}_cpu COMMAND graphmine_flow_test ${suite})
  endforeach()
  add_executable(graphmine_matching_test tests/matching_test.cpp ../src/core/json.cpp)
  target_include_directories(graphmine_matching_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_matching_test PRIVATE GraphMine::runtime)
  foreach(suite IN ITEMS contracts general bipartite boundaries)
    add_test(NAME graphmine_matching_${suite}_cpu COMMAND graphmine_matching_test ${suite})
  endforeach()
  add_executable(graphmine_runtime_test tests/runtime_test.cpp ../src/core/json.cpp)
  target_include_directories(graphmine_runtime_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_runtime_test PRIVATE GraphMine::runtime)
  add_test(NAME graphmine_runtime_contracts COMMAND graphmine_runtime_test contracts)
  add_test(NAME graphmine_runtime_bfs_cpu COMMAND graphmine_runtime_test bfs cpu)
  add_test(NAME graphmine_runtime_triangles_cpu COMMAND graphmine_runtime_test triangles cpp)
  add_executable(graphmine_reference_test tests/reference_test.cpp ../src/core/json.cpp)
  target_include_directories(graphmine_reference_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_reference_test PRIVATE GraphMine::runtime)
  foreach(suite IN ITEMS contracts paths forests connectivity rank similarity)
    add_test(NAME graphmine_reference_${suite}_cpu COMMAND graphmine_reference_test ${suite} cpu)
  endforeach()
  add_executable(graphmine_structure_test tests/structure_test.cpp ../src/core/json.cpp)
  target_include_directories(graphmine_structure_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_structure_test PRIVATE GraphMine::runtime)
  foreach(suite IN ITEMS contracts truss blocks boundaries)
    add_test(NAME graphmine_structure_${suite}_cpu COMMAND graphmine_structure_test ${suite} cpp)
  endforeach()
  add_executable(graphmine_mining_test tests/mining_test.cpp ../src/core/json.cpp)
  add_executable(graphmine_centrality_test tests/centrality_test.cpp ../src/core/json.cpp)
  target_include_directories(graphmine_centrality_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_centrality_test PRIVATE GraphMine::runtime)
  foreach(suite IN ITEMS contracts degree betweenness weighted boundaries)
    add_test(NAME graphmine_centrality_${suite}_cpu COMMAND graphmine_centrality_test ${suite} cpp)
  endforeach()
  target_include_directories(graphmine_mining_test PRIVATE "${GRAPHMINE_RUNTIME_BOOST_INCLUDE}")
  target_link_libraries(graphmine_mining_test PRIVATE GraphMine::runtime)
  foreach(suite IN ITEMS contracts maximal maximum fixed core optimization boundaries)
    add_test(NAME graphmine_mining_${suite}_cpu COMMAND graphmine_mining_test ${suite} cpp)
  endforeach()
endif()
