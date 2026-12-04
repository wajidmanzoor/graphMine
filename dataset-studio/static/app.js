"use strict";
/* Dataset Studio front end — vanilla JS, no build step. */
const J = window.AnalyticsWire ? {
  parse: window.AnalyticsWire.parse,
  stringify: (value, replacer, space) => value === undefined ? undefined : window.AnalyticsWire.stringify(value, Boolean(space)),
} : JSON;
const revisions = (ids) => Object.fromEntries(ids.map(id => [id, S.byId.get(id)?.revision]));
let exportRevisions = {};

// ------------------------------------------------------------------ utilities
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const norm = (s) => String(s || "").trim().toLowerCase().replace(/\s+/g, " ");
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const plural = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? "" : "s"}`;
const store = {
  get(k, d) { try { const v = localStorage.getItem("dataset-studio:" + k); return v === null ? d : J.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("dataset-studio:" + k, J.stringify(v)); } catch { /* storage unavailable */ } },
};

async function api(path, body) {
  if (body && path === "/api/update") body = {expected_revision: S.byId.get(body.id)?.revision, ...body};
  if (body && ["/api/bulk", "/api/revert"].includes(path)) body = {...body, expected_revisions: revisions(body.ids)};
  if (body && path === "/api/update-many") body = {...body, patches: body.patches.map(p => ({expected_revision: S.byId.get(p.id)?.revision, ...p}))};
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: J.stringify(body) };
  const res = await fetch(path, opt);
  // The session ended (signed out elsewhere, expired, or the account changed).
  if (res.status === 401) { location.replace("/login.html"); throw new Error("Signed out"); }
  const data = await res.text().then(J.parse).catch(() => ({ error: res.statusText }));
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), {status: res.status});
  return data;
}

let toastTimer;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), isError ? 6000 : 2600);
}
const fail = (e) => toast(e.message || String(e), true);

const tip = $("#tooltip");
function showTip(ev, html) {
  tip.innerHTML = html;
  tip.hidden = false;
  const pad = 14, r = tip.getBoundingClientRect();
  let x = ev.clientX + pad, y = ev.clientY + pad;
  if (x + r.width > innerWidth - 8) x = ev.clientX - r.width - pad;
  if (y + r.height > innerHeight - 8) y = ev.clientY - r.height - pad;
  tip.style.left = x + "px";
  tip.style.top = y + "px";
}
const hideTip = () => (tip.hidden = true);

// ------------------------------------------------------------------ constants
// In the order GraphMine runs them in a chat; labels follow the agent's own progress messages.
const STAGES = ["AnalyticsRoute", "AnalyticsPlan", "AnalyticsPlanNormalized", "AnalyticsAnswer", "RouteDecision", "PlanDraft", "GroundedNarrative", "TurnDecision"];
const STAGE_LABEL = { AnalyticsRoute: "Route", AnalyticsPlan: "Plan", AnalyticsPlanNormalized: "Plan", AnalyticsAnswer: "Answer", RouteDecision: "Understanding", PlanDraft: "Planning", GroundedNarrative: "Analyst answer", TurnDecision: "Follow-up check" };
const STAGE_HELP = {
  RouteDecision: "RouteDecision (planner): which problem/problem answers the question, or what to ask the user",
  PlanDraft: "PlanDraft (planner): concrete plan with parameters, outputs and backend",
  GroundedNarrative: "GroundedNarrative (analyst): answer grounded in the computed facts",
  TurnDecision: "TurnDecision (planner): what a follow-up message needs: explain, analyze again or clarify",
};
const REVIEW = {
  unreviewed: { icon: "", cls: "muted", label: "Unreviewed" },
  approved: { icon: "✓", cls: "good", label: "Approved" },
  needs_fix: { icon: "!", cls: "serious", label: "Needs fix" },
  corrected: {icon: "✓", cls: "good", label: "Corrected"},
  ready: {icon: "✓", cls: "good", label: "Ready"},
  rejected: { icon: "✕", cls: "critical", label: "Rejected" },
};
const REVIEW_ORDER = ["unreviewed", "approved", "needs_fix", "rejected"];
const ROW_REVIEW_ORDER = ["unreviewed", "approved", "corrected", "needs_fix", "rejected"];
const CATEGORY_LABEL = {
  dense_structure_mining: "Dense structure",
  pattern_and_motif_mining: "Patterns & motifs",
  community_and_structural_analysis: "Community & structure",
  predictive_and_unusual_structure_mining: "Predictive & unusual",
};
const NONE = "__none__";
// Steps copied by Duplicate are clones of their source row; "new" ones were written here.
const KIND_LABEL = { clone: "duplicated", new: "written here" };
const kindChipHtml = (e) => (e.deleted ? '<span class="chip kind-deleted">deleted</span>'
  : e.kind !== "original" ? `<span class="chip kind-${e.kind}">${esc(e.kind === "clone" ? "duplicated" : e.kind)}</span>` : "");
// Variants that say nothing the thread does not already show.
const HIDDEN_VARIANTS = ["initial", "plan_first", "manual", "conversation", "recovery"];
const PAGE = 150;

// ------------------------------------------------------------------ state
const S = {
  meta: null, datasets: [], dataset: null,
  examples: [], byId: new Map(),
  facetSel: {}, facetShowAll: {}, facetFilter: {},
  query: "", parsed: { terms: [], filters: [] },
  sort: store.get("sort", "feedback"), showLegacy: false, showDeleted: store.get("showDeleted", false),
  // "conv": one list entry per conversation (all stages of one case); "rows": one entry per training row
  mode: store.get("mode", "conv") === "rows" ? "rows" : "conv",
  selected: new Set(), currentId: null,
  convs: new Map(), convOrder: [], convKey: null, rowView: false,
  view: "browse", tab: "conversation", outputMode: "chat",
  editing: null,
  visible: [], flatOrder: [], rendered: 0,
  families: new Map(), topics: new Map(), problems: new Map(),
  contextCache: new Map(),
  coverageFiltered: false,
  // Server summaries per conversation: graph and domain, last build, freshness, next steps.
  conversations: {},
  convContext: new Map(),
  stagesPresent: new Set(),
};

// ------------------------------------------------------------------ catalog helpers
const topicName = (id) => (id && S.topics.get(id)?.name) || id || "(untagged)";
const categoryLabel = (c) => CATEGORY_LABEL[c] || String(c || "other").replace(/_/g, " ");
const problemsOfTopic = (pid) => S.topics.get(pid)?.problem_ids || [];
const backendsOf = (op) => S.problems.get(op)?.backends || [];
function outcome(e) {
  const o = e.output || {};
  if (e.schema === "AnalyticsRoute") return o.intent || "unknown";
  if (e.schema === "AnalyticsAnswer") return "answer from saved facts";
  if (["AnalyticsPlan", "AnalyticsPlanNormalized"].includes(e.schema)) return o.status || "unknown";
  if (e.schema === "PlanDraft") return o.status || "unknown";
  if (e.schema === "TurnDecision") return o.action || "unknown";
  if (e.schema === "RouteDecision") {
    if (o.supported) return "supported";
    if ((o.ambiguity || []).length || (o.missing_information || []).length) return "needs_information";
    return "unsupported";
  }
  if (e.schema === "GroundedNarrative") return (o.charts || []).length ? "narrative + chart" : "narrative";
  return "unknown";
}
function isClarify(e) {
  const o = e.output || {};
  return (e.schema === "PlanDraft" && o.status === "needs_information")
    || (e.schema === "TurnDecision" && o.action === "clarify")
    || (e.schema === "RouteDecision" && ((o.ambiguity || []).length > 0 || (o.missing_information || []).length > 0));
}
const issueLevel = (e) => (e.issues.some((i) => i.level === "error") ? "error" : e.issues.some((i) => i.level === "warning") ? "warning" : "");
const primaryQ = (e) => e.prompts?.[0]?.value || "";

function prepare(e) {
  e._q = primaryQ(e);
  e._clarify = isClarify(e);
  e._outcome = outcome(e);
  e._issue = issueLevel(e);
  e._outLen = J.stringify(e.output ?? "").length;
  e._blob = [
    e.id, ...e.prompts.map((p) => p.value), ...e.turns.map((t) => t.text), J.stringify(e.output ?? ""),
    e.notes, ...e.labels, e.tags.topic_id, topicName(e.tags.topic_id), e.tags.problem_id, e.tags.backend, e.lineage,
  ].join("\n").toLowerCase();
  return e;
}

// ------------------------------------------------------------------ conversations
// A conversation is every training row generated for one question on one graph
// (rows sharing `group`, the source case; the server also joins a reply to a
// clarification question onto the case that asked it). Steps are shown in the
// order GraphMine produces them in a live chat:
//   0 question → understanding → planning
//   1 Qwen's clarification question → the user's reply → understanding → planning
//   2 (branch) retry after a failed attempt
//   3 GraphMine runs the plan → analyst answer
//   4 (branches) other first requests to the analyst
//   5 (branches) follow-up messages: follow-up check → understanding → planning → answer
// Rows remain separate training examples; this is a view.
const STEP_STAGE = { TurnDecision: 0, RouteDecision: 1, PlanDraft: 2, GroundedNarrative: 3,
  AnalyticsRoute: 1, AnalyticsPlan: 2, AnalyticsAnswer: 3 };
const PHASE_SECTION = ["main", "main", "recovery", "main", "analyst", "followup", "other"];
const isRecovery = (e) => e.variant === "recovery" || /-recovery-/.test(e.id);
const isCustomChart = (e) => e.variant === "custom_chart" || /-custom-chart\b/.test(e.id);
// A follow-up comes after a finished answer. Earlier turns alone do not say so:
// production also sends the planner's messages as history to the main answer.
function isAfterAnswer(e) {
  return e.schema === "TurnDecision" || e.turns.some((t) => t.role === "assistant"
    && (t.status === "answered" || t.payload?.result_id || t.payload?.interpretation));
}
// The row's earlier turns end with the agent asking for information: the user is replying to it.
function isClarifyReply(e) {
  const last = e.turns[e.turns.length - 1];
  return last?.role === "assistant" && last.status === "needs_information" && !isAfterAnswer(e)
    && (e.schema === "RouteDecision" || e.schema === "PlanDraft");
}
function stepPhase(e) {
  if (isRecovery(e)) return 2;
  if (isAfterAnswer(e)) return 5;
  if (isClarifyReply(e)) return 1;
  if (e.schema === "RouteDecision" || e.schema === "PlanDraft") return 0;
  if (e.schema === "GroundedNarrative") return isCustomChart(e) ? 4 : 3;
  // A question captured in GraphMine: routing → planning → GraphMine runs → answer.
  if (e.capture) return e.schema === "AnalyticsAnswer" ? 3 : 0;
  return 6;
}

// How far a conversation got, in the order steps are written. A stage only counts
// when the dataset has that kind of step (a routing-only dataset is complete after
// Understanding); a dataset made in the studio expects every stage.
const PROGRESS = {
  needs_understanding: "Needs understanding", needs_planning: "Needs planning", ready_to_run: "Ready to run",
  needs_answer: "Needs analyst answer", waiting_reply: "Waiting for the user's reply", refused: "Refused",
  recorded: "Execution recorded", needs_execution: "Needs fresh execution", complete: "Complete",
};
const PROGRESS_ORDER = Object.keys(PROGRESS);
const asksForInfo = (o) => (o?.ambiguity || []).length > 0 || (o?.missing_information || []).length > 0;
// Where a captured question ended in GraphMine; nothing more can be added to it here.
function captureProgress(c) {
  if (c.live.some((e) => e.schema === "AnalyticsAnswer")) return "complete";
  const route = c.live.find((e) => e.schema === "AnalyticsRoute")?.output || {};
  const plan = c.live.find((e) => e.schema === "AnalyticsPlan")?.output || {};
  if (route.intent === "needs_information" || plan.status === "needs_information") return "waiting_reply";
  if (route.intent === "unsupported" || plan.status === "unsupported") return "refused";
  return "recorded";
}
function progressOf(c) {
  if (c.live.some((e) => e.capture)) return captureProgress(c);
  if (c.live.some(e => e.analytics)) return c.live.some(e => e.issues.some(i => i.field === "evidence")) ? "needs_execution" : "recorded";
  const has = (schema) => S.dataset?.layout === "studio" || S.stagesPresent.has(schema);
  const live = c.live.filter((e) => e._section === "main" || e._section === "analyst");
  if (live.some((e) => e.schema === "GroundedNarrative")) return "complete";
  const opening = live.filter((e) => e._phase === 0), replies = live.filter((e) => e._phase === 1);
  const path = replies.length ? replies : opening;
  const route = path.find((e) => e.schema === "RouteDecision"), plan = path.find((e) => e.schema === "PlanDraft");
  if (has("RouteDecision")) {
    if (!route) return "needs_understanding";
    if (asksForInfo(route.output)) return "waiting_reply";
    if (route.output?.supported === false) return "refused";
  }
  if (has("PlanDraft")) {
    if (!plan) return "needs_planning";
    const status = plan.output?.status;
    if (status === "needs_information") return "waiting_reply";
    if (status === "unsupported") return "refused";
    if (status !== "ready") return "needs_planning";
  }
  if (!has("GroundedNarrative")) return "complete";
  const sum = S.conversations[c.key];
  if (sum?.replayable && !(sum.built && sum.fresh && sum.ran && !sum.needs_run)) return "ready_to_run";
  return "needs_answer";
}
// Steps answering the same alternative message share one branch.
const stepBranch = (e, phase) => (phase === 4 || phase === 5 ? `${phase}:${norm(userMessage(e))}` : String(phase));
const SECTION_INFO = {
  recovery: ["Retry after a failed attempt", "An alternative path: the first understanding or plan failed a check, so Qwen redoes it before GraphMine runs anything. The failure details are in each step's model context."],
  analyst: ["Other requests to the analyst", "Same computed result, a different first request to the analyst. Each one is a separate training row."],
  followup: ["Follow-up messages", "Each box is an alternative next message after the first answer: Qwen checks the follow-up first, then answers or plans again. Each step is a separate training row."],
  other: ["Other rows", "Rows from this case that do not fit the steps above."],
};

function userMessage(e) {
  const p = e.prompts || [];
  const pick = e.adapter === "analyst" ? (p.find((x) => x.path === "user_message") || p.find((x) => x.path === "answer.question"))
    : p.find((x) => x.path === "message");
  return (pick || p[0] || {}).value || "";
}
function openingQuestion(e) {
  if (!e) return "";
  // A follow-up or a clarification reply: the conversation began with the first earlier user turn.
  if (e.turns[0]?.role === "user") return e.turns[0].text;
  const p = e.prompts || [];
  return (p.find((x) => x.path === "message") || p.find((x) => x.path === "answer.question") || p[0] || {}).value || "";
}

function buildConvs() {
  const idx = new Map(S.examples.map((e, i) => [e.id, i]));
  const map = new Map();
  for (const e of S.examples) {
    if (!map.has(convKeyOf(e))) map.set(convKeyOf(e), { key: convKeyOf(e), steps: [] });
    map.get(convKeyOf(e)).steps.push(e);
  }
  for (const c of map.values()) {
    const branchStart = new Map();
    for (const e of c.steps) {
      // Clones sit right after the row they were cloned from.
      const src = e.kind === "clone" && S.byId.get(e.clone_of)?.group === c.key ? S.byId.get(e.clone_of) : e;
      e._phase = stepPhase(src);
      e._section = PHASE_SECTION[e._phase];
      e._branch = stepBranch(src, e._phase);
      e._stage = STEP_STAGE[src.schema] ?? 9;
      e._order = idx.get(src.id) + (src === e ? 0 : 0.5 + idx.get(e.id) / 1e7);
      branchStart.set(e._branch, Math.min(branchStart.get(e._branch) ?? Infinity, e._order));
    }
    c.steps.sort((a, b) => a._phase - b._phase || branchStart.get(a._branch) - branchStart.get(b._branch)
      || a._stage - b._stage || a._order - b._order);
    c.live = c.steps.filter((e) => !e.deleted);
    const pool = c.live.length ? c.live : c.steps;
    c.opener = pool.find((e) => e._section === "main") || pool[0];
    // The opening route of a clarification asks a question and has no problem to show.
    c.tagged = pool.find((e) => e._section === "main" && e.tags.topic_id) || c.opener;
    c.question = openingQuestion(c.opener);
    c.split = c.opener.split;
    c.lineage = c.opener.lineage;
    // A conversation-level fact on every step, so it filters like any row facet.
    c.progress = progressOf(c);
    c.turnCount = c.steps.some(e => e.capture) ? new Set(c.steps.map(e => e.capture?.turn_id || e.group)).size : 1 + Math.max(0, ...c.steps.map(e => e.turns.length));
    for (const e of c.steps) { e._progress = c.progress; e._turnCount = c.turnCount; e._conversationReview = turnReview(c.live); }
  }
  S.convs = map;
}
const convSteps = (c) => (S.showDeleted || !c.live.length ? c.steps : c.live);
const currentConv = () => S.convs.get(S.convKey);
const filtersActive = () => !!S.query.trim() || Object.values(S.facetSel).some((s) => s?.size);

// ------------------------------------------------------------------ facets & search
const FEEDBACK_ORDER = ["correction", "wrong analysis", "low quality", "failure tag", "feedback", "note", "no feedback"];
const FEEDBACK_LABEL = { correction: "Correction", rating: "Answer quality", feedback: "Feedback", note: "Note" };
const FAILURE_TAGS = ["misunderstood_question", "wrong_problem", "wrong_parameters", "bad_explanation", "query_or_graph_wrong", "too_slow", "other"];
const failureTags = e => [...new Set((e.capture?.feedback || []).flatMap(f => f.failure_tags || []))];
const skippedTop = e => e.capture?.chose_non_top ?? (e.capture?.calculation_choices || []).some(c => c.chosen && c.chose_top_ranked === false);
const feedbackPriority = e => Math.min(...feedbackValues(e.capture?.feedback).map(v => FEEDBACK_ORDER.indexOf(v)));
const FACETS = [
  { key: "adapter", label: "Model", get: (e) => [e.adapter], fmt: (v) => (v === "planner" ? "Planner" : v === "analyst" ? "Analyst" : v) },
  { key: "split", label: "Split", get: (e) => [e.split] },
  { key: "schema", label: "Stage", get: (e) => [e.schema || NONE], fmt: (v) => (v === NONE ? "(unknown)" : `${STAGE_LABEL[v] || v}`), dot: true },
  { key: "outcome", label: "Expected outcome", get: (e) => [e._outcome], fmt: outcomeLabel },
  { key: "conv", label: "Conversation", get: (e) => [(e.capture ? e._turnCount > 1 : e.turns.length) ? "multi-turn" : "single turn", ...(e._clarify ? ["asks for more info"] : [])] },
  { key: "progress", label: "Progress", get: (e) => [e._progress], fmt: (v) => PROGRESS[v] || v, order: PROGRESS_ORDER },
  { key: "family", label: "Family", get: (e) => [S.problems.get(e.tags.problem_id)?.family || NONE], fmt: (v) => S.families.get(v)?.title || (v === NONE ? "(untagged)" : v), search: true },
  { key: "topic", label: "Topic", get: (e) => [e.tags.topic_id || NONE], fmt: (v) => (v === NONE ? "(untagged)" : topicName(v)), search: true, grouped: true },
  { key: "problem", label: "Problem", get: (e) => [e.tags.problem_id || NONE], fmt: (v) => (v === NONE ? "(untagged)" : v), search: true },
  { key: "backend", label: "Implementation", get: (e) => [e.tags.backend || NONE], fmt: (v) => (v === NONE ? "(auto / unknown)" : v), search: true },
  { key: "review", label: "Review", get: e => [S.mode === "conv" && e.capture ? e._conversationReview : rowReview(e)], fmt: v => REVIEW[v]?.label || v, order: ["unreviewed", "needs_fix", "corrected", "approved", "ready", "rejected"] },
  { key: "labels", label: "Labels", get: (e) => (e.labels.length ? e.labels : [NONE]), fmt: (v) => (v === NONE ? "(no label)" : v), search: true },
  { key: "issues", label: "Validation", get: e => [...(e.issues.some(i => i.level === "error") ? ["has errors"] : []), ...(e.issues.some(i => i.level === "warning" && i.field !== "stale") ? ["has warnings"] : []), ...(e.stale ? ["stale"] : []), ...(!e.issues.length ? ["clean"] : [])] },
  { key: "kind", label: "Changes", get: (e) => [e.deleted ? "deleted" : e.kind], fmt: (v) => KIND_LABEL[v] || v, order: ["original", "annotated", "edited", "clone", "new", "deleted"] },
  { key: "tagsrc", label: "Tag source", get: (e) => [Object.keys(e.manual_tags || {}).length ? "manual tags" : "auto tags"] },
  { key: "variant", label: "Variant", get: (e) => [e.variant || NONE], fmt: (v) => (v === NONE ? "—" : v.replace(/_/g, " ")) },
  { key: "lineage", label: "Graph source", get: (e) => [e.lineage || NONE], fmt: (v) => (v === NONE ? "—" : v), search: true },
  // Only rows captured in GraphMine have one, so other datasets hide this facet.
  { key: "feedback", label: "User feedback", get: (e) => (e.capture ? feedbackValues(e.capture.feedback) : []), order: FEEDBACK_ORDER },
];
// Separate facets keep diagnostic tags and calculation choices easy to combine.
FACETS.push(
  {key: "expert_revision", label: "Has expert revision", get: e => e.capture?.has_expert_revision ? ["yes"] : []},
  {key: "failure_tag", label: "Failure tag", get: failureTags, order: FAILURE_TAGS, fmt: v => v.replace(/_/g, " ")},
  {key: "right_analysis", label: "Right analysis?", get: e => (e.capture?.feedback || []).some(f => f.right_analysis === false) ? ["no"] : [], fmt: () => "No"},
  {key: "calculation_choice", label: "Calculation choice", get: e => [...(skippedTop(e) ? ["Chose non-top option"] : []), ...(e.capture?.options_shown?.includes(1) ? ["Only one option shown"] : [])]},
  {key: "options_shown", label: "Options shown", get: e => (e.capture?.options_shown || []).map(String), order: ["1", "2", "3"]},
  {key: "correction", label: "Correction", get: e => rowReview(e) === "corrected" ? ["Corrected"] : rowReview(e) === "needs_fix" ? [e.corrected ? "Needs fix after correction" : "Needs fix without correction"] : rowReview(e) === "approved" ? ["Approved"] : [], order: ["Corrected", "Needs fix without correction", "Needs fix after correction", "Approved"]},
  {key: "capture_quality", label: "Capture", get: e => [...(e.capture?.legacy_capture ? ["Legacy capture"] : []), ...(e.capture?.answered_from_old_result ? ["Answered from old result"] : [])]},
);
const FACET_BY_KEY = Object.fromEntries(FACETS.map((f) => [f.key, f]));
const FIELD_ALIASES = {
  op: "problem", problem: "problem", topic: "topic", family: "family", impl: "backend", backend: "backend", implementation: "backend",
  stage: "schema", schema: "schema", split: "split", model: "adapter", adapter: "adapter", review: "review",
  label: "labels", labels: "labels", status: "outcome", outcome: "outcome", lineage: "lineage", source: "lineage",
  expert_revision: "expert_revision", feedback: "feedback", failure_tag: "failure_tag", right_analysis: "right_analysis", calculation_choice: "calculation_choice", options_shown: "options_shown", correction: "correction", capture_quality: "capture_quality", kind: "kind", variant: "variant", has: "has", id: "id", progress: "progress",
};

function parseQuery(q) {
  const tokens = q.match(/-?[\w]+:"[^"]*"|-?[\w]+:\S+|"[^"]*"|\S+/g) || [];
  const terms = [], filters = [];
  const unq = (s) => s.replace(/^"|"$/g, "");
  for (let t of tokens) {
    let neg = false;
    if (t.startsWith("-") && /^-\w+:/.test(t)) { neg = true; t = t.slice(1); }
    const m = t.match(/^(\w+):(.*)$/);
    if (m && FIELD_ALIASES[m[1].toLowerCase()] && m[2]) {
      filters.push({ key: FIELD_ALIASES[m[1].toLowerCase()], value: norm(unq(m[2])), neg });
    } else {
      const v = norm(unq(t));
      if (v) terms.push(v);
    }
  }
  return { terms, filters };
}

function hasFlag(e, flag) {
  switch (flag) {
    case "clarify": case "clarification": return e._clarify;
    case "turns": case "multiturn": return e.turns.length > 0;
    case "errors": case "error": return e._issue === "error";
    case "warnings": case "warning": return e._issue === "warning";
    case "issues": return !!e._issue;
    case "notes": return !!e.notes;
    case "labels": return e.labels.length > 0;
    case "manual": return Object.keys(e.manual_tags || {}).length > 0;
    case "edits": case "changes": return e.kind !== "original" || e.deleted;
    default: return false;
  }
}

function matchesQuery(e, parsed) {
  for (const t of parsed.terms) if (!e._blob.includes(t)) return false;
  for (const f of parsed.filters) {
    let ok;
    if (f.key === "has") ok = hasFlag(e, f.value);
    else if (f.key === "id") ok = e.id.toLowerCase().includes(f.value);
    else {
      const facet = FACET_BY_KEY[f.key];
      const vals = facet.get(e);
      ok = vals.some((v) => {
        const raw = String(v).toLowerCase();
        const shown = facet.fmt ? String(facet.fmt(v)).toLowerCase() : raw;
        return raw.includes(f.value) || shown.includes(f.value);
      });
    }
    if (ok === f.neg) return false;
  }
  return true;
}

function facetFails(e) {
  const fails = [];
  for (const f of FACETS) {
    const sel = S.facetSel[f.key];
    if (!sel || !sel.size) continue;
    if (!f.get(e).some((v) => sel.has(v))) fails.push(f.key);
  }
  return fails;
}

function computeVisible() {
  S.parsed = parseQuery(S.query);
  const counts = Object.fromEntries(FACETS.map((f) => [f.key, new Map()]));
  const visible = [];
  const wantsDeleted = S.showDeleted || S.facetSel.kind?.has("deleted") || S.parsed.filters.some((f) => f.key === "kind" && f.value.includes("delet"));
  // In conversation mode a facet value counts the conversations that contain a matching row.
  const byConv = S.mode === "conv";
  for (const e of S.examples) {
    if (e.deleted && !wantsDeleted) continue;
    if (!matchesQuery(e, S.parsed)) continue;
    const fails = facetFails(e);
    if (fails.length === 0) visible.push(e);
    for (const f of FACETS) {
      if (fails.length === 0 || (fails.length === 1 && fails[0] === f.key)) {
        const m = counts[f.key];
        for (const v of new Set(f.get(e))) {
          if (!byConv) { m.set(v, (m.get(v) || 0) + 1); continue; }
          if (!m.has(v)) m.set(v, new Set());
          m.get(v).add(convKeyOf(e));
        }
      }
    }
  }
  if (byConv) for (const m of Object.values(counts)) for (const [v, groups] of m) m.set(v, groups.size);
  sortExamples(visible);
  S.visible = visible;
  S.visibleSet = new Set(visible.map((e) => e.id));
  S.facetCounts = counts;
  S.flatOrder = visible;
  // Conversations keep the position of their first matching row.
  const seen = new Set();
  S.convOrder = [];
  if (byConv) for (const e of visible) if (!seen.has(convKeyOf(e))) { seen.add(convKeyOf(e)); S.convOrder.push(convKeyOf(e)); }
}

function sortExamples(list) {
  const idx = new Map(S.examples.map((e, i) => [e.id, i]));
  const sev = { error: 2, warning: 1, "": 0 };
  const cmp = {
    feedback: (a, b) => feedbackPriority(a) - feedbackPriority(b) || idx.get(a.id) - idx.get(b.id),
    file: (a, b) => idx.get(a.id) - idx.get(b.id),
    question: (a, b) => a._q.localeCompare(b._q) || STAGES.indexOf(a.schema) - STAGES.indexOf(b.schema),
    problem: (a, b) => (a.tags.problem_id || "").localeCompare(b.tags.problem_id || ""),
    topic: (a, b) => topicName(a.tags.topic_id).localeCompare(topicName(b.tags.topic_id)) || STAGES.indexOf(a.schema) - STAGES.indexOf(b.schema),
    issues: (a, b) => sev[b._issue] - sev[a._issue] || idx.get(a.id) - idx.get(b.id),
    updated: (a, b) => (b.updated_at || "").localeCompare(a.updated_at || "") || idx.get(a.id) - idx.get(b.id),
    output: (a, b) => b._outLen - a._outLen,
  }[S.sort] || ((a, b) => idx.get(a.id) - idx.get(b.id));
  list.sort(cmp);
}

// ------------------------------------------------------------------ rendering: facets
function renderFacets() {
  const host = $("#facet-groups");
  const focusKey = document.activeElement?.dataset?.ffilter;
  const openState = {};
  $$(".facet", host).forEach((d) => (openState[d.dataset.key] = d.open));
  const defaults = new Set(["adapter", "split", "schema", "outcome", "conv", "progress", "topic", "review", "issues", "kind"]);
  host.innerHTML = FACETS.map((f) => {
    const counts = S.facetCounts[f.key];
    const sel = S.facetSel[f.key] || new Set();
    let values = [...new Set([...counts.keys(), ...sel])];
    if (f.order) values.sort((a, b) => (f.order.indexOf(a) + 99 * (f.order.indexOf(a) < 0)) - (f.order.indexOf(b) + 99 * (f.order.indexOf(b) < 0)));
    else if (f.key === "schema") values.sort((a, b) => STAGES.indexOf(a) - STAGES.indexOf(b));
    else values.sort((a, b) => (counts.get(b) || 0) - (counts.get(a) || 0) || String(a).localeCompare(String(b)));
    if (!values.length) return "";
    const totalValues = values.length;
    const filterText = norm(S.facetFilter[f.key] || "");
    if (filterText) values = values.filter((v) => norm(f.fmt ? f.fmt(v) : v).includes(filterText) || sel.has(v));
    const limit = 8;
    const showAll = S.facetShowAll[f.key] || filterText;
    const shownValues = showAll ? values : values.slice(0, limit);
    const open = openState[f.key] ?? (defaults.has(f.key) || sel.size > 0);
    const valueHtml = (v) => {
      const c = counts.get(v) || 0;
      const label = f.fmt ? f.fmt(v) : v;
      const unsupported = f.key === "topic" && v !== NONE && S.topics.get(v) && S.topics.get(v).status !== "validated";
      const dot = f.dot && STAGES.includes(v) ? `<span class="chip stage-${v}" style="padding:0;border:0;background:none"><span class="dot"></span></span>` : "";
      const reviewIc = f.key === "review" ? reviewIcon(v) : "";
      return `<label class="fv${c ? "" : " zero"}${unsupported ? " unsupported" : ""}" title="${esc(label)}${unsupported ? " — no validated backend" : ""}">
        <input type="checkbox" data-facet="${f.key}" value="${esc(v)}"${sel.has(v) ? " checked" : ""}>
        ${dot}${reviewIc}<span class="fv-label">${esc(label)}</span><span class="fv-count">${c.toLocaleString()}</span></label>`;
    };
    let body;
    if (f.grouped && !filterText) {
      const byCat = new Map();
      for (const v of shownValues) {
        const cat = v === NONE ? "zz" : S.topics.get(v)?.category || "other";
        if (!byCat.has(cat)) byCat.set(cat, []);
        byCat.get(cat).push(v);
      }
      body = [...byCat.entries()].sort((a, b) => a[0].localeCompare(b[0]))
        .map(([cat, vs]) => `<div class="facet-sub">${cat === "zz" ? "Untagged" : esc(categoryLabel(cat))}</div>${vs.map(valueHtml).join("")}`).join("");
    } else body = shownValues.map(valueHtml).join("");
    const more = values.length > limit && !filterText
      ? `<button class="link-btn fv-more" data-more="${f.key}">${showAll ? "Show fewer" : `Show all ${values.length}`}</button>` : "";
    const search = f.search && (totalValues > limit || filterText) ? `<input class="facet-filter" data-ffilter="${f.key}" placeholder="Filter ${esc(f.label.toLowerCase())}…" value="${esc(S.facetFilter[f.key] || "")}">` : "";
    return `<details class="facet" data-key="${f.key}"${open ? " open" : ""}>
      <summary>${esc(f.label)}${sel.size ? '<span class="active-dot" title="Active filter"></span>' : ""}</summary>
      ${search}<div class="facet-values">${body}</div>${more}</details>`;
  }).join("");
  if (focusKey) {
    const el = host.querySelector(`[data-ffilter="${focusKey}"]`);
    if (el) { el.focus(); el.setSelectionRange(el.value.length, el.value.length); }
  }
}

function reviewIcon(state) {
  const r = REVIEW[state] || REVIEW.unreviewed;
  return `<span class="ic ${r.cls}" aria-hidden="true">${r.icon}</span>`;
}
function reviewBadge(state, withLabel = true) {
  const r = REVIEW[state] || REVIEW.unreviewed;
  return `<span class="status-badge" title="${r.label}">${reviewIcon(state)}${withLabel ? r.label : ""}</span>`;
}
function stageChip(schema, count = 1) {
  return `<span class="chip stage-${esc(schema)}" title="${esc(STAGE_HELP[schema] || "")}"><span class="dot"></span>${esc(STAGE_LABEL[schema] || schema || "?")}${count > 1 ? ` ×${count}` : ""}</span>`;
}
function issueBadge(e) {
  const errors = e.issues.filter(i => i.level === "error").length, warnings = e.issues.filter(i => i.level === "warning" && i.field !== "stale").length;
  return `${errors ? `<span class="status-badge" title="Validation errors">${errors} error${errors === 1 ? "" : "s"}</span>` : ""}${e.stale ? '<span class="status-badge stale-badge">1 stale</span>' : ""}${warnings ? `<span class="status-badge">${warnings} warning${warnings === 1 ? "" : "s"}</span>` : ""}`;
}

// ------------------------------------------------------------------ rendering: list
function rowHtml(e) {
  const cur = e.id === S.currentId;
  const kindChip = kindChipHtml(e);
  const pills = [];
  if (e.tags.topic_id) pills.push(`<span class="tag-pill${e.manual_tags.topic_id ? " manual" : ""}" title="Topic">${esc(topicName(e.tags.topic_id))}</span>`);
  if (e.tags.problem_id) pills.push(`<span class="tag-pill${e.manual_tags.problem_id ? " manual" : ""}" title="Problem">${esc(e.tags.problem_id)}</span>`);
  if (e.tags.backend) pills.push(`<span class="tag-pill${e.manual_tags.backend ? " manual" : ""}" title="Implementation">⚙ ${esc(e.tags.backend)}</span>`);
  for (const l of e.labels.slice(0, 3)) pills.push(`<span class="label-chip ro">${esc(l)}</span>`);
  return `<div class="row${cur ? " current" : ""}${e.deleted ? " deleted" : ""}" data-id="${esc(e.id)}" title="${esc(e.plan_summary || "")}">
    <input type="checkbox" data-sel="${esc(e.id)}"${S.selected.has(e.id) ? " checked" : ""} aria-label="Select">
    <div>
      <div class="row-top">${stageChip(e.schema)}<span class="chip split ${e.split}">${esc(e.split)}</span>${kindChip}
        ${e._clarify ? '<span class="chip" title="Expected output asks the user for more information">asks for info</span>' : ""}
        ${e.turns.length ? `<span class="chip" title="Earlier conversation turns">↩ ${e.turns.length} turns</span>` : ""}
        ${rowReview(e) !== "unreviewed" ? reviewBadge(rowReview(e)) : ""}${issueBadge(e)}</div>
      <div class="row-q">${esc(e._q) || '<span class="muted">(empty question)</span>'}</div>
      <div class="row-meta">${pills.join("")}${reviewBadges([e])}</div>
    </div></div>`;
}

function stageSummary(steps) {
  const counts = new Map();
  for (const e of steps) counts.set(e.schema, (counts.get(e.schema) || 0) + 1);
  return [...counts].map(([s, n]) => stageChip(s, n)).join("");
}
function reviewSummary(steps) {
  const n = steps.length;
  const cnt = Object.fromEntries(ROW_REVIEW_ORDER.map((r) => [r, steps.filter((e) => rowReview(e) === r).length]));
  if (!n || cnt.unreviewed === n) return "";
  for (const r of ROW_REVIEW_ORDER) if (cnt[r] === n) return reviewBadge(r);
  const worst = cnt.rejected ? "rejected" : cnt.needs_fix ? "needs_fix" : "approved";
  const detail = ROW_REVIEW_ORDER.filter((r) => cnt[r]).map((r) => `${cnt[r]} ${REVIEW[r].label.toLowerCase()}`).join(" · ");
  return `<span class="status-badge" title="${esc(detail)}">${reviewIcon(worst)}${n - cnt.unreviewed}/${n} reviewed</span>`;
}
function issueSummary(steps) {
  const err = steps.filter(e => e.issues.some(i => i.level === "error")).length;
  const warn = steps.filter(e => e.issues.some(i => i.level === "warning" && i.field !== "stale")).length;
  const stale = steps.filter(e => e.stale).length;
  return `${err ? `<span class="status-badge" title="Steps with validation errors"><span class="ic critical">✕</span>${plural(err, "step")} with errors</span>` : ""}${stale ? `<span class="status-badge stale-badge">${stale} stale</span>` : ""}${warn ? `<span class="status-badge" title="Steps with warnings">${plural(warn, "step")} with warnings</span>` : ""}`;
}
// Rows of the conversation that a checkbox or bulk action covers.
const convIds = (key) => convSteps(S.convs.get(key)).map((e) => e.id);

function convRowHtml(key) {
  const c = S.convs.get(key);
  const steps = convSteps(c);
  const ids = steps.map((e) => e.id);
  const nSel = ids.filter((id) => S.selected.has(id)).length;
  const t = c.tagged.tags;
  const m = c.tagged.manual_tags;
  const pills = [];
  if (steps.some(e => e.capture)) pills.push(`<span class="chip">${plural(c.turnCount, "turn")}</span>`);
  if (t.topic_id) pills.push(`<span class="tag-pill${m.topic_id ? " manual" : ""}" title="Topic">${esc(topicName(t.topic_id))}</span>`);
  if (t.problem_id) pills.push(`<span class="tag-pill${m.problem_id ? " manual" : ""}" title="Problem">${esc(t.problem_id)}</span>`);
  if (t.backend) pills.push(`<span class="tag-pill${m.backend ? " manual" : ""}" title="Implementation">⚙ ${esc(t.backend)}</span>`);
  if (c.lineage) pills.push(`<span class="tag-pill" title="Graph source">${esc(c.lineage)}</span>`);
  const matched = steps.filter((e) => S.visibleSet.has(e.id)).length;
  const changed = steps.filter((e) => e.kind !== "original" || e.deleted).length;
  return `<div class="row conv${key === S.convKey ? " current" : ""}${c.live.length ? "" : " deleted"}" data-conv="${esc(key)}" title="${esc(steps.map(e => e.plan_summary).filter(Boolean).join("; "))}">
    <input type="checkbox" data-csel="${esc(key)}"${nSel && nSel === ids.length ? " checked" : ""}${nSel && nSel < ids.length ? " data-partial" : ""} aria-label="Select conversation">
    <div>
      <div class="row-top"><span class="chip split ${c.split}">${esc(c.split)}</span>${stageSummary(steps)}
        ${filtersActive() && matched < steps.length ? `<span class="chip" title="Steps that match the current filters">${matched} of ${steps.length} match</span>` : ""}
        ${changed ? `<span class="chip kind-edited" title="Steps with pending changes">${changed} changed</span>` : ""}
        ${steps.some(e => e.capture) ? reviewBadge(turnReview(c.live)) : reviewSummary(c.live)}${issueSummary(c.live)}</div>
      <div class="row-q">${esc(c.question) || '<span class="muted">(empty question)</span>'}</div>
      <div class="row-meta">${pills.join("")}${reviewBadges(steps)}</div>
    </div></div>`;
}

// Row ids covered by "select all" in the current mode.
const selectableIds = () => (S.mode === "conv" ? S.convOrder.flatMap(convIds) : S.visible.map((e) => e.id));

let listObserver;
function renderList(keepScroll = true) {
  const list = $("#list");
  const top = list.scrollTop;
  const conv = S.mode === "conv";
  const items = conv ? S.convOrder : S.visible;
  const target = keepScroll ? Math.max(S.rendered, PAGE) : PAGE;
  S.rendered = Math.min(items.length, target);
  if (!S.examples.length) {
    list.innerHTML = `<div class="empty-list">This dataset has no visible conversations yet.${isAdmin() && S.showLegacy ? '<br><button class="btn primary small" data-empty-add>＋ Add conversation</button>' : '<p>Your GraphMine captures appear here automatically when available.</p>'}</div>`;
  } else if (!items.length) {
    list.innerHTML = `<div class="empty-list">No ${conv ? "conversations" : "examples"} match.<br><button class="link-btn" id="empty-clear">Clear filters and search</button></div>`;
  } else {
    const html = items.slice(0, S.rendered).map(conv ? convRowHtml : rowHtml).join("");
    list.innerHTML = html + (S.rendered < items.length ? `<div class="more-sentinel" id="more-sentinel">Showing ${S.rendered} of ${items.length}…</div>` : "");
    $$("input[data-partial]", list).forEach((cb) => (cb.indeterminate = true));
  }
  if (keepScroll) list.scrollTop = top;
  $("#result-count").textContent = conv
    ? `${plural(S.convOrder.length, "conversation")} · ${plural(S.visible.length, "row")}`
    : plural(S.visible.length, "example");
  syncSelectAll();
  listObserver?.disconnect();
  const sentinel = $("#more-sentinel");
  if (sentinel) {
    listObserver = new IntersectionObserver((ents) => {
      if (ents.some((x) => x.isIntersecting)) { S.rendered += PAGE; renderList(true); }
    }, { root: list, rootMargin: "300px" });
    listObserver.observe(sentinel);
  }
  renderBulkbar();
}

function syncSelectAll() {
  const sa = $("#select-all");
  const ids = selectableIds();
  const nSel = ids.filter((id) => S.selected.has(id)).length;
  sa.checked = nSel > 0 && nSel === ids.length;
  sa.indeterminate = nSel > 0 && nSel < ids.length;
}

function renderBulkbar() {
  const n = S.selected.size;
  $("#bulkbar").hidden = n === 0;
  if (S.mode === "conv") {
    const convs = new Set([...S.selected].map((id) => (S.byId.has(id) ? convKeyOf(S.byId.get(id)) : null)));
    $("#bulk-count").textContent = `${plural(convs.size, "conversation")} (${plural(n, "row")}) selected`;
  } else $("#bulk-count").textContent = `${n} selected`;
}

function renderStatus() {
  const ex = S.examples.filter((e) => !e.deleted);
  const train = ex.filter((e) => e.split === "train").length;
  const changes = S.examples.filter((e) => e.kind !== "original" || e.deleted).length;
  const d = S.dataset || {};
  $("#status-strip").innerHTML = [
    `<span title="${esc(d.description || "")}"><b>${esc(d.name || d.path || "")}</b> <span class="muted">${esc(d.path || "")} (${esc(d.layout || "")})</span></span>`,
    `<span>${new Set(ex.map((e) => convKeyOf(e))).size.toLocaleString()} conversations · ${ex.length.toLocaleString()} training rows (${train.toLocaleString()} train · ${(ex.length - train).toLocaleString()} validation)</span>`,
    `<span>${new Set(ex.map((e) => norm(e._q))).size.toLocaleString()} distinct questions</span>`,
    `<span title="${esc(S.meta.strict_schema_error || "")}">Schema check: <b>${S.meta.strict_schema ? "strict (agent schemas)" : "agent unavailable; training export blocked"}</b></span>`,
    `<span>${changes ? `<b>${changes}</b> pending change${changes > 1 ? "s" : ""} (saved; written on export)` : "No changes"}</span>`,
  ].join('<span class="sep">|</span>');
  if (!isAdmin()) {
    const groups = [...S.convs.values()].filter(c => c.live.length);
    const approved = groups.filter(c => turnReview(c.live) === "ready").length;
    const needsFix = groups.filter(c => turnReview(c.live) === "needs_fix").length;
    const toReview = groups.filter(c => turnReview(c.live) === "unreviewed").length;
    $("#status-strip").textContent = `${groups.length} conversations · ${toReview} to review · ${approved} ready · ${needsFix} needs fix`;
  }
  const turns = [...new Map(ex.filter(e => e.capture).map(e => [`${e.capture.session_id}:${e.capture.turn_id}`, e.capture])).values()];
  const counts = Object.fromEntries(FAILURE_TAGS.map(tag => [tag, turns.filter(cap => cap.feedback?.some(f => f.failure_tags?.includes(tag))).length]));
  const untagged = turns.filter(cap => cap.feedback?.length && !cap.feedback.some(f => f.failure_tags?.length)).length;
  if (turns.length) $("#status-strip").insertAdjacentHTML("beforeend", `<span class="failure-counts">Turns by failure tag: ${FAILURE_TAGS.map(tag => `${esc(tag)}: ${counts[tag]}`).join(" · ")} · ${untagged} with feedback but no tags (legacy or untagged)</span>`);
  if (turns.length) $("#status-strip").insertAdjacentHTML("beforeend", `<span class="capture-counts">${captureCountsHtml(ex)}</span>`);
  const pill = $("#changes-count");
  pill.hidden = !changes;
  pill.textContent = changes;
  // A dataset made in the studio is all journal rows: keep its picker count live.
  const opt = d.layout === "studio" && $(`#dataset-select option[value="${CSS.escape(d.key)}"]`);
  if (opt) opt.textContent = `${d.name || d.path} · ${plural(ex.length, "row")}`;
}

