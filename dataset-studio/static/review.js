"use strict";
// Human-facing review helpers. Model plan conversion happens only in the agent.
const isPlan = e => ["AnalyticsPlan", "AnalyticsPlanNormalized"].includes(e?.schema);
const humanOutput = e => isPlan(e) ? e.workflow_plan : e.output;
const convKeyOf = e => e.capture?.session_id || e.group;
const canEditTargets = () => S.captureRole !== "reviewer";
const canDeleteStep = e => isAdmin() || !e.capture;
const planJson = plan => J.stringify(plan, null, 2);
const outcomeLabel = value => ({ready: "Plan ready", options: "Calculations offered", "answer from saved facts": "Answer"}[value] || value.replace(/_/g, " "));

function planSummary(plan) {
  if (!plan) return "No runnable plan";
  return plan.steps.map(step => [step.problem, ...Object.entries(step.parameters || {}).map(([key, value]) => `${key} = ${J.stringify(value)}`),
    ...Object.entries({input: step.input, ...step.bindings}).filter(([, ref]) => ref.step).map(([key, ref]) => `${key} ← ${ref.step}.${ref.port}`)].join(" · ")).join(" → ") + ` · device ${plan.device}`;
}

function reviewBadges(rows) {
  const labels = new Set();
  for (const e of rows) {
    for (const f of e.capture?.feedback || []) {
      if (f.right_analysis === false) labels.add("Right analysis: No");
      const quality = f.answer_quality ?? f.rating;
      if (quality != null) labels.add(`Quality ${quality}/5`);
      for (const tag of f.failure_tags || []) labels.add(tag.replace(/_/g, " "));
    }
    if (skippedTop(e)) labels.add("skipped top card");
    if (e.capture?.has_expert_revision) labels.add("Expert revision");
    if (e.capture?.origin === "expert-revision") labels.add("expert-revision");
    if (e.stale) labels.add("Stale");
    if (e.kind === "edited") labels.add("Edited");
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
  if (!answer) return '<p class="muted">Answer not recorded.</p>';
  const cited = output?.source_ids || output?.fact_ids || answer.citations?.map(c => c.id) || answer.fact_ids || [];
  const sources = new Map();
  for (const fact of [...(answer.sources || []), ...(answer.facts || [])]) {
    const id = fact.id || fact.fact_id || fact.source_id;
    sources.set(id, {...sources.get(id), ...fact});
  }
  const text = answer.display_snapshot?.text ?? answer.text ?? [answer.lead, ...(answer.facts || []).filter(f => !cited.length || cited.includes(f.id)).map(f => f.text || f.statement)].filter(Boolean).join(" ");
  const selected = cited.map(id => [id, sources.get(id)]);
  const numbers = value => String(value).match(/[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?/g)?.map(n => n.replaceAll(",", "")) || [];
  const factNumbers = new Set(selected.flatMap(([, f]) => f ? numbers([f.statement || f.text || "", J.stringify(f.value ?? f.values ?? "")].join(" ")) : []));
  const unsupported = [...new Set(numbers(text).filter(n => !factNumbers.has(n)))];
  const displays = answer.display_snapshot || answer;
  const node = (tag, attrs = {}, value) => { const el = document.createElement(tag); for (const [key, val] of Object.entries(attrs)) el.setAttribute(key, val); if (value != null) el.textContent = value; return el; };
  const displayed = typeof window !== "undefined" && window.GraphMineMarkdown ? window.GraphMineMarkdown(text || "not recorded", node).outerHTML : esc(text || "not recorded");
  return `<div class="answer-evidence"><section><h4>The answer they saw</h4><div class="answer-text">${displayed}</div>
    ${[displays.table, displays.chart, ...(displays.tables || []), ...(displays.charts || [])].map(displaySpecHtml).join("")}
    ${unsupported.length ? `<p class="callout number-warning">Numbers not found in cited facts: ${unsupported.map(esc).join(", ")}</p>` : ""}</section>
    <section><h4>Cited facts and values</h4><ul class="fact-list">${selected.map(([id, f]) => `<li><code>${esc(id)}</code> ${f ? `${esc(f.statement || f.text || "")} <b>${esc(f.value === undefined ? f.values === undefined ? "" : J.stringify(f.values) : J.stringify(f.value))}</b>` : "not recorded"}</li>`).join("") || '<li class="muted">No citations recorded</li>'}</ul></section></div>`;
}

function captureTurns(c) {
  const map = new Map();
  for (const e of c.steps) {
    const key = e.capture?.turn_id || e.group;
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(e);
  }
  return [...map.values()].sort((a, b) => (a[0].capture?.asked_at || "").localeCompare(b[0].capture?.asked_at || ""));
}

function captureChatHtml(c) {
  const turns = captureTurns(c);
  S.chatTurns ||= {};
  const index = Math.min(S.chatTurns[c.key] || 0, turns.length - 1);
  S.chatTurns[c.key] = index;
  const rows = turns[index], cap = rows[0].capture;
  const planRow = rows.find(e => e.schema === "AnalyticsPlan") || rows.find(isPlan);
  const runs = cap.runs?.length ? cap.runs : [{revision: 1, mode: "normal", approved_plan: planRow?.workflow_plan}];
  const card = e => `<div class="chat-review-step" data-step="${esc(e.id)}"><b>${esc(STAGE_LABEL[e.schema])}</b> ${reviewBadge(e.review)} ${e.stale ? `<p class="callout">${esc(e.stale)}</p>` : ""}
    <button class="btn small" data-review-step="${esc(e.id)}">Review this step</button>
    ${S.editing?.id === e.id ? outputEditorHtml() : ""}</div>`;
  return `<div class="chat-navigation"><button class="btn" data-turn="-1" ${index === 0 ? "disabled" : ""}>Previous turn</button><b>Turn ${index + 1} of ${turns.length}</b><button class="btn" data-turn="1" ${index === turns.length - 1 ? "disabled" : ""}>Next turn</button>
    <span class="seg">${["chat", "tree", "pretty"].map(mode => `<button data-omode="${mode}" class="${S.outputMode === mode ? "on" : ""}">${{chat: "Chat", tree: "Tree", pretty: "JSON"}[mode]}</button>`).join("")}</span></div>
    ${graphContextHtml(cap)}<div class="card"><div class="card-head">Question</div><div class="card-body">${esc(cap.question || primaryQ(rows[0]))}</div></div>
    ${rows.filter(e => e.schema === "AnalyticsRoute").map(e => `<div class="card"><div class="card-body">${card(e)}<p>${esc(e.output?.message || "")}</p><p>${esc((e.output?.problems || e.output?.operations || []).join(" → "))}</p></div></div>`).join("")}
    ${choiceHtml({...cap, plan_approvals: []})}
    ${runs.map(run => {
      const answers = rows.filter(e => e.schema === "AnalyticsAnswer" && (e.capture.revision || 1) === run.revision);
      const saved = (cap.answers || []).find(a => (a.revision || 1) === run.revision && (!run.workflow_id || a.workflow_id === run.workflow_id)) || answers[0]?.capture.answer || (runs.length === 1 ? cap.answer : null);
      const expert = run.mode === "expert" && run.revision > 1;
      return `<div class="card revision-card"><div class="card-head">Run · revision ${esc(run.revision)} ${expert ? '<span class="chip">Expert revision · plan edited</span>' : ""}</div><div class="card-body">
        <p class="plan-summary">${esc(planSummary(run.approved_plan || run.proposed_plan || planRow?.workflow_plan))}</p>
        ${expert ? approvalHtml(run, planRow?.original_workflow_plan) : planRow ? card(planRow) + planDisplayHtml(planRow) : '<p>Model plan step not recorded</p>'}
        ${expert && run.approved_plan && planRow && canEditTargets() ? `<button class="btn primary" data-use-revision="${esc(run.workflow_id)}" data-revision="${run.revision}" data-original-plan="${esc(planRow.id)}">Use this plan as the correction</button>` : ""}
        ${answerEvidenceHtml(saved, answers[0]?.output)}${answers.map(card).join("")}</div></div>`;
    }).join("")}
    <div class="card turn-feedback"><div class="card-head">Feedback for this turn</div><ul class="card-body feedback-list">${feedbackHtml(cap.feedback) || '<li>No feedback recorded</li>'}</ul></div>`;
}

function correctionPatch(ed, value) {
  const e = S.byId.get(ed.id);
  return isPlan(e) ? {workflow_plan: value, status: ed.status, message: ed.message} : {output: value};
}

function problemPicker(value, attributes) {
  return `<input class="problem-picker" list="correction-problems" value="${esc(value || "")}" ${attributes} placeholder="Search problems or families" aria-label="Problem">`;
}

function correctionControlsHtml(e) {
  const ed = S.editing;
  const choices = `<datalist id="correction-problems">${[...S.problems.values()].map(p => `<option value="${esc(p.id)}">${esc(p.family || "")} · ${esc(p.name || p.id)}</option>`).join("")}</datalist>`;
  if (isPlan(e)) return `${choices}<div class="correction-meta"><label>Status<select id="correction-status">${["ready", "needs_information", "unsupported"].map(s => `<option ${ed.status === s ? "selected" : ""}>${s}</option>`).join("")}</select></label><label>Message<input id="correction-message" value="${esc(ed.message || "")}"></label></div><div id="structured-plan"></div>`;
  if (e.schema === "AnalyticsRoute") {
    const value = J.parse(ed.text);
    return `${choices}<label>Problem and family ${problemPicker((value.problems || value.operations || [])[0], 'id="route-problem"')}</label><label class="check"><input type="checkbox" id="apply-route-plan"> Apply the same problem to this turn’s plan when saving</label>`;
  }
  return "";
}

function renderStructuredPlan() {
  const host = $("#structured-plan"), ed = S.editing;
  if (!host || !ed) return;
  let plan;
  try { plan = J.parse(ed.text); } catch { host.textContent = "Fix the JSON in Advanced to use the structured editor."; return; }
  const variants = ed.contract?.plan_schema?.properties?.steps?.items?.oneOf || [];
  host.innerHTML = (plan?.steps || []).map((step, index) => {
    const variant = variants.find(v => v.properties.problem?.const === step.problem);
    const specs = variant?.properties?.parameters?.properties || {};
    return `<fieldset data-plan-step="${index}"><legend>${esc(step.id)} · ${esc(S.problems.get(step.problem)?.family || "")}</legend>${problemPicker(step.problem, `data-plan-problem="${index}"`)}
      ${Object.entries(specs).map(([name, raw]) => {
        const spec = {...(raw.anyOf?.find(s => s.type !== "null") || raw), ...(Object.hasOwn(raw, "default") ? {default: raw.default} : {})};
        const present = Object.hasOwn(step.parameters, name), value = step.parameters[name];
        const attrs = `data-plan-param="${esc(name)}" data-index="${index}" data-kind="${esc(Array.isArray(spec.type) ? "json" : spec.type)}"`;
        const omitted = `<option value="" disabled ${!present ? "selected" : ""}>Omitted${spec.default === undefined ? "" : ` (default: ${esc(J.stringify(spec.default))})`}</option>`;
        const input = spec.enum ? `<select ${attrs}>${omitted}${spec.enum.map(v => `<option value="${esc(J.stringify(v))}" ${J.stringify(v) === J.stringify(value) ? "selected" : ""}>${esc(String(v))}</option>`).join("")}</select>`
          : spec.type === "boolean" ? `<select ${attrs}>${omitted}<option value="true" ${value === true ? "selected" : ""}>true</option><option value="false" ${value === false ? "selected" : ""}>false</option></select>`
          : `<input ${attrs} type="${["integer", "number"].includes(spec.type) ? "number" : "text"}" ${spec.minimum != null ? `min="${spec.minimum}"` : ""} ${spec.maximum != null ? `max="${spec.maximum}"` : ""} step="${spec.type === "integer" ? "1" : "any"}" value="${esc(present ? typeof value === "object" ? J.stringify(value) : value : "")}" placeholder="${esc(spec.default === undefined ? "omitted" : `default: ${spec.default}`)}">`;
        return `<label class="parameter-field"><span>${esc(name)} <small>${esc(spec.type || "value")}${spec.minimum != null ? ` ≥ ${spec.minimum}` : ""}${spec.maximum != null ? ` ≤ ${spec.maximum}` : ""}</small></span>${input}<button type="button" class="link-btn" data-omit-param="${esc(name)}" data-index="${index}">Omit</button></label>`;
      }).join("")}${Object.keys(specs).length ? "" : '<p class="muted">No editable literal parameters in this recorded contract.</p>'}</fieldset>`;
  }).join("") || '<p class="muted">No runnable plan. Set status and message separately.</p>';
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
        step.problem = target.value;
        const variant = ed.contract?.plan_schema?.properties?.steps?.items?.oneOf?.find(v => v.properties.problem?.const === step.problem);
        const allowed = variant?.properties?.parameters?.properties || {};
        for (const key of Object.keys(step.parameters)) if (!Object.hasOwn(allowed, key)) delete step.parameters[key];
        for (const key of Object.keys(step.bindings)) if (!Object.hasOwn(allowed, key)) delete step.bindings[key];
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
    $("#route-problem").onchange = event => {
      const value = J.parse(ta.value), key = Object.hasOwn(value, "operations") ? "operations" : "problems";
      value[key] = [event.target.value];
      ta.value = planJson(value); changed();
    };
    $("#apply-route-plan").onchange = event => { ed.applyRoutePlan = event.target.checked; };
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
