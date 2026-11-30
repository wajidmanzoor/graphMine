/* Load the local renderer only when a graph or workflow diagram is opened. */
"use strict";
// Shared layout settings for input previews, result views, and exports.
window.GraphMineLayouts = {
  options(name, cy) {
    const base = {animate: false, fit: false, randomize: false, nodeDimensionsIncludeLabels: true};
    if (name === "force") return {...base, name: "fcose", quality: "proof", nodeRepulsion: () => 9000, idealEdgeLength: () => 110, numIter: 1000,
      fixedNodeConstraint: cy.nodes().filter(n => n.locked()).map(n => ({nodeId: n.id(), position: n.position()}))};
    if (name === "hierarchical") return {...base, name: "elk", elk: {algorithm: "layered", "elk.direction": "RIGHT", "elk.randomSeed": 0, "elk.spacing.nodeNode": 50}};
    if (name === "radial") return {...base, name: "breadthfirst", circle: true, directed: true};
    if (name === "concentric") return {...base, name, concentric: n => n.data("size") || 28, levelWidth: () => 5, minNodeSpacing: 60};
    return {...base, name, spacingFactor: 1.5};
  },
  bipartite(cy, sides, incremental = false) {
    const assigned = new Set(sides.flat()), height = Math.max(300, cy.height() - 130);
    cy.batch(() => sides.forEach((ids, side) => ids.forEach((id, i) => {
      const n = cy.getElementById(id);
      if (n.length && !n.locked()) n.position({x: side * 280, y: (i - (ids.length - 1) / 2) * Math.min(135, height / Math.max(1, ids.length - 1))});
    })));
    const context = cy.nodes().filter(n => !assigned.has(n.id()));
    context.forEach((n, i) => { if (!n.locked() && !incremental) n.position({x: 140, y: (i - (context.length - 1) / 2) * Math.min(110, height / Math.max(1, context.length - 1))}); });
  }
};
(() => {
  let pending = null, layouts = null;
  window.GraphMineLayoutLibrary = async () => {
    await window.GraphMineGraphLibrary();
    if (window.GraphMineLayoutsReady) return;
    if (!layouts) layouts = new Promise((resolve, reject) => {
      const script = document.createElement("script"); script.src = "/vendor/graph-layouts.min.js";
      script.onload = () => resolve();
      script.onerror = () => { layouts = null; script.remove(); reject(new Error("Graph layouts could not load. Try again.")); };
      document.head.append(script);
    });
    return layouts;
  };
  window.GraphMineGraphLibrary = () => {
    if (window.cytoscape) return Promise.resolve();
    if (pending) return pending;
    pending = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "/vendor/cytoscape.min.js";
      script.onload = () => { if (window.cytoscape) resolve(); else fail(); };
      const fail = () => { pending = null; script.remove(); reject(new Error("The graph renderer could not load. Reopen the result to retry.")); };
      script.onerror = fail;
      document.head.append(script);
    });
    return pending;
  };
})();
