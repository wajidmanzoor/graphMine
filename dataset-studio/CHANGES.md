# Correction state and capture display — 2026-12-04

All source changes are confined to `dataset-studio/`. The regression fixture has
three turns: a concept answer; a k-core calculation with expert revision 2 using
`requested_k: 3`; and a saved-fact answer followed by expert revision 3 using
`community-detection`.

- All six one-click correction/revert actions close affected editors and reload
  their saved state. Route corrections that apply to Plan save both targets
  together. Stale editor submissions return HTTP 409 with the requested conflict
  text and a Reload button; a changed linked Plan prevents either row from saving.
- The grouped picker is the only Route problem chooser and appears only in Edit.
  Source buttons appear only when their values differ from the current target or
  draft. The approved-Plan action disappears once the effective Plan matches.
- Corrected rows show Corrected. A subsequent explicit Needs fix review remains
  possible, and Rejected takes precedence. Turn headers, list rows, facets and
  counts share derived statuses; all Approved/Corrected yields Ready. The duplicate
  feedback-derived Needs fix chip is gone.
- Staleness compares effective Route/Plan problems and the plan that produced
  each answer revision. Matching corrections stay fresh. Mismatches explain the
  problem difference and offer Apply route problem to plan with parameter reset.
  Old answers remain stale; matching executed revisions are fresh. Stale is a
  separately counted warning and still gates export without a current override.
- False Right analysis feedback renders as a negative No chip, true as Yes;
  only null/missing values disappear. The recorded feedback boolean fields were
  audited for falsy-value handling.
- Original and expert answers prefer captured display text, then text/lead or
  readable statements, with a fact-based fallback only when text is absent.
  Facts deduplicate by content; aggregate chips show Groups, Largest sizes and
  Vertices instead of raw returned-count strings.
- Expected-answer hints use the shared problem resolver: a different problem
  suggests a Route correction, the same problem/parameters links to Plan, and
  unresolved or concept feedback shows its text without a route hint.
- Feedback has ordered Rating, Right analysis, Tags, Note, Research note,
  Expected answer and Correction labels, with subtle source labels. The bare
  corrected-answer sentinel is suppressed.
- Concept turns with no Plan show No calculation in this turn, omit backend and
  calculation options, and retain only Route and Answer training rows.

Validation: **93 Dataset Studio tests passed**. The three-turn fixture adds six
backend tests and sixteen Firefox cases covering all nine requested behaviors,
all six one-click actions, stale-tab replay, linked-Plan conflicts, migration and
full-revert counters, and export eligibility. Existing regressions pass with
assertions updated for the requested status, picker and feedback behavior.
JavaScript syntax and diff checks passed. Light and dark screenshots were
checked for the negative feedback chip and the readable revision/fact display.

## Stored target versions and migration

New journal states store `target_revision`, a monotonic integer equal to the
row's append-only journal revision. Every write, including annotations and
reviews, advances it. Effective rows derive it from journal history, so legacy
states and full reverts cannot reset it; loading old rows requires no rewrite or
new capture format. The older `target_version: 1` remains the target format marker.

Editors pin `target_revision` when opened and send `expected_target_revision`
with `expected_revision`. Both single and batch saves check it before writing.
Older API clients may still use their pinned `expected_revision`; missing or
stale versions are rejected. The exact target conflict is: “This row was changed
after you opened the editor. Reload to see the latest.”

`needs_fix_after_correction` distinguishes a subsequent explicit review from an
earlier/automatic Needs fix label. A different correction clears the marker.
Legacy corrected rows lack this distinction and display Corrected; a reviewer
can set Needs fix again. `review_status` is derived and read-only. Explicitly
reflagged corrections are excluded from export. Export annotations include the
new version and review fields; immutable captures and model outputs are unchanged.

## Needs GraphMine change

Existing `feedback.saved` captures usually identify the source as `user`, which
does not distinguish the form from `/rate`, `/analysis` or `/feedback`. Studio
uses explicit source evidence and recognizable `/note` and `/correct` records;
ambiguous records display “form / command”. Exact attribution for every item
requires GraphMine to capture a form/command discriminator. No GraphMine or
capture-format changes are included here.

