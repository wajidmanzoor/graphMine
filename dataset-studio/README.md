# Dataset Studio

## Student capture review and Expert corrections

Students open **My GraphMine conversations** to review their own questions.
Supervisors (`admin`) can review every student's captures, including students
who have not signed in to Studio. Owners and admins can also grant named
reviewers access to review and notes, or editors access to correct targets.

Each conversation opens as an ordered page of real user turns. Its header
shows the graph, dataset, student, date, counts and a collapsed Cypher query.
Each turn shows the route, readable plan, backend/runtime, calculation choice,
original answer and named facts, its own feedback, and any expert revision.
Feedback commands and calculation clicks do not become questions.

Use the review bar and note on each turn. Training targets live in a collapsed
**Training rows: Route · Plan · Answer** section. Unedited rows show **Model
output** once, with their review status. An expected output exists only after a
human changes the target. Corrected rows show **Model output → corrected** with
a side-by-side diff of changed fields and the editor's name. **Revert to model
output** clears the correction. Corrected rows show **Corrected**; a reviewer can
explicitly choose **Needs fix** afterward to request another correction. Rejected
rows retain their Rejected status. Turn and conversation statuses use the same
rules as the list and facets: any Rejected wins, then any unresolved Needs fix;
all Approved or Corrected means **Ready**; otherwise **Unreviewed**.
Saved-fact answers and deterministic calculation choices have explicitly
labelled targets derived from recorded evidence. They are not invented model
calls. Concept answers say **No calculation in this turn**.

There is one public plan format, **workflow plan v1**, shared with Expert mode:

```json
{"version":1,"device":"auto","steps":[{"id":"step_1","problem":"maximum-clique","input":{"input":"main"},"parameters":{},"bindings":{}}]}
```

**Copy plan** copies exactly this format. Expert rejects response wrappers and
positional model transport keys such as `arguments`. The original model
exchange remains immutable capture evidence; historical plans and earlier
corrections are converted to the public format for review and export.

To repair a wrong answer:

1. Choose **Edit plan** on that turn in GraphMine, edit in Expert mode, approve
   and run. The revision belongs to that turn. If the turn reused another
   turn's saved workflow, its correction forks that workflow in the same
   conversation, keeping the other turn's result unchanged.
2. In Studio, compare the changed fields under **Expert revision 2** and read
   the revised answer below the original answer. Hashes are under an admin-only
   **Audit** toggle.
3. On the Plan training row, choose **Use approved plan as expected output**.
   One click validates and saves it as **Corrected**.
   **Use expected route from feedback** resolves problem IDs, titles and catalog
   aliases, including `louvain` → `community-detection`. Open **Edit** to choose a
   problem manually in the grouped picker. If an expert changes the calculation problem,
   the Route row also becomes Needs fix and offers **Use approved plan's problem
   as expected route**. These actions do not execute a calculation.
4. Review the turn. Staleness is a warning, counted separately from errors. A
   Route correction only makes its Plan stale when their effective problems
   disagree. **Apply route problem to plan** repairs that mismatch using the same
   parameter reset as the editor. An answer from an uncorrected execution stays
   stale; an expert answer that ran the matching corrected plan is fresh.
   A stale answer stays visible as evidence and cannot be
   approved without an explicit admin override. An override expires when its
   upstream correction changes.

`j`/`k` focus the next/previous turn; `a`/`f`/`r` approve, mark Needs fix, or
reject that turn; `e` edits its target. Students do not see server paths or
capture audit internals. Reviews and edits record their actor.

Route and Plan editors share a problem button and searchable popover. Each Route
editor has one grouped picker; non-editing rows show their current value and
available source buttons. Source buttons disappear when their value matches the
current target or draft. Every one-click save closes affected editors, including
the Plan when applying a Route correction. **Suggested**
uses feedback, an approved Expert revision, and a recorded non-top student choice
when available. The model's original family opens first, with descriptions,
guarantees and a **model’s choice** marker. Other families open with one click.
Search covers titles, IDs, aliases and descriptions across all families; type to
search, use ↑/↓ and Enter to choose, or Esc to close without cancelling the edit.

