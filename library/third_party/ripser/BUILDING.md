Rebuilding the unchanged original worker
========================================

Run in the installed `share/graphmine/sources/ripser` directory, or this checkout's `upstream` directory:

```sh
c++ -O3 -DNDEBUG -std=c++11 -DUSE_COEFFICIENTS ripser.cpp -o graphmine-worker-ripser
```

The optional native backend compiles the original coefficient-field support.
All algorithm source files are unchanged. The original source and MIT license
are included in the installation. No Python runtime is required.