# Family-grouped correction picker — 2026-12-04

Route and Plan corrections now use one keyboard-accessible popover. Suggested
problems come from feedback, approved Expert plans and recorded non-top choices.
The model's original family is expanded first; other families show counts and
expand on demand. Titles, IDs, descriptions, aliases and guarantee labels are
searchable, with matching text highlighted in light and dark themes.

Changing a problem resets literal parameters using the recorded variant, fills
required defaults, omits optional defaults, and lists dropped parameters. Input
and bindings remain unchanged and incompatible references are flagged. The
Route checkbox uses the same reset and validates both targets before saving
them together. Missing variants use saved catalog parameter metadata or an
Advanced JSON message; the existing validation contract is unchanged.

`resolveProblem(text)` returns the best ID or null; its scored form,
`resolveProblem(text, true)`, includes confidence and up to three candidates.
Ambiguous feedback shows alternatives. Studio's aliases cover Louvain/Leiden,
maximal cliques and PageRank without a model call.

Validation: **71 Dataset Studio tests passed**, including four new Firefox
cases for grouping, suggestions, search, keyboard focus, reset/default behavior,
atomic Route/Plan saving, catalog fallback and invalid references. JavaScript
syntax and diff checks passed. A plan copied from the real editor was submitted
unchanged to GraphMine's Expert API using an isolated triangle graph and the
deployed native CPU runtime: it completed and returned the expected single
three-vertex maximal clique. All source changes remain in `dataset-studio/`.

# Dataset Studio review fixes — 2026-12-04

All source changes in this release are under `dataset-studio/`. Studio reads
local captures and catalog/schema helpers; it does not call GraphMine, rerun
calculations, change capture formats, or change student/supervisor access.

## Human corrections and export

- Unedited and approved rows show one immutable model output. Expected output
  is null until a person changes it; canonical equality clears a redundant copy.
- Corrected rows show a diff of changed fields and the editor's name. Correction
  source and timestamp are recorded. Revert clears the correction. Needs fix
  without correction has a warning and repair actions; rejected rows show the
  original output. Corrected chips and review facets distinguish these states.
  A later upstream change cannot replace an explicit Rejected status.
- Exports use expected output when present, otherwise model output, and admit
  only Approved or Corrected rows. Existing schema/evidence/staleness checks
  still apply. `excluded.jsonl` explains omissions; corrected rows retain the
  model output as `rejected_output`. Summary counts separate approved,
  corrected, and excluded rows. Legacy capture inclusion requires opting in.

The production-workspace rehearsal loaded all nine captured account folders:
47 current rows before recovery. The idempotent journal migration preserved
**1 corrected target and cleared 0 copied targets**; other accounts needed no
target migration. These are measured counts, not estimates based on UI labels.
The regression fixture also verifies **1 corrected / 1 cleared**, then **0 / 0**
on the second load. Per-dataset `target-migrations.jsonl` records actual runs.

## Recorded choices and readable evidence

- Rank-ordered options use catalog titles and show recorded scores, match,
  parameters, chosen rank, non-top selection, and parameter differences. Partial
  choice events retain the earlier shown cards and tolerate extra fields.
  Additional candidates are collapsed under Also considered. No-choice turns
  identify a later expert replacement when that revision is recorded.
- Options shown 1 / 2 / 3 facets, list chips and unique-turn header counts work
  from recorded choices. Non-top selections can correct the Route target with
  `edit_source: chosen_option`.
- The answer paragraph appears once; Facts used contains readable values and
  displays. Rational scores become decimals. Explicit ID/name mappings from
  captured answers/results/displays replace Neo4j IDs; unknown IDs stay behind
  a reveal toggle with a member count.
  The reader also checks bounded captured result files within the same account,
  verifies their recorded hash, and never follows a path into another account.
