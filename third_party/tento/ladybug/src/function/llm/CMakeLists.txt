add_library(lbug_llm_function
        OBJECT
        llm_functions.cpp
        llm_answer_store.cpp
        llm_image.cpp
        llm_build_graph.cpp
        llm_rewrite.cpp
        llm_runtime.cpp
        llm_subgraph.cpp
        llm_table_functions.cpp
        semantic_traverse.cpp
        prompt_template.cpp)

# The runtime calls OpenAI-compatible HTTPS endpoints through cpp-httplib; the core library already
# links OpenSSL 3 outside of WASM builds.
if(NOT BUILD_WASM)
    find_package(OpenSSL 3 REQUIRED)
    target_compile_definitions(lbug_llm_function PRIVATE CPPHTTPLIB_OPENSSL_SUPPORT)
    target_include_directories(lbug_llm_function PRIVATE ${OPENSSL_INCLUDE_DIR})
endif()

set(ALL_OBJECT_FILES
        ${ALL_OBJECT_FILES} $<TARGET_OBJECTS:lbug_llm_function>
        PARENT_SCOPE)
