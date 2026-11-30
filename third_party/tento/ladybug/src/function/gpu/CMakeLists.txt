add_library(lbug_gpu_function
        OBJECT
        gpu_cpu.cpp
        gpu_graph.cpp
        gpu_info.cpp
        gpu_page_rank.cpp
        gpu_structure.cpp)

set(ALL_OBJECT_FILES
        ${ALL_OBJECT_FILES} $<TARGET_OBJECTS:lbug_gpu_function>)

if(LBUG_ENABLE_GPU)
    # The kernels include function/gpu/gpu_kernels.h and CUDA headers only, never other Ladybug
    # headers, so they compile as C++17 CUDA without the project's C++20 settings.
    add_library(lbug_gpu_kernels
            OBJECT
            kernels/betweenness.cu
            kernels/components.cu
            kernels/device.cu
            kernels/k_core.cu
            kernels/louvain.cu
            kernels/page_rank.cu
            kernels/triangle_count.cu)
    # The project-wide GCC warning flags from add_compile_options are not nvcc options.
    set_property(TARGET lbug_gpu_kernels PROPERTY COMPILE_OPTIONS "")
    set_target_properties(lbug_gpu_kernels PROPERTIES
            CUDA_STANDARD 17
            CUDA_STANDARD_REQUIRED ON
            POSITION_INDEPENDENT_CODE ON)
    # No fused multiply-add, so GPU results match the CPU reference implementations exactly.
    target_compile_options(lbug_gpu_kernels PRIVATE --fmad=false)
    set(ALL_OBJECT_FILES ${ALL_OBJECT_FILES} $<TARGET_OBJECTS:lbug_gpu_kernels>)
else()
    add_library(lbug_gpu_no_cuda OBJECT gpu_no_cuda.cpp)
    set(ALL_OBJECT_FILES ${ALL_OBJECT_FILES} $<TARGET_OBJECTS:lbug_gpu_no_cuda>)
endif()

set(ALL_OBJECT_FILES ${ALL_OBJECT_FILES} PARENT_SCOPE)
