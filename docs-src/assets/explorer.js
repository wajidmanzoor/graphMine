"use strict";
(() => {
if (!document.querySelector("#operation-grid")) return;
const siteBase = new URL("../", document.currentScript.src);

const state = {
  manifest: null,
  problems: new Map(),
  families: [],
  family: "",
  focused: new Set(),
  filter: "all",
  query: "",
};
const problemGrid = document.querySelector("#operation-grid");
const catalogSummary = document.querySelector("#catalog-summary");
const catalogError = document.querySelector("#catalog-error");
const problemSearch = document.querySelector("#operation-search");
const problemDialog = document.querySelector("#operation-dialog");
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
const spellings = new Map(Object.entries({
  pagerank: "PageRank", simrank: "SimRank", hits: "HITS", salsa: "SALSA",
  hac: "HAC", gnn: "GNN", dag: "DAG", scan: "SCAN", knn: "kNN",
}));
const problemName = (id) =>
  id.split("-").map((part) => spellings.get(part) || humanize(part)).join(" ")
    .replace(/^K /, "k-").replace(/^Top K /, "Top-k ");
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

function matchingBackends(problem) {
  return problem.backends.filter(
    (b) => state.filter === "all" || b.device === state.filter,
  );
}

function profileStatus(backend) {
  if (backend.runtime === "python") return "Optional Python";
  return backend.compiled ? "Compiled native" : "Disabled in this build";
}

function exampleCommand(problem) {
  const available = matchingBackends(problem).filter(
    (b) => b.compiled || b.runtime === "python",
  );
  const backend = available.find((b) => b.compiled && b.device === "cpu")
    || available.find((b) => b.compiled) || available[0];
  if (!backend) return null;
  const cli = backend.runtime === "python" ? "graphmine-python" : "graphmine-native";
  return `${cli} run ${problem.id} INPUT.json --parameters PARAMETERS.json --device ${backend.device} --backend ${backend.id}`;
}

// The v1 download calls runnable problems "operations" and reference topics
// "problems". Join each topic as background material, never as a menu level.
function readCatalog(manifest) {
  const topics = new Map(manifest.problems.map((topic) => [topic.id, topic]));
  state.problems = new Map(manifest.operations.map((entry) => [
    entry.id,
    { ...entry, name: problemName(entry.id), topic: topics.get(entry.problem_id) },
  ]));
  state.families = manifest.families.map(({ operations, ...family }) => ({
    ...family,
    problems: operations.map((id) => state.problems.get(id)),
  }));
}

function problemMatches(problem, family) {
  const profiles = matchingBackends(problem);
  if (!profiles.length) return false;
  if (!state.query) return true;
  return JSON.stringify([
    family.title, problem.id, problem.name, problem.title, problem.description,
    problem.topic.name, problem.parameters, problem.output_ports, profiles,
  ])
    .toLowerCase()
    .replaceAll(/[_-]+/g, " ")
    .includes(state.query.replaceAll(/[_-]+/g, " "));
}

function familyCard(family, problems) {
  const count = problems.reduce(
    (sum, p) => sum + matchingBackends(p).length,
    0,
  );
  const names = problems
    .slice(0, 3)
    .map((p) => p.name)
    .join(" · ");
  return `<a class="family-card" href="#family/${family.id}" data-family="${family.id}">
    <span class="family-card-top"><span class="family-symbol" aria-hidden="true">◈</span><span>${plural(problems.length, "problem")}</span></span>
    <h3>${escapeHtml(familyTitle(family))}</h3><p>${escapeHtml(names)}${problems.length > 3 ? "…" : ""}</p>
    <span class="family-card-bottom">${plural(count, "implementation")} <span aria-hidden="true">→</span></span>
  </a>`;
}

function implementationGroups(profiles) {
  return ["native", "python"].flatMap((runtime) =>
    ["cpu", "gpu"].map((device) => {
      const items = profiles.filter((b) => b.runtime === runtime && b.device === device);
      if (!items.length) return "";
      const label = `${runtime === "native" ? "Native" : "Python"} ${device.toUpperCase()}`;
      return `
    <div class="implementation-group">
      <span class="implementation-label">${label} <b>${items.length}</b>${runtime === "python" ? "<small>Optional</small>" : ""}</span>
      <div class="backend-list">${items.map((backend) => {
        const disabled = backend.compiled === false;
        return `<span class="backend-chip${disabled ? " disabled" : ""}">${escapeHtml(backend.id)}${disabled ? " · Disabled" : ""}</span>`;
      }).join("")}</div>
    </div>`;
    }),
  ).join("");
}

function problemCard(problem) {
  const topic = problem.topic;
  const profiles = matchingBackends(problem);
  const disabled = profiles.filter((b) => b.compiled === false).length;
  const open = state.focused.has(problem.id) || !!state.query;
  const research = topic.research_algorithms || [];
  const guide = new URL(`problem/families/${problem.family}/#${topic.id}`, siteBase);
  return `<details class="problem-card" data-problem="${problem.id}" id="problem-${problem.id}" ${open ? "open" : ""}>
    <summary>
      <strong>${escapeHtml(problem.name)}</strong>
      <span class="problem-count"><span>${plural(profiles.length, "implementation")}${disabled ? ` <small>${disabled} disabled</small>` : ""}</span><span class="disclosure-arrow" aria-hidden="true">⌄</span></span>
    </summary>
    <div class="problem-body">
      <p class="problem-statement">${escapeHtml(problem.title)}</p>
      <div class="problem-meta"><code>${escapeHtml(problem.id)}</code><span class="category-pill">${escapeHtml(qualityTitle(problem.quality))}</span></div>
      <div class="implementation-groups">${implementationGroups(profiles)}</div>
      <button class="operation-action" type="button" data-operation="${problem.id}">Problem details and parameters <span aria-hidden="true">→</span></button>
      <div class="problem-links"><a href="#problem/${problem.id}">Link to this problem</a><a href="${guide}">Family guide and examples</a>${topic.contract ? externalLink(contractLink(topic), "Formal contract (JSON)") : ""}</div>
      ${research.length ? `<details class="research-references"><summary>${plural(research.length, "research reference")}</summary><p>Background reading for ${escapeHtml(topic.name)}. These references are separate from the implementation count.</p><ul>${research.map((a) => `<li><strong>${escapeHtml(a.title || a.paper_id)}</strong><span>${escapeHtml([a.year, a.venue].filter(Boolean).join(" · "))}</span><div>${externalLink(a.publication_url, "Paper")} ${externalLink(a.code_url, "Source code")}</div></li>`).join("")}</ul></details>` : ""}
    </div>
  </details>`;
}

function renderProblems() {
  const groups = state.families
    .filter((f) => !state.family || f.id === state.family)
    .map((family) => ({
      family,
      problems: family.problems.filter((p) => problemMatches(p, family)),
    }))
    .filter((g) => g.problems.length);
  const problems = groups.flatMap((g) => g.problems);
  const profiles = problems.flatMap(matchingBackends);
  const family = state.families.find((f) => f.id === state.family);
  document.querySelector("#catalog-breadcrumb").innerHTML =
    `<a href="#operations">All families</a>${family ? `<span aria-hidden="true">/</span><span>${escapeHtml(familyTitle(family))}</span>` : ""}`;
  familySelect.value = state.family;
  const counts = [
    groups.length === 1 ? "1 family" : `${groups.length} families`,
    plural(problems.length, "problem"),
    plural(profiles.length, "implementation"),
  ];
  const breakdown = [];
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
  catalogSummary.replaceChildren(counts.join(" · "));
  if (breakdown.length) catalogSummary.append(document.createElement("br"), breakdown.join(" · "));
  if (!groups.length) {
    problemGrid.className = "family-results";
    problemGrid.innerHTML =
      '<div class="catalog-empty"><strong>No matching problems or implementations.</strong><p>Try another family, problem, implementation or output.</p><button type="button" class="button button-secondary" data-clear-catalog>Clear filters</button></div>';
    return;
  }
  const overview = !state.family && !state.query && state.filter === "all";
  problemGrid.className = overview ? "family-grid" : "family-results";
  problemGrid.innerHTML = overview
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
  state.focused.clear();
  if (kind === "problem") {
    if (state.problems.has(id)) {
      state.focused.add(id);
    } else {
      // Older bookmarks point to a topic, which can cover several problems.
      for (const p of state.problems.values()) {
        if (p.topic.id === id) state.focused.add(p.id);
      }
    }
  }
  const first = state.problems.get(state.focused.values().next().value);
  state.family = first?.family || (kind === "family" ? state.families.find((f) => f.id === id)?.id : "") || "";
  if (first || kind === "operations") {
    state.query = "";
    problemSearch.value = "";
    state.filter = "all";
    updateFilterButtons();
  }
  renderProblems();
  if (scroll)
    requestAnimationFrame(() => {
      const target = first
        ? problemGrid.querySelector(".problem-card[open]")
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

function openProblemDialog(id) {
  const problem = state.problems.get(id);
  if (!problem) return;
  const { topic } = problem;
  const family = state.families.find((f) => f.id === problem.family);
  const command = exampleCommand(problem);
  dialogContent.innerHTML = `<p class="dialog-kicker">${escapeHtml(familyTitle(family))} / ${escapeHtml(problem.id)}</p>
    <h2 class="dialog-title" id="algorithm-dialog-title">${escapeHtml(problem.name)}</h2>
    <p>${escapeHtml(problem.description)}</p>
    <p class="dialog-class">Input: ${escapeHtml(humanize(problem.input_kind))} · ${escapeHtml(qualityTitle(problem.quality))}</p>
    ${topic.contract ? problemContextMarkup(topic.spec, topic) : ""}
    <div class="dialog-section"><h3>Implementations</h3><div class="dialog-table-wrap" tabindex="0" role="region" aria-label="Scrollable table"><table class="dialog-table"><thead><tr><th>Implementation</th><th>Device</th><th>Documentation build</th></tr></thead><tbody>${matchingBackends(problem).map((b) => `<tr><th>${escapeHtml(b.id)}</th><td>${escapeHtml(b.device.toUpperCase())}</td><td>${profileStatus(b)}${b.execution ? `<br>${escapeHtml(b.execution)}` : ""}</td></tr>`).join("")}</tbody></table></div>
      <p class="profile-note">Availability depends on your build, inputs and hardware. Application execution also requires a matching validation report; a compiled backend alone does not establish admission.</p>
      ${problem.gpu_limitations?.length ? `<h4>GPU profile limits</h4>${listMarkup(problem.gpu_limitations)}` : ""}
    </div>
    ${command ? `<div class="dialog-section"><h3>Command example</h3><p>Install the selected backend and save its parameters in <code>PARAMETERS.json</code>. Use <code>{}</code> when none are needed.</p><div class="dialog-command">${escapeHtml(command)}<button class="text-copy" type="button" data-copy-command="${problem.id}">Copy</button></div></div>` : ""}
    <div class="dialog-section"><h3>Parameters</h3>${Object.keys(problem.parameters).length ? parameterMarkup(problem.parameters) : "<p>No problem-specific parameters.</p>"}</div>
    <div class="dialog-section"><h3>Outputs</h3><table class="dialog-table"><thead><tr><th>Port</th><th>Type</th></tr></thead><tbody>${Object.entries(
      problem.output_ports,
    )
      .map(
        ([key, value]) =>
          `<tr><th><code>${escapeHtml(key)}</code></th><td>${escapeHtml(value.type)}</td></tr>`,
      )
      .join(
        "",
      )}</tbody></table><p>Output availability and completeness are checked at runtime.</p></div>
    <div class="dialog-section"><a href="${new URL("library/cli/", siteBase)}">Native runtime guide</a> · <a href="${new URL("library/code-reference/", siteBase)}">Code reference</a></div>`;
  problemDialog.setAttribute("aria-labelledby", "algorithm-dialog-title");
  document.body.classList.add("dialog-open");
  problemDialog.showModal();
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
  problemSearch.addEventListener("input", (event) => {
    state.query = event.target.value.trim().toLowerCase();
    state.focused.clear();
    renderProblems();
  });
  familySelect.addEventListener("change", () => {
    location.hash = familySelect.value
      ? `family/${familySelect.value}`
      : "operations";
  });
  document.querySelectorAll("[data-filter]").forEach((button) =>
    button.addEventListener("click", () => {
      // Keep manually expanded problems open as the implementation counts change.
      if (!state.query) {
        for (const card of problemGrid.querySelectorAll(".problem-card")) {
          if (card.open) state.focused.add(card.dataset.problem);
          else state.focused.delete(card.dataset.problem);
        }
      }
      state.filter = button.dataset.filter;
      updateFilterButtons();
      renderProblems();
    }),
  );
  problemGrid.addEventListener("click", (event) => {
    const button = event.target.closest("[data-operation]");
    if (button) openProblemDialog(button.dataset.operation);
    if (event.target.closest("[data-clear-catalog]")) {
      state.query = "";
      problemSearch.value = "";
      state.filter = "all";
      state.family = "";
      state.focused.clear();
      updateFilterButtons();
      history.replaceState(null, "", "#operations");
      renderProblems();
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
    readCatalog(manifest);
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
    renderProblems();
    readCatalogLocation(true);
    updateFilterButtons();
    document.documentElement.dataset.catalogReady = "true";
  } catch (error) {
    console.error("GraphMine catalog loading failed", error);
    document.querySelectorAll("[data-stat]").forEach((el) => { el.textContent = "See catalog"; });
    catalogSummary.textContent = "The family catalog is unavailable.";
    problemGrid.innerHTML = "";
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
      <a href="${escapeHtml(sourceUrl)}" target="_blank" rel="noreferrer">Open formal definition (JSON)</a>
    </div>
    <details class="dialog-context">
      <summary>Formal definition</summary>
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

function closeProblemDialog() {
  if (problemDialog.open && typeof problemDialog.close === "function") {
    problemDialog.close();
  } else {
    problemDialog.removeAttribute("open");
  }
  document.body.classList.remove("dialog-open");
}

let toastTimer;
function showCopyToast() {
  window.clearTimeout(toastTimer);
  copyToast.textContent = "Copied to clipboard";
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
      const problem = state.problems.get(commandButton.dataset.copyCommand);
      const command = problem && exampleCommand(problem);
      if (command) copyText(command);
    }
  });
}

function initializeDialog() {
  document
    .querySelector("[data-dialog-close]")
    ?.addEventListener("click", closeProblemDialog);
  problemDialog?.addEventListener("click", (event) => {
    if (event.target === problemDialog) closeProblemDialog();
  });
  problemDialog?.addEventListener("close", () => {
    document.body.classList.remove("dialog-open");
  });
}


initializeCopyActions();
initializeCatalogControls();
initializeDialog();
initializeManifest();
})();