Changing a Plan's problem resets its literal parameters from the recorded contract:
required defaults are filled, optional parameters stay omitted with default hints,
and a note lists dropped parameters. Input and bindings stay intact; incompatible
references are flagged for repair in Advanced JSON. The Route checkbox applies
the same reset to its turn's first Plan step, validates both targets, and saves
them together. When a recorded variant is missing, fields come from the saved
catalog if available; otherwise a message points to Advanced JSON and parameters
remain empty. The existing `/api/validate` contract remains authoritative, so
catalog fallback does not make an unsupported plan valid.

The shared Studio helper `resolveProblem(text)` returns an ID or `null`.
`resolveProblem(text, true)` returns `{problem, confidence, candidates}` for
suggestions: scores below 0.85 show up to three possible matches. The local
alias vocabulary includes Louvain/Leiden, maximal cliques and PageRank; no model
or GraphMine request is needed for resolution.

The calculation options appear in recorded rank order with human problem
titles, match/score and parameters when available. Studio highlights the chosen
rank, non-top choices, parameter changes, and turns with no choice. Extra
recorded candidates are under **Also considered**. The **Options shown** facet
filters 1 / 2 / 3 cards; header counts count turns once. A non-top choice offers
**Use chosen option as expected route** on the Route row. Missing fields say
**not recorded**.

The answer paragraph appears once, preferring the captured display snapshot,
then answer text/lead, then fact statements. Only missing text is reconstructed
from facts. **Facts used** deduplicates content and contains readable fact chips
and recorded tables/charts, with rational scores shown as decimals. Member IDs
use names when an explicit mapping exists anywhere in the capture. Otherwise
Studio shows a hidden-ID count and a separate reveal toggle. Saved-result
answers with wrong-problem feedback carry **Answered from old result**, counted
once per turn in the header.

Feedback is labeled and ordered as Rating, Right analysis, Tags, Note, Research
note, Expected answer and Correction. Right analysis displays **Yes** or a
negative **No** chip; only missing values are omitted. Expected text suggests a
Route change only when it confidently resolves to a different problem. The same
problem or a named parameter links to the Plan; concept and unresolved feedback
show their text alone. Source labels use recorded form/command evidence when
available; older ambiguous captures say **form / command**.

The review store keeps immutable `model_output` and nullable `expected_output`.
Canonical JSON equality clears a copy back to `null`; only a different human
target is Corrected. Corrections record `edited_by`, `edited_at`, and
`edit_source` (`manual`, `approved_plan`, `feedback_route`, or `chosen_option`).
Loading a dataset migrates its older review journal once, appending corrected
and cleared counts to `target-migrations.jsonl` in that dataset's workspace.
Capture messages are never rewritten by this migration.

Each effective row also exposes `target_revision`, a monotonic integer from its
append-only journal history. Editors capture it on opening (including the linked
Plan), and submit `expected_target_revision` alongside `expected_revision`.
Conflicts return HTTP 409: **This row was changed after you opened the editor.
Reload to see the latest.** Reload opens the latest saved target. Batches check
every version before writing any row. New journal states store the counter;
older states derive it from existing history without a rewrite, including full
reverts. Annotation/review writes also increment it. The existing
`target_version: 1` is a format marker and is unchanged.

`needs_fix_after_correction` records an explicit later Needs fix review. A new
different correction clears it. Older corrected rows without this field are
treated as Corrected; their former Needs fix labels did not distinguish an
automatic label from a later review. Reviewers may reassert Needs fix. The
read-only `review_status` exposes the derived status without changing the
editable review enum.

Studio never calls GraphMine or executes a plan. The retired `studio_engine`
entry points reject replay requests for every dataset. Both applications use
local schema/conversion helpers and exchange capture files; no trainer reader
is implemented. Sync merges by capture ID, preserves reviews and never removes
rows just because a source log is absent. Legacy captures are badged and excluded
from export unless the reviewer opts in. Old captures receive stable turn IDs
by event order or workflow ID when deterministic; historical choice-click turns
are merged into their question. `capture-state.json` reports legacy rows/turns,
recovered turns/events, unresolved turns, and retained rows whose logs are absent.

For an explicit recovery from an intact Studio capture archive, preview first:

