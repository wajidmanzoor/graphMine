# Catalog explorer

Choose a family and a formal problem to see its operations. Each operation can have several [backend profiles](../library/backends.md). Counts include optional Python providers and disabled native profiles. The [family guides](taxonomy.md#browse-the-families) explain each problem with examples.

## Browse the catalog

<div id="operations" class="catalog-explorer">
  <div class="catalog-controls">
    <label for="operation-search">Search the catalog</label>
    <input id="operation-search" type="search" placeholder="Problem, operation, or implementation" autocomplete="off">
    <label for="family-select">Family</label>
    <select id="family-select"><option value="">All families</option></select>
    <div class="filter-group" role="group" aria-label="Filter profiles by device">
      <button type="button" data-filter="all" aria-pressed="true">All devices</button>
      <button type="button" data-filter="cpu" aria-pressed="false">CPU</button>
      <button type="button" data-filter="gpu" aria-pressed="false">GPU</button>
    </div>
  </div>
  <nav id="catalog-breadcrumb" aria-label="Catalog path"></nav>
  <p id="catalog-summary" role="status" aria-live="polite">Loading catalog…</p>
  <p id="catalog-error" hidden>Unable to load the catalog. Reload this page or download the JSON below.</p>
  <div id="operation-grid"></div>
  <dialog id="operation-dialog"><button type="button" data-dialog-close class="dialog-close">Close details</button><div id="dialog-content"></div></dialog>
  <p id="copy-toast" role="status" aria-live="polite"></p>
</div>

[Download catalog JSON](../catalog.json){ download="catalog.json" }

A compiled backend still needs compatible inputs and hardware. The application also checks matching validation evidence. Research references are labelled separately and do not imply executable support.

<!-- Generated catalog anchors -->
<div hidden>
<span id="family/records"></span>
<span id="family/paths"></span>
<span id="family/connectivity"></span>
<span id="family/dense"></span>
<span id="family/communities"></span>
<span id="family/importance"></span>
<span id="family/similarity"></span>
<span id="family/motifs"></span>
<span id="family/patterns"></span>
<span id="family/selection"></span>
<span id="family/preparation"></span>
<span id="family/spectral"></span>
<span id="family/statistics"></span>
<span id="family/learning"></span>
<span id="family/structure"></span>
<span id="family/measures"></span>
<span id="problem/graph_record_queries"></span>
<span id="problem/breadth_first_search"></span>
<span id="problem/single_source_shortest_paths"></span>
<span id="problem/many_source_shortest_paths"></span>
<span id="problem/widest_paths"></span>
<span id="problem/temporal_fastest_paths"></span>
<span id="problem/top_k_critical_paths_dag"></span>
<span id="problem/hop_constrained_cycle_path_enumeration"></span>
<span id="problem/transitive_closure_reachability"></span>
<span id="problem/topological_sort"></span>
<span id="problem/connected_components"></span>
<span id="problem/biconnected_components"></span>
<span id="problem/max_flow_min_cut"></span>
<span id="problem/spanning_tree_forest"></span>
<span id="problem/group_steiner_tree"></span>
<span id="problem/maximal_clique_enumeration"></span>
<span id="problem/maximum_clique"></span>
<span id="problem/k_clique_counting_enumeration"></span>
<span id="problem/maximal_biclique_enumeration"></span>
<span id="problem/quasi_clique_mining"></span>
<span id="problem/densest_subgraph"></span>
<span id="problem/densest_k_subgraph"></span>
<span id="problem/k_core_decomposition"></span>
<span id="problem/k_truss_decomposition"></span>
<span id="problem/community_detection"></span>
<span id="problem/seeded_local_community_detection"></span>
<span id="problem/overlapping_community_detection"></span>
<span id="problem/balanced_graph_partitioning"></span>
<span id="problem/hypergraph_partitioning"></span>
<span id="problem/signed_network_structural_balance"></span>
<span id="problem/centrality_influential_node_mining"></span>
<span id="problem/personalized_pagerank_rwr"></span>
<span id="problem/influence_maximization"></span>
<span id="problem/simrank_vertex_similarity"></span>
<span id="problem/link_prediction"></span>
<span id="problem/graph_edit_distance_mcs"></span>
<span id="problem/network_alignment"></span>
<span id="problem/triangle_counting_listing"></span>
<span id="problem/butterfly_counting_bipartite"></span>
<span id="problem/graphlet_counting"></span>
<span id="problem/graph_motif_counting"></span>
<span id="problem/temporal_motif_mining"></span>
<span id="problem/subgraph_isomorphism"></span>
<span id="problem/frequent_subgraph_mining"></span>
<span id="problem/single_graph_frequent_subgraph_mining"></span>
<span id="problem/bipartite_matching_assignment"></span>
<span id="problem/general_graph_weighted_matching"></span>
<span id="problem/maximal_independent_set"></span>
<span id="problem/maximum_independent_set"></span>
<span id="problem/minimum_vertex_cover"></span>
<span id="problem/vertex_coloring"></span>
<span id="problem/entity_resolution_blocking"></span>
<span id="problem/graph_coarsening"></span>
<span id="problem/induced_subgraph_ego_extraction"></span>
<span id="problem/knn_graph_construction"></span>
<span id="problem/spectral_graph_sparsification"></span>
<span id="problem/neighborhood_sampling"></span>
<span id="problem/random_walk_generation"></span>
<span id="problem/graph_layout_force_directed"></span>
<span id="problem/graph_laplacian_eigenpairs"></span>
<span id="problem/graph_signal_denoising"></span>
<span id="problem/persistent_homology"></span>
<span id="problem/graph_anomaly_detection"></span>
<span id="problem/null_model_significance_testing"></span>
<span id="problem/node_classification_regression"></span>
<span id="problem/graph_classification_regression"></span>
<span id="problem/hypergraph_node_learning"></span>
<span id="problem/graph_condensation"></span>
<span id="problem/graph_based_geolocation"></span>
<span id="problem/node_embedding"></span>
<span id="problem/knowledge_graph_embedding"></span>
<span id="problem/hits_hubs_authorities"></span>
<span id="problem/eccentricity_diameter_radius"></span>
<span id="problem/local_clustering_coefficient"></span>
<span id="problem/maximal_k_plex_counting"></span>
<span id="problem/edge_betweenness_centrality"></span>
<span id="problem/current_flow_centrality"></span>
<span id="problem/structural_holes"></span>
<span id="problem/subgraph_centrality"></span>
<span id="problem/average_path_length_efficiency"></span>
<span id="problem/degree_assortativity_distribution"></span>
<span id="problem/reciprocity"></span>
<span id="problem/rich_club_coefficient"></span>
<span id="problem/small_world_coefficients"></span>
<span id="problem/bipartite_measures"></span>
<span id="problem/planarity"></span>
<span id="problem/treewidth_tree_decomposition"></span>
<span id="problem/cycle_basis_girth"></span>
<span id="problem/degree_sequence_realizability"></span>
<span id="problem/graph_class_recognition"></span>
<span id="problem/graph_polynomials"></span>
<span id="problem/disjoint_paths"></span>
<span id="problem/global_min_cut"></span>
<span id="problem/gomory_hu_tree"></span>
<span id="problem/k_edge_vertex_connected_components"></span>
<span id="problem/edge_augmentation"></span>
<span id="problem/graph_spanners"></span>
<span id="problem/min_spanning_arborescence"></span>
<span id="problem/spanning_tree_count"></span>
<span id="problem/min_cost_flow"></span>
<span id="problem/causal_dag_queries"></span>
<span id="problem/dag_layering"></span>
<span id="problem/dominator_tree"></span>
<span id="problem/eulerian_path"></span>
<span id="problem/hamiltonian_path"></span>
<span id="problem/lowest_common_ancestor"></span>
<span id="problem/negative_cycles_min_mean_cycle"></span>
<span id="problem/transitive_reduction_condensation"></span>
<span id="problem/traveling_salesperson"></span>
<span id="problem/tree_broadcast"></span>
<span id="problem/group_centrality"></span>
<span id="problem/other_centralities"></span>
<span id="problem/citation_disruption_index"></span>
<span id="problem/maximal_matching"></span>
<span id="problem/minimum_dominating_set"></span>
<span id="problem/minimum_edge_cover"></span>
<span id="problem/community_quality_metrics"></span>
<span id="problem/graph_voronoi_cells"></span>
<span id="problem/maximum_cut"></span>
<span id="problem/graph_generators"></span>
<span id="problem/line_graph_projection"></span>
<span id="problem/negative_edge_sampling"></span>
<span id="problem/graph_summarization"></span>
<span id="problem/resistance_distance"></span>
<span id="problem/spectral_embedding"></span>
<span id="problem/graph_isomorphism_canonical_labeling"></span>
<span id="problem/graph_reordering"></span>
<span id="problem/graph_wavelets"></span>
<span id="problem/structural_clustering_scan"></span>
<span id="problem/low_diameter_decomposition"></span>
<span id="problem/degeneracy_ordering"></span>
<span id="problem/dynamic_graph_updates"></span>
<span id="problem/effective_diameter"></span>
<span id="problem/graph_kernels"></span>
<span id="problem/distance_oracle"></span>
<span id="problem/salsa"></span>
<span id="problem/set_cover"></span>
<span id="problem/gnn_link_prediction"></span>
<span id="problem/nucleus_decomposition"></span>
<span id="problem/graph_hac"></span>
</div>
