"""Generated runnable problems and documentation topics; do not edit."""

SOURCE_SHA256 = "6950c511c0c11ecdb3997d586ef6585f68d6b9e977bad48db230df3bc4a01e75"
FAMILIES = [{'id': 'records',
  'title': 'Look up records',
  'description': 'Which stored records or connections match my request? Look up, filter and summarize stored '
                 'vertex and edge records, including bounded connection queries and extraction by record '
                 'selectors. Path queries overlap with paths, and graph extraction overlaps with '
                 'preparation; choose this family when the goal is retrieving records satisfying a request.',
  'deciding_question': 'Which stored records or connections match my request?',
  'problems': ['node-lookup',
               'neighbors',
               'common-neighbors',
               'edge-filter',
               'graph-aggregate',
               'query-paths',
               'query-subgraph']},
 {'id': 'paths',
  'title': 'Paths & reachability',
  'description': 'How do I get from A to B, what can reach what, or in what order? Search, optimize or '
                 'enumerate routes, compute reachability, or order dependencies. Bounded path queries also '
                 'exist in records; choose this family when the goal is route analysis or dependency order.',
  'deciding_question': 'How do I get from A to B, what can reach what, or in what order?',
  'problems': ['breadth-first-search',
               'single-source-shortest-paths',
               'many-source-shortest-paths',
               'widest-paths',
               'temporal-paths',
               'top-k-critical-paths',
               'bounded-paths-cycles',
               'transitive-closure',
               'topological-sort',
               'causal-dag-queries',
               'dag-layering',
               'dominator-tree',
               'eulerian-path',
               'hamiltonian-path',
               'lowest-common-ancestor',
               'negative-cycles-min-mean-cycle',
               'transitive-reduction-condensation',
               'traveling-salesperson',
               'tree-broadcast',
               'effective-diameter',
               'distance-oracle']},
 {'id': 'connectivity',
  'title': 'Connectivity, cuts & trees',
  'description': 'Is it connected, where does it break, or what is the cheapest way to connect it? Find '
                 'components and biconnected blocks, identify capacity bottlenecks with flow and cuts, or '
                 'connect vertices and required groups with trees.',
  'deciding_question': 'Is it connected, where does it break, or what is the cheapest way to connect it?',
  'problems': ['connected-components',
               'biconnected-components',
               'max-flow-min-cut',
               'spanning-tree-forest',
               'group-steiner-tree',
               'disjoint-paths',
               'global-min-cut',
               'gomory-hu-tree',
               'k-edge-vertex-connected-components',
               'edge-augmentation',
               'graph-spanners',
               'min-spanning-arborescence',
               'spanning-tree-count',
               'min-cost-flow',
               'low-diameter-decomposition',
               'dynamic-graph-updates']},
 {'id': 'dense',
  'title': 'Cliques & dense subgraphs',
  'description': 'Which tightly connected groups exist? Clique: every pair connected. Biclique: every cross '
                 'pair connected. k-core: at least k neighbours each. k-truss: each edge in at least k−2 '
                 'triangles. A nucleus groups r-cliques that maintain support from s-cliques. Densest: most '
                 'edges per vertex, or the declared weighted or higher-order clique density. Quasi-clique: a '
                 'minimum internal-degree fraction. These problems select subgraphs satisfying a structural '
                 'definition; they do not require a partition of all vertices.',
  'deciding_question': 'Which tightly connected groups exist?',
  'problems': ['maximal-cliques',
               'maximum-clique',
               'k-cliques',
               'maximal-bicliques',
               'maximal-biclique-counting',
               'quasi-cliques',
               'densest-subgraph',
               'densest-k-subgraph',
               'k-core',
               'k-truss',
               'k-plex',
               'degeneracy-ordering',
               'nucleus-decomposition']},
 {'id': 'communities',
  'title': 'Communities & partitions',
  'description': 'How should vertices be grouped or partitioned? Find communities, balanced partitions or '
                 'signed-network group structure. Graph HAC returns a binary hierarchy of groups. Full '
                 'partitions assign vertices to groups; local and overlapping communities may cover only '
                 'part of the graph. Unlike dense, the organizing question is group membership or partition '
                 'structure, rather than selecting a subgraph by a clique, core, truss or density '
                 'definition.',
  'deciding_question': 'How should vertices be grouped or partitioned?',
  'problems': ['community-detection',
               'seeded-local-community',
               'overlapping-communities',
               'balanced-partitioning',
               'hypergraph-partitioning',
               'signed-balance',
               'community-quality-metrics',
               'graph-voronoi-cells',
               'maximum-cut',
               'structural-clustering-scan',
               'graph-hac']},
 {'id': 'importance',
  'title': 'Importance & influence',
  'description': 'Which vertices matter most, or which seeds spread furthest? Measure vertex centrality, '
                 'rank vertices globally or relative to chosen seeds, or select seeds for an explicitly '
                 'defined spreading process.',
  'deciding_question': 'Which vertices matter most, or which seeds spread furthest?',
  'problems': ['degree-centrality',
               'betweenness-centrality',
               'pagerank',
               'personalized-pagerank',
               'influence-maximization',
               'eigenvector-centrality',
               'katz-centrality',
               'hits',
               'closeness-centrality',
               'harmonic-centrality',
               'edge-betweenness-centrality',
               'current-flow-centrality',
               'structural-holes',
               'subgraph-centrality',
               'group-centrality',
               'other-centralities',
               'citation-disruption-index',
               'salsa']},
 {'id': 'similarity',
  'title': 'Similarity & comparison',
  'description': 'How alike are two vertices or two graphs, or which link is missing? Compare network '
                 'neighborhoods, score possible missing links, or compare and align graphs through edit '
                 'distance, common subgraphs or vertex correspondences.',
  'deciding_question': 'How alike are two vertices or two graphs, or which link is missing?',
  'problems': ['simrank',
               'link-prediction',
               'graph-edit-distance',
               'maximum-common-subgraph',
               'network-alignment',
               'graph-isomorphism-canonical-labeling',
               'graph-kernels']},
 {'id': 'motifs',
  'title': 'Counting motifs',
  'description': 'How many small shapes (triangles, butterflies, graphlets, motifs, timed motifs) are there? '
                 'Count or list the supported shapes, including updates to triangle counts and ordered '
                 'temporal events. Bipartite and temporal input requirements determine eligibility, not '
                 'separate families.',
  'deciding_question': 'How many small shapes (triangles, butterflies, graphlets, motifs, timed motifs) are '
                       'there?',
  'problems': ['triangle-counting',
               'dynamic-triangle-counting',
               'butterfly-counting',
               'graphlet-counting',
               'motif-counting',
               'temporal-motifs']},
 {'id': 'patterns',
  'title': 'Pattern matching & mining',
  'description': 'Where does a given pattern occur, or which patterns are frequent? Match a supplied pattern '
                 "or mine frequent subgraphs in one graph or a graph collection, using the problem's "
                 'declared matching and support semantics.',
  'deciding_question': 'Where does a given pattern occur, or which patterns are frequent?',
  'problems': ['subgraph-isomorphism', 'frequent-subgraphs', 'single-graph-frequent-subgraphs']},
 {'id': 'selection',
  'title': 'Assignment & selection',
  'description': 'Pick non-conflicting pairs or items, cover every edge, or colour without conflicts. Match '
                 'pairs or assign workers to tasks, select independent vertices, cover connections with '
                 'vertices, cover elements with sets, or assign colours under the declared conflict rules.',
  'deciding_question': 'Pick non-conflicting pairs or items, cover every edge, or colour without conflicts.',
  'problems': ['bipartite-matching',
               'weighted-matching',
               'maximal-independent-set',
               'maximum-independent-set',
               'minimum-vertex-cover',
               'vertex-coloring',
               'maximal-matching',
               'minimum-dominating-set',
               'minimum-edge-cover',
               'set-cover']},
 {'id': 'preparation',
  'title': 'Prepare, sample & draw',
  'description': 'Build, clean, shrink, sample, extract or draw a graph before analysis. Resolve entities, '
                 'construct or reduce graphs, sample neighborhoods or walks, and compute layouts. Graph '
                 'extraction overlaps with records; choose this family when the goal is preparing a graph '
                 'for subsequent analysis.',
  'deciding_question': 'Build, clean, shrink, sample, extract or draw a graph before analysis.',
  'problems': ['entity-resolution',
               'graph-coarsening',
               'induced-subgraph',
               'knn-graph',
               'spectral-sparsification',
               'neighborhood-sampling',
               'random-walks',
               'force-directed-layout',
               'negative-edge-sampling',
               'graph-generators',
               'line-graph-projection',
               'graph-summarization',
               'graph-reordering']},
 {'id': 'spectral',
  'title': 'Spectral & topology',
  'description': 'Eigenvectors, smoothing signals over the graph, or shape across thresholds. Compute '
                 'Laplacian eigenpairs, denoise graph signals, or track topological features through a '
                 'filtration.',
  'deciding_question': 'Eigenvectors, smoothing signals over the graph, or shape across thresholds.',
  'problems': ['laplacian-eigenpairs',
               'graph-signal-denoising',
               'persistent-homology',
               'resistance-distance',
               'spectral-embedding',
               'graph-wavelets']},
 {'id': 'statistics',
  'title': 'Statistics & anomalies',
  'description': 'Is this unusual compared with a baseline or a random graph? Detect graph anomalies under '
                 'an explicit baseline or assess significance against a declared null-model ensemble.',
  'deciding_question': 'Is this unusual compared with a baseline or a random graph?',
  'problems': ['graph-anomalies', 'null-model-significance']},
 {'id': 'learning',
  'title': 'Learning & embeddings',
  'description': 'Learn from features and labels, or learn vectors for vertices or triples. Train vertex, '
                 'link, graph or hypergraph predictors, condense training data, infer locations under a '
                 'declared model, or learn node and knowledge-graph embeddings. Hypergraph inputs are an '
                 'eligibility requirement, not a separate family.',
  'deciding_question': 'Learn from features and labels, or learn vectors for vertices or triples.',
  'problems': ['node-learning',
               'graph-learning',
               'hypergraph-node-learning',
               'graph-condensation',
               'graph-geolocation',
               'node-embedding',
               'knowledge-graph-embedding',
               'gnn-link-prediction']},
 {'id': 'structure',
  'title': 'Structural properties',
  'description': 'What structural class or property does this graph have? Test structural properties and '
                 'produce certificates such as embeddings, decompositions or cycle bases.',
  'deciding_question': 'What structural class or property does this graph have?',
  'problems': ['planarity',
               'treewidth-tree-decomposition',
               'cycle-basis-girth',
               'degree-sequence-realizability',
               'graph-class-recognition',
               'graph-polynomials']},
 {'id': 'measures',
  'title': 'Whole-graph measures',
  'description': 'What does this graph look like overall? Summarize connectivity, distances, mixing, '
                 'clustering and degree patterns with explicit normalization and disconnected-graph '
                 'conventions.',
  'deciding_question': 'What does this graph look like overall?',
  'problems': ['eccentricity-diameter-radius',
               'local-clustering-coefficient',
               'average-path-length-efficiency',
               'degree-assortativity-distribution',
               'reciprocity',
               'rich-club-coefficient',
               'small-world-coefficients',
               'bipartite-measures']}]

PROBLEM_FAMILY = {p: f["id"] for f in FAMILIES for p in f["problems"]}

