# Not lbug_llm_function: the core's src/function/llm (llm()) already uses that target name.
add_library(lbug_llm_ext_function
        OBJECT
        create_embedding.cpp
        image_input.cpp
        ai_extract.cpp)

set(LLM_EXTENSION_OBJECT_FILES
        ${LLM_EXTENSION_OBJECT_FILES} $<TARGET_OBJECTS:lbug_llm_ext_function>
        PARENT_SCOPE)