// ------------------------------------------------------------------ rendering: detail
function current() { return S.byId.get(S.currentId); }

function renderDetail() {
  closeProblemPicker(false);
  const host = $("#detail");
  const e = current();
  if (!e && !S.examples.length) {
    host.innerHTML = `<div class="empty-detail"><div class="empty-art" aria-hidden="true"></div>
      <p>No visible conversations.</p>${isAdmin() && S.showLegacy ? '<p><button class="btn primary" data-empty-add>＋ Add conversation</button></p>' : '<p>Your GraphMine captures appear here automatically when available.</p>'}</div>`;
    return;
  }
  if (!e) {
    host.innerHTML = `<div class="empty-detail"><div class="empty-art" aria-hidden="true"></div>
      <p>Select ${S.mode === "conv" ? "a conversation to see every step (understanding, planning, answers) in one thread" : "an example to see the conversation, expected output and tags"}.</p>
      <p class="muted">Use <kbd>j</kbd>/<kbd>k</kbd> to move, <kbd>e</kbd> to edit the output, <kbd>?</kbd> for all shortcuts.</p></div>`;
    return;
  }
  if (S.mode === "conv" && !S.rowView) { renderConvDetail(host); return; }
  const inConv = S.mode === "conv";
  const convList = inConv ? convSteps(currentConv()) : null;
  const pos = inConv ? convList.findIndex((x) => x.id === e.id) : S.flatOrder.findIndex((x) => x.id === e.id);
  const posText = inConv ? `step ${pos + 1} of ${convList.length}` : pos >= 0 ? `${pos + 1} / ${S.flatOrder.length}` : "hidden by filters";
  const tabs = [["conversation", "Conversation"], ["context", "Model context"]];
  if (e.kind === "edited" || e.kind === "clone") tabs.push(["diff", "Diff vs original"]);
  tabs.push(["history", "History"]);
  if (!tabs.some(([k]) => k === S.tab)) S.tab = "conversation";
  const kindChip = kindChipHtml(e);
  host.innerHTML = `
    <div class="detail-head">
      <div class="detail-title">
        ${inConv ? '<button class="btn small" data-act="to-conv" title="Back to the whole conversation (Esc)">← Conversation</button>'
          : '<button class="icon-btn only-mobile" data-act="back" aria-label="Back to list">←</button>'}
        ${e.capture ? `<span>Turn ${e.capture.turn_index || 1} · ${esc(STAGE_LABEL[e.schema])} row · ${esc(e.split)} split</span>` : `${stageChip(e.schema)}<span class="chip split ${e.split}">${esc(e.split)}</span><span class="chip">${e.adapter === "workflow" ? "Workflow" : e.adapter === "analyst" ? "Analyst" : "Planner"}</span>`}
        ${e.variant && !HIDDEN_VARIANTS.includes(e.variant) ? `<span class="chip" title="Variant">${esc(String(e.variant).replace(/_/g, " "))}</span>` : ""}${kindChip}
        <div class="detail-actions">
          <span class="muted" style="font-size:12px">${posText}</span>
          <button class="icon-btn" data-act="prev" title="${inConv ? "Previous step ([)" : "Previous (k)"}">↑</button>
          <button class="icon-btn" data-act="next" title="${inConv ? "Next step (])" : "Next (j)"}">↓</button>
          ${e.kind === "edited" || e.kind === "annotated" ? '<button class="btn small" data-act="revert" title="Undo all changes to this example">Revert</button>' : ""}
          ${e.kind === "new" || e.kind === "clone" ? '<button class="btn small danger-ghost" data-act="discard" title="Remove this added example permanently">Discard</button>' : ""}
          ${e.deleted ? '<button class="btn small" data-act="restore">Restore</button>' : '<button class="btn small danger-ghost" data-act="delete" title="Delete (Del)">Delete</button>'}
        </div>
      </div>
      <div class="detail-id"><span title="${esc(e.id)}">${esc(e.id)}</span><button class="link-btn" data-act="copy-id">copy</button>
        ${e.lineage ? `<span>· ${esc(e.lineage)}</span>` : ""}${e.teacher ? `<span>· teacher ${esc(e.teacher)}</span>` : ""}</div>
      <div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-tab="${k}" class="${S.tab === k ? "active" : ""}">${l}</button>`).join("")}</div>
    </div>
    <div class="detail-body" id="detail-body"></div>`;
  const body = $("#detail-body");
  if (S.tab === "conversation") body.innerHTML = conversationHtml(e);
  else if (S.tab === "context") loadContext(e, body);
  else if (S.tab === "diff") loadDiff(e, body);
  else if (S.tab === "history") loadHistory(e, body);
  if (S.editing?.kind === "output") initOutputEditor();
}

function issuesHtml(issues) {
  if (!issues?.length) return "";
  const lv = { error: ["critical", "✕", "Error"], warning: ["warning", "!", "Warning"], info: ["info", "i", "Note"] };
  return `<div class="issues">${issues.map((i) => {
    const [cls, ic, name] = lv[i.level] || lv.info;
    return `<div class="issue ${i.level === "info" ? "info" : ""}"><span class="ic ${cls}" aria-hidden="true">${ic}</span><div class="msg"><span class="lvl">${name}</span>${esc(i.message)}</div></div>`;
  }).join("")}</div>`;
}

function topicOptions(selected, auto) {
  const cats = new Map();
  for (const p of S.topics.values()) {
    if (!cats.has(p.category)) cats.set(p.category, []);
    cats.get(p.category).push(p);
  }
  let html = `<option value="">${auto ? `Auto: ${esc(topicName(auto))}` : "Auto: (none)"}</option>`;
  for (const [cat, ps] of [...cats.entries()].sort(([a], [b]) => a.localeCompare(b))) {
    html += `<optgroup label="${esc(categoryLabel(cat))}">` + ps.sort((a, b) => a.name.localeCompare(b.name)).map((p) =>
      `<option value="${esc(p.id)}"${p.id === selected ? " selected" : ""}>${esc(p.name)}</option>`).join("") + "</optgroup>";
  }
  if (selected && !S.topics.has(selected)) html += `<option value="${esc(selected)}" selected>${esc(selected)}</option>`;
  return html;
}
function problemOptions(selected, auto, problem) {
  const mine = problemsOfTopic(problem);
  const all = [...S.problems.keys()].sort();
  let html = `<option value="">${auto ? `Auto: ${esc(auto)}` : "Auto: (none)"}</option>`;
  const opt = (o) => `<option value="${esc(o)}"${o === selected ? " selected" : ""}>${esc(o)}</option>`;
  if (mine.length) html += `<optgroup label="Related to this topic">${mine.map(opt).join("")}</optgroup>`;
  html += `<optgroup label="All problems">${all.filter((o) => !mine.includes(o)).map(opt).join("")}</optgroup>`;
  if (selected && !S.problems.has(selected)) html += `<option value="${esc(selected)}" selected>${esc(selected)}</option>`;
  return html;
}
function backendOptions(selected, auto, op) {
  const bs = backendsOf(op);
  let html = `<option value="">${auto ? `Auto: ${esc(auto)}` : "Auto: (none)"}</option>`;
  html += bs.map((b) => `<option value="${esc(b.id)}"${b.id === selected ? " selected" : ""}>${esc(b.name)}${b.capabilities?.length ? " · " + esc(b.capabilities.join(", ").replace(/_/g, " ")) : ""}</option>`).join("");
  if (selected && !bs.some((b) => b.id === selected)) html += `<option value="${esc(selected)}" selected>${esc(selected)}</option>`;
  return html;
}

function tagCardHtml(e) {
  if (!isAdmin()) return `<div class="card"><div class="card-head">Review this step</div><div class="card-body"><div class="review-seg">${REVIEW_ORDER.map(r => `<button data-review="${r}" ${r === "approved" && e.stale ? "disabled" : ""}>${REVIEW[r].label}</button>`).join("")}</div><textarea id="notes-input" placeholder="Reviewer notes">${esc(e.notes)}</textarea></div></div>`;
  const a = e.auto_tags || {};
  const m = e.manual_tags || {};
  const refs = (a.reference_backends || []).join(", ");
  const autoNote = (k, v, extra = "") => `<span class="tf-auto" title="${esc(extra)}">${m[k] ? `manual · auto was ${esc(v || "none")}` : `auto-detected${extra ? " · " + esc(extra) : ""}`}</span>`;
  return `<div class="card"><div class="card-head">Tags <span class="muted" style="font-weight:400">— what this question represents</span><span class="spacer"></span>
      ${Object.keys(m).length ? '<button class="link-btn" data-act="reset-tags">Reset to auto</button>' : ""}</div>
    <div class="card-body">
      <div class="tag-grid">
        <label class="tag-field"><span class="tf-label">Topic ${m.topic_id ? '<span class="tag-pill manual">manual</span>' : ""}</span>
          <select data-tag="topic_id">${topicOptions(m.topic_id, a.topic_id)}</select>${autoNote("topic_id", a.topic_id && topicName(a.topic_id))}</label>
        <label class="tag-field"><span class="tf-label">Problem ${m.problem_id ? '<span class="tag-pill manual">manual</span>' : ""}</span>
          <select data-tag="problem_id">${problemOptions(m.problem_id, a.problem_id, e.tags.topic_id)}</select>${autoNote("problem_id", a.problem_id)}</label>
        <label class="tag-field"><span class="tf-label">Implementation ${m.backend ? '<span class="tag-pill manual">manual</span>' : ""}</span>
          <select data-tag="backend">${backendOptions(m.backend, a.backend, e.tags.problem_id)}</select>
          ${autoNote("backend", a.backend, refs ? `reference run used ${refs}` : a.planned_backend ? `plan says ${a.planned_backend}` : "")}</label>
      </div>
      <div class="tag-row2">
        <div><div class="tf-label" style="font-size:11.5px;color:var(--text-secondary);margin-bottom:3px">Review</div>
          <div class="review-seg">${REVIEW_ORDER.map((r, i) => `<button data-review="${r}" class="${rowReview(e) === r ? "on" : ""}" title="${REVIEW[r].label} (${i + 1})">${reviewIcon(r)}${REVIEW[r].label}</button>`).join("")}</div></div>
        <div style="flex:1;min-width:220px"><div class="tf-label" style="font-size:11.5px;color:var(--text-secondary);margin-bottom:3px">Labels</div>
          <div class="labels-box">${e.labels.map((l) => `<span class="label-chip">${esc(l)}<button data-unlabel="${esc(l)}" aria-label="Remove label ${esc(l)}">×</button></span>`).join("")}
            <input id="label-input" placeholder="+ add label" list="label-options"></div></div>
      </div>
      <div class="notes-box"><textarea id="notes-input" rows="1" placeholder="Notes for reviewers (saved when you leave the field)">${esc(e.notes)}</textarea></div>
    </div></div>`;
}

function turnBubble(t) {
  const who = t.role === "assistant" ? "GraphMine" : "User";
  return `<div class="turn"><div class="avatar ${t.role}">${t.role === "assistant" ? "G" : "U"}</div>
    <div class="bubble context-turn"><div class="bubble-head">${who} · earlier turn${t.status ? ` · <span class="tag-pill">${esc(t.status)}</span>` : ""}<span class="spacer"></span></div>
    <div class="bubble-text">${esc(t.text)}</div></div></div>`;
}

function conversationHtml(e) {
  const ed = S.editing?.id === e.id ? S.editing : null;
  const editingPrompts = ed?.kind === "prompts";
  const editingOutput = ed?.kind === "output";
  if (e.capture && !editingPrompts) return `<h2>${esc(e.capture.question || primaryQ(e))}</h2>${issuesHtml(e.issues)}${rowFeedbackHtml(e)}${e.schema === "AnalyticsAnswer" ? capturedAnswerHtml(e.capture.answer, e.capture.answer_view) : ""}${trainingTargetHtml(e, (e.capture.turn_index || 1) - 1)}${tagCardHtml(e)}`;
  const conv = S.convs.get(convKeyOf(e));
  const siblings = conv ? conv.live : [];
  const sibHtml = siblings.length > 1 ? `<div class="siblings"><span class="muted">${S.mode === "conv" ? "Steps in this conversation:" : "Same conversation:"}</span>${siblings
    .map((x) => `<button class="chip stage-${esc(x.schema)}${x.id === e.id ? " current" : ""}" data-goto="${esc(x.id)}" title="${esc(x.id)}"><span class="dot"></span>${esc(STAGE_LABEL[x.schema] || x.schema)}${x.variant && !HIDDEN_VARIANTS.includes(x.variant) ? ` · ${esc(x.variant.replace(/_/g, " "))}` : ""}${x.kind === "clone" ? " · duplicated" : ""}</button>`).join("")}
    ${S.mode === "rows" ? '<button class="link-btn" data-act="open-conv">Open as one conversation →</button>' : ""}</div>` : "";

  const turnsBlock = e.turns.map(turnBubble).join("");
  const promptBody = editingPrompts
    ? e.prompts.map((p) => `<div class="prompt-label">${esc(p.label)}</div><textarea data-prompt="${esc(p.path)}" rows="3">${esc(ed.draft[p.path] ?? p.value)}</textarea>`).join("")
      + `<div class="editor-actions"><span class="state muted">Exact copies of the old text elsewhere in the hidden payload are updated too on export.</span>
          <button class="btn small ghost" data-act="cancel-edit">Cancel</button><button class="btn small primary" data-act="save-prompts">Save question</button></div>`
    : e.prompts.map((p) => `${e.prompts.length > 1 ? `<div class="prompt-label">${esc(p.label)}</div>` : ""}<div class="bubble-text">${esc(p.value)}</div>`).join("");

  let outputBody;
  if (editingOutput) {
    outputBody = outputEditorHtml();
  } else {
    outputBody = e.corrected && e.review !== "rejected" ? `<p class="correction-credit">Corrected by ${esc(e.edited_by || "reviewer not recorded")}</p>${outputDiffHtml(e.model_output, e.expected_output)}<button class="btn small" data-revert-target="${esc(e.id)}">Revert to model output</button>` : S.outputMode === "tree" ? `<div class="json-tree">${jsonTree(e.model_output)}</div>` : `<pre class="json-pretty">${highlightJson(e.model_output)}</pre>`;
  }

  return `
    ${issuesHtml(e.issues)}${e.stale && isAdmin() ? `<button class="btn" data-override-stale="${esc(e.id)}">Override stale input and approve</button>` : ""}
    ${evidenceHtml(e)}${rowFeedbackHtml(e)}${e.schema === "AnalyticsAnswer" ? answerEvidenceHtml(e.capture?.answer, e.output) : ""}${tagCardHtml(e)}
    <div class="card"><div class="card-head">Conversation
        <span class="muted" style="font-weight:400">${e.turns.length ? `${e.turns.length} earlier turn${e.turns.length > 1 ? "s" : ""} (context, not trained; other steps share them, so edit them in the conversation view)` : "single turn"}</span></div>
      <div class="card-body thread">
        ${turnsBlock}
        <div class="turn"><div class="avatar user">U</div><div class="bubble final-user">
          <div class="bubble-head">User · final message<span class="spacer"></span>${editingPrompts ? "" : '<button class="link-btn" data-act="edit-prompts">Edit (q)</button>'}</div>
          ${promptBody}</div></div>
        <div class="turn"><div class="avatar assistant">Q</div><div class="bubble target">
          <div class="bubble-head"><span class="target-tag">TRAINING TARGET</span> ${e.corrected && e.review !== "rejected" ? "Model output → corrected" : "Model output"} · ${esc(e.schema || "")} ${reviewBadge(rowReview(e))}
            <span class="spacer"></span>
            ${editingOutput ? "" : `<span class="seg"><button data-omode="tree" class="${S.outputMode === "tree" ? "on" : ""}">Tree</button><button data-omode="pretty" class="${S.outputMode === "pretty" ? "on" : ""}">JSON</button></span>
            <button class="link-btn" data-act="copy-output">${isPlan(e) ? "Copy plan" : "copy"}</button><button class="btn small" data-act="edit-output">Edit (e)</button>`}</div>
          ${outputBody}</div></div>
      </div></div>
    ${sibHtml}`;
}

// ---------- conversation view (all steps of one case in one thread)
// ------------------------------------------------------------------ GraphMine conversations
function feedbackValues(items) {
  if (!items?.length) return ["no feedback"];
  const values = new Set();
  for (const f of items) {
    const quality = f.answer_quality ?? f.rating;
    if (f.category === "correction" || f.expected_behavior) values.add("correction");
    if (f.right_analysis === false) values.add("wrong analysis");
    if (quality != null && quality <= 2) values.add("low quality");
    if (f.failure_tags?.length) values.add("failure tag");
    values.add(f.category === "note" && f.right_analysis == null && quality == null && !f.failure_tags?.length ? "note" : "feedback");
  }
  return [...values];
}
function feedbackHtml(items, resolved = [], row = null) {
  const entries = feedbackEntries(items);
  if (!entries.length) return '<li class="muted">No student feedback recorded.</li>';
  return entries.map(entry => {
    const expected = ["Expected answer", "Correction"].includes(entry.label), hint = expected ? expectedHint(entry.value, row) : {kind: "text"};
    const value = typeof entry.value === "boolean" ? entry.value ? "Yes" : "No" : entry.label === "Rating" ? `${entry.value}/5` : readableValue(entry.value);
    return `<li class="feedback-item" data-feedback-label="${esc(entry.label)}"><b>${esc(entry.label)}:</b> <span${entry.value === false ? ' class="chip feedback-negative"' : ""}>${esc(value)}</span><small class="feedback-source">${esc(entry.source)}</small>${hint.kind === "problem" ? `<p class="expected-hint">Expected problem: ${esc(hint.title)} (${esc(hint.problem)})</p>` : hint.kind === "parameters" ? `<p class="expected-hint">Same problem; check the Plan parameters${hint.planId ? ` <button class="link-btn" data-open-plan="${esc(hint.planId)}">Open Plan row</button>` : ""}</p>` : ""}</li>`;
  }).join("");
}
function choiceHtml(cap) {
  const choices = cap?.choice_reviews || cap?.calculation_choices || [];
  if (!choices.length) return '<p class="muted">Calculation options not recorded.</p>';
  const expert = cap.runs?.findLast(run => run.mode === "expert" && run.revision > 1);
  const card = (option, chosen) => {
    const problems = option.problems || (option.problem ? [option.problem] : []);
    const title = option.title || problems.map(p => S.problems.get(p)?.name || p).join(" → ") || "Calculation not recorded";
    const score = option.match ?? option.score ?? option.score_if_available;
    return `<div class="shown-option${chosen ? " chosen-option" : ""}"><b>${option.rank == null ? "Rank not recorded" : `Option ${esc(option.rank)}`}${chosen ? " · Chosen" : ""}</b><span>${esc(title)}</span><small>${score == null ? "Match/score not recorded" : `Match/score: ${esc(readableValue(score))}`}</small><small>${option.parameters == null ? "Parameters not recorded" : esc(readableValue(option.parameters))}</small></div>`;
  };
  return choices.map(c => {
    const shown = c.shown || [], nonTop = c.non_top ?? c.chose_top_ranked === false;
    const chosenText = c.chosen ? `Student chose option ${c.chosen.rank ?? "(rank not recorded)"} of ${shown.length || "(count not recorded)"}${nonTop ? " (not the top pick)" : ""}` : `No option chosen${expert ? `, replaced by expert plan (revision ${expert.revision})` : ""}`;
    const considered = c.also_considered || [];
    return `<div class="capture-choice"><p><b>${esc(chosenText)}</b>${shown.length === 1 ? ' · Only one option was shown' : ''}${c.edited_parameters ? ' · <span class="attention">parameters edited</span>' : ''}</p>
      <div class="shown-options">${shown.map(o => card(o, !!c.chosen && (o.card_id && o.card_id === c.chosen.card_id || o.rank != null && o.rank === c.chosen.rank))).join("")}</div>
      ${c.edited_parameters ? c.parameters_before != null && c.parameters_after != null ? outputDiffHtml(c.parameters_before, c.parameters_after, "Shown parameters", "Chosen parameters") : '<p class="muted">Parameter changes not recorded.</p>' : ''}
      ${considered.length ? `<details class="also-considered"><summary>Also considered (${considered.length})</summary><div class="shown-options">${considered.map(o => card(o, false)).join("")}</div></details>` : ''}</div>`;
  }).join("");
}
function rowFeedbackHtml(e) {
  if (!e.capture || (S.mode === "conv" && !S.rowView)) return "";
  return `<div class="capture-review"><ul class="feedback-list">${feedbackHtml(e.capture.feedback, e.capture.expected_problems, e)}</ul>${choiceHtml(e.capture)}</div>`;
}
// What the person asked, saw and said in GraphMine; the steps below are the model's part.
function turnReview(rows) {
  const states = rows.filter(row => !row.deleted).map(rowReview);
  if (states.includes("rejected")) return "rejected";
  if (states.includes("needs_fix")) return "needs_fix";
  return states.length && states.every(status => ["approved", "corrected"].includes(status)) ? "ready" : "unreviewed";
}
function readableValue(value) {
  if (value == null) return "—";
  if (Array.isArray(value)) return value.map(readableValue).join(", ");
  if (typeof value === "object") return Object.entries(value).map(([key, val]) => `${key.replaceAll("_", " ")}: ${readableValue(val)}`).join("; ");
  return String(value);
}
function outputDiffHtml(before, after, beforeLabel = "Model output", afterLabel = "Expected output") {
  const changed = [];
  const canonical = value => value && typeof value === "object" ? Array.isArray(value) ? value.map(canonical) : Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])])) : value;
  const walk = (a, b, path) => {
    if (J.stringify(canonical(a)) === J.stringify(canonical(b))) return;
    if (a && b && typeof a === "object" && typeof b === "object" && Array.isArray(a) === Array.isArray(b)) {
      for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) walk(a[key], b[key], path ? `${path}.${key}` : key);
    } else changed.push([path || "Output", a, b]);
  };
  walk(before, after, "");
  return changed.length ? `<table class="output-diff"><thead><tr><th>Changed field</th><th>${esc(beforeLabel)}</th><th>${esc(afterLabel)}</th></tr></thead><tbody>${changed.map(([field, a, b]) => `<tr><th>${esc(field.replaceAll("_", " "))}</th><td>${esc(readableValue(a))}</td><td><mark>${esc(readableValue(b))}</mark></td></tr>`).join("")}</tbody></table>` : '<p class="muted">No changed fields.</p>';
}
function readablePlan(plan, graph = "graph") {
  return (plan?.steps || []).map(step => `${step.problem} on ${graph}${Object.entries(step.parameters || {}).map(([key, value]) => `, ${key} = ${readableValue(value)}`).join("")}`).join("; ") || "No calculation in this turn";
}
function changedPlanHtml(before, after) {
  const changes = [];
  if (before?.device !== after?.device) changes.push(["Device", before?.device, after?.device]);
  const count = Math.max(before?.steps?.length || 0, after?.steps?.length || 0);
  for (let i = 0; i < count; i++) {
    const a = before?.steps?.[i] || {}, b = after?.steps?.[i] || {};
    for (const field of ["problem", "input", "parameters", "bindings"]) {
      if (field === "parameters") {
        for (const key of new Set([...Object.keys(a.parameters || {}), ...Object.keys(b.parameters || {})])) if (J.stringify(a.parameters?.[key]) !== J.stringify(b.parameters?.[key])) changes.push([`${count > 1 ? `Step ${i + 1} · ` : ""}${key}`, a.parameters?.[key], b.parameters?.[key]]);
      } else if (J.stringify(a[field]) !== J.stringify(b[field])) changes.push([`${count > 1 ? `Step ${i + 1} · ` : ""}${field}`, a[field], b[field]]);
    }
  }
  return changes.length ? `<table class="changed-plan"><thead><tr><th>Changed field</th><th>Original plan</th><th>Expert plan</th></tr></thead><tbody>${changes.map(([field, a, b]) => `<tr><th>${esc(field)}</th><td>${esc(readableValue(a))}</td><td><mark>${esc(readableValue(b))}</mark></td></tr>`).join("")}</tbody></table>` : '<p class="muted">The plan fields are unchanged.</p>';
}
function capturedAnswerHtml(answer, view = answer?.review_view) {
  if (!answer) return '<p class="muted">No answer recorded yet.</p>';
  view ||= fallbackAnswerView(answer);
  const text = view?.text || answer.lead || answer.text || answer.display_snapshot?.text || "Answer text not recorded.";
  const node = (tag, attrs = {}, value) => { const el = document.createElement(tag); for (const [key, val] of Object.entries(attrs)) el.setAttribute(key, val); if (value != null) el.textContent = value; return el; };
  const rendered = window.GraphMineMarkdown ? window.GraphMineMarkdown(text, node).outerHTML : `<p>${esc(text)}</p>`;
  const facts = view?.facts || [];
  return `<div class="answer-text">${rendered}</div>${facts.length || view?.displays?.length || view?.hidden_ids?.length ? `<details class="facts-used"><summary>Facts used${facts.length ? ` (${facts.length})` : ""}</summary><div class="fact-chips" aria-label="Cited facts">${facts.map(f => `<span class="chip fact-chip">${esc(f.label)}: ${esc(readableValue(f.value))}</span>`).join("")}</div>${(view?.displays || []).map(displaySpecHtml).join("")}${view?.hidden_ids?.length ? `<details class="hidden-identifiers"><summary>Reveal ${view.hidden_ids.length} hidden member IDs</summary><pre>${esc(view.hidden_ids.join("\n"))}</pre></details>` : ""}</details>` : ""}`;
}
function captureDetailsOpen(key) { return S.captureDetails?.[key] ? "open" : ""; }
function expectedActionsHtml(e) {
  if (!canEditTargets()) return "";
  const cap = e.capture || {}, actions = [];
  const revision = cap.runs?.findLast(run => run.mode === "expert" && run.revision > 1 && run.approved_plan);
  let value = e.output;
  const editing = S.editing?.id === e.id && S.editing.kind === "output";
  if (editing) try { value = J.parse(S.editing.text); } catch { /* compare the saved value while JSON is invalid */ }
  if (isPlan(e) && revision && !sameJson(editing ? value : e.workflow_plan, revision.approved_plan)) actions.push(`<button class="btn small" data-use-revision="${esc(revision.workflow_id)}" data-revision="${revision.revision}" data-original-plan="${esc(e.id)}">Use approved plan as expected output</button>`);
  if (e.schema === "AnalyticsRoute") {
    const current = value?.problems || value?.operations || [], saved = e.output?.problems || e.output?.operations || [];
    const differs = problems => problems?.length && !sameJson([...new Set(problems)].sort(), [...new Set(current)].sort());
    const offered = new Set();
    for (const expected of cap.expected_problems || []) {
      const hint = expectedHint(expected.text, e, current);
      if (hint.kind === "problem" && differs([hint.problem]) && !offered.has(hint.problem)) {
        offered.add(hint.problem);
        actions.push(`<button class="btn small" data-use-expected-route="${esc(e.id)}" data-expected-problem="${esc(hint.problem)}">Use expected route from feedback</button>`);
      }
    }
    const chosen = cap.choice_reviews?.findLast(choice => choice.chosen?.problems?.length)?.chosen;
    if (differs(chosen?.problems)) actions.push(`<button class="btn small" data-use-chosen-route="${esc(e.id)}" data-chosen-problems="${esc(J.stringify(chosen.problems))}">Use chosen option as expected route</button>`);
    if (differs(cap.approved_route)) actions.push(`<button class="btn small" data-use-approved-route="${esc(e.id)}">Use approved plan’s problem as expected route</button>`);
    if (editing && current.length && !sameJson(current, saved)) actions.push(`<button class="btn small" data-use-picked-route="${esc(e.id)}">Use selected problem as expected route</button>`);
  }
  return actions.length ? `<div class="expected-actions">${actions.join("")}</div>` : "";
}
function routePlanNoticeHtml(row) {
  if (row.schema !== "AnalyticsRoute" || !row.corrected) return "";
  const plan = turnPlanRow(row), expected = row.output?.problems || row.output?.operations || [];
  const actual = [...new Set((plan?.workflow_plan?.steps || []).map(step => step.problem))];
  if (!actual.length || actual.every(problem => expected.includes(problem))) return "";
  return `<div class="route-plan-mismatch"><p>Plan uses ${esc(actual.join(", "))} but the corrected route is ${esc(expected.join(", ") || "no calculation")}</p>${canEditTargets() && expected.length ? `<button class="btn small" data-apply-route-problem="${esc(row.id)}">Apply route problem to plan</button>` : ""}</div>`;
}
async function applyRouteProblemToPlan(row) {
  const related = await routePlanCorrection({id: row.id}, row.output);
  return saveTargetChanges([{id: row.id, patch: {expected_output: row.expected_output}, ...targetVersions(row)},
    {id: related.id, patch: {workflow_plan: related.plan, edit_source: "manual"}, ...related.versions}], "Route problem applied to plan; parameters reset");
}
function trainingTargetHtml(e, index) {
  const cap = e.capture || {}, model = e.model_output, corrected = e.corrected && e.review !== "rejected";
  const output = value => S.outputMode === "tree" ? `<div class="json-tree">${jsonTree(value)}</div>` : `<pre class="json-pretty">${highlightJson(value)}</pre>`;
  return `<section class="training-target${e.review === "needs_fix" && !e.corrected ? " needs-correction" : ""}" data-step="${esc(e.id)}"><header><b>Turn ${index + 1} · ${esc(STAGE_LABEL[e.schema])} row · ${esc(e.split)} split</b> ${reviewBadge(rowReview(e))}${corrected ? `<span class="chip correction-credit">Corrected by ${esc(e.edited_by || "reviewer not recorded")}</span>` : ""}
    <span class="spacer"></span>${canEditTargets() ? `<button class="btn small" data-sact="edit" data-for="${esc(e.id)}">Edit</button>${e.corrected ? `<button class="btn small" data-revert-target="${esc(e.id)}">Revert to model output</button>` : ""}` : ""}<button class="btn small" data-sact="copy" data-for="${esc(e.id)}">${isPlan(e) ? "Copy plan" : "Copy JSON"}</button></header>
    ${e.review === "needs_fix" && !e.corrected ? '<p class="attention">Needs fix: no expected output yet</p>' : ""}
    ${e.route_changed_by_expert ? '<p class="attention">The expert plan changed the calculation problem.</p>' : ""}${e.schema === "AnalyticsRoute" && S.editing?.id !== e.id ? `<p class="route-current">Problem: ${esc((e.output?.problems || e.output?.operations || []).map(shortProblemTitle).join(" → ") || "No calculation")}</p>` : ""}${e.schema === "AnalyticsRoute" && S.editing?.id === e.id ? "" : `<div data-expected-actions="${esc(e.id)}">${expectedActionsHtml(e)}</div>`}${routePlanNoticeHtml(e)}
    ${cap.missing_evidence ? `<p class="muted">${esc(cap.missing_evidence)}</p>` : ""}
    ${e.stale ? `<p class="attention">${esc(e.stale)}</p>` : ""}
    ${S.editing?.id === e.id ? outputEditorHtml() : `<details class="target-output" data-capture-details="target-${esc(e.id)}" ${captureDetailsOpen(`target-${e.id}`)}><summary>${corrected ? "Model output → corrected" : "Model output"}</summary>${corrected ? outputDiffHtml(model, e.expected_output) : `<div class="target-view"><button class="btn small" data-omode="tree">Tree</button><button class="btn small" data-omode="pretty">JSON</button></div>${cap.origin && cap.origin !== "model" ? '<p class="muted">Model call not recorded; target reconstructed from recorded evidence.</p>' : ""}<div class="single-model-output">${output(model)}</div>`}</details>`}</section>`;
}
function captureCardHtml(c) {
  const turns = captureTurns(c);
  S.chatTurns ||= {};
  const focused = Math.min(S.chatTurns[c.key] || 0, turns.length - 1);
  return turns.map((rows, index) => {
    const cap = rows[0].capture, key = cap.turn_id || rows[0].group;
    const planRow = rows.find(isPlan), routeRow = rows.find(e => e.schema === "AnalyticsRoute");
    const noCalculation = conceptTurn(routeRow || rows[0]);
    const plan = planRow?.original_workflow_plan || cap.plan;
    const originalRoute = routeRow?.capture.model_output || routeRow?.output || {};
    const problems = originalRoute.problems || originalRoute.operations || (plan?.steps || []).map(step => step.problem) || [];
    const route = problems.map(id => { const p = S.problems.get(id); return `${p?.name || id.replaceAll("-", " ")}${p?.family ? ` (${p.family} family)` : ""}`; }).join(" → ") || (cap.answer_source === "concept" || originalRoute.intent === "reply" ? "Concept answer" : cap.answer_source === "saved_facts" ? "Saved facts" : "Route not recorded");
    const workflow = cap.workflow || {}, seconds = workflow.started_at && workflow.finished_at ? (Date.parse(workflow.finished_at) - Date.parse(workflow.started_at)) / 1000 : null;
    const original = cap.answers?.find(answer => (answer.revision || 1) === 1) || cap.answer;
    const revisions = (cap.runs || []).filter(run => run.mode === "expert" && run.revision > 1);
    const targets = rows.filter(e => !e.deleted);
    return `<article class="turn-review-card${index === focused ? " focused-turn" : ""}" data-review-turn="${esc(key)}" data-turn-index="${index}" tabindex="0" aria-label="Turn ${index + 1}">
      <header><span class="turn-number">Turn ${index + 1}</span>${reviewBadge(turnReview(targets))}${reviewBadges(rows)}</header>
      <h2 class="turn-question">${esc(cap.question || primaryQ(rows[0]))}</h2>
      <section class="system-summary"><h3>What the system did</h3><p><b>Route:</b> ${esc(route)}</p>${noCalculation ? '<p class="no-calculation">No calculation in this turn</p>' : `<p><b>Plan:</b> ${esc(plan ? readablePlan(plan, cap.dataset?.name || "the graph") : "Plan not recorded")}${cap.answer_source === "saved_facts" ? " · used saved facts; no new run" : ""}</p>
        ${planRow ? `<button class="btn small" data-copy-original-plan="${esc(planRow.id)}">Copy plan</button>` : ""}
        <p><b>Backend:</b> ${esc(workflow.backends?.join(", ") || (cap.answer_source === "saved_facts" ? "Saved result" : "Not recorded"))}${seconds == null ? "" : ` · ${seconds.toFixed(2)} seconds`}</p>${choiceHtml(cap)}`}</section>
      <section class="turn-answer"><h3>Answer</h3>${capturedAnswerHtml(original, cap.answer_views?.find(a => a.workflow_id === original?.workflow_id && a.revision === original?.revision)?.review_view || cap.answer_view)}</section>
      <section class="turn-feedback"><h3>Student feedback for this turn</h3><ul class="feedback-list">${feedbackHtml(cap.feedback, cap.expected_problems, routeRow || rows[0])}</ul></section>
      ${revisions.map(run => `<section class="expert-revision"><h3>Expert revision ${run.revision}</h3>${changedPlanHtml(run.proposed_plan || plan, run.approved_plan || run.loaded_plan)}
        ${run.approved_plan ? `<button class="btn small" data-copy-revision="${run.revision}" data-copy-workflow="${esc(run.workflow_id)}" data-copy-from="${esc(rows[0].id)}">Copy plan</button>` : ""}
        ${capturedAnswerHtml(cap.answer_views?.find(answer => answer.revision === run.revision && answer.workflow_id === run.workflow_id))}</section>`).join("")}
      <section class="turn-review-bar" aria-label="Review turn ${index + 1}"><div class="review-seg">${REVIEW_ORDER.map(status => `<button class="btn small${turnReview(targets) === status ? " on" : ""}" data-turn-review="${status}" data-review-key="${esc(key)}">${REVIEW[status].label}</button>`).join("")}</div>
        <label>Reviewer note<textarea rows="2" data-turn-note="${esc(key)}" placeholder="Add a note for this turn">${esc(targets[0]?.notes || "")}</textarea></label></section>
      <details class="training-targets" data-capture-details="training-${esc(key)}" ${S.editing && targets.some(e => e.id === S.editing.id) ? "open" : captureDetailsOpen(`training-${key}`)}><summary>Training rows: ${[...new Set(targets.map(e => STAGE_LABEL[e.schema]))].join(" · ")}</summary>${targets.map(e => trainingTargetHtml(e, index)).join("")}</details>
      ${isAdmin() ? `<details class="capture-audit" data-capture-details="audit-${esc(key)}" ${captureDetailsOpen(`audit-${key}`)}><summary>Audit</summary><pre>${esc(planJson({turn_id: key, runs: cap.runs, result_hashes: cap.result_hashes}))}</pre></details>` : ""}
    </article>`;
  }).join("");
}

function captureHeaderHtml(c) {
  const cap = captureTurns(c)[0][0].capture, graph = cap.dataset?.graph_context || {};
  const date = cap.asked_at ? new Date(cap.asked_at).toLocaleString() : "Date not recorded";
  return `<div class="capture-page-header"><div><h1>${esc(graph.dataset || cap.dataset?.name || "Conversation review")}</h1><p>Dataset: ${esc(cap.dataset?.name || "Not recorded")} · ${plural(c.turnCount, "turn")}</p></div>${reviewBadge(turnReview(c.live))}
    <p>${esc(cap.owner || "Student not recorded")} · ${esc(date)} · ${graph.vertex_count ?? "?"} nodes · ${graph.edge_count ?? "?"} edges</p>
    ${graph.query ? `<details data-capture-details="cypher-${esc(c.key)}" ${captureDetailsOpen(`cypher-${c.key}`)}><summary>Cypher query</summary><pre>${esc(graph.query)}</pre><button class="btn small" data-copy-cypher="${esc(c.opener.id)}">Copy Cypher</button></details>` : '<p class="muted">Cypher not recorded for this graph.</p>'}
    <p class="capture-counts">${captureCountsHtml(c.live)}</p>
    <p class="review-keyboard">j / k: next / previous turn · a: approve · f: needs fix · r: reject · e: edit target</p></div>`;
}

function captureCountsHtml(rows) {
  const turns = new Map();
  for (const row of rows) if (row.capture) turns.set(`${row.capture.session_id}:${row.capture.turn_id}`, row.capture);
  const values = [...turns.values()];
  return `${plural(values.filter(c => c.options_shown?.includes(1)).length, "turn")} with only one option · ${plural(values.filter(c => c.chose_non_top).length, "turn")} chose a non-top option · ${values.filter(c => c.answered_from_old_result).length} answered from old result${values.some(c => c.legacy_capture) ? ` · ${plural(values.filter(c => c.legacy_capture).length, "legacy turn")} (excluded from export by default)` : ""}`;
}

function focusCaptureTurn(index) {
  const c = currentConv();
  if (!c || S.editing) return;
  const turns = captureTurns(c);
  index = Math.max(0, Math.min(index, turns.length - 1));
  S.chatTurns ||= {}; S.chatTurns[c.key] = index;
  S.currentId = (turns[index].find(isPlan) || turns[index][0]).id;
  for (const card of $$("[data-review-turn]")) card.classList.toggle("focused-turn", Number(card.dataset.turnIndex) === index);
  const card = $(`[data-turn-index="${index}"]`);
  card?.focus({preventScroll: true}); card?.scrollIntoView({block: "nearest"});
}
async function reviewCaptureTurn(key, patch) {
  const rows = captureTurns(currentConv()).find(rows => (rows[0].capture.turn_id || rows[0].group) === key);
  if (!rows) return;
  try {
    const r = await api("/api/update-many", {patches: rows.filter(e => !e.deleted).map(e => ({id: e.id, patch}))});
    r.examples.forEach(applyExample); applyIssues(r.issues); applyConversations(r.conversations);
    refreshAll(); renderDetail(); toast(patch.review ? `Turn review: ${REVIEW[patch.review].label}` : "Reviewer note saved");
  } catch (error) { fail(error); }
}
async function useExpectedTarget(row, patch, source = "manual") {
  const patches = [{id: row.id, patch: {...patch, edit_source: source}, ...targetVersions(row)}];
  if (row.schema === "AnalyticsRoute" && S.editing?.id === row.id && S.editing.applyRoutePlan && patch.expected_output) {
    const related = await routePlanCorrection(S.editing, patch.expected_output);
    patches.push({id: related.id, patch: {workflow_plan: related.plan, edit_source: source}, ...related.versions});
  }
  return saveTargetChanges(patches, "Expected output validated and saved");
}

function targetVersions(row) { return {expected_revision: row.revision, expected_target_revision: row.target_revision ?? row.revision}; }
function closeChangedEditors(ids) {
  if (S.editing && ids.includes(S.editing.id)) { closeProblemPicker(false); S.editing = null; }
}
async function saveTargetChanges(patches, message) {
  for (const item of patches) {
    const {issues} = await api("/api/validate", {id: item.id, ...item.patch});
    const errors = issues.filter(issue => issue.level === "error");
    if (errors.length) throw new Error(errors.map(issue => issue.message).join(" "));
  }
  let result;
  try { result = await api("/api/update-many", {patches}); }
  catch (error) {
    const ed = S.editing;
    if (error.status === 409 && ed?.kind === "output" && patches.some(item => item.id === ed.id || ed.relatedVersions?.[item.id])) {
      editorSaveError(error, ed); return;
    }
    throw error;
  }
  closeChangedEditors(result.examples.map(row => row.id));
  result.examples.forEach(applyExample); applyIssues(result.issues); applyConversations(result.conversations);
  refreshAll(); renderDetail(); toast(message);
  return result;
}
function editorSaveError(error, ed) {
  if (ed && error.status === 409 && S.editing === ed) {
    ed.conflict = "This row was changed after you opened the editor. Reload to see the latest.";
    renderDetail();
  } else fail(error);
}
async function reloadOutputEditor() {
  const id = S.editing?.id;
  if (!id) return;
  closeProblemPicker(false); S.editing = null;
  await loadExamples(); startEdit("output", id);
}

function expectedRouteTarget(row, problems) {
  const model = row.model_output || {};
  const key = Object.hasOwn(model, "operations") ? "operations" : "problems";
  const output = {...model, intent: ["options", "calculate"].includes(model.intent) ? model.intent : "options", [key]: problems};
  delete output.source_ids;
  output.message ??= "";
  return {expected_output: output};
}

function renderConvDetail(host) {
  const c = currentConv();
  const steps = convSteps(c);
  const pos = S.convOrder.indexOf(c.key);
  const teachers = [...new Set(steps.map((e) => e.teacher).filter(Boolean))];
  // A question captured in GraphMine keeps exactly the steps GraphMine ran.
  const captured = c.live.some((e) => e.capture);
  if (captured) {
    host.innerHTML = `<div class="detail-body capture-review-page" id="detail-body">${captureHeaderHtml(c)}${captureCardHtml(c)}</div>`;
    if (S.editing?.kind === "output") initOutputEditor();
    return;
  }
  // Only steps written here can be discarded for good; anything else is soft-deleted.
  const allAdded = c.live.length && c.live.every((e) => e.kind === "new" || e.kind === "clone");
  const removeBtn = captured && !isAdmin() ? "" : !c.live.length ? '<button class="btn small" data-act="conv-restore">Restore conversation</button>'
    : allAdded ? '<button class="btn small danger-ghost" data-act="conv-discard" title="Remove every step permanently">Discard conversation</button>'
      : '<button class="btn small danger-ghost" data-act="conv-delete" title="Delete every step (restorable until export)">Delete conversation</button>';
  host.innerHTML = `
    <div class="detail-head no-tabs">
      <div class="detail-title">
        <button class="icon-btn only-mobile" data-act="back" aria-label="Back to list">←</button>
        <span class="chip split ${c.split}">${esc(c.split)}</span>
        <span class="chip" title="Each step is exported as its own training row">${plural(steps.length, "training row")}</span>
        <span class="chip progress-${esc(c.progress)}" title="How far this conversation got">${esc(PROGRESS[c.progress])}</span>
        ${c.lineage ? `<span class="chip" title="Graph source">${esc(c.lineage)}</span>` : ""}
        <div class="detail-actions">
          <span class="muted" style="font-size:12px">${pos >= 0 ? `${pos + 1} / ${S.convOrder.length}` : "hidden by filters"}</span>
          <button class="icon-btn" data-act="prev" title="Previous conversation (k)">↑</button>
          <button class="icon-btn" data-act="next" title="Next conversation (j)">↓</button>
          ${captured ? "" : `<button class="btn small" data-act="duplicate" title="Copy every step into a new conversation, keeping their model context (c)">Duplicate</button>
          ${isAdmin() && S.showLegacy ? '<button class="btn small" data-act="add-to-conv" title="Add missing steps or follow-up messages">+ Add steps</button>' : ""}`}
          ${removeBtn}
        </div>
      </div>
      <div class="detail-id"><span title="${esc(c.key)}">${esc(c.key)}</span><button class="link-btn" data-act="copy-conv">copy</button>
        ${teachers.length ? `<span>· teacher ${esc(teachers.join(", "))}</span>` : ""}</div>
    </div>
    <div class="detail-body" id="detail-body">${captured && S.outputMode === "chat" ? captureChatHtml(c) : `${captured ? '<button class="btn" data-omode="chat">Chat</button>' : ""}${replayCardHtml(c)}${convTagCardHtml(c, steps)}${convThreadHtml(c, steps)}`}</div>`;
  if (S.editing?.kind === "output") initOutputEditor();
  if (S.editing?.kind === "next") initNextEditor();
  if (!captured) loadConversationContext(c.key);
}

// The replay card: which graph and domain the agent runs on, whether the model
// inputs are current, and what the last build reported.
function replayCardHtml(c) {
  return "";
}

function mixedNote(pool, key, fmt) {
  const counts = new Map();
  for (const e of pool) { const v = e.tags[key] || ""; counts.set(v, (counts.get(v) || 0) + 1); }
  if (counts.size <= 1) return { mixed: false, value: [...counts.keys()][0] || "" };
  const text = [...counts].map(([v, n]) => `${v ? fmt(v) : "none"} ×${n}`).join(" · ");
  return { mixed: true, value: "", text };
}
function convTagCardHtml(c, steps) {
  if (!isAdmin()) return "";
  const pool = steps.filter((e) => !e.deleted).length ? steps.filter((e) => !e.deleted) : steps;
  const n = pool.length;
  // A manual tag is shown as selected only when every step carries the same one.
  const commonManual = (k) => { const vals = new Set(pool.map((e) => e.manual_tags[k] || "")); return vals.size === 1 ? [...vals][0] : ""; };
  const anyManual = (k) => pool.some((e) => e.manual_tags[k]);
  const field = (key, label, opts, fmt) => {
    const st = mixedNote(pool, key, fmt);
    const first = st.mixed ? "Auto: differs by step" : st.value ? `Auto: ${fmt(st.value)}` : "Auto: (none)";
    const html = opts.replace(/^<option value="">[^<]*<\/option>/, `<option value="">${esc(first)}</option>`);
    const note = st.mixed ? `<span class="tf-auto tf-mixed" title="${esc(st.text)}">differs: ${esc(st.text)}</span>`
      : `<span class="tf-auto">${anyManual(key) ? "manual" : "auto-detected"}${n > 1 ? ` · same on all ${n} steps` : ""}</span>`;
    return `<label class="tag-field"><span class="tf-label">${label} ${anyManual(key) ? '<span class="tag-pill manual">manual</span>' : ""}</span>
      <select data-ctag="${key}">${html}</select>${note}</label>`;
  };
  const op = commonManual("problem_id") || mixedNote(pool, "problem_id", String).value;
  const prob = commonManual("topic_id") || mixedNote(pool, "topic_id", String).value;
  const rev = Object.fromEntries(ROW_REVIEW_ORDER.map((r) => [r, pool.filter((e) => rowReview(e) === r).length]));
  const labels = new Map();
  for (const e of pool) for (const l of e.labels) labels.set(l, (labels.get(l) || 0) + 1);
  return `<div class="card"><div class="card-head">Tags &amp; review <span class="muted" style="font-weight:400">— applies to all ${plural(n, "step")} of this conversation</span><span class="spacer"></span>
      ${pool.some((e) => Object.keys(e.manual_tags).length) ? '<button class="link-btn" data-act="conv-reset-tags">Reset to auto</button>' : ""}</div>
    <div class="card-body">
      <div class="tag-grid">
        ${field("topic_id", "Topic", topicOptions(commonManual("topic_id"), null), topicName)}
        ${field("problem_id", "Problem", problemOptions(commonManual("problem_id"), null, prob), String)}
        ${field("backend", "Implementation", backendOptions(commonManual("backend"), null, op), String)}
      </div>
      <div class="tag-row2">
        <div><div class="tf-label" style="font-size:11.5px;color:var(--text-secondary);margin-bottom:3px">Review all steps
            <span class="muted">· ${ROW_REVIEW_ORDER.filter((r) => rev[r]).map((r) => `${rev[r]} ${REVIEW[r].label.toLowerCase()}`).join(" · ")}</span></div>
          <div class="review-seg">${REVIEW_ORDER.map((r) => `<button data-creview="${r}" class="${rev[r] === n ? "on" : ""}" title="Mark every step ${REVIEW[r].label.toLowerCase()}">${reviewIcon(r)}${REVIEW[r].label}</button>`).join("")}</div></div>
        <div style="flex:1;min-width:220px"><div class="tf-label" style="font-size:11.5px;color:var(--text-secondary);margin-bottom:3px">Labels</div>
          <div class="labels-box">${[...labels].map(([l, k]) => `<span class="label-chip" title="${k < n ? `On ${k} of ${n} steps` : "On every step"}">${esc(l)}${k < n ? ` <span class="muted">${k}/${n}</span>` : ""}<button data-cunlabel="${esc(l)}" aria-label="Remove label ${esc(l)} from every step">×</button></span>`).join("")}
            <input id="clabel-input" placeholder="+ add label to all" list="label-options"></div></div>
      </div>
    </div></div>`;
}

function evidenceHtml(e) {
  const source = e.analytics?.example;
  const proof = e.review_proof;
  if (!source && !proof) return "";
  return `<div class="card evidence-card"><div class="card-head">Review &amp; evidence</div><div class="card-body">
    <p>Revision ${esc(e.revision)} · ${proof ? `Reviewed revision ${esc(proof.revision)} by ${esc(proof.by || "unknown")}` : "Awaiting local review"}</p>
    ${source ? `<p>Source review: ${esc(source.source_review.authorship?.reviewer?.name || "unknown reviewer")} · workflow revision ${esc(source.evidence.expected_revision)}</p>
      <p>Imported by ${esc(e.created_by || "unknown")} · normalized workflow input derived from the reviewed plan.</p>
      <details><summary>Execution fingerprints</summary><dl class="kv"><dt>Workflow</dt><dd><code>${esc(source.evidence.workflow_hash)}</code></dd><dt>Result</dt><dd><code>${esc(source.evidence.result_sha256)}</code></dd><dt>Implementation</dt><dd><code>${esc(source.evidence.implementation_sha256)}</code></dd></dl></details>` : ""}
  </div></div>`;
}

function reviewMini(e) {
  return `<span class="review-mini" role="group" aria-label="Review this step">${REVIEW_ORDER.map((r, i) =>
    `<button data-sreview="${r}" ${r === "approved" && e.stale && !isAdmin() ? "disabled" : ""} class="${rowReview(e) === r ? "on" : ""}" title="${REVIEW[r].label} (${i + 1} when focused)" aria-pressed="${rowReview(e) === r}">${reviewIcon(r)}</button>`).join("")}</span>`;
}

function outputEditorHtml() {
  const e = S.byId.get(S.editing.id), structured = isPlan(e) || e?.schema === "AnalyticsRoute";
  return `${structured ? correctionControlsHtml(e) + '<details class="advanced-editor"><summary>Advanced · raw JSON</summary>' : ""}<textarea class="json-edit" id="output-editor" spellcheck="false">${esc(S.editing.text)}</textarea>${structured ? "</details>" : ""}
    <div class="editor-actions"><span class="state" id="editor-state"></span>
      <button class="btn small ghost" data-act="format-json">Format</button>
      <button class="btn small ghost" data-act="cancel-edit">Cancel</button>
      <button class="btn small primary" data-act="save-output" id="save-output">Save output</button></div>
    <div id="editor-issues" class="issues" style="margin-top:8px"></div>${S.editing.conflict ? `<div class="editor-conflict" role="alert">${esc(S.editing.conflict)} <button class="btn small" data-reload-editor>Reload</button></div>` : ""}`;
}

function stepHtml(e, n) {
  const ed = S.editing?.id === e.id ? S.editing : null;
  const variant = e.variant && !HIDDEN_VARIANTS.includes(e.variant) ? `<span class="chip" title="Variant">${esc(e.variant.replace(/_/g, " "))}</span>` : "";
  const kindChip = kindChipHtml(e);
  const body = ed?.kind === "output" ? outputEditorHtml()
    : isPlan(e) ? planDisplayHtml(e) : S.outputMode === "tree" ? `<div class="json-tree">${jsonTree(e.output)}</div>` : `<pre class="json-pretty">${highlightJson(e.output)}</pre>`;
  const shownIssues = e.issues.filter((i) => i.level !== "info");
  const added = e.kind === "new" || e.kind === "clone";
  const remove = !canDeleteStep(e) ? "" : e.deleted ? '<button class="link-btn" data-sact="restore">Restore</button>'
    : added ? '<button class="link-btn danger" data-sact="discard" title="Remove this step permanently">Discard</button>'
      : '<button class="link-btn danger" data-sact="delete" title="Delete this step (restorable until export)">Delete</button>';
  const foot = ed?.kind === "output" ? "" : `<div class="step-foot">
      ${e.notes ? `<span class="step-note" title="${esc(e.notes)}">✎ ${esc(e.notes)}</span>` : ""}
      ${e.labels.map((l) => `<span class="label-chip ro">${esc(l)}</span>`).join("")}
      <span class="spacer"></span>
      <button class="link-btn" data-sact="copy">${isPlan(e) ? "Copy plan" : "copy"}</button>
      ${canEditTargets() ? '<button class="link-btn" data-sact="edit">Edit output</button>' : ""}
      ${remove}
      <button class="link-btn" data-sact="details" title="Model context, diff, history and notes for this step">Details →</button></div>`;
  return `<div class="turn step${e.id === S.currentId ? " focused" : ""}${e.deleted ? " deleted" : ""}" data-step="${esc(e.id)}">
    <div class="avatar assistant">Q</div>
    <div class="bubble target">
      <div class="bubble-head"><span class="step-no" title="Step ${n}">${n}</span>${stageChip(e.schema)}
        <span class="muted">${e.adapter === "workflow" ? "normalized workflow" : e.adapter === "analyst" ? "analyst model" : "planner model"}</span>${variant}${kindChip}
        <span class="tag-pill" title="Expected outcome">${esc(outcomeLabel(e._outcome))}</span>
        <span class="spacer"></span>${issueBadge(e)}${reviewMini(e)}</div>
      ${issuesHtml(shownIssues)}
      ${e.schema === "AnalyticsAnswer" ? answerEvidenceHtml(e.capture?.answer, e.output) : ""}${body}${foot}
    </div></div>`;
}

function stepUserBubble(e, c, label) {
  const ed = S.editing?.id === e.id && S.editing.kind === "prompts" ? S.editing : null;
  const p = e.prompts || [];
  const differs = e.adapter === "analyst" && p.some((x) => x.path === "answer.question" && norm(x.value) !== norm(c.question));
  const body = ed
    ? p.map((x) => `<div class="prompt-label">${esc(x.label)}</div><textarea data-prompt="${esc(x.path)}" rows="3">${esc(ed.draft[x.path] ?? x.value)}</textarea>`).join("")
      + `<div class="editor-actions"><span class="state muted">Changes only this step.</span>
          <button class="btn small ghost" data-act="cancel-edit">Cancel</button><button class="btn small primary" data-act="save-prompts">Save message</button></div>`
    : `<div class="bubble-text">${esc(userMessage(e)) || '<span class="muted">(empty)</span>'}</div>`;
  return `<div class="turn" data-ustep="${esc(e.id)}"><div class="avatar user">U</div><div class="bubble final-user">
    <div class="bubble-head">User · ${esc(label)}${differs ? ' <span class="tag-pill" title="This step\'s copy of the original question differs from the opening question">original question differs</span>' : ""}
      <span class="spacer"></span>${ed ? "" : `<button class="link-btn" data-sact="edit-prompt" data-for="${esc(e.id)}">Edit</button>`}</div>
    ${body}</div></div>`;
}

// Earlier turns are context, not trained. They are shared by the steps that come
// after them, so an edit here updates every copy in the conversation.
function contextTurnsHtml(e, c, texts) {
  const ed = S.editing?.kind === "ctx" && S.editing.key === c.key ? S.editing : null;
  return e.turns.map((t) => {
    if (t.role === "user" && norm(t.text) === norm(c.question)) return "";
    const who = t.role === "user" ? "User · earlier message"
      : t.status === "needs_information" ? "GraphMine · clarification question shown to the user" : "GraphMine · reply";
    const idx = texts.push(t.text) - 1;
    const editing = ed && ed.old === t.text;
    return `<div class="turn"><div class="avatar ${t.role}">${t.role === "assistant" ? "G" : "U"}</div>
      <div class="bubble context-turn"><div class="bubble-head">${who} <span class="muted">(context, not trained)</span>${t.status ? ` · <span class="tag-pill">${esc(t.status)}</span>` : ""}
        <span class="spacer"></span>${editing ? "" : `<button class="link-btn" data-act="edit-ctx" data-ctx="${idx}" title="Edit this text in every step that shares it">Edit</button>`}</div>
      ${editing ? `<textarea id="ctx-editor" rows="3">${esc(ed.text)}</textarea>
        <div class="editor-actions"><span class="state muted">Updates every step of this conversation that shares this text. A rebuild replaces text the agent derives.</span>
          <button class="btn small ghost" data-act="cancel-edit">Cancel</button><button class="btn small primary" data-act="save-ctx">Save</button></div>`
        : `<div class="bubble-text">${esc(t.text)}</div>`}</div></div>`;
  }).join("");
}

function convThreadHtml(c, steps) {
  if (steps.some(e => e.analytics)) return '<div class="card"><div class="card-body thread">' + steps.map((e, i) => stepUserBubble(e, c, "Reviewed question") + evidenceHtml(e) + stepHtml(e, i + 1)).join("") + '</div></div>';
  const ed = S.editing;
  const editingQ = ed?.kind === "convq" && ed.key === c.key;
  const usesQ = steps.filter((e) => e.prompts.some((p) => p.value === c.question) || e.turns.some((t) => t.text === c.question)).length;
  const texts = (S.ctxTexts = []);
  const parts = [`<div class="turn"><div class="avatar user">U</div><div class="bubble final-user">
    <div class="bubble-head">User · question<span class="spacer"></span>${editingQ ? "" : '<button class="link-btn" data-act="edit-convq">Edit (q)</button>'}</div>
    ${editingQ ? `<textarea id="convq-editor" rows="3">${esc(ed.text)}</textarea>
      <div class="editor-actions"><span class="state muted">Updates this question in the ${plural(usesQ, "step")} that use it, including earlier-turn context.</span>
        <button class="btn small ghost" data-act="cancel-edit">Cancel</button><button class="btn small primary" data-act="save-convq">Save question</button></div>`
      : `<div class="bubble-text">${esc(c.question) || '<span class="muted">(empty question)</span>'}</div>`}</div></div>`];
  // Read as a chat: a user bubble appears only when the message changes. Each
  // alternative (retry, other analyst request, follow-up) is one boxed branch.
  let section = "main";
  let branch = null;
  let box = null;
  let mainUser = norm(c.question);
  let lastUser = mainUser;
  let lastContext = "";
  let plan = null;
  let nextPlaced = false;
  const closeBox = () => { if (box) parts.push(`<div class="branch">${box.join("")}</div>`); box = null; };
  const runDivider = (request) => {
    const op = (plan || steps.find((x) => x.schema === "PlanDraft"))?.tags.problem_id || c.tagged.tags.problem_id;
    return `<div class="run-divider"><span>⚙ GraphMine runs ${op ? `<code>${esc(op)}</code>` : "the plan"}${c.lineage ? ` on ${esc(c.lineage)}` : ""}; the analyst gets the computed result${request ? ` and the request “${esc(request)}”` : ""}</span></div>`;
  };
  const placeNext = () => { if (!nextPlaced) { nextPlaced = true; parts.push(nextStepHtml(c, plan, runDivider)); } };
  steps.forEach((e, i) => {
    // The main path ends before the alternatives: say what comes next there.
    if (e._phase >= 4 && !nextPlaced) { closeBox(); placeNext(); }
    if (e._section !== section) {
      closeBox();
      section = e._section;
      branch = null;
      const [title, desc] = SECTION_INFO[section] || [];
      if (title) parts.push(`<div class="thread-section"><div class="ts-title">${esc(title)}</div><div class="ts-desc">${esc(desc)}</div></div>`);
      if (section === "main") lastUser = mainUser;
    }
    const inBranch = section !== "main";
    if (inBranch && e._branch !== branch) {
      closeBox();
      branch = e._branch;
      box = [];
      // A retry repeats the main question; analyst requests and follow-ups are new messages.
      lastUser = section === "recovery" ? mainUser : "";
    }
    const out = inBranch ? box : parts;
    if (section === "main" && e.schema === "PlanDraft") plan = e;
    const ctx = e.turns.map((t) => `${t.role}:${t.text}`).join("\n");
    if (e.turns.length && ctx !== lastContext) {
      // Context shared by several branches sits above their boxes.
      (inBranch && !box.length ? parts : out).push(contextTurnsHtml(e, c, texts));
      lastContext = ctx;
    }
    const msg = norm(userMessage(e));
    const editingPrompt = ed?.kind === "prompts" && ed.id === e.id;
    if (e._phase === 3) {
      // The main answer's request is not typed by the user: the agent sends the
      // objective from Understanding. Show it on the run divider instead.
      out.push(runDivider(msg !== mainUser ? userMessage(e) : ""));
      if (editingPrompt) out.push(stepUserBubble(e, c, "request to the analyst"));
    } else if (editingPrompt || msg !== lastUser) {
      const label = e._phase === 1 ? "reply to the clarification question" : section === "followup" ? "follow-up message"
        : section === "analyst" ? "request to the analyst" : "message for this step";
      out.push(stepUserBubble(e, c, label));
      lastUser = msg;
      if (section === "main") mainUser = msg;
    }
    out.push(stepHtml(e, i + 1));
  });
  closeBox();
  placeNext();
  return `<div class="card"><div class="card-head">Conversation
      <span class="muted" style="font-weight:400">${plural(steps.length, "step")}, each a separate training target</span><span class="spacer"></span>
      <span class="seg"><button data-omode="tree" class="${S.outputMode === "tree" ? "on" : ""}">Tree</button><button data-omode="pretty" class="${S.outputMode === "pretty" ? "on" : ""}">JSON</button></span></div>
    <div class="card-body thread">${parts.join("")}</div></div>`;
}

// ---------- the next step of a conversation, written in place
// What production would ask for next, from the conversation's progress. When the
// conversation was built, the card shows that step's real model input (and, for
// the analyst, the computed facts), so the output can be written against it.
const NEXT_SCHEMA = { needs_understanding: "RouteDecision", needs_planning: "PlanDraft", needs_answer: "GroundedNarrative", waiting_reply: "RouteDecision" };
function derivedClarification(output) {
  if ((output?.ambiguity || []).length) return output.ambiguity.join(" ");
  if ((output?.missing_information || []).length) return "I need one more detail: " + output.missing_information.join("; ");
  return output?.explanation || "";
}
function nextStepHtml(c, plan, runDivider) {
  if (!isAdmin() || !S.showLegacy) return "";
  if (c.live.some((e) => e.capture)) {
    const end = { waiting_reply: "GraphMine asked the person for more information here; their reply, if any, is the next question.",
      refused: "GraphMine could not compute this request, so the question ends with this step." }[c.progress];
    return end ? `<div class="next-step done"><span class="muted">${esc(end)}</span></div>` : "";
  }
  if (c.progress === "complete") {
    return c.live.some((e) => e._section === "followup") ? ""
      : `<div class="next-step done"><span class="muted">Complete. A follow-up message would continue it as an alternative branch.</span> <button class="btn small" data-act="add-to-conv">+ Add follow-up</button></div>`;
  }
  if (c.progress === "refused") return `<div class="next-step done"><span class="muted">The agent refuses here, so the conversation ends with this step.</span></div>`;
  const ctx = S.convContext.get(c.key);
  const sum = S.conversations[c.key];
  const fresh = sum?.built && sum?.fresh;
  if (c.progress === "ready_to_run") return '<p class="muted">Run the plan in GraphMine and import its captured answer.</p>';
  const schema = NEXT_SCHEMA[c.progress];
  if (!schema) return "";
  const ed = S.editing?.kind === "next" && S.editing.key === c.key ? S.editing : null;
  const input = fresh ? (ctx?.next || []).find((n) => n.branch === "main" && n.schema === schema && n.messages) : null;
  const facts = schema === "GroundedNarrative" && fresh ? ctx?.facts || [] : [];
  const reply = c.progress === "waiting_reply";
  const ask = reply ? c.live.filter((e) => e._section === "main" && e.schema === "RouteDecision").pop() : null;
  const intro = reply
    ? `GraphMine asked: <i>“${esc(derivedClarification(ask?.output) || "…")}”</i> Write the user's reply, then the Understanding of that reply.`
    : schema === "GroundedNarrative" ? (facts.length ? `Cite the computed facts below by id (fact_ids, and fact_ids on each statement).` : `Build the conversation to see the computed facts this answer must cite.`)
      : input ? "The model input is below; write the expected output against it." : sum?.replayable ? "Rebuild the conversation to see this step's model input." : "";
  return `${schema === "GroundedNarrative" ? runDivider("") : ""}<div class="next-step" id="next-step">
    <div class="ns-head"><b>Next: ${reply ? "the user's reply" : esc(STAGE_LABEL[schema])}</b> ${stageChip(schema)}<span class="muted">${intro}</span></div>
    ${facts.length ? `<details class="ns-facts" open><summary>${plural(facts.length, "computed fact")}</summary><ul class="fact-list">${facts.map((f) => `<li><code>${esc(f.id)}</code><span>${esc(f.statement || J.stringify(f.value))}</span></li>`).join("")}</ul></details>` : ""}
    ${input ? `<details class="ns-input"><summary>Model input (${(input.messages.at(-1).content.length).toLocaleString()} chars)</summary><div class="json-tree" data-next-input></div></details>` : ""}
    ${ed ? `${reply ? `<label class="block">User · reply<textarea id="next-reply" rows="2">${esc(ed.reply || "")}</textarea></label>` : ""}
      <div class="label-row"><span>${esc(STAGE_LABEL[schema])} · expected output (JSON)</span><button class="link-btn" data-act="next-template">Load template</button></div>
      <textarea class="json-edit" id="next-editor" spellcheck="false">${esc(ed.text)}</textarea>
      <div class="editor-actions"><span class="state" id="next-state"></span>
        <button class="btn small ghost" data-act="cancel-edit">Cancel</button><button class="btn small primary" data-act="save-next">Save step</button></div>
      <div id="next-issues" class="issues"></div>`
    : `<button class="btn small primary" data-act="write-next">Write ${reply ? "the reply" : esc(STAGE_LABEL[schema])}</button>`}
  </div>`;
}
function initNextEditor() {
  const c = currentConv();
  const ctx = S.convContext.get(c?.key);
  const host = $("[data-next-input]");
  const schema = NEXT_SCHEMA[c?.progress];
  const input = (ctx?.next || []).find((n) => n.branch === "main" && n.schema === schema && n.messages);
  if (host && input) host.closest("details").addEventListener("toggle", () => {
    if (!host.innerHTML) { try { host.innerHTML = jsonTree(J.parse(input.messages.at(-1).content)); } catch { host.textContent = input.messages.at(-1).content; } }
  }, { once: true });
  const ta = $("#next-editor");
  if (!ta) return;
  const check = debounce(async () => {
    const ed = S.editing;
    if (ed?.kind !== "next") return;
    let output;
    try { output = J.parse(ta.value); } catch (err) { $("#next-state").innerHTML = `<span class="ic critical">✕</span> Invalid JSON: ${esc(err.message)}`; return; }
    try {
      const { issues } = await api("/api/validate", { schema: ed.schema, output, prompts: [{ value: c.question }], tags: c.tagged.tags });
      const shown = issues.filter((i) => i.field !== "context" && i.field !== "split" && i.field !== "prompts");
      ed.errors = shown.some((i) => i.level === "error");
      $("#next-state").innerHTML = ed.errors ? '<span class="ic critical">✕</span> Fails validation' : `<span class="ic good">✓</span> Valid ${esc(ed.schema)}`;
      $("#next-issues").innerHTML = issuesHtml(shown);
    } catch (err) { fail(err); }
  }, 350);
  ta.addEventListener("input", () => { S.editing.text = ta.value; check(); });
  $("#next-reply")?.addEventListener("input", (ev) => { S.editing.reply = ev.target.value; });
  if (ta.value.trim()) check();
}
// The new step's message and earlier turns follow the path it continues.
async function saveNextStep() {
  const ed = S.editing;
  const c = S.convs.get(ed.key);
  let output;
  try { output = J.parse($("#next-editor").value); } catch { return toast("The output is not valid JSON", true); }
  if (ed.errors && !confirm("This output fails validation. Save it anyway?")) return;
  const main = c.live.filter((e) => e._section === "main");
  const replyStep = main.find((e) => e._phase === 1);
  let message = replyStep ? userMessage(replyStep) : c.question;
  let turns = replyStep ? replyStep.turns : [];
  if (ed.reply !== undefined) {
    const reply = ($("#next-reply")?.value || "").trim();
    if (!reply) return toast("Write the user's reply", true);
    const ask = main.filter((e) => e.schema === "RouteDecision").pop();
    message = reply;
    turns = [{ role: "user", text: c.question, status: null, payload: null },
      { role: "assistant", text: derivedClarification(ask?.output), status: "needs_information", payload: null }];
  }
  const step = ed.schema === "GroundedNarrative"
    ? { adapter: "analyst", schema: ed.schema, turns: [], output,
      prompt_fields: [{ path: "answer.question", label: "Original user question", value: message }, { path: "user_message", label: "Request to the analyst", value: message }] }
    : { adapter: "planner", schema: ed.schema, turns, output, prompt_fields: [{ path: "message", label: "User question", value: message }] };
  try {
    const r = await api("/api/create-conversation", { group: c.key, steps: [{ ...step, split: c.split, tags: Object.fromEntries(Object.entries(c.tagged.tags).filter(([, v]) => v)) }] });
    r.examples.forEach(applyExample);
    applyIssues(r.issues);
    applyConversations(r.conversations);
    S.editing = null;
    refreshAll();
    renderDetail();
    toast(`${STAGE_LABEL[ed.schema]} saved`);
    autoBuild(c.key);
  } catch (err) { fail(err); }
}