```bash
PYTHONPATH=agent:dataset-studio python dataset-studio/studio_recovery.py \
  --archive /backup/graphmine-captures__ACCOUNT_ID \
  --destination /workspace/graphmine-captures/graphmine-captures__ACCOUNT_ID \
  --account-id ACCOUNT_ID
```

Add `--apply` to merge the validated missing IDs. Archive row/schema hashes and
account boundaries are checked before writing. Existing rows and review journals
stay in place; repeat recovery adds nothing. Restored rows remain Legacy capture,
because an archive without its original event log cannot verify every historical
turn association. Plans are projected to public workflow v1 locally while raw
model exchanges remain unchanged. Studio's importer and recovery command share
a filesystem lock. Stop Studio first if recovering with an older server that
does not use this lock. `recovery-log.jsonl` records counts and the archive hash.

Run the focused checks from the repository root (use an environment with the
agent dependencies, pytest, and Selenium; browser cases use local Firefox):

```bash
PYTHONPATH=agent:python/graphmine python -m pytest -q agent/tests/test_workflow_plan.py agent/tests/test_training_capture.py agent/tests/test_studio_exchange.py agent/tests/test_analytics_answers.py agent/tests/test_analytics_parameter_choices.py agent/tests/test_expert_correction_browser.py
PYTHONPATH=agent:python/graphmine python -m pytest -q dataset-studio/tests
```

Tests use temporary datasets and local test servers. They need local sockets;
no production database, model server or GPU is required for the focused capture
and Studio cases. The Expert browser test uses deterministic execution to check
the real UI, API, approval and answer lifecycle. Native algorithm tests also need
a matching Python runtime, library and validation evidence:

```bash
GRAPHMINE_RUNTIME_REPOSITORY=/path/to/certified-runtime \
GRAPHMINE_ANALYTICS_PYTHON=/path/to/runtime-venv/bin/python \
GRAPHMINE_NATIVE_LIBRARY=/path/to/libgraphmine_runtime.so \
PYTHONPATH=agent:python/graphmine python -m pytest -q agent/tests/test_analytics_workflows.py agent/tests/test_analytics_planning.py agent/tests/test_workflow_templates.py
```

This workspace's development checkout has no built runtime, and using the
available evidence against its existing `tools/validate_families.py` fails the
source-hash check. Verification used the existing sibling
`graphMine-runnable-problems-20261124` runtime, whose CPU evidence validates all
82 operations, with the current development agent source. The verification gate,
runtime, backend policy and evidence were not changed. GPU-specific cases still
require their configured hardware and verified runtime.


A local web app for reviewing GraphMine datasets. Student reviewers normally
open their automatically synced **My GraphMine conversations** dataset.
It retains two workflows:

- **Review** end-to-end conversations: every training row generated for one
  question on one graph, shown in the order a live GraphMine chat happens, where
  you can review and correct each step. Admins can also tag and delete steps.
- **Legacy authoring (admins)** writes examples locally. Examples without captured
  model inputs export to `needs-context.jsonl`. Create execution evidence in
  GraphMine; Studio never generates or runs it.

Legacy planner steps are `RouteDecision` (**Understanding**), `PlanDraft`
(**Planning**) and `TurnDecision` (**Follow-up check**); analyst steps are
`GroundedNarrative` (**Analyst answer**). Current analytics contracts are
`AnalyticsRoute`, `AnalyticsPlan`, `AnalyticsPlanNormalized`, and
`AnalyticsAnswer`; validation uses the selected repository's production schema
builders with the example's runnable problem, input and fact context.

There is no build step and no CDN: a standard-library Python server and static
files. Exact-integer JSON and answer Markdown rendering share local agent assets;
neither application calls the other's API.

For the installed shared server, use the [environment workflow](../docs-internal/ENVIRONMENTS.md).
It supplies separate storage and ports for production, development, and testing.
The commands below are for a standalone local instance.

## Run

```bash
cd dataset-studio
./run.sh users add NAME --admin   # once: the first admin (asks for a password)
./run.sh                          # http://127.0.0.1:8877/, then sign in
./run.sh --port 9000
./run.sh --host 0.0.0.0           # reachable from other machines
```

