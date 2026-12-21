"use strict";
(() => {
if (!document.querySelector("#operation-grid")) return;
const siteBase = new URL("../", document.currentScript.src);

const state = {
  manifest: null,
  operations: [],
  problems: [],
  families: [],
  family: "",
  problem: "",
  filter: "all",
  query: "",
};
const operationGrid = document.querySelector("#operation-grid");
const catalogSummary = document.querySelector("#catalog-summary");
const catalogError = document.querySelector("#catalog-error");
const operationSearch = document.querySelector("#operation-search");
const operationDialog = document.querySelector("#operation-dialog");
const dialogContent = document.querySelector("#dialog-content");
const copyToast = document.querySelector("#copy-toast");
const familySelect = document.querySelector("#family-select");
const escapeHtml = (value) =>
  String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
const humanize = (value) =>
  String(value)
    .replaceAll("_", " ")
    .replaceAll("-", " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
const displayValue = (value) =>
  typeof value === "object" ? JSON.stringify(value) : String(value);
const contractLink = (topic) =>
  new URL(`problem/contracts/${topic.id}.json`, siteBase).href;
const familyTitle = (family) => family.title;
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
const qualityTitle = (value) =>
  ({
    parameter_dependent: "Quality depends on parameters",
    backend_dependent: "Quality depends on backend",
  })[value] || humanize(value);

function externalLink(url, label) {
  try {
    const parsed = new URL(url);
    if (!["https:", "http:"].includes(parsed.protocol)) return "";
    return `<a href="${escapeHtml(parsed.href)}" target="_blank" rel="noreferrer">${escapeHtml(label)} ↗</a>`;
  } catch {
    return "";
  }
}

function matchingBackends(operation) {
  return operation.backends.filter(
    (b) => state.filter === "all" || b.device === state.filter,
  );
}

function profileStatus(backend) {
  if (backend.runtime === "python") return "Optional Python";
  return backend.compiled ? "Compiled native" : "Disabled in this build";
}

function exampleCommand(operation) {
  const available = matchingBackends(operation).filter(
    (b) => b.compiled || b.runtime === "python",
  );
  const backend = available.find((b) => b.compiled && b.device === "cpu")
    || available.find((b) => b.compiled) || available[0];
  if (!backend) return null;
  const cli = backend.runtime === "python" ? "graphmine-python" : "graphmine-native";
  return `${cli} run ${operation.id} INPUT.json --parameters PARAMETERS.json --device ${backend.device} --backend ${backend.id}`;
}

function problemOperations(problem) {
  return state.operations.filter(
    (op) =>
      op.problem_id === problem.id &&
      matchingBackends(op).length,
  );
}

function problemMatches(problem) {
  if (state.filter !== "all" && !problemOperations(problem).length)
    return false;
  if (!state.query) return true;
  const family = state.families.find((f) => f.id === problem.family);
  return JSON.stringify([
    familyTitle(family),
    problem,
    ...problemOperations(problem),
  ])
    .toLowerCase()
    .replaceAll(/[_-]+/g, " ")
    .includes(state.query.replaceAll(/[_-]+/g, " "));
}

function familyCard(family, problems) {
  const count = problems.reduce(
    (sum, p) => sum + problemOperations(p).length,
    0,
  );
  const names = problems
    .slice(0, 3)
    .map((p) => p.name)
    .join(" · ");
  return `<a class="family-card" href="#family/${family.id}" data-family="${family.id}">
    <span class="family-card-top"><span class="family-symbol" aria-hidden="true">◈</span><span>${plural(problems.length, problems.every((p) => !p.contract) ? "utility group" : "problem")}</span></span>
    <h3>${escapeHtml(familyTitle(family))}</h3><p>${escapeHtml(names)}${problems.length > 3 ? "…" : ""}</p>
    <span class="family-card-bottom">${plural(count, "algorithm operation")} <span aria-hidden="true">→</span></span>
  </a>`;
}

function operationCard(operation) {
  const profiles = matchingBackends(operation);
  const devices = [
    ...new Set(
      profiles.map((b) => b.device.toUpperCase()),
    ),
  ];
  return `<article class="operation-card" data-algorithm="${operation.id}">
    <div class="operation-meta"><span class="category-pill">${escapeHtml(qualityTitle(operation.quality))}</span><span class="backend-count">${devices.join(" / ")}</span></div>
    <h4>${escapeHtml(humanize(operation.id))}</h4><p class="operation-description">${escapeHtml(operation.title)}</p>
    <div class="backend-list" aria-label="Implementation choices">${profiles.map((b) => `<span class="backend-chip">${escapeHtml(b.id)}${b.compiled ? "" : " · " + profileStatus(b)}</span>`).join("")}</div>
    <button class="operation-action" type="button" data-operation="${operation.id}">Algorithm details <span aria-hidden="true">→</span></button>
  </article>`;
}

function problemCard(problem, index) {
  const operations = problemOperations(problem);
  const research = problem.research_algorithms || [];
  const open =
    state.problem === problem.id ||
    !!state.query ||
    (index === 0 && !!state.family && !state.problem);
  return `<details class="problem-card" id="problem-${problem.id}" ${open ? "open" : ""}>
    <summary><span><span class="problem-kind">${problem.contract ? "Problem" : "Workflow utility"}</span><strong>${escapeHtml(problem.name)}</strong></span><span class="problem-count">${plural(operations.length, "operation")}<span class="disclosure-arrow" aria-hidden="true">⌄</span></span></summary>
    <div class="problem-body"><p class="problem-statement">${escapeHtml(problem.spec.problem_statement)}</p>
      <div class="problem-links"><a href="#problem/${problem.id}">Link to this problem</a><a href="${new URL(`problem/families/${problem.family}/#${problem.id}`, siteBase)}">Definition and examples</a>${problem.contract ? externalLink(contractLink(problem), "Formal contract") : ""}</div>
      <h4 class="algorithm-heading">Algorithms and implementations</h4>
      <div class="operation-grid">${operations.map(operationCard).join("") || '<p class="catalog-empty">No implementation matches this filter.</p>'}</div>
      ${research.length ? `<details class="research-references"><summary>${plural(research.length, "research algorithm reference")}</summary><p>Collected papers and source implementations. A research reference does not establish runtime availability; use the implementation profiles above.</p><ul>${research.map((a) => `<li><strong>${escapeHtml(a.title || a.paper_id)}</strong><span>${escapeHtml([a.year, a.venue].filter(Boolean).join(" · "))}</span><div>${externalLink(a.publication_url, "Paper")} ${externalLink(a.code_url, "Source code")}</div></li>`).join("")}</ul></details>` : ""}
    </div>
  </details>`;
}

function renderOperations() {
  const groups = state.families
    .filter((f) => !state.family || f.id === state.family)
    .map((family) => ({
      family,
      problems: state.problems.filter(
        (p) => p.family === family.id && problemMatches(p),
      ),
    }))
    .filter((g) => g.problems.length);
  const problems = groups.flatMap((g) => g.problems);
  const operations = problems.flatMap(problemOperations);
  const profiles = operations.flatMap(matchingBackends);
  const family = state.families.find((f) => f.id === state.family);
  document.querySelector("#catalog-breadcrumb").innerHTML =
    `<a href="#operations">All families</a>${family ? `<span aria-hidden="true">/</span><span>${escapeHtml(familyTitle(family))}</span>` : ""}`;
  familySelect.value = state.family;
  const utilities = problems.filter((p) => !p.contract).flatMap(problemOperations).length;
  const formal = problems.filter((p) => p.contract).length;
  const counts = [
    groups.length === 1 ? "1 family" : `${groups.length} families`,
    plural(formal, "formal problem") + (utilities ? ` + ${utilities} graph-record ${utilities === 1 ? "utility" : "utilities"}` : ""),
    plural(operations.length, "algorithm operation"),
  ];
  const breakdown = [plural(profiles.length, "backend profile")];
  for (const device of ["cpu", "gpu"]) {
    const native = profiles.filter((b) => b.runtime === "native" && b.device === device);
    const disabled = native.filter((b) => !b.compiled).length;
    if (native.length) breakdown.push(`${native.length} native ${device.toUpperCase()}${disabled ? ` (${disabled} disabled)` : ""}`);
  }
  const python = profiles.filter((b) => b.runtime === "python");
  if (python.length) {
    const cpu = python.filter((b) => b.device === "cpu").length;
    breakdown.push(`${python.length} Python (${cpu} CPU, ${python.length - cpu} GPU)`);
  }
  catalogSummary.replaceChildren(counts.join(" · "), document.createElement("br"), breakdown.join(" · "));
  if (!groups.length) {
    operationGrid.innerHTML =
      '<div class="catalog-empty"><strong>No matching problems or algorithms.</strong><p>Try another family, algorithm name, implementation or output.</p><button type="button" class="button button-secondary" data-clear-catalog>Clear filters</button></div>';
    return;
  }
  const overview = !state.family && !state.query && state.filter === "all";
  operationGrid.className = overview ? "family-grid" : "family-results";
  operationGrid.innerHTML = overview
    ? groups.map((g) => familyCard(g.family, g.problems)).join("")
    : groups
        .map(
          (g) =>
            `<section class="family-section" aria-labelledby="family-title-${g.family.id}"><div class="family-section-heading"><p class="section-kicker">Problem family</p><h3 id="family-title-${g.family.id}">${escapeHtml(familyTitle(g.family))}</h3></div>${g.problems.map(problemCard).join("")}</section>`,
        )
        .join("");
}

function readCatalogLocation(scroll = false) {
  if (!state.manifest) return;
  const [kind, id] = location.hash.slice(1).split("/");
  if (!["family", "problem", "operations"].includes(kind)) return;
  const problem = kind === "problem" && state.problems.find((p) => p.id === id);
  const family = state.families.find(
    (f) => f.id === (problem ? problem.family : id),
  );
  state.family = family?.id || "";
  state.problem = problem?.id || "";
  if (problem || kind === "operations") {
    state.query = "";
    operationSearch.value = "";
    state.filter = "all";
    updateFilterButtons();
  }
  renderOperations();
  if (scroll)
    requestAnimationFrame(() => {
      const target = state.problem
        ? document.getElementById(`problem-${state.problem}`)
        : document.getElementById("operations");
      target?.scrollIntoView({ behavior: "instant", block: "start" });
    });
}

function parameterMarkup(parameters) {
  return `<div class="dialog-table-wrap" tabindex="0" role="region" aria-label="Scrollable table"><table class="dialog-table"><thead><tr><th>Parameter</th><th>Type and limits</th><th>Default</th></tr></thead><tbody>${Object.entries(
    parameters,
  )
    .map(
      ([name, p]) =>
        `<tr><th><code>${escapeHtml(name)}</code>${p.required ? "<small>Required</small>" : ""}</th><td>${escapeHtml(p.kind)}${p.nullable ? " or null" : ""}${p.choices ? `<br>${escapeHtml(p.choices.join(" · "))}` : ""}${p.minimum !== undefined ? `<br>Minimum: ${escapeHtml(p.minimum)}` : ""}${p.maximum !== undefined ? `<br>Maximum: ${escapeHtml(p.maximum)}` : ""}${p.json_schema ? `<details><summary>Value schema</summary><pre>${escapeHtml(JSON.stringify(p.json_schema, null, 2))}</pre></details>` : ""}</td><td>${Object.hasOwn(p, "default") ? `<code>${escapeHtml(displayValue(p.default))}</code>` : "—"}</td></tr>`,
    )
    .join("")}</tbody></table></div>`;
}

function openOperationDialog(operationId) {
  const operation = state.operations.find((op) => op.id === operationId);
  if (!operation) return;
  const problem = state.problems.find((p) => p.id === operation.problem_id);
  const family = state.families.find((f) => f.id === problem.family);
  const command = exampleCommand(operation);
  dialogContent.innerHTML = `<p class="dialog-kicker">${escapeHtml(familyTitle(family))} / ${escapeHtml(problem.name)}</p>
    <h2 class="dialog-title" id="algorithm-dialog-title">${escapeHtml(humanize(operation.id))}</h2>
    <p>${escapeHtml(operation.description)}</p>
    <p class="dialog-class">Input: ${escapeHtml(humanize(operation.input_kind))} · ${escapeHtml(qualityTitle(operation.quality))}</p>
    ${problem.contract ? problemContextMarkup(problem.spec, problem) : ""}
    <div class="dialog-section"><h3>Implementation profiles</h3><div class="dialog-table-wrap" tabindex="0" role="region" aria-label="Scrollable table"><table class="dialog-table"><thead><tr><th>Implementation</th><th>Device</th><th>Documentation build</th></tr></thead><tbody>${matchingBackends(operation).map((b) => `<tr><th>${escapeHtml(b.id)}</th><td>${escapeHtml(b.device.toUpperCase())}</td><td>${profileStatus(b)}${b.execution ? `<br>${escapeHtml(b.execution)}` : ""}</td></tr>`).join("")}</tbody></table></div>
      <p class="profile-note">Availability depends on your build, inputs and hardware. Application execution also requires a matching validation report; a compiled backend alone does not establish admission.</p>
      ${operation.gpu_limitations?.length ? `<h4>GPU profile limits</h4>${listMarkup(operation.gpu_limitations)}` : ""}
    </div>
    ${command ? `<div class="dialog-section"><h3>Command example</h3><p>Install the selected backend and save its parameters in <code>PARAMETERS.json</code>. Use <code>{}</code> when none are needed.</p><div class="dialog-command">${escapeHtml(command)}<button class="text-copy" type="button" data-copy-command="${operation.id}">Copy</button></div></div>` : ""}
    <div class="dialog-section"><h3>Parameters</h3>${Object.keys(operation.parameters).length ? parameterMarkup(operation.parameters) : "<p>No operation-specific parameters.</p>"}</div>
    <div class="dialog-section"><h3>Outputs</h3><table class="dialog-table"><thead><tr><th>Port</th><th>Type</th></tr></thead><tbody>${Object.entries(
      operation.output_ports,
    )
      .map(
        ([key, value]) =>
          `<tr><th><code>${escapeHtml(key)}</code></th><td>${escapeHtml(value.type)}</td></tr>`,
      )
      .join(
        "",
      )}</tbody></table><p>Output availability and completeness are checked at runtime.</p></div>
    <div class="dialog-section"><a href="${new URL("library/cli/", siteBase)}">Native runtime guide</a> · <a href="${new URL("library/code-reference/", siteBase)}">Code reference</a></div>`;
  operationDialog.setAttribute("aria-labelledby", "algorithm-dialog-title");
  document.body.classList.add("dialog-open");
  operationDialog.showModal();
}

function updateFilterButtons() {
  document.querySelectorAll("[data-filter]").forEach((button) => {
    const active = button.dataset.filter === state.filter;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
}

function initializeCatalogControls() {
  document.addEventListener("click", (event) => {
    if (
      event.target.closest('a[href="#operations"]') &&
      location.hash === "#operations"
    ) {
      readCatalogLocation();
    }
  });
  operationSearch.addEventListener("input", (event) => {
    state.query = event.target.value.trim().toLowerCase();
    state.problem = "";
    renderOperations();
  });
  familySelect.addEventListener("change", () => {
    location.hash = familySelect.value
      ? `family/${familySelect.value}`
      : "operations";
  });
  document.querySelectorAll("[data-filter]").forEach((button) =>
    button.addEventListener("click", () => {
      state.filter = button.dataset.filter;
      updateFilterButtons();
      renderOperations();
    }),
  );
  operationGrid.addEventListener("click", (event) => {
    const button = event.target.closest("[data-operation]");
    if (button) openOperationDialog(button.dataset.operation);
    if (event.target.closest("[data-clear-catalog]")) {
      state.query = "";
      operationSearch.value = "";
      state.filter = "all";
      state.family = "";
      state.problem = "";
      updateFilterButtons();
      history.replaceState(null, "", "#operations");
      renderOperations();
    }
  });
  window.addEventListener("hashchange", () => readCatalogLocation(true));
}

async function initializeManifest() {
  try {
    const response = await fetch(new URL("catalog.json", siteBase), { cache: "no-cache" });
    if (!response.ok) throw new Error(`Catalog returned ${response.status}`);
    const manifest = await response.json();
    if (manifest.schema_version !== "graphmine-docs-catalog-v1")
      throw new Error("Unknown catalog format");
    state.manifest = manifest;
    state.families = manifest.families;
    state.problems = manifest.problems;
    state.operations = manifest.operations;
    familySelect.innerHTML =
      '<option value="">All families</option>' +
      state.families
        .map(
          (f) =>
            `<option value="${f.id}">${escapeHtml(familyTitle(f))}</option>`,
        )
        .join("");
    document.querySelectorAll("[data-stat]").forEach((el) => {
      const value = manifest.counts[el.dataset.stat];
      if (value !== undefined) el.textContent = value;
    });
    renderOperations();
    readCatalogLocation(true);
    updateFilterButtons();
    document.documentElement.dataset.catalogReady = "true";
  } catch (error) {
    console.error("GraphMine catalog loading failed", error);
    document.querySelectorAll("[data-stat]").forEach((el) => { el.textContent = "See catalog"; });
    catalogSummary.textContent = "The family catalog is unavailable.";
    operationGrid.innerHTML = "";
    catalogError.hidden = false;
  }
}

function problemInputMarkup(inputs) {
  if (!inputs || inputs.length === 0) {
    return '<p class="dialog-class">No problem-specific parameters.</p>';
  }
  return `
    <div class="dialog-table-wrap" tabindex="0" role="region" aria-label="Scrollable table">
      <table class="dialog-table dialog-input-table">
        <thead><tr><th>Input</th><th>Contract</th></tr></thead>
        <tbody>
          ${inputs
            .map((input) => {
              const defaultValue = Object.hasOwn(input, "default")
                ? JSON.stringify(input.default)
                : "none";
              return `<tr>
                <th><code>${escapeHtml(input.name)}</code></th>
                <td>
                  <strong>${escapeHtml(input.type)}</strong> · ${input.required ? "required" : `default ${escapeHtml(defaultValue)}`}<br />
                  ${escapeHtml(input.description || "")}
                  ${input.constraints ? `<small>${escapeHtml(input.constraints)}</small>` : ""}
                </td>
              </tr>`;
            })
            .join("")}
        </tbody>
      </table>
    </div>`;
}

function problemContextMarkup(spec, problemRecord) {
  const requirements = Object.entries(spec.graph_input?.requirements || {});
  const semantics = Object.entries(spec.solution_semantics || {});
  const sourceUrl = contractLink(problemRecord);
  return `
    <div class="dialog-problem-summary">
      <p>${escapeHtml(spec.problem_statement || "")}</p>
      <a href="${escapeHtml(sourceUrl)}" target="_blank" rel="noreferrer">Open exact problem JSON</a>
    </div>
    <details class="dialog-context">
      <summary>Full problem contract</summary>
      <div class="dialog-section">
        <h3>Problem inputs</h3>
        ${problemInputMarkup(spec.problem_inputs)}
      </div>
      <div class="dialog-section">
        <h3>Graph requirements</h3>
        <table class="dialog-table">
          <tbody>${requirements
            .map(
              ([name, value]) =>
                `<tr><th>${escapeHtml(humanize(name))}</th><td>${escapeHtml(displayValue(value))}</td></tr>`,
            )
            .join("")}</tbody>
        </table>
      </div>
      <div class="dialog-section">
        <h3>Solution semantics</h3>
        <table class="dialog-table">
          <tbody>${semantics
            .map(
              ([name, value]) =>
                `<tr><th>${escapeHtml(humanize(name))}</th><td>${escapeHtml(displayValue(value))}</td></tr>`,
            )
            .join("")}</tbody>
        </table>
      </div>
      <div class="dialog-section">
        <h3>Edge cases</h3>
        ${listMarkup(spec.edge_cases)}
      </div>
    </details>`;
}

function listMarkup(items) {
  if (!items || items.length === 0) return '<p class="dialog-class">None</p>';
  return `<ul class="dialog-list">${items
    .map((item) => `<li><code>${escapeHtml(item)}</code></li>`)
    .join("")}</ul>`;
}

function closeOperationDialog() {
  if (operationDialog.open && typeof operationDialog.close === "function") {
    operationDialog.close();
  } else {
    operationDialog.removeAttribute("open");
  }
  document.body.classList.remove("dialog-open");
}

let toastTimer;
function showCopyToast() {
  window.clearTimeout(toastTimer);
  copyToast.classList.add("visible");
  toastTimer = window.setTimeout(
    () => copyToast.classList.remove("visible"),
    1600,
  );
}

async function copyText(text) {
  const normalized = text.replace(/^\$\s?/, "").trim();
  try {
    await navigator.clipboard.writeText(normalized);
  } catch {
    const textarea = document.createElement("textarea");
    textarea.value = normalized;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.append(textarea);
    textarea.select();
    document.execCommand("copy");
    textarea.remove();
  }
  showCopyToast();
}

function initializeCopyActions() {
  document.addEventListener("click", (event) => {
    const targetButton = event.target.closest("[data-copy-target]");
    if (targetButton) {
      const target = document.getElementById(targetButton.dataset.copyTarget);
      if (target) copyText(target.innerText);
      return;
    }

    const commandButton = event.target.closest("[data-copy-command]");
    if (commandButton) {
      const operation = state.operations.find(
        (item) => item.id === commandButton.dataset.copyCommand,
      );
      const command = operation && exampleCommand(operation);
      if (command) copyText(command);
    }
  });
}

function initializeDialog() {
  document
    .querySelector("[data-dialog-close]")
    ?.addEventListener("click", closeOperationDialog);
  operationDialog?.addEventListener("click", (event) => {
    if (event.target === operationDialog) closeOperationDialog();
  });
  operationDialog?.addEventListener("close", () => {
    document.body.classList.remove("dialog-open");
  });
}


initializeCopyActions();
initializeCatalogControls();
initializeDialog();
initializeManifest();
})();
