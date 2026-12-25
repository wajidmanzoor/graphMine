// Process adapter for the hash-checked single-rank VLSI router.
#include "vlsi_steiner_protocol.h"
#include <fenv.h>
#include <limits.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>

#include "macros.h"
#include "utils.h"
#include "fw-serial.h"
#include "one-star.h"
#include "build-solution.h"
#include "mst.h"

#if !defined(__STDC_IEC_559__) || defined(__FAST_MATH__)
#error "VLSI Steiner requires IEC 60559 float operations"
#endif
// remSpanned iterates over the full buffer, including its inactive suffix.
#define malloc(bytes) calloc(1, (bytes))
#include "two-star.h"
#undef malloc

extern void fw_gpu(unsigned int, const int*, int*, int*);
enum { N = GM_VLSI_VERTICES, K = GM_VLSI_GROUPS };
static int graph[N*N], distance_table[N*N], pred[N*N], paths[N*N], induced[N*N];
static int groups[K*(N+1)], costs[N*K], nearest[N*K];

static bool read_problem(FILE *in, int *vertices, int *demands) {
  int n, m, k;
  if (fscanf(in, "%d%d%d", &n, &m, &k) != 3 || n < 3 || n > N ||
      m < n-1 || m > n*(n-1)/2 || k < 2 || k > K || k >= n) return false;
  *vertices = n;
  *demands = k;
  for (int i = 0; i < n*n; ++i) {
    graph[i] = i % (n+1) == 0 ? 0 : INF;
    paths[i] = induced[i] = INF;
  }
  for (int i = 0; i < m; ++i) {
    int u, v, weight;
    if (fscanf(in, "%d%d%d", &u, &v, &weight) != 3 || u < 0 || u >= n ||
        v < 0 || v >= n || graph[u*n+v] != INF || weight < 1 ||
        weight > GM_VLSI_WEIGHT) return false;
    graph[u*n+v] = graph[v*n+u] = weight;
  }
  bool seen[N] = {0};
  for (int g = 0; g < k; ++g) {
    int *row = groups + g*(n+1);
    if (fscanf(in, "%d", row) != 1 || *row < 1 || *row > n) return false;
    for (int j = 1; j <= *row; ++j) {
      int v;
      if (fscanf(in, "%d", &v) != 1 || v < 0 || v >= n || seen[v]) return false;
      seen[v] = true;
      row[j] = v;
    }
  }
  char extra;
  return fscanf(in, " %c", &extra) == EOF && !ferror(in);
}

// Tight, strictly decreasing predecessors certify attainability. The
// inequalities on original edges certify shortest distances from every root.
static bool closure(int n) {
  constructInitialMatixOfPredecessors(graph, pred, n);
  fw_gpu(n, graph, distance_table, pred);
  for (int i = 0; i < n; ++i) {
    int *d = distance_table + i*n;
    if (d[i] != 0) return false;
    for (int v = 0; v < n; ++v)
      if (d[v] < 0 || d[v] > (n-1)*GM_VLSI_WEIGHT) return false;
    for (int v = 0; v < n; ++v) {
      if (v == i) continue;
      int u = pred[i*n+v];
      if (u < 0 || u >= n || u == v || d[v] != d[u] + graph[u*n+v]) return false;
      for (int w = 0; w < n; ++w)
        if (d[v] > d[w] + graph[w*n+v]) return false;
    }
  }
  return true;
}

static bool add_path(int i, int j, int n) {
  int path[2*N];
  int count = getPath(i, j, n, path, pred, graph);
  if (count < 0 || count >= n) return false;
  int current = i, weight = 0;
  for (int t = 0; t < count; ++t) {
    int u = path[2*t], v = path[2*t+1];
    if (u != current || v < 0 || v >= n || graph[u*n+v] == INF) return false;
    drawEdge(u, v, n, paths, graph);
    weight += graph[u*n+v];
    current = v;
  }
  return current == j && weight == distance_table[i*n+j];
}

static bool expand(const struct TwoStar *tree, int n, int k) {
  if (tree->root < 0 || tree->root >= n || tree->numPar < 1 || tree->numPar > k)
    return false;
  int covered = 0;
  bool seen[K] = {0};
  long cost = 0;
  for (int j = 0; j < tree->numPar; ++j) {
    const int *part = tree->partialstars + j*(k+2);
    const int center = part[0], size = part[1];
    if (center < 0 || center >= n || size < 1 || size > k ||
        !add_path(tree->root, center, n)) return false;
    cost += distance_table[tree->root*n+center];
    for (int t = 0; t < size; ++t) {
      int g = part[t+2];
      if (g < 0 || g >= k || seen[g]) return false;
      int v = nearest[center*k+g];
      if (v < 0 || v >= n || !add_path(center, v, n)) return false;
      cost += distance_table[center*n+v];
      seen[g] = true;
      ++covered;
    }
  }
  return covered == k && cost == tree->cost;
}

int main(int argc, char **argv) {
  if (argc != 3 || fesetenv(FE_DFL_ENV) != 0) return 2;
  FILE *in = fopen(argv[1], "r");
  int n, k;
  if (!in || !read_problem(in, &n, &k) || fclose(in) || !closure(n)) return 3;
  for (int i = 0; i < n; ++i)
    oneStarCost(n, n+1, i, k, costs+i*k, nearest+i*k, groups, distance_table+i*n, 0);
  struct Solution best = {0};
  struct TwoStar tree = {0};
  twostarwrapper(n, k, n, n, 1, 0, distance_table, costs, &best, &tree);
  bool valid = tree.root == best.root && tree.cost == best.cost && expand(&tree, n, k);
  free(tree.partialstars);
  if (!valid) return 4;

  int connected[N] = {0}, original[N], parent[N];
  int size = getConnectedVert(paths, connected, n);
  if (size < 2 || size > n) return 5;
  int pos = 0;
  for (int i = 0; i < n; ++i)
    if (connected[i]) original[pos++] = i;
  if (pos != size) return 5;
  removeUnconnected2(induced, graph, connected, n, size);
  primMST(induced, size, parent);
  FILE *out = fopen(argv[2], "w");
  if (!out) return 6;
  fprintf(out, "%s %d %d %ld %d\n", GM_VLSI_PIN, best.root, tree.numPar, best.cost, size);
  for (int i = 1; i < size; ++i) {
    int p = parent[i];
    if (p < 0 || p >= size || p == i || induced[i*size+p] == INF) return 7;
    fprintf(out, "%d %d %d\n", original[p], original[i], induced[i*size+p]);
  }
  return ferror(out) || fclose(out) ? 8 : 0;
}