PROBLEMS = {'records': {'node-lookup': {'title': 'Look up entity records',
                             'description': 'Native deterministic selection of original vertex records by '
                                            'typed IDs and AND field predicates. Explicit empty vertex lists '
                                            'select nothing. Missing fields match only exists=false; unknown '
                                            'field paths fail. Counts remain complete when row collections '
                                            'are capped.',
                             'topic': 'graph_record_queries'},
             'neighbors': {'title': 'Find nearby entities over selected relationships',
                           'description': 'Native filtered hop reachability with exact distances. Directed '
                                          'out/in/both traversal; undirected edges traverse both ways. '
                                          'Parallel records do not duplicate vertices; include_seed controls '
                                          'the root. Original input vertex ordering and explicit collection '
                                          'completeness.',
                           'topic': 'graph_record_queries'},
             'common-neighbors': {'title': 'Find the direct neighbors two entities share',
                                  'description': 'Native intersection of direct filtered neighbor sets, '
                                                 'preserving the declared direction and self-loop adjacency '
                                                 'meaning. Typed entity IDs; stable original vertex order. '
                                                 'Complete count with explicitly capped collections.',
                                  'topic': 'graph_record_queries'},
             'edge-filter': {'title': 'Filter relationship records and join endpoint attributes',
                             'description': 'Native deterministic original-edge selection without collapsing '
                                            'loops or parallel events. Edge and source/target predicates use '
                                            'stored endpoints even for undirected input. Typed IDs, exact '
                                            'decimal scalar comparisons and explicit incomplete capped '
                                            'ports.',
                             'topic': 'graph_record_queries'},
             'graph-aggregate': {'title': 'Summarize recorded numeric values',
                                 'description': 'Native count, sum, average, minimum or maximum of an '
                                                'explicit field, grouped by a scalar field or vertex. Exact '
                                                'decimal rational arithmetic is authoritative; display '
                                                'values disclose rounding. Per-vertex edge groups include '
                                                'isolates and count loops once. Missing numeric/group fields '
                                                'fail. Stable exact-value sorting and completeness-aware '
                                                'result limits.',
                                 'topic': 'graph_record_queries'},
             'query-paths': {'title': 'Find bounded connections between two entities',
                             'description': 'Native iterative enumeration of all hop-shortest or all '
                                            'vertex-simple paths within max_hops. Filtered directed '
                                            'out/in/both traversal with parallel edge identities preserved. '
                                            'Source equal to target has one zero-edge path. Counts are '
                                            'exhaustive; capped path and membership ports are incomplete.',
                             'topic': 'graph_record_queries'},
             'query-subgraph': {'title': 'Extract selected records as a graph',
                                'description': 'Native vertex-induced, edge-induced or filtered-neighborhood '
                                               'extraction. Preserve typed IDs, original attributes, '
                                               'direction, weights, loop and parallel records. Edge mode '
                                               'retains endpoints; vertex mode retains selected isolates. '
                                               'Derived graph identity carries source content lineage.',
                                'topic': 'graph_record_queries'}},
 'paths': {'breadth-first-search': {'title': 'Connections within a number of steps',
                                    'description': 'Minimum hop distances with explicit independent or '
                                                   'nearest-source searches. Preserve direction; discard '
                                                   'loops and collapse duplicate arcs; weights are ignored. '
                                                   'IDs are signed int64 or strings.',
                                    'topic': 'breadth_first_search'},
           'single-source-shortest-paths': {'title': 'Shortest weighted paths from one vertex',
                                            'description': 'Nonnegative lengths by default; explicit '
                                                           'weight_policy=allow_negative enables '
                                                           'Bellman-Ford and rejects source-reachable '
                                                           'negative cycles. Preserve direction, drop loops '
                                                           'and keep minimum parallel length. CPU returns '
                                                           'exact rational costs over admitted binary64 '
                                                           'weights; GPU returns float64 costs. Cutoff is '
                                                           'inclusive and filters final distances after '
                                                           'solving.',
                                            'topic': 'single_source_shortest_paths'},
           'many-source-shortest-paths': {'title': 'Shortest paths between selected vertex sets',
                                          'description': 'Selected origins and destinations, or all vertices '
                                                         'for null. Nonnegative lengths, minimum parallel '
                                                         'length and preserved direction; CPU exact costs '
                                                         'and GPU float64 costs.',
                                          'topic': 'many_source_shortest_paths'},
           'widest-paths': {'title': 'Find the greatest bottleneck capacity from a source',
                            'description': 'Exact max-min capacities with a predecessor witness, preserving '
                                           'direction. Every edge needs nonnegative capacity; loops '
                                           'discarded and largest parallel capacity wins. Zero is reachable. '
                                           'Source infinity and unreachable nulls have distinct flags.',
                            'topic': 'widest_paths'},
           'temporal-paths': {'title': 'Find earliest arrivals or fastest journeys through timed events',
                              'description': 'Exact rational time-expanded shortest paths. Directed event '
                                             'input; every edge needs a timestamp and nonnegative duration '
                                             'attribute. Waiting is allowed. Fastest duration excludes '
                                             'waiting before initial departure. Inclusive ready time and '
                                             'deadline preserve distinct parallel events.',
                              'topic': 'temporal_fastest_paths'},
           'top-k-critical-paths': {'title': 'Find the highest-cost paths through a DAG',
                                    'description': 'Exact rational k-best DAG paths, retaining parallel edge '
                                                   'identities and negative weights. Omitted sources and '
                                                   'sinks select zero-in/out-degree vertices. A zero-edge '
                                                   'path is included when a source is also a sink. Finishing '
                                                   'top-k does not imply the path collection is exhaustive.',
                                    'topic': 'top_k_critical_paths_dag'},
           'bounded-paths-cycles': {'title': 'Enumerate bounded simple paths or cycles',
                                    'description': 'Exact directed simple edge paths and cycles up to '
                                                   'max_hops. Drop loops; collapse to first parallel edge or '
                                                   'retain identities. Optional strict chronological order '
                                                   'applies after canonical cycle rotation. A result cap '
                                                   'retains the shortest sequences while the total count '
                                                   'remains exhaustive.',
                                    'topic': 'hop_constrained_cycle_path_enumeration'},
           'transitive-closure': {'title': 'Find which places can reach each other',
                                  'description': 'Exact reflexive reachability: every vertex reaches itself '
                                                 'by a zero-length path. Preserve graph direction, ignore '
                                                 'weights, loops and duplicates. Count-only closure has a '
                                                 'complete scalar and incomplete pair-list port.',
                                  'topic': 'transitive_closure_reachability'},
           'topological-sort': {'title': 'Order a directed acyclic graph',
                                'description': 'Return a deterministic topological order. Reject directed '
                                               'cycles, including self-loops. Duplicate arcs collapse; '
                                               'weights are ignored.',
                                'topic': 'topological_sort'},
           'causal-dag-queries': {'title': 'Causal DAG queries',
                                  'description': 'Exact d-separation, unshielded collider (v-structure) '
                                                 'enumeration, or moral graph on a directed acyclic graph. '
                                                 'Drop loops, collapse parallel arcs and ignore weights. '
                                                 'D-separation uses disjoint x/y/conditioned vertex sets. '
                                                 'Return typed original IDs; no causal-effect estimation is '
                                                 'implied.',
                                  'topic': 'causal_dag_queries'},
           'dag-layering': {'title': 'DAG generations and antichains',
                            'description': 'Exact topological generations or all antichains of a directed '
                                           'acyclic graph. Drop loops, collapse parallel arcs and ignore '
                                           'weights. Generations partition vertices by earliest admissible '
                                           'layer; antichains include the empty set and can be exponentially '
                                           'numerous. Restore typed IDs.',
                            'topic': 'dag_layering'},
           'dominator-tree': {'title': 'Dominator tree',
                              'description': 'Exact immediate dominators from the NetworkX '
                                             'Cooper-Harvey-Kennedy algorithm on directed unweighted '
                                             'topology. Drop loops and collapse parallel arcs. The start '
                                             'dominates itself; unreachable vertices have null immediate '
                                             'dominators. Restore every typed vertex ID.',
                              'topic': 'dominator_tree'},
           'eulerian-path': {'title': 'Eulerian path and eulerization',
                             'description': 'Exact Hierholzer Eulerian path/circuit or undirected unweighted '
                                            'eulerization. Drop loops, collapse parallel input edges and '
                                            'ignore weights. Path/circuit requires the upstream Eulerian '
                                            'connectivity and degree conditions. Eulerization duplicates '
                                            'existing edges using minimum-cardinality augmentation, '
                                            'returning a multigraph with typed IDs.',
                             'topic': 'eulerian_path'},
           'hamiltonian-path': {'title': 'Tournament Hamiltonian path',
                                'description': 'Exact Hamiltonian path in a directed tournament, where '
                                               'exactly one arc joins every unordered pair. Drop loops and '
                                               'collapse parallel arcs; ignore weights. Reject general '
                                               'graphs rather than claiming a general Hamiltonian solver. '
                                               'Return each original typed vertex exactly once.',
                                'topic': 'hamiltonian_path'},
           'lowest-common-ancestor': {'title': 'Lowest common ancestors',
                                      'description': 'Exact pairwise lowest common ancestor on a directed '
                                                     'acyclic graph, or Tarjan all-pairs queries on a rooted '
                                                     'directed tree. Drop loops, collapse parallel arcs and '
                                                     'ignore weights. DAGs can have several valid lowest '
                                                     'ancestors; return one representative or null when none '
                                                     'exists. Restore typed IDs.',
                                      'topic': 'lowest_common_ancestor'},
           'negative-cycles-min-mean-cycle': {'title': 'Negative-cycle detection and minimum-mean cycles',
                                              'description': 'Exact negative-cycle detection in a weighted '
                                                             'graph. Drop loops, retain minimum parallel '
                                                             'weights and treat undirected edges as opposite '
                                                             'arcs. Detection profiles may support a '
                                                             'source-reachable negative witness. Explicit '
                                                             'LEMON Karp and Howard profiles instead '
                                                             'optimize the global cycle mean. They return a '
                                                             'closed minimizing cycle even for a nonnegative '
                                                             'mean, or a null minimum_mean on acyclic input. '
                                                             'The detected flag always reports whether a '
                                                             'negative cycle exists.',
                                              'topic': 'negative_cycles_min_mean_cycle'},
           'transitive-reduction-condensation': {'title': 'Transitive reduction and condensation',
                                                 'description': 'Exact transitive reduction of a DAG, or '
                                                                'strongly connected component condensation '
                                                                'of a directed graph. Drop loops, collapse '
                                                                'parallel arcs and ignore weights. Reduction '
                                                                'restores original typed IDs. Condensation '
                                                                'creates component:<index> IDs and returns a '
                                                                'complete original-vertex mapping to them.',
                                                 'topic': 'transitive_reduction_condensation'},
           'traveling-salesperson': {'title': 'Approximate traveling salesperson',
                                     'description': 'Approximate tours on connected undirected nonnegative '
                                                    'weighted topology. NetworkX supports Christofides, '
                                                    'greedy, simulated annealing and threshold accepting. '
                                                    'OR-Tools supports Christofides, 2-opt and guided local '
                                                    'search. Drop loops and retain minimum parallel length. '
                                                    'Solve the complete shortest-path metric closure and '
                                                    'expand its tour to original edges, so repeated original '
                                                    'vertices are allowed. No global-optimum claim.',
                                     'topic': 'traveling_salesperson'},
           'tree-broadcast': {'title': 'Tree broadcast time and center',
                              'description': 'Exact telephone-model broadcast time and centers on a nonempty '
                                             'simple undirected tree. Drop loops, collapse parallel edges '
                                             'and ignore weights. Each informed vertex informs one neighbor '
                                             "per time unit. Optional source gives that vertex's time; "
                                             'otherwise report the minimum time and all centers with typed '
                                             'IDs.',
                              'topic': 'tree_broadcast'},
           'effective-diameter': {'title': 'Estimate an effective hop radius',
                                  'description': 'Estimate the mean per-vertex hop radius that reaches a '
                                                 'requested fraction of vertices on a connected undirected '
                                                 'graph. NetworKit uses stochastic ANF sketches without an '
                                                 'accuracy certificate. Drop loops, collapse parallel edges '
                                                 'and ignore weights.',
                                  'topic': 'effective_diameter'},
           'distance-oracle': {'title': 'Indexed shortest-path distance queries',
                               'description': 'Build an original static distance index and answer an ordered '
                                              'batch of unweighted shortest-path queries on undirected '
                                              'topology. Drop loops, collapse parallel edges and ignore '
                                              'weights. Preserve typed source and target IDs; unreachable '
                                              'distance is null and diagonal distance is zero. The index is '
                                              'shared within one request and is not exported. Backend size '
                                              'bounds are explicit.',
                               'topic': 'distance_oracle'}},
 'connectivity': {'connected-components': {'title': 'Connected vertex groups',
                                           'description': 'Weak or strong connectivity. Weak mode uses an '
                                                          'undirected projection; strong mode preserves '
                                                          'direction. Loops, duplicate edges and weights do '
                                                          'not affect membership.',
                                           'topic': 'connected_components'},
                  'biconnected-components': {'title': 'Find fragile connections and cut vertices',
                                             'description': 'Exact vertex-biconnected edge blocks, bridges '
                                                            'and articulation vertices. Undirected input; '
                                                            'loops discarded and parallel edges collapsed. '
                                                            'Every normalized edge keeps its first original '
                                                            'ID and all source edge IDs.',
                                             'topic': 'biconnected_components'},
                  'max-flow-min-cut': {'title': 'Find capacity and bottlenecks between two places',
                                       'description': 'Exact rational flow and cut certificate. Sum parallel '
                                                      'capacities, discard loops and treat undirected edges '
                                                      'as two directed arcs. Optional vertex capacities use '
                                                      'typed {vertex,capacity} records and include '
                                                      'explicitly limited terminals. Mixed cuts return '
                                                      'original edge IDs plus cut vertices.',
                                       'topic': 'max_flow_min_cut'},
                  'spanning-tree-forest': {'title': 'Minimum or maximum spanning forest',
                                           'description': 'Undirected weighted forests with isolates '
                                                          'retained. Negative lengths are allowed. Keep '
                                                          'minimum or maximum parallel weights according to '
                                                          'the objective; discard loops.',
                                           'topic': 'spanning_tree_forest'},
                  'group-steiner-tree': {'title': 'Connect representatives of every required group',
                                         'description': 'Exact bounded vertex-subset optimization with a '
                                                        'minimum spanning tree for each feasible induced '
                                                        'subgraph. Covers every group and required vertex, '
                                                        'allowing overlapping representatives. Undirected '
                                                        'nonnegative weighted input, loops removed, cheapest '
                                                        'original parallel edge retained. Reports exact '
                                                        'rational cost or certified infeasibility.',
                                         'topic': 'group_steiner_tree'},
                  'disjoint-paths': {'title': 'Disjoint paths',
                                     'description': 'Exact maximum collection of internally vertex-disjoint '
                                                    'or edge-disjoint source-to-target paths in simple '
                                                    'unweighted directed or undirected topology. Drop loops, '
                                                    'collapse parallel edges, preserve path order and typed '
                                                    'IDs. Distinct existing endpoints are required.',
                                     'topic': 'disjoint_paths'},
                  'global-min-cut': {'title': 'Global minimum cuts',
                                     'description': 'Exact Stoer-Wagner global minimum weighted edge cut, or '
                                                    'all minimum-cardinality vertex cuts. Requires connected '
                                                    'simple undirected input with at least two vertices. '
                                                    'Drop loops; sum nonnegative parallel capacities for '
                                                    'edge cuts. Vertex cuts ignore weights; complete graphs '
                                                    'have connectivity n-1 and no separating sets. Return '
                                                    'typed vertex groups; these are distinct explicit '
                                                    'objectives.',
                                     'topic': 'global_min_cut'},
                  'gomory-hu-tree': {'title': 'Gomory-Hu cut tree',
                                     'description': 'Exact Gomory-Hu tree encoding pairwise minimum cuts in '
                                                    'an undirected nonnegative-capacity graph. Drop loops '
                                                    'and sum parallel edge weights, using unit capacity when '
                                                    'absent. Preserve all typed IDs; empty input is '
                                                    'unsupported. Tree edge weights are pairwise cut values.',
                                     'topic': 'gomory_hu_tree'},
                  'k-edge-vertex-connected-components': {'title': 'Higher-order connected components',
                                                         'description': 'Exact k-edge components or a '
                                                                        'Moody-White hierarchy of k-vertex '
                                                                        'components on simple undirected '
                                                                        'unweighted topology. Drop loops and '
                                                                        'collapse parallel edges. Vertex '
                                                                        'groups can overlap. The hierarchy '
                                                                        'returns all levels. Explicit '
                                                                        'local_kl mode returns the maximum '
                                                                        'spanning subgraph in which every '
                                                                        'edge has two edge-disjoint endpoint '
                                                                        'paths of length at most k. This '
                                                                        'mode checks all retained edges and '
                                                                        'rejects unverified cutoffs.',
                                                         'topic': 'k_edge_vertex_connected_components'},
                  'edge-augmentation': {'title': 'Edge-connectivity augmentation',
                                        'description': 'Find an unweighted augmentation to reach k-edge '
                                                       'connectivity on simple undirected topology. Drop '
                                                       'loops and collapse parallel edges. NetworkX is '
                                                       'optimal for k=1 or k=2 and approximate for larger k; '
                                                       'returned added pairs use existing typed IDs and are '
                                                       'independently checked for k-edge connectivity.',
                                        'topic': 'edge_augmentation'},
                  'graph-spanners': {'title': 'Graph spanner',
                                     'description': 'Return a spanner on the original vertices of an '
                                                    'undirected graph. Drop loops and collapse parallel '
                                                    'edges. NetworkX uses seeded Baswana-Sen with minimum '
                                                    'nonnegative parallel lengths. Explicit GBBS MPXV15 uses '
                                                    'unit lengths and checks each edge against the requested '
                                                    'stretch. Neither minimizes the number of edges.',
                                     'topic': 'graph_spanners'},
                  'min-spanning-arborescence': {'title': 'Minimum spanning arborescence',
                                                'description': 'Exact Edmonds minimum or maximum spanning '
                                                               'arborescence of a directed weighted graph. '
                                                               'Drop loops, keep minimum or maximum parallel '
                                                               'edge weight for the selected objective, and '
                                                               'allow negative weights. The root is selected '
                                                               'by the solver; no fixed-root claim. Reject '
                                                               'infeasible inputs; preserve typed IDs.',
                                                'topic': 'min_spanning_arborescence'},
                  'spanning-tree-count': {'title': 'Spanning tree count',
                                          'description': 'Matrix-tree theorem count on simple unweighted '
                                                         'undirected topology, or rooted out-arborescences '
                                                         'of directed topology. Drop loops and collapse '
                                                         'parallel edges; directed input requires a root. '
                                                         'The determinant is numerical, returned as a finite '
                                                         'float without rounding or an arbitrary-precision '
                                                         'count claim.',
                                          'topic': 'spanning_tree_count'},
                  'min-cost-flow': {'title': 'Minimum-cost flow',
                                    'description': 'Exact integer minimum-cost flow by network simplex or '
                                                   'cost scaling on directed simple topology. Canonical edge '
                                                   'weight is integral cost; attributes.capacity is a '
                                                   'nonnegative integer (default one). Vertex demand rows '
                                                   'cover all vertices and sum to zero. Drop loops, reject '
                                                   'parallel arcs, preserve typed IDs, and report '
                                                   'infeasibility explicitly.',
                                    'topic': 'min_cost_flow'},
                  'low-diameter-decomposition': {'title': 'Low-diameter decomposition',
                                                 'description': 'Random-shift MPX low-diameter decomposition '
                                                                'on simple undirected unweighted topology. '
                                                                'Drop loops and collapse parallel edges. '
                                                                'Return a complete vertex partition and '
                                                                'upstream cluster roots with typed IDs. beta '
                                                                'trades cluster diameter against boundary '
                                                                'edges; asymptotic randomized bounds are not '
                                                                'a certified per-instance diameter or cut '
                                                                'guarantee. Upstream fixed default random '
                                                                'stream has no public seed control.',
                                                 'topic': 'low_diameter_decomposition'},
                  'dynamic-graph-updates': {'title': 'Incrementally update connectivity or centrality',
                                            'description': 'Apply an ordered batch of edge '
                                                           'insertions/deletions to a simple graph and '
                                                           'return the initial state plus every incremental '
                                                           'state. Preserve all typed IDs. Connectivity uses '
                                                           'original dynamic weak/undirected components; '
                                                           'undirected unweighted betweenness supports '
                                                           'insertions only and returns unnormalized '
                                                           'unordered-pair scores. Drop initial loops and '
                                                           'collapse parallel edges; reject ineffective '
                                                           'updates and update loops. No dynamic PageRank '
                                                           'implementation is claimed.',
                                            'topic': 'dynamic_graph_updates'}},
 'dense': {'maximal-cliques': {'title': 'Find complete groups that cannot be extended',
                               'description': 'Exact maximal cliques in an undirected simple projection. '
                                              'Drop loops and duplicate edges and ignore weights. The '
                                              'optional hybrid G-ThinkerCG backend returns checked '
                                              'memberships. Count-based GPU backends use bounded native '
                                              'materialization. Capped collections indicate completeness.',
                               'topic': 'maximal_clique_enumeration'},
           'maximum-clique': {'title': 'Find the largest fully connected group',
                              'description': 'Exact maximum clique, optionally all tied optima. Undirected '
                                             'simple projection; loops, duplicate edges and weights ignored. '
                                             'Original GPU witnesses are checked by native coloring or exact '
                                             'search; ties use native materialization.',
                              'topic': 'maximum_clique'},
           'k-cliques': {'title': 'Count or list complete groups of a chosen size',
                         'description': 'Exact count for k>=2 with no upper k bound on CPU. Undirected '
                                        'simple projection; loops, duplicate edges and weights ignored. GPU '
                                        'counts require supported k and a uint64 count bound. Counts remain '
                                        'complete when memberships are capped.',
                         'topic': 'k_clique_counting_enumeration'},
           'maximal-bicliques': {'title': 'Find completely connected groups across two sides',
                                 'description': 'Exact inclusion-maximal bicliques with nonempty sides. '
                                                'Supply both disjoint partitions covering every vertex, or '
                                                "omit both to use every vertex's attributes.side=left|right. "
                                                'Undirected input; loops discarded and duplicate edges '
                                                'collapsed. Capped memberships are marked incomplete.',
                                 'topic': 'maximal_biclique_enumeration'},
           'maximal-biclique-counting': {'title': 'Count all maximal bicliques',
                                         'description': 'Count nonempty maximal bicliques with '
                                                        'attributes.side=left|right on every vertex. '
                                                        'Undirected simple projection. MBE-GPU count is '
                                                        'checked against bounded native enumeration; no size '
                                                        'filtering.',
                                         'topic': 'maximal_biclique_enumeration'},
           'quasi-cliques': {'title': 'Find groups meeting a minimum internal-degree fraction',
                             'description': 'Exact gamma quasi-cliques on an undirected simple projection. '
                                            'Thresholds use decimal-rational gamma; maximality is relative '
                                            'to all qualifying sets within the size bounds. Search is '
                                            'bounded by work and output budgets.',
                             'topic': 'quasi_clique_mining'},
           'densest-subgraph': {'title': 'Find the region with the most edges or cliques per vertex',
                                'description': 'Exact induced k-clique count divided by vertex count. '
                                               'Weighted density is defined for clique_order=2, summing '
                                               'parallel weights. Undirected input; loops discarded. Native '
                                               'rational maximum-weight closure for minimum_vertices=1; '
                                               'bounded exhaustive cardinality search otherwise.',
                                'topic': 'densest_subgraph'},
           'densest-k-subgraph': {'title': 'Find exactly k vertices with the greatest internal edge value',
                                  'description': 'Exact bounded cardinality search. Sum parallel nonnegative '
                                                 'weights, discard loops, require undirected input. An '
                                                 'approximate request receives the stronger exact result '
                                                 'when search completes.',
                                  'topic': 'densest_k_subgraph'},
           'k-core': {'title': 'Find the well-connected core',
                      'description': 'Exact core numbers and optional selected vertices. Undirected simple '
                                     'projection; loops, duplicate edges and weights ignored. Isolates have '
                                     'core number zero.',
                      'topic': 'k_core_decomposition'},
           'k-truss': {'title': 'Find connections supported by triangles',
                       'description': 'Complete edge truss numbers using the k-2 support convention, plus '
                                      'optional k-truss selection. Undirected simple projection, weights '
                                      'ignored. First original edge IDs represent collapsed edges; source '
                                      'IDs are retained.',
                       'topic': 'k_truss_decomposition'},
           'k-plex': {'title': 'Count maximal k-plex vertex sets',
                      'description': 'Count inclusion-maximal sets S with internal degree at least |S|-k at '
                                     'every vertex. Undirected simple projection, loops dropped, parallel '
                                     'edges collapsed and weights ignored. Count only; 2<=k<=8 and '
                                     'minimum_size>=2*k-1. Upstream GPU search includes exact CPU fallback. '
                                     'A maximal-set antichain bound must fit the upstream 64-bit counter.',
                      'topic': 'maximal_k_plex_counting'},
           'degeneracy-ordering': {'title': 'Degeneracy ordering',
                                   'description': 'Return a complete degeneracy-bounded peeling order and '
                                                  'its maximum number of later neighbors on a simple '
                                                  'undirected graph. Drop loops, collapse parallel edges, '
                                                  'ignore weights, and preserve isolated vertices and typed '
                                                  'IDs. GBBS uses original Julienne bucket peeling; it is '
                                                  'not the CSV-named sequential Matula-Beck implementation. '
                                                  'Tied vertices may be emitted in any valid order.',
                                   'topic': 'degeneracy_ordering'},
           'nucleus-decomposition': {'title': 'Find dense groups by peeling cliques',
                                     'description': 'Assign a nucleus number to every r-clique using support '
                                                    'from s-cliques, with 2 ≤ r < s ≤ 5. Use an undirected '
                                                    'graph, drop loops, collapse parallel edges and ignore '
                                                    'weights. Return initial supports, exact nucleus numbers '
                                                    'and connected nuclei at the requested positive '
                                                    'threshold or the highest positive level. Preserve typed '
                                                    'vertex IDs.',
                                     'topic': 'nucleus_decomposition'}},
 'communities': {'community-detection': {'title': 'Divide a network into communities',
                                         'description': 'Undirected modularity or constant Potts objective. '
                                                        'Exact mode enumerates partitions with rational '
                                                        'objectives; heuristic mode uses seeded '
                                                        'positive-gain vertex moves and makes no '
                                                        'global-optimum claim. Drop loops and collapse '
                                                        'unweighted or sum weighted parallel edges. CPM is '
                                                        'internal edge weight minus resolution times '
                                                        'within-part vertex pairs. Explicit '
                                                        'label_propagation instead calls an upstream '
                                                        'label-propagation method and reports modularity as '
                                                        'a diagnostic, without a modularity-optimization '
                                                        'claim. Explicit louvain and leiden use NetworKit or '
                                                        'cuGraph. Explicit ecg uses cuGraph in heuristic '
                                                        'modularity mode; explicit walktrap uses the pinned '
                                                        'igraph random-walk hierarchy. ECG reports '
                                                        'diagnostic modularity on original weights. Explicit '
                                                        'infomap uses the two-level map equation and returns '
                                                        'independently checked codelength_bits. Explicit '
                                                        'spectral uses a normalized-cut spectral relaxation '
                                                        'and kmeans; modularity is diagnostic only, with no '
                                                        'balance or global-optimum guarantee. Explicit '
                                                        'degree_corrected_sbm infers a degree-corrected '
                                                        'stochastic block model using graph-tool. It reports '
                                                        'the description length in nats and diagnostic '
                                                        'modularity.',
                                         'topic': 'community_detection'},
                 'seeded-local-community': {'title': 'Find a community around required seeds',
                                            'description': 'Heuristic personalized-PageRank '
                                                           'degree-normalized sweep with required seeds '
                                                           'first. Returns the lowest defined weighted '
                                                           'conductance among feasible prefixes. Exact '
                                                           'cut/volume recomputation, no global-optimum '
                                                           'claim. Undirected input; reject loops, sum '
                                                           'nonnegative parallel weights. If all conductance '
                                                           'denominators vanish, return the seeds. Explicit '
                                                           'method_parameters.method=networkit_pagerank_nibble '
                                                           'selects the unchanged upstream push/sweep with '
                                                           'alpha as restart probability and epsilon as '
                                                           'local residual threshold. It accepts only simple '
                                                           'unit-weight input without isolates and no '
                                                           'maximum_volume; results missing a required seed '
                                                           'are rejected rather than replaced. This explicit '
                                                           'mode does not promise the default seed-first '
                                                           'sweep order.',
                                            'topic': 'seeded_local_community_detection'},
                 'overlapping-communities': {'title': 'Find overlapping tightly connected groups',
                                             'description': 'Find overlapping groups by exact k-clique '
                                                            'percolation or explicit SNAP BigCLAM '
                                                            'affiliation learning. Use an undirected simple '
                                                            'projection, discarding loops, duplicates and '
                                                            'weights. Unassigned vertices are outside all '
                                                            'extracted groups before display filtering.',
                                             'topic': 'overlapping_community_detection'},
                 'balanced-partitioning': {'title': 'Split a graph into balanced groups with few crossing '
                                                    'edges',
                                           'description': 'Exact bounded partition search with nonempty '
                                                          'parts and both lower and upper balance limits. '
                                                          'Undirected input, nonnegative edge weights, loop '
                                                          'removal and duplicate collapse or weighted sum. '
                                                          'Normalized cut sums each part boundary divided by '
                                                          'its declared balance size. Decimal-rational '
                                                          'imbalance tolerance; exact objective and '
                                                          'infeasibility certificates.',
                                           'topic': 'balanced_graph_partitioning'},
                 'hypergraph-partitioning': {'title': 'Partition hyperedges directly with bounded vertex '
                                                      'weights',
                                             'description': 'Exact native enumeration of nonempty parts, '
                                                            'optimizing weighted cut-net or '
                                                            'connectivity-minus-one without graph '
                                                            'projection. Exact rational vertex and hyperedge '
                                                            'weights, decimal imbalance tolerance and upper '
                                                            'part-weight bound. Certified infeasibility when '
                                                            'no partition qualifies; exponential search '
                                                            'obeys work budgets. Explicit FastPartitioner '
                                                            'refines a round-robin partition with one GPU '
                                                            'cut-net pass on unit weights. Explicit gHyPart '
                                                            'runs UVM bipartitioning on even unit inputs '
                                                            'without isolates. Explicit AxonCUDA optimizes '
                                                            'connectivity minus one on larger unit inputs '
                                                            'using Mt-KaHyPar initialization and CUDA '
                                                            'refinement. All GPU methods require nonempty '
                                                            'parts satisfying the exact balance bound.',
                                             'topic': 'hypergraph_partitioning'},
                 'signed-balance': {'title': 'Check balance or minimize frustrated connections',
                                    'description': 'Exact signed parity balance test and bounded rational '
                                                   'frustration minimization. Every edge type is positive or '
                                                   'negative. Undirected input; drop loops, reject '
                                                   'contradictory parallel signs and collapse unweighted or '
                                                   'sum weighted parallels. Zero-cost violations still make '
                                                   'the network structurally unbalanced.',
                                    'topic': 'signed_network_structural_balance'},
                 'community-quality-metrics': {'title': 'Community quality metrics',
                                               'description': 'Modularity, unweighted coverage/performance, '
                                                              'or subset conductance and cut size on simple '
                                                              'undirected topology. Drop loops; collapse '
                                                              'unit edges or sum nonnegative weighted '
                                                              'strengths. Partition mode requires disjoint '
                                                              'groups covering all vertices; cut mode '
                                                              'requires a nonempty proper subset. Edgeless '
                                                              'modularity is zero and coverage is null; '
                                                              'performance for fewer than two vertices is '
                                                              'one. These measure supplied groups and do not '
                                                              'optimize a partition.',
                                               'topic': 'community_quality_metrics'},
                 'graph-voronoi-cells': {'title': 'Graph Voronoi cells',
                                         'description': 'Exact nearest-center Voronoi cells by multi-source '
                                                        'Dijkstra on directed or undirected nonnegative '
                                                        'weighted topology. Drop loops, retain minimum '
                                                        'parallel length, require at least one center, and '
                                                        'separate unreachable vertices. Ties may choose any '
                                                        'closest center; restore original typed IDs.',
                                         'topic': 'graph_voronoi_cells'},
                 'maximum-cut': {'title': 'Approximate maximum cut',
                                 'description': 'Approximate a maximum-weight cut of an undirected graph. '
                                                'Drop loops, treat missing weights as one and sum parallel '
                                                'edges. Keep signed weights and isolates. Return both vertex '
                                                'sides with original typed IDs and the recomputed crossing '
                                                'weight. The seeded one_exchange method uses the selected '
                                                'library’s single-vertex local search. NetworkX also '
                                                'supports randomized partitioning and MQLib supports '
                                                'Burer2002 rank-two search. No optimality certificate or '
                                                'approximation ratio is supplied.',
                                 'topic': 'maximum_cut'},
                 'structural-clustering-scan': {'title': 'Structural similarity clustering',
                                                'description': 'SCAN structural-similarity clusters on '
                                                               'simple undirected topology. Drop loops and '
                                                               'collapse parallel edges; ignore weights. '
                                                               'Closed-neighborhood cosine similarity is '
                                                               'evaluated in upstream float32. Preserve all '
                                                               'original memberships of border vertices, '
                                                               'including overlaps. Unassigned vertices are '
                                                               'reported without inventing a hub/outlier '
                                                               'classification. GBBS profile uses original '
                                                               'naive SCAN, not pSCAN.',
                                                'topic': 'structural_clustering_scan'},
                 'graph-hac': {'title': 'Cluster vertices by average-linkage graph HAC',
                               'description': 'Build a binary hierarchy by approximate average-linkage '
                                              'clustering on a connected undirected graph. Use unit ties or '
                                              'edge weights as similarities. Drop loops and keep the '
                                              'strongest parallel edge. Missing pairs have similarity zero. '
                                              'Return typed leaves and merges in upstream order, with '
                                              'realized and best available average similarities. Each merge '
                                              'must achieve at least 10/11 of the best available average.',
                               'topic': 'graph_hac'}},
 'importance': {'degree-centrality': {'title': 'Rank vertices by their number of connections',
                                      'description': 'Exact degree scores with outgoing, incoming, both or '
                                                     'undirected-projection semantics. Drop loops, collapse '
                                                     'duplicate edges and ignore weights. Optional '
                                                     'normalization divides by n-1; isolates score zero.',
                                      'topic': 'centrality_influential_node_mining'},
                'betweenness-centrality': {'title': 'Rank vertices that connect shortest paths',
                                           'description': 'By default, all-source betweenness excluding '
                                                          'endpoints. Preserve direction, drop loops and '
                                                          'keep minimum parallel length. CPU supports exact '
                                                          'rational scores and strictly positive weighted '
                                                          'paths; GPU profiles use unweighted paths with '
                                                          'declared floating-point arithmetic. Explicit '
                                                          'sample_size selects a source-sampling estimate '
                                                          'with disclosed source IDs and no confidence '
                                                          'guarantee. Explicit bipartite normalization uses '
                                                          'unweighted NetworkX paths with at least two '
                                                          'vertices per declared side. Explicit '
                                                          'sampling_method=kadabra uses checked adaptive '
                                                          'pair sampling with the networkit-kadabra backend.',
                                           'topic': 'centrality_influential_node_mining'},
                'pagerank': {'title': 'PageRank influence scores',
                             'description': 'Directed random-walk scores with uniform restart and dangling '
                                            'distribution. Drop loops, sum parallel weights and '
                                            'independently verify the fixed-point residual.',
                             'topic': 'centrality_influential_node_mining'},
                'personalized-pagerank': {'title': 'Restart walks around seed vertices',
                                          'description': 'Seeded PageRank with explicit direction, weight '
                                                         'and dangling policies. Full score port stays '
                                                         'complete when the displayed ranking is filtered or '
                                                         'capped.',
                                          'topic': 'personalized_pagerank_rwr'},
                'influence-maximization': {'title': 'Choose seeds that maximize expected diffusion',
                                           'description': 'Choose seeds by exact optimization or request a '
                                                          'heuristic explicitly. SuperFuser handles '
                                                          'independent cascade. Ripples CPU IMM, TIM+ and '
                                                          'cuRipples support independent cascade and random '
                                                          'linear thresholds with holdout spread estimation. '
                                                          'gIM uses GPU sampling to choose seeds and exact '
                                                          'live-edge evaluation for their spread. Heuristics '
                                                          'certify no approximation ratio.',
                                           'topic': 'influence_maximization'},
                'eigenvector-centrality': {'title': 'Rank vertices by eigenvector centrality',
                                           'description': 'Nonnegative principal eigenvector scores from '
                                                          'incoming or outgoing connections, or an '
                                                          'undirected projection. Drop loops and zero-weight '
                                                          'arcs; sum parallel strengths (unit strengths when '
                                                          'unweighted). Return L2-normalized float64 scores '
                                                          'with restored typed IDs and a checked eigenvector '
                                                          'residual. The all-ones initialization defines the '
                                                          'choice when the dominant eigenspace is not '
                                                          'unique; nonconvergence fails.',
                                           'topic': 'centrality_influential_node_mining'},
                'katz-centrality': {'title': 'Rank vertices by attenuated walk influence',
                                    'description': 'Katz scores solve z=alpha A-transpose z+beta with '
                                                   'positive uniform beta and alpha below the inverse '
                                                   'spectral radius. Incoming, outgoing or undirected '
                                                   'projection; drop loops and zero-weight arcs and sum '
                                                   'parallel strengths. Return L2-normalized float64 scores '
                                                   'with restored typed IDs and a checked residual; '
                                                   'nonconvergence fails.',
                                    'topic': 'centrality_influential_node_mining'},
                'hits': {'title': 'Rank hubs and authorities',
                         'description': 'Two mutually reinforcing HITS score vectors on unweighted topology. '
                                        'Preserve directed arcs and use both arcs for undirected edges; drop '
                                        'loops, collapse parallel edges and ignore weights. Return '
                                        'L1-normalized hub and authority vectors with restored typed IDs and '
                                        'a checked residual. Empty input returns empty vectors; a nonempty '
                                        'edgeless graph is unsupported.',
                         'topic': 'hits_hubs_authorities'},
                'closeness-centrality': {'title': 'Rank vertices by closeness',
                                         'description': 'Compute full closeness by default using incoming, '
                                                        'outgoing or undirected-projection distances. Drop '
                                                        'loops and keep minimum positive parallel lengths. '
                                                        'Wasserman-Faust normalization handles unreachable '
                                                        'vertices and gives isolates zero. Standard '
                                                        'normalization requires connected input. For top_k, '
                                                        'NetworKit TopCloseness requires a connected '
                                                        'unweighted undirected graph or projection. Explicit '
                                                        'ranked Boost and NetworkX backends also support '
                                                        'directed and weighted distances by scoring every '
                                                        'vertex. Return exactly k IDs with ties ordered by '
                                                        'typed vertex ID. Explicit bipartite normalization '
                                                        'uses unweighted NetworkX path lengths, declared '
                                                        'sides and reachability correction.',
                                         'topic': 'centrality_influential_node_mining'},
                'harmonic-centrality': {'title': 'Rank vertices by harmonic centrality',
                                        'description': 'Sum reciprocal positive shortest-path distances '
                                                       'along incoming/outgoing arcs or an undirected '
                                                       'projection. Drop loops and retain minimum parallel '
                                                       'length; unreachable vertices contribute zero. '
                                                       'Optional normalization divides by n-1. Preserve '
                                                       'typed IDs and isolates.',
                                        'topic': 'centrality_influential_node_mining'},
                'edge-betweenness-centrality': {'title': 'Edge betweenness centrality',
                                                'description': 'Exact Brandes edge betweenness on a directed '
                                                               'or undirected simple graph. Drop loops, '
                                                               'collapse parallel edges with minimum '
                                                               'positive length; return original typed '
                                                               'endpoint IDs. Weighted normalization follows '
                                                               'NetworkX; no sampling.',
                                                'topic': 'edge_betweenness_centrality'},
                'current-flow-centrality': {'title': 'Current-flow centrality',
                                            'description': 'Exact numerical current-flow betweenness or '
                                                           'closeness on a connected simple undirected graph '
                                                           'with positive conductances. Drop loops and sum '
                                                           'parallel conductances; restore typed vertex IDs. '
                                                           'Reject disconnected inputs.',
                                            'topic': 'current_flow_centrality'},
                'structural-holes': {'title': 'Structural holes',
                                     'description': 'Burt constraint and effective size on a simple graph. '
                                                    'Preserve direction, drop loops and sum parallel '
                                                    'nonnegative strengths. Undefined isolate scores are '
                                                    'null; typed IDs are preserved.',
                                     'topic': 'structural_holes'},
                'subgraph-centrality': {'title': 'Subgraph centrality and Estrada index',
                                        'description': 'Compute diagonal entries of exp(A), the Estrada '
                                                       'trace, or pair communicability on a simple '
                                                       'undirected unweighted graph. Drop loops and collapse '
                                                       'parallel edges. Numerical matrix exponential, with '
                                                       'restored typed IDs.',
                                        'topic': 'subgraph_centrality'},
                'group-centrality': {'title': 'Group centrality',
                                     'description': 'Exact group closeness, group betweenness, or group '
                                                    'degree for a supplied nonempty proper vertex group, or '
                                                    'a greedy approximate group-betweenness selection of '
                                                    'size k. Preserve direction, drop loops and retain '
                                                    'minimum positive parallel path length. Directed '
                                                    'closeness uses incoming paths. Restore typed IDs; '
                                                    'greedy selection has no optimality certificate.',
                                     'topic': 'group_centrality'},
                'other-centralities': {'title': 'Additional centrality measures',
                                       'description': 'NetworkX load, information, percolation, Laplacian, '
                                                      'second-order, local/global reaching centrality, or '
                                                      'pair dispersion. Drop loops and collapse parallel '
                                                      'edges; this profile ignores weights. Information and '
                                                      'second-order require connected undirected input. '
                                                      'Percolation requires states in [0,1] for every '
                                                      'vertex. Undefined finite-denominator scores are null; '
                                                      'preserve typed IDs.',
                                       'topic': 'other_centralities'},
                'citation-disruption-index': {'title': 'Citation disruption index',
                                              'description': 'Funk-Owen-Smith CD index for a selected vertex '
                                                             'in a directed citation graph, preserving '
                                                             'upstream rounding to two decimals. Drop loops, '
                                                             'collapse parallel arcs and ignore weights. '
                                                             'Every vertex must supply finite numeric '
                                                             'attributes.time, and time_delta is positive. '
                                                             'Return the rounded score for the requested '
                                                             'typed vertex ID; this is a citation-structure '
                                                             'statistic, not a causal estimate.',
                                              'topic': 'citation_disruption_index'},
                'salsa': {'title': 'Rank hubs and authorities by SALSA walks',
                          'description': 'Compute two stationary score vectors for stochastic approach for '
                                         'link-structure analysis (SALSA). Start uniformly over vertices '
                                         'with outgoing links for hubs and incoming links for authorities. '
                                         'Preserve directed arcs, expand undirected edges in both '
                                         'directions, drop loops, collapse parallel arcs and ignore weights. '
                                         'Return all typed IDs and zero for inactive roles. Each vector has '
                                         'unit mass and a checked L1 error against its component-wise '
                                         'stationary distribution. Reject edgeless input and unconverged '
                                         'results.',
                          'topic': 'salsa'}},
 'similarity': {'simrank': {'title': 'Compare vertices by the similarity of their neighbors',
                            'description': 'Native float64 SimRank fixed-point iteration with a recomputed '
                                           'contraction error bound. Incoming or undirected-projection '
                                           'neighborhoods; drop loops and duplicates, ignore weights. '
                                           'Single-source output excludes itself. Top-k ports explicitly '
                                           'disclose omitted pairs.',
                            'topic': 'simrank_vertex_similarity'},
                'link-prediction': {'title': 'Score potential links from local neighborhoods or global walks',
                                    'description': 'Undirected topology with loops, duplicate arcs and '
                                                   'weights ignored. Use local CPU scores, cuGraph '
                                                   'neighborhood similarity or explicit NetworKit truncated '
                                                   'Katz and rooted PageRank. Candidate limits apply before '
                                                   'top_k. Capped output is incomplete.',
                                    'topic': 'link_prediction'},
                'graph-edit-distance': {'title': 'Compute graph edit cost with an executable witness',
                                        'description': 'Compute the exact edit cost on normalized directed '
                                                       'or undirected graphs with categorical labels and '
                                                       'rational costs. Each result includes a checked edit '
                                                       'script with stable handles. Weights and timestamps '
                                                       'are ignored.',
                                        'topic': 'graph_edit_distance_mcs'},
                'maximum-common-subgraph': {'title': 'Find the largest common graph by vertex count',
                                            'description': 'Exact bounded native induced matching, or '
                                                           'label-compatible maximum vertex matching for '
                                                           'non-induced output where isolated vertices are '
                                                           'allowed. Preserve direction and selected '
                                                           'categorical labels, ignore weights/timestamps. '
                                                           'Returns a checked common graph and injective '
                                                           'correspondence. No secondary maximum-edge '
                                                           'objective. Explicit loop/parallel normalization.',
                                            'topic': 'graph_edit_distance_mcs'},
                'network-alignment': {'title': 'Align two graphs while conserving edges and supplied '
                                               'similarities',
                                      'description': 'Exact bounded global injective assignment covering '
                                                     'every vertex of the smaller graph. Maximize '
                                                     'topology_weight times conserved edge value plus pair '
                                                     'priors. Direction must match. Drop loops and collapse '
                                                     'unweighted or sum nonnegative weighted parallel edges. '
                                                     'Weighted conservation is the minimum of paired '
                                                     'normalized edge weights.',
                                      'topic': 'network_alignment'},
                'graph-isomorphism-canonical-labeling': {'title': 'Compare graphs and compute canonical '
                                                                  'labels',
                                                         'description': 'Exact tree or rooted-tree '
                                                                        'comparison and explicit general '
                                                                        'isomorphism or canonical_labeling '
                                                                        'through pinned nauty, Traces '
                                                                        '(undirected only) or igraph BLISS. '
                                                                        'Default tree mode requires nonempty '
                                                                        'undirected trees. Drop loops, '
                                                                        'collapse parallel edges, ignore '
                                                                        'weights and edge labels; optionally '
                                                                        'preserve vertex type labels. '
                                                                        'Canonical IDs use a backend/version '
                                                                        'namespace; mappings retain typed '
                                                                        'IDs.',
                                                         'topic': 'graph_isomorphism_canonical_labeling'},
                'graph-kernels': {'title': 'Compare graphs with a Weisfeiler-Lehman subtree kernel',
                                  'description': 'Weisfeiler-Lehman subtree kernel on a collection of '
                                                 'nonempty undirected graphs. Count matching refined vertex '
                                                 'labels at the initial labeling and each requested round, '
                                                 'then sum their histogram inner products. Use one common '
                                                 'initial label or explicit vertex types. Drop loops, '
                                                 'collapse parallel edges, ignore weights and retain '
                                                 'isolates. Return the complete Gram matrix in original '
                                                 'graph order. Optional normalization divides each entry by '
                                                 'the square root of its two diagonal entries; no learned '
                                                 'model or WL-hash approximation.',
                                  'topic': 'graph_kernels'}},
 'motifs': {'triangle-counting': {'title': 'Count or list triangles',
                                  'description': 'Count three-vertex cliques of an undirected graph. Discard '
                                                 'loops and collapse duplicate edges; weights are ignored. '
                                                 'GPU enumeration uses native CPU materialization with count '
                                                 'verification.',
                                  'topic': 'triangle_counting_listing'},
            'dynamic-triangle-counting': {'title': 'Update triangle counts after an edge batch',
                                          'description': 'Exact deletion-before-insertion batch on an '
                                                         'undirected simple graph. Reject repeated updates, '
                                                         'absent deletions and existing insertions; preserve '
                                                         'external IDs. EDTC GPU counts are checked against '
                                                         'bounded native materialization.',
                                          'topic': 'triangle_counting_listing'},
            'butterfly-counting': {'title': 'Count four-way connections between two sides',
                                   'description': 'Exact 2-by-2 biclique counts, participation and '
                                                  'alpha/beta cores. Every vertex requires '
                                                  'attributes.side=left|right. Reject directed input, loops '
                                                  'and same-side edges; collapse duplicates. Core thresholds '
                                                  'explicitly use degree or butterfly participation.',
                                   'topic': 'butterfly_counting_bipartite'},
            'graphlet-counting': {'title': 'Count connected induced graph shapes and vertex roles',
                                  'description': 'Native isomorphism classification against the complete '
                                                 'connected undirected graph atlas for sizes two through '
                                                 'seven. Static atlas IDs and exact automorphism orbits are '
                                                 'embedded; Python is not required. Discard loops and '
                                                 'duplicate edges, ignore weights. Counts and optional orbit '
                                                 'participation stay complete when memberships are capped.',
                                  'topic': 'graphlet_counting'},
            'motif-counting': {'title': 'Count supplied motifs and directed triads',
                               'description': 'Exact structural embeddings with explicit occurrence '
                                              'identity: all mappings or unique vertex-set and image-edge '
                                              'classes. Preserve direction; simple projections discard '
                                              'loops, duplicate edges and weights. Non-induced motifs on the '
                                              'same vertex set can be distinct instances. Counts remain '
                                              'complete when lists are capped. Connected patterns are the '
                                              'default. The igraph and NetworkX census profiles accept all '
                                              '16 induced directed triads with '
                                              'allow_disconnected_triads=true.',
                               'topic': 'graph_motif_counting'},
            'temporal-motifs': {'title': 'Count graph patterns with ordered edge events',
                                'description': 'Exact native structural matching and injective event '
                                               'assignments. Rational UTC timestamps, acyclic partial order, '
                                               'inclusive duration limit, optional temporal inducedness and '
                                               'typed predicates. Event tuples in query-edge input order '
                                               'identify occurrences. Counts and vertex participation remain '
                                               'complete when instance lists are capped.',
                                'topic': 'temporal_motif_mining'}},
 'patterns': {'subgraph-isomorphism': {'title': 'Find matches for a supplied graph pattern',
                                       'description': 'Exact native induced or non-induced injective '
                                                      'matching, preserving direction, loops and parallel '
                                                      'multiplicities. Declarative typed vertex and edge '
                                                      'predicates; distinct query edges must match distinct '
                                                      'data edges. Capped mapping collections are explicitly '
                                                      'incomplete.',
                                       'topic': 'subgraph_isomorphism'},
              'frequent-subgraphs': {'title': 'Mine patterns shared across graph transactions',
                                     'description': 'Exact bounded native enumeration of simple labeled '
                                                    'directed or undirected patterns, including disconnected '
                                                    'and isolated vertices. Support counts transactions '
                                                    'once. Native lexicographic canonicalization has its own '
                                                    'stable pattern IDs. Positive support fraction uses '
                                                    'exact decimal comparison. Explicit loop and parallel '
                                                    'policies; no Python runtime.',
                                     'topic': 'frequent_subgraph_mining'},
              'single-graph-frequent-subgraphs': {'title': 'Mine frequent labeled patterns within a graph',
                                                  'description': 'Exact connected undirected patterns '
                                                                 'including single vertices. Minimum-image '
                                                                 'support is the smallest host image-set '
                                                                 'size over all injective embeddings. Every '
                                                                 'vertex needs the selected label or type. '
                                                                 'Reject loops; explicit parallel collapse. '
                                                                 'Native canonical IDs, bounded enumeration '
                                                                 'and complete counts; count mode does not '
                                                                 'materialize patterns.',
                                                  'topic': 'single_graph_frequent_subgraph_mining'}},
 'selection': {'bipartite-matching': {'title': 'Match items on two sides by count, value or cost',
                                      'description': 'Exact cardinality, weight or cost matching with '
                                                     'attributes.side=left|right on every vertex. Reject '
                                                     'same-side edges and loops; keep the best parallel '
                                                     'edge. Weighted objectives require explicit weights. '
                                                     'Without required smaller-side coverage, empty matching '
                                                     'may be optimal. Infeasible coverage has no witness '
                                                     'port.',
                                      'topic': 'bipartite_matching_assignment'},
               'weighted-matching': {'title': 'Find the highest-value non-conflicting pairs',
                                     'description': 'Maximum-weight matching objective on an undirected '
                                                    'graph, with no cardinality constraint. Exact mode '
                                                    'requires an optimum; explicit approximate mode permits '
                                                    'a feasible heuristic witness without an optimality '
                                                    'claim. Require nonnegative weights; discard loops and '
                                                    'keep the largest parallel weight. Preserve selected '
                                                    'original edge IDs and return exact rational totals over '
                                                    'admitted binary64 weights. Zero-weight edges may be '
                                                    'omitted.',
                                     'topic': 'general_graph_weighted_matching'},
               'maximal-independent-set': {'title': 'Find a non-conflicting group that cannot be extended',
                                           'description': 'Find a maximal independent set and verify '
                                                          'independence and maximality. Use undirected '
                                                          'simple projection, drop loops, collapse '
                                                          'duplicates, ignore weights and preserve isolates. '
                                                          'The default is greedy. Explicit ligra-luby uses '
                                                          'randomized priorities. No maximum-size claim.',
                                           'topic': 'maximal_independent_set'},
               'maximum-independent-set': {'title': 'Find the largest non-conflicting group',
                                           'description': 'Maximum independent set with exact default or '
                                                          'explicit heuristic mode. Undirected simple '
                                                          'projection; loops, duplicate edges and weights '
                                                          'ignored. Exact complement search is bounded; '
                                                          'heuristic output never certifies optimality.',
                                           'topic': 'maximum_independent_set'},
               'minimum-vertex-cover': {'title': 'Cover every connection with as few vertices as possible',
                                        'description': 'Exact minimum vertex cover or decision against k by '
                                                       'default. NetworkX provides an explicit local-ratio '
                                                       '2-approximation. Dynamic-MIS provides an explicit '
                                                       'learned heuristic with a checked cover and no '
                                                       'optimality guarantee. Undirected input with parallel '
                                                       'edges collapsed and weights ignored. Dynamic-MIS '
                                                       'rejects self-loops. Native complement construction '
                                                       'and search are bounded.',
                                        'topic': 'minimum_vertex_cover'},
               'vertex-coloring': {'title': 'Assign different colors to nearby vertices',
                                   'description': 'Proper greedy distance-1 or distance-2 coloring; no '
                                                  'minimum-color claim. Undirected simple projection with '
                                                  'isolates preserved. GPU colors the native C++ constructed '
                                                  'distance conflict graph.',
                                   'topic': 'vertex_coloring'},
               'maximal-matching': {'title': 'Maximal matching',
                                    'description': 'Greedy inclusion-maximal matching on simple undirected '
                                                   'unweighted topology. Drop loops and collapse parallel '
                                                   'edges. Return disjoint endpoint pairs and verify no edge '
                                                   'can be added. This is maximal, not maximum-cardinality; '
                                                   'typed endpoint IDs are preserved.',
                                    'topic': 'maximal_matching'},
               'minimum-dominating-set': {'title': 'Approximate minimum dominating set',
                                          'description': 'NetworkX greedy weighted dominating-set '
                                                         'approximation on simple undirected topology. Drop '
                                                         'loops, collapse parallel edges and ignore edge '
                                                         'weights. Optional positive vertex weights use '
                                                         'complete vertex/value rows. Return a checked '
                                                         'dominating set with its cost; no minimum or '
                                                         'connected-dominating-set certificate is claimed.',
                                          'topic': 'minimum_dominating_set'},
               'minimum-edge-cover': {'title': 'Minimum edge cover',
                                      'description': 'Exact minimum-cardinality edge cover of simple '
                                                     'undirected topology. Drop loops, collapse parallel '
                                                     'edges and ignore weights. Reject isolated vertices; '
                                                     'empty input has an empty cover. Return original typed '
                                                     'endpoint IDs.',
                                      'topic': 'minimum_edge_cover'},
               'set-cover': {'title': 'Choose sets that cover every element',
                             'description': 'Select a small collection of sets covering a nonempty universe. '
                                            'Supply an undirected bipartite membership graph with '
                                            'attributes.side equal to left for sets and right for elements. '
                                            'Every element needs an incident set. Ignore weights, drop loops '
                                            'and collapse duplicate memberships. Return selected set IDs, '
                                            'cardinality and a certified multiplicative bound.',
                             'topic': 'set_cover'}},
 'preparation': {'entity-resolution': {'title': 'Find candidate record pairs and resolve declared matches',
                                       'description': 'Complete native disjunctive blocking rules with '
                                                      'equality, Unicode tokens, codepoint Levenshtein or '
                                                      'exact numeric difference. ICU NFKC and full case '
                                                      'folding; optional missing fields fail the predicate. '
                                                      'Input edges are unused hints. Connected-components '
                                                      'resolution or exact bounded minimum candidate-pair '
                                                      'disagreement partitions; neutral noncandidates and no '
                                                      'cross-component clusters.',
                                       'topic': 'entity_resolution_blocking'},
                 'graph-coarsening': {'title': 'Aggregate vertices and edges into a weighted quotient graph',
                                      'description': 'Supplied integer partition or native greedy maximal '
                                                     'matching; all vertices remain represented. Undirected '
                                                     'nonnegative input, reject loops. Sum original parallel '
                                                     'edge weights once, retain or drop intra-cluster edges, '
                                                     'sum or mean feature vectors. Exact rational aggregates '
                                                     'are reported separately from rounded binary64 graph '
                                                     'values. Greedy partition has no optimality claim.',
                                      'topic': 'graph_coarsening'},
                 'induced-subgraph': {'title': 'Extract a graph around selected vertices',
                                      'description': 'Exact induced or ego subgraph, preserving typed IDs, '
                                                     'edge instances and properties. Ego radius includes all '
                                                     'vertices within that distance. Direction affects '
                                                     'discovery only; output retains original edge '
                                                     'direction. GPU ego discovery uses libcugraph BFS with '
                                                     'native materialization.',
                                      'topic': 'induced_subgraph_ego_extraction'},
                 'knn-graph': {'title': 'Connect nearby feature vectors',
                               'description': 'Euclidean, squared Euclidean or cosine k-nearest-neighbor '
                                              'graphs with self-exclusion and typed vector IDs. Exact '
                                              'exhaustive search is the default. Approximate search must be '
                                              'requested explicitly. FAISS offers CPU HNSW, GPU IVF-Flat and '
                                              'GPU CAGRA. cuVS offers GPU IVF-Flat, CAGRA, NN-Descent graph '
                                              'construction and GPU-built HNSW with CPU queries. Directed, '
                                              'union or mutual symmetrization. Cosine rejects zero vectors. '
                                              'Distances are recomputed from original features.',
                               'topic': 'knn_graph_construction'},
                 'spectral-sparsification': {'title': 'Sample fewer edges and measure every Laplacian '
                                                      'distortion direction',
                                             'description': 'Static sampling uses effective resistance with '
                                                            'replacement and importance reweighting. '
                                                            'Explicit dyGRASS updates a supplied sparsifier '
                                                            'using ordered insertions and deletions on GPU. '
                                                            'Both modes measure all generalized eigenvalues '
                                                            'on grounded Laplacians and enforce the '
                                                            'requested edge budget and optional epsilon. '
                                                            'Inputs are simple undirected weighted graphs. '
                                                            'No probabilistic approximation guarantee.',
                                             'topic': 'spectral_graph_sparsification'},
                 'neighborhood-sampling': {'title': 'Sample connections around starting vertices',
                                           'description': 'Outgoing edge-instance sampling with hop and '
                                                          'seed-batch provenance. Support uniform or exact '
                                                          'weighted draws, replacement, typed fanouts and '
                                                          'inclusive time cutoff. Fanout -1 includes every '
                                                          'eligible edge, including zero-weight edges; loops '
                                                          'and parallel identities are retained.',
                                           'topic': 'neighborhood_sampling'},
                 'random-walks': {'title': 'Generate walks from chosen vertices',
                                  'description': 'Uniform, weighted or node2vec walks with length measured '
                                                 'in transitions. Preserve direction and loops. Uniform '
                                                 'walks collapse parallel neighbors; weighted walks sum '
                                                 'parallel weights. CPU probabilities use exact rational '
                                                 'arithmetic. Repeated starts produce separate walks.',
                                  'topic': 'random_walk_generation'},
                 'force-directed-layout': {'title': 'Compute a force-directed network drawing',
                                           'description': 'Native Fruchterman-Reingold iterations in two or '
                                                          'three dimensions. Explicit 0.01 distance '
                                                          'regularization, linear cooling from one tenth of '
                                                          'the maximum coordinate span, no final rescaling. '
                                                          'Recompute matching potential and uncooled force '
                                                          'residual; no drawing optimality claim. Project '
                                                          'direction, drop loops, collapse unweighted or sum '
                                                          'weighted parallels.',
                                           'topic': 'graph_layout_force_directed'},
                 'negative-edge-sampling': {'title': 'Negative edge sampling',
                                            'description': 'Sampling without replacement from missing '
                                                           'nonloop pairs on simple directed or undirected '
                                                           'topology. The default distribution=uniform is '
                                                           'uniform; explicit upstream uses the selected '
                                                           "backend's distribution without a uniformity "
                                                           'guarantee. Drop loops, collapse parallel edges '
                                                           'and ignore weights. Return exactly count pairs '
                                                           'with original typed IDs; directed pairs retain '
                                                           'orientation. Reject count above the available '
                                                           'nonedge count.',
                                            'topic': 'negative_edge_sampling'},
                 'graph-generators': {'title': 'Random graph generators',
                                      'description': 'Seeded graph generation ignores input topology and '
                                                     'creates integer IDs 0..n-1. The default erdos_renyi '
                                                     'uses independent probability trials. Explicit '
                                                     'erdos_renyi_gnm requests exactly gnm_edges distinct '
                                                     'nonloop edges, directed or undirected. Use 2..4096 '
                                                     'vertices and 0..8192 edges within the simple graph '
                                                     'capacity. NetworkX calls gnm_random_graph. GAPBS '
                                                     'retains the first distinct nonloop pairs from its '
                                                     'bounded uniform stream on power-of-two orders with '
                                                     'seed 27491095. Barabasi-Albert and LFR retain their '
                                                     'controls. R-MAT draws n*rmat_edge_factor edges on '
                                                     'power-of-two orders using four quadrant probabilities. '
                                                     'Simple removes loops and duplicates, preserve retains '
                                                     'every R-MAT draw. No cross-backend graph identity '
                                                     'guarantee.',
                                      'topic': 'graph_generators'},
                 'line-graph-projection': {'title': 'Line graph and bipartite projection',
                                           'description': 'Exact line graph of simple directed or undirected '
                                                          'topology, or weighted shared-neighbor projection '
                                                          'of a declared side of an undirected bipartite '
                                                          'graph. Drop loops and collapse parallel input '
                                                          'edges. Line vertices use synthetic edge:<index> '
                                                          'IDs with original endpoint mappings; bipartite '
                                                          'projection restores original typed vertex IDs and '
                                                          'uses common-neighbor counts as weights.',
                                           'topic': 'line_graph_projection'},
                 'graph-summarization': {'title': 'SNAP aggregation and dedensification',
                                         'description': 'NetworkX SNAP aggregation by declared node/edge '
                                                        'attributes, or dedensification at a degree '
                                                        'threshold. Preserve direction, drop loops, collapse '
                                                        'parallel edges and ignore weights. SNAP emits '
                                                        'synthetic supernodes plus original-member groups. '
                                                        'Dedensification preserves original typed vertices '
                                                        'and adds identified compressor nodes. No k-SNAP or '
                                                        'learned compression is claimed.',
                                         'topic': 'graph_summarization'},
                 'graph-reordering': {'title': 'Reorder graph vertices',
                                      'description': 'Return a complete vertex permutation and inverse '
                                                     'position mapping for a declared reordering heuristic. '
                                                     'Reverse Cuthill-McKee uses the simple undirected '
                                                     'projection, dropping loops and collapsing reciprocal '
                                                     'or parallel edges; weights are ignored. Report '
                                                     'before/after adjacency bandwidth without claiming '
                                                     'minimum bandwidth or guaranteed improvement. Preserve '
                                                     'typed original IDs.',
                                      'topic': 'graph_reordering'}},
 'spectral': {'laplacian-eigenpairs': {'title': 'Compute Laplacian eigenvalues and eigenvectors',
                                       'description': 'Native LAPACK symmetric eigensolver with '
                                                      'independently recomputed absolute residual and '
                                                      'orthogonality checks. Combinatorial or '
                                                      'symmetric-normalized Laplacian, including isolates. '
                                                      'Undirected input; reject loops and negative weights, '
                                                      'sum parallel weights. Dense solver uses work budgets; '
                                                      'no iteration parameter.',
                                       'topic': 'graph_laplacian_eigenpairs'},
              'graph-signal-denoising': {'title': 'Smooth noisy measurements over a graph',
                                         'description': 'Minimize half squared signal error plus Laplacian '
                                                        'quadratic, weighted total variation, or explicit '
                                                        'graph-trend penalty. CPU solvers cover all '
                                                        'regularizers. Gunrock supports scalar order-zero '
                                                        'penalties on GPU. Tolerance bounds the objective '
                                                        'gap with a separate L2 solution-error bound. '
                                                        'Undirected input, no loops, nonnegative summed '
                                                        'parallel weights.',
                                         'topic': 'graph_signal_denoising'},
              'persistent-homology': {'title': 'Track connected components and holes across edge thresholds',
                                      'description': 'Exact sparse boundary reduction of a flag complex over '
                                                     'a declared prime field. Vertices start at zero; '
                                                     'include cofaces needed to compute deaths in requested '
                                                     'dimensions. Undirected input; reject loops, require '
                                                     'nonnegative weights, keep minimum parallel filtration. '
                                                     'Optional cutoff marks unpaired intervals '
                                                     'right-censored.',
                                      'topic': 'persistent_homology'},
              'resistance-distance': {'title': 'Resistance distance and Kemeny constant',
                                      'description': 'Numerical effective resistance pairs or Kemeny '
                                                     'constant of a connected undirected conductance graph. '
                                                     'Drop loops and sum positive parallel conductances, '
                                                     'using unit conductance when absent. Resistance is '
                                                     'defined by the Laplacian pseudoinverse. Compute Kemeny '
                                                     'from the transition spectrum or explicitly select '
                                                     'networkit-kemeny for checked stationary weighting of '
                                                     'pairwise commute times. Restore typed endpoint IDs.',
                                      'topic': 'resistance_distance'},
              'spectral-embedding': {'title': 'Laplacian spectral embedding',
                                     'description': 'NetworkX unnormalized-Laplacian spectral layout of an '
                                                    'undirected nonnegative-strength graph. Drop loops and '
                                                    'sum parallel strengths; retain isolates. Return the '
                                                    'smallest nonconstant eigenvectors centered and rescaled '
                                                    'by NetworkX to the requested scale. Repeated '
                                                    'eigenvalues permit nonunique rotations/signs; '
                                                    'dimensions must be smaller than vertex count.',
                                     'topic': 'spectral_embedding'},
              'graph-wavelets': {'title': 'Analyze a graph signal at wavelet scales',
                                 'description': 'Spectral Mexican-hat graph-wavelet analysis of a finite '
                                                'scalar signal on an undirected nonnegative-strength graph. '
                                                'Reject loops, sum parallel strengths, use unit strength '
                                                'when absent and retain isolates. Use a full float64 '
                                                'Laplacian eigenbasis with explicit residual and '
                                                'orthogonality checks; combinatorial or symmetric-normalized '
                                                'Laplacian with zero isolated rows. Return each original '
                                                'typed vertex with low-pass and ordered wavelet '
                                                'coefficients, plus filter scales. At least one positive '
                                                'edge is required. Exact spectral method; no Chebyshev '
                                                'approximation or exact-arithmetic claim.',
                                 'topic': 'graph_wavelets'}},
 'statistics': {'graph-anomalies': {'title': 'Rank graph entities against a declared reference',
                                    'description': 'Rank graph entities against an explicit normality '
                                                   'reference. Statistical modes use population or declared '
                                                   'location/scale and weighted standardized L1, L2 or '
                                                   'maximum deviation, preserving zero-variance failures. '
                                                   'Explicit PyGOD modes fit original unsupervised vertex '
                                                   'detectors on the declared transductive input graph and '
                                                   'score the final model, or replay its saved state on that '
                                                   'exact graph. Preserve typed entity IDs, stable score '
                                                   'ordering and top-k completeness; scores are relative to '
                                                   'the declared baseline, not ground truth.',
                                    'topic': 'graph_anomaly_detection'},
                'null-model-significance': {'title': 'Compare a statistic with a random graph ensemble',
                                            'description': 'Uniform G(n,m), or uniform stub pairing '
                                                           'conditioned on simplicity and exact degree '
                                                           'invariants. Dense fixed-degree graphs use '
                                                           'complement sampling. Preserve direction, discard '
                                                           'loops and collapse duplicates. Statistics: '
                                                           'triangles, directed triangles, k-cliques, '
                                                           'density or a supplied-partition modularity. '
                                                           'Report every sample, population standard '
                                                           'deviation and declared empirical tail; no hidden '
                                                           'pseudocount. Explicit NetworkX double_edge_swap '
                                                           'restarts from the observed undirected graph for '
                                                           'm successful swaps per sample, without a '
                                                           'uniformity guarantee. The non_randomness '
                                                           'statistic checks each spectral score against the '
                                                           'largest k eigenvalues.',
                                            'topic': 'null_model_significance_testing'}},
 'learning': {'node-learning': {'title': 'Train a graph-based vertex classifier or regressor',
                                'description': 'Native simplified graph convolution: declared mean-message '
                                               'layers, then a trained linear softmax or scalar regression '
                                               'readout. Numeric vertex_features and training_labels use '
                                               'objects containing typed {vertex,value} rows. Disjoint '
                                               'train/validation/test IDs; preprocessing and loss use '
                                               'training labels only. Transductive unlabeled '
                                               'features/topology are explicit. Saved coefficients, split '
                                               'metrics, objective and convergence status; one self message, '
                                               'collapsed parallels, weights ignored.',
                                'topic': 'node_classification_regression'},
              'graph-learning': {'title': 'Train a permutation-invariant graph predictor',
                                 'description': 'Independent graph predictors with explicit architecture: '
                                                'native mean_graph_convolution preserves mean message '
                                                'passing, sum/mean pooling and linear '
                                                'classification/regression. Optional original PyG mean '
                                                'GraphConv, DiffPool, GIN and SAGPool classifiers require '
                                                'explicit named architectures and nonempty graphs. '
                                                'Structural [one,in-degree,out-degree] or attribute '
                                                'features; disjoint graph splits, train-only fitted '
                                                'preprocessing and supervised loss, saved model state and '
                                                'held-out metrics. Weights ignored; no cross-graph edges.',
                                 'topic': 'graph_classification_regression'},
              'hypergraph-node-learning': {'title': 'Learn vertex targets through the original hyperedge '
                                                    'incidence',
                                           'description': 'Native hgnn-linear-v1: weighted hyperedge feature '
                                                          'means followed by normalized vertex incidence '
                                                          'means and a trained linear softmax/regression '
                                                          'layer. No pairwise projection. Isolates retain '
                                                          'features, singleton edges remain. Feature, target '
                                                          'and split attributes are explicit; only train '
                                                          'labels fit parameters or preprocessing. Record '
                                                          'model state, finite predictions and metrics with '
                                                          'split denominators. Optional model_parameters '
                                                          'declare layers and optimizer settings.',
                                           'topic': 'hypergraph_node_learning'},
              'graph-condensation': {'title': 'Learn a small synthetic training graph',
                                     'description': 'Learn features for a budgeted synthetic graph and '
                                                    'measure held-out classification utility against '
                                                    'training on the original graph. Use undirected '
                                                    'nonnegative weights, sum parallel edges and reject '
                                                    'loops. Only training labels enter fitting. Synthetic '
                                                    'vertices have fresh IDs and fixed class labels. Native '
                                                    'gradient_matching_linear_sgc_v1 matches softmax '
                                                    'gradients at zero parameters on edgeless synthetic data '
                                                    'using transductive SGC features. The explicit GraphSlim '
                                                    'CPU backend fits on the training subgraph. GCond and '
                                                    'DosCond learn weighted adjacency. GCDM uses identity '
                                                    'propagation.',
                                     'topic': 'graph_condensation'},
              'graph-geolocation': {'title': 'Estimate vertex coordinates by spatial propagation or '
                                             'supervised regression',
                                    'description': 'Native geodesic median propagation minimizes weighted '
                                                   'spherical distance over seed locations in each '
                                                   'component. Use undirected nonnegative input, reject '
                                                   'loops and sum parallel weights. Seedless components '
                                                   'remain unresolved. Explicit gunrock_spatial_median '
                                                   'estimates from adjacent fixed seeds at unit strengths '
                                                   'with no adjacent unknowns and no convergence claim. '
                                                   'Explicit hb-geo and gt-geo fit a CPU model on one simple '
                                                   'connected unit graph using degree features and '
                                                   'training-only normalization. Report neighbor dispersion '
                                                   'and optional held-out haversine errors. Estimates have '
                                                   'no accuracy or calibration guarantee.',
                                    'topic': 'graph_based_geolocation'},
              'node-embedding': {'title': 'Learn vertex vectors from edge or walk context objectives',
                                 'description': 'Learn vertex vectors under an explicit graph-context '
                                                'objective. Existing native LINE, DeepWalk and node2vec '
                                                'modes use fixed contexts, full-softmax cross entropy and L2 '
                                                'regularization with declared weighted projection. Explicit '
                                                'pyg_sgns_tied uses original PyG Node2Vec with sampled '
                                                'negatives, SparseAdam and a tied table. The pyg backend '
                                                'uses uniform walks. The pyg-biased-node2vec backend accepts '
                                                'bounded return and outward biases on undirected topology. '
                                                'Preserve typed vertices and declare context, loop, parallel '
                                                'and dead-end semantics. Report the attained objective or '
                                                'its labeled diagnostic sample; no global optimum or unique '
                                                'embedding claim.',
                                 'topic': 'node_embedding'},
              'knowledge-graph-embedding': {'title': 'Learn typed directed triple scores',
                                            'description': 'Train on declared directed triples. Preserve '
                                                           'relation identities, self triples and isolated '
                                                           'entities. Collapse duplicate triples. Validation '
                                                           'uses known relations and never affects fitting. '
                                                           'Native DistMult uses logistic loss on fixed '
                                                           'corruptions plus L2. Explicit PyKEEN and DGL-KE '
                                                           'backends offer TransE, RotatE, ComplEx and '
                                                           'DistMult. DGL-KE uses alternating head and tail '
                                                           'corruptions with row-wise AdaGrad. Report '
                                                           'filtered validation ranks with pessimistic ties '
                                                           'for DGL-KE and average ties otherwise.',
                                            'topic': 'knowledge_graph_embedding'},
              'gnn-link-prediction': {'title': 'Predict missing links with a trained graph neural network',
                                      'description': 'Train on an undirected graph of positive links and '
                                                     'explicit negative pairs. Reject loops and nonunit '
                                                     'weights, collapse parallel edges and retain isolates. '
                                                     'Score disjoint candidate nonedges in caller order with '
                                                     'typed vertex IDs. Scores are learned estimates with no '
                                                     'accuracy or convergence guarantee.',
                                      'topic': 'gnn_link_prediction'}},
 'structure': {'planarity': {'title': 'Planarity and planar embedding',
                             'description': 'Exact Left-Right planarity testing on the simple undirected '
                                            'projection. Drop loops, collapse reciprocal/parallel edges and '
                                            'ignore weights. Return a clockwise neighbor embedding when '
                                            'planar or a Kuratowski counterexample when requested. Preserve '
                                            'typed vertex IDs.',
                             'topic': 'planarity'},
               'treewidth-tree-decomposition': {'title': 'Tree decomposition and chordality',
                                                'description': 'Compute a tree decomposition of a simple '
                                                               'undirected graph or test chordality. '
                                                               'NetworkX supports minimum fill, minimum '
                                                               'degree and exact chordal recognition. '
                                                               'FlowCutter supports one partition round, '
                                                               'minimum degree or minimum shortcut. Drop '
                                                               'loops, collapse parallel edges and ignore '
                                                               'weights. Width is an upper bound. Bags '
                                                               'restore typed IDs and tree edges address bag '
                                                               'indices.',
                                                'topic': 'treewidth_tree_decomposition'},
               'cycle-basis-girth': {'title': 'Cycle basis and girth',
                                     'description': 'Exact cycle basis, minimum unweighted cycle basis, '
                                                    'girth, or chordless cycles of a simple undirected '
                                                    'graph. Drop loops, collapse parallel edges and ignore '
                                                    'weights. Basis rows are vertex sets; chordless rows '
                                                    'preserve cyclic order. Acyclic girth is null. Restore '
                                                    'typed IDs.',
                                     'topic': 'cycle_basis_girth'},
               'degree-sequence-realizability': {'title': 'Degree sequence realizability',
                                                 'description': 'Exact graphical-sequence recognition by '
                                                                'Erdos-Gallai or Havel-Hakimi. The degrees '
                                                                'parameter is the requested nonnegative '
                                                                'integer sequence; canonical graph topology '
                                                                'is unused. Empty sequence is graphical. No '
                                                                'graph realization is constructed.',
                                                 'topic': 'degree_sequence_realizability'},
               'graph-class-recognition': {'title': 'Graph class recognition',
                                           'description': 'Recognize regular, strongly regular, distance '
                                                          'regular, threshold, asteroidal-triple-free or '
                                                          'perfect graphs, or test whether a spanning '
                                                          'k-regular subgraph exists. Drop loops, merge '
                                                          'parallel edges and ignore weights. Perfect graph '
                                                          'recognition can take exponential time. A '
                                                          'successful k-factor test returns original edge '
                                                          'IDs.',
                                           'topic': 'graph_class_recognition'},
               'graph-polynomials': {'title': 'Chromatic and Tutte polynomials',
                                     'description': 'Exact symbolic chromatic or Tutte polynomial of simple '
                                                    'undirected topology. Drop loops and collapse parallel '
                                                    'edges before evaluation; weights are ignored. Return a '
                                                    'SymPy polynomial expression with integer coefficient '
                                                    'terms. Exponential computation; empty graph has '
                                                    'polynomial one.',
                                     'topic': 'graph_polynomials'}},
 'measures': {'eccentricity-diameter-radius': {'title': 'Measure graph distances and their extremes',
                                               'description': 'Exact finite hop eccentricities, diameter, '
                                                              'radius, centers and periphery. Choose '
                                                              'outgoing/incoming traversal or undirected '
                                                              'projection; drop loops, collapse duplicates '
                                                              'and ignore weights. Unreachable vertices are '
                                                              'omitted from each maximum, isolates score '
                                                              'zero, and empty extrema are null. Preserve '
                                                              'typed IDs.',
                                               'topic': 'eccentricity_diameter_radius'},
              'local-clustering-coefficient': {'title': 'Measure neighbor clustering and transitivity',
                                               'description': 'Exact unweighted clustering coefficients on '
                                                              'the simple undirected projection. Drop loops, '
                                                              'collapse reciprocal/parallel edges and ignore '
                                                              'weights. Degree below two scores zero; '
                                                              'average over all vertices, including zeros. '
                                                              'Return global transitivity, using zero for an '
                                                              'empty denominator, with typed IDs.',
                                               'topic': 'local_clustering_coefficient'},
              'average-path-length-efficiency': {'title': 'Average path length and efficiency',
                                                 'description': 'Exact unweighted average shortest path, '
                                                                'global or local efficiency, or Wiener '
                                                                'index. Drop loops and collapse parallel '
                                                                'edges. Average path length requires '
                                                                'connected input (strongly connected if '
                                                                'directed); efficiencies require undirected '
                                                                'input. Unreachable Wiener pairs return '
                                                                'null, and empty/singleton average path '
                                                                'length is zero.',
                                                 'topic': 'average_path_length_efficiency'},
              'degree-assortativity-distribution': {'title': 'Degree distribution and assortativity',
                                                    'description': 'Exact degree histogram, degree '
                                                                   'assortativity, mixing matrix, or '
                                                                   's-metric on simple unweighted topology. '
                                                                   'Preserve direction, drop loops and '
                                                                   'collapse parallel edges. Directed '
                                                                   'assortativity uses source out-degree and '
                                                                   'target in-degree. Undefined correlation '
                                                                   'is null; histogram includes zero-degree '
                                                                   'vertices.',
                                                    'topic': 'degree_assortativity_distribution'},
              'reciprocity': {'title': 'Directed reciprocity',
                              'description': 'Exact fraction of directed arcs whose reverse exists, globally '
                                             'or per vertex. Requires directed input; drop loops, collapse '
                                             'parallel edges and ignore weights. Empty global denominator '
                                             'and isolated vertex values are null; restore typed IDs.',
                              'topic': 'reciprocity'},
              'rich-club-coefficient': {'title': 'Rich-club coefficient',
                                        'description': 'Exact unnormalized rich-club coefficient or seeded '
                                                       'degree-preserving randomized normalization on a '
                                                       'simple undirected unweighted graph. Drop loops and '
                                                       'collapse parallel edges. Normalization is a '
                                                       'stochastic reference ratio; swap failure is '
                                                       'reported, never replaced.',
                                        'topic': 'rich_club_coefficient'},
              'small-world-coefficients': {'title': 'Small-world coefficients',
                                           'description': 'Seeded NetworkX sigma or omega small-world '
                                                          'coefficients using random/lattice reference '
                                                          'rewiring. Requires a connected simple undirected '
                                                          'graph with at least four vertices. Drop loops, '
                                                          'collapse parallel edges and ignore weights. '
                                                          'Statistical approximation; undefined nonfinite '
                                                          'results are null.',
                                           'topic': 'small_world_coefficients'},
              'bipartite-measures': {'title': 'Bipartite clustering, redundancy and structure',
                                     'description': 'Latapy or Robins-Alexander clustering, node redundancy, '
                                                    'spectral bipartivity or maximal extendability on simple '
                                                    'undirected topology. Drop loops and merge parallel '
                                                    'edges. Spectral bipartivity accepts nonbipartite graphs '
                                                    'and uses a matrix exponential. Other modes require '
                                                    'bipartite input. Extendability requires a perfect '
                                                    'matching and a strongly connected residual graph. '
                                                    'Redundancy is null below degree two.',
                                     'topic': 'bipartite_measures'}}}