`run.sh` uses the containing GraphMine repository and its `.venv/bin/python`
when available. `GRAPHMINE_REPO` can select another checkout. The interpreter
imports local schema and plan conversion helpers for strict validation. It does
not start an agent or execution engine. Unknown or unavailable schemas cannot
be approved or exported as training rows.

Options: `--repo` (default the containing GraphMine repository), `--data-root` (default
`<repo>/.graphmine-learning`), `--workspace` (default `./workspace`), `--host`
(default `127.0.0.1`), `--port` (default `8877`).
The default data root is created on first startup. An explicitly supplied
`--data-root` must already exist.

## GraphMine conversations: automatic capture sync

Sign in with your GraphMine account and open **My GraphMine conversations**.
Studio reads your capture files automatically on each request. Each successful
model call retains its exact input and output, along with the answer, feedback,
calculation cards shown and chosen, and readable plan approvals for every revision. Feedback
arriving later updates the review context without replacing edits or reviews.
Studio does not call GraphMine to run or rerun captured conversations.
Owners, explicitly named reviewers/editors, and supervisors can open a capture dataset.

The default review queue puts corrections first, then wrong analyses, low answer
quality (including legacy ratings), failure tags, other feedback, notes, and
unannotated rows. Filters include each failure tag, **Right analysis? No**, and
**user skipped top card**. Dataset counts report real user turns with each failure tag.

Students see current analytics contracts. Admins can enable **Show legacy steps**
to view old contracts and their authoring tools. Legacy-only datasets stay out of
students' pickers unless an admin explicitly enables **Allow legacy steps** for
that dataset under **Users and access → Change access**. Existing legacy data,
reviews, and export formats are retained.

## Admin import for outside or legacy files

Automatic capture sync is the normal path. **Import analytics** is admin-only
and accepts existing GraphMine exchange JSON files of at most 4 MiB. Before
creating a row, Studio checks the admin's own synced captures by workflow ID,
session/turn identity, or result hash. A match opens the existing row with
**already in your captures dataset**; it creates no duplicate or replacement
review. Other accounts' captures are never searched.

The current GraphMine UI has no standard handoff action. An admin can enable
**Enable legacy Dataset Studio download for outside files** in account settings
and download an already-reviewed workflow using **Download for Dataset Studio**.
For outside files, open or create an authorized Studio dataset, import the file,
and inspect **Review & evidence**. Reimporting an identical outside exchange
returns its existing row.

The handoff exports `AnalyticsPlanNormalized` rows under `sft/workflow/`. These
contain the normalized named-step workflow and a prompt derived from the reviewed
question and contracts. They are not a capture of the planner's original model
request or its positional `AnalyticsPlan` response format. Keep this adapter
separate when preparing model training. The legacy replay engine does not execute
these rows; changed plans must be executed and reviewed in the analytics workspace.

Exports preserve the full bounded result, original review, input fingerprints,
source attribution, local author/editor, reviewed revision and content hash in
`annotations.jsonl`, with per-file hashes in `manifest.json`. Unknown historical
authors remain unknown. Portable hashes verify integrity; they do not authenticate
an external file's claimed author, prove that an imported result was executed,
or check whether the upstream review was revoked after download. Local review
remains required. The HTTP export checks owner access, revision, review status,
result and implementation before downloading. It never runs a model or calculation.

Every example save, bulk edit, revert and export supplies the revisions shown in the UI.
A stale request returns HTTP 409 without writing. Content edits clear approval;
notes alone retain a matching review. Edits to analytics questions, plans or
context also invalidate their execution evidence. Invalid rows and stale reviews
are excluded from training export. Approved-only export is enabled by default;
analytics rows always require a current local approval. The export dialog retains
its opening revision snapshot, so changes from another tab require reopening it.

Run the isolated integration checks (requires the current checkout's test tools
and local Firefox/geckodriver for browser cases):

```bash
PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest -q tests
```

These checks use temporary datasets and controlled saved evidence. They do not
exercise native or GPU execution or call a model. `GRAPHMINE_REPO` can select an
older checkout for legacy work; current analytics integration requires the new
`graphmine_agent.analytics_studio` module. The shared lossless JSON browser helper
is served from the selected repository.

## Sign-in, users and access

Everyone signs in. There are two roles:

