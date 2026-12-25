# Matchmaker2 bipartite matching

The optional CUDA worker uses the [Georgia Tech Matchmaker2
release](http://tda.gatech.edu/software/matchmaker2/index.html) of
February 14, 2013. The [paper](https://doi.org/10.1007/978-3-642-40047-6_84)
describes several algorithms. This profile selects the original
`APFB_GPUBFS` routine, MT=8 with an empty initial matching. The institutional
archive was served over HTTP. The seven retained files also matched
the Git objects at the [pinned mirror](https://github.com/GregorySchwing/matchmaker2/tree/bdefbd0a4aa73c2134f9e5a924fe541a431969b4).
The commit identifies that mirror. [Provenance](../third_party/matchmaker2/PROVENANCE.json)
records the release SHA-256 and GPL-3.0-or-later notice.

```bash
cmake -S library/runtime -B build-matchmaker2 -DGRAPHMINE_WITH_MATCHMAKER2=ON \
  -DGRAPHMINE_MATCHMAKER2_ARCHITECTURE=89
cmake --build build-matchmaker2 --target graphmine-native
cmake --install build-matchmaker2 --prefix "$PWD/install-matchmaker2"
```

This option defaults to OFF. Use a Linux C++17 toolchain with CUDA.
Select `backend="matchmaker2", device="gpu"` and
`parameters={"objective": "maximum_cardinality"}` on the public
`bipartite-matching` problem. Each vertex needs `attributes.side`
equal to `left` or `right`. Supply 1..256 vertices per side and up to
8192 distinct pairs. The unweighted profile ignores weights, keeps the
first parallel edge ID, and rejects directed graphs, loops, same-side
pairs and approximate requests. Empty matchings are valid.
`perfect_matching_required=true` requires coverage of the smaller side.

The build renames only the dormant example main and discards unused
driver sections. It compiles the original host routine and CUDA unit
without patches. The original swap and cleanup kernels use negative
markers as indices. The worker passes interior pointers to initialized
arrays so the column markers −2 and −1 and predecessor marker −1 have
defined cells. One block with one thread serializes writes to shared
matches. There is no parallel speed claim.

The host checks both mate arrays and each original edge. In the final
upstream search, reached columns have negative levels. Unreached
columns plus the neighbors of reached columns cover every edge.
The cover must have the same size as the matching. This proves maximum
cardinality and certifies any infeasible full-coverage request.
The diagnostic `vertex_cover` uses original IDs. See the
[installed and CUDA checks](../../docs-internal/extension/matchmaker2_checks.json).