// JSON tree & highlighting
function jsonLeaf(v) {
  if (v === null) return '<span class="jz">null</span>';
  if (typeof v === "string") return `<span class="js">${esc(J.stringify(v))}</span>`;
  if (typeof v === "number") return `<span class="jn">${v}</span>`;
  if (typeof v === "boolean") return `<span class="jb">${v}</span>`;
  return esc(String(v));
}
function jsonTree(v, key = null, depth = 0) {
  const k = key !== null ? `<span class="jk">${esc(J.stringify(key))}</span><span class="jp">: </span>` : "";
  if (v && typeof v === "object") {
    const isArr = Array.isArray(v);
    const entries = isArr ? v.map((x, i) => [i, x]) : Object.entries(v);
    const [o, c] = isArr ? ["[", "]"] : ["{", "}"];
    if (!entries.length) return `<div class="jt-leaf">${k}<span class="jp">${o}${c}</span></div>`;
    const sum = isArr ? plural(entries.length, "item") : plural(entries.length, "key");
    return `<details${depth < 2 ? " open" : ""}><summary>${k}<span class="jp">${o}</span> <span class="jsum">${sum}</span></summary>
      <div class="jt-children">${entries.map(([ck, cv]) => jsonTree(cv, isArr ? null : ck, depth + 1)).join("")}</div><span class="jp">${c}</span></details>`;
  }
  return `<div class="jt-leaf">${k}${jsonLeaf(v)}</div>`;
}
function highlightJson(v) {
  const s = esc(J.stringify(v, null, 2));
  return s.replace(/(&quot;(?:\\.|[^&\\]|&(?!quot;))*?&quot;)(\s*:)?|\b(true|false)\b|\bnull\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g, (m, str, colon, bool) => {
    if (str) return colon ? `<span class="jk">${str}</span>${colon}` : `<span class="js">${str}</span>`;
    if (bool) return `<span class="jb">${m}</span>`;
    if (m === "null") return `<span class="jz">${m}</span>`;
    return `<span class="jn">${m}</span>`;
  });
}

