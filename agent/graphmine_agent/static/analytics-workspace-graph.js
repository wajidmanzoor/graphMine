"use strict";
window.GraphMineWorkspaceGraph = ({node, W, canvas, controls, details, schema = false, onSelect}) => {
  const select = node("select", {"aria-label": schema ? "Schema layout" : "Graph layout"});
  const layouts = [["force", "Spread"], ["circle", "Circular"], ["bipartite", "Bipartite"], ["grid", "Grid"], ["concentric", "Concentric"], ["hierarchical", "Hierarchy"]];
  for (const [value, text] of layouts.filter(([name]) => !schema || ["force", "circle", "hierarchical"].includes(name))) select.append(node("option", {value}, text));
  const fit = node("button", {type: "button", class: "quiet"}, "Fit view");
  const note = node("span", {class: "source-hint", role: "status"});
  controls.append(select, fit, note);
  let cy = null, revision = 0, graph = null;
  if (schema) {
    for (const [title, label, factor] of [["Zoom out", "−", 1 / 1.3], ["Zoom in", "+", 1.3]]) {
      const zoom = node("button", {type: "button", class: "quiet schema-zoom", "aria-label": title}, label);
      zoom.onclick = () => { if (cy) cy.zoom({level: Math.min(cy.maxZoom(), Math.max(cy.minZoom(), cy.zoom() * factor)), renderedPosition: {x: cy.width() / 2, y: cy.height() / 2}}); };
      controls.insertBefore(zoom, fit);
    }
  }
  function choose(element, focus = false) {
    if (!cy) return;
    if (schema) {
      cy.elements().unselect().removeClass("schema-muted schema-connected");
      if (element?.length) {
        const neighborhood = element.isNode() ? element.closedNeighborhood() : element.union(element.connectedNodes());
        cy.elements().not(neighborhood).addClass("schema-muted");
        neighborhood.addClass("schema-connected"); element.select();
        if (focus) {
          cy.fit(neighborhood, 60);
          if (cy.zoom() > 1.35) { cy.zoom(1.35); cy.center(neighborhood); }
          else if (cy.zoom() < .85) { cy.zoom(.85); cy.center(element); }
        }
      }
    }
    if (!element?.length) { onSelect?.(null); return; }
    const value = element.data("original");
    if (onSelect) onSelect({kind: element.isNode() ? "node" : "edge", value});
    else details.replaceChildren(node("strong", {}, value.label || value.type || String(value.id)), node("pre", {}, W.stringify(value.attributes || {}, true)));
  }
  async function arrange() {
    if (!cy) return;
    const current = cy, name = select.value;
    canvas.setAttribute("aria-busy", "true");
    const arranged = () => { if (cy === current && select.value === name) canvas.setAttribute("aria-busy", "false"); };
    note.textContent = "";
    cy.nodes().forEach((n, i) => n.position({x: i % 5 * (schema ? 170 : 110), y: Math.floor(i / 5) * (schema ? 150 : 80)}));
    if (select.value === "bipartite") {
      const colors = new Map(), neighbors = new Map(cy.nodes().map(n => [n.id(), []]));
      for (const edge of cy.edges()) { neighbors.get(edge.source().id()).push(edge.target().id()); neighbors.get(edge.target().id()).push(edge.source().id()); }
      for (const n of cy.nodes()) {
        if (colors.has(n.id())) continue;
        colors.set(n.id(), 0); const queue = [n.id()];
        for (let i = 0; i < queue.length; i++) for (const next of neighbors.get(queue[i])) {
          if (!colors.has(next)) { colors.set(next, 1 - colors.get(queue[i])); queue.push(next); }
          else if (colors.get(next) === colors.get(queue[i])) {
            select.value = "force"; arrange();
            note.textContent = "This graph has an odd cycle; showing Spread instead of Bipartite."; return;
          }
        }
      }
      window.GraphMineLayouts.bipartite(cy, [0, 1].map(side => [...colors].filter(([, color]) => color === side).map(([id]) => id)));
      cy.fit(undefined, 40); arranged(); return;
    }
    try {
      if (["force", "hierarchical"].includes(name)) await window.GraphMineLayoutLibrary();
      if (cy !== current || current.destroyed() || select.value !== name) return;
      const options = window.GraphMineLayouts.options(name, cy);
      if (schema && name === "force") Object.assign(options, {nodeRepulsion: () => 18000, idealEdgeLength: () => 150});
      cy.layout({...options, padding: 40, fit: true, stop: arranged}).run();
    } catch (error) { if (cy === current) { note.textContent = error.message; arranged(); } }
  }
  async function draw(value) {
    const current = ++revision; graph = value; cy?.destroy(); cy = null; canvas.replaceChildren(); details.replaceChildren();
    canvas.setAttribute("aria-busy", value.vertices.length ? "true" : "false");
    if (!value.vertices.length) return;
    await window.GraphMineGraphLibrary();
    if (current !== revision || !canvas.isConnected) return;
    const palette = schema ? ["#dceee3", "#e0eafa", "#f5e5d6", "#ece2f4", "#dbedf0", "#f4e0e6"] : ["#35775c", "#5276a7", "#a66a39", "#82599b", "#39838a", "#ae5f72"], types = [...new Set(value.vertices.map(v => v.type || "Node"))];
    const caption = v => v.label || v.type || String(v.id);
    cy = window.cytoscape({container: canvas, maxZoom: 3, ...(schema ? {minZoom: .12, wheelSensitivity: .2, boxSelectionEnabled: false} : {}), elements: [
      ...value.vertices.map(v => ({data: {id: W.idKey(v.id), label: caption(v), original: v, color: palette[types.indexOf(v.type || "Node") % palette.length]}})),
      ...value.edges.map((e, i) => ({data: {id: `edge:${i}`, source: W.idKey(e.source), target: W.idKey(e.target), label: e.type || "", original: e}}))
    ], style: [
      {selector: "node", style: {label: "data(label)", "background-color": "data(color)", color: "#234638", "font-size": schema ? 14 : 11,
        "text-wrap": "wrap", "text-max-width": schema ? 82 : 240, "text-overflow-wrap": schema ? "anywhere" : "whitespace", "text-valign": schema ? "center" : "bottom", "text-margin-y": schema ? 0 : 6,
        shape: "ellipse", width: schema ? 100 : 28, height: schema ? 100 : 28, ...(schema ? {"border-width": 1.5, "border-color": "#a3bbae", "font-weight": 600} : {})}},
      {selector: "edge", style: {label: schema && value.edges.length > 16 ? "" : "data(label)", "font-size": schema ? 11 : 9, "text-background-color": "#fff", "text-background-opacity": .85, "text-background-padding": schema ? 3 : 2,
        "target-arrow-shape": value.graph.directed ? "triangle" : "none", "curve-style": "bezier", width: 1.5, "line-color": "#a4bdae", "target-arrow-color": "#809f8d"}},
      {selector: ":selected", style: {"border-width": schema ? 4 : 3, "border-color": schema ? "#286449" : "#d89532", "line-color": schema ? "#286449" : "#d89532", "target-arrow-color": schema ? "#286449" : "#d89532"}},
      ...(schema ? [
        {selector: "edge.schema-connected", style: {label: "data(label)", width: 2.5, "line-color": "#527e69", "target-arrow-color": "#527e69"}},
        {selector: ".schema-muted", style: {opacity: .2}},
        {selector: ".schema-search-miss", style: {opacity: .15}},
        {selector: ".schema-search-hit", style: {opacity: 1}}
      ] : [])
    ], layout: {name: "preset"}});
    cy.on("tap", "node, edge", event => choose(event.target));
    if (schema) cy.on("tap", event => { if (event.target === cy) choose(null); });
    if (onSelect) onSelect(null);
    else details.append(node("p", {class: "source-hint"}, "Select a node or edge to inspect its attributes, including generated summaries."));
    requestAnimationFrame(() => { if (current === revision) { cy?.resize(); arrange(); } });
  }
  select.onchange = arrange; fit.onclick = () => cy?.fit(undefined, 40);
  return {draw, resize: () => cy?.resize(), select(kind, id, focus = true) {
    if (cy) choose(kind === "node" ? cy.getElementById(W.idKey(id)) : cy.edges().filter(e => e.data("original").id === id), focus);
  }, highlight(ids) {
    if (!cy) return;
    cy.elements().removeClass("schema-search-miss schema-search-hit");
    if (ids) {
      const matches = cy.nodes().filter(n => ids.has(n.data("original").id));
      const found = matches.union(matches.connectedEdges());
      found.addClass("schema-search-hit"); cy.elements().not(found).addClass("schema-search-miss");
    }
  }, reset() { revision++; cy?.destroy(); cy = null; canvas.replaceChildren(); canvas.setAttribute("aria-busy", "false"); details.replaceChildren(); note.textContent = ""; },
    destroy() { revision++; cy?.destroy(); cy = null; }, label(property) { cy?.nodes().forEach(n => { const v = n.data("original"); n.data("label", String(v.attributes?.[property] ?? v.label ?? v.type ?? v.id)); }); }};
};