TOPICS = {'graph_record_queries': {'title': 'Canonical graph record queries',
                          'description': 'Look up, filter and summarize stored vertex and edge records, '
                                         'query bounded paths, or extract selected graph records. '
                                         'query-paths returns all hop-shortest or all vertex-simple '
                                         'source-to-target paths up to a hop limit over filtered records; '
                                         'bounded-paths-cycles in paths enumerates directed simple paths or '
                                         'cycles, with optional chronological ordering. query-subgraph '
                                         'extracts vertex-induced, edge-induced or filtered-neighborhood '
                                         'records; induced-subgraph in preparation extracts an induced graph '
                                         'on selected vertices or an ego neighborhood around seeds.'},
 'breadth_first_search': {'title': 'Breadth-First Search and Unweighted Shortest Paths',
                          'description': 'Compute minimum hop distances and optional predecessor paths from '
                                         'one or more source vertices.'},
 'single_source_shortest_paths': {'title': 'Weighted Single-Source Shortest Paths',
                                  'description': 'Compute minimum path-weight sums from one source to every '
                                                 'vertex in a graph with nonnegative edge weights.'},
 'many_source_shortest_paths': {'title': 'Many-Source and All-Pairs Shortest Distances',
                                'description': 'Compute a matrix of minimum path-weight sums for selected '
                                               'origins and destinations, including all-pairs queries.'},
 'widest_paths': {'title': 'Single-Source Widest Paths',
                  'description': 'For each vertex v, maximize the minimum edge capacity along a directed '
                                 'path from a designated source to v.'},
 'temporal_fastest_paths': {'title': 'Temporal Fastest and Earliest-Arrival Paths',
                            'description': 'Find time-respecting journeys minimizing elapsed duration or '
                                           'arrival time in a directed temporal graph.'},
 'top_k_critical_paths_dag': {'title': 'Top-k Critical Paths in DAGs',
                              'description': 'Return up to k distinct source-to-sink paths of greatest total '
                                             'edge delay in a directed acyclic graph.'},
 'hop_constrained_cycle_path_enumeration': {'title': 'Hop-Constrained Simple Path and Cycle Enumeration',
                                            'description': 'Given a directed graph and a hop bound k, '
                                                           'enumerate every simple (vertex-disjoint except '
                                                           'endpoints) s-t path with at most k edges, or '
                                                           'every simple cycle through a given vertex or '
                                                           'edge with at most k edges. bounded-paths-cycles '
                                                           'enumerates directed simple paths or cycles, with '
                                                           'optional chronological ordering. query-paths in '
                                                           'records also enumerates all hop-shortest or all '
                                                           'vertex-simple paths between endpoints over '
                                                           'filtered records; the distinction is the '
                                                           'requested path-analysis or record-query profile, '
                                                           'not whether enumeration is exhaustive.'},
 'transitive_closure_reachability': {'title': 'Transitive Closure and Reachability Indexing',
                                     'description': 'Given a directed graph, determine for queried vertex '
                                                    'pairs whether the target is reachable from the source '
                                                    'via a directed path, and optionally materialize or '
                                                    'index full reachability to answer many such queries '
                                                    'efficiently.'},
 'topological_sort': {'title': 'Topological Sorting and DAG Levels',
                      'description': 'Determine whether a directed graph is acyclic and return a valid '
                                     'topological vertex order and optional dependency levels.'},
 'connected_components': {'title': 'Connected Components (Weakly and Strongly Connected)',
                          'description': 'Partition all vertices into maximal groups such that every pair of '
                                         'vertices within a group is connected according to a declared '
                                         'connectivity definition: weak (undirected) connectivity, or strong '
                                         '(directed, mutual-reachability) connectivity.'},
 'biconnected_components': {'title': 'Biconnected Components, Articulation Points and Bridges',
                            'description': 'Compute vertex-biconnected blocks of a simple undirected graph, '
                                           'plus vertices and edges whose removal increases component '
                                           'count.'},
 'max_flow_min_cut': {'title': 'Maximum Flow and Minimum s-t Cut',
                      'description': 'Given a capacitated graph and distinct source and sink vertices, '
                                     'compute a maximum feasible flow and a minimum-capacity separating cut. '
                                     'With optional vertex capacities, the cut can contain both original '
                                     'edges and capacity-limited vertices.'},
 'spanning_tree_forest': {'title': 'Minimum and Maximum Spanning Trees and Forests',
                          'description': 'Select an acyclic spanning subgraph minimizing or maximizing total '
                                         'edge weight independently within each connected component.'},
 'group_steiner_tree': {'title': 'Group Steiner Tree',
                        'description': 'Given an edge-weighted graph and a collection of potentially '
                                       'overlapping vertex groups, find a minimum-weight connected subtree '
                                       'that includes at least one vertex from every group.'},
 'maximal_clique_enumeration': {'title': 'Maximal Clique Enumeration',
                                'description': 'Given an undirected graph, enumerate every vertex set that '
                                               'forms a clique and is not a proper subset of another '
                                               'clique.'},
 'maximum_clique': {'title': 'Maximum Clique',
                    'description': 'Given an undirected graph, find a clique with the largest possible '
                                   'number of vertices.'},
 'k_clique_counting_enumeration': {'title': 'k-Clique Counting and Enumeration',
                                   'description': 'Given an undirected graph and integer k, count or '
                                                  'enumerate every complete vertex set containing exactly k '
                                                  'vertices.'},
 'maximal_biclique_enumeration': {'title': 'Maximal Biclique Enumeration',
                                  'description': 'Given a bipartite graph, enumerate complete bipartite '
                                                 'subgraphs that cannot be extended by adding a vertex to '
                                                 'either side.'},
 'quasi_clique_mining': {'title': 'Quasi-Clique Mining',
                         'description': 'Find vertex subsets whose induced subgraphs satisfy a minimum '
                                        'internal-degree fraction, allowing dense groups that are not '
                                        'complete cliques.'},
 'densest_subgraph': {'title': 'Densest Subgraph',
                      'description': 'Find a nonempty vertex subset maximizing its induced k-clique count '
                                     'divided by the number of selected vertices. Clique order k=2 gives '
                                     'ordinary edge density; the k=2 weighted variant uses total induced '
                                     'edge weight. Clique order does not constrain result cardinality.'},
 'densest_k_subgraph': {'title': 'Densest k-Subgraph',
                        'description': 'Given an undirected graph and integer k, find exactly k vertices '
                                       'maximizing the total value of edges induced by those vertices.'},
 'k_core_decomposition': {'title': 'k-Core Decomposition',
                          'description': 'Assign every vertex its largest k for which it belongs to the '
                                         'maximal induced subgraph whose vertices all have internal degree '
                                         'at least k.'},
 'k_truss_decomposition': {'title': 'k-Truss Decomposition',
                           'description': 'Assign every edge the largest k for which it belongs to a maximal '
                                          'subgraph where each edge participates in at least k-2 triangles '
                                          'within that subgraph.'},
 'community_detection': {'title': 'Disjoint Community Detection',
                         'description': 'Partition all graph vertices into nonoverlapping communities that '
                                        'maximize a declared within-community quality function.'},
 'seeded_local_community_detection': {'title': 'Seeded Local Community Detection',
                                      'description': 'Find a nontrivial low-conductance vertex subset '
                                                     'containing a specified seed set.'},
 'overlapping_community_detection': {'title': 'Overlapping community detection',
                                     'description': 'Find overlapping groups by exact k-clique percolation '
                                                    'or explicit SNAP BigCLAM affiliation learning. Use an '
                                                    'undirected simple projection, discarding loops, '
                                                    'duplicates and weights. Unassigned vertices are outside '
                                                    'all extracted groups before display filtering.'},
 'balanced_graph_partitioning': {'title': 'Balanced k-Way Graph Partitioning',
                                 'description': 'Given an undirected graph and a target part count k, assign '
                                                'every vertex to exactly one of k parts of approximately '
                                                'equal size so that the total weight of edges crossing '
                                                'between parts is minimized.'},
 'hypergraph_partitioning': {'title': 'Balanced Hypergraph Partitioning',
                             'description': 'Partition vertices of a weighted hypergraph into balanced parts '
                                            'while minimizing a declared hyperedge cut objective.'},
 'signed_network_structural_balance': {'title': 'Signed Network Structural Balance and Frustration '
                                                'Minimization',
                                       'description': 'Given a graph whose edges are each labeled positive '
                                                      'or negative, determine whether it is structurally '
                                                      'balanced (partitionable into two factions so every '
                                                      'positive edge stays within a faction and every '
                                                      'negative edge crosses factions), and when it is not, '
                                                      'find a two-faction assignment minimizing the total '
                                                      'weight of frustrated edges.'},
 'centrality_influential_node_mining': {'title': 'Centrality and Influential-Node Mining',
                                        'description': 'Compute a declared centrality score for graph '
                                                       'vertices and rank the most structurally influential '
                                                       'vertices under that definition.'},
 'personalized_pagerank_rwr': {'title': 'Personalized PageRank and Random Walk with Restart',
                               'description': "Given one or more seed vertices, compute each vertex's "
                                              'steady-state visitation probability under a random walk that '
                                              'restarts to the seed distribution with fixed probability, and '
                                              'rank vertices by that score relative to the seeds.'},
 'influence_maximization': {'title': 'Influence Maximization under Diffusion Models',
                            'description': 'Given a directed graph with edge-level influence probabilities '
                                           'and a declared stochastic diffusion model, select a seed set of '
                                           'a given size that maximizes the expected number of vertices '
                                           'eventually activated.'},
 'simrank_vertex_similarity': {'title': 'SimRank and General Vertex-to-Vertex Structural Similarity',
                               'description': 'Compute a pairwise structural similarity score between '
                                              'vertices based on the recursive principle that two vertices '
                                              'are similar to the extent their in-neighbors (or neighbors) '
                                              'are similar, for a single source vertex, a query pair, or '
                                              'top-k over all vertices.'},
 'link_prediction': {'title': 'Link Prediction',
                     'description': 'Score and rank currently unconnected vertex pairs according to a '
                                    'declared structural link-prediction measure.'},
 'graph_edit_distance_mcs': {'title': 'Graph Edit Distance and Maximum Common Subgraph',
                             'description': 'Given two graphs, compute either the minimum total cost of '
                                            'vertex/edge insertions, deletions, and substitutions '
                                            'transforming one graph into the other (graph edit distance), or '
                                            'a largest common induced or non-induced subgraph shared by both '
                                            '(maximum common subgraph).'},
 'network_alignment': {'title': 'Pairwise Network Alignment',
                       'description': 'Given two graphs and optional vertex-similarity priors, find a vertex '
                                      'mapping between them that maximizes conserved topology (and prior '
                                      'similarity, when supplied), either as a global one-to-one mapping or '
                                      'a local many-to-one set of high-scoring alignments.'},
 'triangle_counting_listing': {'title': 'Triangle Counting and Listing',
                               'description': 'Count all unordered triples of vertices connected by all '
                                              'three possible edges and optionally list the triples or their '
                                              'per-vertex and per-edge participation counts.'},
 'butterfly_counting_bipartite': {'title': 'Butterfly Counting and (alpha,beta)-Core Decomposition on '
                                           'Bipartite Graphs',
                                  'description': 'Given a bipartite graph, count butterflies (complete 2x2 '
                                                 'bicliques) globally and per vertex/edge, and optionally '
                                                 'compute maximal vertex sets satisfying separate left/right '
                                                 'thresholds. core_measure explicitly distinguishes '
                                                 'conventional degree-based (alpha,beta)-cores from the '
                                                 'butterfly-participation variant.'},
 'graphlet_counting': {'title': 'Graphlet Counting',
                       'description': 'Classify and count small connected induced subgraphs by their '
                                      'unlabeled isomorphism class, optionally including per-vertex orbit '
                                      'participation.'},
 'graph_motif_counting': {'title': 'Graph Motif Counting',
                          'description': 'Count occurrences of one or more supplied small structural '
                                         'patterns in a directed or undirected graph.'},
 'temporal_motif_mining': {'title': 'Temporal Motif Mining',
                           'description': 'Count occurrences of a small ordered edge pattern whose matched '
                                          'events occur in the required order within a bounded time window.'},
 'subgraph_isomorphism': {'title': 'Subgraph Isomorphism and Pattern Matching',
                          'description': 'Find injective mappings from the vertices of a query graph to a '
                                         'data graph that preserve required edges, direction, and requested '
                                         'attribute predicates.'},
 'frequent_subgraph_mining': {'title': 'Frequent Subgraph Mining',
                              'description': 'Given a collection of graphs, discover unique subgraph '
                                             'patterns appearing in at least a specified fraction of the '
                                             'collection.'},
 'single_graph_frequent_subgraph_mining': {'title': 'Frequent Subgraphs in One Labeled Graph',
                                           'description': 'Enumerate or count connected labeled patterns '
                                                          'meeting a declared minimum-image-support '
                                                          'threshold in one labeled host graph.'},
 'bipartite_matching_assignment': {'title': 'Bipartite Matching and Linear Assignment',
                                   'description': 'Given a bipartite graph, find a matching (a set of edges '
                                                  'with no shared endpoints) that is optimal under a '
                                                  'declared objective: maximum cardinality, maximum total '
                                                  'weight, or minimum total cost.'},
 'general_graph_weighted_matching': {'title': 'General-Graph Weighted Matching',
                                     'description': 'Find a matching of high total nonnegative edge weight '
                                                    'in an undirected graph without a bipartiteness '
                                                    'assumption.'},
 'maximal_independent_set': {'title': 'Maximal Independent Set',
                             'description': 'Find one independent vertex set that cannot be enlarged by '
                                            'adding any remaining vertex.'},
 'maximum_independent_set': {'title': 'Maximum Independent Set',
                             'description': 'Find an independent vertex set of maximum cardinality in a '
                                            'simple undirected graph.'},
 'minimum_vertex_cover': {'title': 'Minimum Vertex Cover',
                          'description': 'Find a smallest set of vertices touching every edge, or decide '
                                         'whether a cover of size at most k exists.'},
 'vertex_coloring': {'title': 'Vertex Coloring',
                     'description': 'Assign colors so vertices within a declared graph distance receive '
                                    'different colors.'},
 'entity_resolution_blocking': {'title': 'Graph-Based Entity Resolution and Rule-Based Blocking',
                                'description': 'Given a collection of candidate entity records and one or '
                                               'more declared blocking rules over record attributes, '
                                               'generate the reduced set of candidate record pairs worth '
                                               'comparing, and optionally confirm matches and merge them '
                                               'into resolved-entity clusters.'},
 'graph_coarsening': {'title': 'Graph Coarsening and Quotient Construction',
                      'description': 'Map every vertex to a nonempty coarse cluster and construct the '
                                     'weighted quotient graph with declared edge and feature aggregation.'},
 'induced_subgraph_ego_extraction': {'title': 'Induced Subgraph and Ego-Network Extraction',
                                     'description': 'Extract the graph induced by an explicit vertex set or '
                                                    'by vertices within a hop radius of declared seeds. '
                                                    'induced-subgraph extracts an induced graph on selected '
                                                    'vertices or an ego neighborhood around seeds. '
                                                    'query-subgraph in records also supports vertex-induced, '
                                                    'edge-induced and filtered-neighborhood extraction with '
                                                    'record selectors.'},
 'knn_graph_construction': {'title': 'k-Nearest-Neighbor Graph Construction',
                            'description': 'Construct a graph connecting each feature vector to its k '
                                           'nearest distinct input vectors under a declared distance '
                                           'metric.'},
 'spectral_graph_sparsification': {'title': 'Spectral Graph Sparsification',
                                   'description': 'Construct a sparse reweighted subgraph approximating the '
                                                  'quadratic form of a weighted undirected graph Laplacian.'},
 'neighborhood_sampling': {'title': 'Neighborhood Sampling',
                           'description': 'Sample multihop neighborhoods around seed vertices using declared '
                                          'fanouts and neighbor-selection probabilities.'},
 'random_walk_generation': {'title': 'Graph Random-Walk Generation',
                            'description': 'Generate vertex sequences sampled from a declared graph '
                                           'transition process.'},
 'graph_layout_force_directed': {'title': 'Force-Directed Graph Layout',
                                 'description': 'Given a graph, compute a position for every vertex in 2 or '
                                                '3 dimensions under a declared force model, so that '
                                                'connected vertices are pulled together and all vertices '
                                                'repel each other, producing a drawing that visually reveals '
                                                'clusters and hubs.'},
 'graph_laplacian_eigenpairs': {'title': 'Graph Laplacian Eigenpairs',
                                'description': 'Compute selected eigenpairs of the combinatorial or '
                                               'symmetric normalized Laplacian of a nonnegative undirected '
                                               'graph.'},
 'graph_signal_denoising': {'title': 'Graph Signal Denoising and Trend Filtering',
                            'description': 'Estimate a vertex signal from noisy observations using a '
                                           'declared graph-difference regularizer.'},
 'persistent_homology': {'title': 'Flag-Complex Persistent Homology',
                         'description': 'Compute persistence intervals over a declared prime field for the '
                                        'flag-complex filtration induced by nonnegative undirected edge '
                                        'filtration values.'},
 'graph_anomaly_detection': {'title': 'Graph Anomaly Detection',
                             'description': 'Rank graph entities by how strongly their declared structural '
                                            'or temporal features deviate from a specified normality '
                                            'reference.'},
 'null_model_significance_testing': {'title': 'Null-Model Significance Testing via Degree-Preserving Graph '
                                              'Randomization',
                                     'description': 'Given an observed graph and a declared structural '
                                                    "statistic, determine how unusual the statistic's "
                                                    'observed value is by comparing it against its '
                                                    'distribution over an ensemble of randomized graphs '
                                                    'sampled from a declared null model, typically one '
                                                    'preserving the degree sequence.'},
 'node_classification_regression': {'title': 'Node Classification and Regression',
                                    'description': 'Train or apply a graph model to predict categorical '
                                                   'labels or numerical targets for specified vertices.'},
 'graph_classification_regression': {'title': 'Graph Classification and Regression',
                                     'description': 'Predict one categorical label or numerical target for '
                                                    'each graph in a collection.'},
 'hypergraph_node_learning': {'title': 'Hypergraph Node Classification and Regression',
                              'description': 'Train or evaluate a declared hypergraph neural model to '
                                             'predict vertex labels or targets while preserving hyperedge '
                                             'incidence.'},
 'graph_condensation': {'title': 'Learned Graph Condensation',
                        'description': 'Learn a smaller synthetic attributed graph whose supervised training '
                                       'utility approximates that of the original training graph.'},
 'graph_based_geolocation': {'title': 'Graph-Based Geolocation',
                             'description': 'Infer geographic coordinates for unlocated vertices using '
                                            'declared graph propagation or supervised graph-learning '
                                            'models.'},
 'node_embedding': {'title': 'Node Embedding',
                    'description': 'Learn a vector for every vertex under a declared graph '
                                   'representation-learning objective.'},
 'knowledge_graph_embedding': {'title': 'Knowledge-Graph Embedding',
                               'description': 'Learn entity and relation representations from typed directed '
                                              'triples for relational link prediction.'},
 'hits_hubs_authorities': {'title': 'HITS Hubs and Authorities',
                           'description': 'Compute mutually reinforcing hub and authority scores on graph '
                                          'topology, returning both complete vertex score vectors.'},
 'eccentricity_diameter_radius': {'title': 'Eccentricity, Diameter, Radius, Center and Periphery',
                                  'description': 'Compute the maximum finite hop distance from each vertex, '
                                                 'the extrema of these eccentricities, and all vertices '
                                                 'attaining them.'},
 'local_clustering_coefficient': {'title': 'Local Clustering Coefficient and Transitivity',
                                  'description': 'Measure the fraction of adjacent neighbor pairs around '
                                                 'each vertex, their mean over all vertices, and global '
                                                 'transitivity.'},
 'maximal_k_plex_counting': {'title': 'Maximal k-plex counting',
                             'description': 'Count inclusion-maximal sets S with internal degree at least '
                                            '|S|-k at every vertex. Undirected simple projection, loops '
                                            'dropped, parallel edges collapsed and weights ignored. Count '
                                            'only; 2<=k<=8 and minimum_size>=2*k-1. Upstream GPU search '
                                            'includes exact CPU fallback. A maximal-set antichain bound must '
                                            'fit the upstream 64-bit counter.'},
 'edge_betweenness_centrality': {'title': 'Edge betweenness centrality',
                                 'description': 'Exact Brandes edge betweenness on a directed or undirected '
                                                'simple graph. Drop loops, collapse parallel edges with '
                                                'minimum positive length; return original typed endpoint '
                                                'IDs. Weighted normalization follows NetworkX; no sampling.'},
 'current_flow_centrality': {'title': 'Current-flow centrality',
                             'description': 'Exact numerical current-flow betweenness or closeness on a '
                                            'connected simple undirected graph with positive conductances. '
                                            'Drop loops and sum parallel conductances; restore typed vertex '
                                            'IDs. Reject disconnected inputs.'},
 'structural_holes': {'title': 'Structural holes',
                      'description': 'Burt constraint and effective size on a simple graph. Preserve '
                                     'direction, drop loops and sum parallel nonnegative strengths. '
                                     'Undefined isolate scores are null; typed IDs are preserved.'},
 'subgraph_centrality': {'title': 'Subgraph centrality and Estrada index',
                         'description': 'Compute diagonal entries of exp(A), the Estrada trace, or pair '
                                        'communicability on a simple undirected unweighted graph. Drop loops '
                                        'and collapse parallel edges. Numerical matrix exponential, with '
                                        'restored typed IDs.'},
 'average_path_length_efficiency': {'title': 'Average path length and efficiency',
                                    'description': 'Exact unweighted average shortest path, global or local '
                                                   'efficiency, or Wiener index. Drop loops and collapse '
                                                   'parallel edges. Average path length requires connected '
                                                   'input (strongly connected if directed); efficiencies '
                                                   'require undirected input. Unreachable Wiener pairs '
                                                   'return null, and empty/singleton average path length is '
                                                   'zero.'},
 'degree_assortativity_distribution': {'title': 'Degree distribution and assortativity',
                                       'description': 'Exact degree histogram, degree assortativity, mixing '
                                                      'matrix, or s-metric on simple unweighted topology. '
                                                      'Preserve direction, drop loops and collapse parallel '
                                                      'edges. Directed assortativity uses source out-degree '
                                                      'and target in-degree. Undefined correlation is null; '
                                                      'histogram includes zero-degree vertices.'},
 'reciprocity': {'title': 'Directed reciprocity',
                 'description': 'Exact fraction of directed arcs whose reverse exists, globally or per '
                                'vertex. Requires directed input; drop loops, collapse parallel edges and '
                                'ignore weights. Empty global denominator and isolated vertex values are '
                                'null; restore typed IDs.'},
 'rich_club_coefficient': {'title': 'Rich-club coefficient',
                           'description': 'Exact unnormalized rich-club coefficient or seeded '
                                          'degree-preserving randomized normalization on a simple undirected '
                                          'unweighted graph. Drop loops and collapse parallel edges. '
                                          'Normalization is a stochastic reference ratio; swap failure is '
                                          'reported, never replaced.'},
 'small_world_coefficients': {'title': 'Small-world coefficients',
                              'description': 'Seeded NetworkX sigma or omega small-world coefficients using '
                                             'random/lattice reference rewiring. Requires a connected simple '
                                             'undirected graph with at least four vertices. Drop loops, '
                                             'collapse parallel edges and ignore weights. Statistical '
                                             'approximation; undefined nonfinite results are null.'},
 'bipartite_measures': {'title': 'Bipartite clustering, redundancy and structure',
                        'description': 'Latapy or Robins-Alexander clustering, node redundancy, spectral '
                                       'bipartivity or maximal extendability on simple undirected topology. '
                                       'Drop loops and merge parallel edges. Spectral bipartivity accepts '
                                       'nonbipartite graphs and uses a matrix exponential. Other modes '
                                       'require bipartite input. Extendability requires a perfect matching '
                                       'and a strongly connected residual graph. Redundancy is null below '
                                       'degree two.'},
 'planarity': {'title': 'Planarity and planar embedding',
               'description': 'Exact Left-Right planarity testing on the simple undirected projection. Drop '
                              'loops, collapse reciprocal/parallel edges and ignore weights. Return a '
                              'clockwise neighbor embedding when planar or a Kuratowski counterexample when '
                              'requested. Preserve typed vertex IDs.'},
 'treewidth_tree_decomposition': {'title': 'Tree decomposition and chordality',
                                  'description': 'Compute a tree decomposition of a simple undirected graph '
                                                 'or test chordality. NetworkX supports minimum fill, '
                                                 'minimum degree and exact chordal recognition. FlowCutter '
                                                 'supports one partition round, minimum degree or minimum '
                                                 'shortcut. Drop loops, collapse parallel edges and ignore '
                                                 'weights. Width is an upper bound. Bags restore typed IDs '
                                                 'and tree edges address bag indices.'},
 'cycle_basis_girth': {'title': 'Cycle basis and girth',
                       'description': 'Exact cycle basis, minimum unweighted cycle basis, girth, or '
                                      'chordless cycles of a simple undirected graph. Drop loops, collapse '
                                      'parallel edges and ignore weights. Basis rows are vertex sets; '
                                      'chordless rows preserve cyclic order. Acyclic girth is null. Restore '
                                      'typed IDs.'},
 'degree_sequence_realizability': {'title': 'Degree sequence realizability',
                                   'description': 'Exact graphical-sequence recognition by Erdos-Gallai or '
                                                  'Havel-Hakimi. The degrees parameter is the requested '
                                                  'nonnegative integer sequence; canonical graph topology is '
                                                  'unused. Empty sequence is graphical. No graph realization '
                                                  'is constructed.'},
 'graph_class_recognition': {'title': 'Graph class recognition',
                             'description': 'Recognize regular, strongly regular, distance regular, '
                                            'threshold, asteroidal-triple-free or perfect graphs, or test '
                                            'whether a spanning k-regular subgraph exists. Drop loops, merge '
                                            'parallel edges and ignore weights. Perfect graph recognition '
                                            'can take exponential time. A successful k-factor test returns '
                                            'original edge IDs.'},
 'graph_polynomials': {'title': 'Chromatic and Tutte polynomials',
                       'description': 'Exact symbolic chromatic or Tutte polynomial of simple undirected '
                                      'topology. Drop loops and collapse parallel edges before evaluation; '
                                      'weights are ignored. Return a SymPy polynomial expression with '
                                      'integer coefficient terms. Exponential computation; empty graph has '
                                      'polynomial one.'},
 'disjoint_paths': {'title': 'Disjoint paths',
                    'description': 'Exact maximum collection of internally vertex-disjoint or edge-disjoint '
                                   'source-to-target paths in simple unweighted directed or undirected '
                                   'topology. Drop loops, collapse parallel edges, preserve path order and '
                                   'typed IDs. Distinct existing endpoints are required.'},
 'global_min_cut': {'title': 'Global minimum cuts',
                    'description': 'Exact Stoer-Wagner global minimum weighted edge cut, or all '
                                   'minimum-cardinality vertex cuts. Requires connected simple undirected '
                                   'input with at least two vertices. Drop loops; sum nonnegative parallel '
                                   'capacities for edge cuts. Vertex cuts ignore weights; complete graphs '
                                   'have connectivity n-1 and no separating sets. Return typed vertex '
                                   'groups; these are distinct explicit objectives.'},
 'gomory_hu_tree': {'title': 'Gomory-Hu cut tree',
                    'description': 'Exact Gomory-Hu tree encoding pairwise minimum cuts in an undirected '
                                   'nonnegative-capacity graph. Drop loops and sum parallel edge weights, '
                                   'using unit capacity when absent. Preserve all typed IDs; empty input is '
                                   'unsupported. Tree edge weights are pairwise cut values.'},
 'k_edge_vertex_connected_components': {'title': 'Higher-order connected components',
                                        'description': 'Exact k-edge components or Moody-White hierarchy of '
                                                       'k-vertex components of simple undirected unweighted '
                                                       'topology. Drop loops and collapse parallel edges. '
                                                       'Vertex components can overlap; return k-tagged '
                                                       'groups with typed IDs. The hierarchy mode returns '
                                                       'all levels; k selects edge connectivity.'},
 'edge_augmentation': {'title': 'Edge-connectivity augmentation',
                       'description': 'Find an unweighted augmentation to reach k-edge connectivity on '
                                      'simple undirected topology. Drop loops and collapse parallel edges. '
                                      'NetworkX is optimal for k=1 or k=2 and approximate for larger k; '
                                      'returned added pairs use existing typed IDs and are independently '
                                      'checked for k-edge connectivity.'},
 'graph_spanners': {'title': 'Graph spanner',
                    'description': 'Seeded Baswana-Sen stretch spanner of simple undirected topology with '
                                   'nonnegative edge lengths. Drop loops and keep minimum parallel length. '
                                   'Return an original-vertex subgraph; stretch is a distance guarantee and '
                                   'edge sparsity is randomized, without a minimum-edge optimum claim.'},
 'min_spanning_arborescence': {'title': 'Minimum spanning arborescence',
                               'description': 'Exact Edmonds minimum or maximum spanning arborescence of a '
                                              'directed weighted graph. Drop loops, keep minimum or maximum '
                                              'parallel edge weight for the selected objective, and allow '
                                              'negative weights. The root is selected by the solver; no '
                                              'fixed-root claim. Reject infeasible inputs; preserve typed '
                                              'IDs.'},
 'spanning_tree_count': {'title': 'Spanning tree count',
                         'description': 'Matrix-tree theorem count on simple unweighted undirected topology, '
                                        'or rooted out-arborescences of directed topology. Drop loops and '
                                        'collapse parallel edges; directed input requires a root. The '
                                        'determinant is numerical, returned as a finite float without '
                                        'rounding or an arbitrary-precision count claim.'},
 'min_cost_flow': {'title': 'Minimum-cost flow',
                   'description': 'Exact integer network-simplex minimum-cost flow on directed simple '
                                  'topology. Canonical edge weight is integral cost; attributes.capacity is '
                                  'a nonnegative integer (default one). Vertex demand rows cover all '
                                  'vertices and sum to zero. Drop loops, reject parallel arcs, preserve '
                                  'typed IDs, and report infeasibility explicitly.'},
 'causal_dag_queries': {'title': 'Causal DAG queries',
                        'description': 'Exact d-separation, unshielded collider (v-structure) enumeration, '
                                       'or moral graph on a directed acyclic graph. Drop loops, collapse '
                                       'parallel arcs and ignore weights. D-separation uses disjoint '
                                       'x/y/conditioned vertex sets. Return typed original IDs; no '
                                       'causal-effect estimation is implied.'},
 'dag_layering': {'title': 'DAG generations and antichains',
                  'description': 'Exact topological generations or all antichains of a directed acyclic '
                                 'graph. Drop loops, collapse parallel arcs and ignore weights. Generations '
                                 'partition vertices by earliest admissible layer; antichains include the '
                                 'empty set and can be exponentially numerous. Restore typed IDs.'},
 'dominator_tree': {'title': 'Dominator tree',
                    'description': 'Exact immediate dominators from the NetworkX Cooper-Harvey-Kennedy '
                                   'algorithm on directed unweighted topology. Drop loops and collapse '
                                   'parallel arcs. The start dominates itself; unreachable vertices have '
                                   'null immediate dominators. Restore every typed vertex ID.'},
 'eulerian_path': {'title': 'Eulerian path and eulerization',
                   'description': 'Exact Hierholzer Eulerian path/circuit or undirected unweighted '
                                  'eulerization. Drop loops, collapse parallel input edges and ignore '
                                  'weights. Path/circuit requires the upstream Eulerian connectivity and '
                                  'degree conditions. Eulerization duplicates existing edges using '
                                  'minimum-cardinality augmentation, returning a multigraph with typed IDs.'},
 'hamiltonian_path': {'title': 'Tournament Hamiltonian path',
                      'description': 'Exact Hamiltonian path in a directed tournament, where exactly one arc '
                                     'joins every unordered pair. Drop loops and collapse parallel arcs; '
                                     'ignore weights. Reject general graphs rather than claiming a general '
                                     'Hamiltonian solver. Return each original typed vertex exactly once.'},
 'lowest_common_ancestor': {'title': 'Lowest common ancestors',
                            'description': 'Exact pairwise lowest common ancestor on a directed acyclic '
                                           'graph, or Tarjan all-pairs queries on a rooted directed tree. '
                                           'Drop loops, collapse parallel arcs and ignore weights. DAGs can '
                                           'have several valid lowest ancestors; return one representative '
                                           'or null when none exists. Restore typed IDs.'},
 'negative_cycles_min_mean_cycle': {'title': 'Negative-cycle detection',
                                    'description': 'Exact negative-cycle detection anywhere in directed or '
                                                   'undirected weighted topology, with optional '
                                                   'source-reachable witness extraction. Drop loops and '
                                                   'retain minimum parallel length. Weights are converted to '
                                                   'exact binary64 rationals before upstream Bellman-Ford '
                                                   'operations. Minimum-mean-cycle optimization is '
                                                   'unavailable in this NetworkX revision.'},
 'transitive_reduction_condensation': {'title': 'Transitive reduction and condensation',
                                       'description': 'Exact transitive reduction of a DAG, or strongly '
                                                      'connected component condensation of a directed graph. '
                                                      'Drop loops, collapse parallel arcs and ignore '
                                                      'weights. Reduction restores original typed IDs. '
                                                      'Condensation creates component:<index> IDs and '
                                                      'returns a complete original-vertex mapping to them.'},
 'traveling_salesperson': {'title': 'Approximate traveling salesperson',
                           'description': 'Approximate tours on connected undirected nonnegative weighted '
                                          'topology. NetworkX supports Christofides, greedy, simulated '
                                          'annealing and threshold accepting. OR-Tools supports '
                                          'Christofides, 2-opt and guided local search. Drop loops and '
                                          'retain minimum parallel length. Solve the complete shortest-path '
                                          'metric closure and expand its tour to original edges, so repeated '
                                          'original vertices are allowed. No global-optimum claim.'},
 'tree_broadcast': {'title': 'Tree broadcast time and center',
                    'description': 'Exact telephone-model broadcast time and centers on a nonempty simple '
                                   'undirected tree. Drop loops, collapse parallel edges and ignore weights. '
                                   'Each informed vertex informs one neighbor per time unit. Optional source '
                                   "gives that vertex's time; otherwise report the minimum time and all "
                                   'centers with typed IDs.'},
 'group_centrality': {'title': 'Group centrality',
                      'description': 'Exact group closeness, group betweenness, or group degree for a '
                                     'supplied nonempty proper vertex group, or a greedy approximate '
                                     'group-betweenness selection of size k. Preserve direction, drop loops '
                                     'and retain minimum positive parallel path length. Directed closeness '
                                     'uses incoming paths. Restore typed IDs; greedy selection has no '
                                     'optimality certificate.'},
 'other_centralities': {'title': 'Additional centrality measures',
                        'description': 'NetworkX load, information, percolation, Laplacian, second-order, '
                                       'local/global reaching centrality, or pair dispersion. Drop loops and '
                                       'collapse parallel edges; this profile ignores weights. Information '
                                       'and second-order require connected undirected input. Percolation '
                                       'requires states in [0,1] for every vertex. Undefined '
                                       'finite-denominator scores are null; preserve typed IDs.'},
 'citation_disruption_index': {'title': 'Citation disruption index',
                               'description': 'Funk-Owen-Smith CD index for a selected vertex in a directed '
                                              'citation graph, preserving upstream rounding to two decimals. '
                                              'Drop loops, collapse parallel arcs and ignore weights. Every '
                                              'vertex must supply finite numeric attributes.time, and '
                                              'time_delta is positive. Return the rounded score for the '
                                              'requested typed vertex ID; this is a citation-structure '
                                              'statistic, not a causal estimate.'},
 'maximal_matching': {'title': 'Maximal matching',
                      'description': 'Greedy inclusion-maximal matching on simple undirected unweighted '
                                     'topology. Drop loops and collapse parallel edges. Return disjoint '
                                     'endpoint pairs and verify no edge can be added. This is maximal, not '
                                     'maximum-cardinality; typed endpoint IDs are preserved.'},
 'minimum_dominating_set': {'title': 'Approximate minimum dominating set',
                            'description': 'NetworkX greedy weighted dominating-set approximation on simple '
                                           'undirected topology. Drop loops, collapse parallel edges and '
                                           'ignore edge weights. Optional positive vertex weights use '
                                           'complete vertex/value rows. Return a checked dominating set with '
                                           'its cost; no minimum or connected-dominating-set certificate is '
                                           'claimed.'},
 'minimum_edge_cover': {'title': 'Minimum edge cover',
                        'description': 'Exact minimum-cardinality edge cover of simple undirected topology. '
                                       'Drop loops, collapse parallel edges and ignore weights. Reject '
                                       'isolated vertices; empty input has an empty cover. Return original '
                                       'typed endpoint IDs.'},
 'community_quality_metrics': {'title': 'Community quality metrics',
                               'description': 'Modularity, unweighted coverage/performance, or subset '
                                              'conductance and cut size on simple undirected topology. Drop '
                                              'loops; collapse unit edges or sum nonnegative weighted '
                                              'strengths. Partition mode requires disjoint groups covering '
                                              'all vertices; cut mode requires a nonempty proper subset. '
                                              'Edgeless modularity is zero and coverage is null; performance '
                                              'for fewer than two vertices is one. These measure supplied '
                                              'groups and do not optimize a partition.'},
 'graph_voronoi_cells': {'title': 'Graph Voronoi cells',
                         'description': 'Exact nearest-center Voronoi cells by multi-source Dijkstra on '
                                        'directed or undirected nonnegative weighted topology. Drop loops, '
                                        'retain minimum parallel length, require at least one center, and '
                                        'separate unreachable vertices. Ties may choose any closest center; '
                                        'restore original typed IDs.'},
 'maximum_cut': {'title': 'Approximate maximum cut',
                 'description': 'Approximate a maximum-weight cut of an undirected graph. Drop loops, treat '
                                'missing weights as one and sum parallel edges. Keep signed weights and '
                                'isolates. Return both vertex sides with original typed IDs and the '
                                'recomputed crossing weight. The seeded one_exchange method uses the '
                                'selected library’s single-vertex local search. NetworkX also supports '
                                'randomized partitioning and MQLib supports Burer2002 rank-two search. No '
                                'optimality certificate or approximation ratio is supplied.'},
 'graph_generators': {'title': 'Random graph generators',
                      'description': 'Seeded graph generation ignores input topology and creates integer IDs '
                                     '0..n-1. The default erdos_renyi uses independent probability trials. '
                                     'Explicit erdos_renyi_gnm requests exactly gnm_edges distinct nonloop '
                                     'edges, directed or undirected. Use 2..4096 vertices and 0..8192 edges '
                                     'within the simple graph capacity. NetworkX calls gnm_random_graph. '
                                     'GAPBS retains the first distinct nonloop pairs from its bounded '
                                     'uniform stream on power-of-two orders with seed 27491095. '
                                     'Barabasi-Albert and LFR retain their controls. R-MAT draws '
                                     'n*rmat_edge_factor edges on power-of-two orders using four quadrant '
                                     'probabilities. Simple removes loops and duplicates, preserve retains '
                                     'every R-MAT draw. No cross-backend graph identity guarantee.'},
 'line_graph_projection': {'title': 'Line graph and bipartite projection',
                           'description': 'Exact line graph of simple directed or undirected topology, or '
                                          'weighted shared-neighbor projection of a declared side of an '
                                          'undirected bipartite graph. Drop loops and collapse parallel '
                                          'input edges. Line vertices use synthetic edge:<index> IDs with '
                                          'original endpoint mappings; bipartite projection restores '
                                          'original typed vertex IDs and uses common-neighbor counts as '
                                          'weights.'},
 'negative_edge_sampling': {'title': 'Negative edge sampling',
                            'description': 'Sampling without replacement from missing nonloop pairs on '
                                           'simple directed or undirected topology. The default '
                                           'distribution=uniform is uniform; explicit upstream uses the '
                                           "selected backend's distribution without a uniformity guarantee. "
                                           'Drop loops, collapse parallel edges and ignore weights. Return '
                                           'exactly count pairs with original typed IDs; directed pairs '
                                           'retain orientation. Reject count above the available nonedge '
                                           'count.'},
 'graph_summarization': {'title': 'SNAP aggregation and dedensification',
                         'description': 'NetworkX SNAP aggregation by declared node/edge attributes, or '
                                        'dedensification at a degree threshold. Preserve direction, drop '
                                        'loops, collapse parallel edges and ignore weights. SNAP emits '
                                        'synthetic supernodes plus original-member groups. Dedensification '
                                        'preserves original typed vertices and adds identified compressor '
                                        'nodes. No k-SNAP or learned compression is claimed.'},
 'resistance_distance': {'title': 'Resistance distance and Kemeny constant',
                         'description': 'Numerical effective resistance pairs or Kemeny constant of a '
                                        'connected undirected conductance graph. Drop loops and sum positive '
                                        'parallel conductances, using unit conductance when absent. '
                                        'Resistance uses the Laplacian pseudoinverse; Kemeny uses the '
                                        'weighted random-walk transition spectrum. Restore typed endpoint '
                                        'IDs.'},
 'spectral_embedding': {'title': 'Laplacian spectral embedding',
                        'description': 'NetworkX unnormalized-Laplacian spectral layout of an undirected '
                                       'nonnegative-strength graph. Drop loops and sum parallel strengths; '
                                       'retain isolates. Return the smallest nonconstant eigenvectors '
                                       'centered and rescaled by NetworkX to the requested scale. Repeated '
                                       'eigenvalues permit nonunique rotations/signs; dimensions must be '
                                       'smaller than vertex count.'},
 'graph_isomorphism_canonical_labeling': {'title': 'Compare graphs and compute canonical labels',
                                          'description': 'Exact tree or rooted-tree comparison and explicit '
                                                         'general isomorphism or canonical_labeling through '
                                                         'pinned nauty. Default tree mode preserves '
                                                         'AHU-compatible behavior. Drop loops, collapse '
                                                         'parallel edges, ignore weights and edge labels; '
                                                         'optionally preserve vertex type labels. Canonical '
                                                         'IDs use a backend/version namespace; mappings '
                                                         'preserve original typed IDs.'},
 'graph_reordering': {'title': 'Graph reordering',
                      'description': 'Return a complete vertex permutation and inverse position mapping for '
                                     'a declared reordering heuristic. Reverse Cuthill-McKee uses the simple '
                                     'undirected projection, dropping loops and collapsing reciprocal or '
                                     'parallel edges; weights are ignored. Report before/after adjacency '
                                     'bandwidth without claiming minimum bandwidth or guaranteed '
                                     'improvement. Preserve typed original IDs.'},
 'graph_wavelets': {'title': 'Spectral graph wavelets',
                    'description': 'Spectral Mexican-hat graph-wavelet analysis of a finite scalar signal on '
                                   'an undirected nonnegative-strength graph. Reject loops, sum parallel '
                                   'strengths, use unit strength when absent and retain isolates. Use a full '
                                   'float64 Laplacian eigenbasis with explicit residual and orthogonality '
                                   'checks; combinatorial or symmetric-normalized Laplacian with zero '
                                   'isolated rows. Return each original typed vertex with low-pass and '
                                   'ordered wavelet coefficients, plus filter scales. At least one positive '
                                   'edge is required. Exact spectral method; no Chebyshev approximation or '
                                   'exact-arithmetic claim.'},
 'structural_clustering_scan': {'title': 'Structural similarity clustering',
                                'description': 'SCAN structural-similarity clusters on simple undirected '
                                               'topology. Drop loops and collapse parallel edges; ignore '
                                               'weights. Closed-neighborhood cosine similarity is evaluated '
                                               'in upstream float32. Preserve all original memberships of '
                                               'border vertices, including overlaps. Unassigned vertices are '
                                               'reported without inventing a hub/outlier classification. '
                                               'GBBS profile uses original naive SCAN, not pSCAN.'},
 'low_diameter_decomposition': {'title': 'Low-diameter decomposition',
                                'description': 'Random-shift MPX low-diameter decomposition on simple '
                                               'undirected unweighted topology. Drop loops and collapse '
                                               'parallel edges. Return a complete vertex partition and '
                                               'upstream cluster roots with typed IDs. beta trades cluster '
                                               'diameter against boundary edges; asymptotic randomized '
                                               'bounds are not a certified per-instance diameter or cut '
                                               'guarantee. Upstream fixed default random stream has no '
                                               'public seed control.'},
 'degeneracy_ordering': {'title': 'Degeneracy ordering',
                         'description': 'Return a complete degeneracy-bounded peeling order and its maximum '
                                        'number of later neighbors on a simple undirected graph. Drop loops, '
                                        'collapse parallel edges, ignore weights, and preserve isolated '
                                        'vertices and typed IDs. GBBS uses original Julienne bucket peeling; '
                                        'it is not the CSV-named sequential Matula-Beck implementation. Tied '
                                        'vertices may be emitted in any valid order.'},
 'dynamic_graph_updates': {'title': 'Incrementally update connectivity or centrality',
                           'description': 'Apply an ordered batch of edge insertions/deletions to a simple '
                                          'graph and return the initial state plus every incremental state. '
                                          'Preserve all typed IDs. Connectivity uses original dynamic '
                                          'weak/undirected components; undirected unweighted betweenness '
                                          'supports insertions only and returns unnormalized unordered-pair '
                                          'scores. Drop initial loops and collapse parallel edges; reject '
                                          'ineffective updates and update loops. No dynamic PageRank '
                                          'implementation is claimed.'},
 'effective_diameter': {'title': 'Estimate an effective hop radius',
                        'description': 'Estimate the mean per-vertex hop radius that reaches a requested '
                                       'fraction of vertices on a connected undirected graph. NetworKit uses '
                                       'stochastic ANF sketches without an accuracy certificate. Drop loops, '
                                       'collapse parallel edges and ignore weights.'},
 'graph_kernels': {'title': 'Weisfeiler-Lehman Graph Kernels',
                   'description': 'Weisfeiler-Lehman subtree kernel on a collection of nonempty undirected '
                                  'graphs. Count matching refined vertex labels at the initial labeling and '
                                  'each requested round, then sum their histogram inner products. Use one '
                                  'common initial label or explicit vertex types. Drop loops, collapse '
                                  'parallel edges, ignore weights and retain isolates. Return the complete '
                                  'Gram matrix in original graph order. Optional normalization divides each '
                                  'entry by the square root of its two diagonal entries; no learned model or '
                                  'WL-hash approximation.'},
 'distance_oracle': {'title': 'Indexed shortest-path distance queries',
                     'description': 'Build an original static distance index and answer an ordered batch of '
                                    'unweighted shortest-path queries on undirected topology. Drop loops, '
                                    'collapse parallel edges and ignore weights. Preserve typed source and '
                                    'target IDs; unreachable distance is null and diagonal distance is zero. '
                                    'The index is shared within one request and is not exported. Backend '
                                    'size bounds are explicit.'},
 'salsa': {'title': 'Rank hubs and authorities by SALSA walks',
           'description': 'Compute two stationary score vectors for stochastic approach for link-structure '
                          'analysis (SALSA). Start uniformly over vertices with outgoing links for hubs and '
                          'incoming links for authorities. Preserve directed arcs, expand undirected edges '
                          'in both directions, drop loops, collapse parallel arcs and ignore weights. Return '
                          'all typed IDs and zero for inactive roles. Each vector has unit mass and a '
                          'checked L1 error against its component-wise stationary distribution. Reject '
                          'edgeless input and unconverged results.'},
 'set_cover': {'title': 'Choose sets that cover every element',
               'description': 'Select a small collection of sets covering a nonempty universe. Supply an '
                              'undirected bipartite membership graph with attributes.side equal to left for '
                              'sets and right for elements. Every element needs an incident set. Ignore '
                              'weights, drop loops and collapse duplicate memberships. Return selected set '
                              'IDs, cardinality and a certified multiplicative bound.'},
 'gnn_link_prediction': {'title': 'Predict missing links with a trained graph neural network',
                         'description': 'Train on an undirected graph of positive links and explicit '
                                        'negative pairs. Reject loops and nonunit weights, collapse parallel '
                                        'edges and retain isolates. Score disjoint candidate nonedges in '
                                        'caller order with typed vertex IDs. Scores are learned estimates '
                                        'with no accuracy or convergence guarantee.'},
 'nucleus_decomposition': {'title': 'Find dense groups by peeling cliques',
                           'description': 'Assign a nucleus number to every r-clique using support from '
                                          's-cliques, with 2 ≤ r < s ≤ 5. Use an undirected graph, drop '
                                          'loops, collapse parallel edges and ignore weights. Return initial '
                                          'supports, exact nucleus numbers and connected nuclei at the '
                                          'requested positive threshold or the highest positive level. '
                                          'Preserve typed vertex IDs.'},
 'graph_hac': {'title': 'Cluster vertices by average-linkage graph HAC',
               'description': 'Build a binary hierarchy by approximate average-linkage clustering on a '
                              'connected undirected graph. Use unit ties or edge weights as similarities. '
                              'Drop loops and keep the strongest parallel edge. Missing pairs have '
                              'similarity zero. Return typed leaves and merges in upstream order, with '
                              'realized and best available average similarities. Each merge must achieve at '
                              'least 10/11 of the best available average.'}}
