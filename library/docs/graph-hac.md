# Average-linkage clustering with GBBS and ParHAC

Run `graph-hac` with an explicit CPU backend. Each worker uses one Parlay
thread. Both options are off by default. The upstream methods make parallel
merge decisions even in this execution mode.

| Backend | CMake option | Original entry point |
| --- | --- | --- |
| `gbbs-parhac` | `GRAPHMINE_WITH_GBBS_PARHAC=ON` | [ParallelUPGMA](https://github.com/ParAlg/gbbs/blob/382b069e8611cf3c4c6a1c611bf0179144c46c31/benchmarks/Clustering/ParallelHAC/ParallelHAC.h) |
| `parhac` | `GRAPHMINE_WITH_PARHAC=ON` | [ParHac](https://github.com/ParAlg/ParHAC/blob/feb0f7246c28dd8e771662bb64e2c7b405d6a05a/examples/parhac/parhac/ParHac.h) |

Both accept 2 to 128 connected vertices, undirected edges and up to 16,384
raw records. Ignore self-loops. In `unweighted` mode one or more records
give a single tie of strength one. In `edge_weight` mode retain the maximum
similarity for each pair. A retained similarity must lie in [1/4096, 4096].

```sh
graphmine-native run graph-hac INPUT.json --device cpu --backend gbbs-parhac
```

## Reading the hierarchy

Map the cluster indices 0 through n−1 to the typed vertex IDs in `leaves`.
Each `merges` row joins the live clusters `left` and `right`, creating a new
`cluster` of the indicated size. The final cluster has index 2n−2. Independent
merges can increase in score. Use the given order to reconstruct the tree.

For clusters A and B, sum the strengths across them and divide by |A||B|.
Every missing cross pair contributes zero. `similarity` gives this average
and `best_similarity` gives the largest current average. Both have an
`_exact` fraction. GraphMine checks every merge against the binary64 input
after normalization and rejects the whole result if 11 times the selected
average is less than 10 times the largest. This local guarantee is checked
separately from the solver setting ε = 0.01. No global optimum is claimed.
A failed check returns an error without substituting another solver.

## Source and build details

GBBS uses the original 2021 `cluster` revision. Its PAM gitlink lacks two
interfaces. A separate [patch](../third_party/gbbs-parhac/pam-call-compatibility.patch)
applies to staged PAM headers. It forwards conditional traversal to PAM's
in-order traversal, suppresses calls after the first false result and supplies
the matching key to the original combination callback during sorted insertion.
No GBBS or ParlayLib source changes. Retain all three MIT notices. The worker
reports a `bucket_threshold` for each original merge.

For private local evaluation of the separate authors' release, set
`GRAPHMINE_PARHAC_SOURCE` to the root of the [locked external checkout](../third_party/parhac/PROVENANCE.json).
The repository has no overall redistribution grant. Keep this source and
compiled worker private. CMake checks every required header and the bundled
ParlayLib license. This worker uses Aspen and CPAM without differential
encoding. Its internal termination test stops below 0.01. Multiplying the
binary32 input by 2¹⁸ preserves ordering and gives a minimum nonzero
cross average of 64 / (64 × 64), above that cutoff. The adapter divides
`upstream_similarity` by the same scale. The independently measured
`similarity` can differ from this reported score.
