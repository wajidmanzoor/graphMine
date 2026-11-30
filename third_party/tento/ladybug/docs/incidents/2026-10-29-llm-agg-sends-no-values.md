# Incident: `llm_agg` sent the model no values

**Date:** 2026-10-29
**Status:** Resolved in this fork (not reported upstream)
**Severity:** High (wrong results: every `llm_agg` answer from a real model was made up)
**Component:** LLM semantic operators — `bindLlmCall` in `src/function/llm/llm_functions.cpp`, `LlmRuntime::requestBatch` in `src/function/llm/llm_runtime.cpp`

---

## Summary

Since M3 phase 1 (commit `724fed91c9`, 2026-10-07), a request lists each row's inputs under the names in `LlmPromptTemplate::inputNames`. `llm_agg` sets `prompt.inputs = {"values"}` when it binds, but it left `inputNames` empty. Every group was therefore sent as `{"id":0}`, without its values. The model still answered, so the query returned plausible summaries of nothing. The `mock` models read the inputs directly instead of the request text, so the tests did not notice.

---

## Impact

- Every `llm_agg` call with a real model, from 2026-10-07 until the fix. `llm()` and `llm_generate` were not affected.
- Example (`docs/llm_quickstart.md`, a small database with three reviews of *Heat*, Gemini 2.5 Flash): the summary was "Critics are divided on the new album, with some hailing it as innovative and others dismissing it as uninspired". For *Up* it was "The play received mixed reviews". After the fix: "Critics are divided, with some praising it as a masterpiece and others criticizing it as the worst heist movie in years, ...".
- No evaluation was affected. The only experiment with `llm_agg` (`eval_m2f.py` S12) ran on 2026-10-03, before the change. The M3 and M5 evaluations did not use `llm_agg`.
- **How we found it:** while checking the queries of `docs/llm_quickstart.md` with Gemini, the summaries did not match the reviews. A local stub server in place of OpenRouter captured the request:

```
Every row is one group. Its input field `values` is the list of all values in that group.
...
Rows:
[{"id":0}]
```

---

## Root cause

```cpp
// bindLlmCall, before the fix
if (kind == llm::LlmTaskKind::AGGREGATE) {
    prompt.inputs = {"values"};
}

// LlmRuntime::requestBatch (since M3 phase 1)
for (auto j = 0u; j < prompt.inputNames.size(); ++j) {
    message += "," + jsonQuote(prompt.inputNames[j]) + ":" + (*batch[k].inputs)[j];
}
```

M3 phase 1 added `inputNames` beside `inputs`. `LlmPromptTemplate::parse` fills both from the `{{...}}` placeholders. `llm_agg` has no placeholders and sets `inputs` by hand after parsing, so its `inputNames` stayed empty, and the loop that writes the rows wrote nothing.

The tests use `mock`, which answers from `batch[k].inputs` without building the request text (`<n> values` was right). So no test covered what the request text says.

---

## Timeline

- **2026-10-07:** M3 phase 1 (request rows name their inputs; commit `724fed91c9`).
- **2026-10-29:** Found while writing `docs/llm_quickstart.md`, confirmed with a captured request, and fixed.

---

## Resolution

- `bindLlmCall` sets `prompt.inputNames = {"values"}` together with `prompt.inputs`.
- A row's input fields are written by one helper, `inputFields(prompt, inputs)`. Both the request text and `mock:echo` use it.
- `mock:echo` now answers an `llm_agg` group with the group's input fields as the request carries them, e.g. `{"values":["Great acting and music","Awful pacing, boring plot"]}`. Before the fix this would have been `{}`.
- Test: `LlmSemanticOperators` in `test/test_files/function/llm.test` checks that echo.

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*"
```

Full regression (`ctest -j 10`): 2,881 of 2,882 passed. The one failure, `AnonymousParquetDeleteReload`, failed before this change.

---

## Lessons learned

- If a test model skips the code that builds the request, the tests cannot see what a real model is sent. Test models should get their inputs from the same code as the request (`inputFields`), and at least one test per input shape should check them.
- When a struct gains a field that runs parallel to another (`inputs` and `inputNames`), every place that sets one must set the other. A place that sets the field by hand after the parser has run is easy to miss.
- Check new request formats against a real or stub endpoint. `scripts/llm/sim_llm_server.py --request-log` records the input fields of every request.

---

## References

- `src/function/llm/llm_functions.cpp` (`bindLlmCall`), `src/function/llm/llm_runtime.cpp` (`inputFields`, `LlmRuntime::requestBatch`)
- `test/test_files/function/llm.test` (`LlmSemanticOperators`)
- `docs/llm_quickstart.md` §4.6 (`llm_agg` on the small database), §4.8 (`mock:echo` of a group)
