# Rebuild the MatchboxMT Suitor worker

The installed source folder contains
the original C solver with its GPL version 2 or later notice, the adapter
and two minimal interface headers. See the accompanying GPL-2, PROVENANCE.json
and SOURCE_LOCK.json in the parent folder. Run inside the installed
`source` folder on Linux.

```sh
cc -std=c11 -Imatchbox_suitor -c matchingHalfApproxDominatingSuitorSerialNewD.c -o suitor.o
c++ -std=c++17 matchbox_suitor_worker.cpp suitor.o -o graphmine-worker-matchbox-suitor
```

The executable accepts two file paths. The first file has vertex and
edge counts followed by undirected triples of zero-based endpoints in
increasing order and their integer comparison ranks. Positive ranks
must be distinct. The output has a revision and vertex count followed
by one partner and rank per vertex. The unmatched pair is `-1 0`.