// ---------- context tab
async function loadContext(e, body) {
  body.innerHTML = '<div class="muted">Loading model context…</div>';
  try {
    let ctx = S.contextCache.get(e.id);
    if (!ctx) { ctx = await api(`/api/context?id=${encodeURIComponent(e.id)}`); S.contextCache.set(e.id, ctx); }
    if (S.currentId !== e.id || S.tab !== "context") return;
    body.innerHTML = contextHtml(ctx, e);
  } catch (err) { body.innerHTML = `<div class="issue"><span class="ic critical">✕</span><div>${esc(err.message)}</div></div>`; }
}
function kvHtml(pairs) {
  const rows = pairs.filter(([, v]) => v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && !v.length) && !(typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length));
  if (!rows.length) return "";
  return `<dl class="kv">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${typeof v === "object" ? `<code>${esc(J.stringify(v))}</code>` : esc(String(v))}</dd>`).join("")}</dl>`;
}
function contextHtml(ctx, e) {
  if (!ctx.available) {
    return `<div class="callout">Written here, so its model input comes from replaying the conversation through the agent. ${ctx.replayable
      ? "Build the conversation (Model inputs, in the conversation view) to see it." : "Choose a graph and domain for the conversation, then build it."}
      Until then it exports to <code>needs-context.jsonl</code>.</div>`;
  }
  const p = ctx.payload || {};
  const parts = [];
  if (ctx.captured) {
    parts.push(`<div class="callout">Model input from replaying the conversation through the agent${ctx.built_at ? `, built ${esc(new Date(ctx.built_at).toLocaleString())}` : ""}.
      ${ctx.fresh ? "It is current, so this step exports as a training row." : "<b>Out of date:</b> the conversation changed after that build; rebuild it before exporting."}</div>`);
    if ((ctx.history || []).length) {
      parts.push(`<div class="card"><div class="card-head">Conversation history the model sees <span class="muted" style="font-weight:400">${ctx.history.length} message${ctx.history.length > 1 ? "s" : ""}</span></div>
        <div class="card-body thread">${ctx.history.map(turnBubble).join("")}</div></div>`);
    }
  }
  if (ctx.source_id && ctx.source_id !== e.id) parts.push(`<div class="callout">Context inherited from <button class="link-btn" data-goto="${esc(ctx.source_id)}">${esc(ctx.source_id)}</button>.</div>`);
  parts.push(`<div class="card"><div class="card-head">Task given to Qwen</div><div class="card-body">${esc(p.task || "—")}</div></div>`);
  const gm = p.graph_metadata || {};
  const graphPairs = [["Graph", gm.name], ["Vertices", gm.vertex_count], ["Edges", gm.edge_count], ["Directed", gm.directed], ["Weighted", gm.has_weights], ["Timestamps", gm.has_timestamps], ["Density", gm.density]];
  const planPairs = [
    ["Domain", p.domain?.name], ["Selected problem", p.selected_problem && `${p.selected_problem.topic_id} → ${p.selected_problem.problem_id}`],
    ["Objective", p.application_intent?.objective], ["Filters", p.application_intent?.filters], ["Supplied parameters", p.supplied_parameters],
    ["Requested outputs", p.requested_optional_outputs], ["Requested backend", p.requested_backend], ["Previous question", p.previous_question],
    ["Previous problem", p.previous_problem], ["Pending request", p.pending_request], ["Active constraints", p.active_constraints],
    ["Files", (p.available_files || []).map((f) => `${f.role}: ${f.name}`)],
  ];
  const kv1 = kvHtml(planPairs), kv2 = kvHtml(graphPairs);
  if (kv1 || kv2) parts.push(`<div class="card"><div class="card-head">Planner inputs</div><div class="card-body">${kv1}${kv2 ? `<div style="height:8px"></div>${kv2}` : ""}</div></div>`);
  const ans = p.answer;
  if (ans) {
    const facts = (ans.facts || []).map((f) => `<li><code>${esc(f.id || "")}</code><span>${esc(f.statement || J.stringify(f))}</span></li>`).join("");
    parts.push(`<div class="card"><div class="card-head">Computed facts the analyst may cite <span class="muted" style="font-weight:400">${(ans.facts || []).length}</span></div>
      <div class="card-body"><ul class="fact-list">${facts || "<li>—</li>"}</ul>
      ${(ans.limitations || []).length ? `<div class="prompt-label" style="margin-top:10px">Limitations</div><ul>${ans.limitations.map((l) => `<li>${esc(typeof l === "string" ? l : J.stringify(l))}</li>`).join("")}</ul>` : ""}</div></div>`);
    const ds = p.analysis_context?.datasets || {};
    if (Object.keys(ds).length) parts.push(`<div class="card"><div class="card-head">Chart datasets</div><div class="card-body">${kvHtml(Object.entries(ds).map(([k, v]) => [k, Object.keys(v.columns || {}).join(", ")]))}</div></div>`);
  }
  parts.push(`<details class="card"><summary class="card-head" style="cursor:pointer">System prompt <span class="muted" style="font-weight:400">${(ctx.system || "").length.toLocaleString()} chars</span></summary>
    <div class="card-body"><pre class="json-pretty">${esc(ctx.system || "")}</pre></div></details>`);
  parts.push(`<details class="card" id="raw-payload"><summary class="card-head" style="cursor:pointer">Full user payload <span class="muted" style="font-weight:400">${(ctx.user_chars || 0).toLocaleString()} chars</span></summary>
    <div class="card-body"><div class="json-tree" id="raw-payload-tree"></div></div></details>`);
  setTimeout(() => {
    const d = $("#raw-payload");
    d?.addEventListener("toggle", () => { const t = $("#raw-payload-tree"); if (d.open && !t.innerHTML) t.innerHTML = jsonTree(p); }, { once: false });
  });
  return parts.join("");
}

// ---------- diff tab
function lineDiff(a, b) {
  const n = a.length, m = b.length;
  if (n * m > 4e6) return [...a.map((l) => ["del", l]), ...b.map((l) => ["add", l])];
  const dp = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) { out.push(["same", a[i]]); i++; j++; } else if (dp[i + 1][j] >= dp[i][j + 1]) out.push(["del", a[i++]]); else out.push(["add", b[j++]]);
  }
  while (i < n) out.push(["del", a[i++]]);
  while (j < m) out.push(["add", b[j++]]);
  return out;
}
function diffHtml(before, after) {
  const ops = lineDiff(before.split("\n"), after.split("\n"));
  const keep = new Set();
  ops.forEach(([t], i) => { if (t !== "same") for (let k = i - 3; k <= i + 3; k++) keep.add(k); });
  let html = "", skipped = 0;
  ops.forEach(([t, l], i) => {
    if (t === "same" && !keep.has(i)) { skipped++; return; }
    if (skipped) { html += `<div class="gap">… ${skipped} unchanged line${skipped > 1 ? "s" : ""}</div>`; skipped = 0; }
    html += `<div class="${t}">${esc(l)}</div>`;
  });
  if (skipped) html += `<div class="gap">… ${skipped} unchanged line${skipped > 1 ? "s" : ""}</div>`;
  return `<div class="diff">${html || '<div class="gap">No differences</div>'}</div>`;
}
async function loadDiff(e, body) {
  body.innerHTML = '<div class="muted">Loading original…</div>';
  try {
    const { original } = await api(`/api/original?id=${encodeURIComponent(e.id)}`);
    if (S.currentId !== e.id || S.tab !== "diff") return;
    if (!original) { body.innerHTML = '<div class="muted">No original to compare with.</div>'; return; }
    const parts = [];
    const op = Object.fromEntries(original.prompts.map((p) => [p.path, p.value]));
    for (const p of e.prompts) if (op[p.path] !== p.value) parts.push(`<div class="card"><div class="card-head">${esc(p.label)}</div><div class="card-body">${diffHtml(wrapText(op[p.path] || ""), wrapText(p.value))}</div></div>`);
    const tb = original.turns.map((t) => `${t.role}${t.status ? ` [${t.status}]` : ""}: ${t.text}`).join("\n");
    const ta = e.turns.map((t) => `${t.role}${t.status ? ` [${t.status}]` : ""}: ${t.text}`).join("\n");
    if (tb !== ta) parts.push(`<div class="card"><div class="card-head">Earlier turns</div><div class="card-body">${diffHtml(tb, ta)}</div></div>`);
    if (J.stringify(original.output) !== J.stringify(e.output)) parts.push(`<div class="card"><div class="card-head">Expected output</div><div class="card-body">${diffHtml(J.stringify(isPlan(e) ? e.original_workflow_plan : original.output, null, 2), J.stringify(humanOutput(e), null, 2))}</div></div>`);
    if (original.split !== e.split) parts.push(`<div class="card"><div class="card-head">Split</div><div class="card-body">${esc(original.split)} → <b>${esc(e.split)}</b></div></div>`);
    body.innerHTML = parts.join("") || '<div class="muted">Content is identical to the original; only tags, review, labels or notes changed.</div>';
  } catch (err) { fail(err); }
}
const wrapText = (s) => String(s).replace(/([.?!])\s+/g, "$1\n");

// ---------- history tab
async function loadHistory(e, body) {
  body.innerHTML = '<div class="muted">Loading history…</div>';
  try {
    const { history } = await api(`/api/history?id=${encodeURIComponent(e.id)}`);
    if (S.currentId !== e.id || S.tab !== "history") return;
    if (!history.length) { body.innerHTML = '<div class="muted">No edits yet. This example is identical to the source dataset.</div>'; return; }
    body.innerHTML = `<ul class="history-list" style="padding:0;margin:0">${history.slice().reverse().map((h) => {
      const st = h.state || {};
      const keys = Object.keys(st).filter((k) => k !== "updated_at" && k !== "updated_by");
      const summary = h.state === null ? "returned to original / discarded"
        : keys.map((k) => k === "review" ? `review → ${st.review}` : k === "deleted" ? (st.deleted ? "deleted" : "restored") : k === "tags" ? `tags → ${Object.entries(st.tags).map(([a, b]) => `${a.replace("_id", "")}=${b}`).join(", ")}` : k).join(" · ");
      return `<li><span class="muted">${esc(new Date(h.ts).toLocaleString())}</span><span>${esc(h.op)}${h.by ? ` · ${esc(h.by)}` : ""}</span><span>${esc(summary)}</span></li>`;
    }).join("")}</ul>`;
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ editing
// kind: "output" | "prompts" | "turns" edit one row (S.editing.id); "convq" edits the
// opening question of the current conversation in every step that uses it.
function startEdit(kind, id = S.currentId, extra = null) {
  if (!canEditTargets()) return toast("Editor access is required to correct targets", true);
  const e = S.byId.get(id);
  if (!e) return;
  const same = S.editing && S.editing.kind === kind && (kind === "convq" || kind === "ctx" ? S.editing.key === convKeyOf(e) && S.editing.old === extra : S.editing.id === id);
  if (S.editing && !same && !confirm("Discard unsaved edits?")) return;
  if (S.tab !== "conversation") S.tab = "conversation";
  if (kind === "output") {
    const plan = e.schema === "AnalyticsRoute" ? turnPlanRow(e) : null;
    S.editing = {kind, id, text: J.stringify(humanOutput(e), null, 2), status: e.output?.status, message: e.output?.message,
      versions: targetVersions(e), relatedVersions: plan ? {[plan.id]: targetVersions(plan)} : {}};
  }
  if (kind === "prompts") S.editing = { kind, id, draft: Object.fromEntries(e.prompts.map((p) => [p.path, p.value])) };
  if (kind === "ctx") S.editing = { kind, key: convKeyOf(e), old: extra, text: extra };
  if (kind === "convq") S.editing = { kind, key: convKeyOf(e), text: S.convs.get(convKeyOf(e)).question };
  renderDetail();
  const el = kind === "prompts" ? $(`[data-ustep="${CSS.escape(id)}"] [data-prompt]`) || $("[data-prompt]")
    : kind === "output" ? $("#output-editor") : kind === "convq" ? $("#convq-editor") : $("#ctx-editor");
  if (el) {
    el.focus();
    if (kind !== "output") el.setSelectionRange(el.value.length, el.value.length);
    if (S.mode === "conv") el.scrollIntoView({ block: "nearest" });
  }
}
function cancelEdit() { closeProblemPicker(false); S.editing = null; renderDetail(); }
function syncDrafts() {
  const ed = S.editing;
  if (!ed) return;
  if (ed.kind === "prompts") $$("[data-prompt]").forEach((t) => (ed.draft[t.dataset.prompt] = t.value));
  if (ed.kind === "ctx" && $("#ctx-editor")) ed.text = $("#ctx-editor").value;
  if (ed.kind === "next" && $("#next-editor")) { ed.text = $("#next-editor").value; if ($("#next-reply")) ed.reply = $("#next-reply").value; }
  if (ed.kind === "output" && $("#output-editor")) ed.text = $("#output-editor").value;
  if (ed.kind === "convq" && $("#convq-editor")) ed.text = $("#convq-editor").value;
}

const validateDraft = debounce(async (id, output, schema) => {
  const ed = S.editing;
  if (ed?.kind !== "output" || ed.id !== id) return;
  const signature = value => J.stringify([correctionPatch(ed, value), Boolean(ed.applyRoutePlan)]);
  const requested = signature(output);
  try {
    const { issues } = await api("/api/validate", { id, ...correctionPatch(ed, output), schema });
    let linkedPlan = null;
    if (ed.applyRoutePlan && schema === "AnalyticsRoute") {
      try {
        linkedPlan = await routePlanCorrection(ed, output);
        const checked = await api("/api/validate", {id: linkedPlan.id, workflow_plan: linkedPlan.plan});
        issues.push(...checked.issues.filter(issue => issue.field !== "stale").map(issue => ({...issue, message: `Plan: ${issue.message}`})));
      } catch (error) { issues.push({level: "error", field: "output", message: error.message}); }
    }
    if (S.editing !== ed || requested !== signature(J.parse(ed.text))) return;
    ed.relatedPlan = linkedPlan;
    ed.issues = issues.filter(i => i.field !== "stale");
    renderRoutePlanCorrection(linkedPlan);
    $("#editor-issues").innerHTML = issuesHtml(ed.issues.filter((i) => i.field !== "split" && i.field !== "context"));
    markPlanReferenceIssues(ed.issues);
    updateEditorState();
  } catch (err) {
    if (S.editing !== ed) return;
    ed.issues = [{level: "error", field: "output", message: err.message}];
    $("#editor-issues").innerHTML = issuesHtml(ed.issues); updateEditorState();
  }
}, 350);

function updateEditorState() {
  const st = $("#editor-state");
  if (!st) return;
  const ed = S.editing;
  if (ed.parseError) st.innerHTML = `<span class="ic critical">✕</span> Invalid JSON: ${esc(ed.parseError)}`;
  else if (ed.issues?.some((i) => i.level === "error")) st.innerHTML = `<span class="ic critical">✕</span> Valid JSON, but fails validation`;
  else if (ed.issues) st.innerHTML = `<span class="ic good">✓</span> Valid ${esc(S.byId.get(ed.id)?.schema || "")}`;
  else st.innerHTML = '<span class="muted">Checking…</span>';
  $("#save-output").disabled = !!ed.conflict || !!ed.parseError || !ed.issues || ed.issues.some(i => i.level === "error");
}

function initOutputEditor() {
  const ta = $("#output-editor");
  if (!ta) return;
  const e = S.byId.get(S.editing.id);
  const onInput = () => {
    S.editing.text = ta.value;
    try {
      const obj = J.parse(ta.value);
      S.editing.parseError = null;
      S.editing.issues = null;
      if (document.activeElement === ta && isPlan(e) && S.editing.contract) renderStructuredPlan();
      const picker = $("#route-problem");
      if (picker) { picker.value = (obj?.problems || obj?.operations || [])[0] || ""; picker.innerHTML = pickerButtonLabel(picker.value); }
      const actions = $(`[data-expected-actions="${CSS.escape(e.id)}"]`);
      if (actions) actions.innerHTML = expectedActionsHtml(e);
      validateDraft(e.id, obj, e.schema);
    } catch (err) {
      S.editing.parseError = err.message.replace(/^JSON\.parse: /, "");
      S.editing.issues = null;
    }
    updateEditorState();
  };
  ta.addEventListener("input", onInput);
  ta.addEventListener("keydown", (ev) => {
    if (ev.key === "Tab") {
      ev.preventDefault();
      const s = ta.selectionStart;
      ta.setRangeText("  ", s, ta.selectionEnd, "end");
      onInput();
    }
  });
  initCorrectionEditor(e);
  ta.style.height = Math.min(Math.max(260, ta.scrollHeight + 4), innerHeight * 0.65) + "px";
  onInput();
}

async function saveOutput() {
  const ed = S.editing;
  if (!ed || ed.conflict) return;
  let obj;
  try { obj = J.parse(ed.text); } catch { return toast("Fix the JSON first", true); }
  if (!ed.issues || ed.issues.some(i => i.level === "error")) return toast("Fix validation errors before saving", true);
  const before = S.byId.get(ed.id);
  const oldAsk = before?.schema === "RouteDecision" && before._phase === 0 && asksForInfo(before.output) ? derivedClarification(before.output) : null;
  if (ed.applyRoutePlan && before?.schema === "AnalyticsRoute") {
    if (ed.relatedPlan) {
      try {
        const r = await api("/api/update-many", {patches: [{id: ed.id, patch: correctionPatch(ed, obj), ...ed.versions},
          {id: ed.relatedPlan.id, patch: {workflow_plan: ed.relatedPlan.plan, edit_source: "manual"}, ...ed.relatedPlan.versions}]});
        r.examples.forEach(applyExample); applyIssues(r.issues); refreshAll();
      } catch (err) { editorSaveError(err, ed); return; }
    } else return toast("No calculation in this turn", true);
  } else if (!(await update(ed.id, correctionPatch(ed, obj), "Output saved", ed))) return;
  S.editing = null;
  renderDetail();
  // The question GraphMine shows the user is derived from this output; keep the replies' copy in step.
  const newAsk = asksForInfo(obj) ? derivedClarification(obj) : null;
  if (oldAsk && newAsk && newAsk !== oldAsk) {
    const c = S.convs.get(convKeyOf(before));
    const replies = c.live.filter((e) => e._phase === 1 && e.turns.some((t) => t.role === "assistant" && t.text === oldAsk));
    if (replies.length) {
      try {
        const r = await api("/api/update-many", { patches: replies.map((e) => ({ id: e.id, patch: { turns: e.turns.map((t) => (t.role === "assistant" && t.text === oldAsk ? { ...t, text: newAsk } : t)) } })) });
        r.examples.forEach(applyExample);
        applyIssues(r.issues);
        applyConversations(r.conversations);
        refreshAll();
        renderDetail();
        toast(`Clarification question updated in ${plural(replies.length, "reply step")}`);
      } catch (err) { fail(err); }
    }
  }
}

async function savePrompts() {
  const draft = {};
  $$("[data-prompt]").forEach((t) => (draft[t.dataset.prompt] = t.value));
  if (!Object.values(draft).some((v) => v.trim())) return toast("The question cannot be empty", true);
  if (!(await update(S.editing.id, { prompts: draft }, "Question saved"))) return;
  S.editing = null;
  renderDetail();
}

// Replace one text everywhere this conversation uses it verbatim: prompt fields
// (planner message, analyst question/request) and earlier turns. Used for the
// opening question and for shared context such as GraphMine's earlier replies.
async function saveConvText(old, text) {
  const c = S.convs.get(S.editing?.key || S.convKey);
  if (!text.trim()) return toast("The text cannot be empty", true);
  if (text === old) { cancelEdit(); return; }
  const patches = [];
  for (const e of c.steps) {
    const patch = {};
    // Send every prompt field: the server replaces the whole prompt overlay.
    if (e.prompts.some((p) => p.value === old)) patch.prompts = Object.fromEntries(e.prompts.map((p) => [p.path, p.value === old ? text : p.value]));
    if (e.turns.some((t) => t.text === old)) patch.turns = e.turns.map((t) => (t.text === old ? { ...t, text } : t));
    if (Object.keys(patch).length) patches.push({ id: e.id, patch });
  }
  try {
    const r = await api("/api/update-many", { patches });
    r.examples.forEach(applyExample);
    applyIssues(r.issues);
    applyConversations(r.conversations);
    S.editing = null;
    refreshAll();
    renderDetail();
    const skipped = c.steps.length - patches.length;
    toast(`Updated in ${plural(patches.length, "step")}${skipped ? ` · ${skipped} with different wording left unchanged` : ""}`);
    autoBuild(c.key);
  } catch (err) { fail(err); }
}
const saveConvQuestion = () => saveConvText(S.convs.get(S.editing.key).question, $("#convq-editor").value);

// ------------------------------------------------------------------ mutations
function applyExample(ex) {
  prepare(ex);
  const i = S.examples.findIndex((x) => x.id === ex.id);
  if (i >= 0) S.examples[i] = ex; else S.examples.push(ex);
  S.byId.set(ex.id, ex);
  S.contextCache.delete(ex.id);
}
function applyIssues(map) {
  for (const [id, issues] of Object.entries(map || {})) {
    const e = S.byId.get(id);
    if (e) {
      e.issues = issues; e._issue = issueLevel(e); e.stale = issues.find(i => i.field === "stale")?.message;
      e.review = e.recorded_review === "rejected" ? "rejected" : e.stale ? "needs_fix" : e.recorded_review || e.review;
      e.review_status = rowReview(e);
    }
  }
}
// Server summaries arrive with every change; a stale summary means the cached build report is too.
function applyConversations(map) {
  for (const [group, summary] of Object.entries(map || {})) {
    S.conversations[group] = summary;
    if (!summary.fresh) S.convContext.delete(group);
  }
}
function refreshAll() {
  buildConvs();
  computeVisible();
  renderFacets();
  renderList(true);
  renderStatus();
  refreshLabelOptions();
  if (S.view === "coverage") renderCoverage();
  if (S.view === "changes") renderChanges();
}
const CONTENT_FIELDS = ["output", "prompts", "turns", "deleted"];
async function update(id, patch, msg, editor = null) {
  try {
    const r = await api("/api/update", {id, patch, ...(editor?.versions || {})});
    applyExample(r.example);
    applyIssues(r.issues);
    applyConversations(r.conversations);
    refreshAll();
    if (id === S.currentId || (S.mode === "conv" && convKeyOf(r.example) === S.convKey)) { syncDrafts(); renderDetail(); }
    if (msg) toast(msg);
    if (CONTENT_FIELDS.some((k) => k in patch)) autoBuild(convKeyOf(r.example));
    return r.example;
  } catch (err) { editorSaveError(err, editor); return null; }
}
async function bulk(patch, msg, ids = [...S.selected]) {
  if (!ids.length) return;
  try {
    const r = await api("/api/bulk", { ids, patch });
    r.examples.forEach(applyExample);
    applyIssues(r.issues);
    applyConversations(r.conversations);
    refreshAll();
    syncDrafts();
    renderDetail();
    toast(`${msg} · ${plural(ids.length, S.mode === "conv" ? "step" : "example")}`);
    if ("deleted" in patch) new Set(r.examples.map((e) => convKeyOf(e))).forEach(autoBuild);
  } catch (err) { fail(err); }
}
async function revert(ids, msg) {
  try {
    const r = await api("/api/revert", { ids });
    r.examples.forEach(applyExample);
    for (const id of r.removed || []) {
      S.examples = S.examples.filter((x) => x.id !== id);
      S.byId.delete(id);
      S.selected.delete(id);
      if (S.currentId === id) S.currentId = null;
    }
    applyIssues(r.issues);
    applyConversations(r.conversations);
    refreshAll();
    if (S.mode === "conv" && !S.currentId) {
      // The focused step was discarded: stay on what is left of the conversation.
      const c = currentConv();
      S.rowView = false;
      if (c) S.currentId = convSteps(c)[0].id; else S.convKey = null;
    }
    renderDetail();
    toast(msg);
    Object.keys(r.conversations || {}).forEach(autoBuild);
  } catch (err) { fail(err); }
}
// A duplicate keeps every step's model context (original steps become clones of their source).
async function duplicateConversation(group = S.convKey) {
  if (!group) return;
  try {
    const r = await api("/api/conversation/duplicate", { group });
    r.examples.forEach(applyExample);
    applyIssues(r.issues);
    applyConversations(r.conversations);
    S.facetSel = {};
    S.query = "";
    $("#search").value = "";
    refreshAll();
    selectConv(r.group, { scroll: true });
    toast(`Duplicated as a new conversation (${plural(r.examples.length, "step")}). Edit its question with q.`);
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ replay through the agent
// Building replays the conversation through GraphMine's agent: every step gets the
// exact model input production would send, and the next step's input is shown
// while you write it. GraphMine itself only runs when asked (run: true).
function replayable(group) { return !!S.conversations[group]?.replayable && !!S.conversations[group]?.settings; }
async function buildConversation(group, { run = false, quiet = false } = {}) {
  if (S.building) return;
  S.building = { group, run };
  if (S.convKey === group) renderDetail();
  try {
    const r = await api("/api/conversation/build", { group, run });
    r.examples.forEach(applyExample);
    applyIssues(r.issues);
    applyConversations({ ...r.conversations, [group]: r.summary });
    S.convContext.set(group, r.context);
    refreshAll();
    const errors = (r.context.events || []).filter((x) => x.level === "error");
    if (!quiet || errors.length) {
      toast(errors.length ? `${errors[0].stage}: ${errors[0].message}`
        : run ? `Built${r.context.runs ? ` · GraphMine ran ${plural(r.context.runs, "plan")}` : ""} in ${r.context.seconds} s` : "Model inputs updated", !!errors.length);
    }
  } catch (err) { fail(err); }
  finally {
    S.building = null;
    if (S.convKey === group) renderDetail();
  }
}
// Steps written here are rebuilt after each content change so their inputs stay current.
function autoBuild(group) {
  const c = S.convs.get(group);
  if (replayable(group) && c?.live.some((e) => e.kind === "new")) buildConversation(group, { quiet: true });
}
async function loadConversationContext(group) {
  if (S.convContext.has(group) || !S.conversations[group]?.built) return;
  try {
    const r = await api(`/api/conversation?group=${encodeURIComponent(group)}`);
    applyConversations({ [group]: r.summary });
    if (r.context) S.convContext.set(group, r.context);
    if (S.convKey === group) renderDetail();
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ selection & navigation
function select(id, { scroll = false, rowView = false } = {}) {
  if (S.mode === "conv") {
    const e = S.byId.get(id);
    if (e) selectConv(convKeyOf(e), { stepId: id, scroll, rowView, reveal: true });
    return;
  }
  if (S.editing && S.currentId !== id) {
    if (!confirm("Discard unsaved edits?")) return;
    S.editing = null;
  }
  S.currentId = id;
  S.tab = S.tab === "diff" || S.tab === "history" ? "conversation" : S.tab;
  try { history.replaceState(null, "", "#" + encodeURIComponent(id)); } catch { /* ignore */ }
  // make sure the row is rendered
  const idx = S.flatOrder.findIndex((x) => x.id === id);
  if (idx >= S.rendered) S.rendered = idx + PAGE;
  renderList(true);
  renderDetail();
  document.body.classList.add("detail-open");
  if (scroll) $(`.row[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest" });
}
// Open a conversation; stepId focuses one of its steps (reveal scrolls it into view).
function selectConv(key, { stepId = null, scroll = false, rowView = false, reveal = false } = {}) {
  const c = S.convs.get(key);
  if (!c) return;
  // Within one conversation an open editor survives focusing another step, unless
  // the single-step view replaces it.
  if (S.editing && (S.convKey !== key || (rowView && S.editing.id && S.editing.id !== stepId))) {
    if (!confirm("Discard unsaved edits?")) return;
    S.editing = null;
  }
  const steps = convSteps(c);
  S.convKey = key;
  S.currentId = stepId && c.steps.some((e) => e.id === stepId) ? stepId : (steps[0] || c.steps[0]).id;
  S.rowView = rowView;
  S.tab = S.tab === "diff" || S.tab === "history" ? "conversation" : S.tab;
  try { history.replaceState(null, "", "#c=" + encodeURIComponent(key)); } catch { /* ignore */ }
  const idx = S.convOrder.indexOf(key);
  if (idx >= S.rendered) S.rendered = idx + PAGE;
  renderList(true);
  renderDetail();
  document.body.classList.add("detail-open");
  if (scroll) $(`.row[data-conv="${CSS.escape(key)}"]`)?.scrollIntoView({ block: "nearest" });
  if (reveal && !rowView) $(`[data-step="${CSS.escape(S.currentId)}"]`)?.scrollIntoView({ block: "center" });
  else if (!reveal) $("#detail").scrollTop = 0;
}
// Focus a step inside the open conversation without re-rendering it.
function focusStep(id, scroll = false) {
  if (S.currentId === id) return;
  S.currentId = id;
  $$("#detail .step.focused").forEach((el) => el.classList.remove("focused"));
  const el = $(`#detail [data-step="${CSS.escape(id)}"]`);
  el?.classList.add("focused");
  if (scroll) el?.scrollIntoView({ block: "nearest" });
}
function move(delta) {
  if (S.mode === "conv") {
    const order = S.convOrder;
    if (!order.length) return;
    let i = order.indexOf(S.convKey);
    i = i < 0 ? 0 : Math.max(0, Math.min(order.length - 1, i + delta));
    if (order[i] !== S.convKey || S.rowView) selectConv(order[i], { scroll: true });
    return;
  }
  const order = S.flatOrder;
  if (!order.length) return;
  let i = order.findIndex((x) => x.id === S.currentId);
  i = i < 0 ? 0 : Math.max(0, Math.min(order.length - 1, i + delta));
  select(order[i].id, { scroll: true });
}
function moveStep(delta) {
  const c = currentConv();
  if (S.mode !== "conv" || !c) return;
  const steps = convSteps(c);
  let i = steps.findIndex((e) => e.id === S.currentId);
  i = Math.max(0, Math.min(steps.length - 1, i + delta));
  if (S.rowView) {
    if (S.editing) { if (!confirm("Discard unsaved edits?")) return; S.editing = null; }
    S.currentId = steps[i].id;
    renderDetail();
  } else focusStep(steps[i].id, true);
}
// Steps that conversation-wide tags, review and labels apply to.
function convLiveIds() {
  const c = currentConv();
  return c ? (c.live.length ? c.live : c.steps).map((e) => e.id) : [];
}
function backToConv() {
  // Every editor renders in the thread too, so an open edit survives going back.
  S.rowView = false;
  renderDetail();
  $(`[data-step="${CSS.escape(S.currentId)}"]`)?.scrollIntoView({ block: "center" });
}
function setMode(mode) {
  if (mode === S.mode) return;
  if (S.editing) { if (!confirm("Discard unsaved edits?")) return; S.editing = null; }
  S.mode = mode;
  store.set("mode", mode);
  S.rendered = 0;
  S.rowView = false;
  $$("#mode-seg button").forEach((b) => b.classList.toggle("on", b.dataset.mode === mode));
  refreshAll();
  const e = current();
  if (e) select(e.id, { scroll: true });
  else renderDetail();
}