- Feedback expected values resolve IDs, human titles and catalog aliases,
  including louvain → community-detection. Resolved routes have a one-click
  correction; unresolved values have a searchable problem picker.
- An expert revision that changes the problem flags the Route row and offers
  the approved problem as its expected route. Saved-result answers with a
  wrong-problem signal receive Answered from old result and a header count.
  Saved-result provenance can come from the recorded plan when the answer
  omitted it; a later expert answer is not relabelled as a saved result.

The current and recovered wajid dataset contains **3 turns with only one option,
0 recorded non-top choices, and 2 answers from an old result**. The browser
fixtures independently exercise non-top choices, two/three-card alternatives,
expert replacements, and all correction sources.

## Dataset size, legacy turns and recovery

The reduction was caused by the earlier explicit account-history deletion on
2026-12-03, which removed **94 Studio rows / 67 question groups**, along with
the corresponding GraphMine capture logs. It was not an account-filter leak or
sync replacing the index. The 67 count represented question groups; those 94
rows came from **26 conversations**, not 67 conversations.

Before recovery, the active capture directory held three conversations with
**22 rows / 7 question turns**: 10 successful model calls and 12 targets derived
from recorded plans/answers. Every active successful call ID was present.
The original deleted session JSONL files were absent, but the Studio capture
archive `before-deploy-20261203T171133Z` retained all 94 rows and their schemas.

`studio_recovery.py` validates the complete archive's row and schema hashes,
checks account ownership and conflicting IDs, then merges only missing IDs into
separate immutable adapter files. Recovery of that archive was rehearsed with
**94 added / 0 overlapping**, giving **116 rows / 74 question groups / 29
conversations**. Current review journals stayed byte-for-byte unchanged during
the merge, all recovered plans validated as public workflow v1, and a second
recovery added **0** rows. Source GraphMine JSONL hashes were unchanged.

Sync remains a merge by capture ID and retains rows whose source logs disappear.
Sync and recovery now share a process lock; changed indexes invalidate the open
dataset even when source-log fingerprints have not changed. Unicode capture
fingerprints use the capture writer's canonical form, fixing false integrity
warnings without changing model messages or hashes.

The 94 restored rows retain a Legacy capture badge because their archived
grouping cannot be rechecked against the deleted event logs. Together with 15
current legacy rows, wajid has **109 legacy rows / 72 legacy question groups**.
Missing backends, execution revisions or candidate fields remain Not recorded.
They are not reconstructed from guesses.

For the nine active account folders, deterministic reader recovery associated
**3 events with 1 legacy turn** by event order/workflow identity. Wajid's five
current legacy turns already had explicit IDs, so their recovered-turn count is
**0**. Old-format rows still carry the legacy badge even when their IDs exist.
`capture-state.json` reports these counts separately from archive recovery.
Late legacy feedback uses its recorded workflow identity before falling back
to the most recent answered turn.

## Validation

The complete Dataset Studio suite passed: **65 tests**, including real Firefox
cases. JavaScript syntax checks and `git diff --check` passed as well.

Backend tests cover canonical targets, idempotent migration, edit attribution,
revert, export exclusions/preference pairs, feedback aliases, choice merging,
legacy event association, expert route changes, old-result warnings, and
non-destructive sync. Archive tests cover repeated recovery, Unicode evidence,
review preservation, invalid hashes/paths, conflicts and account boundaries.
Real Firefox tests cover options/facts/corrections, facets, unresolved feedback,
unchanged public-plan copying, legacy export control, and existing review flows.

## Needs GraphMine change

- Show at least two calculation options when alternatives exist. Studio can
  only display how many cards GraphMine recorded.
- Record hidden candidates and their outcome, including enough parameter
  context to explain why a candidate was shown, selected, replaced or failed.
- Re-route follow-up requests that need a new calculation instead of answering
  from old saved results. The two observed old-result turns are now visible in
  Studio; changing that behavior belongs in GraphMine.
- Validate the expected problem when feedback is captured. Studio resolves
  known IDs/titles/aliases locally, but cannot repair absent or ambiguous
  capture-time intent automatically.
