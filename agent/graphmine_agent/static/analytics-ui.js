(() => {
  "use strict";
  const W = window.AnalyticsWire, $ = id => document.getElementById(id);
  const read = key => { try { return localStorage.getItem(key) || ""; } catch { return ""; } };
  const save = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private browsing */ } };
  const state = {base: read("graphmine.apiBase"), token: read("graphmine.apiToken"), caps: null, session: null, files: [], kinds: {}, active: "", mode: "normal", problem: "", record: null, result: null, cy: null, graph: null, selected: new Set(), port: null, rows: [], filtered: [], page: 0, previews: new Map(), poll: null, epoch: 0, busy: false, domains: [], workflows: [], events: [], eventCursor: 0, eventPoll: null, legacyMessages: [], view: "domains", planning: false, pendingQuestion: null, summaries: new Map()};
  // One store: an item being viewed is distinct from entities chosen for an action.
  state.selection = {scope: null, item: null, entities: new Set(), edges: new Set(), items: new Set()};
  for (const [alias, key] of [["selected", "entities"], ["selectedEdges", "edges"], ["selectedItems", "items"]]) {
    Object.defineProperty(state, alias, {get: () => state.selection[key], set: value => { state.selection[key] = value || new Set(); }, configurable: true});
  }
  const api = window.GraphMineTransport({state, W});
  const PAGE = 30;
  const eventIndex = window.GraphMineEventIndex(), messageNodes = window.GraphMineKeyedNodes();
  const graphView = window.GraphMineGraphView(W);
  let capabilityVersion = 0;
  let historyPage = null, historyLoading = false, historyError = "", historyRead = null, historyGeneration = 0, unreadMessages = false;
  let turnNumbers = new Map();
  let manualWorkflows = null, savedLoaded = false;
  const legacyKey = row => row.kind === "result.saved" && row.result_id ? `result:${row.result_id}` : row.id || [row.turn_id || row.created_at || row.message, row.role, row.kind].join(":");
  function mergeHistory(value) {
    state.legacyMessages = [...new Map([...state.legacyMessages, ...(value.messages || [])].map(row => [legacyKey(row), row])).values()]
      .sort((a, b) => (a.created_at || "").localeCompare(b.created_at || ""));
    eventIndex.add(value.events || []); state.events = eventIndex.all();
    const metadata = value.timeline || value;
    for (const [turn, number] of Object.entries(metadata.turn_numbers || {})) turnNumbers.set(turn, number);
    if (metadata.manual_workflow_ids) for (const id of metadata.manual_workflow_ids) manualWorkflows?.add(id);
  }
  function historyControls() {
    $("conversation-history").hidden = !historyPage?.has_more && !historyLoading && !historyError && !unreadMessages;
    $("load-older-messages").hidden = !historyPage?.has_more && !historyError;
    $("load-older-messages").disabled = historyLoading;
    $("load-older-messages").textContent = historyError ? "Retry older messages" : "Load older messages";
    $("conversation-history-status").textContent = historyLoading ? "Loading earlier conversation…" : historyError;
    $("show-latest-messages").hidden = !unreadMessages;
  }
  function scrollToLatest() {
    const last = $("messages").lastElementChild, scroll = $("conversation-scroll");
    const requested = document.activeElement === $("show-latest-messages");
    if (last && state.view === "chat") scroll.scrollTo({top: scroll.scrollTop + last.getBoundingClientRect().bottom - scroll.getBoundingClientRect().bottom + 16, behavior: "instant"});
    unreadMessages = false; historyControls();
    if (requested && last) { last.tabIndex = -1; last.focus({preventScroll: true}); }
  }
  async function loadOlderMessages() {
    if (!state.session || historyLoading || !historyPage?.next_cursor) return;
    historyRead?.abort(); historyRead = new AbortController();
    const generation = ++historyGeneration, controller = historyRead, session = state.session.id;
    const current = () => !controller.signal.aborted && generation === historyGeneration && state.session?.id === session;
    const scroll = $("conversation-scroll"), top = scroll.getBoundingClientRect().top;
    const anchor = [...$("messages").children].find(item => item.getBoundingClientRect().bottom >= top);
    const anchorTop = anchor?.getBoundingClientRect().top;
    const focused = document.activeElement === $("load-older-messages");
    historyLoading = true; historyError = ""; historyControls();
    try {
      const page = await api(`/api/sessions/${encodeURIComponent(session)}/conversation-page?${new URLSearchParams({limit: 30, before: historyPage.next_cursor})}`, {signal: controller.signal});
      if (!current()) return;
      mergeHistory(page); historyPage = page;
      $("messages").setAttribute("aria-live", "off");
      renderConversation({preserveScroll: true}); renderActivity();
      historyLoading = false; historyControls();
      if (anchor?.isConnected) scroll.scrollTop += anchor.getBoundingClientRect().top - anchorTop;
      if (focused && [document.body, $("load-older-messages")].includes(document.activeElement)) {
        if (historyPage.has_more) $("load-older-messages").focus({preventScroll: true});
        else if (anchor?.isConnected) { anchor.tabIndex = -1; anchor.focus({preventScroll: true}); }
      }
      requestAnimationFrame(() => $("messages").setAttribute("aria-live", "polite"));
    } catch (error) {
      if (!current() || error.name === "AbortError") return;
      historyError = `Earlier messages could not be loaded. ${error.message}`;
    } finally { if (current()) { historyLoading = false; historyControls(); } }
  }
  $("load-older-messages").addEventListener("click", loadOlderMessages);
  $("show-latest-messages").addEventListener("click", scrollToLatest);
  function workflowIndex() {
    const byTurn = new Map();
    for (const record of state.workflows) if (record.planning_turn_id) byTurn.set(record.planning_turn_id, record);
    if (state.record?.planning_turn_id) byTurn.set(state.record.planning_turn_id, state.record);
    return byTurn;
  }
  function outcomeKey(record) {
    return record ? [record.id, record.revision, record.status, record.steps, record.error, progressText(record),
      eventIndex.answer(record), state.summaries.get(record.id), record.id === state.workflows.at(-1)?.id, capabilityVersion].map(value => value ?? null) : null;
  }
  let commands, templates;
  let resultViews, databaseWorkspace, exploration, resultContext, visualization;
  function viewScope() {
    const step = $("result-step").value, port = $("result-port").value;
    if (state.record && state.result && step && port) return {file_id: null, result: {workflow_id: state.record.id, revision: state.record.revision, step, port, index: state.resultView?.index ?? null, context: Boolean(state.resultView?.context)}};
    return state.active ? {file_id: state.active, result: null} : null;
  }
  let connectionGeneration = 0;
  let capabilitiesLoading = false;
  let capabilitiesController = null;
  let sessionLoading = false, workflowTarget = null;
  let sessionController = new AbortController(), workflowController = null;
  let projectionSchemaGeneration = 0;
  const navigation = window.GraphMineNavigation({state, $, openSession, openWorkflow, renderGraph,
    getDatabase: () => databaseWorkspace,
    isSessionLoading: () => sessionLoading, getWorkflowTarget: () => workflowTarget});
  const {route, showPage, go, applyRoute} = navigation;
  const polling = window.GraphMinePolling({state, readScope, getSignal: () => workflowController?.signal || sessionController.signal,
    syncConversation, renderWorkflow, renderConversation, loadSaved, loadResults, showWorkflowSync, go, notice: (...args) => notice(...args)});
  const {pollConversation, pollWorkflow} = polling;
  const descriptions = {normal: "Ask in your own words, choose a calculation, then GraphMine checks and runs it.", expert: "Inspect and edit the workflow yourself before running it."};
  const friendly = {requested_k: "Minimum connections inside the core", k: "Group size (k)", source: "Starting point", source_vertex: "Starting point", sink: "Destination", target: "Destination", target_vertex: "Comparison point", sources: "Starting points", seeds: "Required starting points", seed_vertices: "Starting points", vertices_or_seeds: "Selected vertices or starting points", connectivity_mode: "Meaning of connected", weight_mode: "How to use connection weights", result_limit: "Maximum results to list", mode: "Result to return", radius: "Maximum connection steps", depth_limit: "Maximum connection steps", quality: "Solution quality", objective: "Objective to optimize"};
  const choiceNames = {enumerate: "List each result", count: "Count only", edge_weight: "Use edge weights", unweighted: "Treat each connection equally", weakly_connected: "Connected when direction is ignored", strongly_connected: "Every member can reach every other member", induced: "Connections within the selected vertices", ego: "Neighborhood around the selected vertices", exact: "Exact", heuristic: "Heuristic"};
  const title = value => friendly[value] || String(value).replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
  const display = value => value === null ? "—" : typeof value === "object" ? W.stringify(value) : typeof value === "string" ? value : String(value);
  const {node, notice, renderDomains} = window.GraphMineRendering({state, $, onDomain: domain => runAction(async () => {
    // Without a chosen name, the first question titles the conversation.
    const session = await api("/api/sessions", {method: "POST", body: W.stringify({domain_id: domain.id, title: $("session-name").value.trim() || null})});
    await openSession(session.id); history.pushState(null, "", route("chat")); await loadSessions();
  })});
  const {parameterControl, parametersFrom, bindingsFrom} = window.GraphMineControls({state, W, node, refs, title, choiceNames});
  const sessionHistory = window.GraphMineSessionHistory({state, api, node, notice, onAction: sessionAction});
  function readScope(signal = sessionController.signal) {
    const epoch = state.epoch;
    return window.GraphMineAsync.readScope({api, signal, current: () => epoch === state.epoch});
  }
  function activeFile() { return state.files.find(f => f.id === state.active); }
  function clearResults(message = "Waiting for a completed calculation.") {
    resultViews?.clear();
    resultContext?.clear();
    if (state.record) state.summaries.delete(state.record.id);
    state.result = null; state.port = null; state.rows = []; state.selected.clear();
    state.flowRows = null; state.remote = null; state.pageRows = []; state.pagePositions = []; state.page = 0; clearTimeout(state.remoteTimer);
    state.remoteLoading = false; state.remoteError = null;
    state.groups = []; state.groupMembership = new Map(); state.groupFilter = ""; state.groupsOverlap = false; state.groupNoun = "group";
    state.groupMemberships = new Map(); state.groupSummary = null; state.groupsTruncated = false;
    state.fullMemberships = new Map(); state.membershipRequest = null; state.groupPort = null;
    $("result-controls").hidden = true; $("download-result").disabled = true; $("raw-details").hidden = true;
    $("result-completeness").textContent = message; $("result-completeness").classList.remove("incomplete");
    renderOutput(); renderGraph(state.previews.get(state.active) || null);
  }
  function refs() {
    const value = {};
    const primary = state.files.find(file => file.id === state.active && !isSecondary(file)) || state.files.find(file => !isTable(file) && !isSecondary(file));
    for (const [index, file] of state.files.entries()) {
      if (isTable(file)) continue;
      if (state.pendingSelectionInput === state.active && file.id !== state.active && !isSecondary(file)) continue;
      if (file.id !== state.active && !state.kinds[file.id]) continue;
      const kind = state.kinds[file.id] || "graph";
      value[file.id === primary?.id ? "main" : `data_${index + 1}`] = {file_id: file.id, kind,
        ...(kind === "graph" ? {role: isSecondary(file) ? file.role : "graph"} : {})};
    }
    return value;
  }
  function card(id) { return state.caps?.problems.find(c => c.id === id); }
  function isSecondary(file) { return ["query_graph", "motif"].includes(file?.role); }
  function isTable(file) { return file.role === "attachment" && (file.provenance?.kind === "table" || file.original_name.toLowerCase().endsWith(".csv")); }
  function methodName(id) { return card(id)?.title || title(String(id).replaceAll("-", " ")); }
  const portNames = {vertex_groups: "groups of vertices", vertex_partition: "partition", vertex_scores: "score per vertex", edge_scores: "score per connection", vertex_set: "vertices", edge_set: "connections", scalar: "value", graph: "graph", table: "table", path_set: "paths", cross_graph_mapping: "matching between graphs", pattern_collection: "patterns"};
  // Charts show four significant figures; the exact value stays in tables and downloads.
  const compact = value => typeof value === "number" && !Number.isInteger(value) ? String(Number(value.toPrecision(4))) : display(value);
  function capable(c) { const device = $("device").value; return device === "auto" ? c.execution.cpu || c.execution.gpu : c.execution[device]; }
  const qualityDescriptions = {
    exact: "Exact — establishes the declared result or optimum",
    heuristic: "Heuristic — no guarantee of a global optimum",
    approximate: "Approximate — uses the method's declared approximation guarantees",
    numerical: "Numerical — subject to floating-point precision and convergence",
    stochastic: "Stochastic — produces sampled results",
    learned_estimate: "Learned estimate — predicted from the model",
    statistical_estimate: "Statistical estimate — subject to sampling uncertainty",
    parameter_dependent: "Quality depends on the selected parameters",
    backend_dependent: "Quality depends on the selected backend; reported with the result",
  };
  function plannedQuality(selected, parameters = {}, bindings = {}) {
    if (!selected) return "Quality will be shown when the calculation metadata loads";
    const spec = selected.parameters?.solution_quality;
    const requested = bindings.solution_quality ? null : parameters.solution_quality ?? spec?.default;
    let profile = selected.quality;
    if (["exact", "parameter_dependent"].includes(profile)) {
      if (bindings.solution_quality) profile = "parameter_dependent";
      else if (["exact", "heuristic", "approximate"].includes(requested)) profile = requested;
    }
    let label = qualityDescriptions[profile] || title(profile || "unspecified");
    if (bindings.solution_quality) label += ". Solution quality is supplied by a workflow input";
    else if (requested && requested !== profile) label += `. Requested solution quality: ${title(requested)}`;
    return label;
  }
  const activity = window.GraphMineActivity({state, api, node, W, methodName, qualityDescriptions, plannedQuality, formatAnswer: answerText, route, notice, onChange: renderActivity});
  const analysisMode = mode => mode === "normal" ? "normal" : "expert";
  function setMode(mode) {
    mode = analysisMode(mode);
    state.mode = mode;
    document.querySelectorAll("[data-mode]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.mode === mode)));
    $("mode-description").textContent = descriptions[mode];
    $("expert-panel").hidden = mode !== "expert";
    $("use-problem").textContent = mode === "normal" ? "Run this analysis" : "Build a plan to review";
    if (state.session) save(`graphmine.mode.${state.session.id}`, mode);
    if (mode === "expert" && !$("plan-editor").value) loadEditor();
    renderActivity();
  }
  function updateControls() {
    const controls = ["plan-question", "use-problem", "save-editor", "sample-data", "welcome-sample", "data-upload", "chat-domain-label", "nav-new-chat", "active-input", "upload-kind", "upload-role", "device"];
    controls.forEach(id => $(id).disabled = state.busy);
    document.querySelectorAll("[data-mode]").forEach(button => button.disabled = state.busy);
    ["plan-question", "use-problem", "save-editor", "problem-select", "device", "approve-plan"].forEach(id => $(id).disabled = state.busy || !state.caps);
    $("plan-question").disabled = state.busy || (!commands?.isCommand($("question").value) && (!state.caps || state.caps.question_planner_enabled === false));
    commands?.update();
  }
  function requireCapabilities() {
    if (!state.caps) throw new Error(capabilitiesLoading ? "Calculations are still loading. Please try again shortly." : "Calculations are unavailable. Reconnect to try again.");
  }
  async function runAction(fn) {
    if (state.busy) return;
    state.busy = true;
    updateControls();
    try { await fn(); notice.clearError?.(); } catch (error) { if (error.name !== "AbortError") notice(error.message, true); }
    finally { state.busy = false; updateControls(); }
  }
  function loadSessions() { return sessionHistory.load(); }
  function renderSessions() { sessionHistory.render(); }
  async function sessionAction(session, action) {
    let changes;
    if (action === "rename") { const name = prompt("Rename this conversation", session.title || ""); if (name === null) return; changes = {title: name.trim() || null}; }
    else if (action === "archive") changes = {archived: !session.archived};
    else if (action === "delete" && !confirm("Delete this conversation with its uploads, results and history? This cannot be undone.")) return;
    await runAction(async () => {
      if (action === "delete") {
        await api(`/api/sessions/${encodeURIComponent(session.id)}`, {method: "DELETE"});
        if (state.session?.id === session.id) { location.hash = ""; await openSession(""); }
        notice("The conversation was deleted.");
      } else {
        const updated = await api(`/api/sessions/${encodeURIComponent(session.id)}`, {method: "PATCH", body: W.stringify(changes)});
        if (state.session?.id === session.id) { state.session = updated; $("workspace-title").textContent = updated.title || "New conversation"; $("results-session-title").textContent = updated.title || "Your conversation"; }
      }
      await loadSessions();
    });
  }
  async function ensureSession() {
    if (!state.session) throw new Error("Choose a domain to start your conversation.");
    return state.session;
  }
  async function openSession(id, workflowId = null) {
    exploration?.leave(); databaseWorkspace?.clearExploration();
    clearTimeout(state.poll); clearTimeout(state.eventPoll); state.epoch++;
    polling.resetWorkflow();
    sessionController.abort(); workflowController?.abort();
    sessionController = new AbortController(); workflowController = null; workflowTarget = null;
    const reads = readScope(); sessionLoading = Boolean(id);
    state.session = null; state.files = []; state.kinds = {}; state.active = ""; state.record = null; state.previews.clear();
    $("upload-role").value = "graph";
    historyRead?.abort(); historyGeneration++; historyPage = null; historyLoading = false; historyError = ""; unreadMessages = false; turnNumbers = new Map(); historyControls();
    manualWorkflows = null; savedLoaded = false; state.eventBacklog = false;
    eventIndex.reset(); messageNodes.clear();
    state.events = eventIndex.all(); state.workflows = []; state.eventCursor = 0; state.legacyMessages = []; state.pendingQuestion = null; state.lastChatKey = null; state.summaries.clear();
    $("workflow-panel").hidden = true; $("plan-editor").value = "";
    setDataOpen(false);
    notice(""); clearResults("Upload a graph in Chat to preview its connections here.");
    if (!id) { showPage("domains"); renderConversation(); renderSessions(); return true; }
    try {
      const workspace = await reads.get(`/api/sessions/${encodeURIComponent(id)}/workspace?history_limit=30`);
      state.session = workspace.session;
      state.neo4jBackend = workspace.active_backend;
      renderSessions();
      state.files = workspace.files.filter(f => ["graph", "query_graph", "motif", "attachment"].includes(f.role));
      state.legacyMessages = workspace.messages;
      historyPage = workspace.timeline || null;
      manualWorkflows = historyPage?.manual_workflow_ids ? new Set(historyPage.manual_workflow_ids) : null;
      turnNumbers = new Map(Object.entries(historyPage?.turn_numbers || {})); historyControls();
      state.feedbackCount = workspace.feedback_count || 0;
      eventIndex.reset(workspace.events); state.events = eventIndex.all();
      state.eventCursor = historyPage?.event_cursor ?? state.events.reduce((latest, event) => event.sequence > latest ? event.sequence : latest, 0);
      const domain = state.domains.find(row => row.id === state.session.domain_id);
      $("chat-domain-label").textContent = domain?.name || "Your conversation";
      $("device").value = read(`graphmine.device.${id}`) || "auto";
      $("workspace-title").textContent = state.session.title || "New conversation";
      $("results-session-title").textContent = state.session.title || "Your conversation";
      try { state.kinds = W.parse(read(`graphmine.inputKinds.${id}`) || "{}"); } catch { state.kinds = {}; }
      for (const file of state.files) {
        if (file.provenance?.kind) state.kinds[file.id] = file.provenance.kind;
        else if (file.role !== "attachment") state.kinds[file.id] = "graph";
      }
      state.active = state.files.find(file => !isTable(file) && !isSecondary(file))?.id || "";
      const remembered = await exploration?.open(id, sessionController.signal);
      if (!reads.current()) return false;
      const rememberedInput = state.files.find(file => file.id === remembered?.active_file_id && !isTable(file) && !isSecondary(file));
      if (rememberedInput) state.active = rememberedInput.id;
      setMode(read(`graphmine.mode.${id}`) || "normal");
      showPage("chat"); renderFiles(); await loadSaved();
      if (!reads.current()) return false;
      if (workflowId && !state.workflows.some(record => record.id === workflowId)) throw new Error("This analysis is not part of the selected conversation.");
      const rememberedWorkflow = remembered?.view?.result?.workflow_id;
      const initialWorkflow = workflowId || (remembered ? rememberedWorkflow : state.workflows.at(-1)?.id);
      if (initialWorkflow && state.workflows.some(record => record.id === initialWorkflow)) await openWorkflow(initialWorkflow);
      else if (state.active) await previewActive();
      if (!reads.current()) return false;
      if (rememberedInput && (!workflowId || workflowId === rememberedWorkflow)) { state.active = rememberedInput.id; renderFiles(); }
      exploration?.ready();
      renderConversation(); renderActivity(); pollConversation();
      return true;
    } catch (error) {
      if (!reads.current() || error.name === "AbortError") return false;
      throw error;
    } finally { if (reads.current()) sessionLoading = false; }
  }
  function messageElement(role, message, label = "") {
    const article = node("article", {class: `chat-message ${role}`}), bubble = node("div", {class: "chat-bubble"});
    article.append(node("div", {class: "chat-avatar", "aria-hidden": "true"}, role === "user" ? "You" : "G"));
    if (label) bubble.append(node("span", {class: "chat-label"}, label));
    if (message) bubble.append(node("p", {}, message));
    article.append(bubble);
    return {article, bubble};
  }
  const elapsedText = started => {
    const seconds = Math.max(0, Math.round((Date.now() - started) / 1000));
    return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
  };
  let elapsedTimer = null;
  function tickElapsed() {
    const clocks = document.querySelectorAll(".planning-elapsed[data-started]");
    for (const clock of clocks) clock.textContent = elapsedText(Number(clock.dataset.started));
    if (!clocks.length) { clearInterval(elapsedTimer); elapsedTimer = null; }
    else if (!elapsedTimer) elapsedTimer = setInterval(tickElapsed, 1000);
  }
  function modelWaking(turn) {
    return eventIndex.turn(turn).findLast(event => event.type === "workflow.planning")?.payload.status === "waking";
  }
  function planningNode(chats) {
    const asked = chats.at(-1)?.payload.role === "user" ? chats.at(-1) : null;
    const turn = state.pendingQuestion?.id || asked?.payload.turn_id || null;
    const started = state.pendingQuestion?.startedAt || Date.parse(asked?.created_at || "") || Date.now();
    const waking = modelWaking(turn);
    return messageNodes.item("planning", W.stringify([turn, started, waking]), () => {
      const item = messageElement("assistant", waking ? "Waking the model…" : "Working on your question…", "GraphMine");
      item.article.classList.add("planning-progress");
      const footer = node("p", {class: "planning-footer"});
      footer.append(node("small", {class: "planning-elapsed", "data-started": String(started)}, elapsedText(started)));
      if (turn) {
        const stop = node("button", {class: "quiet", type: "button", "data-stop-planning": turn}, "Stop");
        stop.addEventListener("click", () => stopPlanning(turn, stop));
        footer.append(stop);
      }
      item.bubble.append(footer);
      return item.article;
    });
  }
  async function stopPlanning(turn, button) {
    button.disabled = true; button.textContent = "Stopping…";
    try {
      await api(`/api/sessions/${encodeURIComponent(state.session.id)}/analytics/plan/${encodeURIComponent(turn)}/cancel`, {method: "POST"});
    } catch (error) {
      button.disabled = false; button.textContent = "Stop";
      notice(error.message, true);
    }
  }
  function answerText(answer, record) {
    if (!answer) return "";
    if (answer.display_snapshot) return answer.display_snapshot.text;
    let text = answer.text || [answer.lead, ...(answer.facts || []).filter(fact => !answer.fact_ids?.length || answer.fact_ids.includes(fact.id)).map(fact => fact.text || fact.statement)].filter(Boolean).join(" ");
    const problems = record?.validation?.plan?.steps?.map(step => step.problem) || [];
    for (const fact of answer.facts || []) {
      const fragment = fact.text || fact.statement?.replace(`${fact.problem_title}: `, "");
      if (!fragment) continue;
      let sentence = fragment;
      if (/^exact, so it establishes/.test(fragment)) sentence = "The result is exact.";
      else if (/^(?:a heuristic|approximate|a numerical calculation|randomized)/.test(fragment)) sentence = `The result is ${fragment}`;
      else if (/^returned (.+) bicliques\.$/.test(fragment) && problems.includes("maximal-bicliques")) sentence = fragment.replace(/^returned (.+) bicliques\.$/, "Found $1 maximal bicliques.");
      else if (/^count is (.+)\.$/.test(fragment) && problems.includes("maximal-biclique-counting")) sentence = fragment.replace(/^count is (.+)\.$/, "Found $1 maximal bicliques.");
      else if (problems.includes("motif-counting") && fact.kind === "value") sentence = fragment;
      else sentence = fragment.replace(/^./, c => c.toUpperCase());
      text = text.replaceAll(fact.statement || fragment, sentence).replaceAll(fragment, sentence);
    }
    return activity.clean(text, answer).replace(/^Here (?:are the results|is what the saved result shows)\.\s*/i, "").replace(/\n+/g, " ").trim();
  }
  function appendAnswer(bubble, answer, record) {
    if (answer?.notice) bubble.append(node("p", {class: "answer-pending", role: "status"}, answer.notice));
    const text = answerText(answer, record);
    if (text) { const body = activity.markdown(text, answer); body.classList.add("grounded-answer"); bubble.append(body); }
    const sources = answer?.sources || [];
    const turn = record?.planning_turn_id || answer?.turn_id;
    for (const [index, source] of sources.filter(source => ["doc", "web", "contract"].includes(source.kind)).entries()) {
      const citation = node("button", {type: "button", class: "inline-citation", "aria-label": `Source ${index + 1}: ${source.title || "Documentation"}`}, `[${index + 1}]`);
      citation.addEventListener("click", () => activity.open(turn, "sources", source.id, citation));
      (bubble.querySelector(".grounded-answer p:last-child") || bubble).append(citation);
    }
  }
  function appendFooter(bubble, record, turn, answer = null) {
    record ||= state.workflows.find(workflow => workflow.id === answer?.workflow_id);
    const footer = node("div", {class: "answer-footer"});
    const results = Object.values(record?.steps || {});
    const quality = [...new Set(results.map(result => result.quality).filter(Boolean))];
    const devices = [...new Set(results.map(result => result.backend?.device?.toUpperCase()).filter(Boolean))];
    const checks = [];
    if (quality.length) checks.push(quality.map(title).join(" / "));
    if (devices.length) checks.push(devices.join(" / "));
    if (answer?.grounding?.method === "model_reviewed_paraphrase") checks.push("Definitions reviewed ✓");
    else if (record?.validation?.workflow_hash || answer?.grounding?.checked) checks.push("Validated ✓");
    if (checks.length) footer.append(node("small", {class: "answer-validation"}, checks.join(" · ")));
    if (record?.status === "completed" || results.some(result => result.status === "completed")) footer.append(node("a", {class: "result-link", href: route("results", record.id)}, "View results →"));
    if (record && !["queued", "running"].includes(record.status)) {
      const edit = node("button", {class: "quiet", type: "button", "data-edit-workflow": record.id}, "Edit plan");
      edit.addEventListener("click", () => runAction(() => editWorkflowPlan(record, turn)));
      footer.append(edit);
    }
    if (turn) { const details = node("button", {class: "quiet answer-details", type: "button", "data-activity-turn": turn}, "Details"); details.addEventListener("click", () => activity.open(turn, null, null, details)); footer.append(details); }
    bubble.append(footer);
  }
  function appendSuggestions(bubble, answer, record) {
    if (!answer?.suggestions?.length || !record) return;
    const choices = node("div", {class: "reply-choices answer-suggestions", "aria-label": "Suggested next questions"});
    choices.append(node("small", {}, "Suggested next questions"));
    for (const suggestion of answer.suggestions) {
      const text = typeof suggestion === "string" ? suggestion : suggestion.text;
      const button = node("button", {class: "quiet", type: "button", "data-suggestion": text}, text);
      button.addEventListener("click", () => askAbout(record, text, typeof suggestion === "string" ? null : suggestion.action || null)); choices.append(button);
    }
    bubble.append(choices);
  }
  function appendOutcome(bubble, record) {
    const status = {completed: "Analysis complete", awaiting_review: "Ready for your review", ready: "Ready for your review", queued: "Your calculation is queued", running: "Your calculation is running", failed: "The calculation failed", interrupted: "The calculation was interrupted", cancelled: "The calculation was cancelled"}[record.status] || title(record.status);
    const answer = eventIndex.answer(record);
    if (answer) { appendAnswer(bubble, answer, record); if (answer.pending) bubble.append(node("p", {class: "answer-pending", role: "status"}, "Writing a summary…")); }
    else bubble.append(node("p", {class: "workflow-outcome"}, state.summaries.get(record.id) || `${status}. ${record.error?.message || ""}`));
    if (["ready", "awaiting_review", "failed", "interrupted", "cancelled"].includes(record.status)) {
      const button = node("button", {class: "quiet", type: "button"}, ["ready", "awaiting_review"].includes(record.status) ? "Review this plan" : "Inspect this analysis");
      button.addEventListener("click", () => runAction(async () => { await openWorkflow(record.id); go("chat"); $("workflow-panel").scrollIntoView({block: "nearest"}); })); bubble.append(button);
    }
  }
  let clarificationKey = "", clarificationRow = null;
  function renderClarification(chats) {
    const latest = chats.at(-1)?.payload;
    clarificationRow = latest?.role === "assistant" && latest.status === "needs_information" ? latest : null;
    const panel = $("clarification-panel"), question = $("question");
    const key = W.stringify([clarificationRow, state.planning]);
    if (key === clarificationKey) return;
    clarificationKey = key;
    panel.replaceChildren(); panel.hidden = !clarificationRow;
    question.placeholder = clarificationRow ? "Type your answer, or choose an option above…" : "Ask about your network, or type / for commands…";
    question.setAttribute("aria-label", clarificationRow ? "Your answer" : "Message GraphMine");
    if (!clarificationRow) { question.removeAttribute("aria-describedby"); return; }
    const row = clarificationRow, pending = row.pending_question;
    const heading = node("div", {class: "clarification-heading"});
    heading.append(node("small", {}, "QUESTION FOR YOU"));
    if (pending?.id) {
      const cancel = node("button", {type: "button", class: "quiet", "data-cancel-clarification": pending.id}, "Cancel");
      cancel.disabled = state.planning;
      cancel.addEventListener("click", () => replyWith("Cancel this question.", row, null, true));
      heading.append(cancel);
    }
    panel.append(heading, node("p", {id: "clarification-question", class: "clarification-question", "aria-live": "polite"}, row.message));
    question.setAttribute("aria-describedby", "clarification-question");
    const choices = node("div", {class: "reply-choices", role: "group", "aria-label": "Suggested answers"});
    const selectedPatterns = new Set();
    const labels = pending?.multi_select ? pending.choices.map(choice => choice.label) : row.choices || [];
    for (const [index, label] of labels.entries()) {
      const choice = pending?.choices?.find(choice => choice.label === label);
      if (pending?.multi_select && choice?.action === "binding") {
        const wrapper = node("label"), checkbox = node("input", {type: "checkbox", "data-pattern-choice": choice.id});
        checkbox.disabled = state.planning;
        checkbox.addEventListener("change", () => checkbox.checked ? selectedPatterns.add(choice.id) : selectedPatterns.delete(choice.id));
        wrapper.append(checkbox, document.createTextNode(label)); choices.append(wrapper); continue;
      }
      const button = node("button", {class: "clarification-choice", type: "button", "data-choice": label}, label);
      button.prepend(node("span", {class: "clarification-number", "aria-hidden": "true"}, String(index + 1)));
      button.disabled = state.planning;
      button.addEventListener("click", () => replyWith(label, row, choice));
      choices.append(button);
    }
    if (pending?.multi_select && pending.choices.some(choice => choice.action === "binding")) {
      const use = node("button", {type: "button", class: "primary"}, "Use selected motifs");
      use.disabled = state.planning;
      use.addEventListener("click", () => {
        if (selectedPatterns.size) replyWith(pending.choices.filter(choice => selectedPatterns.has(choice.id)).map(choice => choice.filename).join(", "), row, {ids: [...selectedPatterns]});
      });
      choices.append(use);
    }
    panel.append(choices);
    if (pending?.answer_error) panel.append(node("p", {class: "clarification-error", role: "alert"}, pending.answer_error));
    panel.append(node("small", {class: "muted"}, "Choose an option or write your own answer below."));
  }
  function renderConversation({preserveScroll = false} = {}) {
    renderSelectionChip();
    const scroll = $("conversation-scroll"), lastMessage = $("messages").lastElementChild;
    const messageBottom = lastMessage?.getBoundingClientRect().bottom, viewport = scroll.getBoundingClientRect();
    const atBottom = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 90 || messageBottom >= viewport.top && messageBottom <= viewport.bottom + 90;
    const container = $("messages"), records = workflowIndex();
    const ordered = [];
    const annotations = new Map(state.legacyMessages.filter(row => row.kind === "feedback.summary").map(row => [row.turn_id, row.message]));
    for (const [index, row] of state.legacyMessages.entries()) if (row.message && row.kind !== "workflow.chat") {
      if (row.kind === "feedback.summary" || row.kind === "feedback_command.request" || row.kind === "feedback_command.response" && row.feedback_id) continue;
      const article = messageNodes.item(`legacy:${legacyKey(row)}`, W.stringify(row), () => {
      const item = messageElement(row.role === "user" ? "user" : "assistant", row.message, row.kind?.startsWith("feedback_command") ? "Local command" : undefined);
      item.article.dataset.turn = row.turn_id || "";
      commands?.decorate(item, row);
      return item.article;
      });
      ordered.push({article, time: row.created_at || ""});
    }
    const allChats = eventIndex.chats();
    const latestReply = new Map(allChats.filter(e => e.payload.role === "assistant").map(e => [e.payload.turn_id, e]));
    const chats = allChats.filter(e => e.payload.role === "user" ? !e.payload.option_id : latestReply.get(e.payload.turn_id) === e);
    renderClarification(chats);
    for (const event of chats) {
      const row = event.payload, record = records.get(row.turn_id);
      const answers = new Map();
      if (row.answer) answers.set(`${row.answer.workflow_id}:1`, {...row.answer, turn_id: row.turn_id, revision: 1});
      for (const e of eventIndex.turn(row.turn_id)) if (e.type === "workflow.answer") answers.set(`${e.payload.workflow_id}:${e.payload.revision || 1}`, e.payload);
      const answerHistory = [...answers.values()].sort((a, b) => (a.revision || 1) - (b.revision || 1));
      // The active question lives next to its answer box. Once answered it
      // remains in chat history like every earlier question.
      if (row === clarificationRow) continue;
      const signature = W.stringify([event.sequence, row.role === "assistant" ? capabilityVersion : 0,
        row.role === "assistant" ? outcomeKey(record) : null, row.role === "assistant" && event === chats.findLast(event => event.payload.role === "assistant"),
        row.role === "assistant" && state.startingTurn === row.turn_id, row.role === "assistant" && answerHistory]);
      const article = messageNodes.item(`event:${event.sequence}`, signature, () => {
      const hasOutcome = row.role === "assistant" && record;
      const item = messageElement(row.role, hasOutcome || row.role === "assistant" && row.answer ? "" : row.message, row.role === "user" ? `${title(analysisMode(row.mode || "normal"))} mode` : "GraphMine");
      if (row.role === "assistant" && !hasOutcome && !row.answer) item.bubble.querySelector("p")?.replaceWith(activity.markdown(row.message));
      item.article.dataset.turn = row.turn_id;
      if (row.role === "assistant") {
        for (const answer of answerHistory) {
          if ((answer.revision || 1) > 1) item.bubble.append(node("h4", {class: "expert-revision"}, `${answer.mode === "expert" ? "Expert revision" : "Revision"} ${answer.revision}`));
          appendAnswer(item.bubble, answer, record);
          if (answer.pending) item.bubble.append(node("small", {class: "answer-pending", role: "status"}, "Writing a summary…"));
        }
        if (row.status === "options" && row.options?.length) {
          const options = node("div", {class: "calculation-options", "aria-label": "Calculation choices"});
          for (const option of window.GraphMineDistinctOptions(row.options, state.caps, W)) {
            options.append(window.GraphMineOptionCard({option, catalog: state.caps, node, wire: W, onChoose: chosen => chooseOption(row, chosen)}));
          }
          item.bubble.append(options);
        }
        if (row.view) {
          const button = node("button", {class: "quiet", type: "button", "data-view": row.turn_id}, "Show this view");
          button.addEventListener("click", () => runAction(() => applyView(row.view)));
          item.bubble.append(button);
        }
        if (record && !answerHistory.length) appendOutcome(item.bubble, record, row.message);
        else if (record && ["ready", "awaiting_review", "queued", "running"].includes(record.status)) item.bubble.append(node("p", {class: "workflow-outcome"}, `Revision ${record.revision} · ${title(record.status)}`));
        else if (row.plan && row.status === "ready" && state.startingTurn === row.turn_id) {
          // The plan is being saved (and in Normal mode started); its outcome follows.
          item.bubble.append(node("p", {class: "workflow-outcome"}, row.mode === "normal" ? "Starting the calculation…" : "Saving the plan for your review…"));
        } else if (!record && row.plan && row.status === "ready") {
          const button = node("button", {class: "quiet"}, "Continue with this plan");
          button.addEventListener("click", () => runAction(() => submitPlan(row.plan, false, row.turn_id, row.inputs, row.mode)));
          item.bubble.append(button);
        } else if (row.status === "failed" && row.retryable && event === chats.at(-1)) {
          const button = node("button", {class: "quiet", "data-retry": row.turn_id}, "Try again");
          button.addEventListener("click", () => retryQuestion(row.turn_id));
          item.bubble.append(button);
        }
        const answer = record ? eventIndex.answer(record) : row.answer;
        appendFooter(item.bubble, record, row.turn_id, answer);
        if (event === chats.findLast(event => event.payload.role === "assistant")) appendSuggestions(item.bubble, answer, record);

      }
      commands?.decorate(item, row);
      return item.article;
      });
      ordered.push({article, time: event.created_at || ""});
    }
    for (const record of state.workflows.filter(record => !record.planning_turn_id && (!manualWorkflows || manualWorkflows.has(record.id)))) {
      const article = messageNodes.item(`workflow:${record.id}`, W.stringify(outcomeKey(record)), () => {
        const item = messageElement("assistant", "", "Saved analysis");
        appendOutcome(item.bubble, record); appendFooter(item.bubble, record, `workflow:${record.id}`, eventIndex.answer(record)); return item.article;
      });
      ordered.push({article, time: record.created_at || ordered.at(-1)?.time || ""});
    }
    const rendered = ordered.sort((a, b) => a.time.localeCompare(b.time)).map(item => item.article);
    for (const article of rendered) article.querySelector(".feedback-summary")?.remove();
    for (const [turn, message] of annotations) {
      const article = rendered.findLast(item => item.dataset.turn === turn);
      if (article) article.append(node("small", {class: "feedback-summary", role: "status"}, message));
    }
    if (state.pendingQuestion) {
      rendered.push(messageNodes.item(`pending:${state.pendingQuestion.id}`, W.stringify(state.pendingQuestion), () => {
      const item = messageElement("user", state.pendingQuestion.message, `${title(state.pendingQuestion.mode)} mode`);
      item.article.dataset.turn = state.pendingQuestion.id;
      if (state.pendingQuestion.unconfirmed) item.bubble.append(node("small", {}, "Waiting to confirm this message with the server."));
      return item.article;
      }));
    }
    // Progress belongs to a question still waiting for its reply.
    const awaiting = state.pendingQuestion && !chats.some(e => e.payload.turn_id === state.pendingQuestion.id && e.payload.role === "assistant");
    if (chats.at(-1)?.payload.role === "user" || state.planning && awaiting) rendered.push(planningNode(chats));
    messageNodes.reconcile(container, rendered);
    const latestAnswer = [...container.querySelectorAll(".chat-message.assistant")].at(-1);
    for (const chips of container.querySelectorAll(".answer-suggestions")) chips.hidden = !latestAnswer?.contains(chips);
    tickElapsed();
    $("chat-welcome").hidden = Boolean(container.children.length);
    $("chat-content").classList.toggle("is-empty", !container.children.length);
    window.GraphMineShell.resizeComposer();
    const chatKey = state.pendingQuestion?.id || ordered.at(-1)?.time || chats.at(-1)?.sequence;
    const newMessage = chatKey !== state.lastChatKey;
    const follow = !preserveScroll && (atBottom || state.lastChatKey === null || newMessage && Boolean(state.pendingQuestion));
    state.lastChatKey = chatKey;
    if (follow) requestAnimationFrame(scrollToLatest);
    else if (!preserveScroll && newMessage) { unreadMessages = true; historyControls(); }
  }

  function renderActivity() {
    const questions = eventIndex.chats().filter(event => event.payload.role === "user").map(event => event.payload);
    if (state.pendingQuestion && !questions.some(question => question.turn_id === state.pendingQuestion.id)) questions.push({turn_id: state.pendingQuestion.id, message: state.pendingQuestion.message});
    const records = workflowIndex(), chats = eventIndex.chats(), last = chats.at(-1)?.payload;
    for (const record of state.workflows.filter(record => !record.planning_turn_id && (!manualWorkflows || manualWorkflows.has(record.id)))) {
      const turn = `saved-${record.id}`; questions.push({turn_id: turn, message: record.validation.plan.steps.map(step => methodName(step.problem)).join(" → ")}); records.set(turn, record);
    }
    activity.render(questions, turn => eventIndex.turn(turn), records, record => eventIndex.answer(record), turnNumbers);
    const thinking = Boolean(state.pendingQuestion || last?.role === "user");
    const record = records.get(last?.turn_id);
    $("chat-status").textContent = thinking ? modelWaking(state.pendingQuestion?.id || last?.turn_id) ? "Waking the model…" : "Thinking…" : record ? ({completed: "Analysis complete", awaiting_review: "Waiting for your approval", ready: "Waiting for your approval", queued: "Calculation queued", running: "Running the calculation"}[record.status] || title(record.status)) : last?.status === "options" ? "Choose an option" : last?.status === "needs_information" ? "Waiting for your reply" : "Ready for your question";
  }
  async function syncConversation() {
    if (!state.session) return;
    const id = state.session.id, epoch = state.epoch;
    const page = await api(`/api/sessions/${id}/events?after=${state.eventCursor}&limit=500&paged=true`, {signal: sessionController.signal});
    if (epoch !== state.epoch) return false;
    if (page.active_backend && state.neo4jBackend && page.active_backend !== state.neo4jBackend) {
      await openSession(id);
      notice("The database backend changed. Your conversation now shows its available data.");
      return true;
    }
    const events = Array.isArray(page) ? page : page.events;
    for (const [turn, number] of Object.entries(page.turn_numbers || {})) turnNumbers.set(turn, number);
    state.eventBacklog = Boolean(page.has_more);
    const fresh = events.filter(event => event.sequence > state.eventCursor);
    if (!fresh.length) return false;
    eventIndex.add(fresh); state.events = eventIndex.all(); state.eventCursor = fresh.at(-1).sequence;
    if (state.pendingQuestion && fresh.some(e => e.type === "workflow.chat" && e.payload.role === "user" && e.payload.turn_id === state.pendingQuestion.id)) state.pendingQuestion = null;
    renderConversation(); renderActivity();
    return true;
  }
  function requestId() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
    const hex = [...bytes].map(value => value.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
  }
  async function savedPlanningResponse(id, originalError) {
    const started = Date.now(), epoch = state.epoch;
    while (Date.now() - started < 360000 && epoch === state.epoch) {
      try { await syncConversation(); } catch { /* A temporary disconnect can also affect the event request. */ }
      const events = eventIndex.turn(id).filter(event => event.type === "workflow.chat");
      const response = events.find(event => event.payload.role === "assistant");
      if (response) { notice(""); return response.payload; }
      if (!events.length && Date.now() - started > 15000) throw originalError;
      await new Promise(resolve => setTimeout(resolve, 1500));
    }
    throw new Error("Your planning request is saved. Reopen this conversation to check its progress.");
  }
  function renderFiles() {
    exploration?.changed();
    databaseWorkspace?.updateContext();
    $("active-input").replaceChildren(node("option", {value: ""}, "Choose an input"));
    const files = state.files.filter(file => !isTable(file)), children = new Map(), seen = new Set();
    for (const file of files) { const parent = file.provenance?.source_file_id; if (!children.has(parent)) children.set(parent, []); children.get(parent).push(file); }
    const tree = node("ul", {class: "input-tree-list"});
    function addInput(file, list, depth = 0) {
      if (seen.has(file.id)) return; seen.add(file.id);
      const roleLabel = (state.kinds[file.id] || "graph") === "graph" ? (isSecondary(file) ? "Secondary" : "Primary") : title(state.kinds[file.id]);
      $("active-input").append(node("option", {value: file.id, ...(isSecondary(file) ? {disabled: true} : {})}, `${"  ".repeat(depth)}${depth ? "↳ " : ""}${file.original_name} · ${roleLabel}`));
      const row = node("li", {"data-file": file.id}), select = node("button", {type: "button", class: "quiet input-tree-button", "aria-current": String(state.active === file.id)}, file.original_name);
      select.disabled = isSecondary(file);
      select.onclick = () => { $("active-input").value = file.id; $("active-input").dispatchEvent(new Event("change")); };
      row.append(select, node("small", {}, roleLabel)); if (depth) row.append(node("small", {}, "Derived snapshot"));
      const derived = children.get(file.id); if (derived?.length) { const nested = node("ul"); for (const child of derived) addInput(child, nested, depth + 1); row.append(nested); }
      list.append(row);
    }
    for (const file of files) if (!files.some(parent => parent.id === file.provenance?.source_file_id)) addInput(file, tree);
    for (const file of files) if (!seen.has(file.id)) addInput(file, tree);
    $("input-tree").replaceChildren(tree);
    $("active-input").value = state.active;
    $("remove-input").hidden = !state.active;
    const f = activeFile();
    const tablesReady = !f && state.files.some(isTable);
    $("welcome-heading").textContent = f ? "Your data. New perspectives." : tablesReady ? "Your table is ready." : "Follow your curiosity.";
    $("chat-welcome").querySelector(":scope > p").textContent = f ? `${f.original_name} is ready. What would you like to explore?` : tablesReady ? "Choose which columns form connections, then explore the resulting graph." : "Add your data, then ask a question. We’ll work through the connections together.";
    $("welcome-data-label").textContent = f ? "Manage your data" : tablesReady ? "Build a graph from tables" : "Add your data";
    $("welcome-data").dataset.action = tablesReady ? "projection" : "source";
    if (f?.role === "attachment") $("upload-kind").value = state.kinds[state.active] || "graph";
    $("data-summary").textContent = f ? (state.kinds[f.id] === "graph" ? `${f.original_name} · ${f.metadata?.vertex_count ?? "?"} vertices · ${f.metadata?.edge_count ?? "?"} connections. The calculation uses the full input.` : `${f.original_name} · ${title(state.kinds[f.id] || "input")}. The calculation uses the full input.`) : "Your analysis uses the full uploaded input.";
    if (state.session) save(`graphmine.inputKinds.${state.session.id}`, W.stringify(state.kinds));
    renderParameters();
  }
  async function upload(file, kind = $("upload-kind").value, role = $("upload-role").value) {
    await ensureSession();
    const sessionId = state.session.id, epoch = state.epoch;
    let options = {directed: $("csv-directed").checked, source_column: $("csv-source").value.trim(), target_column: $("csv-target").value.trim()};
    if (kind === "graph" && /\.(csv|txt)$/i.test(file.name)) {
      options = await window.GraphMineImport({file, options, sessionId, api, W, node});
      if (!options) return;
      if (state.session?.id !== sessionId || state.epoch !== epoch) throw new Error("The conversation changed. Choose the file again.");
    }
    const form = new FormData(); form.append("file", file); form.append("role", kind === "graph" ? role : "attachment");
    form.append("input_kind", kind);
    if (kind === "graph" && /\.(csv|txt)$/i.test(file.name)) form.append("timestamp_unit", $("csv-timestamp-unit").value);
    form.append("directed", String(options.directed));
    if (options.source_column) form.append("source_column", options.source_column);
    if (options.target_column) form.append("target_column", options.target_column);
    const result = await api(`/api/sessions/${sessionId}/files`, {method: "POST", body: form});
    if (state.session?.id !== sessionId || state.epoch !== epoch) throw new Error("The file was saved to the original conversation. Reopen that conversation to use it.");
    state.files.push(result); state.kinds[result.id] = kind;
    if (!isSecondary(result)) state.active = result.id;
    renderFiles(); if (state.active) await previewActive();
    notice(isSecondary(result) ? "Secondary graph ready. Your Primary graph remains active." : "Your data is ready. Ask a question to begin.");
    return result;
  }
  async function preview(fileId) {
    // Startup verification can briefly occupy this account's read slot.
    const reads = readScope();
    if (!state.previews.has(fileId)) state.previews.set(fileId, await reads.get(`/api/files/${fileId}/graph-preview?vertex_limit=500&edge_limit=2000`, 2));
    return state.previews.get(fileId);
  }
  async function previewActive() {
    if (state.kinds[state.active] !== "graph") { renderGraph(null); $("preview-scope").textContent = state.kinds[state.active] === "graph_collection" ? "Each collection member has its own vertices. Computed patterns can be viewed after mining." : "A generated graph can be viewed after computation."; renderParameters(); return; }
    const reads = readScope(), id = state.active, value = await preview(id);
    if (!reads.current() || id !== state.active) return;
    if (!state.result) renderGraph(value);
    renderParameters();
  }
  function renderProblems() {
    $("problem-select").replaceChildren(node("option", {value: ""}, "Choose a calculation"));
    const candidates = (state.caps?.problems || []).filter(capable).filter(c => state.pendingSelectionInput !== state.active || !state.selectionProblemIds || state.selectionProblemIds.has(c.id));
    if (state.pendingSelectionInput === state.active && !candidates.some(c => c.id === state.problem)) state.problem = "";
    for (const selected of candidates) $("problem-select").append(node("option", {value: selected.id}, `${selected.title} · ${plannedQuality(selected).split(" — ")[0]}`));
    $("problem-select").value = state.problem;
    renderParameters();
    if (!candidates.length && state.pendingSelectionInput === state.active) $("problem-description").textContent = "No calculation fits this selection";
  }
  function renderParameters() {
    const selected = card(state.problem);
    $("problem-parameters").replaceChildren();
    $("problem-description").textContent = selected?.description || "";
    window.GraphMineOutputs?.problemLimits?.(selected, state.caps?.application_limits);
    const updateQuality = () => {
      const choice = $("problem-parameters").querySelector('[data-parameter="solution_quality"]');
      $("problem-quality").textContent = selected ? `Input: ${title(selected.input_kind)} · ${plannedQuality(selected, choice?.value ? {solution_quality: W.parse(choice.value)} : {})}.` : "";
    };
    updateQuality();
    if (!selected) return;
    const optional = node("details"), content = node("div");
    optional.append(node("summary", {}, "Method settings and optional outputs"), content);
    for (const [key, spec] of Object.entries(selected.parameters)) {
      const field = parameterControl(key, spec, spec.default, "parameter");
      (spec.required || key === "solution_quality" ? $("problem-parameters") : content).append(field);
      if (key === "solution_quality") field.addEventListener("change", updateQuality);
    }
    if (content.children.length) $("problem-parameters").append(optional);
  }
  function planFromProblem() {
    const selected = card(state.problem);
    if (!selected) throw new Error("Choose a calculation first.");
    if (!activeFile()) throw new Error("Upload or choose an input first.");
    if (state.kinds[state.active] !== selected.input_kind) throw new Error(`This calculation needs ${title(selected.input_kind)} input. Choose the matching uploaded data.`);
    return {version: 1, device: $("device").value, steps: [{id: "analysis", problem: selected.id, input: {input: "main"}, parameters: parametersFrom($("problem-parameters"), selected), bindings: bindingsFrom($("problem-parameters"))}]};
  }
  function loadEditor() {
    const plan = state.record?.validation.workflow_plan || state.record?.validation.plan || (state.problem ? planFromProblem() : {version: 1, device: $("device").value, steps: [{id: "groups", problem: "connected-components", input: {input: "main"}, parameters: {}, bindings: {}}]});
    $("plan-editor").value = W.stringify(plan, true);
  }
  async function editWorkflowPlan(record = state.record, turn = record?.planning_turn_id) {
    if (!record) return;
    if ((state.record?.id !== record.id || state.record?.revision !== record.revision) && !await openWorkflow(record.id)) return;
    state.editTurnId = turn;
    setMode("expert"); loadEditor();
    $("expert-panel").scrollIntoView({block: "start", behavior: "smooth"});
    $("plan-editor").focus();
  }
  async function submitPlan(plan, revise = false, turnId = null, inputFiles = null, requestedMode = null) {
    requireCapabilities();
    await ensureSession();
    if (!state.active) throw new Error("Choose an input before saving the plan.");
    const body = {mode: analysisMode(requestedMode || state.mode), plan, inputs: inputFiles || (revise && state.record ? state.record.input_files : refs())};
    if (revise) turnId ||= state.editTurnId || state.record?.planning_turn_id;
    if (turnId) body.planning_turn_id = turnId;
    let path = `/api/sessions/${state.session.id}/workflows`;
    if (revise && state.record) { path = `/api/workflows/${state.record.id}/revise`; body.expected_revision = state.record.revision; }
    const result = await api(path, {method: "POST", body: W.stringify(body)});
    state.editTurnId = null;
    setDataOpen(false);
    $("problem-dialog").close();
    state.record = result; loadEditor(); setMode(result.mode); if (result.input_files.main) { state.active = result.input_files.main.file_id; renderFiles(); } clearResults(result.status === "queued" ? "The calculation is queued; no new result has been produced." : "This plan is awaiting execution; no new result has been produced."); renderWorkflow(); await loadSaved();
    if (state.view === "chat") $("workflow-panel").scrollIntoView({behavior: "smooth", block: "nearest"});
    notice(result.status === "queued" ? "The validated workflow is queued." : "Your plan is ready to review. Execution has not started.");
    if (["queued", "running"].includes(result.status)) pollWorkflow();
  }
  async function askQuestion(event) {
    event.preventDefault();
    await runAction(async () => {
      const message = $("question").value.trim();
      if (!message) throw new Error("Describe what you want to learn.");
      if (commands.isCommand(message)) { await commands.send(message); return; }
      requireCapabilities();
      await ensureSession();
      $("question").value = "";
      const row = clarificationRow;
      const pending = row?.pending_question;
      const acceptsInput = pending && (["input", "sides"].includes(pending.kind) || ["query_graph", "other_graph"].includes(pending.parameter));
      await sendQuestion({message, inputs: acceptsInput ? refs() : row?.inputs || refs(), mode: row?.mode || state.mode,
        previous: state.pendingSelectionInput === state.active ? null : state.record?.id || null, device: row?.device || $("device").value, selection: state.pendingSelectionInput === state.active ? null : currentSelection(),
        clarification: row?.pending_question?.id ? {clarification_id: row.pending_question.id} : null});
    });
  }
  // A clicked clarification choice is sent as the person's reply.
  function replyWith(text, question, choice = null, cancel = false) {
    runAction(async () => {
      requireCapabilities();
      await ensureSession();
      await sendQuestion({message: text, inputs: choice?.action === "current_input" ? refs() : question?.inputs || refs(),
        mode: question?.mode || state.mode, previous: state.record?.id || null, device: question?.device || $("device").value, selection: currentSelection(),
        clarification: question?.pending_question?.id ? {clarification_id: question.pending_question.id,
          ...(choice?.ids ? {clarification_choices: choice.ids} : choice ? {clarification_choice: choice.id} : {}), ...(cancel ? {clarification_cancel: true} : {})} : null});
    });
  }
  function chooseOption(row, option) {
    return runAction(async () => {
      requireCapabilities();
      await ensureSession();
      await sendQuestion({message: `Use ${option.title}.`, inputs: row.inputs, mode: state.mode,
        previous: state.record?.id || null, device: row.device || $("device").value,
        choice: {intent: "calculate", problems: option.problems, parameters: option.parameters,
                 option_id: option.id, option_turn_id: row.turn_id}});
    });
  }
  // A suggested follow-up is asked about the analysis it was suggested for. One
  // the result already answers carries its action, which the server re-checks.
  function askAbout(record, text, action = null) {
    runAction(async () => {
      requireCapabilities();
      await ensureSession();
      const saved = Object.entries(record.input_files || {});
      const kept = saved.length && saved.every(([, ref]) => state.files.some(file => file.id === ref.file_id));
      if (!kept && !state.active) throw new Error("Add your data first, then send your question.");
      const inputs = kept ? Object.fromEntries(saved.map(([alias, ref]) => [alias, {file_id: ref.file_id, kind: ref.kind}])) : refs();
      await sendQuestion({message: text, inputs, mode: state.mode, previous: record.id, device: $("device").value, action});
    });
  }
  // Resend a failed question as it was asked, while its saved inputs still exist.
  function retryQuestion(turnId) {
    const asked = eventIndex.turn(turnId).find(e => e.type === "workflow.chat" && e.payload.role === "user")?.payload;
    if (!asked) return;
    runAction(async () => {
      requireCapabilities();
      const saved = asked.inputs && Object.values(asked.inputs).every(ref => state.files.some(file => file.id === ref.file_id));
      if (!saved && !state.active) throw new Error("Add your data first, then try again.");
      await sendQuestion({message: asked.message, inputs: saved ? asked.inputs : refs(), mode: asked.mode || state.mode, previous: asked.previous_workflow_id ?? null, device: asked.device || $("device").value, selection: asked.selection || null,
        choice: asked.intent === "calculate" ? {intent: asked.intent, problems: asked.problems, parameters: asked.parameters, option_id: asked.option_id, option_turn_id: asked.option_turn_id} : null,
        clarification: asked.clarification_id ? {clarification_id: asked.clarification_id, clarification_choice: asked.clarification_choice, clarification_cancel: asked.clarification_cancel || false} : null});
    });
  }
  // The group the user is looking at, so "this clique" has a meaning. The server
  // reads its members from the saved result; only the position is sent.
  function currentSelection() {
    if (state.pendingSelectionInput === state.active) return null;
    if (state.resultView) return resultViews.selection();
    if (!state.record || !state.result || state.port?.type !== "vertex_groups" || !state.groupFilter) return null;
    const group = state.groups.find(group => group.key === state.groupFilter);
    if (!Number.isInteger(group?.index)) return null;
    return {workflow_id: state.record.id, step: $("result-step").value, port: $("result-port").value, index: group.index, label: group.label};
  }
  function renderSelectionChip() {
    if (state.pendingSelectionNames?.length && state.pendingSelectionInput) {
      $("selection-chip").hidden = false;
      $("selection-label").textContent = `Asking about ${state.pendingSelectionNames.join(", ")}`;
      return;
    }
    const selection = currentSelection();
    $("selection-chip").hidden = !selection;
    if (selection) $("selection-label").textContent = `Asking about ${selection.label || "the selected group"}`;
  }
  async function sendQuestion({message, inputs, mode, previous, device, selection = null, action = null, choice = null, clarification = null}) {
    mode = analysisMode(mode);
    const id = requestId();
    state.pendingQuestion = choice ? null : {id, message, mode, startedAt: Date.now()}; state.planning = true;
    notice(""); renderConversation(); renderActivity(); pollConversation();
    try {
      let response;
      try {
        response = await api(`/api/sessions/${state.session.id}/analytics/plan`, {method: "POST", body: W.stringify({message, mode, inputs, device, previous_workflow_id: previous, request_id: id, ...(selection ? {selection} : {}), ...(action ? {action} : {}), ...(choice || {}), ...(clarification || {})})});
      } catch (error) {
        if (!["TypeError", "NetworkError"].includes(error?.name)) throw error;
        response = await savedPlanningResponse(choice?.option_turn_id || id, error);
      }
      // Set before the reply renders, so its plan never offers a manual Continue.
      if (response.status === "ready" && response.plan) state.startingTurn = response.turn_id;
      if (response.session_title && state.session) {
        // The first question names the conversation in history.
        state.session = {...state.session, title: response.session_title};
        $("workspace-title").textContent = $("results-session-title").textContent = response.session_title;
        loadSessions().catch(() => { /* History refreshes on its next load. */ });
      }
      try { await syncConversation(); } catch { /* Polling will recover saved messages. */ }
      if (response.status === "ready" && response.plan) {
        $("plan-editor").value = W.stringify(response.plan, true);
        await submitPlan(response.plan, false, response.turn_id, response.inputs || inputs, mode);
      } else if (response.status === "view") await applyView(response.view);
    } finally {
      state.planning = false; state.startingTurn = null;
      try { await syncConversation(); } catch { /* Keep the sent question visible until its own saved event arrives. */ }
      if (state.pendingQuestion?.id === id) state.pendingQuestion.unconfirmed = true;
      renderConversation(); renderActivity();
    }
  }
  // A display change chosen from the question. The server checked it against the
  // saved result; it only changes what this page shows and computes nothing.
  async function applyView(view) {
    if (!view?.workflow_id || !state.workflows.some(row => row.id === view.workflow_id)) return;
    if (state.record?.id !== view.workflow_id || !state.result) await openWorkflow(view.workflow_id);
    if (!state.result) return;
    go("results", view.workflow_id);
    if (view.step && state.result.steps[view.step]?.result && $("result-step").value !== view.step) { $("result-step").value = view.step; await selectStep(); }
    if (view.port && $("result-port").value !== view.port && state.result.steps[$("result-step").value]?.result?.ports[view.port]) { $("result-port").value = view.port; await selectPort(); }
    if (view.kind === "show_group") filterGraphGroup(view.group_key === null ? "" : W.idKey(view.group_key));
    else if (view.kind === "layout") {
      if ($("graph-layout").querySelector(`[value="${view.layout}"]`)?.disabled) return;
      $("graph-layout").value = view.layout; state.cy?.layout(layoutOptions()).run(); renderPreviewScope();
    } else if (view.kind === "highlight") {
      state.selected = new Set(view.vertices.map(W.idKey)); state.selectedEdges = null;
      $("selection-detail").textContent = `${view.vertices.length} highlighted: ${view.vertices.map(W.idLabel).join(", ")}`;
      applySelection();
    } else if (view.kind === "search") { $("table-search").value = view.text; filterRows(); }
  }
  async function loadSaved() {
    $("saved-workflows").replaceChildren();
    if (!state.session) return;
    const reads = readScope();
    const previous = new Set(state.workflows.map(record => record.id));
    state.workflows = await reads.get(`/api/sessions/${state.session.id}/workflows?summary=true`);
    if (savedLoaded && manualWorkflows) for (const record of state.workflows) if (!record.planning_turn_id && !previous.has(record.id)) manualWorkflows.add(record.id);
    savedLoaded = true;
    $("result-select").replaceChildren(node("option", {value: ""}, "Choose a saved analysis"));
    $("result-count").textContent = String(state.workflows.filter(record => record.status === "completed" || record.has_completed_result).length);
    for (const record of state.workflows.slice().reverse()) {
      const label = record.validation.plan.steps.map(step => methodName(step.problem)).join(" → ");
      const button = node("button", {"data-workflow": record.id, "aria-current": String(record.id === state.record?.id)}, label);
      button.append(node("small", {}, `${title(record.status)} · revision ${record.revision}`));
      button.addEventListener("click", () => runAction(async () => { await openWorkflow(record.id); go(record.status === "completed" ? "results" : "chat", record.status === "completed" ? record.id : ""); }));
      $("saved-workflows").append(button);
      $("result-select").append(node("option", {value: record.id}, `${label} · ${title(record.status)}`));
    }
    $("result-select").value = state.record?.id || "";
    renderConversation(); renderActivity();
  }
  // Elapsed time, plus place in line while queued.
  function progressText(record) {
    const since = record.status === "running" ? record.started_at : record.status === "queued" ? record.approved_at : null;
    if (!since) return "";
    const seconds = Math.max(0, Math.round((Date.now() - Date.parse(since)) / 1000));
    const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    return record.status === "queued" && record.queue_position ? `position ${record.queue_position} in line · ${clock}` : clock;
  }
  // What will run and what it may cost, shown before approval.
  function renderPreview(record) {
    let box = $("workflow-preview");
    if (!box) { box = node("div", {id: "workflow-preview", class: "workflow-preview"}); $("workflow-summary").after(box); }
    box.replaceChildren();
    const preview = record.preview;
    if (!preview || !["awaiting_review", "ready"].includes(record.status)) return;
    if (preview.reasons?.length) {
      const warning = node("div", {class: "preview-warning", role: "note"});
      warning.append(node("strong", {}, "This may take a while."));
      for (const reason of preview.reasons) warning.append(node("p", {}, reason));
      box.append(warning);
    }
    const list = node("ul", {class: "preview-steps"});
    for (const step of preview.steps) list.append(node("li", {}, `${step.title} — ${qualityDescriptions[step.quality] || title(step.quality || "")}`));
    box.append(list);
    const sizes = Object.entries(preview.inputs || {}).map(([alias, size]) => `${alias}: ${size.vertices.toLocaleString()} vertices, ${size.edges.toLocaleString()} connections`);
    const facts = [...sizes, `memory reserved: about ${Math.max(1, Math.round(preview.memory_bytes / 2 ** 20)).toLocaleString()} MiB`];
    if (preview.past_runs) facts.push(`similar runs here took about ${Math.max(1, Math.round(preview.past_runs.median_seconds))} seconds`);
    box.append(node("p", {class: "muted"}, facts.join(" · ")));
  }
  function renderWorkflow() {
    const record = state.record; if (!record) return;
    const recovering = ["failed", "cancelled", "interrupted"].includes(record.status) || record.status === "completed" && record.complete === false;
    $("results-page-link").href = route("results", record.id);
    $("workflow-panel").hidden = record.status === "completed" && !recovering;
    $("workflow-panel").dataset.review = String(record.mode !== "normal" || ["ready", "awaiting_review"].includes(record.status) || recovering);
    const savedIndex = state.workflows.findIndex(row => row.id === record.id);
    if (savedIndex >= 0) state.workflows[savedIndex] = record;
    renderActivity();
    const timing = progressText(record);
    $("workflow-status").textContent = `${title(record.status)}${timing ? ` · ${timing}` : ""}`;
    $("workflow-summary").textContent = `Revision ${record.revision} · ${title(analysisMode(record.mode))} mode · ${record.validation.plan.device === "auto" ? "GPU preferred, CPU fallback for each compatible calculation" : record.validation.plan.device.toUpperCase() + " only"}. ${record.error?.message || ""}`;
    renderPreview(record);
    $("recovery-actions").hidden = !recovering;
    $("recovery-hint").textContent = record.status === "completed" ? "This analysis returned incomplete results. Adjust its settings or choose a smaller input, then review the revised plan." : "Adjust the settings or choose a smaller input before trying again. Changes are saved for review.";
    $("narrow-input").disabled = !Object.values(record.input_files).some(input => input.kind === "graph");
    $("adjust-parameters").disabled = !record.validation.plan.steps.some(step => card(step.problem));
    $("plan-details").textContent = W.stringify({plan: record.validation.workflow_plan || record.validation.plan, input_fingerprints: record.validation.inputs, workflow_hash: record.validation.workflow_hash, approved_hash: record.approved_hash}, true);
    $("workflow-steps").replaceChildren();
    for (const id of record.validation.order) {
      const step = record.validation.plan.steps.find(s => s.id === id), status = record.steps[id]?.status || "pending";
      const li = node("li", {class: "workflow-step", "data-step": id, "data-status": status});
      li.append(node("span", {class: "step-state"}, status));
      const button = node("button", {}, methodName(step.problem));
      button.addEventListener("click", () => { if (state.result?.steps[id]?.result) { $("result-step").value = id; selectStep(); go("results", record.id); } });
      li.append(button, node("small", {}, `Step: ${id}`), node("small", {}, step.input.input ? `Input: ${step.input.input}` : `Input: ${step.input.step} / ${step.input.port}`));
      const recorded = record.steps[id];
      li.append(node("small", {class: "step-quality"}, recorded?.quality ? qualityDescriptions[recorded.quality] || title(recorded.quality) : plannedQuality(card(step.problem), step.parameters, step.bindings)));
      li.append(node("small", {}, recorded?.backend?.device ? `Computed on ${recorded.backend.device.toUpperCase()}` : (step.device || record.validation.plan.device) === "auto" ? "Compute: GPU preferred, CPU fallback" : `Compute: ${(step.device || record.validation.plan.device).toUpperCase()}`));
      for (const [parameter, reference] of Object.entries(step.bindings)) li.append(node("small", {}, `${title(parameter)} ← ${reference.input || `${reference.step} / ${reference.port}`}`));
      if (record.steps[id]?.reused) li.append(node("small", {}, "Reused a matching verified result"));
      if (record.steps[id]?.error) li.append(node("small", {class: "step-error"}, record.steps[id].error.message));
      const details = node("details", {class: "step-editor"}); details.append(node("summary", {}, "Inspect settings"));
      const dl = node("div");
      for (const [key, value] of Object.entries(step.parameters)) dl.append(node("small", {}, `${title(key)}: ${display(value)}`));
      details.append(dl); li.append(details); $("workflow-steps").append(li);
      const selected = card(step.problem);
      if (selected && !["queued", "running"].includes(record.status)) {
        const edit = node("details", {class: "step-editor", "data-parameter-editor": id}); edit.append(node("summary", {}, "Edit settings"));
        const form = node("form", {"data-edit-step": id});
        for (const [key, spec] of Object.entries(selected.parameters)) {
          // Bound parameters keep their saved source; editing unrelated settings
          // must not replace a dependency with a literal default.
          if (step.bindings[key]) continue;
          form.append(parameterControl(key, spec, Object.hasOwn(step.parameters, key) ? step.parameters[key] : spec.default, `edit-${id}`));
        }
        form.append(node("button", {type: "submit", class: "secondary"}, record.mode === "normal" && !recovering ? "Save and run changes" : "Save for review"));
        form.addEventListener("submit", event => { event.preventDefault(); runAction(async () => { const plan = W.parse(W.stringify(record.validation.workflow_plan || record.validation.plan)), edited = plan.steps.find(s => s.id === id); edited.parameters = parametersFrom(form, selected, step.parameters); edited.bindings = bindingsFrom(form, step.bindings); await submitPlan(plan, true, null, null, recovering ? "expert" : record.mode); }); });
        edit.append(form); li.append(edit);
      }
    }
    const running = ["queued", "running"].includes(record.status);
    $("cancel-workflow").hidden = !running;
    $("approve-plan").hidden = running || record.status === "completed";
    $("approve-plan").textContent = ["failed", "cancelled", "interrupted"].includes(record.status) ? "Retry reviewed plan" : "Approve and run";
    $("edit-plan").disabled = running;
    $("workflow-heading").textContent = running ? "Your analysis is running" : record.status === "completed" ? "Analysis complete" : "Review the steps";
  }
  function setDataOpen(open) {
    if (open) go("data", "files");
  }
  function renderNarrowInputs() {
    const recovery = state.recovery, alias = $("narrow-alias").value;
    const original = state.files.find(file => file.id === recovery?.inputs[alias]?.file_id);
    const size = file => `${file.metadata?.vertex_count ?? "?"} vertices, ${file.metadata?.edge_count ?? "?"} connections`;
    $("narrow-file").replaceChildren(node("option", {value: ""}, "Choose a smaller graph"));
    for (const file of state.files) {
      if (file.id === recovery?.inputs[alias]?.file_id || (state.kinds[file.id] || (file.role === "graph" ? "graph" : null)) !== "graph") continue;
      const before = original?.metadata, after = file.metadata;
      if (before && after && Number.isFinite(before.vertex_count) && Number.isFinite(before.edge_count) && Number.isFinite(after.vertex_count) && Number.isFinite(after.edge_count) && !(after.vertex_count <= before.vertex_count && after.edge_count <= before.edge_count && (after.vertex_count < before.vertex_count || after.edge_count < before.edge_count))) continue;
      $("narrow-file").append(node("option", {value: file.id}, `${file.original_name} · ${size(file)}`));
    }
    $("narrow-feedback").textContent = `${original ? `Current input: ${original.original_name} · ${size(original)}. ` : ""}${$("narrow-file").options.length === 1 ? "Upload a graph with fewer vertices or connections to continue." : "The server will validate the calculation against the replacement graph."}`;
    $("save-narrow-input").disabled = $("narrow-file").options.length === 1;
  }
  async function openWorkflow(id) {
    clearTimeout(state.poll); workflowController?.abort();
    polling.resetWorkflow();
    workflowController = new AbortController(); workflowTarget = id;
    const reads = readScope(workflowController.signal);
    try {
      state.record = await reads.get(`/api/workflows/${id}`); loadEditor(); setMode(state.record.mode);
      const input = state.record.input_files.main;
      if (input) { state.active = input.file_id; state.kinds[input.file_id] = input.kind; renderFiles(); }
      clearResults();
      renderWorkflow(); await loadSaved();
      if (!reads.current()) return false;
      if (["queued", "running"].includes(state.record.status)) pollWorkflow();
      else if (["completed", "failed", "cancelled", "interrupted"].includes(state.record.status)) await loadResults();
      return reads.current();
    } catch (error) {
      if (!reads.current() || error.name === "AbortError") return false;
      throw error;
    } finally { if (reads.current()) workflowTarget = null; }
  }
  function showWorkflowSync(message, retry = false) {
    $("workflow-sync").hidden = !message;
    $("workflow-sync-message").textContent = message;
    $("workflow-sync-retry").hidden = !retry;
    sizeWorkflowSync();
  }
  function sizeWorkflowSync() {
    document.documentElement.style.setProperty("--workflow-sync-height", `${$("workflow-sync").getBoundingClientRect().height}px`);
  }
  async function loadResults() {
    const record = state.record, id = record.id, reads = readScope(workflowController?.signal || sessionController.signal);
    const current = () => reads.current() && state.record === record;
    let result;
    try { result = await reads.get(`/api/workflows/${id}/result?summary=true&expected_revision=${record.revision}`); }
    catch (error) {
      if (!current() || error.name === "AbortError") return;
      if (error.code === "revision_conflict") throw error;
      const steps = {};
      for (const [step, saved] of Object.entries(record.steps)) if (saved.status === "completed") {
        steps[step] = await reads.get(`/api/workflows/${id}/steps/${step}/result?expected_revision=${record.revision}`);
        if (!current()) return;
      }
      result = {partial_workflow: true, complete: false, workflow: record, steps};
      if (!Object.keys(steps).length) {
        if (current()) { state.result = result; $("result-completeness").textContent = record.error?.message || "No step produced a completed result."; }
        return;
      }
    }
    if (!current()) return;
    state.result = result;
    $("result-controls").hidden = false; $("download-result").disabled = false; $("raw-details").hidden = false;
    const raw = W.stringify(state.result, true);
    $("raw-result").textContent = raw.slice(0, 40000) + (raw.length > 40000 ? "\n… Preview only. Download the full result for all values." : "");
    $("result-step").replaceChildren();
    const methods = state.record.validation.order.map(step => state.result.steps[step]?.result?.problem);
    for (const step of state.record.validation.order) {
      const problem = state.result.steps[step]?.result?.problem;
      // The step ID is only shown when two steps use the same method.
      if (problem) $("result-step").append(node("option", {value: step}, methods.filter(m => m === problem).length > 1 ? `${methodName(problem)} (${step})` : methodName(problem)));
    }
    const rememberedStep = exploration?.selectionFor(record)?.step;
    $("result-step").value = [...$("result-step").options].some(option => option.value === rememberedStep) ? rememberedStep : $("result-step").lastElementChild?.value || "";
    await selectStep();
    if (!current()) return;
    const scalar = Object.values(state.result.steps || {}).flatMap(step => Object.entries(step.result?.ports || {})).filter(([,port]) => port.complete && ["number", "bigint"].includes(typeof port.value));
    if (state.record.status === "completed" && state.result.complete && scalar.length) state.summaries.set(id, scalar.map(([name, port]) => `${title(name)}: ${display(port.value)}`).join(" · "));
    renderConversation();
  }
  async function graphForStep(stepId) {
    const step = state.record.validation.plan.steps.find(s => s.id === stepId);
    if (step.input.input) {
      const input = state.record.input_files[step.input.input];
      return input?.kind === "graph" && state.files.some(file => file.id === input.file_id) ? preview(input.file_id) : null;
    }
    const port = state.result.steps[step.input.step]?.result?.ports[step.input.port];
    if (port?.type === "pattern_collection" && step.input.select?.kind === "pattern_graph") return port.value[Number(step.input.select.index)]?.pattern || null;
    return port?.type === "graph" ? port.value : null;
  }
  async function selectStep() {
    const step = state.result?.steps[$("result-step").value]?.result;
    $("result-port").replaceChildren(); state.selected.clear(); state.page = 0; $("table-search").value = "";
    if (!step) return;
    Object.entries(step.ports).forEach(([name, port]) => $("result-port").append(node("option", {value: name}, `${title(name)} (${portNames[port.type] || title(port.type)})`)));
    if (!Object.keys(step.ports).length) $("result-port").append(node("option", {value: "__result"}, "Recorded result"));
    const preference = ["vertex_scores", "pattern_collection", "vertex_positions", "rational_scalar", "vertex_groups", "table", "graph"];
    const materialized = Object.entries(step.ports).filter(([,p]) => p.complete || !Array.isArray(p.value) || p.value.length);
    const choices = materialized.length ? materialized : Object.entries(step.ports);
    const preferred = card(step.problem)?.visualization?.preferred_ports || [];
    const exactCost = choices.find(([, port]) => port.type === "rational_scalar")?.[0];
    $("result-port").value = exactCost || preferred.find(name => choices.some(([key]) => key === name)) || preference.map(type => choices.find(([,p]) => p.type === type)?.[0]).find(Boolean) || choices[0]?.[0] || "__result";
    const rememberedPort = exploration?.selectionFor(state.record, $("result-step").value)?.port;
    if ([...$("result-port").options].some(option => option.value === rememberedPort)) $("result-port").value = rememberedPort;
    await selectPort();
  }
  async function selectPort() {
    resultViews?.clear();
    const stepId = $("result-step").value, result = state.result?.steps[stepId]?.result;
    if (!result) return;
    const name = $("result-port").value;
    state.flowRows = result.problem === "max-flow-min-cut" && Array.isArray(result.result?.flows) ? result.result.flows : null;
    for (const id of ["group-min-size", "group-max-size", "group-member"]) $(id).value = "";
    $("group-filter-status").textContent = "";
    $("highlight-overlap").checked = false;
    state.port = name === "__result" ? {type: "result", complete: result.complete, value: result.result} : result.ports[name];
    const port = state.port, reads = readScope(workflowController?.signal || sessionController.signal);
    const current = () => reads.current() && state.port === port;
    state.rows = Array.isArray(port.value) ? port.value : [port.value]; state.page = 0; state.selected.clear(); $("table-search").value = "";
    // Long outputs arrive cut down; the table then searches and pages on the server.
    state.remote = port.value_truncated ? {step: stepId, port: name, total: port.total_items, matched: port.total_items} : null; state.pageRows = [];
    state.remoteLoading = false; state.remoteError = null;
    resultContext?.refresh();
    state.patternId = port.type === "pattern_collection" ? port.value[0]?.pattern_id || null : null;
    // Saved views resolve immutable execution inputs even if an upload was removed.
    const savedView = name !== "__result" && card(result.problem)?.visualization;
    const graph = savedView ? null : port.type === "graph" ? port.value : port.type === "pattern_collection" ? port.value[0]?.pattern || null : await graphForStep(stepId);
    if (!current()) return;
    configureGroups(result);
    if (port.type === "vertex_positions") $("graph-layout").value = "computed";
    else if (state.groups.length && !state.groupsOverlap) $("graph-layout").value = "groups";
    renderGraph(graph); renderOutput();
    if (name !== "__result") await resultViews?.load();
    if (!current()) return;
    resultViews?.renderBlocks();
  }
  const groupColors = ["#4179b5", "#dd8050", "#499678", "#a765ab", "#c05a6e", "#8b8739", "#4998aa", "#8664bb", "#c69b35", "#73604d", "#cd75a0", "#5d7c4b", "#697dc9", "#ae5736", "#548d90", "#9d854b"];
  // A score view from a workflow that also grouped the same vertices is coloured
  // by that grouping, so groups and their connecting members read in one picture.
  // Colours only: filters and selections still belong to the step being shown.
  function siblingGrouping(current) {
    for (const step of Object.values(state.result?.steps || {})) {
      const other = step?.result;
      if (!other || other === current) continue;
      const ports = Object.values(other.ports || {});
      const partition = ports.find(p => p.type === "vertex_partition" && Array.isArray(p.value) && !p.value_truncated);
      const groups = ports.find(p => p.type === "vertex_groups" && Array.isArray(p.value) && !p.value_truncated);
      const rows = partition ? partition.value.map(row => [row.part, row.vertex])
        : groups ? groups.value.flatMap((row, index) => (row.vertices || []).map(vertex => [row.group ?? index, vertex])) : [];
      const owners = new Map(), ids = new Map();
      let shared = false;
      for (const [group, vertex] of rows) {
        const key = W.idKey(vertex), id = W.idKey(group);
        shared ||= owners.has(key) && owners.get(key) !== id;
        owners.set(key, id); ids.set(id, group);
      }
      if (!rows.length || shared) continue; // A vertex in two groups has no single colour.
      const order = [...ids.keys()], clique = ["maximal-cliques", "maximum-clique", "k-cliques"].includes(other.problem);
      const color = id => groupColors[order.indexOf(id) % groupColors.length];
      return {method: methodName(other.problem), colors: new Map([...owners].map(([key, id]) => [key, color(id)])),
        legend: order.map((id, index) => ({label: clique ? `Clique ${index + 1}` : `Group ${display(ids.get(id))}`, color: color(id), size: [...owners.values()].filter(owner => owner === id).length}))};
    }
    return null;
  }
  function configureGroups(result) {
    state.groups = []; state.groupMembership = new Map(); state.groupMemberships = new Map(); state.groupFilter = ""; state.groupsOverlap = false; state.groupGraph = null;
    state.fullMemberships = new Map(); state.membershipRequest = null;
    state.groupPort = Object.entries(result.ports).find(([, port]) => port.type === "vertex_groups")?.[0];
    state.groupNoun = ["maximal-cliques", "maximum-clique", "k-cliques"].includes(result.problem) ? "clique" : "group";
    const ports = Object.values(result.ports), partition = ports.find(p => p.type === "vertex_partition"), groups = ports.find(p => p.type === "vertex_groups");
    const members = new Map();
    state.groupSummary = groups?.group_summary;
    state.groupsTruncated = Boolean((groups || partition)?.value_truncated);
    state.groupsOverlap = Boolean(state.groupSummary?.shared_members) || Boolean(groups?.value_truncated && !state.groupSummary);
    const add = (id, vertex, index) => {
      const key = W.idKey(id), vertexKey = W.idKey(vertex);
      if (!members.has(key)) members.set(key, {key, id, index, label: groupLabel(id, members.size), vertices: new Set()});
      members.get(key).vertices.add(vertexKey);
      if (!state.groupMemberships.has(vertexKey)) state.groupMemberships.set(vertexKey, new Set());
      state.groupMemberships.get(vertexKey).add(key);
      if (state.groupMemberships.get(vertexKey).size > 1) state.groupsOverlap = true;
      state.groupMembership.set(vertexKey, key);
    };
    if (partition && state.port?.type === "vertex_partition") for (const [index, row] of partition.value.entries()) add(row.part, row.vertex, index);
    else if (groups) for (const [index, row] of groups.value.entries()) for (const vertex of row.vertices) add(row.group ?? index, vertex, index);
    else if (partition) for (const [index, row] of partition.value.entries()) add(row.part, row.vertex, index);
    // Keep every collection filter, but do not assign shared vertices to one
    // arbitrary group for overview colors or a partition layout.
    if (state.groupsOverlap) state.groupMembership.clear();
    state.groups = [...members.values()].map((group, index) => ({...group, color: groupColors[index % groupColors.length]}));
    state.colorGroups = !state.groups.length && state.port?.type === "vertex_scores" ? siblingGrouping(result) : null;
  }
  function groupLabel(id, index) {
    return state.groupNoun === "clique" ? `Clique ${index + 1}` : `Group ${display(id)}`;
  }
  function filterGraphGroup(key) {
    if (resultViews && state.resultView) {
      const group = state.groups.find(g => g.key === key);
      if (group && Number.isInteger(group.index)) { void resultViews.select(group.index); return; }
      if (!key) { void resultViews.context(); return; }
    }
    state.groupFilter = key; state.selected.clear(); renderGraph(state.graph); applySelection(); renderSelectionChip();
    void loadFullGroup(key);
  }
  // A group's members can lie outside the bounded preview; read them from the full input.
  async function loadFullGroup(key) {
    const group = state.groups?.find(row => row.key === key);
    if (!group || !state.record || state.port?.type !== "vertex_groups" || state.groupGraph?.key === key) return;
    const shown = (state.graph?.vertices || []).filter(vertex => group.vertices.has(W.idKey(vertex.id))).length;
    if (shown >= group.vertices.size) return;
    const index = group.index;
    if (!Number.isInteger(index)) return;
    const epoch = state.epoch, port = state.port, path = [state.record.id, "steps", $("result-step").value, "ports", $("result-port").value].map(encodeURIComponent).join("/");
    try {
      const data = await api(`/api/workflows/${path}/groups/${index}/graph?expected_revision=${state.record.revision}`, {}, 2);
      // Without a usable graph the preview stays, labelled as truncated.
      if (epoch !== state.epoch || state.port !== port || state.groupFilter !== key || !Array.isArray(data?.vertices)) return;
      state.groupGraph = {key, data}; renderGraph(state.graph); applySelection();
    } catch (error) { notice(`Could not load the full ${state.groupNoun}: ${error.message}`, true); }
  }
  function graphPositions(vertices) {
    const groups = state.groups || [], filtered = state.groupFilter;
    const clusters = new Map();
    for (const vertex of vertices) {
      const key = state.groupMembership?.get(W.idKey(vertex.id)) || "ungrouped";
      if (!clusters.has(key)) clusters.set(key, []);
      clusters.get(key).push(vertex);
    }
    const columns = Math.ceil(Math.sqrt(clusters.size)), radius = Math.max(55, ...[...clusters.values()].map(rows => Math.sqrt(rows.length) * 19));
    const positions = new Map();
    [...clusters.values()].forEach((rows, cluster) => rows.forEach((vertex, index) => {
      const angle = index * Math.PI * (3 - Math.sqrt(5)), distance = rows.length === 1 ? 0 : 19 * Math.sqrt(index + 1);
      const grouped = $("graph-layout").value === "groups" && groups.length;
      positions.set(W.idKey(vertex.id), grouped ? {x: (filtered ? 0 : cluster % columns * (radius * 2 + 65)) + Math.cos(angle) * distance, y: (filtered ? 0 : Math.floor(cluster / columns) * (radius * 2 + 65)) + Math.sin(angle) * distance} : {x: Math.cos(angle) * distance + cluster * 40, y: Math.sin(angle) * distance});
    }));
    return positions;
  }
  function renderGraph(data) {
    $("network").closest(".graph-card").hidden = !data && !state.resultView?.view_spec;
    if (data && !state.resultView?.view_spec) visualization?.prepare(null);
    resultContext?.refresh();
    exploration?.beforeGraph();
    if (data && data === state.graph) data = state.graphBase;
    state.graphBase = data;
    exploration?.prepareGraph();
    data = databaseWorkspace?.overlayGraph(data) || data;
    state.graph = data;
    if (!data) { state.cy?.destroy(); state.cy = null; $("network").replaceChildren(); }
    if (data?.preview_skipped) {
      state.cy?.destroy(); state.cy = null;
      $("network").textContent = "Graph preview skipped";
      state.previewScope = data.preview_message;
      $("preview-scope").textContent = data.preview_message;
      exploration?.afterGraph({hidden: true});
      return;
    }
    if (state.view !== "results") {
      $("preview-scope").textContent = "";
      exploration?.afterGraph({hidden: true});
      return;
    }
    if (data && !window.cytoscape) {
      const epoch = state.epoch, expected = state.graph;
      $("network").textContent = "Loading graph…";
      window.GraphMineGraphLibrary().then(() => {
        if (epoch === state.epoch && state.graph === expected && state.view === "results") renderGraph(expected);
      }).catch(error => { if (epoch === state.epoch && state.graph === expected) notice(error.message, true); });
      return;
    }
    const groups = state.groups || [], filter = groups.find(group => group.key === state.groupFilter), noun = state.groupNoun || "group";
    $("flow-control").hidden = !state.flowRows;
    const flowMode = Boolean(state.flowRows && $("flow-direction").checked);
    const flows = flowMode ? state.flowRows.filter(row => {
      if (row.flow_exact?.numerator !== undefined) return BigInt(row.flow_exact.numerator) > 0n;
      return row.flow > 0;
    }) : null;
    $("graph-group-label").hidden = !groups.length; $("group-legend").hidden = !groups.length || state.groupsOverlap;
    $("graph-group-caption").textContent = `Show ${noun}`;
    $("graph-group-hint").hidden = !groups.length;
    $("graph-group-hint").textContent = `${groups.length} ${state.groupsTruncated ? "loaded" : "returned"} ${noun}${groups.length === 1 ? "" : "s"}. Choose a ${noun} or a result row to see only its vertices and internal connections.${state.groupsOverlap ? ` These ${noun}s share vertices.` : ""}`;
    $("overlap-control").hidden = !state.groupsOverlap;
    $("group-summary").hidden = !groups.length;
    const counts = [...(state.groupMemberships?.values() || [])], sizes = groups.map(group => group.vertices.size);
    const summary = state.groupSummary || {groups: groups.length, unique_members: counts.length, shared_members: counts.filter(keys => keys.size > 1).length, smallest: sizes.reduce((a, b) => Math.min(a, b), Infinity), largest: sizes.reduce((a, b) => Math.max(a, b), 0)};
    $("group-summary").textContent = groups.length ? `${state.groupsTruncated && !state.groupSummary ? "Loaded groups: " : ""}${summary.groups} ${noun}s · ${summary.unique_members} distinct members · sizes ${summary.smallest}–${summary.largest} · ${summary.shared_members} shared members. Shared members belong to more than one group in the full retained output.${state.groupsTruncated ? " Group colors use loaded groups; search the table to find other members." : ""}` : "";
    $("graph-group").replaceChildren(node("option", {value: ""}, state.resultView ? "Input context" : "Full network")); $("group-legend").replaceChildren();
    for (const group of groups) {
      const category = state.resultView?.view_spec?.nodes?.color?.categories?.find(c => W.idKey(c.value) === group.key);
      if (category) { group.color = category.color; group.label = category.label; }
    }
    if (groups.length) {
      const all = node("button", {"aria-pressed": String(!filter)}, state.resultView ? "Input context" : `All ${groups.length} ${noun}s`); all.addEventListener("click", () => filterGraphGroup("")); $("group-legend").append(all);
      for (const group of groups) {
        $("graph-group").append(node("option", {value: group.key}, `${group.label} · ${group.vertices.size} vertices`));
        if (!state.groupsOverlap) {
          const button = node("button", {"aria-pressed": String(group === filter), "data-group": group.key}), swatch = node("span", {class: "group-swatch", "aria-hidden": "true"}); swatch.style.backgroundColor = group.color;
          button.append(swatch, node("span", {}, `${group.label} (${group.vertices.size})`)); button.addEventListener("click", () => filterGraphGroup(group.key)); $("group-legend").append(button);
        }
      }
    }
    if (!groups.length && state.colorGroups) {
      $("group-legend").hidden = false;
      $("group-legend").append(node("span", {class: "legend-caption"}, `Colours: ${state.colorGroups.method}`));
      for (const entry of state.colorGroups.legend) {
        const item = node("span", {class: "legend-entry"}), swatch = node("span", {class: "group-swatch", "aria-hidden": "true"}); swatch.style.backgroundColor = entry.color;
        item.append(swatch, node("span", {}, `${entry.label} (${entry.size})`)); $("group-legend").append(item);
      }
    }
    $("group-legend").setAttribute("aria-label", groups.length ? `${title(noun)} colors and filters` : "Graph colours");
    $("graph-group").value = filter?.key || "";
    $("graph-layout").querySelector('[value="groups"]').textContent = noun === "clique" ? "By clique" : "By group";
    $("graph-layout").querySelector('[value="groups"]').disabled = !groups.length || state.groupsOverlap;
    if ((!groups.length || state.groupsOverlap) && $("graph-layout").value === "groups") $("graph-layout").value = "cose";
    $("graph-layout").querySelector('[value="computed"]').disabled = state.port?.type !== "vertex_positions";
    if (state.port?.type !== "vertex_positions" && $("graph-layout").value === "computed") $("graph-layout").value = "cose";
    $("preview-scope").textContent = "";
    if (!state.selected.size) $("selection-detail").textContent = filter ? `Showing ${filter.label.toLowerCase()}. Select a node to inspect it.` : "Select a node or a result row to inspect it.";
    const source = filter && state.groupGraph?.key === filter.key ? databaseWorkspace?.overlayGraph(state.groupGraph.data) || state.groupGraph.data : data;
    window.GraphMineExplorer?.clearTime?.();
    if (!source?.vertices || !window.cytoscape) return;
    const vertices = source.vertices.filter(v => !filter || filter.vertices.has(W.idKey(v.id))).slice(0, state.resultView ? 50000 : 2000), keys = new Set(vertices.map(v => W.idKey(v.id)));
    const edges = (flows || source.edges).filter(e => keys.has(W.idKey(e.source)) && keys.has(W.idKey(e.target))).slice(0, state.resultView ? 100000 : 5000);
    const positions = graphPositions(vertices), colors = new Map(groups.map(group => [group.key, group.color]));
    // Score results: node size grows with the score (min to max).
    const field = state.port?.type === "vertex_scores" ? state.port.score_field || "score" : null, scores = new Map();
    if (field) for (const row of state.port.value) if (typeof row?.[field] === "number") scores.set(W.idKey(row.vertex), row[field]);
    const low = [...scores.values()].reduce((a, b) => Math.min(a, b), Infinity), high = [...scores.values()].reduce((a, b) => Math.max(a, b), -Infinity);
    const size = key => scores.has(key) && high > low ? 16 + 30 * (scores.get(key) - low) / (high - low) : 25;
    let elements = vertices.map(v => ({position: positions.get(W.idKey(v.id)), data: {id: W.idKey(v.id), size: size(W.idKey(v.id)), label: String(v.label || v.name || v.id), original: v, entity: v.id, color: filter?.color || colors.get(state.groupMembership?.get(W.idKey(v.id))) || state.colorGroups?.colors.get(W.idKey(v.id)) || "#73a991"}}));
    edges.forEach((e, index) => elements.push({data: {id: `edge:${index}`, source: W.idKey(e.source), target: W.idKey(e.target), original: e}}));
    if (state.resultView?.view_spec && window.GraphMineViewStyle) {
      const styled = window.GraphMineViewStyle.renderData(W, {...source, vertices, edges}, state.resolvedViewSpec || state.resultView.view_spec, state.visualOverrides);
      elements = styled.elements; for (const element of elements) if (positions.has(element.data.id)) element.position = positions.get(element.data.id);
      state.viewStyleData = styled;
    }
    const direction = flowMode || source.graph?.directed ? "triangle" : "none";
    const layout = $("graph-layout").value;
    const webgl = Boolean(state.resultView?.view_spec && vertices.length > 2000 && window.GraphMineViewStyle.canWebGL({edges}));
    const rendered = graphView.render(state.cy, {container: $("network"), elements, webgl, minZoom: state.resultView?.view_spec ? .8 : .000001, maxZoom: state.resultView?.view_spec ? 1.8 : 20, wheelSensitivity: .2, selectionType: "additive", boxSelectionEnabled: true, style: state.resultView?.view_spec ? window.GraphMineViewStyle.stylesheet(direction === "triangle") : [
      {selector: "node", style: {"background-color": "data(color)", "border-color": "#fff", "border-width": 2, width: "data(size)", height: "data(size)", label: "data(label)", "font-size": 10, color: "#284a42", "text-valign": "bottom", "text-margin-y": 5, "text-background-color": "#fdfefb", "text-background-opacity": .8, "text-background-padding": 2}},
      {selector: "edge", style: {width: flowMode ? 3 : 1.4, "line-color": flowMode ? "#4179b5" : "#adc5b9", "target-arrow-color": flowMode ? "#4179b5" : "#91afa0", "target-arrow-shape": direction, "curve-style": "bezier", opacity: .8}},
      {selector: "node.chosen", style: {"border-color": "#223e34", "border-width": 4}},
      {selector: "node.shared-member", style: {"border-color": "#a34496", "border-width": 5, "border-style": "double"}},
      {selector: "edge.chosen", style: {width: 4, "line-color": "#223e34", "target-arrow-color": "#223e34", opacity: 1}},
      {selector: "node.faded", style: {opacity: .45}},
      {selector: "edge.faded", style: {opacity: .1}},
    ], layout: layoutOptions(positions)}, W.stringify([state.session?.id ?? null, viewScope(), webgl]), layout,
    layout === "computed" ? state.port.value : layout === "groups" ? [...positions] : null);
    state.cy = rendered.cy;
    if (!rendered.reused) {
    state.cy.on("tap", "node", event => {
      state.selectedItems = new Set();
      if (state.resultView?.view_spec || event.originalEvent?.shiftKey || event.originalEvent?.ctrlKey || event.originalEvent?.metaKey) { if (state.selected.has(event.target.id())) state.selected.delete(event.target.id()); else state.selected.add(event.target.id()); }
      else state.selected = new Set([event.target.id()]);
      state.selectedEdges = new Set();
      applySelection();
    });
    state.cy.on("tap", "edge", event => { const edge = event.target.data("original"); state.selectedEdges = new Set([W.idKey(edge.id)]); state.selected = new Set([W.idKey(edge.source), W.idKey(edge.target)]); applySelection(); });
    }
    const n = data.vertex_count ?? data.vertices.length, m = flows ? flows.length : data.edge_count ?? data.edges.length;
    const truncated = data.vertices_truncated || data.edges_truncated || (filter ? vertices.length < filter.vertices.size || edges.length === 2000 && data.edges.length > 2000 : vertices.length < n || edges.length < m);
    state.previewScope = filter ? `${filter.label}: ${vertices.length} of ${filter.vertices.size} vertices; ${edges.length} connections within this ${noun}. Full input: ${n} vertices; ${m} connections. ` : `Preview: ${vertices.length} of ${n} vertices; ${edges.length} of ${m} connections. `;
    if (truncated) state.previewScope += "The preview is truncated. ";
    if (scores.size) state.previewScope += `Node size shows ${title(field).toLowerCase()}. `;
    if (flowMode) state.previewScope += state.resultView ? "Highlighted connections carry positive computed flow; the flow and cut details remain in the saved result. " : "Arrows show positive computed flow, including directions on undirected inputs. Click a connection for its recorded flow and capacity. ";
    renderPreviewScope();
    applySelection();
    window.GraphMineExplorer?.timeView?.(exploration?.settings()?.filters);
    resultViews?.decorate();
    visualization?.afterGraph(rendered.reused);
    databaseWorkspace?.decorate();
    exploration?.afterGraph();
  }
  function renderPreviewScope() {
    if (!state.graph) return;
    if (state.resultView?.view_spec && state.cy) { visualization?.updateCounts(); return; }
    const computed = $("graph-layout").value === "computed" && state.port?.type === "vertex_positions";
    $("preview-scope").textContent = state.previewScope + (state.port?.type === "pattern_collection" ? "Canonical pattern; vertex IDs are local to this pattern. " : "") + (computed ? `Computed coordinates${state.port.value[0]?.coordinates?.length === 3 ? " (XY projection of 3D)" : ""}; display scale is uniform.` : "Layout positions are for display only.");
  }
  function layoutOptions(positions) {
    if (["force", "hierarchical", "clustered", "bipartite", "radial", "concentric"].includes($("graph-layout").value)) return {name: "preset", positions: n => positions?.get(n.id()) || n.position(), fit: false};
    if ($("graph-layout").value === "groups" && state.groups?.length) {
      const grouped = positions || graphPositions(state.cy.nodes().map(n => n.data("original")));
      return {name: "preset", positions: n => grouped.get(n.id()), animate: false, fit: true, padding: 35};
    }
    if ($("graph-layout").value === "computed" && state.port?.type === "vertex_positions") {
      let scale = 1;
      for (const row of state.port.value) scale = Math.max(scale, Math.abs(row.coordinates[0]), Math.abs(row.coordinates[1]));
      const positions = new Map(state.port.value.map(row => [W.idKey(row.vertex), {x: row.coordinates[0] / scale * 200, y: row.coordinates[1] / scale * 200}]));
      return {name: "preset", positions: n => positions.get(n.id()), animate: false, fit: true, padding: 35};
    }
    return {name: $("graph-layout").value, animate: false, randomize: false, fit: true, padding: 35, nodeRepulsion: () => 7000, idealEdgeLength: () => 70};
  }
  function rowVertices(row) {
    if (!state.port) return [];
    if (state.port.type === "pattern_collection") return [];
    if (state.port.type === "graph") return row?.vertices?.map(vertex => vertex.id) || [];
    if (state.port.type === "vertex_set") return [row];
    const members = values => values.flatMap(v => v && typeof v === "object" ? v.data_vertex !== undefined ? [v.data_vertex] : [] : [v]);
    if (Array.isArray(row) && ["vertex_mappings", "walk_sample"].includes(state.port.type)) return members(row);
    if (state.port.type === "edge_ids") {
      const edge = state.graph?.edges?.find(e => W.idKey(e.id) === W.idKey(row));
      return edge ? [edge.source, edge.target] : [];
    }
    if (!row || typeof row !== "object" || Array.isArray(row)) return [];
    if (state.port.vertex_field && row[state.port.vertex_field] !== undefined) return [row[state.port.vertex_field]];
    if (Array.isArray(row.vertices)) return members(row.vertices);
    if (Array.isArray(row.left_vertices) && Array.isArray(row.right_vertices)) return [...row.left_vertices, ...row.right_vertices];
    if (Array.isArray(row.left) && Array.isArray(row.right)) return [...row.left, ...row.right];
    if (row.vertex !== undefined) return [row.vertex];
    if (row.source !== undefined && row.target !== undefined) return [row.source, row.target];
    return [];
  }
  function selectRow(row, position) {
    state.selectedItems = new Set([position ?? state.rows.indexOf(row)]);
    if (resultViews && state.resultView) {
      // Give immediate local feedback while the saved graph view is fetched.
      // The response reconciles highlights against the immutable result.
      if (state.port?.type === "pattern_collection") {
        state.patternId = row.pattern_id; state.selected.clear(); renderGraph(row.pattern);
      }
      applySelection();
      void resultViews.select(position ?? state.rows.indexOf(row)); return;
    }
    if (state.port?.type === "pattern_collection") {
      state.patternId = row.pattern_id; state.selected.clear(); renderGraph(row.pattern); applySelection(); return;
    }
    if (state.port?.type === "vertex_groups") {
      const index = position ?? state.rows.indexOf(row), key = W.idKey(row.group ?? index);
      if (!state.groups.some(group => group.key === key) && index >= 0) {
        const vertices = new Set(row.vertices.map(W.idKey));
        state.groups.push({key, id: row.group ?? index, index, label: groupLabel(row.group ?? index, index), vertices, color: "#73a991"});
        for (const vertex of vertices) {
          if (!state.groupMemberships.has(vertex)) state.groupMemberships.set(vertex, new Set());
          state.groupMemberships.get(vertex).add(key);
          if (state.groupMemberships.get(vertex).size > 1) state.groupsOverlap = true;
          state.groupMembership.set(vertex, key);
        }
        if (state.groupsOverlap) state.groupMembership.clear();
      }
      if (state.groups.some(group => group.key === key)) filterGraphGroup(key);
    }
    const ids = rowVertices(row); if (!ids.length) return;
    state.selected = new Set(ids.map(W.idKey));
    // A selected path highlights its own connections, not every edge touching it.
    state.selectedEdges = state.port?.type === "path_set" && Array.isArray(row.edges) ? new Set(row.edges.map(W.idKey)) : null;
    const visible = ids.filter(id => state.cy?.getElementById(W.idKey(id)).length);
    $("selection-detail").textContent = `${ids.length} selected: ${ids.map(W.idLabel).join(", ")}${visible.length < ids.length ? `\n${ids.length - visible.length} selected entities are outside this graph preview.` : ""}`;
    applySelection();
  }
  async function loadFullMemberships() {
    if (!$("highlight-overlap").checked || !state.groupsTruncated || !state.groupPort || !state.cy || state.membershipRequest) return;
    const counts = state.fullMemberships, vertices = state.cy.nodes().map(n => n.data("entity")).filter(id => !counts.has(W.idKey(id)));
    if (!vertices.length) return;
    const pending = {}, epoch = state.epoch;
    state.membershipRequest = pending;
    const path = [state.record.id, "steps", $("result-step").value, "ports", state.groupPort, "memberships"].map(encodeURIComponent).join("/");
    try {
      const response = await api(`/api/workflows/${path}?expected_revision=${state.record.revision}`, {method: "POST", body: W.stringify({vertices})}, 2);
      if (epoch !== state.epoch || counts !== state.fullMemberships) return;
      if (!Array.isArray(response?.memberships)) throw new Error("Membership counts were not returned.");
      const returned = new Map(response.memberships.map(row => [W.idKey(row.vertex), row.groups]));
      if (vertices.some(id => !Number.isInteger(returned.get(W.idKey(id))))) throw new Error("Membership counts were incomplete.");
      for (const id of vertices) counts.set(W.idKey(id), returned.get(W.idKey(id)));
      applySelection();
    } catch (error) {
      if (epoch !== state.epoch || counts !== state.fullMemberships) return;
      $("highlight-overlap").checked = false; applySelection();
      notice(`Could not check shared members: ${error.message}`, true);
    } finally {
      if (state.membershipRequest === pending) {
        state.membershipRequest = null;
        // The visible graph may have changed while this request was in flight.
        void loadFullMemberships();
      }
    }
  }
  function applySelection() {
    exploration?.changed();
    if (state.cy) {
      state.cy.nodes().forEach(n => { n.toggleClass("chosen", state.selected.has(n.id())); n.toggleClass("faded", state.resultView?.view_spec ? n.data("original")?.view?.result === false : state.selected.size > 0 && !state.selected.has(n.id())); n.toggleClass("shared-member", $("highlight-overlap").checked && (state.groupsTruncated ? state.fullMemberships?.get(n.id()) || 0 : state.groupMemberships?.get(n.id())?.size || 0) > 1); });
      void loadFullMemberships();
      const path = state.selected.size > 0 && state.selectedEdges;
      state.cy.edges().forEach(e => {
        const onPath = Boolean(path) && path.has(W.idKey(e.data("original")?.id));
        e.toggleClass("chosen", onPath);
        e.toggleClass("faded", state.resultView?.view_spec ? e.data("original")?.view?.result === false && !onPath : state.selected.size > 0 && (path ? !onPath : !(state.selected.has(e.source().id()) || state.selected.has(e.target().id()))));
      });
    }
    document.querySelectorAll("[data-result-row]").forEach(el => {
      const index = Number(el.dataset.resultRow), remoteRow = state.remote && el.tagName === "TR", row = (remoteRow ? state.pageRows : state.rows)[index], ids = rowVertices(row);
      const position = remoteRow ? state.pagePositions?.[index] ?? index : index;
      const active = state.port?.type === "pattern_collection" ? row?.pattern_id === state.patternId : state.port?.type === "vertex_groups" && state.groupFilter ? W.idKey(row?.group ?? position) === state.groupFilter : ids.length > 0 && ids.every(id => state.selected.has(W.idKey(id)));
      el.setAttribute(el.tagName === "TR" ? "aria-selected" : "aria-pressed", String(state.resultView?.view_spec ? state.selection.item?.index === position : active || state.selectedItems?.has(position)));
    });
    visualization?.selectionChanged();
  }
  function renderOutput() {
    $("metrics").replaceChildren(); $("chart").replaceChildren();
    $("group-filters").hidden = state.port?.type !== "vertex_groups";
    if (state.groups?.length) {
      const count = state.groupSummary?.groups ?? (state.port?.type === "vertex_groups" ? state.port.total_items : null) ?? state.groups.length;
      const metric = node("div", {class: "metric"}); metric.append(node("strong", {}, String(count)), node("span", {}, state.groupNoun === "clique" ? "Returned cliques" : "Computed groups")); $("metrics").append(metric);
    }
    if (["scalar", "rational_scalar"].includes(state.port?.type)) {
      const rational = state.port.type === "rational_scalar", value = rational ? state.port.value.display : state.port.value;
      const metric = node("div", {class: "metric"}); metric.append(node("strong", {}, `${rational && !state.port.value.display_is_exact ? "≈ " : ""}${display(value)}`), node("span", {}, $("result-port").selectedOptions[0]?.textContent || "Value"));
      if (rational) metric.append(node("p", {class: "parameter-hint"}, state.port.value.display_is_exact ? "Exact cost. The numerator and denominator are preserved in the output." : "Display rounded. The exact numerator and denominator are preserved below and in the download."));
      $("metrics").append(metric);
    }
    let chartRows = [];
    if (state.port?.type === "vertex_scores") {
      const field = state.port.score_field || "score";
      chartRows = state.rows.map((row, index) => ({index, row, label: state.graph?.vertices?.find(v => W.idKey(v.id) === W.idKey(row.vertex))?.label || W.idLabel(row.vertex), value: row[field]})).filter(x => typeof x.value === "number" || typeof x.value === "bigint");
    } else if (state.port?.type === "vertex_groups") chartRows = state.rows.map((row, index) => ({index, row, label: groupLabel(row.group ?? index, index), value: row.vertices.length}));
    if (chartRows.length) {
      chartRows.sort((a, b) => {
        const field = state.port.exact_score_field, x = field && a.row[field], y = field && b.row[field];
        if (x && y) {
          const left = BigInt(x.numerator) * BigInt(y.denominator), right = BigInt(y.numerator) * BigInt(x.denominator);
          return left > right ? -1 : left < right ? 1 : a.index - b.index;
        }
        return a.value > b.value ? -1 : a.value < b.value ? 1 : a.index - b.index;
      });
      const visible = chartRows.slice(0, 20), max = Math.max(...visible.map(r => Math.abs(Number(r.value))), 0);
      $("chart").append(node("p", {class: "chart-heading"}, state.port.type === "vertex_groups" ? `Largest ${visible.length} of ${chartRows.length} ${state.port.value_truncated ? "loaded" : "returned"} ${state.groupNoun}s · number of vertices` : `${title(state.port.score_field || "score")} · highest ${visible.length} of ${chartRows.length} scored rows`));
      if (visible.some(row => row.value < 0)) $("chart").append(node("p", {class: "muted"}, "Bar length shows magnitude; negative values are orange. Labels retain the sign."));
      if (!Number.isFinite(max)) $("chart").append(node("p", {class: "muted"}, "These values exceed the chart range. Exact values remain in the table."));
      else for (const item of visible) {
        const button = node("button", {class: "bar-row", "data-result-row": item.index, "aria-pressed": "false", title: `${item.label}: ${display(item.value)}`});
        const track = node("span", {class: "bar-track", "aria-hidden": "true"}), fill = node("span", {class: "bar-fill"}); fill.style.display = "block"; fill.style.width = `${max ? Math.abs(Number(item.value)) / max * 100 : 0}%`; if (Number(item.value) < 0) fill.style.backgroundColor = "#c27b65";
        if (state.port.type === "vertex_groups") { const group = state.groups?.find(g => g.key === W.idKey(item.row.group ?? item.index)); if (group) fill.style.backgroundColor = group.color; }
        track.append(fill);
        button.append(node("span", {class: "bar-label"}, item.label), track, node("span", {class: "bar-value", title: display(item.value)}, `${item.row.rounded || compact(item.value) !== display(item.value) ? "≈ " : ""}${compact(item.value)}`));
        button.addEventListener("click", () => selectRow(item.row, item.index)); $("chart").append(button);
      }
    }
    window.GraphMineExplorer?.embedding?.();
    resultViews?.renderBlocks();
    filterRows();
  }
  async function loadRemotePage() {
    const remote = state.remote, epoch = state.epoch, search = $("table-search").value.trim();
    const request = state.remoteRequest = (state.remoteRequest || 0) + 1;
    const filters = groupFilters();
    if (!filters) return;
    const query = new URLSearchParams({offset: state.page * PAGE, limit: PAGE, expected_revision: state.record.revision});
    if (search) query.set("search", search);
    for (const [key, value] of Object.entries(filters)) if (value !== null) query.set(key, value);
    const path = [state.record.id, "steps", remote.step, "ports", remote.port].map(encodeURIComponent).join("/");
    let page;
    state.remoteLoading = true; state.remoteError = null; resultContext?.refresh();
    try { page = await api(`/api/workflows/${path}?${query}`); }
    catch (error) {
      if (epoch !== state.epoch || remote !== state.remote || request !== state.remoteRequest) return;
      state.remoteLoading = false; state.remoteError = error.message;
      $("table-count").textContent = "Table page unavailable"; resultContext?.refresh(); throw error;
    }
    if (epoch !== state.epoch || remote !== state.remote || request !== state.remoteRequest) return;
    state.remoteLoading = false;
    state.pageRows = page.items; state.pagePositions = page.positions || page.items.map((_, i) => page.offset + i); remote.matched = page.matched_items;
    state.filtered = page.items.map((_, index) => index); renderTable();
  }
  function groupFilters() {
    if (state.port?.type !== "vertex_groups") return {};
    const min = $("group-min-size"), max = $("group-max-size"), member = $("group-member").value.trim();
    const minSize = min.value === "" ? null : Number(min.value), maxSize = max.value === "" ? null : Number(max.value);
    let error = "";
    if (!min.validity.valid || !max.validity.valid || [minSize, maxSize].some(n => n !== null && (!Number.isSafeInteger(n) || n < 0))) error = "Sizes must be nonnegative whole numbers.";
    else if (minSize !== null && maxSize !== null && minSize > maxSize) error = "Minimum size must not exceed maximum size.";
    let entity = member;
    if (member) {
      try { entity = W.parse(member); } catch { /* A plain text ID is also allowed. */ }
      if (!["string", "bigint"].includes(typeof entity) && !(typeof entity === "number" && Number.isInteger(entity))) error = "A member ID must be an integer or text.";
    }
    $("group-filter-status").textContent = error || "Filters apply to the retained groups in this table. Use quotes for text IDs, such as \"42\".";
    return error ? null : {min_size: minSize, max_size: maxSize, member: member ? W.stringify(entity) : null};
  }
  function filterRows() {
    state.remoteRequest = (state.remoteRequest || 0) + 1;
    const filters = groupFilters();
    if (!filters) {
      clearTimeout(state.remoteTimer); state.filtered = []; state.remoteLoading = false;
      if (state.remote) { state.remote.matched = 0; state.remoteError = $("group-filter-status").textContent; }
      renderTable(); return;
    }
    if (state.remote) {
      state.page = 0; clearTimeout(state.remoteTimer);
      state.remoteLoading = true; state.remoteError = null;
      state.pageRows = []; state.pagePositions = []; state.filtered = []; renderTable();
      $("table-count").textContent = "Loading rows…";
      $("table-prev").disabled = true; $("table-next").disabled = true;
      state.remoteTimer = setTimeout(() => loadRemotePage().catch(error => notice(error.message, true)), 250);
      return;
    }
    const text = $("table-search").value.trim(), query = text.toLocaleLowerCase(), scoped = /^([A-Za-z_][A-Za-z0-9_]*):(.*)$/s.exec(text);
    let expected;
    if (scoped) { try { expected = W.parse(scoped[2].trim()); } catch { expected = scoped[2].trim(); } }
    state.filtered = state.rows.map((_, index) => index).filter(i => {
      const row = state.rows[i];
      if (state.port?.type === "vertex_groups") {
        const members = new Set(row.vertices.map(W.idKey));
        if (filters.min_size !== null && members.size < filters.min_size || filters.max_size !== null && members.size > filters.max_size || filters.member !== null && !members.has(W.idKey(W.parse(filters.member)))) return false;
      }
      if (!query) return true;
      if (scoped) return row && typeof row === "object" && Object.hasOwn(row, scoped[1]) && W.stringify(row[scoped[1]]) === W.stringify(expected);
      if (state.port?.type === "vertex_groups" && state.groupNoun === "clique" && groupLabel(row.group ?? i, i).toLocaleLowerCase().includes(query)) return true;
      return W.stringify(row).toLocaleLowerCase().includes(query);
    });
    state.page = 0; renderTable();
  }
  function tableRows() { return state.remote ? state.pageRows : state.rows; }
  function renderTable() {
    if (visualization?.renderItemTable()) return;
    const head = $("result-table").querySelector("thead"), body = $("result-table").querySelector("tbody"); head.replaceChildren(); body.replaceChildren();
    const rows = tableRows(), indices = state.remote ? state.filtered : state.filtered.slice(state.page * PAGE, (state.page + 1) * PAGE), objectRows = rows.some(r => r !== null && typeof r === "object" && !Array.isArray(r));
    const keys = objectRows ? [...new Set(rows.flatMap(r => r && typeof r === "object" && !Array.isArray(r) ? Object.keys(r) : ["value"]))] : ["value"];
    const cliques = state.port?.type === "vertex_groups" && state.groupNoun === "clique";
    const tr = node("tr"); keys.forEach(key => tr.append(node("th", {scope: "col"}, cliques && key === "group" ? "Clique" : title(key)))); head.append(tr);
    indices.forEach(index => {
      const row = rows[index], record = objectRows && row && typeof row === "object" && !Array.isArray(row) ? row : {value: row};
      const tr = node("tr", {"data-result-row": index, "aria-selected": "false"});
      tr.dataset.viewEntities = W.stringify(rowVertices(row));
      keys.forEach((key, position) => {
        const value = record[key] ?? null, isEntity = ["vertex", "source", "target", state.port?.vertex_field].includes(key) || key === "value" && state.port?.type === "vertex_set";
        const label = isEntity && (state.viewLabels?.get(W.idKey(value)) || state.graph?.vertices?.find(v => W.idKey(v.id) === W.idKey(value))?.label);
        // Numbers read as in the chart (≈ when rounded); the full value is the tooltip.
        const text = cliques && key === "group" ? groupLabel(value, state.remote ? state.pagePositions?.[index] ?? index : index) : state.port?.type === "pattern_collection" && key === "pattern" ? `${record.vertex_count} vertices · ${record.edge_count} connections` : label ? String(label) : isEntity && value !== null ? W.idLabel(value) : `${key === "value" && record.rounded && record.exact_value || compact(value) !== display(value) ? "≈ " : ""}${compact(value)}`, td = node("td", {title: label ? `${label} · ${W.idLabel(value)}` : compact(value) !== display(value) ? display(value) : text});
        if (position === 0 && (rowVertices(row).length || state.port?.type === "pattern_collection")) { const button = node("button", {}, state.port?.type === "pattern_collection" ? `View pattern ${index + 1}` : text); button.addEventListener("click", () => selectRow(row, state.remote ? state.pagePositions?.[index] ?? index : index)); td.append(button); } else td.textContent = text;
        tr.append(td);
      }); body.append(tr);
    });
    if (!indices.length) { const tr = node("tr"); tr.append(node("td", {colspan: Math.max(1, keys.length)}, state.port ? "No matching output rows." : "Choose an analysis to see computed results.")); body.append(tr); }
    const matched = state.remote ? state.remote.matched : state.filtered.length, pages = Math.max(1, Math.ceil(matched / PAGE));
    $("table-count").textContent = state.remote ? `${matched.toLocaleString()} of ${state.remote.total.toLocaleString()} rows` : `${state.filtered.length} of ${state.rows.length} retained rows`;
    $("table-page").textContent = `${state.page + 1} / ${pages}`;
    $("table-prev").disabled = state.page === 0; $("table-next").disabled = state.page + 1 >= pages;
    $("table-scope").textContent = state.port ? `This table pages over the retained output. ${state.port.complete ? "The output collection is complete." : "The output collection is incomplete or count-only."} Search filters this table, not the computation.` : "Computed values will appear after an analysis.";
    if (state.rows.some(row => row?.rounded && row?.exact_value)) $("table-scope").textContent += " Approximate displays use ≈. Exact numerators and denominators are preserved in the table and download.";
    if (state.remote) $("table-scope").textContent += ` This table searches all ${state.remote.total.toLocaleString()} retained rows. Charts use ${state.rows.length.toLocaleString()} loaded rows.${state.resultView ? " The focused graph resolves the full saved output before preview limits." : ""}`;
    resultContext?.refresh();
    void visualization?.loadLabels(indices.map(i => rows[i])); visualization?.applyFilters();
    applySelection();
  }
  async function loadCapabilities(generation, signal, refresh = false) {
    try {
      // An explicit reconnect re-verifies instead of reading the shared cache.
      const caps = await api(`/api/analytics/capabilities${refresh ? "?refresh=true" : ""}`, {signal});
      if (generation !== connectionGeneration) return;
      state.caps = caps; capabilityVersion++;
      const verified = caps.problems.filter(c => c.execution.cpu || c.execution.gpu).length;
      $("connection-state").textContent = verified ? "" : "Calculations unavailable";
      $("connection-state").dataset.state = verified ? "ready" : "unavailable";
      const gpuAvailable = caps.device_configuration?.gpu_available ?? caps.device_configuration?.gpu_configured;
      $("device").querySelector('[value="gpu"]').disabled = !gpuAvailable;
      $("device-note").textContent = gpuAvailable ? "Automatic prefers a verified GPU algorithm compatible with your inputs and requested quality, then falls back to CPU." : "No permitted GPU is currently available. Automatic falls back to CPU.";
      $("planner-note").textContent = caps.question_planner_enabled ? "Type / for commands · Enter to send" : "Question planning is disabled. You can build a plan in Expert mode.";
      renderProblems();
      if (state.record) renderWorkflow();
      if (state.session) renderConversation();
      if (state.result && !state.resultView) void resultViews?.load();
    } catch (error) {
      if (generation !== connectionGeneration) return;
      console.error("Could not load analytics capabilities", error);
      state.caps = null;
      $("connection-state").textContent = "Analysis unavailable";
      $("connection-state").dataset.state = "unavailable";
      $("planner-note").textContent = "Calculations are unavailable. Reconnect to try again.";
      notice("Analysis is unavailable. You can still choose a domain and open saved conversations. Reconnect to try again.", true);
    } finally {
      if (generation === connectionGeneration) { capabilitiesLoading = false; updateControls(); }
    }
  }
  async function connect(refresh = false) {
    const generation = ++connectionGeneration;
    capabilitiesController?.abort();
    capabilitiesController = new AbortController();
    state.caps = null; capabilitiesLoading = true; updateControls(); renderProblems();
    $("connection-state").textContent = "Connecting…";
    try {
      state.domains = await api("/api/domains");
    } catch (error) {
      capabilitiesLoading = false;
      $("connection-state").textContent = "Offline";
      $("domain-grid").replaceChildren(node("p", {class: "muted"}, "Could not load domains. Check your connection settings and reconnect."));
      throw error;
    }
    renderDomains();
    $("connection-state").textContent = "Checking calculations…";
    $("planner-note").textContent = "Calculations are loading. You can choose a domain and add data.";
    // Native verification must not hold the domain picker or conversation navigation.
    void loadCapabilities(generation, capabilitiesController.signal, refresh);
    await loadSessions();
    // The initial connection runs inside runAction; allow restoring a saved route.
    const match = /^#workspace\/([^/]+)/.exec(location.hash);
    if (match && !await openSession(decodeURIComponent(match[1]))) return;
    await applyRoute();
  }
  document.querySelectorAll("[data-mode]").forEach(button => button.addEventListener("click", () => { try { setMode(button.dataset.mode); } catch (error) { notice(error.message, true); } }));
  $("connection-button").addEventListener("click", () => { $("api-base").value = state.base; $("api-token").value = state.token; $("connection-dialog").showModal(); });
  $("close-connection").addEventListener("click", () => $("connection-dialog").close());
  $("connection-form").addEventListener("submit", event => { event.preventDefault(); state.base = $("api-base").value.trim().replace(/\/$/, ""); state.token = $("api-token").value.trim(); save("graphmine.apiBase", state.base); save("graphmine.apiToken", state.token); $("connection-dialog").close(); runAction(() => connect(true)); });
  $("chat-domain-label").addEventListener("click", () => { location.hash = ""; });
  $("nav-new-chat").addEventListener("click", () => { if (!state.busy) { location.hash = ""; window.GraphMineShell.setView("domains"); } });
  $("show-all-domains").addEventListener("click", () => {
    const expanded = $("show-all-domains").getAttribute("aria-expanded") !== "true";
    $("show-all-domains").setAttribute("aria-expanded", String(expanded));
    $("show-all-domains").textContent = expanded ? "Show fewer domains ↑" : "Explore all domains ↓";
    $("domain-grid").querySelectorAll(".domain-card").forEach((button, index) => { button.hidden = !expanded && index >= 6; });
  });
  $("adjust-parameters").addEventListener("click", () => {
    const editors = [...$("workflow-steps").querySelectorAll("[data-parameter-editor]")];
    editors.forEach(editor => editor.open = true);
    const first = editors.find(editor => editor.querySelector("[data-parameter]"));
    if (first) { first.scrollIntoView({block: "nearest"}); first.querySelector("[data-parameter]").focus(); }
    else { setMode("expert"); loadEditor(); $("plan-editor").focus(); }
  });
  $("narrow-input").addEventListener("click", () => {
    const record = state.record;
    state.recovery = {id: record.id, revision: record.revision, inputs: W.parse(W.stringify(record.input_files))};
    $("narrow-alias").replaceChildren();
    for (const [alias, input] of Object.entries(record.input_files)) if (input.kind === "graph") $("narrow-alias").append(node("option", {value: alias}, `${alias} · ${state.files.find(file => file.id === input.file_id)?.original_name || "Saved graph"}`));
    $("narrow-upload").value = "";
    renderNarrowInputs(); $("narrow-dialog").showModal();
  });
  $("narrow-alias").addEventListener("change", renderNarrowInputs);
  $("narrow-upload").addEventListener("change", () => runAction(async () => {
    const file = $("narrow-upload").files[0];
    if (!file) return;
    try { await upload(file, "graph"); renderNarrowInputs(); $("narrow-file").value = state.active; }
    catch (error) { $("narrow-feedback").textContent = error.message; }
  }));
  $("narrow-form").addEventListener("submit", event => {
    event.preventDefault(); runAction(async () => {
      try {
        const recovery = state.recovery, file = $("narrow-file").value;
        if (!recovery || recovery.id !== state.record?.id || recovery.revision !== state.record?.revision) throw new Error("This analysis changed. Close this dialog and open Narrow input again.");
        if (!file) throw new Error("Choose a smaller graph first.");
        const inputs = {...recovery.inputs, [$("narrow-alias").value]: {file_id: file, kind: "graph"}};
        await submitPlan(state.record.validation.workflow_plan || state.record.validation.plan, true, null, inputs, "expert");
        $("narrow-dialog").close();
      } catch (error) { $("narrow-feedback").textContent = error.message; }
    });
  });
  $("refresh-sessions").addEventListener("click", () => runAction(loadSessions));
  $("remove-input").addEventListener("click", () => {
    const file = activeFile();
    if (!file || !confirm(`Remove ${file.original_name}? Analyses that already finished keep their results.`)) return;
    runAction(async () => {
      await api(`/api/files/${encodeURIComponent(file.id)}`, {method: "DELETE"});
      state.files = state.files.filter(row => row.id !== file.id); state.previews.delete(file.id);
      state.active = state.files.find(row => !isTable(row) && !isSecondary(row))?.id || ""; renderFiles(); await previewActive();
      notice(`${file.original_name} was removed.`);
    });
  });
  $("back-to-chat").addEventListener("click", () => go("chat"));
  $("result-select").addEventListener("change", () => { if ($("result-select").value) go("results", $("result-select").value); });
  window.addEventListener("hashchange", () => { applyRoute().catch(error => notice(error.message, true)); });
  function projectionSettings() {
    const table = $("projection-table").value, source = $("projection-source").value, target = $("projection-target").value;
    if (!table || !source || !target || source === target) throw new Error("Choose a table and two different endpoint columns.");
    const task = $("projection-task").value, weight = $("projection-weight").value;
    const spec = {version: 1, id: "projected-network", task, edge_table: table, joins: [], source: {field: `${table}.${source}`, type: $("projection-source-type").value}, target: {field: `${table}.${target}`, type: $("projection-target-type").value}, directed: $("projection-directed").checked, duplicates: $("projection-duplicates").value};
    if (weight) spec.weight = {field: `${table}.${weight}`, type: "number", meaning: {shortest_paths: "cost", spanning_tree: "cost", max_flow: "capacity", ranking: "strength", topology: "strength"}[task]};
    return spec;
  }
  function weightNote() {
    $("projection-weight-note").textContent = {topology: "Text IDs keep leading zeros; integer IDs stay numeric. If supplied, weights represent connection strength.", shortest_paths: "Weights represent travel cost or length: smaller values mean shorter paths.", spanning_tree: "Weights represent the cost of keeping a connection.", max_flow: "Weights represent nonnegative flow capacity.", ranking: "Weights represent nonnegative connection strength. Counting repeated records can provide this weight."}[$("projection-task").value];
  }
  async function loadTableSchema() {
    const id = state.tableSources?.[$("projection-table").value], current = ++projectionSchemaGeneration;
    for (const key of ["projection-source", "projection-target", "projection-weight"]) $(key).replaceChildren(node("option", {value: ""}, key === "projection-weight" ? "No weight" : "Choose a column"));
    for (const key of ["projection-source", "projection-target"]) { $(key + "-type").value = "string"; $(key).onchange = null; }
    if (!id || !state.session) return;
    const reads = readScope(); let schema;
    try { schema = await reads.get(`/api/sessions/${state.session.id}/tables/${id}/schema`); }
    catch (error) { if (current !== projectionSchemaGeneration || error.name === "AbortError") return; throw error; }
    if (current !== projectionSchemaGeneration || id !== state.tableSources?.[$("projection-table").value]) return;
    for (const column of schema.columns) for (const key of ["projection-source", "projection-target", "projection-weight"]) $(key).append(node("option", {value: column.name}, column.name));
    for (const key of ["projection-source", "projection-target"]) $(key).onchange = () => { $(key + "-type").value = schema.columns.find(column => column.name === $(key).value)?.type === "integer" ? "integer" : "string"; };
    $("projection-feedback").textContent = `${schema.row_count} records. Empty join keys do not match. Numeric conversions and duplicate handling are explicit.`;
    weightNote();
  }
  async function refreshTables(selectedFileId = null) {
    state.tableSources = {};
    $("projection-table").replaceChildren();
    state.files.filter(isTable).forEach((file, i) => { const alias = `table_${i + 1}`; state.tableSources[alias] = file.id; $("projection-table").append(node("option", {value: alias}, `${alias} · ${file.original_name}`)); });
    const selected = Object.keys(state.tableSources).find(alias => state.tableSources[alias] === selectedFileId);
    if (selected) $("projection-table").value = selected;
    $("table-aliases").textContent = state.files.filter(isTable).map((file, i) => `table_${i + 1}: ${file.original_name}`).join(" · ") || "Add a query table or upload CSV tables to begin.";
    await loadTableSchema();
  }
  function projectionAction(action) { return runAction(async () => { try { await action(); } catch (error) { $("projection-feedback").textContent = error.message; } }); }
  document.querySelectorAll("[data-close]").forEach(button => button.addEventListener("click", () => $(button.dataset.close).close()));
  $("workflow-sync-retry").addEventListener("click", () => { if (state.record) pollWorkflow(0); });
  new ResizeObserver(sizeWorkflowSync).observe($("workflow-sync"));
  $("open-projection").addEventListener("click", () => projectionAction(async () => { await ensureSession(); $("projection-dialog").showModal(); await refreshTables(); }));
  document.addEventListener("graphmine:project-table", event => projectionAction(async () => { await ensureSession(); $("projection-dialog").showModal(); await refreshTables(event.detail?.fileId); }));
  $("table-upload").addEventListener("change", () => projectionAction(async () => {
    for (const file of $("table-upload").files) { const body = new FormData(); body.append("file", file); body.append("role", "attachment"); state.files.push(await api(`/api/sessions/${state.session.id}/files`, {method: "POST", body})); }
    $("table-upload").value = ""; renderFiles(); await refreshTables();
  }));
  $("projection-table").addEventListener("change", () => loadTableSchema().catch(error => { if (error.name !== "AbortError") $("projection-feedback").textContent = error.message; }));
  $("projection-task").addEventListener("change", weightNote);
  $("projection-template").addEventListener("click", () => projectionAction(async () => { $("projection-editor").value = W.stringify(projectionSettings(), true); $("projection-advanced").checked = true; }));
  $("projection-form").addEventListener("submit", event => { event.preventDefault(); projectionAction(async () => {
    const projection = $("projection-advanced").checked ? W.parse($("projection-editor").value) : projectionSettings();
    $("projection-feedback").textContent = "Building your graph…";
    const result = await api(`/api/sessions/${state.session.id}/projections`, {method: "POST", body: W.stringify({tables: state.tableSources, projection})});
    state.files.push(result.file); state.kinds[result.file.id] = "graph"; state.active = result.file.id; clearResults(); renderFiles(); await previewActive();
    $("projection-dialog").close(); databaseWorkspace?.close(); setDataOpen(false); notice(`Graph ready: ${result.provenance.retained_rows} source records produced ${result.provenance.edge_count} connections. Construction settings are saved with the graph.`);
  }); });
  $("data-upload").addEventListener("change", () => { const file = $("data-upload").files[0]; if (file) runAction(async () => { await upload(file); $("data-upload").value = ""; }); });
  $("sample-data").addEventListener("click", () => runAction(async () => {
    const ids = ["Alice", "Bob", "Carol", "Dara", "Eli", "Fatima", "Gus"];
    const pairs = [[0,1],[1,2],[0,2],[2,3],[3,4],[4,5],[5,6],[4,6]];
    const graph = {graph: {id: "example-team", directed: false, allows_self_loops: false, allows_parallel_edges: false}, vertices: ids.map(id => ({id, label: id})), edges: pairs.map(([a,b], id) => ({id, source: ids[a], target: ids[b]}))};
    await upload(new File([W.stringify(graph)], "example-team.json", {type: "application/json"}), "graph");
  }));
  $("active-input").addEventListener("change", () => runAction(async () => { state.active = $("active-input").value; renderFiles(); await previewActive(); }));
  $("upload-kind").addEventListener("change", () => { if (activeFile()?.role === "attachment" && !activeFile()?.provenance?.kind) runAction(async () => { state.kinds[state.active] = $("upload-kind").value; renderFiles(); await previewActive(); }); });
  $("device").addEventListener("change", () => { if (state.session) save(`graphmine.device.${state.session.id}`, $("device").value); if (state.problem && !capable(card(state.problem))) state.problem = ""; renderProblems(); });
  $("problem-select").addEventListener("change", () => { state.problem = $("problem-select").value; renderParameters(); });
  $("problem-form").addEventListener("submit", event => { event.preventDefault(); runAction(() => submitPlan(planFromProblem())); });
  commands = window.GraphMineCommands({state, api, W, node, notice, runAction, ensureSession, renderConversation, updateControls, mergeHistory,
    problems: () => (state.caps?.problems || []).filter(capable), onTemplates: () => templates.open(),
    onProblem: id => { requireCapabilities(); state.problem = id || state.problem; renderProblems(); renderParameters(); $("problem-dialog").showModal(); }, quality: selected => plannedQuality(selected).split(" — ")[0]});
  $("question-form").addEventListener("submit", askQuestion);
  $("question").addEventListener("keydown", event => { if (!event.defaultPrevented && event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); if (!state.busy) $("question-form").requestSubmit(); } });
  $("load-editor").addEventListener("click", () => { try { loadEditor(); } catch (error) { notice(error.message, true); } });
  $("edit-plan").addEventListener("click", () => runAction(() => editWorkflowPlan()));
  $("save-editor").addEventListener("click", () => runAction(() => submitPlan(W.parse($("plan-editor").value), Boolean(state.record))));
  $("approve-plan").addEventListener("click", () => runAction(async () => { const record = state.record; state.record = await api(`/api/workflows/${record.id}/run`, {method: "POST", body: W.stringify({workflow_hash: record.validation.workflow_hash, expected_revision: record.revision})}); clearResults(); renderWorkflow(); pollWorkflow(); }));
  $("cancel-workflow").addEventListener("click", async () => { try { clearTimeout(state.poll); state.epoch++; state.record = await api(`/api/workflows/${state.record.id}`, {method: "DELETE"}); renderWorkflow(); await loadSaved(); await loadResults(); notice("Execution cancelled. Completed step artifacts remain saved."); } catch (error) { notice(error.message, true); } });
  $("result-step").addEventListener("change", () => runAction(selectStep)); $("result-port").addEventListener("change", () => runAction(selectPort));
  $("graph-layout").addEventListener("change", () => { if (state.resultView?.view_spec) void visualization?.layout().catch(error => notice(error.message, true)); else state.cy?.layout(layoutOptions()).run(); renderPreviewScope(); }); $("fit-graph").addEventListener("click", () => visualization ? visualization.fit() : state.cy?.fit(undefined, 35));
  $("graph-group").addEventListener("change", () => filterGraphGroup($("graph-group").value));
  $("clear-question-selection").addEventListener("click", () => { state.pendingSelectionInput = null; state.pendingSelectionNames = []; state.selectionProblemIds = null; if (state.resultView) resultViews.clearSelection(); else if (state.groupFilter) filterGraphGroup(""); renderSelectionChip(); });
  $("clear-selection").addEventListener("click", () => { if (state.resultView) resultViews.clearSelection(); else if (state.groupFilter) filterGraphGroup(""); state.selected.clear(); state.selectedItems = new Set(); state.selectedEdges = null; $("selection-detail").textContent = "Selection cleared."; applySelection(); });
  $("table-search").addEventListener("input", filterRows);
  for (const id of ["group-min-size", "group-max-size", "group-member"]) $(id).addEventListener("input", filterRows);
  $("clear-group-filters").addEventListener("click", () => {
    for (const id of ["group-min-size", "group-max-size", "group-member"]) $(id).value = "";
    filterRows();
  });
  $("highlight-overlap").addEventListener("change", applySelection);
  $("flow-direction").addEventListener("change", () => renderGraph(state.graph));
  const turnPage = step => { state.page += step; if (state.remote) loadRemotePage().catch(error => notice(error.message, true)); else renderTable(); };
  $("table-prev").addEventListener("click", () => turnPage(-1)); $("table-next").addEventListener("click", () => turnPage(1));
  $("download-result").addEventListener("click", () => runAction(async () => { if (!state.result) return; const record = state.record; const blob = await api(`/api/workflows/${encodeURIComponent(record.id)}/result?expected_revision=${record.revision}${state.result.partial_workflow ? "&partial=true" : ""}`, {asBlob: true}); const url = URL.createObjectURL(blob), a = node("a", {href: url, download: `graphmine-${record.id}-revision-${record.revision}.json`}); a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }));
  let graphViewport = {width: 0, height: 0};
  new ResizeObserver(([entry]) => {
    const next = entry.contentRect, cy = state.cy;
    if (state.view === "results" && cy) {
      const box = cy.elements().renderedBoundingBox();
      const previouslyFit = graphViewport.width > 0 && box.x1 >= -1 && box.y1 >= -1 && box.x2 <= graphViewport.width + 1 && box.y2 <= graphViewport.height + 1;
      cy.resize();
      // Keep a previously fitted overview visible on smaller screens, while
      // preserving a viewport the user deliberately zoomed or panned.
      const centered = Math.abs((box.x1 + box.x2) / 2 - graphViewport.width / 2) < 24 && Math.abs((box.y1 + box.y2) / 2 - graphViewport.height / 2) < 24;
      if (centered && previouslyFit && (next.width < graphViewport.width || next.height < graphViewport.height)) {
        if (state.resultView?.view_spec) visualization?.fit(); else cy.fit(undefined, 35);
      }
    }
    graphViewport = {width: next.width, height: next.height};
  }).observe($("network"));
  window.GraphMineWorkspace = {state, wire: W};
  resultContext = window.GraphMineResultContext({state, W, node, qualityDescriptions, title, pageSize: PAGE, overlay: () => databaseWorkspace?.settings().overlay_file_id});
  resultViews = window.GraphMineResultViews({state, api, W, node, renderGraph, applySelection, renderSelectionChip, notice, onContext: () => resultContext.refresh(), onView: async view => { await visualization?.prepare(view); renderTable(); }, onClear: () => visualization?.clear(), onRender: () => visualization?.renderCharts(), savedSelection: (...args) => exploration?.selectionFor(...args)});
  databaseWorkspace = window.GraphMineDatabaseWorkspace({state, api, W, node, runAction, notice, openSession, loadSessions, go, renderFiles, renderGraph, previewActive, upload, clearResults, viewScope,
    openData: part => go("data", part === "files" ? "files" : ""),
    dataPartChanged: part => { if (state.view === "data") history.replaceState(null, "", route("data", part === "connection" ? "" : part)); },
    dataReturnLabel: () => /\/results(?:\/|$)/.test(navigation.returnRoute) ? "Back to results" : state.session ? "Back to conversation" : "Back to home",
    leaveData: () => { location.hash = navigation.returnRoute; }});
  exploration = window.GraphMineExploration({state, api, W, node, scope: viewScope, database: () => databaseWorkspace, applySelection, filterRows, reload: async () => { const id = state.session?.id, page = state.view; if (id) { await openSession(id); showPage(page); } }});
  for (const [value, caption] of [["force", "Force"], ["hierarchical", "Hierarchical"], ["concentric", "Concentric"], ["clustered", "Clustered"], ["bipartite", "Bipartite"], ["radial", "Radial"]]) $("graph-layout").append(node("option", {value}, caption));
  visualization = window.GraphMineVisualization({state, api, W, node, notice, renderGraph, renderTable, applySelection, selectRow, getExploration: () => exploration, getResultViews: () => resultViews, enumerateResult: async () => {
    const response = await visualization.action("enumeration-input");
    state.files.push(response.file); state.kinds[response.file.id] = "graph"; state.active = response.file.id; renderFiles();
    const plan = {version: 1, device: $("device").value, steps: [{id: "enumerate", problem: response.problem, input: {input: "main"}, parameters: response.parameters}]};
    go("chat"); await submitPlan(plan, false, null, {main: {file_id: response.file.id, kind: "graph"}});
  }, askSelection: async (ids, kind) => {
    if (!ids.length) throw new Error("Select entities first.");
    const response = await visualization.action("selection", {vertices: ids});
    state.files.push(response.file); state.kinds[response.file.id] = "graph"; state.active = response.file.id; state.pendingSelectionInput = response.file.id;
    state.pendingSelectionNames = ids.map(id => visualization.label(id));
    state.selectionProblemIds = new Set(response.compatible_problems || []);
    resultViews.clearSelection(); renderFiles(); notice(response.note);
    go("chat"); $("question").value = kind === "run" ? "Run a calculation on this selected subgraph: " : "Tell me about this selected subgraph: "; renderSelectionChip(); $("question").focus();
    if (kind === "run") { renderProblems(); renderParameters(); $("problem-dialog").showModal(); }
  }});
  window.GraphMineWorkspace.visualization = visualization;
  window.GraphMineWorkspace.exploration = exploration;
  $("result-actions-panel").open = true;
  window.GraphMineOutputs.install({state, api, W, node, runAction});
  window.GraphMineExplorer.install({state, W, node, selectRow});
  window.GraphMineEditor({state, W, node, card, refs, runAction, notice, parameterControl, parametersFrom, loadEditor, submitPlan});
  window.GraphMineLibrary({state, api, W, node, notice, runAction, ensureSession, renderFiles, previewActive, questionSelection: currentSelection});
  window.GraphMineProjects({state, api, W, node, runAction, notice, renderFiles, previewActive});
  templates = window.GraphMineTemplates({state, api, W, node, runAction, notice, card, parameterControl, parametersFrom, onCreated: async record => { state.record = record; loadEditor(); setMode("expert"); clearResults(); renderWorkflow(); await loadSaved(); go("chat"); }});
  setMode("normal"); renderOutput();
  const studioDownload = node("button", {id: "legacy-studio-export", type: "button", class: "quiet", hidden: true}, "Download for Dataset Studio");
  $("conversation-export").after(studioDownload);
  const showStudioDownload = enabled => {
    studioDownload.hidden = window.GraphMineAccount?.user?.role !== "admin" || !enabled;
  };
  window.addEventListener("graphmine:studio-export-setting", event => showStudioDownload(event.detail));
  studioDownload.addEventListener("click", () => runAction(async () => {
    if (window.GraphMineAccount?.user?.role !== "admin") return;
    const record = state.record;
    if (!record) throw new Error("Open a previously reviewed workflow to download its legacy exchange.");
    const examples = await api(`/api/sessions/${record.session_id}/analytics/examples`);
    const review = examples.find(row => row.status === "approved" && row.provenance.workflow_id === record.id && row.provenance.expected_revision === record.revision);
    if (!review) throw new Error("This workflow has no approved legacy review. Its conversation syncs to Studio automatically.");
    const bundle = await api(`/api/workflows/${record.id}/studio-export?example_id=${encodeURIComponent(review.id)}&expected_revision=${record.revision}`);
    const url = URL.createObjectURL(new Blob([W.stringify(bundle)], {type: "application/json"}));
    const link = node("a", {href: url, download: `graphmine-${record.id}-studio.json`});
    document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }));
  window.addEventListener("storage", event => {
    if (event.key === "graphmine-backend-changed") runAction(async () => {
      databaseWorkspace?.close();
      await openSession(state.session?.id || null);
      notice("The database backend changed. Your saved work remains available when its backend is selected.");
    });
  });
  (window.GraphMineAccount?.ready || Promise.resolve(false)).then(enabled => {
    showStudioDownload(read("graphmine.legacyStudioExport") === "true");
    // Signed-in accounts use this server; there is no connection to configure.
    if (enabled) { state.base = ""; state.token = ""; $("connection-button").hidden = true; }
    runAction(connect);
  }).catch(error => notice(error.message, true));
})();