// ------------------------------------------------------------------ coverage view
function bucket(n, max) {
  if (!n) return 0;
  if (max <= 1) return 4;
  return Math.max(1, Math.min(7, 1 + Math.floor(6 * Math.log(n) / Math.log(max))));
}
function renderCoverage() {
  const host = $("#coverage-view");
  const base = (S.coverageFiltered ? S.visible : S.examples).filter((e) => !e.deleted);
  const n = base.length;
  const train = base.filter((e) => e.split === "train").length;
  const val = n - train;
  const distinct = new Set(base.map((e) => norm(e._q))).size;
  const nConv = new Set(base.map((e) => convKeyOf(e))).size;
  const rev = Object.fromEntries(ROW_REVIEW_ORDER.map((r) => [r, base.filter((e) => rowReview(e) === r).length]));
  const reviewed = n - rev.unreviewed;
  const clarify = base.filter((e) => e._clarify).length;
  const multi = base.filter((e) => e.turns.length).length;
  const errs = base.filter((e) => e._issue === "error").length;
  const warns = base.filter((e) => e._issue === "warning").length;
  const changes = S.examples.filter((e) => e.kind !== "original" || e.deleted).length;
  const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);

  const tiles = `<div class="tiles">
    <div class="tile"><div class="t-label">Examples</div><div class="t-value">${n.toLocaleString()}</div><div class="t-sub">${train.toLocaleString()} train · ${val.toLocaleString()} validation</div>
      <div class="meter" aria-hidden="true"><span style="width:${pct(train, n)}%;background:var(--series-1)"></span><span style="width:${pct(val, n)}%;background:var(--series-2)"></span></div></div>
    <div class="tile"><div class="t-label">Conversations</div><div class="t-value">${nConv.toLocaleString()}</div><div class="t-sub">${distinct.toLocaleString()} distinct questions · ${nConv ? (n / nConv).toFixed(1) : 0} training rows per conversation</div></div>
    <div class="tile"><div class="t-label">Reviewed</div><div class="t-value">${pct(reviewed, n)}%</div><div class="t-sub">${rev.approved} approved · ${rev.corrected} corrected · ${rev.needs_fix} need fix · ${rev.rejected} rejected</div>
      <div class="meter" aria-hidden="true"><span style="width:${pct(rev.approved + rev.corrected, n)}%;background:var(--good)"></span><span style="width:${pct(rev.needs_fix, n)}%;background:var(--serious)"></span><span style="width:${pct(rev.rejected, n)}%;background:var(--critical)"></span></div></div>
    <div class="tile"><div class="t-label">Ask for more info</div><div class="t-value">${clarify.toLocaleString()}</div><div class="t-sub">${multi.toLocaleString()} multi-turn rows</div></div>
    <div class="tile"><div class="t-label">Validation</div><div class="t-value">${errs ? `<span class="ic critical" style="width:20px;height:20px;font-size:11px">✕</span> ${errs}` : `<span class="ic good" style="width:20px;height:20px;font-size:11px">✓</span> 0`}</div><div class="t-sub">${errs} with errors · ${warns} with warnings</div></div>
    <div class="tile"><div class="t-label">Pending changes</div><div class="t-value">${changes}</div><div class="t-sub">Written to a new version on export</div></div>
  </div>`;

  // heatmap: problems × stages
  const stagesPresent = STAGES.filter((s) => base.some((e) => e.schema === s));
  const counts = new Map();
  const splitCounts = new Map();
  for (const e of base) {
    const p = e.tags.topic_id || NONE;
    const k = p + "|" + e.schema;
    counts.set(k, (counts.get(k) || 0) + 1);
    const sc = splitCounts.get(k) || { train: 0, validation: 0 };
    sc[e.split] = (sc[e.split] || 0) + 1;
    splitCounts.set(k, sc);
  }
  const max = Math.max(1, ...counts.values());
  const cats = new Map();
  for (const p of S.topics.values()) {
    if (!cats.has(p.category)) cats.set(p.category, []);
    cats.get(p.category).push(p);
  }
  const extra = [...new Set(base.map((e) => e.tags.topic_id || NONE))].filter((p) => !S.topics.has(p));
  let rows = "";
  for (const [cat, ps] of [...cats.entries()].sort(([a], [b]) => a.localeCompare(b))) {
    rows += `<tr class="cat"><th colspan="${stagesPresent.length + 2}">${esc(categoryLabel(cat))}</th></tr>`;
    for (const p of ps.sort((a, b) => a.name.localeCompare(b.name))) rows += heatRow(p.id, p.name, false);
  }
  if (extra.length) {
    rows += `<tr class="cat"><th colspan="${stagesPresent.length + 2}">Untagged / outside catalog</th></tr>`;
    for (const p of extra) rows += heatRow(p, p === NONE ? "(untagged)" : p, false);
  }
  function heatRow(pid, name, unsupported) {
    let total = 0;
    const cells = stagesPresent.map((s) => {
      const c = counts.get(pid + "|" + s) || 0;
      total += c;
      const q = bucket(c, max);
      return `<td class="cell ${q ? "q" + q : "z"}" data-heat="${esc(pid)}|${s}">${c || "·"}</td>`;
    }).join("");
    return `<tr class="${unsupported ? "unsupported" : ""}"><th title="${unsupported ? "No validated backend: examples should be refusals" : ""}">${esc(name)}${unsupported ? " ⊘" : ""}</th>${cells}<td class="total">${total || ""}</td></tr>`;
  }
  const ramp = [1, 2, 3, 4, 5, 6, 7].map((q) => `<span class="sw q${q}"></span>`).join("");
  const heat = `<div class="cov-section"><h2>Topic × stage coverage</h2>
    <p class="desc">Rows are the ${S.topics.size} documentation topics. A topic groups related runnable problems; it has no execution contract. Click a cell to browse examples.</p>
    <div class="legend-ramp">fewer ${ramp} more (log scale) · <span class="sw" style="box-shadow:inset 0 0 0 1px var(--border)"></span> none</div>
    <table class="heat" style="margin-top:8px"><thead><tr><th></th>${stagesPresent.map((s) => `<th class="col" title="${esc(STAGE_HELP[s])}">${esc(STAGE_LABEL[s])}</th>`).join("")}<th class="col">Total</th></tr></thead>
    <tbody>${rows}</tbody></table></div>`;

  // implementations per problem
  const byOp = new Map();
  for (const e of base) {
    const op = e.tags.problem_id;
    if (!op) continue;
    if (!byOp.has(op)) byOp.set(op, new Map());
    const m = byOp.get(op);
    const b = e.tags.backend || NONE;
    m.set(b, (m.get(b) || 0) + 1);
  }
  const maxB = Math.max(1, ...[...byOp.values()].flatMap((m) => [...m.values()]));
  let bars = "";
  for (const op of [...byOp.keys()].sort()) {
    const m = byOp.get(op);
    const all = new Set([...backendsOf(op).map((b) => b.id), ...m.keys()]);
    bars += `<div class="bar-sub">${esc(op)}</div>`;
    for (const b of [...all].sort((x, y) => (m.get(y) || 0) - (m.get(x) || 0))) {
      const c = m.get(b) || 0;
      bars += `<div class="bar-row" data-impl="${esc(op)}|${esc(b)}"><span class="bl">${b === NONE ? '<span class="muted">auto / unknown</span>' : esc(b)}</span>
        <span class="bt"><span class="bf${c ? "" : " zero"}" style="width:${c ? Math.max(1, (100 * c) / maxB) : 0}%;display:block"></span></span><span class="bv">${c}</span></div>`;
    }
  }
  const impl = `<div class="cov-section"><h2>Implementations</h2><p class="desc">Examples per backend, including validated backends with no examples (0).</p><div class="barlist">${bars || '<span class="muted">No problem tags.</span>'}</div></div>`;

  // reused questions
  const qmap = new Map();
  for (const e of base) {
    const k = norm(e._q);
    if (!qmap.has(k)) qmap.set(k, { q: e._q, rows: 0, splits: new Set(), stages: new Set() });
    const r = qmap.get(k);
    r.rows++; r.splits.add(e.split); r.stages.add(e.schema);
  }
  const topQ = [...qmap.values()].sort((a, b) => b.rows - a.rows).slice(0, 15);
  const qtable = `<div class="cov-section"><h2>Most reused questions</h2><p class="desc">The same wording repeated across graphs and stages. Questions in both splits are marked; the held-out unit is the graph source.</p>
    <table class="plain"><thead><tr><th>Question</th><th class="num">Rows</th><th>Splits</th></tr></thead><tbody>
    ${topQ.map((r) => `<tr class="click" data-q="${esc(r.q)}"><td>${esc(r.q)}</td><td class="num">${r.rows}</td><td>${[...r.splits].sort().join(" + ")}${r.splits.size > 1 ? ' <span class="status-badge"><span class="ic info">i</span></span>' : ""}</td></tr>`).join("")}</tbody></table></div>`;

  // graph sources
  const lin = new Map();
  for (const e of base) {
    const k = e.lineage || "—";
    if (!lin.has(k)) lin.set(k, { rows: 0, splits: new Set() });
    lin.get(k).rows++; lin.get(k).splits.add(e.split);
  }
  const ltable = `<div class="cov-section"><h2>Graph sources</h2><table class="plain"><thead><tr><th>Source</th><th>Split</th><th class="num">Rows</th></tr></thead><tbody>
    ${[...lin.entries()].sort((a, b) => b[1].rows - a[1].rows).map(([k, v]) => `<tr class="click" data-lineage="${esc(k)}"><td>${esc(k)}</td><td>${[...v.splits].sort().join(" + ")}${v.splits.size > 1 ? ' <span class="status-badge"><span class="ic warning">!</span>mixed</span>' : ""}</td><td class="num">${v.rows}</td></tr>`).join("")}</tbody></table></div>`;

  host.innerHTML = `<div class="cov-head"><h1>Coverage</h1>
      <label class="toggle"><input type="checkbox" id="cov-filtered"${S.coverageFiltered ? " checked" : ""}> Only examples matching current filters (${S.visible.length.toLocaleString()})</label></div>
    ${tiles}<div class="cov-grid"><div>${heat}</div><div>${impl}${qtable}${ltable}</div></div>`;
}