| Role | Can |
| --- | --- |
| **admin** | Open every dataset; create users and admins, decide which datasets each user may open, reset passwords, disable or remove accounts (**Users and access…** in the account menu, top right) |
| **user** | Open the datasets granted to them; create their own datasets (they get access automatically) |

Anyone can create a dataset. Renaming or deleting one (**⋯** next to the picker)
is for admins and for the person who created it. Every change is recorded with
who made it: the History tab and the Changes view show it.

Each person has their own open dataset; two people working on the same dataset
see each other's changes after a refresh.

From the command line (useful for the first admin, or a forgotten password):

```bash
./run.sh users add NAME [--admin]   # asks for the password twice (or reads one line from stdin)
./run.sh users passwd NAME          # reset a password; signs that person out
./run.sh users list
./run.sh users delete NAME
```

How it is kept safe:

- **Passwords** are stored only as salted PBKDF2-SHA256 hashes (310,000
  iterations), in `workspace/auth/users.json`. The folder is readable by its
  owner only, and git ignores `workspace/`.
- **Sessions** are random tokens in an HttpOnly, SameSite=Strict cookie, valid
  for 7 days. Only their SHA-256 is saved (`workspace/auth/sessions.json`), so
  a restart keeps people signed in.
- **Logins:** five wrong passwords for one name lock it for 5 minutes. Changing
  a password, disabling or removing an account signs that person out. There is
  always at least one active admin.
- **Requests:** every data request must be JSON from a signed-in session, which
  keeps other web pages from acting for someone. The studio serves plain HTTP,
  so on an untrusted network put it behind HTTPS (for example an SSH tunnel or
  a reverse proxy).
- **Leaks:** templates and the case-graph library only draw from datasets the
  person may open.

## Your GraphMine conversations

GraphMine saves every question its users ask: the exact messages each model
call received, the raw response, the plan, the result, the answer and every
note, rating or correction (`graphmine_agent/capture.py`). Point the studio at
GraphMine's data root and each GraphMine user can review their own questions here:

```bash
GRAPHMINE_AGENT_DATA_ROOT=/data/labdata/wajid/graphmine_data/store ./run.sh
# For the rest of the group, over the network: HTTPS is required, GraphMine's certificate works
GRAPHMINE_AGENT_DATA_ROOT=... ./run.sh --host 0.0.0.0 --tls-certfile graphmine.crt --tls-keyfile graphmine.key
```

- **Sign in** with the GraphMine username and password. The studio checks them
  against GraphMine's account store read-only, on every sign-in, so a changed
  password or disabled account applies here too. A GraphMine password never
  signs in to a studio account of the same name; a studio account is linked
  only when both passwords match.
- Capture datasets are private until an owner or admin explicitly grants a
  named reviewer or editor. There is no automatic admin access or password
  takeover; permissions are listed and revocable under **Users and access**.
- **One conversation per GraphMine session**, with a Chat page for each question:
  Route → Plan → GraphMine runs → Answer. Expert revisions stay on that turn.
  Chat shows the graph, calculations, answer the person saw and feedback.
  Filter by **User feedback**
  (corrections, low ratings) to review the questions that went wrong first.
- **Each step is one training row**: the system and user messages exactly as
  GraphMine sent them, and the model's raw output (for plans, the positional
  format the model emits) as the stored target. Human plan views use workflow plan v1. **Edit output** changes only the target.
  An edit is checked against the contract GraphMine held the model to, so a
  plan naming an unknown problem or missing argument cannot be approved.
- **Edits flow forward.** Downstream rows are stale only when the correction
  makes their effective input inconsistent. Matching Route/Plan problems and
  revised answers from the matching corrected plan remain fresh.
  Review the stale inputs before an admin override, or revert the earlier edit.
- **New questions appear** on your next request. Captures are append-only, so
  your reviews and edits are kept; the studio copies them into its workspace
  (`workspace/graphmine-captures/`, owner-only) and keeps edits in the journal.

## Conversations

The list shows **Conversations** by default (switch to **Rows** for one entry
per training row). A conversation reads like the chat:

1. User question → **Understanding** → **Planning**
2. If Understanding asks for more information: the question GraphMine shows the
   user → the user's reply → **Understanding** → **Planning**
