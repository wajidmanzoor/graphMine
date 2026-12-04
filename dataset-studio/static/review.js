"use strict";
// Human-facing review helpers. Model plan conversion happens only in the agent.
const isPlan = e => ["AnalyticsPlan", "AnalyticsPlanNormalized"].includes(e?.schema);
const humanOutput = e => isPlan(e) ? e.workflow_plan : e.output;
const convKeyOf = e => e.capture?.session_id || e.group;
const canEditTargets = () => S.captureRole !== "reviewer";
const canDeleteStep = e => isAdmin() || !e.capture;
const planJson = plan => J.stringify(plan, null, 2);
const outcomeLabel = value => ({ready: "Plan ready", options: "Calculations offered", "answer from saved facts": "Answer"}[value] || value.replace(/_/g, " "));
const rowReview = row => row.recorded_review === "rejected" || row.review === "rejected" ? "rejected"
  : row.corrected && !row.needs_fix_after_correction ? "corrected" : row.review || "unreviewed";
const sameJson = (a, b) => {
  const ordered = value => value && typeof value === "object" ? Array.isArray(value) ? value.map(ordered)
    : Object.fromEntries(Object.keys(value).sort().map(key => [key, ordered(value[key])])) : value;
  return J.stringify(ordered(a)) === J.stringify(ordered(b));
};

function planSummary(plan) {
  if (!plan) return "No runnable plan";
  return plan.steps.map(step => [step.problem, ...Object.entries(step.parameters || {}).map(([key, value]) => `${key} = ${J.stringify(value)}`),
    ...Object.entries({input: step.input, ...step.bindings}).filter(([, ref]) => ref.step).map(([key, ref]) => `${key} ← ${ref.step}.${ref.port}`)].join(" · ")).join(" → ") + ` · device ${plan.device}`;
}

function reviewBadges(rows) {
  const labels = new Set();
  for (const e of rows) {
    for (const f of e.capture?.feedback || []) {
      const quality = f.answer_quality ?? f.rating;
      if (quality != null) labels.add(`Quality ${quality}/5`);
      for (const tag of f.failure_tags || []) labels.add(tag);
    }
    if (skippedTop(e)) labels.add("Chose non-top option");
    if (e.capture?.options_shown?.includes(1)) labels.add("Only one option shown");
    if (e.capture?.answered_from_old_result) labels.add("Answered from old result");
    if (e.capture?.legacy_capture) labels.add("Legacy capture");
    if (e.capture?.has_expert_revision) labels.add("Expert revision");
    if (e.capture?.origin === "expert-revision") labels.add("expert-revision");
    if (e.stale) labels.add("Stale");
    if (e.corrected) labels.add("Corrected");
  }
  return [...labels].map(label => `<span class="chip">${esc(label)}</span>`).join("");
}

function planDisplayHtml(e) {
  if (e.plan_error) return `<p class="callout">${esc(e.plan_error)}</p>`;
  return `<p class="plan-summary">${esc(e.plan_summary || planSummary(e.workflow_plan))}</p>
    <p>${esc(e.output?.status || "")} ${esc(e.output?.message || "")}</p>
    ${S.outputMode === "tree" ? `<div class="json-tree">${jsonTree(e.workflow_plan)}</div>` : `<pre class="json-pretty">${highlightJson(e.workflow_plan)}</pre>`}
    <button class="btn small" data-copy-plan="${esc(e.id)}">Copy plan</button>
    ${e.kind === "edited" ? `<details class="plan-diff"><summary>Original vs edited plan</summary>${diffHtml(planJson(e.original_workflow_plan), planJson(e.workflow_plan))}</details>` : ""}`;
}

function graphContextHtml(cap) {
  const graph = cap.dataset?.graph_context || {};
  const value = v => v === undefined || v === null ? "not recorded" : Array.isArray(v) ? v.join(", ") || "none" : String(v);
  const pairs = [["Dataset", graph.dataset || cap.dataset?.name], ["Cypher query", graph.query],
    ["Vertices", graph.vertex_count], ["Edges", graph.edge_count],
    ["Direction", graph.directed == null ? null : graph.directed ? "directed" : "undirected"],
    ["Weights", graph.weighted == null ? null : graph.weighted ? "weighted" : "unweighted"],
    ["Vertex attributes", graph.vertex_attributes], ["Edge attributes", graph.edge_attributes]];
  return `<div class="card graph-context"><div class="card-head">Graph context</div><dl class="card-body kv">${pairs.map(([key, val]) => `<dt>${key}</dt><dd>${esc(value(val))}</dd>`).join("")}</dl></div>`;
}

function approvalHtml(approval, original) {
  const before = original || approval.proposed_plan || approval.loaded_plan;
  const after = approval.approved_plan;
  return `<div class="plan-approval"><p>${approval.mode === "expert" ? "Expert" : "Normal"} plan approval · revision ${esc(approval.revision || "not recorded")} · ${esc(approval.approved_by?.name || "approver not recorded")}</p>
    ${before && after ? `<div class="plan-comparison"><div><b>Original model plan</b><pre>${esc(planJson(before))}</pre></div><div><b>Approved plan</b><pre>${esc(planJson(after))}</pre></div></div><details><summary>Plan diff</summary>${diffHtml(planJson(before), planJson(after))}</details>` : '<p class="muted">Plan contents not recorded in this older approval.</p>'}
    <details><summary>Hash details</summary><p>Proposed: ${esc(approval.proposed_plan_hash || "not recorded")}</p><p>Approved: ${esc(approval.approved_plan_hash || "not recorded")}</p></details></div>`;
}

