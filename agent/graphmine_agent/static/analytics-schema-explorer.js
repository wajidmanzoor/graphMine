"use strict";
window.GraphMineSchemaExplorer = ({node, W, container, data}) => {
  const entities = [...(data.entities || [])].sort((a, b) => a.label.localeCompare(b.label));
  const byId = new Map(entities.map(entity => [entity.id, entity]));
  const relationships = (data.relationships || []).filter(edge => byId.has(edge.source_entity) && byId.has(edge.target_entity));
  const vertices = entities.map(entity => ({id: entity.id, label: entity.label, type: entity.label, attributes: {properties: entity.properties || []}}));
  const edges = relationships.map(edge => ({id: edge.id, source: edge.source_entity, target: edge.target_entity, type: edge.label, attributes: {properties: edge.properties || []}}));
  const search = node("input", {type: "search", class: "schema-search", placeholder: "Find a node type or attribute…", "aria-label": "Find a node type or attribute"});
  const matches = node("span", {class: "schema-search-count", role: "status"});
  const toolbar = node("div", {class: "schema-search-row"}); toolbar.append(search, matches);
  const types = node("div", {class: "schema-type-list", role: "group", "aria-label": "Node types"});
  const controls = node("div", {class: "workspace-graph-controls schema-graph-controls"});
  const canvas = node("div", {class: "workspace-schema-canvas", role: "img", "aria-label": "Interactive schema diagram. Choose a node type using the buttons above or select a circle."});
  const instructions = node("p", {class: "schema-instructions"}, "Click a circle to explore it. Drag to rearrange · scroll or pinch to zoom.");
  const details = node("section", {id: "schema-inspector", class: "schema-inspector", "aria-label": "Selected schema details"});
  const announcement = node("span", {class: "visually-hidden", role: "status"});
  const buttons = new Map();
  let destroyed = false;

  function pickNode(id) {
    search.value = ""; filter(); preview.select("node", id);
  }
  function nodeButton(id) {
    const label = byId.get(id).label;
    const button = node("button", {type: "button", class: "schema-node-link", "aria-label": `Inspect ${label} node type`}, label);
    button.onclick = () => pickNode(id); return button;
  }
  function show(selection) {
    details.replaceChildren();
    for (const [id, button] of buttons) button.setAttribute("aria-pressed", String(selection?.kind === "node" && selection.value.id === id));
    if (!selection) {
      details.append(node("h3", {}, "Explore a node type"), node("p", {class: "source-hint"}, "Select a circle or a node type above. Its attributes and relationships appear here."));
      announcement.textContent = "No node type selected."; return;
    }
    const {kind, value} = selection, label = value.label || value.type;
    const properties = [...(value.attributes?.properties || [])].sort((a, b) => a.name.localeCompare(b.name));
    const header = node("header", {class: "schema-inspector-heading"}), title = node("div");
    title.append(node("span", {class: "schema-kind"}, kind === "node" ? "Node type" : "Relationship"), node("h3", {}, label));
    header.append(title, node("span", {class: "schema-attribute-count"}, `${properties.length} attribute${properties.length === 1 ? "" : "s"}`));
    details.append(header);
    if (kind === "edge") {
      const endpoints = node("div", {class: "schema-endpoints"});
      endpoints.append(nodeButton(value.source), node("span", {"aria-label": "to"}, "→"), nodeButton(value.target));
      details.append(endpoints);
    }
    const body = node("div", {class: "schema-inspector-body"}), attributes = node("section");
    attributes.append(node("h4", {}, "Attributes"));
    if (properties.length) {
      const list = node("ul", {class: "schema-attributes", "aria-label": `${label} attributes`, tabindex: "0"});
      for (const property of properties) {
        const item = node("li"); item.append(node("code", {}, property.name));
        if (property.type) item.append(node("span", {class: "schema-attribute-type"}, property.type));
        list.append(item);
      }
      attributes.append(list);
    } else attributes.append(node("p", {class: "source-hint"}, "No attributes were reported for this " + (kind === "node" ? "node type." : "relationship.")));
    body.append(attributes);
    if (kind === "node") {
      const connected = relationships.filter(edge => edge.source_entity === value.id || edge.target_entity === value.id);
      const section = node("section"), list = node("ul", {class: "schema-connections", "aria-label": `${label} relationships`, tabindex: "0"});
      section.append(node("h4", {}, `Relationships (${connected.length})`));
      for (const edge of connected) {
        const outgoing = edge.source_entity === value.id;
        const row = node("li"), button = node("button", {type: "button", class: "schema-relationship-link", "aria-label": `Inspect ${edge.label} from ${byId.get(edge.source_entity).label} to ${byId.get(edge.target_entity).label}`}, edge.label);
        button.onclick = () => { search.value = ""; filter(); preview.select("edge", edge.id, false); };
        row.append(button, node("span", {class: "schema-connection-arrow", "aria-label": outgoing ? "to" : "from"}, outgoing ? "→" : "←"), nodeButton(outgoing ? edge.target_entity : edge.source_entity));
        list.append(row);
      }
      if (connected.length) section.append(list);
      else section.append(node("p", {class: "source-hint"}, "No connections were reported for this node type."));
      body.append(section);
    }
    details.append(body);
    announcement.textContent = `${label} selected. ${properties.length} attributes shown below the diagram.`;
  }

  const preview = window.GraphMineWorkspaceGraph({node, W, canvas, controls, details, schema: true, onSelect: show});
  for (const entity of entities) {
    const button = node("button", {type: "button", class: "schema-type-button", "aria-pressed": "false", "aria-controls": "schema-inspector"}, entity.label);
    button.onclick = () => preview.select("node", entity.id);
    buttons.set(entity.id, button); types.append(button);
  }
  function filter() {
    const needle = search.value.trim().toLocaleLowerCase(), found = new Set();
    for (const entity of entities) {
      const match = [entity.label, ...(entity.properties || []).map(p => p.name)].some(text => text.toLocaleLowerCase().includes(needle));
      buttons.get(entity.id).hidden = !match;
      if (match) found.add(entity.id);
    }
    matches.textContent = needle ? found.size ? `${found.size} of ${entities.length} node types` : "No matching node types" : `${entities.length} node types`;
    preview.highlight(needle ? found : null);
  }
  search.oninput = filter;
  search.onkeydown = event => {
    if (event.key === "Enter") { event.preventDefault(); [...buttons.values()].find(button => !button.hidden)?.click(); }
  };
  container.append(toolbar, types, controls, canvas, instructions, details, announcement);
  filter(); show(null);
  if (!entities.length) {
    toolbar.hidden = types.hidden = controls.hidden = instructions.hidden = details.hidden = true;
    canvas.classList.add("schema-empty");
    canvas.append(node("strong", {}, "No node types found"), node("p", {}, "This connection has no schema to explore yet."));
  }
  const observer = new ResizeObserver(() => preview.resize()); observer.observe(canvas);
  return {
    async draw() { if (entities.length && !destroyed) await preview.draw({graph: {directed: true}, vertices, edges}); },
    destroy() { destroyed = true; observer.disconnect(); preview.destroy(); }
  };
};