// ------------------------------------------------------------------ changes view
async function renderChanges() {
  const host = $("#changes-view");
  try {
    const { changes } = await api(`/api/changes?show_legacy=${S.showLegacy ? 1 : 0}`);
    host.innerHTML = `<div class="cov-head"><h1>Changes</h1><span class="muted">${plural(changes.length, "changed example")} · saved in the workspace journal, written out on export</span>
      <span style="flex:1"></span><button class="btn primary" id="changes-export">Export new version</button></div>
      ${changes.length ? `<div class="cov-section"><table class="plain"><thead><tr><th>When</th><th>By</th><th>Change</th><th>Stage</th><th>Split</th><th>Question</th><th>Fields</th><th></th></tr></thead><tbody>
      ${changes.map((c) => `<tr class="click" data-open="${esc(c.id)}"><td class="muted">${c.updated_at ? esc(new Date(c.updated_at).toLocaleString()) : ""}</td><td>${esc(c.updated_by || "")}</td>
        <td>${c.deleted ? '<span class="chip kind-deleted">deleted</span>' : `<span class="chip kind-${esc(c.kind)}">${esc(KIND_LABEL[c.kind] || c.kind)}</span>`}</td>
        <td>${stageChip(c.schema)}</td><td>${esc(c.split)}</td><td>${esc(c.question)}</td><td class="muted">${esc(c.changed.join(", "))}</td>
        <td><button class="btn small" data-undo="${esc(c.id)}">${c.kind === "new" || c.kind === "clone" ? "Discard" : "Revert"}</button></td></tr>`).join("")}
      </tbody></table></div>` : '<div class="cov-section muted">No changes yet. Edit, tag, review, clone or add examples in Browse.</div>'}`;
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ graphs: picker shared by the builder and the graph dialog
// A conversation replays on one graph: a graph already in this dataset, a small
// graph from the pipeline's case library, or an upload (checked by the agent's
// own ingestion). Domains come from the catalog's domain profiles.
async function loadGraphs(force = false) {
  if (S.graphs && !force) return S.graphs;
  try { S.graphs = await api("/api/graphs"); } catch (err) { fail(err); S.graphs = { dataset: [], library: [] }; }
  return S.graphs;
}
function graphPickerHtml(sel = {}) {
  const g = S.graphs || { dataset: [], library: [] };
  const opt = (value, label, on) => `<option value="${esc(value)}"${on ? " selected" : ""}>${esc(label)}</option>`;
  const desc = (x) => `${x.name || x.id}${x.vertices != null ? ` · ${x.vertices} records · ${x.edges} links` : ""}${x.directed ? " · directed" : ""}`;
  return `<div class="graph-picker">
    <div class="form-grid gp-grid">
      <label>Domain<select data-gp="domain">${S.meta.catalog.domains.map((d) => opt(d.id, d.name, d.id === (sel.domain_id || "general"))).join("")}</select></label>
      <label class="gp-graph">Graph<select data-gp="graph"><option value="">${S.graphs ? "Choose a graph…" : "Loading graphs…"}</option>
        ${g.dataset.length ? `<optgroup label="In this dataset">${g.dataset.map((x) => opt(`own:${x.id}`, desc(x), sel.pick === `own:${x.id}`)).join("")}</optgroup>` : ""}
        ${g.library.length ? `<optgroup label="Case library: small graphs from pipeline cases">${g.library.map((x) => opt(`lib:${x.id}`, desc(x) + (x.attachments?.length ? ` · with ${x.attachments.join(", ")}` : ""), sel.pick === `lib:${x.id}`)).join("")}</optgroup>` : ""}
      </select></label>
    </div>
    <details class="gp-upload"><summary>Upload a graph…</summary>
      <div class="form-grid">
        <label>Name<input data-gp="up-name" placeholder="optional"></label>
        <label>File: a GraphMine .json graph, or a .csv / .tsv edge list<input type="file" data-gp="up-file" accept=".json,.csv,.tsv,.txt"></label>
        <label class="check"><input type="checkbox" data-gp="up-directed"> Links are directed</label>
      </div>
      <button type="button" class="btn small" data-gp-act="upload">Upload and use</button>
    </details>
  </div>`;
}
// The picked graph as an id in this dataset; a library graph is copied in first.
async function resolvePickedGraph(pick) {
  if (!pick) return null;
  if (pick.startsWith("own:")) return pick.slice(4);
  const r = await api("/api/graphs/use", { id: pick.slice(4) });
  await loadGraphs(true);
  return r.graph.id;
}
async function uploadPickedGraph(root) {
  const file = root.querySelector('[data-gp="up-file"]').files[0];
  if (!file) { toast("Choose a file to upload", true); return null; }
  try {
    const r = await api("/api/graphs/upload", {
      name: root.querySelector('[data-gp="up-name"]').value, filename: file.name, content: await file.text(),
      directed: root.querySelector('[data-gp="up-directed"]').checked,
    });
    await loadGraphs(true);
    toast(`Uploaded ${r.graph.name}: ${r.graph.vertices} records, ${r.graph.edges} links`);
    return `own:${r.graph.id}`;
  } catch (err) { fail(err); return null; }
}

let graphDialog = null;
async function openGraphDialog(group) {
  const sum = S.conversations[group] || {};
  graphDialog = { group, domain_id: sum.settings?.domain_id || "general", pick: sum.settings?.graph ? `own:${sum.settings.graph.id}` : "" };
  $("#graph-body").innerHTML = `<p class="muted" style="margin:0">The agent replays this conversation on the graph, with the domain's vocabulary. Changing either makes the model inputs out of date until the next build.</p>${graphPickerHtml(graphDialog)}`;
  $("#graph-dialog").showModal();
  await loadGraphs();
  $("#graph-body").innerHTML = `<p class="muted" style="margin:0">The agent replays this conversation on the graph, with the domain's vocabulary. Changing either makes the model inputs out of date until the next build.</p>${graphPickerHtml(graphDialog)}`;
}
async function submitGraphDialog(ev) {
  ev.preventDefault();
  const root = $("#graph-body");
  graphDialog.domain_id = root.querySelector('[data-gp="domain"]').value;
  graphDialog.pick = root.querySelector('[data-gp="graph"]').value;
  if (!graphDialog.pick) return toast("Choose a graph", true);
  try {
    const graph_id = await resolvePickedGraph(graphDialog.pick);
    const r = await api("/api/conversation/settings", { group: graphDialog.group, domain_id: graphDialog.domain_id, graph_id });
    applyConversations({ [graphDialog.group]: r.summary });
    $("#graph-dialog").close();
    refreshAll();
    renderDetail();
    buildConversation(graphDialog.group);
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ templates
// A real output to start from: this dataset first, then the others (a dataset
// made in the studio has nothing of its own to copy at first).
async function findTemplate(schema, want, op) {
  const live = S.examples.filter((e) => !e.deleted && e.schema === schema && e.kind !== "new");
  const fits = (e) => (want === "ask" ? asksForInfo(e.output) : want === "supported" ? e.output?.supported === true
    : want === "ready" ? e.output?.status === "ready" : true);
  const ex = live.find((e) => fits(e) && (!op || e.tags.problem_id === op)) || live.find(fits);
  if (ex) return { output: ex.output, source: ex.id };
  return api("/api/template", { schema, want, problem: op || null });
}
const WANT_FOR = { askRoute: "ask", route: "supported", plan: "ready" };
async function loadNextTemplate() {
  const ed = S.editing;
  const c = S.convs.get(ed.key);
  try {
    const t = await findTemplate(ed.schema, ed.schema === "RouteDecision" ? "supported" : ed.schema === "PlanDraft" ? "ready" : "any", c.tagged.tags.problem_id);
    $("#next-editor").value = ed.text = J.stringify(t.output, null, 2);
    $("#next-editor").dispatchEvent(new Event("input"));
    toast(`Template copied from ${t.source}`);
  } catch { toast(`No dataset has a ${STAGE_LABEL[ed.schema]} example to copy from`, true); }
}

// ------------------------------------------------------------------ add conversation
// The builder lays a conversation out in chat order; a Qwen output left empty is
// skipped. Text the agent derives (the clarification question, the analyst's
// request, GraphMine's replies) is not typed: with a graph, building the
// conversation fills it in from the agent itself. Opened from a conversation, it
// offers only the steps that conversation is missing, plus follow-ups.
let B = null;
const BSCHEMA = { askRoute: "RouteDecision", route: "RouteDecision", plan: "PlanDraft", answer: "GroundedNarrative", check: "TurnDecision" };
const FU_ID = /^fu(\d+)-(\w+)$/;
const bSchema = (id) => BSCHEMA[id.match(FU_ID)?.[2] || id];
const bGet = (id) => { const m = id.match(FU_ID); return (m ? B.followups[+m[1]]?.[m[2]] : B[id]) ?? ""; };
const bSet = (id, v) => { const m = id.match(FU_ID); if (m) B.followups[+m[1]][m[2]] = v; else B[id] = v; };
const bTurn = (role, text, status = null) => ({ role, text, status, payload: null });
const newFollowup = () => ({ msg: "", check: "", route: "", plan: "", answer: "" });
const engineOn = () => !!S.meta?.engine?.available;

function openAdd(c = null) {
  if (!isAdmin() || !S.showLegacy) return toast("Legacy authoring is available to admins with Show legacy steps enabled.", true);
  if (S.editing && !confirm("Discard unsaved edits?")) return;
  S.editing = null;
  const live = c ? convSteps(c).filter((e) => !e.deleted) : [];
  const main = live.filter((e) => e._section === "main");
  const reply = main.find((e) => e._phase === 1);
  const priorReply = live.find((e) => e._section === "followup" && e.turns.length)?.turns.filter((t) => t.role === "assistant").pop();
  const sum = c ? S.conversations[c.key] : null;
  B = {
    conv: c?.key || null,
    question: c ? c.question : "",
    // After a clarification the reply is what the rest of the conversation answers.
    mainQ: reply ? userMessage(reply) : c?.question || "",
    ctx: reply ? reply.turns : [],
    split: c ? c.split : "train",
    tags: { topic_id: "", problem_id: "", backend: "", ...(c ? c.tagged.tags : {}) },
    // A graph is chosen here for a new conversation, or for one that has none yet.
    graph: c && (sum?.settings || sum?.case) ? null : { domain_id: "general", pick: "" },
    clarify: false, askRoute: "", reply: "",
    route: "", plan: "", answer: "",
    earlierReply: priorReply?.text || "",
    followups: [],
    show: { route: !main.some((e) => e.schema === "RouteDecision"), plan: !main.some((e) => e.schema === "PlanDraft"),
      answer: !live.some((e) => e.schema === "GroundedNarrative") },
    issues: {},
    preview: null,
  };
  if (c && !B.show.route && !B.show.plan && !B.show.answer) B.followups.push(newFollowup());
  $("#add-title").textContent = c ? "Add to this conversation" : "Add conversation";
  renderBuilder();
  $("#add-dialog").showModal();
  $(c ? "#add-body textarea" : '[data-btext="question"]')?.focus();
  if (B.graph && engineOn()) loadGraphs().then(() => { if (B && $("#add-dialog").open) renderBuilder(); });
}

function renderBuilder() {
  const conv = !!B.conv;
  const text = (id, who, title, placeholder, rows = 2) => `<div class="cb-step"><div class="avatar ${who === "U" ? "user" : "assistant"}">${who}</div>
    <div class="cb-body"><div class="cb-title">${esc(title)}</div>
      <textarea rows="${rows}" data-btext="${id}" placeholder="${esc(placeholder)}">${esc(bGet(id))}</textarea></div></div>`;
  const json = (id, title = "", hint = "", extra = "") => `<div class="cb-step"><div class="avatar assistant">Q</div>
    <div class="cb-body"><div class="cb-title">${stageChip(bSchema(id))}${title ? `<span class="muted">${esc(title)}</span>` : ""}<span class="spacer"></span>
        ${extra}<button type="button" class="link-btn" data-btpl="${id}">Load template</button></div>
      ${hint ? `<div class="cb-hint">${esc(hint)}</div>` : ""}
      <textarea class="mono" rows="5" spellcheck="false" data-bjson="${id}" placeholder="Expected output (JSON). Leave empty to skip this step.">${esc(bGet(id))}</textarea>
      <div data-bissues="${id}">${issuesHtml(B.issues[id])}</div></div></div>`;
  const tagSelect = (key, label, html) => `<label>${label}<select data-btag="${key}">${html}</select></label>`;
  const parts = [`<div class="callout">Fill in the steps in the order the chat happens; a Qwen step left empty is skipped.
    ${engineOn() ? "With a graph, the studio replays the conversation through the GraphMine agent: each step gets the model input production would send, text the agent derives is filled in, and once GraphMine has run, the analyst answer is checked against the computed facts. You can also add just the first steps now and the rest later, one step at a time."
      : "The GraphMine agent is not available here, so steps written now have no model input and export to <code>needs-context.jsonl</code>."}</div>`];
  if (conv) {
    parts.push(`<div class="cb-context"><span class="chip split ${esc(B.split)}">${esc(B.split)}</span>
      ${B.tags.problem_id ? `<span class="tag-pill">${esc(B.tags.problem_id)}</span>` : ""}<span class="muted">New steps use this conversation's split and tags.</span></div>`);
  } else {
    parts.push(`<div class="form-grid">
      ${tagSelect("topic_id", "Topic", topicOptions(B.tags.topic_id, "").replace("Auto: (none)", "(none)"))}
      ${tagSelect("problem_id", "Problem", problemOptions(B.tags.problem_id, "", B.tags.topic_id).replace("Auto: (none)", "(none)"))}
      ${tagSelect("backend", "Implementation", backendOptions(B.tags.backend, "", B.tags.problem_id).replace("Auto: (none)", "(auto)"))}
      <label>Split<select id="b-split">${["train", "validation"].map((s) => `<option${s === B.split ? " selected" : ""}>${s}</option>`).join("")}</select></label></div>`);
  }
  if (B.graph && engineOn()) parts.push(`<div class="cb-section"><div class="cb-title"><b>Graph and domain</b><span class="muted">the data the agent replays the conversation on</span></div>${graphPickerHtml(B.graph)}</div>`);
  const t = [];
  if (conv) {
    t.push(`<div class="cb-step"><div class="avatar user">U</div><div class="cb-body"><div class="cb-title">User · question</div>
      <div class="cb-quote">${esc(B.question)}</div>${B.mainQ !== B.question ? `<div class="cb-title">User · reply to the clarification question</div><div class="cb-quote">${esc(B.mainQ)}</div>` : ""}</div></div>`);
  } else {
    t.push(text("question", "U", "User · question", "Plain-English question", 3));
    t.push(`<label class="check cb-toggle"><input type="checkbox" id="b-clarify"${B.clarify ? " checked" : ""}> Qwen asks for clarification first</label>`);
    if (B.clarify) {
      t.push(json("askRoute", "asks for more information", "supported: false, with the open question in ambiguity or missing_information."));
      let shown = "";
      try { shown = B.askRoute.trim() ? derivedClarification(J.parse(B.askRoute)) : ""; } catch { shown = ""; }
      t.push(`<div class="cb-step"><div class="avatar assistant">G</div><div class="cb-body"><div class="cb-title">GraphMine · clarification question shown to the user <span class="muted">(derived from the Understanding output above)</span></div>
        <div class="cb-quote">${shown ? esc(shown) : '<span class="muted">Appears once the Understanding output asks something.</span>'}</div></div></div>`);
      t.push(text("reply", "U", "User · reply to the clarification question", "The clarified request"));
    }
  }
  const canPreview = !conv && engineOn() && B.graph?.pick && !B.clarify;
  if (B.show.route) {
    t.push(json("route", "", "", canPreview ? '<button type="button" class="link-btn" data-bact="preview">Show model input</button>' : ""));
    if (B.preview) t.push(`<details class="ns-input cb-preview" open><summary>Understanding · model input the agent sends for this question</summary><div class="json-tree">${jsonTree(J.parse(B.preview.at(-1).content))}</div></details>`);
  }
  if (B.show.plan) t.push(json("plan"));
  if (B.show.answer) {
    t.push(`<div class="run-divider"><span>⚙ GraphMine runs the plan; the analyst gets the computed result and the objective from Understanding</span></div>`);
    t.push(json("answer", "", engineOn() ? "Easiest after GraphMine has run: the conversation then shows the facts to cite. Leave empty to add it later." : "Leave empty to add it later."));
  }
  t.push(`<div class="thread-section"><div class="ts-title">Follow-up messages</div>
    <div class="ts-desc">Optional. Each one is an alternative next message after the first answer: the follow-up check decides whether to explain, analyze again or clarify.</div></div>`);
  if (B.followups.length) t.push(text("earlierReply", "G", "GraphMine · reply the user saw before the follow-ups", B.graph?.pick || (conv && S.conversations[B.conv]?.replayable) ? "Optional: building the conversation replaces it with the agent's real reply" : "e.g. Found 4 matching groups of entities."));
  B.followups.forEach((_, i) => {
    t.push(`<div class="branch"><div class="cb-title"><b>Follow-up ${i + 1}</b><span class="spacer"></span>
        <button type="button" class="link-btn" data-bfu-del="${i}">Remove</button></div>
      ${text(`fu${i}-msg`, "U", "User · follow-up message", "e.g. Explain what this result means")}
      ${json(`fu${i}-check`)}
      ${json(`fu${i}-route`, "optional", "When the check says analyze (or clarify), the planner runs again: Understanding, then Planning.")}
      ${json(`fu${i}-plan`, "optional")}
      ${json(`fu${i}-answer`, "optional")}</div>`);
  });
  t.push(`<button type="button" class="btn small cb-add-fu" data-bact="add-fu">+ Add follow-up message</button>`);
  parts.push(`<div class="cb-thread">${t.join("")}</div>`);
  $("#add-body").innerHTML = parts.join("");
  renderAddSummary();
}

// The rows this builder would create, in chat order, plus anything blocking the save.
function builderSteps() {
  const problems = [];
  const steps = [];
  const filled = [];
  const tags = Object.fromEntries(Object.entries(B.tags).filter(([, v]) => v));
  const parse = (id) => {
    const raw = bGet(id).trim();
    if (!raw) return undefined;
    filled.push(id);
    try { return J.parse(raw); } catch { problems.push(`${STAGE_LABEL[bSchema(id)]}: the output is not valid JSON.`); return undefined; }
  };
  const planner = (schema, message, turns, output) => ({ adapter: "planner", schema, split: B.split, tags, turns, output,
    prompt_fields: [{ path: "message", label: "User question", value: message }] });
  const analyst = (question, request, turns, output) => ({ adapter: "analyst", schema: "GroundedNarrative", split: B.split, tags, turns, output,
    prompt_fields: [{ path: "answer.question", label: "Original user question", value: question }, { path: "user_message", label: "Request to the analyst", value: request }] });
  let mainQ = B.mainQ;
  let ctx = B.ctx;
  if (!B.conv) {
    mainQ = B.question.trim();
    if (!mainQ) problems.push("Enter the user question.");
    if (B.clarify) {
      const ask = parse("askRoute");
      if (ask !== undefined) {
        steps.push(planner("RouteDecision", mainQ, [], ask));
        if (!asksForInfo(ask)) problems.push("The first Understanding must ask for more information (ambiguity or missing_information).");
      }
      if (!B.reply.trim()) problems.push("Write the user's reply to the clarification question.");
      ctx = [bTurn("user", mainQ), bTurn("assistant", derivedClarification(ask), "needs_information")];
      mainQ = B.reply.trim();
    }
  }
  for (const id of ["route", "plan"]) {
    const output = B.show[id] ? parse(id) : undefined;
    if (output !== undefined) steps.push(planner(bSchema(id), mainQ, ctx, output));
  }
  const answer = B.show.answer ? parse("answer") : undefined;
  if (answer !== undefined) steps.push(analyst(mainQ, mainQ, [], answer));
  // "answered" marks the reply as following a finished answer until a build supplies the real one.
  const replayed = !!(B.graph?.pick || (B.conv && S.conversations[B.conv]?.replayable));
  const prior = B.earlierReply.trim() || (replayed ? "(GraphMine's reply: filled in when the conversation is built)" : "");
  const fuTurns = [...ctx, bTurn("user", mainQ), bTurn("assistant", prior, "answered")];
  B.followups.forEach((f, i) => {
    const outs = ["check", "route", "plan", "answer"].map((k) => [k, parse(`fu${i}-${k}`)]).filter(([, v]) => v !== undefined);
    if (!outs.length) return;
    if (!f.msg.trim()) problems.push(`Follow-up ${i + 1}: enter the user's message.`);
    if (!prior) problems.push("Enter GraphMine's reply the user saw before the follow-ups (or choose a graph so the build fills it in).");
    for (const [k, output] of outs) {
      steps.push(k === "answer" ? analyst(mainQ, f.msg.trim(), fuTurns, output)
        : planner({ check: "TurnDecision", route: "RouteDecision", plan: "PlanDraft" }[k], f.msg.trim(), fuTurns, output));
    }
  });
  const invalid = filled.filter((id) => (B.issues[id] || []).some((i) => i.level === "error")).length;
  return { steps, problems: [...new Set(problems)], invalid };
}

function renderAddSummary() {
  const r = builderSteps();
  const names = r.steps.map((s) => STAGE_LABEL[s.schema]);
  $("#add-summary").textContent = !r.steps.length ? "No Qwen outputs yet"
    : `${plural(r.steps.length, "step")}: ${names.join(" → ")}`;
  $("#add-submit").textContent = B.conv ? `Add ${plural(r.steps.length, "step")}` : "Add conversation";
}

const bValidators = new Map();
function bValidate(id) {
  if (!bValidators.has(id)) bValidators.set(id, debounce(() => validateBuilderField(id), 300));
  bValidators.get(id)();
}
async function validateBuilderField(id) {
  if (!B) return;
  const raw = bGet(id).trim();
  let issues = [];
  if (raw) {
    let output;
    try { output = J.parse(raw); } catch (err) { issues = [{ level: "error", message: "Invalid JSON: " + err.message }]; }
    if (!issues.length) {
      try {
        const r = await api("/api/validate", { schema: bSchema(id), output, prompts: [{ value: B.question || B.mainQ || "x" }], tags: B.tags });
        issues = r.issues.filter((i) => i.field !== "context" && i.field !== "prompts");
      } catch (err) { fail(err); return; }
    }
  }
  if (!B) return;
  B.issues[id] = issues;
  const host = $(`[data-bissues="${id}"]`);
  if (host) host.innerHTML = issuesHtml(issues);
  if (id === "askRoute" && B.clarify) renderBuilder();
  else renderAddSummary();
}

async function builderTemplate(id) {
  const schema = bSchema(id);
  try {
    const t = await findTemplate(schema, WANT_FOR[id.replace(FU_ID, "$2")] || "any", B.tags.problem_id);
    if (!B) return;
    bSet(id, J.stringify(t.output, null, 2));
    const area = $(`[data-bjson="${id}"]`);
    if (area) area.value = bGet(id);
    bValidate(id);
    renderAddSummary();
    toast(`Template copied from ${t.source}`);
  } catch { toast(`No dataset has a ${STAGE_LABEL[schema]} example to copy from`, true); }
}

async function previewUnderstanding() {
  const q = B.question.trim();
  if (!q) return toast("Enter the question first", true);
  try {
    const graph_id = await resolvePickedGraph(B.graph.pick);
    B.graph.pick = `own:${graph_id}`;
    const r = await api("/api/preview-understanding", { question: q, domain_id: B.graph.domain_id, graph_id });
    if (!r.messages) return toast((r.events || [])[0]?.message || "The agent did not ask for Understanding", true);
    B.preview = r.messages;
    renderBuilder();
  } catch (err) { fail(err); }
}

function removeFollowup(i) {
  B.followups.splice(i, 1);
  const moved = {};
  for (const [k, v] of Object.entries(B.issues)) {
    const m = k.match(FU_ID);
    if (!m || +m[1] < i) moved[k] = v;
    else if (+m[1] > i) moved[`fu${+m[1] - 1}-${m[2]}`] = v;
  }
  B.issues = moved;
  renderBuilder();
}

async function submitAdd(ev) {
  ev.preventDefault();
  const r = builderSteps();
  if (r.problems.length) return toast(r.problems[0], true);
  if (!r.steps.length) return toast("Fill in at least one Qwen output", true);
  if (r.invalid && !confirm(`${plural(r.invalid, "step")} ${r.invalid === 1 ? "does" : "do"} not pass validation. Add anyway?`)) return;
  try {
    const graph_id = B.graph?.pick ? await resolvePickedGraph(B.graph.pick) : null;
    const res = await api("/api/create-conversation", { group: B.conv, steps: r.steps });
    for (const ex of res.examples) applyExample(ex);
    applyIssues(res.issues);
    applyConversations(res.conversations);
    if (graph_id) {
      const s = await api("/api/conversation/settings", { group: res.group, domain_id: B.graph.domain_id, graph_id });
      applyConversations({ [res.group]: s.summary });
    }
    $("#add-dialog").close();
    if (!B.conv) { S.facetSel = {}; S.query = ""; $("#search").value = ""; }
    B = null;
    refreshAll();
    if (S.mode === "conv") selectConv(res.group, { stepId: res.examples[0].id, scroll: true, reveal: true });
    else select(res.examples[0].id, { scroll: true });
    toast(`${plural(res.examples.length, "step")} added${graph_id ? "; building the model inputs…" : ""}`);
    autoBuild(res.group);
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ dataset settings (datasets made in the studio)
function openDatasetSettings() {
  const d = S.dataset;
  if (d?.layout !== "studio") return;
  $("#ds-name").value = d.name || "";
  $("#ds-description").value = d.description || "";
  $("#ds-location").textContent = isAdmin() ? `Folder: ${S.meta.data_root}/${d.path}` : "";
  $("#dataset-settings-dialog").showModal();
}
async function saveDatasetSettings(ev) {
  ev.preventDefault();
  try {
    const r = await api("/api/dataset/update", { key: S.dataset.key, name: $("#ds-name").value, description: $("#ds-description").value });
    S.datasets = r.datasets;
    S.dataset = r.dataset;
    $("#dataset-select").innerHTML = datasetOptions(S.datasets);
    $("#dataset-select").value = S.dataset.key;
    $("#dataset-settings-dialog").close();
    renderStatus();
    toast("Dataset updated");
  } catch (err) { fail(err); }
}
async function deleteDataset() {
  const d = S.dataset;
  if (!confirm(`Delete "${d.name}"? Its folder moves to studio-datasets/.deleted/, so it can be restored by moving it back.`)) return;
  try {
    const r = await api("/api/dataset/delete", { key: d.key });
    $("#dataset-settings-dialog").close();
    S.datasets = r.datasets;
    $("#dataset-select").innerHTML = datasetOptions(S.datasets);
    resetForDataset();
    if (r.current) await loadExamples(); else showNoDataset();
    toast(`Deleted. Moved to ${r.moved_to}`);
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ account: menu, password, users (admins)
const isAdmin = () => S.me?.role === "admin";
function renderAccount() {
  $("#import-analytics-btn").hidden = !isAdmin();
  $("#legacy-toggle-label").hidden = !isAdmin();
  $("#add-btn").hidden = !isAdmin() || !S.showLegacy;
  $("#account-name").textContent = S.me ? S.me.username : "";
  $("#account-who").innerHTML = S.me ? `Signed in as <b>${esc(S.me.username)}</b> · ${esc(S.me.role)}` : "";
  document.body.classList.toggle("student", !isAdmin());
  document.body.classList.toggle("reviewer", !canEditTargets());
  document.body.classList.toggle("captured-dataset", !!S.captureRole);
  $("#account-users").hidden = !isAdmin() && S.captureRole !== "owner";
  $("#bulk-review option[value=approved]").disabled = !isAdmin();
  $("#bulk-review option[value=approved]").hidden = !isAdmin();
}
function toggleAccountMenu(open = $("#account-menu").hidden) {
  $("#account-menu").hidden = !open;
  $("#account-btn").setAttribute("aria-expanded", String(open));
}
async function signOut() {
  if (S.editing && !confirm("Discard unsaved edits?")) return;
  try { await api("/api/logout", {}); } catch { /* signed out anyway */ }
  location.replace("/login.html");
}
async function changePassword(ev) {
  ev.preventDefault();
  const fresh = $("#pw-new").value;
  if (fresh !== $("#pw-again").value) return toast("The new passwords differ", true);
  try {
    await api("/api/me/password", { current: $("#pw-current").value, new: fresh });
    $("#password-dialog").close();
    toast("Password changed");
  } catch (err) { fail(err); }
}

// Admins create users and admins and decide which datasets each user may open.
let usersData = null;
async function openUsers(allAccounts = false) {
  if (!allAccounts && (S.captureRole === "owner" || (isAdmin() && S.dataset?.key?.startsWith("graphmine-captures__")))) return openCaptureAccess().catch(fail);
  try {
    usersData = await api("/api/users");
    renderUsers();
    if (!$("#users-dialog").open) $("#users-dialog").showModal();
  } catch (err) { fail(err); }
}
function datasetChecks(prefix, selected, legacy = []) {
  const groups = new Map();
  for (const d of usersData.datasets) {
    const g = d.group || (d.layout === "studio" ? "Created in the studio" : "Other datasets");
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(d);
  }
  return `<div class="ds-checks">${[...groups].map(([g, items]) => `<fieldset><legend>${esc(g)}</legend>${items.map((d) =>
    `<label class="check"><input type="checkbox" data-${prefix}-ds="${esc(d.key)}"${selected.includes(d.key) ? " checked" : ""}> ${esc(d.name)}${d.created_by ? ` <span class="muted">· by ${esc(d.created_by)}</span>` : ""}</label>${prefix === "u" ? `<label class="check"><input type="checkbox" data-u-legacy="${esc(d.key)}"${legacy.includes(d.key) ? " checked" : ""}> Allow legacy steps in ${esc(d.name)}</label>` : ""}`).join("")}</fieldset>`).join("")}</div>`;
}
function renderUsers() {
  const name = (key) => usersData.datasets.find((d) => d.key === key)?.name || key;
  const rows = usersData.users.map((u) => {
    const self = u.username === S.me.username;
    const access = u.role === "admin" ? '<span class="muted">every dataset</span>'
      : u.datasets.length ? u.datasets.map((k) => `<span class="tag-pill">${esc(name(k))}</span>`).join(" ") : '<span class="muted">none yet</span>';
    return `<tr data-user="${esc(u.username)}">
      <td><b>${esc(u.username)}</b>${self ? ' <span class="muted">(you)</span>' : ""}${u.disabled ? ' <span class="chip kind-deleted">disabled</span>' : ""}</td>
      <td><select data-uact="role"${self ? " disabled" : ""}>${["user", "admin"].map((r) => `<option${r === u.role ? " selected" : ""}>${r}</option>`).join("")}</select></td>
      <td class="u-access">${access}${u.role === "admin" ? "" : `<details class="u-edit"><summary>Change access</summary>${datasetChecks("u", u.datasets, u.legacy_datasets || [])}
        <button type="button" class="btn small" data-uact="save-access">Save access</button></details>`}</td>
      <td class="muted">${u.last_login ? esc(new Date(u.last_login).toLocaleString()) : "never"}</td>
      <td><div class="u-actions"><button type="button" class="link-btn" data-uact="password">Reset password</button>
        ${self ? "" : `<button type="button" class="link-btn" data-uact="disable">${u.disabled ? "Enable" : "Disable"}</button>
        <button type="button" class="link-btn danger" data-uact="delete">Remove</button>`}</div></td></tr>`;
  }).join("");
  $("#users-body").innerHTML = `
    <table class="plain users-table"><thead><tr><th>User</th><th>Role</th><th>Datasets</th><th>Last sign-in</th><th></th></tr></thead><tbody>${rows}</tbody></table>
    <div class="card"><div class="card-head">Add a user</div><div class="card-body new-user">
      <div class="form-grid">
        <label>Username<input id="nu-name" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="lowercase, e.g. alex"></label>
        <label>Password<input id="nu-password" type="password" autocomplete="new-password" placeholder="at least 8 characters"></label>
        <label>Role<select id="nu-role"><option value="user">user: only the datasets you choose</option><option value="admin">admin: every dataset, manages users</option></select></label>
      </div>
      <div id="nu-datasets"><div class="tf-label">Datasets this user may open</div>${datasetChecks("nu", [])}</div>
      <button type="button" class="btn primary small" data-uact="create">Create user</button>
    </div></div>
    <p class="muted" style="margin:0;font-size:12px">Users can also create their own datasets; they get access to those automatically. Changing a password or disabling an account signs that person out.</p>`;
}
async function usersAction(ev) {
  const act = ev.target.closest("[data-uact]")?.dataset.uact;
  if (!act || ev.type === "change" && act !== "role") return;
  const row = ev.target.closest("[data-user]");
  const username = row?.dataset.user;
  const call = async (path, body, msg) => {
    try { await api(path, body); toast(msg); usersData = await api("/api/users"); renderUsers(); } catch (err) { fail(err); }
  };
  if (act === "create") {
    const role = $("#nu-role").value;
    const datasets = role === "admin" ? [] : $$("[data-nu-ds]:checked").map((c) => c.dataset.nuDs);
    return call("/api/users/create", { username: $("#nu-name").value, password: $("#nu-password").value, role, datasets },
      `Created ${$("#nu-name").value.trim().toLowerCase()}`);
  }
  if (act === "role") return call("/api/users/update", { username, role: ev.target.value }, `${username} is now ${ev.target.value === "admin" ? "an admin" : "a user"}`);
  if (act === "save-access") {
    const datasets = $$("[data-u-ds]:checked", row).map((c) => c.dataset.uDs);
    const legacy_datasets = $$("[data-u-legacy]:checked", row).map(c => c.dataset.uLegacy);
    return call("/api/users/update", { username, datasets, legacy_datasets }, `Access updated for ${username}`);
  }
  if (act === "password") {
    const password = prompt(`New password for ${username} (at least 8 characters):`);
    if (password) return call("/api/users/update", { username, password }, `Password reset for ${username}`);
  }
  if (act === "disable") {
    const user = usersData.users.find((u) => u.username === username);
    return call("/api/users/update", { username, disabled: !user.disabled }, `${username} ${user.disabled ? "enabled" : "disabled"}`);
  }
  if (act === "delete" && confirm(`Remove ${username}? They are signed out and can no longer sign in.`)) {
    return call("/api/users/delete", { username }, `Removed ${username}`);
  }
}

// ------------------------------------------------------------------ export dialog
function openExport() {
  exportRevisions = revisions(S.examples.map(e => e.id));
  const stamp = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "").replace(/^(\d{8})(\d{4})$/, "$1-$2");
  $("#export-name").value = `studio-${stamp}`;
  $("#export-result").innerHTML = "";
  $("#export-include-legacy").checked = false;
  renderExportSummary();
  $("#export-dialog").showModal();
}
function renderExportSummary() {
  const includeLegacy = $("#export-include-legacy").checked;
  const eligible = e => !e.deleted && ["approved", "corrected"].includes(rowReview(e)) && (includeLegacy || !e.capture?.legacy_capture) && e._issue !== "error" && !e.issues.some(i => i.field === "stale") && !e.needs_context;
  const corrected = S.examples.filter(e => eligible(e) && e.corrected).length;
  const approved = S.examples.filter(e => eligible(e) && !e.corrected).length;
  $("#export-summary").textContent = `${corrected} corrected · ${approved} approved · ${S.examples.length - corrected - approved} excluded. The export validates every included row.`;
}
async function submitExport(ev) {
  ev.preventDefault();
  const btn = $("#export-submit");
  btn.disabled = true;
  try {
    const r = await api("/api/export", { name: $("#export-name").value, expected_revisions: exportRevisions, include_legacy: $("#export-include-legacy").checked });
    const files = Object.entries(r.counts).filter(([k]) => k.startsWith("sft/")).map(([k, v]) => `${k}: ${v}`);
    if (r.counts.needs_context) files.push(`needs-context.jsonl: ${r.counts.needs_context} (written here, no current model input)`);
    for (const [k, label] of [["skipped_invalid", "invalid, excluded"], ["skipped_stale_review", "stale review, excluded"], ["skipped_rejected", "rejected, left out"], ["skipped_not_approved", "not approved, left out"], ["skipped_deleted", "deleted"]]) {
      if (r.counts[k]) files.push(`${r.counts[k]} ${label}`);
    }
    $("#export-result").innerHTML = `<div class="callout"><b>Exported: ${r.counts.corrected} corrected · ${r.counts.approved} approved · ${r.counts.excluded} excluded.</b><br><code>${esc(r.path)}</code><br>${esc(files.join(" · ") || "Nothing to write")}
      ${r.warning_count ? `<br><span class="status-badge"><span class="ic warning">!</span>${r.warning_count} warning(s); see manifest.json</span>` : ""}</div>`;
    toast("Export written");
  } catch (err) { fail(err); } finally { btn.disabled = false; }
}

// ------------------------------------------------------------------ misc
function refreshLabelOptions() {
  const labels = [...new Set(S.examples.flatMap((e) => e.labels))].sort();
  $("#label-options").innerHTML = labels.map((l) => `<option value="${esc(l)}">`).join("");
}
function fillBulkSelects() {
  $("#bulk-topic").innerHTML = '<option value="">Topic…</option>' + topicOptions("", "").replace(/<option value="">[^<]*<\/option>/, "") + '<option value="__clear__">↺ Reset to auto</option>';
  $("#bulk-problem").innerHTML = '<option value="">Problem…</option>' + [...S.problems.keys()].sort().map((o) => `<option value="${esc(o)}">${esc(o)}</option>`).join("") + '<option value="__clear__">↺ Reset to auto</option>';
  $("#bulk-backend").innerHTML = '<option value="">Implementation…</option>' + [...S.problems.values()].sort((a, b) => a.id.localeCompare(b.id))
    .map((o) => `<optgroup label="${esc(o.id)}">${o.backends.map((b) => `<option value="${esc(b.id)}">${esc(b.name)}</option>`).join("")}</optgroup>`).join("") + '<option value="__clear__">↺ Reset to auto</option>';
}
function setView(v) {
  if (S.editing && v !== "browse") { if (!confirm("Discard unsaved edits?")) return; S.editing = null; }
  S.view = v;
  $$(".views button").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  $("#browse-view").hidden = v !== "browse";
  $("#coverage-view").hidden = v !== "coverage";
  $("#changes-view").hidden = v !== "changes";
  if (v === "coverage") renderCoverage();
  if (v === "changes") renderChanges();
}
function applyTheme(t) {
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
  else delete document.documentElement.dataset.theme;
}
function toggleTheme() {
  const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const next = cur === "dark" ? "light" : "dark";
  applyTheme(next);
  store.set("theme", next);
}
function clearFilters() {
  S.facetSel = {};
  S.facetFilter = {};
  S.query = "";
  $("#search").value = "";
  refreshAll();
}
async function copyText(text, msg) {
  try { await navigator.clipboard.writeText(text); toast(msg); } catch { toast("Clipboard unavailable", true); }
}

// ------------------------------------------------------------------ events
function bind() {
  $("#search").addEventListener("input", debounce((ev) => { S.query = ev.target.value; S.rendered = 0; refreshAll(); }, 120));
  $("#dataset-select").addEventListener("change", async (ev) => {
    if (ev.target.value === NEW_DATASET) { ev.target.value = S.dataset?.key || ""; openNewDataset(); return; }
    if (S.editing && !confirm("Discard unsaved edits?")) { ev.target.value = S.dataset?.key || ""; return; }
    try {
      $("#status-strip").innerHTML = "<span>Indexing dataset…</span>";
      await api("/api/open", { key: ev.target.value });
      resetForDataset();
      await loadExamples();
    } catch (err) { fail(err); }
  });
  $("#dataset-form").addEventListener("submit", (ev) => { if (ev.submitter?.value === "default") submitNewDataset(ev); });
  document.addEventListener("click", (ev) => {
    if (ev.target.closest("[data-empty-add]")) openAdd();
    if (ev.target.closest("[data-new-dataset]")) openNewDataset();
  });
  $$(".views button").forEach((b) => b.addEventListener("click", () => setView(b.dataset.view)));
  $("#legacy-toggle").addEventListener("change", async event => {
    S.showLegacy = event.target.checked;
    S.meta = await api(`/api/meta?show_legacy=${S.showLegacy ? 1 : 0}`);
    resetForDataset(); renderAccount(); if (S.dataset) await loadExamples();
  });
  $("#add-btn").addEventListener("click", () => openAdd());
  $("#export-btn").addEventListener("click", openExport);
  $("#import-analytics-btn").addEventListener("click", () => $("#import-analytics-file").click());
  $("#import-analytics-file").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    try {
      if (!window.AnalyticsWire) throw new Error("Start Studio with the current GraphMine repository to preserve exact identifiers");
      if (file.size > 4 * 1024 * 1024) throw new Error("Studio exchange files must be at most 4 MiB");
      const result = await api("/api/import-analytics", {content: await file.text()});
      if (result.already_captured && result.dataset_key !== S.dataset?.key) {
        await api("/api/open", {key: result.dataset_key}); resetForDataset();
      }
      await loadExamples(); select(result.example.id, {rowView: true, scroll: true});
      toast(result.already_captured ? "already in your captures dataset" : result.reused ? "This workflow is already imported" : "Workflow imported. Review its evidence before export.");
    } catch (error) { fail(error); } finally { event.target.value = ""; }
  });
  $("#theme-btn").addEventListener("click", toggleTheme);
  $("#help-btn").addEventListener("click", () => $("#help-dialog").showModal());
  $("#clear-filters").addEventListener("click", clearFilters);
  $("#facets-toggle").addEventListener("click", () => $("#facets").classList.toggle("open"));
  $$("#mode-seg button").forEach((b) => {
    b.classList.toggle("on", b.dataset.mode === S.mode);
    b.addEventListener("click", () => setMode(b.dataset.mode));
  });
  $("#deleted-toggle").checked = S.showDeleted;
  $("#sort-select").value = S.sort;
  $("#deleted-toggle").addEventListener("change", (ev) => {
    S.showDeleted = ev.target.checked;
    store.set("showDeleted", S.showDeleted);
    refreshAll();
    if (S.mode === "conv") { syncDrafts(); renderDetail(); }
  });
  $("#sort-select").addEventListener("change", (ev) => { S.sort = ev.target.value; store.set("sort", S.sort); S.rendered = 0; refreshAll(); });
  $("#select-all").addEventListener("change", (ev) => {
    selectableIds().forEach((id) => (ev.target.checked ? S.selected.add(id) : S.selected.delete(id)));
    renderList(true);
  });

  // facets
  $("#facet-groups").addEventListener("change", (ev) => {
    const cb = ev.target.closest("input[data-facet]");
    if (!cb) return;
    const set = S.facetSel[cb.dataset.facet] || (S.facetSel[cb.dataset.facet] = new Set());
    cb.checked ? set.add(cb.value) : set.delete(cb.value);
    S.rendered = 0;
    refreshAll();
  });
  $("#facet-groups").addEventListener("input", debounce((ev) => {
    const inp = ev.target.closest("[data-ffilter]");
    if (!inp) return;
    S.facetFilter[inp.dataset.ffilter] = inp.value;
    renderFacets();
  }, 120));
  $("#facet-groups").addEventListener("click", (ev) => {
    const more = ev.target.closest("[data-more]");
    if (more) { S.facetShowAll[more.dataset.more] = !S.facetShowAll[more.dataset.more]; renderFacets(); }
  });

  // list
  $("#list").addEventListener("click", (ev) => {
    if (ev.target.id === "empty-clear") return clearFilters();
    const cb = ev.target.closest("input[data-sel]");
    if (cb) {
      cb.checked ? S.selected.add(cb.dataset.sel) : S.selected.delete(cb.dataset.sel);
      renderBulkbar();
      syncSelectAll();
      return;
    }
    const ccb = ev.target.closest("input[data-csel]");
    if (ccb) {
      convIds(ccb.dataset.csel).forEach((id) => (ccb.checked ? S.selected.add(id) : S.selected.delete(id)));
      renderBulkbar();
      syncSelectAll();
      return;
    }
    const crow = ev.target.closest(".row[data-conv]");
    if (crow) { selectConv(crow.dataset.conv); return; }
    const row = ev.target.closest(".row");
    if (row) select(row.dataset.id);
  });

  // bulk
  const bulkSel = (id, fn) => $(id).addEventListener("change", async (ev) => {
    const v = ev.target.value;
    if (!v) return;
    ev.target.value = "";
    await fn(v === "__clear__" ? null : v);
  });
  bulkSel("#bulk-topic", (v) => bulk({ tags: { topic_id: v } }, v ? `Topic → ${topicName(v)}` : "Topic tag reset"));
  bulkSel("#bulk-problem", (v) => bulk({ tags: { problem_id: v } }, v ? `Problem → ${v}` : "Problem tag reset"));
  bulkSel("#bulk-backend", (v) => bulk({ tags: { backend: v } }, v ? `Implementation → ${v}` : "Implementation tag reset"));
  bulkSel("#bulk-review", (v) => bulk({ review: v || "unreviewed" }, `Review → ${REVIEW[v || "unreviewed"].label}`));
  bulkSel("#bulk-split", (v) => bulk({ split: v }, `Moved to ${v}`));
  $("#bulk-label").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && ev.target.value.trim()) { bulk({ labels_add: [ev.target.value.trim()] }, `Label "${ev.target.value.trim()}" added`); ev.target.value = ""; }
  });
  $("#bulk-delete").addEventListener("click", () => { if (confirm(`Delete ${S.selected.size} example(s)? They stay restorable until export.`)) bulk({ deleted: true }, "Deleted"); });
  $("#bulk-restore").addEventListener("click", () => bulk({ deleted: false }, "Restored"));
  $("#bulk-clear").addEventListener("click", () => { S.selected.clear(); renderList(true); });

  // detail
  $("#detail").addEventListener("click", async (ev) => {
    const t = ev.target;
    const reviewCard = t.closest("[data-review-turn]");
    if (reviewCard) {
      S.chatTurns ||= {}; S.chatTurns[S.convKey] = +reviewCard.dataset.turnIndex;
      $$("[data-review-turn]").forEach(card => card.classList.toggle("focused-turn", card === reviewCard));
    }
    const reviewTurn = t.closest("[data-turn-review]");
    if (reviewTurn) { await reviewCaptureTurn(reviewTurn.dataset.reviewKey, {review: reviewTurn.dataset.turnReview}); return; }
    if (t.closest("[data-reload-editor]")) { try { await reloadOutputEditor(); } catch (error) { fail(error); } return; }
    const originalCopy = t.closest("[data-copy-original-plan]");
    if (originalCopy) { copyText(planJson(S.byId.get(originalCopy.dataset.copyOriginalPlan).original_workflow_plan), "Workflow plan copied"); return; }
    const revisionCopy = t.closest("[data-copy-revision]");
    if (revisionCopy) { const run = S.byId.get(revisionCopy.dataset.copyFrom).capture.runs.find(run => run.workflow_id === revisionCopy.dataset.copyWorkflow && run.revision === +revisionCopy.dataset.copyRevision); copyText(planJson(run.approved_plan), "Workflow plan copied"); return; }
    const cypherCopy = t.closest("[data-copy-cypher]");
    if (cypherCopy) { copyText(S.byId.get(cypherCopy.dataset.copyCypher).capture.dataset.graph_context.query, "Cypher copied"); return; }
    const planLink = t.closest("[data-open-plan]");
    if (planLink) { startEdit("output", planLink.dataset.openPlan); return; }
    const applyRoute = t.closest("[data-apply-route-problem]");
    if (applyRoute) { try { await applyRouteProblemToPlan(S.byId.get(applyRoute.dataset.applyRouteProblem)); } catch (error) { fail(error); } return; }
    const expectedRoute = t.closest("[data-use-expected-route]");
    if (expectedRoute) {
      const row = S.byId.get(expectedRoute.dataset.useExpectedRoute);
      try { await useExpectedTarget(row, expectedRouteTarget(row, [expectedRoute.dataset.expectedProblem]), "feedback_route"); } catch (error) { fail(error); }
      return;
    }
    const pickedRoute = t.closest("[data-use-picked-route]");
    if (pickedRoute) {
      const row = S.byId.get(pickedRoute.dataset.usePickedRoute), text = $("#route-problem")?.value;
      const resolved = resolveProblem(text, true), problem = resolved.confidence >= .85 && S.problems.get(resolved.problem);
      if (!problem) return toast("Choose a problem from the catalog.", true);
      try { await useExpectedTarget(row, expectedRouteTarget(row, [problem.id]), "manual"); } catch (error) { fail(error); }
      return;
    }
    const chosenRoute = t.closest("[data-use-chosen-route]"), approvedRoute = t.closest("[data-use-approved-route]");
    if (chosenRoute || approvedRoute) {
      const row = S.byId.get(chosenRoute?.dataset.useChosenRoute || approvedRoute.dataset.useApprovedRoute);
      const problems = chosenRoute ? J.parse(chosenRoute.dataset.chosenProblems) : row.capture.approved_route;
      try { await useExpectedTarget(row, expectedRouteTarget(row, problems), chosenRoute ? "chosen_option" : "approved_plan"); } catch (error) { fail(error); }
      return;
    }
    const revertTarget = t.closest("[data-revert-target]");
    if (revertTarget) {
      const row = S.byId.get(revertTarget.dataset.revertTarget);
      try { await saveTargetChanges([{id: row.id, patch: {expected_output: null}, ...targetVersions(row)}], "Reverted to model output"); } catch (error) { fail(error); }
      return;
    }
    const tab = t.closest("[data-tab]");
    if (tab) { S.tab = tab.dataset.tab; renderDetail(); return; }
    const go = t.closest("[data-goto]");
    if (go) { select(go.dataset.goto, { scroll: true, rowView: S.rowView }); return; }
    if (t.closest("[data-copy-plan]")) { const e = S.byId.get(t.closest("[data-copy-plan]").dataset.copyPlan); copyText(planJson(e.workflow_plan), "Workflow plan copied"); return; }
    const turn = t.closest("[data-turn]");
    if (turn) { if (S.editing) return toast("Save or cancel this edit first", true); S.chatTurns[S.convKey] += +turn.dataset.turn; renderDetail(); return; }
    const override = t.closest("[data-override-stale]");
    if (override) { update(override.dataset.overrideStale, {review: "approved", stale_override: true}, "Approved with admin override"); return; }
    const reviewStep = t.closest("[data-review-step]");
    if (reviewStep) { S.currentId = reviewStep.dataset.reviewStep; S.rowView = true; S.tab = "conversation"; renderDetail(); return; }
    const correction = t.closest("[data-use-revision]");
    if (correction) {
      const row = S.byId.get(correction.dataset.originalPlan);
      const run = row.capture.runs.find(r => r.workflow_id === correction.dataset.useRevision && r.revision === +correction.dataset.revision);
      if (run?.approved_plan) {
        try { await useExpectedTarget(row, {workflow_plan: run.approved_plan, status: "ready", message: row.output?.message || ""}, "approved_plan"); } catch (error) { fail(error); }
      }
      return;
    }
    const om = t.closest("[data-omode]");
    if (om) { S.outputMode = om.dataset.omode; store.set("outputMode", S.outputMode); syncDrafts(); renderDetail(); return; }
    // conversation view: steps, per-step actions, conversation-wide review and labels
    const stepEl = t.closest("[data-step]");
    if (stepEl) focusStep(stepEl.dataset.step);
    const srev = t.closest("[data-sreview]");
    if (srev && stepEl) { update(stepEl.dataset.step, { review: srev.dataset.sreview }, `Step review → ${REVIEW[srev.dataset.sreview].label}`); return; }
    const sact = t.closest("[data-sact]");
    if (sact) {
      const id = sact.dataset.for || stepEl?.dataset.step;
      const se = S.byId.get(id);
      if (!se) return;
      switch (sact.dataset.sact) {
        case "edit": startEdit("output", id); break;
        case "edit-prompt": focusStep(id); startEdit("prompts", id); break;
        case "copy": copyText(J.stringify(humanOutput(se), null, 2), isPlan(se) ? "Workflow plan copied" : "Output JSON copied"); break;
        case "restore": update(id, { deleted: false }, "Step restored"); break;
        case "delete": update(id, { deleted: true }, "Step deleted (restorable until export)"); break;
        case "discard": if (confirm("Discard this step? It was written here, so this cannot be undone.")) revert([id], "Step discarded"); break;
        case "details":
          if (S.editing && S.editing.id !== id) { if (!confirm("Discard unsaved edits?")) return; S.editing = null; }
          S.currentId = id;
          S.rowView = true;
          S.tab = "conversation";
          renderDetail();
          $("#detail").scrollTop = 0;
          break;
      }
      return;
    }
    const crv = t.closest("[data-creview]");
    if (crv) { bulk({ review: crv.dataset.creview }, `Review → ${REVIEW[crv.dataset.creview].label}`, convLiveIds()); return; }
    const cul = t.closest("[data-cunlabel]");
    if (cul) { bulk({ labels_remove: [cul.dataset.cunlabel] }, `Label "${cul.dataset.cunlabel}" removed`, convLiveIds()); return; }
    const rv = t.closest("[data-review]");
    if (rv) { update(S.currentId, { review: rv.dataset.review }, `Review → ${REVIEW[rv.dataset.review].label}`); return; }
    const ul = t.closest("[data-unlabel]");
    if (ul) { const e = current(); update(e.id, { labels: e.labels.filter((l) => l !== ul.dataset.unlabel) }); return; }
    const act = t.closest("[data-act]")?.dataset.act;
    const e = current();
    if (!act || !e) return;
    switch (act) {
      case "back": document.body.classList.remove("detail-open"); break;
      case "prev": S.mode === "conv" && S.rowView ? moveStep(-1) : move(-1); break;
      case "next": S.mode === "conv" && S.rowView ? moveStep(1) : move(1); break;
      case "to-conv": backToConv(); break;
      case "open-conv": setMode("conv"); break;
      case "edit-convq": startEdit("convq"); break;
      case "save-convq": saveConvQuestion().catch(() => {}); break;
      case "copy-conv": copyText(S.convKey, "Conversation ID copied"); break;
      case "add-to-conv": openAdd(currentConv()); break;
      case "build": buildConversation(S.convKey); break;
      case "run": buildConversation(S.convKey, { run: true }); break;
      case "choose-graph": openGraphDialog(S.convKey); break;
      case "edit-ctx": startEdit("ctx", S.currentId, S.ctxTexts[+t.closest("[data-ctx]").dataset.ctx]); break;
      case "write-next": {
        const c = currentConv();
        if (S.editing && !confirm("Discard unsaved edits?")) break;
        S.editing = { kind: "next", key: c.key, schema: NEXT_SCHEMA[c.progress], text: "", ...(c.progress === "waiting_reply" ? { reply: "" } : {}) };
        renderDetail();
        $("#next-step")?.scrollIntoView({ block: "center" });
        $(c.progress === "waiting_reply" ? "#next-reply" : "#next-editor")?.focus();
        break;
      }
      case "next-template": loadNextTemplate(); break;
      case "save-next": saveNextStep(); break;
      case "conv-discard": {
        const ids = convLiveIds();
        if (confirm(`Discard all ${plural(ids.length, "step")} of this conversation? They were written here, so this cannot be undone.`)) revert(ids, "Conversation discarded");
        break;
      }
      case "conv-delete": {
        const ids = convLiveIds();
        if (confirm(`Delete all ${plural(ids.length, "step")} of this conversation? They stay restorable until export.`)) bulk({ deleted: true }, "Conversation deleted", ids);
        break;
      }
      case "conv-restore": bulk({ deleted: false }, "Conversation restored", currentConv().steps.map((x) => x.id)); break;
      case "conv-reset-tags": bulk({ tags: { topic_id: null, problem_id: null, backend: null } }, "Tags reset to auto", convLiveIds()); break;
      case "duplicate": duplicateConversation(convKeyOf(e)); break;
      case "delete": update(e.id, { deleted: true }, "Deleted (restorable until export)"); break;
      case "restore": update(e.id, { deleted: false }, "Restored"); break;
      case "revert": if (confirm("Revert all edits to this example?")) revert([e.id], "Reverted to original"); break;
      case "discard": if (confirm("Discard this added example?")) revert([e.id], "Discarded"); break;
      case "copy-id": copyText(e.id, "ID copied"); break;
      case "copy-output": copyText(J.stringify(humanOutput(e), null, 2), "Output JSON copied"); break;
      case "reset-tags": update(e.id, { tags: { topic_id: null, problem_id: null, backend: null } }, "Tags reset to auto"); break;
      case "edit-output": startEdit("output"); break;
      case "edit-prompts": startEdit("prompts"); break;
      case "cancel-edit": cancelEdit(); break;
      case "save-output": saveOutput().catch(() => {}); break;
      case "save-prompts": savePrompts().catch(() => {}); break;
      case "save-ctx": saveConvText(S.editing.old, $("#ctx-editor").value).catch(() => {}); break;
      case "format-json": {
        const ta = $("#output-editor");
        try { ta.value = J.stringify(J.parse(ta.value), null, 2); ta.dispatchEvent(new Event("input")); } catch { toast("Cannot format invalid JSON", true); }
        break;
      }
    }
  });
  $("#detail").addEventListener("toggle", ev => {
    if (!ev.target.dataset.captureDetails) return;
    S.captureDetails ||= {};
    S.captureDetails[ev.target.dataset.captureDetails] = ev.target.open;
  }, true);
  $("#detail").addEventListener("change", async (ev) => {
    if (ev.target.matches("[data-turn-note]")) { await reviewCaptureTurn(ev.target.dataset.turnNote, {notes: ev.target.value}); return; }
    const csel = ev.target.closest("[data-ctag]");
    if (csel) {
      // Same cascade as a single row, applied to every step of the conversation.
      const key = csel.dataset.ctag;
      const tags = { [key]: csel.value || null };
      const pool = convLiveIds().map((id) => S.byId.get(id));
      if (key === "topic_id" && csel.value) {
        const ops = problemsOfTopic(csel.value);
        if (ops.length === 1 && pool.some((x) => x.tags.problem_id !== ops[0])) { tags.problem_id = ops[0]; tags.backend = null; }
        if (!ops.length) { tags.problem_id = null; tags.backend = null; }
      }
      if (key === "problem_id") tags.backend = null;
      await bulk({ tags }, "Tags saved", pool.map((x) => x.id));
      return;
    }
    const sel = ev.target.closest("[data-tag]");
    if (!sel) return;
    const key = sel.dataset.tag;
    const tags = { [key]: sel.value || null };
    if (key === "topic_id" && sel.value) {
      const ops = problemsOfTopic(sel.value);
      const e = current();
      if (ops.length === 1 && e.tags.problem_id !== ops[0]) { tags.problem_id = ops[0]; tags.backend = null; }
      if (!ops.length) { tags.problem_id = null; tags.backend = null; }
    }
    if (key === "problem_id") tags.backend = null;
    await update(S.currentId, { tags }, "Tags saved");
  });
  $("#detail").addEventListener("keydown", (ev) => {
    if (ev.target.id === "label-input" && ev.key === "Enter" && ev.target.value.trim()) {
      const e = current();
      update(e.id, { labels: [...e.labels, ev.target.value.trim()] }, "Label added");
    }
    if (ev.target.id === "clabel-input" && ev.key === "Enter" && ev.target.value.trim()) {
      const label = ev.target.value.trim();
      bulk({ labels_add: [label] }, `Label "${label}" added`, convLiveIds());
    }
  });
  $("#detail").addEventListener("focusout", (ev) => {
    if (ev.target.dataset.turnNote) { reviewCaptureTurn(ev.target.dataset.turnNote, {notes: ev.target.value}); return; }
    if (ev.target.id === "notes-input") {
      const e = current();
      if (e && ev.target.value !== e.notes) update(e.id, { notes: ev.target.value }, "Notes saved");
    }
  });

  // coverage & changes clicks
  $("#coverage-view").addEventListener("click", (ev) => {
    if (ev.target.id === "cov-filtered") { S.coverageFiltered = ev.target.checked; renderCoverage(); return; }
    const cell = ev.target.closest("[data-heat]");
    const impl = ev.target.closest("[data-impl]");
    const q = ev.target.closest("[data-q]");
    const lin = ev.target.closest("[data-lineage]");
    if (cell) {
      const [p, s] = cell.dataset.heat.split("|");
      S.facetSel = { problem: new Set([p]), schema: new Set([s]) };
    } else if (impl) {
      const [op, b] = impl.dataset.impl.split("|");
      S.facetSel = { problem: new Set([op]), backend: new Set([b]) };
    } else if (q) {
      S.facetSel = {};
      S.query = `"${q.dataset.q}"`;
      $("#search").value = S.query;
    } else if (lin) {
      S.facetSel = { lineage: new Set([lin.dataset.lineage === "—" ? NONE : lin.dataset.lineage]) };
    } else return;
    hideTip();
    S.rendered = 0;
    setView("browse");
    refreshAll();
  });
  $("#coverage-view").addEventListener("mousemove", (ev) => {
    const cell = ev.target.closest("[data-heat]");
    if (!cell) return hideTip();
    const [p, s] = cell.dataset.heat.split("|");
    const rows = S.examples.filter((e) => !e.deleted && (e.tags.topic_id || NONE) === p && e.schema === s && (!S.coverageFiltered || S.visibleSet.has(e.id)));
    const tr = rows.filter((e) => e.split === "train").length;
    showTip(ev, `<div>${esc(p === NONE ? "(untagged)" : topicName(p))}</div><div class="muted">${esc(STAGE_LABEL[s])} · ${esc(STAGE_HELP[s])}</div>
      <div><b>${rows.length}</b> example${rows.length === 1 ? "" : "s"} · ${tr} train · ${rows.length - tr} validation</div>`);
  });
  $("#coverage-view").addEventListener("mouseleave", hideTip);
  $("#changes-view").addEventListener("click", (ev) => {
    if (ev.target.id === "changes-export") return openExport();
    const undo = ev.target.closest("[data-undo]");
    if (undo) { ev.stopPropagation(); revert([undo.dataset.undo], "Change undone").then(renderChanges); return; }
    const open = ev.target.closest("[data-open]");
    if (open && S.byId.has(open.dataset.open)) {
      setView("browse");
      S.showDeleted = true;
      $("#deleted-toggle").checked = true;
      refreshAll();
      select(open.dataset.open, { scroll: true });
    }
  });

  // dialogs
  $("#add-body").addEventListener("input", (ev) => {
    const id = ev.target.dataset.btext || ev.target.dataset.bjson;
    if (!id || !B) return;
    bSet(id, ev.target.value);
    if (ev.target.dataset.bjson) bValidate(id);
    renderAddSummary();
  });
  $("#add-body").addEventListener("change", (ev) => {
    const t = ev.target;
    if (!B) return;
    if (t.id === "b-clarify") { B.clarify = t.checked; B.preview = null; renderBuilder(); }
    else if (t.id === "b-split") B.split = t.value;
    else if (t.dataset.gp === "graph") { B.graph.pick = t.value; B.preview = null; renderBuilder(); }
    else if (t.dataset.gp === "domain") { B.graph.domain_id = t.value; B.preview = null; }
    else if (t.dataset.btag) {
      B.tags[t.dataset.btag] = t.value;
      if (t.dataset.btag === "topic_id") { const ops = problemsOfTopic(t.value); B.tags.problem_id = ops.length === 1 ? ops[0] : ""; }
      if (t.dataset.btag !== "backend") B.tags.backend = "";
      renderBuilder();
    }
  });
  $("#add-body").addEventListener("click", (ev) => {
    if (!B) return;
    const tpl = ev.target.closest("[data-btpl]");
    if (tpl) { builderTemplate(tpl.dataset.btpl); return; }
    const del = ev.target.closest("[data-bfu-del]");
    if (del) { removeFollowup(+del.dataset.bfuDel); return; }
    if (ev.target.closest('[data-bact="preview"]')) { previewUnderstanding(); return; }
    if (ev.target.closest('[data-gp-act="upload"]')) {
      uploadPickedGraph($("#add-body")).then((pick) => { if (pick && B) { B.graph.pick = pick; B.preview = null; renderBuilder(); } });
      return;
    }
    if (ev.target.closest('[data-bact="add-fu"]')) {
      B.followups.push(newFollowup());
      renderBuilder();
      $(`[data-btext="fu${B.followups.length - 1}-msg"]`)?.focus();
    }
  });
  $("#add-form").addEventListener("submit", (ev) => { if (ev.submitter?.value === "default") submitAdd(ev); });
  $("#graph-form").addEventListener("submit", (ev) => { if (ev.submitter?.value === "default") submitGraphDialog(ev); });
  $("#graph-body").addEventListener("click", (ev) => {
    if (!ev.target.closest('[data-gp-act="upload"]') || !graphDialog) return;
    uploadPickedGraph($("#graph-body")).then((pick) => {
      if (!pick) return;
      graphDialog.pick = pick;
      graphDialog.domain_id = $('#graph-body [data-gp="domain"]').value;
      $("#graph-body").innerHTML = graphPickerHtml(graphDialog);
    });
  });
  $("#dataset-settings-btn").addEventListener("click", openDatasetSettings);
  $("#account-btn").addEventListener("click", (ev) => { ev.stopPropagation(); toggleAccountMenu(); });
  document.addEventListener("click", (ev) => { if (!ev.target.closest(".account")) toggleAccountMenu(false); });
  $("#account-menu").addEventListener("click", (ev) => {
    const act = ev.target.closest("[data-account]")?.dataset.account;
    if (!act) return;
    toggleAccountMenu(false);
    if (act === "users") openUsers();
    if (act === "password") { $("#password-form").reset(); $("#password-dialog").showModal(); $("#pw-current").focus(); }
    if (act === "logout") signOut();
  });
  $("#password-form").addEventListener("submit", (ev) => { if (ev.submitter?.value === "default") changePassword(ev); });
  $("#users-body").addEventListener("click", usersAction);
  $("#users-body").addEventListener("change", usersAction);
  $("#dataset-settings-form").addEventListener("submit", (ev) => { if (ev.submitter?.value === "default") saveDatasetSettings(ev); });
  $("#ds-delete").addEventListener("click", deleteDataset);
  $("#export-form").addEventListener("submit", (ev) => { if (ev.submitter?.value === "default") submitExport(ev); });
  $("#export-include-legacy").addEventListener("change", renderExportSummary);

  // keyboard
  document.addEventListener("keydown", (ev) => {
    const tag = ev.target.tagName;
    const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || ev.target.isContentEditable;
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
      if (S.editing) {
        ev.preventDefault();
        ({ output: saveOutput, prompts: savePrompts, convq: saveConvQuestion, ctx: () => saveConvText(S.editing.old, $("#ctx-editor").value),
          next: saveNextStep })[S.editing.kind]().catch(() => {});
      }
      return;
    }
    if (ev.key === "Escape") {
      if ($("dialog[open]")) return;
      if (S.editing) { cancelEdit(); return; }
      if (typing) { ev.target.blur(); return; }
      if (S.mode === "conv" && S.rowView && S.view === "browse") { backToConv(); return; }
      $("#facets").classList.remove("open");
      return;
    }
    if (typing || ev.ctrlKey || ev.metaKey || ev.altKey || $("dialog[open]")) return;
    const conversation = currentConv();
    if (S.mode === "conv" && !S.rowView && S.view === "browse" && conversation?.live.some(e => e.capture)) {
      const turns = captureTurns(conversation), index = S.chatTurns?.[conversation.key] || 0;
      const key = turns[index][0].capture.turn_id || turns[index][0].group;
      if (["j", "k"].includes(ev.key)) { ev.preventDefault(); focusCaptureTurn(index + (ev.key === "j" ? 1 : -1)); return; }
      if (["a", "f", "r"].includes(ev.key)) { ev.preventDefault(); reviewCaptureTurn(key, {review: {a: "approved", f: "needs_fix", r: "rejected"}[ev.key]}); return; }
      if (ev.key === "e") { ev.preventDefault(); const row = turns[index].find(isPlan) || turns[index][0]; S.currentId = row.id; startEdit("output", row.id); return; }
    }
    const e = current();
    switch (ev.key) {
      case "/": ev.preventDefault(); $("#search").focus(); $("#search").select(); break;
      case "j": case "ArrowDown": if (S.view === "browse") { ev.preventDefault(); move(1); } break;
      case "k": case "ArrowUp": if (S.view === "browse") { ev.preventDefault(); move(-1); } break;
      case "[": if (S.view === "browse") { ev.preventDefault(); moveStep(-1); } break;
      case "]": if (S.view === "browse") { ev.preventDefault(); moveStep(1); } break;
      case "x":
        if (S.mode === "conv" && S.convKey) {
          const ids = convIds(S.convKey);
          const all = ids.every((id) => S.selected.has(id));
          ids.forEach((id) => (all ? S.selected.delete(id) : S.selected.add(id)));
          renderList(true);
        } else if (e) { S.selected.has(e.id) ? S.selected.delete(e.id) : S.selected.add(e.id); renderList(true); }
        break;
      case "e": if (e) { ev.preventDefault(); startEdit("output"); } break;
      case "q": if (e) { ev.preventDefault(); startEdit(S.mode === "conv" && !S.rowView ? "convq" : "prompts"); } break;
      case "c": if (e) duplicateConversation(convKeyOf(e)); break;
      case "n": ev.preventDefault(); openAdd(); break;
      case "1": case "2": case "3": case "4": if (e) update(e.id, { review: REVIEW_ORDER[+ev.key - 1] }, `Review → ${REVIEW[REVIEW_ORDER[+ev.key - 1]].label}`); break;
      case "Delete": if (e) update(e.id, e.deleted ? { deleted: false } : { deleted: true }, e.deleted ? "Restored" : "Deleted (restorable until export)"); break;
      case "?": $("#help-dialog").showModal(); break;
      case "g": setView(S.view === "coverage" ? "browse" : "coverage"); break;
    }
  });
  window.addEventListener("beforeunload", (ev) => { if (S.editing) { ev.preventDefault(); ev.returnValue = ""; } });
}

// ------------------------------------------------------------------ boot
// Display names and groups come from dataset-names.json; the path stays in the tooltip.
function datasetOptions(list) {
  const option = (d) => `<option value="${esc(d.key)}" title="${esc([d.description, isAdmin() ? d.path : null].filter(Boolean).join("\n"))}">${esc(d.name || (isAdmin() ? d.path : "Dataset"))} · ${d.rows.toLocaleString()} rows</option>`;
  const groups = new Map();
  for (const d of list) {
    if (!groups.has(d.group || "")) groups.set(d.group || "", []);
    groups.get(d.group || "").push(d);
  }
  return [...groups].map(([label, items]) => (label
    ? `<optgroup label="${esc(label)}">${items.map(option).join("")}</optgroup>` : items.map(option).join(""))).join("")
    + `<option value="${NEW_DATASET}">＋ New empty dataset…</option>`;
}
const NEW_DATASET = "__new_dataset__";

function openNewDataset() {
  $("#dataset-form").reset();
  $("#dataset-location").textContent = `${S.meta?.data_root || "<data root>"}/studio-datasets/`;
  $("#dataset-dialog").showModal();
  $("#dataset-name").focus();
}
async function submitNewDataset(ev) {
  ev.preventDefault();
  const name = $("#dataset-name").value.trim();
  if (!name) return toast("Give the dataset a name", true);
  if (S.editing && !confirm("Discard unsaved edits?")) return;
  try {
    const r = await api("/api/new-dataset", { name, description: $("#dataset-description").value });
    $("#dataset-dialog").close();
    S.datasets = r.datasets;
    $("#dataset-select").innerHTML = datasetOptions(S.datasets);
    resetForDataset();
    await loadExamples();
    toast(`Created "${r.dataset.name}". Add conversations with ＋ Add.`);
  } catch (err) { fail(err); }
}
// Selection, filters and caches belong to one dataset.
function resetForDataset() {
  S.currentId = null; S.convKey = null; S.rowView = false;
  S.selected.clear(); S.facetSel = {}; S.facetFilter = {}; S.editing = null; S.contextCache.clear();
  S.query = ""; $("#search").value = "";
}

async function loadExamples() {
  const d = await api(`/api/examples?show_legacy=${S.showLegacy ? 1 : 0}`);
  S.dataset = d.dataset;
  if (!!S.captureRole !== !!d.capture_role || (!d.capture_role && S.outputMode === "chat")) S.outputMode = d.capture_role ? "chat" : "tree";
  S.captureRole = d.capture_role;
  renderAccount();
  $("#sort-select").value = S.sort;
  S.examples = d.examples.map(prepare);
  S.byId = new Map(S.examples.map((e) => [e.id, e]));
  S.conversations = d.conversations || {};
  S.convContext = new Map();
  S.graphs = null;
  // Which stages this dataset has at all decides what "complete" means for it.
  S.stagesPresent = new Set(S.examples.filter((e) => !e.deleted).map((e) => e.schema));
  $("#dataset-select").value = d.dataset.key;
  // Admins, and whoever created a dataset in the studio, may rename or delete it.
  $("#dataset-settings-btn").hidden = d.dataset.layout !== "studio" || !(isAdmin() || d.dataset.created_by === S.me?.username);
  refreshAll();
  const hash = decodeURIComponent(location.hash.slice(1));
  const convHash = hash.startsWith("c=") ? hash.slice(2) : null;
  if (convHash && S.mode === "conv" && S.convs.has(convHash)) selectConv(convHash, { scroll: true });
  else if (convHash && S.convs.has(convHash)) select(S.convs.get(convHash).steps[0].id, { scroll: true });
  else if (hash && S.byId.has(hash)) select(hash, { scroll: true });
  else renderDetail();
}

async function init() {
  applyTheme(store.get("theme", null));
  bind();
  try {
    const [ds, meta] = await Promise.all([api("/api/datasets"), api("/api/meta")]);
    S.datasets = ds.datasets;
    S.meta = meta;
    S.me = meta.me;
    renderAccount();
    for (const family of meta.catalog.families || []) S.families.set(family.id, family);
    for (const p of meta.catalog.topics) S.topics.set(p.id, p);
    for (const o of meta.catalog.problems) S.problems.set(o.id, o);
    $("#dataset-select").innerHTML = datasetOptions(ds.datasets);
    fillBulkSelects();
    if (ds.current) await loadExamples(); else showNoDataset();
  } catch (err) {
    fail(err);
    $("#status-strip").textContent = "Could not load: " + err.message;
  }
}
// A studio can start with no dataset at all; it offers to create one.
function showNoDataset() {
  S.dataset = null;
  S.examples = [];
  S.byId = new Map();
  $("#dataset-settings-btn").hidden = true;
  $("#status-strip").innerHTML = "<span>No dataset is open.</span>";
  const why = isAdmin() ? "There are no datasets yet." : "You do not have access to any dataset yet. Ask an admin, or create your own.";
  $("#list").innerHTML = `<div class="empty-list">${why}<br><button class="btn primary small" data-new-dataset>＋ New empty dataset</button></div>`;
  $("#detail").innerHTML = '<div class="empty-detail"><p>Create a dataset to start writing conversations.</p><p><button class="btn primary" data-new-dataset>＋ New empty dataset</button></p></div>';
}
window.DatasetStudio = { state: S };  // handy for debugging in the console
init();
