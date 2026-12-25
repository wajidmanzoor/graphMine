# Historical Hornet KTruss on GPU

Use `backend="hornet-ktruss"` and `device="gpu"` explicitly for
`k-truss`. Supply 2 through 64 undirected vertices and 1 through 256
distinct nonloop edges. GraphMine ignores weights, drops loops, bundles
parallel edges and preserves the original typed vertex and edge IDs.
The result includes every truss number, the maximum and the optional
`requested_k` selection.

## Original implementation and scope

This [historical revision](https://github.com/hornet-gt/hornet/tree/6460a1d23ebe9964cd3cbf071945c99f0e527b13)
uses the name cuStinger. It predates the 2018 Hornet API. Its
[exact dependency revision](https://github.com/hornet-gt/hornet/tree/c0d7a2fc94649cc9d6ba35bf93ca30f08b1bf15b)
matches the original gitlink. The [source lock](../third_party/hornet-ktruss/SOURCE_LOCK.json)
records both archives and all 175 original files. The later [Hornet worker](hornet.md)
has its own revision, option and executable.

The worker calls `KTruss::runForK` in increasing order on the shrinking
graph. A read-only observer calls the original vertex operator and copies
each batch before the graph deletes it. Removal at threshold k yields
truss number k − 1. Both directions must be deleted together. For every
edge of reported level t the native runtime verifies at least t − 2
triangles among edges of level t or higher. Immediately before that edge's
removal, at most t − 2 incident triangles may remain. These bounds certify
membership and maximality, including cascades within a threshold.

The original batch binding mirrors deletions before removing duplicates.
The host allocator reserves two flags per directed arc and initializes the
integer scratch arrays, including CUB prefix scan sentinels. The maximum
input has 512 directed arcs and at most 1,024 mirrored deletion records.
Larger exploratory cases exposed uninitialized reads in the pinned CUB
paths, so the adapter rejects them. The [build patch](../third_party/hornet-ktruss/patches/cub-call.patch)
adds CUDA host and device annotations to the original selection predicate.
The algorithm source is unchanged.

## Build

Use Linux x86-64 with Python 3.11 or later, GNU patch, dpkg-deb and a C++
compiler. The explicit cache preparation step shares the 13 locked compiler
archives with Hornet. Native builds use this offline cache and generate
compute capability 6.0 PTX with CUDA 10.2 and GCC 7.

```sh
python3 library/third_party/hornet-ktruss/build_worker.py --cache /tmp/graphmine-native-dependencies --fetch
cmake -S library/runtime -B build/hornet-ktruss -DGRAPHMINE_WITH_HORNET_KTRUSS=ON \
  -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE=/tmp/graphmine-native-dependencies
cmake --build build/hornet-ktruss --target graphmine-native
cmake --install build/hornet-ktruss --prefix "$PWD/install/hornet-ktruss"
```

The option defaults to OFF. The installed library locates the isolated worker
under `libexec/graphmine`. Its receipt and notices are under
`share/graphmine/licenses/hornet-ktruss`.