function displaySpecHtml(spec) {
  if (!spec) return "";
  const rows = spec.rows || spec.data?.values || (Array.isArray(spec.data) ? spec.data : null);
  if (Array.isArray(rows) && rows.length) {
    const mark = typeof spec.mark === "object" ? spec.mark.type : spec.mark || spec.type || spec.kind;
    const x = spec.encoding?.x?.field || spec.x, y = spec.encoding?.y?.field || spec.y;
    if (["bar", "line", "point", "scatter"].includes(mark) && typeof x === "string" && typeof y === "string") {
      const points = rows.filter(row => typeof row[y] === "number" && Number.isFinite(row[y]));
      if (points.length) {
        const low = Math.min(0, ...points.map(row => row[y])), high = Math.max(0, ...points.map(row => row[y]));
        const py = v => 190 - (v - low) / (high - low || 1) * 160;
        const numericX = mark !== "bar" && points.every(row => typeof row[x] === "number" && Number.isFinite(row[x]));
        const minX = numericX ? Math.min(...points.map(row => row[x])) : 0, maxX = numericX ? Math.max(...points.map(row => row[x])) : 0;
        const px = i => numericX ? 50 + (points[i][x] - minX) / (maxX - minX || 1) * 500 : 50 + (i + .5) / points.length * 500;
        const marks = mark === "bar" ? points.map((row, i) => `<rect x="${px(i) - 180 / points.length}" y="${Math.min(py(0), py(row[y]))}" width="${360 / points.length}" height="${Math.abs(py(row[y]) - py(0))}" fill="currentColor"><title>${esc(row[x])}: ${esc(row[y])}</title></rect>`).join("")
          : `${mark === "line" ? `<polyline points="${points.map((row, i) => `${px(i)},${py(row[y])}`).join(" ")}" fill="none" stroke="currentColor" stroke-width="2"/>` : ""}${points.map((row, i) => `<circle cx="${px(i)}" cy="${py(row[y])}" r="4" fill="currentColor"><title>${esc(row[x])}: ${esc(row[y])}</title></circle>`).join("")}`;
        return `<figure class="answer-chart"><figcaption>${esc(spec.title || `${y} by ${x}`)}</figcaption><svg viewBox="0 0 600 235" role="img" aria-label="${esc(spec.title || `${y} by ${x}`)}"><line x1="50" x2="550" y1="${py(0)}" y2="${py(0)}" stroke="currentColor"/>${marks}${points.map((row, i) => `<text x="${px(i)}" y="215" text-anchor="middle" font-size="11">${esc(row[x])}</text>`).join("")}<text x="5" y="30" font-size="11">${high}</text><text x="5" y="190" font-size="11">${low}</text></svg><details><summary>Chart data</summary>${displaySpecHtml({rows: points})}</details></figure>`;
      }
    }
    const columns = spec.columns || Object.keys(rows[0]);
    const names = columns.map(c => typeof c === "string" ? c : c.field || c.name);
    return `<div class="answer-table"><table><thead><tr>${names.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${rows.map(row => `<tr>${names.map((c, i) => { const value = row[Array.isArray(row) ? i : c]; return `<td>${esc(typeof value === "object" ? J.stringify(value) : value)}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  return `<details><summary>Read-only display specification</summary><pre>${esc(planJson(spec))}</pre></details>`;
}

function answerEvidenceHtml(answer, output = null) {
  return capturedAnswerHtml(answer);
}

function fallbackAnswerView(answer) {
  const hidden = new Set();
  const safe = value => {
    if (typeof value === "string") return value.replace(/neo4j:[A-Za-z0-9_:.\-]+/g, id => { hidden.add(id); return "[ID hidden]"; });
    if (Array.isArray(value)) {
      if (value.length && value.every(item => typeof item === "string" && /^neo4j:/.test(item))) { value.forEach(id => hidden.add(id)); return `${value.length} members (IDs hidden)`; }
      return value.map(safe);
    }
    if (value && typeof value === "object") {
      if (value.numerator != null && value.denominator != null && Number.isFinite(Number(value.numerator)) && Number(value.denominator)) return Number(value.numerator) / Number(value.denominator);
      return Object.fromEntries(Object.entries(value).map(([key, item]) => [safe(key), safe(item)]));
    }
    return value;
  };
  const snapshot = answer.display_snapshot || answer;
  const seen = new Set(), selected = new Set(answer.fact_ids || (answer.citations || []).map(f => f.id));
  const facts = (answer.facts || answer.sources || []).filter(f => !selected.size || selected.has(f.id)).filter(f => {
    const key = J.stringify([f.label, f.title, f.value, f.text, f.statement].map(value => value ?? null));
    if (seen.has(key)) return false;
    seen.add(key); return true;
  }).map(f => ({label: safe(f.label || f.title || f.id || "Fact"), value: safe(f.value ?? f.text ?? f.statement ?? "not recorded")}));
  const text = safe(snapshot.text || answer.text || answer.lead || "Answer text not recorded.");
  const displays = [snapshot.table, snapshot.chart, ...(snapshot.tables || []), ...(snapshot.charts || [])].filter(Boolean).map(safe);
  return {text, facts, displays, hidden_ids: [...hidden]};
}

function captureTurns(c) {
  const map = new Map();
  for (const e of c.steps) {
    const key = e.capture?.turn_id || e.group;
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(e);
  }
  return [...map.values()].sort((a, b) => (a[0].capture?.turn_index || 0) - (b[0].capture?.turn_index || 0) || (a[0].capture?.asked_at || "").localeCompare(b[0].capture?.asked_at || ""));
}

function captureChatHtml(c) { return captureCardHtml(c); }

function correctionPatch(ed, value) {
  const e = S.byId.get(ed.id);
  return isPlan(e) ? {workflow_plan: value, status: ed.status, message: ed.message, edit_source: "manual"} : {expected_output: value, edit_source: "manual"};
}

function reviewTurnRows(row) {
  return S.examples.filter(other => !other.deleted && (row.capture ? other.capture?.session_id === row.capture.session_id
    && other.capture?.turn_id === row.capture.turn_id : other.group === row.group));
}
function conceptTurn(row) {
  const rows = reviewTurnRows(row), route = rows.find(other => other.schema === "AnalyticsRoute") || row;
  return !rows.some(isPlan) && (row.capture?.answer_source === "concept" || ["reply", "concept", "explanation", "explain"].includes(route.output?.intent));
}
function expectedHint(text, row, currentProblems = null) {
  if (!row || conceptTurn(row)) return {kind: "text"};
  const rows = reviewTurnRows(row), route = rows.find(other => other.schema === "AnalyticsRoute") || row;
  const problems = currentProblems ?? route.output?.problems ?? route.output?.operations ?? [], plan = rows.find(isPlan);
  const resolved = resolveProblem(text, true);
  if (resolved.confidence >= .85 && !problems.includes(resolved.problem)) {
    return {kind: "problem", problem: resolved.problem, title: S.problems.get(resolved.problem)?.name || resolved.problem};
  }
  const parameters = new Set(["k", ...problems.flatMap(id => Object.keys(S.problems.get(id)?.parameters || {}))]);
  const assignment = String(text).match(/\b([a-z][a-z0-9_]*)\s*(?:=|:)\s*(?:-?\d|true|false)/i);
  const words = String(text).toLowerCase().match(/[a-z][a-z0-9_]*/g) || [];
  if ((assignment && parameters.has(assignment[1].toLowerCase())) || words.some(word => word.length > 1 && parameters.has(word)) || resolved.confidence >= .85) {
    return {kind: "parameters", planId: plan?.id};
  }
  return {kind: "text"};
}
function feedbackEntries(items) {
  const entries = [], seen = new Set();
  for (const item of items || []) {
    const command = String(item.command || "").replace(/^[/\\]/, "").toLowerCase();
    const correction = command === "correct" || item.category === "correction";
    const research = command === "note" || (item.category === "note" && item.source !== "form");
    const source = item.source === "form" ? "form" : command || item.source === "command" || research
      || item.what_went_wrong === "User supplied a corrected answer" ? "command" : "form / command";
    const add = (label, value) => {
      if (value === null || value === undefined || value === "" || Array.isArray(value) && !value.length) return;
      const key = J.stringify([label, value, source]);
      if (!seen.has(key)) { entries.push({label, value, source}); seen.add(key); }
    };
    add("Rating", item.answer_quality ?? item.rating);
    add("Right analysis", item.right_analysis);
    add("Tags", item.failure_tags);
    const raw = item.what_went_wrong || item.text || item.message || "", [note, ...expected] = raw.split("|");
    if (!/^User (?:rated this answer|supplied a corrected answer)/.test(note) && note.trim()) add(research ? "Research note" : "Note", note.trim());
    add(correction ? "Correction" : "Expected answer", item.expected_behavior || item.expected || expected.join("|").trim());
  }
  const order = ["Rating", "Right analysis", "Tags", "Note", "Research note", "Expected answer", "Correction"];
  return entries.sort((a, b) => order.indexOf(a.label) - order.indexOf(b.label));
}

// Both correction pickers and feedback resolution use this catalog vocabulary.
function problemKey(text) {
  return String(text || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}
function problemFields(problem) {
  return [problem.id, problem.name, ...(problem.aliases || []), problem.description].filter(Boolean);
}
function resolveProblem(text, details = false) {
  const query = problemKey(text), ignored = new Set(["a", "an", "the", "to", "of", "in", "for", "please", "use", "run", "i", "want", "find", "show", "me", "instead", "and"]);
  const stem = word => word.length > 4 ? word.replace(/s$/, "") : word;
  const terms = query.split(" ").filter(word => word && !ignored.has(word)).map(stem);
  const candidates = [];
  if (query && terms.length) for (const problem of S.problems.values()) {
    const names = [problem.id, problem.name, ...(problem.aliases || [])].filter(Boolean).map(problemKey);
    let confidence = names.includes(query) ? 1 : names.some(name => name.length >= 3 && (` ${query} `).includes(` ${name} `)) ? .94 : 0;
    if (!confidence) {
      const named = new Set(names.join(" ").split(" ").map(stem));
      const described = new Set(problemKey(problem.description).split(" ").map(stem));
      confidence = terms.reduce((sum, word) => sum + (named.has(word) ? .74 : described.has(word) ? .46 : 0), 0) / terms.length;
    }
    if (confidence >= .3) candidates.push({problem: problem.id, confidence});
  }
  candidates.sort((a, b) => b.confidence - a.confidence || a.problem.localeCompare(b.problem));
  const best = candidates[0], tied = best && candidates[1]?.confidence === best.confidence;
  const result = {problem: best?.problem || null, confidence: best ? tied ? Math.min(.7, best.confidence) : best.confidence : 0,
    candidates: candidates.slice(0, 3)};
  // The simple form returns an ID; the scored form supports cautious suggestions.
  return details ? result : result.problem;
}
function shortProblemTitle(id) {
  const titles = {pagerank: "PageRank", "personalized-pagerank": "Personalized PageRank", "k-core": "K-core"};
  return titles[id] || String(id || "Choose a problem").replaceAll("-", " ").replace(/^./, c => c.toUpperCase());
}
function problemGuarantee(problem) {
  const names = {exact: "Exact", heuristic: "Heuristic", approximate: "Approximate", numerical: "Numerical", stochastic: "Stochastic"};
  if (problem.quality === "parameter_dependent") {
    const choices = problem.parameters?.solution_quality?.choices || [];
    return choices.length ? choices.map(value => names[value] || value).join(" / ") : "Depends on parameters";
  }
  return names[problem.quality] || (problem.quality ? problem.quality.replaceAll("_", " ") : "Guarantee not recorded");
}
function originalProblem(row, stepIndex = null) {
  if (stepIndex === null) return (row.model_output?.problems || row.model_output?.operations || [])[0];
  const steps = row.original_workflow_plan?.steps || row.model_output?.plan?.steps || [];
  let step;
  try { step = J.parse(S.editing.text)?.steps?.[stepIndex]; } catch { /* use the original position */ }
  return (steps.find(original => step?.id && original.id === step.id) || steps[stepIndex])?.problem;
}
function problemSuggestions(row, stepIndex = null) {
  const cap = row.capture || {}, suggestions = new Map();
  const add = (id, source, uncertain = false) => {
    if (!S.problems.has(id)) return;
    if (!suggestions.has(id)) suggestions.set(id, {id, sources: [], uncertain});
    const value = suggestions.get(id);
    if (!value.sources.includes(source)) value.sources.push(source);
    value.uncertain &&= uncertain;
  };
  for (const expected of cap.expected_problems || []) {
    const resolved = resolveProblem(expected.text, true);
    if (expected.problem) add(expected.problem, "From feedback");
    else if (resolved.confidence >= .85) add(resolved.problem, "From feedback");
    else for (const candidate of resolved.candidates) add(candidate.problem, "From feedback", true);
  }
  const expert = cap.runs?.findLast(run => run.mode === "expert" && run.approved_plan)?.approved_plan;
  const expertSteps = expert?.steps || [];
  let stepId;
  if (stepIndex !== null) try { stepId = J.parse(S.editing?.text)?.steps?.[stepIndex]?.id; } catch { /* use the recorded position */ }
  const expertStep = expertSteps.find(step => stepId && step.id === stepId) || expertSteps[stepIndex];
  const expertProblems = stepIndex === null ? expertSteps.map(step => step.problem) : [expertStep?.problem];
  for (const id of expertProblems) add(id, "From expert revision");
  for (const choice of cap.choice_reviews || []) if (choice.non_top) {
    for (const id of choice.chosen?.problems || []) add(id, "Student’s chosen option");
  }
  return [...suggestions.values()];
}
function pickerButtonLabel(id) {
  const family = S.problems.get(id)?.family;
  return `<span>${esc(shortProblemTitle(id))}${family ? ` <span class="picker-family-label">· ${esc(family.replace(/^./, c => c.toUpperCase()))}</span>` : ""}</span><span class="picker-caret" aria-hidden="true">▾</span>`;
}
function problemPicker(value, attributes) {
  return `<button type="button" class="problem-picker" data-problem-picker value="${esc(value || "")}" ${attributes} aria-haspopup="listbox" aria-expanded="false">${pickerButtonLabel(value)}</button>`;
}
function highlightProblemMatch(text, search) {
  const words = problemKey(search).split(" ").filter(Boolean).sort((a, b) => b.length - a.length);
  if (!words.length) return esc(text);
  const pattern = new RegExp(words.map(word => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "gi");
  let html = "", start = 0;
  for (const match of String(text || "").matchAll(pattern)) {
    html += esc(String(text).slice(start, match.index)) + `<mark>${esc(match[0])}</mark>`;
    start = match.index + match[0].length;
  }
  return html + esc(String(text || "").slice(start));
}
function matchesProblemSearch(problem, query) {
  const words = problemKey(query).split(" ").filter(Boolean), fields = problemKey(problemFields(problem).join(" ")).split(" ");
  return words.every(word => fields.some(field => field.startsWith(word)));
}

let activeProblemPicker = null, problemPickerSequence = 0;
function closeProblemPicker(restoreFocus = true) {
  const picker = activeProblemPicker;
  if (!picker) return;
  activeProblemPicker = null;
  picker.events.abort(); picker.popover.remove();
  picker.trigger.setAttribute("aria-expanded", "false"); picker.trigger.removeAttribute("aria-controls");
  if (restoreFocus && picker.trigger.isConnected) picker.trigger.focus({preventScroll: true});
}
function openProblemPicker(trigger) {
  if (activeProblemPicker?.trigger === trigger) { closeProblemPicker(); return; }
  closeProblemPicker(false);
  const row = S.byId.get(S.editing?.id);
  if (!row) return;
  const stepIndex = trigger.hasAttribute("data-plan-problem") ? +trigger.dataset.planProblem : null;
  const original = originalProblem(row, stepIndex), family = S.problems.get(original)?.family || S.problems.get(trigger.value)?.family;
  const id = `problem-picker-${++problemPickerSequence}`, popover = document.createElement("div"), events = new AbortController();
  popover.className = "problem-popover"; popover.setAttribute("role", "dialog"); popover.setAttribute("aria-label", "Choose a problem");
  popover.innerHTML = `<div class="problem-search-bar"><label class="sr-only" for="${id}-search">Search problems</label><input id="${id}-search" type="search" class="problem-search" placeholder="Search titles, IDs, aliases or descriptions" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="true" aria-controls="${id}-list"><button type="button" class="problem-picker-close" aria-label="Close problem picker">×</button></div><p class="problem-picker-help">↑ ↓ to move · Enter to choose · Esc to close</p><div id="${id}-list" class="problem-picker-results" role="listbox" aria-label="Problems"></div><p class="problem-picker-status sr-only" role="status" aria-live="polite"></p>`;
  document.body.append(popover);
  const search = $(".problem-search", popover), list = $("[role=listbox]", popover);
  const picker = activeProblemPicker = {trigger, popover, events, expanded: new Set(family ? [family] : []), active: -1};
  trigger.setAttribute("aria-expanded", "true"); trigger.setAttribute("aria-controls", `${id}-list`);
  const options = () => $$("[role=option]", list);
  const activate = (index, scroll = true) => {
    const rows = options(); picker.active = rows.length ? Math.max(0, Math.min(index, rows.length - 1)) : -1;
    rows.forEach((option, position) => option.classList.toggle("active", position === picker.active));
    if (picker.active < 0) search.removeAttribute("aria-activedescendant");
    else {
      search.setAttribute("aria-activedescendant", rows[picker.active].id);
      if (scroll) rows[picker.active].scrollIntoView({block: "nearest"});
    }
  };
  const position = () => {
    if (!trigger.isConnected) return closeProblemPicker(false);
    const rect = trigger.getBoundingClientRect(), width = Math.min(600, innerWidth - 24), below = innerHeight - rect.bottom - 16, above = rect.top - 16;
    const down = below >= 300 || below >= above;
    popover.style.width = `${width}px`;
    popover.style.maxHeight = `${Math.min(620, Math.max(180, down ? below : above), innerHeight - 24)}px`;
    popover.style.left = `${Math.max(12, Math.min(rect.left, innerWidth - width - 12))}px`;
    popover.style.top = `${Math.max(12, Math.min(down ? rect.bottom + 6 : rect.top - popover.offsetHeight - 6, innerHeight - popover.offsetHeight - 12))}px`;
  };
  const render = event => {
    const scrollTop = event?.type === "input" ? 0 : list.scrollTop;
    const query = search.value, groups = new Map(), suggestions = problemSuggestions(row, stepIndex);
    for (const problem of S.problems.values()) {
      const key = problem.family || "other";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(problem);
    }
    let number = 0;
    const option = (problem, suggestion) => {
      const aliases = (problem.aliases || []).filter(alias => query && matchesProblemSearch({id: alias}, query)).slice(0, 2);
      return `<button type="button" role="option" tabindex="-1" id="${id}-option-${number++}" data-problem-id="${esc(problem.id)}" aria-selected="${problem.id === trigger.value}" class="problem-option"><span class="problem-option-title">${highlightProblemMatch(problem.name || shortProblemTitle(problem.id), query)}${problem.id === original ? '<span class="model-choice">model’s choice</span>' : ""}</span><span class="problem-option-meta"><code>${highlightProblemMatch(problem.id, query)}</code><span class="problem-guarantee">${esc(problemGuarantee(problem))}</span></span><span class="problem-description" title="${esc(problem.description || "Description not recorded")}">${highlightProblemMatch(problem.description || "Description not recorded", query)}</span>${aliases.length ? `<span class="problem-aliases">${aliases.map(alias => highlightProblemMatch(alias, query)).join(" · ")}</span>` : ""}${suggestion ? `<span class="problem-suggestion-source">${esc(suggestion.sources.join(" · "))}${suggestion.uncertain ? " · Possible match" : ""}</span>` : ""}</button>`;
    };
    const suggested = suggestions.filter(value => matchesProblemSearch(S.problems.get(value.id), query));
    let html = suggested.length ? `<section class="problem-group suggested" role="group" aria-labelledby="${id}-suggested"><h4 id="${id}-suggested">Suggested</h4>${suggested.map(value => option(S.problems.get(value.id), value)).join("")}</section>` : "";
    const ordered = [...groups].sort(([a], [b]) => a === family ? -1 : b === family ? 1 : (S.families.get(a)?.title || a).localeCompare(S.families.get(b)?.title || b));
    let otherHeading = false;
    for (const [key, problems] of ordered) {
      const matches = problems.filter(problem => matchesProblemSearch(problem, query)).sort((a, b) => (a.name || a.id).localeCompare(b.name || b.id));
      if (!matches.length) continue;
      if (key !== family && !otherHeading) { html += '<h4 class="other-problem-families">Other families</h4>'; otherHeading = true; }
      const expanded = Boolean(query.trim()) || picker.expanded.has(key), groupId = `${id}-family-${key}`;
      html += `<section class="problem-group" role="group" data-picker-family="${esc(key)}" aria-labelledby="${esc(groupId)}"><button type="button" id="${esc(groupId)}" class="problem-group-toggle" data-toggle-family="${esc(key)}" aria-expanded="${expanded}"><span>${key === family ? '<span class="current-problem-family">This turn’s family</span>' : ""}${esc(S.families.get(key)?.title || key)}</span><span>${matches.length}<span aria-hidden="true"> ${expanded ? "▾" : "▸"}</span></span></button>${expanded ? matches.map(problem => option(problem)).join("") : ""}</section>`;
    }
    list.innerHTML = html || '<p class="problem-no-match">No matching problems.</p>';
    $(".problem-picker-status", popover).textContent = `${number} available options`;
    activate(0, false);
    position();
    list.scrollTop = scrollTop;
  };
  const choose = option => {
    if (!option) return;
    const value = option.dataset.problemId, selector = trigger.id ? `#${CSS.escape(trigger.id)}` : `[data-plan-problem="${stepIndex}"]`;
    closeProblemPicker(false);
    trigger.value = value; trigger.innerHTML = pickerButtonLabel(value);
    trigger.dispatchEvent(new Event("change", {bubbles: true}));
    $(selector)?.focus({preventScroll: true});
  };
  search.addEventListener("input", render, {signal: events.signal});
  popover.addEventListener("click", event => {
    const selected = event.target.closest("[role=option]"), toggle = event.target.closest("[data-toggle-family]");
    if (selected) choose(selected);
    else if (toggle) { const key = toggle.dataset.toggleFamily; picker.expanded.has(key) ? picker.expanded.delete(key) : picker.expanded.add(key); render(); search.focus(); }
    else if (event.target.closest(".problem-picker-close")) closeProblemPicker();
  }, {signal: events.signal});
  popover.addEventListener("keydown", event => {
    event.stopPropagation();
    if (event.key === "Escape") { event.preventDefault(); closeProblemPicker(); }
    else if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); activate(picker.active + (event.key === "ArrowDown" ? 1 : -1)); search.focus(); }
    else if (event.key === "Enter" && !event.target.closest("button:not([role=option])")) { event.preventDefault(); choose(options()[picker.active]); }
    else if (event.target !== search && event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey) { event.preventDefault(); search.value += event.key; search.focus(); render(); }
  }, {signal: events.signal});
  document.addEventListener("pointerdown", event => { if (!popover.contains(event.target) && !trigger.contains(event.target)) closeProblemPicker(false); }, {capture: true, signal: events.signal});
  document.addEventListener("focusin", event => { if (!popover.contains(event.target) && event.target !== trigger) closeProblemPicker(false); }, {signal: events.signal});
  window.addEventListener("resize", position, {signal: events.signal});
  document.addEventListener("scroll", event => { if (!popover.contains(event.target)) position(); }, {capture: true, signal: events.signal});
  render(); search.focus();
}
function initProblemPickerButtons(host) {
  $$("[data-problem-picker]", host).forEach(button => {
    button.onclick = () => openProblemPicker(button);
    button.onkeydown = event => {
      if (["ArrowDown", "ArrowUp"].includes(event.key) || (event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey)) {
        event.preventDefault(); event.stopPropagation(); openProblemPicker(button);
        if (event.key.length === 1 && activeProblemPicker) {
          const search = $(".problem-search", activeProblemPicker.popover); search.value = event.key; search.dispatchEvent(new Event("input"));
        }
      }
    };
  });
}

function parameterSpec(raw) {
  const spec = {...(raw.json_schema || raw.anyOf?.find(value => value.type !== "null") || raw)};
  if (!spec.type && raw.kind) spec.type = raw.kind === "vertex_id" ? ["integer", "string"] : raw.kind;
  if (raw.choices?.length) spec.enum = raw.choices;
  for (const key of ["default", "minimum", "maximum"]) if (Object.hasOwn(raw, key)) spec[key] = raw[key];
  return spec;
}
function problemParameterFields(problem, contract) {
  const variant = contract?.plan_schema?.properties?.steps?.items?.oneOf?.find(value => value.properties?.problem?.const === problem);
  const card = contract?.cards?.find(value => value.id === problem);
  const catalog = S.problems.get(problem)?.parameters;
  const raw = variant?.properties?.parameters?.properties ?? catalog;
  const required = new Set(variant?.properties?.parameters?.required || []), specs = {};
  for (const [name, value] of Object.entries(raw || {})) {
    specs[name] = parameterSpec(value);
    const annotation = variant ? card?.parameters?.[name] : value;
    if (annotation?.required) required.add(name);
    if (!Object.hasOwn(specs[name], "default") && annotation && Object.hasOwn(annotation, "default")) specs[name].default = annotation.default;
  }
  return {variant, specs, required, source: variant ? "contract" : catalog && typeof catalog === "object" ? "catalog" : "missing"};
}
function resetPlanProblem(step, problem, contract) {
  if (step.problem === problem) return null;
  const fields = problemParameterFields(problem, contract), previous = step.parameters || {}, parameters = {};
  for (const name of fields.required) if (Object.hasOwn(fields.specs[name] || {}, "default") && !Object.hasOwn(step.bindings || {}, name)) {
    parameters[name] = J.parse(J.stringify(fields.specs[name].default));
  }
  step.problem = problem;
  step.parameters = parameters;
  return {problem, dropped: Object.keys(previous).filter(name => !Object.hasOwn(parameters, name)), source: fields.source};
}
function parameterResetHtml(reset) {
  if (!reset) return "";
  return `<p class="parameter-reset-note" role="status">Parameters reset for ${esc(shortProblemTitle(reset.problem))}${reset.dropped.length ? ` (${reset.dropped.length} dropped: ${esc(reset.dropped.join(", "))})` : ""}.</p>`;
}
function referenceOutsideContract(reference, schema) {
  if (!reference || !schema) return false;
  const variants = schema.oneOf || schema.anyOf || [schema];
  const field = Object.hasOwn(reference, "input") ? "input" : "port";
  const alternatives = variants.filter(value => value.properties?.[field]);
  if (!alternatives.length) return false;
  return alternatives.every(value => {
    const spec = value.properties[field], allowed = spec.enum || (Object.hasOwn(spec, "const") ? [spec.const] : null);
    return allowed && !allowed.includes(reference[field]);
  });
}
function planReferencesHtml(step, fields, index) {
  const input = fields.variant?.properties?.input, bindings = fields.variant?.properties?.bindings;
  const invalidInput = referenceOutsideContract(step.input, input);
  const invalidBindings = Object.entries(step.bindings || {}).some(([name, reference]) =>
    (bindings?.additionalProperties === false && !Object.hasOwn(bindings.properties || {}, name)) || referenceOutsideContract(reference, bindings?.properties?.[name]));
  return `<div class="plan-references">${[["input", "Input", step.input, invalidInput], ["bindings", "Bindings", step.bindings || {}, invalidBindings]].map(([field, label, value, invalid]) =>
    `<div class="plan-reference${invalid ? " reference-invalid" : ""}" data-reference-step="${index}" data-reference-field="${field}"><b>${label}</b><code>${esc(J.stringify(value))}</code><span class="reference-warning" ${invalid ? "" : "hidden"}>Review this field; validation explains the mismatch. Edit in Advanced JSON.</span></div>`).join("")}</div>`;
}
function markPlanReferenceIssues(issues) {
  for (const issue of issues || []) {
    if (issue.level !== "error") continue;
    const match = issue.message.match(/plan\/steps\/(\d+)\/(input|bindings)(?:\W|$)/);
    if (!match) continue;
    const field = $(`[data-reference-step="${match[1]}"][data-reference-field="${match[2]}"]`);
    if (field) { field.classList.add("reference-invalid"); $(".reference-warning", field).hidden = false; }
  }
}
function turnPlanRow(row) {
  return S.examples.find(plan => isPlan(plan) && !plan.deleted && (row.capture ?
    plan.capture?.turn_id === row.capture.turn_id && plan.capture?.session_id === row.capture.session_id : plan.group === row.group));
}
async function routePlanCorrection(ed, route) {
  const row = S.byId.get(ed.id), planRow = turnPlanRow(row), problem = (route.problems || route.operations || [])[0];
  if (!planRow?.workflow_plan?.steps?.length) throw new Error("No calculation in this turn");
  ed.relatedContracts ||= {};
  ed.relatedVersions ||= {};
  ed.relatedVersions[planRow.id] ||= targetVersions(planRow);
  const contract = ed.relatedContracts[planRow.id] ||= await api(`/api/editor?id=${encodeURIComponent(planRow.id)}`);
  const plan = J.parse(planJson(planRow.workflow_plan)), reset = resetPlanProblem(plan.steps[0], problem, contract);
  return {id: planRow.id, plan, reset, contract, versions: ed.relatedVersions[planRow.id]};
}
function renderRoutePlanCorrection(draft) {
  const host = $("#route-plan-reset");
  if (!host) return;
  if (!draft) { host.innerHTML = ""; return; }
  const fields = problemParameterFields(draft.plan.steps[0].problem, draft.contract);
  host.innerHTML = parameterResetHtml(draft.reset) + parameterSourceHtml(fields) + planReferencesHtml(draft.plan.steps[0], fields, 0);
}

function parameterSourceHtml(fields) {
  if (fields.source === "catalog") return '<p class="parameter-source">Parameter fields from the saved catalog. The recorded contract still determines whether the plan is valid.</p>';
  if (fields.source === "missing") return '<p class="parameter-missing">Parameters for this problem aren’t in the recorded contract. Edit in Advanced JSON.</p>';
  return "";
}

function correctionControlsHtml(e) {
  const ed = S.editing;
  if (isPlan(e)) return `<div class="correction-meta"><label>Status<select id="correction-status">${["ready", "needs_information", "unsupported"].map(s => `<option ${ed.status === s ? "selected" : ""}>${s}</option>`).join("")}</select></label><label>Message<input id="correction-message" value="${esc(ed.message || "")}"></label></div><div id="structured-plan"></div>`;
  if (e.schema === "AnalyticsRoute") {
    const value = J.parse(ed.text);
    return `<div class="route-problem-controls"><label>Problem and family ${problemPicker((value.problems || value.operations || [])[0], 'id="route-problem"')}</label><div data-expected-actions="${esc(e.id)}">${expectedActionsHtml(e)}</div></div><label class="check"><input type="checkbox" id="apply-route-plan" ${ed.applyRoutePlan ? "checked" : ""}> Apply the same problem to this turn’s plan when saving</label><div id="route-plan-reset"></div>`;
  }
  return "";
}

function renderStructuredPlan() {
  const host = $("#structured-plan"), ed = S.editing;
  if (!host || !ed) return;
  let plan;
  try { plan = J.parse(ed.text); } catch { host.textContent = "Fix the JSON in Advanced to use the structured editor."; return; }
  if (plan !== null && (!plan || !Array.isArray(plan.steps))) { host.textContent = "Fix the workflow plan in Advanced JSON to use the structured editor."; return; }
  host.innerHTML = (plan?.steps || []).map((step, index) => {
    if (!step || typeof step !== "object") return '<p class="attention">This step needs a workflow object. Edit in Advanced JSON.</p>';
    const fields = problemParameterFields(step.problem, ed.contract), specs = fields.specs;
    const reset = ed.parameterResets?.[index];
    return `<fieldset data-plan-step="${index}"><legend>${esc(step.id)} · ${esc(S.problems.get(step.problem)?.family || "")}</legend>${problemPicker(step.problem, `data-plan-problem="${index}"`)}
      ${reset?.problem === step.problem ? parameterResetHtml(reset) : ""}
      ${parameterSourceHtml(fields)}
      ${Object.entries(specs).map(([name, spec]) => {
        const present = Object.hasOwn(step.parameters || {}, name), value = step.parameters?.[name];
        const attrs = `data-plan-param="${esc(name)}" data-index="${index}" data-kind="${esc(Array.isArray(spec.type) ? "json" : spec.type)}"`;
        const omitted = `<option value="" disabled ${!present ? "selected" : ""}>${fields.required.has(name) ? "Required" : "Omitted"}${spec.default === undefined ? "" : ` (default: ${esc(J.stringify(spec.default))})`}</option>`;
        const input = spec.enum ? `<select ${attrs}>${omitted}${spec.enum.map(v => `<option value="${esc(J.stringify(v))}" ${J.stringify(v) === J.stringify(value) ? "selected" : ""}>${esc(String(v))}</option>`).join("")}</select>`
          : spec.type === "boolean" ? `<select ${attrs}>${omitted}<option value="true" ${value === true ? "selected" : ""}>true</option><option value="false" ${value === false ? "selected" : ""}>false</option></select>`
          : `<input ${attrs} type="${["integer", "number"].includes(spec.type) ? "number" : "text"}" ${spec.minimum != null ? `min="${spec.minimum}"` : ""} ${spec.maximum != null ? `max="${spec.maximum}"` : ""} step="${spec.type === "integer" ? "1" : "any"}" value="${esc(present ? typeof value === "object" ? J.stringify(value) : value : "")}" placeholder="${esc(spec.default === undefined ? "omitted" : `default: ${spec.default}`)}">`;
        return `<label class="parameter-field"><span>${esc(name)} <small>${esc(spec.type || "value")}${fields.required.has(name) ? " · required" : ""}${spec.minimum != null ? ` ≥ ${spec.minimum}` : ""}${spec.maximum != null ? ` ≤ ${spec.maximum}` : ""}</small></span>${input}<button type="button" class="link-btn" data-omit-param="${esc(name)}" data-index="${index}">Omit</button></label>`;
      }).join("")}${fields.source !== "missing" && !Object.keys(specs).length ? '<p class="muted">This problem has no literal parameters.</p>' : ""}${planReferencesHtml(step, fields, index)}</fieldset>`;
  }).join("") || '<p class="muted">No runnable plan. Set status and message separately.</p>';
  initProblemPickerButtons(host);
  markPlanReferenceIssues(ed.issues);
}

async function initCorrectionEditor(e) {
  if (!(isPlan(e) || e.schema === "AnalyticsRoute")) return;
  const ed = S.editing, ta = $("#output-editor");
  const changed = () => { ed.text = ta.value; ta.dispatchEvent(new Event("input")); };
  if (isPlan(e)) {
    $("#correction-status").onchange = event => { ed.status = event.target.value; changed(); };
    $("#correction-message").oninput = event => { ed.message = event.target.value; changed(); };
    if (!ed.contract) {
      try { ed.contract = await api(`/api/editor?id=${encodeURIComponent(e.id)}`); } catch (err) { fail(err); }
      if (S.editing !== ed) return;
    }
    renderStructuredPlan();
    const host = $("#structured-plan");
    host.onchange = event => {
      const target = event.target, plan = J.parse(ta.value);
      if (target.hasAttribute("data-plan-problem")) {
        const step = plan.steps[+target.dataset.planProblem];
        ed.parameterResets ||= {};
        ed.parameterResets[+target.dataset.planProblem] = resetPlanProblem(step, target.value, ed.contract);
      } else if (target.hasAttribute("data-plan-param")) {
        const step = plan.steps[+target.dataset.index], key = target.dataset.planParam;
        try { step.parameters[key] = target.tagName === "SELECT" || target.dataset.kind !== "string" ? J.parse(target.value) : target.value; delete step.bindings[key]; }
        catch { ed.parseError = `Enter a ${target.dataset.kind} value for ${key}, or choose Omit.`; updateEditorState(); return toast(ed.parseError, true); }
      } else return;
      ta.value = planJson(plan); changed(); renderStructuredPlan();
    };
    host.onclick = event => {
      const button = event.target.closest("[data-omit-param]");
      if (!button) return;
      const plan = J.parse(ta.value); delete plan.steps[+button.dataset.index].parameters[button.dataset.omitParam];
      ta.value = planJson(plan); changed(); renderStructuredPlan();
    };
  } else {
    initProblemPickerButtons($("#route-problem").parentElement);
    $("#route-problem").onchange = event => {
      const value = J.parse(ta.value), key = Object.hasOwn(value, "operations") ? "operations" : "problems";
      value[key] = [event.target.value];
      ta.value = planJson(value); changed();
    };
    $("#apply-route-plan").onchange = event => { ed.applyRoutePlan = event.target.checked; changed(); };
  }
}

async function openCaptureAccess() {
  const data = await api(`/api/capture-access?key=${encodeURIComponent(S.dataset.key)}`);
  $("#users-body").innerHTML = `<p>Sharing for ${esc(S.dataset.name)}. Reviewers can read, review and write notes. Editors can also correct targets.</p><ul>${Object.entries(data.grants).map(([name, grant]) => `<li>${esc(name)} · ${esc(grant.role)} · granted by ${esc(grant.by)} <button type="button" class="link-btn" data-revoke="${esc(name)}">Revoke</button></li>`).join("") || '<li>No shared accounts</li>'}</ul><label>Named account<select id="share-account">${data.accounts.filter(n => n !== S.me.username).map(n => `<option>${esc(n)}</option>`).join("")}</select></label><label>Access<select id="share-role"><option>reviewer</option><option>editor</option></select></label><button type="button" class="btn" id="grant-capture">Grant access</button>`;
  const save = async (username, role) => { try { await api("/api/capture-access", {key: S.dataset.key, username, role}); await openCaptureAccess(); } catch (err) { fail(err); } };
  $("#grant-capture").onclick = () => save($("#share-account").value, $("#share-role").value);
  $$("[data-revoke]").forEach(b => b.onclick = () => save(b.dataset.revoke, null));
  if (isAdmin()) {
    const button = document.createElement("button");
    button.type = "button"; button.className = "btn"; button.textContent = "Manage all accounts";
    button.onclick = () => openUsers(true);
    $("#users-body").append(button);
  }
  if (!$("#users-dialog").open) $("#users-dialog").showModal();
}
