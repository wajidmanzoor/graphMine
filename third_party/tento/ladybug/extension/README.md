# Extensions (subset)

This directory holds part of [ladybugdb/extensions](https://github.com/ladybugdb/extensions) at
`bf74ab6`, the commit that upstream ladybug v0.21.0 (`d7225cea5`, this repository's base) pins as
its `extension` submodule. Only the extensions we build are here: `llm`, `vector`, `algo` and
`httpfs` (the `llm` extension compiles part of it), plus the top-level `CMakeLists.txt`,
`extension_config.cmake` and `LICENSE`.

Local changes:

* `llm/`: `CREATE_IMAGE_EMBEDDING`, the `openrouter` embedding provider, the Vertex AI request fix,
  `CREATE_EMBEDDING` reading each row's own input, and a renamed CMake target. See
  `../docs/llm_image_embedding.md`.
* `vector/`: `VECTOR_KNN_JOIN` (`src/function/vector_knn_join.cpp`); the projected-graph binding and
  query-vector quantization of `QUERY_VECTOR_INDEX` moved to `src/include/function/hnsw_query_utils.h`
  so that both use them. See `../docs/llm_image_embedding.md`.
* `algo/`: OpenMP is required only with `ICEBUG_ENABLED` (no other source uses it), so the extension
  builds with AppleClang, which has no OpenMP. Built with `-DICEBUG_ENABLED=OFF`, which leaves out the
  `GDS_*` functions (they need a prebuilt download and Arrow); WCC, SCC, PageRank, K-core, Louvain and
  spanning forest are there.

Build (a separate build directory, so the main one keeps its settings):

```
SDK=$(xcrun --show-sdk-path)
cmake -S . -B build/ext-release -DCMAKE_BUILD_TYPE=Release -DBUILD_EXTENSIONS="llm;vector;algo" \
    -DICEBUG_ENABLED=OFF -DBUILD_PYTHON=FALSE -DBUILD_SHELL=FALSE -DBUILD_TESTS=FALSE \
    -DOPENSSL_ROOT_DIR=/opt/homebrew/opt/openssl@3 \
    -DCURL_LIBRARY=$SDK/usr/lib/libcurl.tbd -DCURL_INCLUDE_DIR=$SDK/usr/include
cmake --build build/ext-release --target lbug_llm_extension lbug_vector_extension lbug_algo_extension -j 4
# -> extension/{llm,vector,algo}/build/lib{llm,vector,algo}.lbug_extension
```

Rebuild the extensions after changing core headers: they are loaded into the core library and must
see the same class layouts.
