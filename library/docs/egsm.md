# EGSM for non-induced subgraph isomorphism

Enable `-DGRAPHMINE_WITH_EGSM=ON` in a local native build and request
`backend="egsm", device="gpu"` explicitly. The default is off. The tested
toolchain is CUDA 12.8, toolkit CUB 2.7.0 and SM 89. The worker is installed
under `libexec/graphmine` together with the license and source locks under
`share/graphmine/licenses/egsm`. The MIT source revision and exact file
selection are recorded in [provenance](../third_party/egsm/PROVENANCE.json).

Use a simple undirected host of up to 64 vertices and a connected simple
query of 2 through 5 vertices. The number of possible injections must be at
most 65,536. Use either no predicates or one vertex predicate such as
`{"field":"label","operator":"eq_query"}` on present strings for every
vertex. The field may also be `type`. Edge predicates, loops, duplicate
edges, induced matching and disconnected queries are unsupported.

The worker runs EGSM's hashed trie filter, GSI plan and adaptive DFS join.
An extra disconnected copy of the query ensures the original kernels have
positive work at every level even for empty results. Connectedness keeps
each tuple entirely inside one component. With the copy included, a join
prefix of length j can produce at most nPj + kPj rows for n host vertices
and k query vertices. A prefix with more than n vertices cannot occur on
the host. At these limits the full pool of 2^22 words fits all levels.
Disabled nested load balancing is compiled out. The staged build adds
warp synchronization and checks for root-level accesses to absent parent
state. See [the build script](../cmake/prepare_egsm.py) for each change.

The adapter reads the actual device result tuples in query order using
`res_pos`, rejects any mixed tuple and checks the real and control sets
separately against independent CPU enumeration. Only the host tuples
are returned. Matches are ordered by canonical vertex positions, preserving
typed external identifiers. `result_limit` caps the returned prefix after
verification. Exactly reaching the limit is complete if no more results
exist. This bounded profile pays for full verification on every call.
