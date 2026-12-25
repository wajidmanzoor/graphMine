Rebuilding the unchanged original worker
========================================

Run in the installed `share/graphmine/sources/ripser-plusplus` directory, or this checkout's `upstream` directory:

```sh
nvcc -O3 -DNDEBUG -std=c++14 -arch=sm_89 -Xcompiler=-fopenmp -DPRINT_PERSISTENCE_PAIRS -I ripserplusplus/include ripserplusplus/ripser++.cu ripserplusplus/include/phmap_interface/phmap_interface.cpp -o graphmine-worker-ripserpp
```

The CUDA architecture is configurable in GraphMine through
`GRAPHMINE_RIPSERPP_ARCHITECTURES` (default89). Ripser++ requires the CUDA toolkit
and OpenMP; its original `PRINT_PERSISTENCE_PAIRS` option exposes essential
intervals omitted by its returned barcode array. All algorithm source files
are unchanged. Main-source and bundled dependency licenses and notices are
installed under `share/graphmine/licenses/ripser-plusplus`.