3. A boxed *retry after a failed attempt*, if the pipeline made one
4. ⚙ GraphMine runs the plan → **Analyst answer**
5. Boxed alternatives: *other requests to the analyst*, then *follow-up
   messages*, each one Follow-up check → (Understanding → Planning →) Analyst answer

A user message appears only when it changes. Earlier turns are context, not
trained: the question GraphMine asks and GraphMine's replies are shared by the
steps after them, so **Edit** on one of them updates every copy.

How steps are placed:

- **Clarifications.** The pipeline stores one clarification as two cases
  (`-business-ambiguous` + `-business-resolved`, or `-clarification-first` +
  `-clarification-reply`). The studio joins them by the exact opening question
  on the same graph source.
- **Follow-ups.** A step is a follow-up when its history already holds a
  finished answer, or when it is a Follow-up check. Earlier turns alone do not
  decide it, because production also sends the planner's messages as history to
  the main analyst answer.

**Progress.** Each conversation has one status, shown on its header and as a
filter:

| Status | Meaning |
| --- | --- |
| Needs understanding / Needs planning | That step is missing |
| Ready to run | The plan is ready; GraphMine has not run it in the studio yet |
| Needs analyst answer | GraphMine has run (or, for data that cannot be replayed, the plan is ready) |
| Waiting for the user's reply | The last step asks the user for information |
| Refused | The agent refuses (unsupported request or plan) |
| Complete | The conversation has its analyst answer |

A stage only counts when the dataset has that kind of step at all. For example,
a routing-only dataset is complete after Understanding. A dataset made in the
studio expects every stage. The end of the main path shows the matching
**Next** card, described below.

Each step has its own review buttons and **Edit output** (editors and owners).
Admins also have **Delete** (restorable
until export) or **Discard** (steps written here), and **Details →** with its
model input, diff and history. Tags, review and labels at the top apply to every
step. Editing the question (`q`) updates it in every step that uses that
wording. **Duplicate** (`c`) copies a whole conversation; original steps keep
their model context, so the copy is a good start for a variation.

## Writing examples locally

Admins can create an empty dataset and use **Add** to write examples, load a
recorded template, or add missing steps. These actions only edit local data.
Examples without captured inputs remain in `needs-context.jsonl`; Studio does
not synthesize a production prompt or calculate facts. Ask the question and
make Expert corrections in GraphMine to obtain complete execution evidence.

## Browse, coverage and changes

| View | Features |
| --- | --- |
| **Browse** | Filters with live counts: model, split, stage, expected outcome, single/multi-turn, asks for more info, progress, family, topic, problem, implementation, review, labels, validation, changes, tag source, variant, graph source. Sort by file order, question, problem, issues, recently edited or output length. In Conversations mode a count is a number of conversations. |
| **Step details** | One step: earlier turns, the final user message and the highlighted training target. Tabs: *Model context* (the payload, system prompt and, for steps written here, the replayed history and whether it is current), *Diff vs original*, *History*. |
| **Tag** | Topic (documentation), runnable problem and implementation (auto-detected; manual overrides are marked and **Reset to auto** clears them), review state, labels and notes. |
| **Bulk** | Select conversations or rows to set tags, review state or split, add a label, delete or restore. |
| **Coverage** | Stat tiles, a problem × stage heatmap over all catalog problems, examples per implementation, most reused questions, graph sources and their splits. |
| **Changes** | Every pending change; open or undo each one. |
| **Export** | Writes a new dataset version (below). |

Light and dark themes follow the OS, or toggle with ◐. The layout works down
to phone width.

### Search syntax

Free text matches the question, turns, output JSON, notes, labels, tags and ID.
Field filters match by substring and can be combined; prefix one with `-` to
exclude it:

```
op:k-core  problem:clique  impl:gleiden  stage:PlanDraft  split:validation
model:analyst  review:needs_fix  label:checked  status:needs_information
progress:ready  progress:"needs analyst"  progress:waiting  kind:new
lineage:email-eu-core  variant:custom_chart  id:dual-0004
has:clarify  has:turns  has:errors  has:warnings  has:notes  has:manual  has:edits
-split:train   "exact phrase"
```

### Keyboard

`j`/`k`: turns in captured conversations; `a`/`f`/`r`: review the focused turn.

