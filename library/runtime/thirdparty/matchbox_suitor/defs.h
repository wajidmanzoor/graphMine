#pragma once

// MatchboxMT CSR interface used by the serial Suitor entry point. Kept
// separate from the historical driver, RNG and unrelated SNAP interfaces.
typedef struct {
  long head;
  long tail;
  double weight;
} edge;

typedef struct {
  long numVertices;
  long sVertices;
  long numEdges;
  long* edgeListPtrs;
  edge* edgeList;
} graph;

#ifdef __cplusplus
extern "C" {
#endif
void algoEdgeApproxDominatingEdgesSuitorSerialNew(graph*, long*);
#ifdef __cplusplus
}
#endif
