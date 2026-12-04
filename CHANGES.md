# 2026-12-04 — Conversation captures and turn review

- Capture every real question, including answers from saved facts. Card selection
  stays on the originating turn. Feedback targets the latest answered turn by
  default and appears as one saved-feedback line. Expert corrections preserve
  the original answer and belong only to the turn being corrected.
- Dataset Studio now shows all turns, their facts and feedback, changed expert
  plan fields, and per-turn reviews. Training targets are collapsed. Approved
  plans and expected routes can be validated and saved in one click. Copy plan
  uses the same workflow v1 JSON accepted by GraphMine Expert mode.
- Students retain their own captures and explicit shares; supervisors see all
  captures. Studio's replay engine is retired. Schema checks are local, with no
  calls to GraphMine and no trainer reader.
- Capture schema is now `graphmine-capture-v2`. Added `workflow.plan` evidence,
  explicit `turn_id`, `answer_source`, saved facts, public plan hashes, revision,
  `model`/`expert` attribution, approval identity/time, and named fact values.
  Original model exchanges remain intact. Studio assigns stable IDs to old
  turns, merges historical choice clicks, and exposes normalized plan targets.
- The reported **94 → 7 row** drop followed the explicitly requested deletion
  of wajid's conversations. The deleted dataset contained 94 rows covering
  **67 question IDs**, rather than 67 distinct conversations; the newer data
  covered two conversations. Separately, sync rebuilt its index from available
  source logs and could lose entries when logs disappeared. Sync now merges by
  capture ID and retains previously imported rows and review edits.
  A read-only migration audit reconstructs the current two conversations into
  15 training rows across five real turns; the extra rows come from previously
  omitted recorded plans and answers.
- Added the two-question regression before the fix, plus capture migration,
  feedback, copy/validate/Expert round-trip, access, and browser checks. Browser
  coverage includes one-click corrections, per-turn notes/review, shortcuts,
  and light/dark rendering.