`/` search · arrows: conversations (rows in Rows mode) · `[`/`]`
steps · `x` select · `e` edit the focused output · `q` edit the question · `c`
duplicate the conversation · `n` add a conversation · `1`–`4` review ·
`Del` delete/restore · `Ctrl+S` save · `Esc` cancel or leave step details ·
`g` coverage · `?` help.

## Where data goes

Pipeline datasets are never modified. The studio keeps everything for them in
`workspace/<dataset>/`: the edit journal, conversation settings for steps
added there, replay files and exports.

A dataset made in the studio keeps everything in its own folder,
`<data root>/studio-datasets/<name>/`:

| Path | Contents |
| --- | --- |
| `studio-dataset.json` | Name, description, creation time |
| `journal.jsonl` | Every step, as the complete state after each change |
| `conversations.json` | Each conversation's graph and domain |
| `graphs/` | Graphs used by its conversations (library copies and uploads) |
| `engine/context/` | The last build of each conversation: every step's model input, the next steps' inputs, the facts, the agent's reports |
| `engine/runs/` | Cached GraphMine results, keyed by plan, graph and binary |
| `exports/` | Exports |

Deleting a studio-made dataset moves its folder to `studio-datasets/.deleted/`;
move it back to restore it.

**Export** writes `<exports>/<name>/`:

| File | Contents |
| --- | --- |
| `sft/<planner\|analyst\|workflow>/<split>.jsonl` | Standard chat `messages` rows. Unchanged message content is preserved. Edited legacy outputs use canonical serialization, and question edits also update exact copies inside the hidden payload. Rows with no captured input remain outside training exports. Normalized analytics workflows use the separate `workflow` adapter. |
| `sft-index.jsonl` | Row identity, file, row number, `row_sha256`, source graph, `conversation`, `origin` (original / annotated / edited / clone / studio-replay) and the source row's hash |
| `annotations.jsonl` | Tags, review state, labels, notes, authorship, reviewed content/revision, analytics execution evidence and prior Studio attribution retained across export/import cycles |
| `excluded.jsonl` | Ineligible row IDs, review/correction state and reasons, including rejected, needs fix without correction, unreviewed, and default-excluded legacy captures |
| `needs-context.jsonl` | Steps written here without a current model input, with the `reason` (not built, not reached by the last build, changed after it) and their `conversation` |
| `changes.jsonl` | The full edit journal |
| `manifest.json` | Base dataset, options, counts, warnings, and SHA-256 plus size of every file |

Targets are `expected_output ?? model_output`, and only Approved or Corrected
rows are eligible. Rejected, deleted and explicitly reflagged Needs fix rows are
excluded. Stale warnings remain an export gate unless a current admin override
applies. Existing
schema, approval-revision, evidence and stale-context checks still apply.
Corrected training rows also carry `rejected_output` with the original model
output and correction attribution for preference training. The dialog and export
manifest report approved / corrected / excluded counts. **Include legacy
captures** is off by default; enabling it does not bypass validation or review.

**Training with an export:** `agent/graphmine_agent/learning/dual_finetune.py`
checks its own `provenance.json` format and does not read this export
directly. Pass the export through the learning pipeline (or add a reader for
this manifest) instead of hand-writing a provenance file.

## Notes and limits

- **Detected datasets:** any folder under the data root (depth ≤ 3) with
  `sft-index.jsonl` + `sft/` (reusable layout), `provenance.json` +
  `train.jsonl` (older flat layout), or `studio-dataset.json` (made in the
  studio). Model, runtime and hidden folders are skipped.
- **Names:** the picker shows names and groups from `dataset-names.json`, keyed
  by path. Folders are never renamed, so journals and training paths stay valid.
  Restart after editing that file. Datasets made in the studio carry their own
  name.
- **Execution evidence:** retained captures and old build reports can be reviewed;
  new results must be produced in GraphMine.
- **Open dataset:** each person has their own; all of one person's tabs share it.
- **Splits:** "This question text also appears in another split" is
  informational. The held-out unit is the graph source, and a step written here
  takes its conversation's graph as its source.
- **Annotations:** labels, review state and tags are annotations. Training rows
  change only when the question, turns, output or split change.
