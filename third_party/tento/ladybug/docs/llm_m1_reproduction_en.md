# M1 Semantic Operators: Testing and Reproduction Steps

This document describes how to verify M1 (function-level LLM semantic operators) on LadybugDB, including commands, expected output, and the measured results from 2026-09-29.
For a description of the features, see [llm_semantic_operators.md](llm_semantic_operators.md) (in Chinese) in the same directory.

## Code version

| Item | Value |
|---|---|
| Repository | Private repository [zacharyzhijun/francis](https://github.com/zacharyzhijun/francis) (renamed from semladybug on 2026-10-10), checked out locally at `~/Desktop/iPDb`, branch `main` |
| Layout | `ipdb/`: files from the original iPDb repository; `ladybug/`: LadybugDB source + M1 changes; `explorer/`: the Ladybug Explorer web UI |
| LadybugDB baseline | Commit `d7225cea5` (version 0.21.0) of https://github.com/LadybugDB/ladybug |
| M1 change status | Committed with `Initial import` and pushed to `main` on francis |
| Model | `google/gemini-2.5-flash` on OpenRouter |
| Data | SemanticMovies, the dataset used in the iPDb paper, in the `ipdb/` directory: `~/Desktop/iPDb/ipdb/benchmark/semantic_benchmark/data` |

The M1 changes add `src/function/llm/`, `src/include/function/llm/`, `test/test_files/function/llm.test`, `scripts/llm/`, and `docs/llm_*.md`, and modify 8 core files (function registration, `ScalarFunction::isExpensive`, constant folding, and 5 `llm_*` settings). All of these paths are relative to `ladybug/`. See [llm_m1_changes_en.md](llm_m1_changes_en.md) for the full list.

## Setup (one time only)

### 1. API key

Add this line to `~/.zshrc`, then **open a new terminal**:
```bash
export OPENROUTER_API_KEY=sk-or-...
```
Ladybug reads the key from the `OPENROUTER_API_KEY` (or `LLM_API_KEY`) environment variable and never writes it into query plans or the database. We recommend setting a spending limit on this key in OpenRouter.

### 2. Build

Building requires CMake, Ninja (`brew install ninja`), and OpenSSL 3 (`brew install openssl@3`). The first full build takes about 6 minutes (on a 10-core Mac); after that, changes to a few files only need an incremental build.

```bash
cd ~/Desktop/iPDb/ladybug
make test-build-release EXTRA_CMAKE_FLAGS="-DBUILD_SHELL=TRUE"
```

Build outputs:
- Command-line shell: `build/release/tools/shell/lbug`
- e2e test runner: `build/release/test/runner/e2e_test`

If you only changed source files, an incremental build is enough:
```bash
cmake --build build/release --config Release -j 10
```

## Step 0: Check the environment

```bash
cd ~/Desktop/iPDb/ladybug
git -C ~/Desktop/iPDb branch --show-current   # main (the francis repository)
echo ${OPENROUTER_API_KEY:+key is set}        # key is set
ls build/release/tools/shell/lbug
mkdir -p ~/lbug_data                          # keep databases outside the repository
```

## Step 1: Automated tests (free)

The tests use only the offline `mock` model, so they need neither network access nor a key.
```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="function~llm.*"
```
**Expected output**: `[  PASSED  ] 1 test.`

The tests cover semantic selection, STRUCT output and field access, LIST + UNWIND, `llm_agg`, `llm_generate`, NULL handling, deduplication and batch counting, model configuration via macros, the call limit, and argument checking.

Rules of the mock model:
- BOOLEAN: true if the input contains a negative word (bad, awful, boring, worst, etc.);
- STRING: the first word of the input (`llm_agg` returns `<n> values`);
- INT64: the byte length of the input;
- LIST<STRING>: all words of the input, lowercased.

## Step 2: Try the four semantic operators on a small example (about 3 calls)

```bash
build/release/tools/shell/lbug ~/lbug_data/demo.lbdb
```
Paste the following at the `lbug>` prompt. Each statement ends with `;`, so you can paste several at once:
```cypher
CREATE NODE TABLE Review(id INT64 PRIMARY KEY, text STRING);
CREATE (:Review {id: 1, text: 'An absolute masterpiece, I loved every minute.'}),
       (:Review {id: 2, text: 'Dull, predictable and far too long.'}),
       (:Review {id: 3, text: 'An absolute masterpiece, I loved every minute.'});

// Semantic selection (BOOLEAN output)
MATCH (r:Review) RETURN r.id, llm('google/gemini-2.5-flash', 'is the sentiment of {{r.text}} {negative BOOLEAN}') AS negative;

// Multiple outputs: the result is a STRUCT
MATCH (r:Review) RETURN r.id, llm('google/gemini-2.5-flash', 'extract the {tone STRING} (one word) and a {score INT64} from 1 to 10 of {{r.text}}') AS info;

// Have the LLM generate a table
CALL llm_generate('google/gemini-2.5-flash', 'list three US film maturity ratings as {label STRING} with a short {description STRING}') RETURN *;

// Usage statistics: reset to zero after each read
CALL llm_usage() RETURN *;
```

**Expected output** (measured on 2026-09-29):

| Query | Result |
|---|---|
| Semantic selection | 1 → False, 2 → True, 3 → False |
| STRUCT output | `{tone: positive, score: 10}`, `{tone: negative, score: 2}`, `{tone: positive, score: 10}` |
| Generated table | Three rows, G, PG, and PG-13, each with a description |
| `llm_usage` | `calls=3, input_rows=6, llm_rows=4, cache_hits=2, failed_rows=0` |

`llm_rows=4` because texts 1 and 3 are identical, so each query sends that text only once. This is deduplication at work.

Type `:quit` to exit.

## Step 3: Load SemanticMovies (about 15 seconds)

```bash
python3 scripts/llm/load_semantic_movies.py \
  --source ../ipdb/benchmark/semantic_benchmark/data \
  --out ~/lbug_data/semantic_movies \
  --lbug build/release/tools/shell/lbug \
  --db ~/lbug_data/semantic_movies.lbdb
```
**Expected output**:
```
movies=4999 people=178472 worked_on_edges=279903 reviews=91258
wrote CSVs and load.cypher to .../semantic_movies
loaded into .../semantic_movies.lbdb
```

The graph schema is shown below. Columns ending in `_gt` are ground truth, used only for evaluation; **do not** put them in prompts:
```
Movie(id, title, runtime, plot, genre_gt, lang_gt)
Person(id, name, gender)
Review(id, text, critic, top_critic, created_on, sentiment_gt)   -- 35,921 NEGATIVE / 55,337 POSITIVE
(Person)-[:WORKED_ON {role, note}]->(Movie)   MANY_MANY
(Review)-[:REVIEWS]->(Movie)                 MANY_ONE
```

To rebuild the database, delete `~/lbug_data/semantic_movies.lbdb` (and the `.wal` file of the same name, if there is one), then rerun this step.

## Step 4: Query real data (about 3 calls)

```bash
build/release/tools/shell/lbug ~/lbug_data/semantic_movies.lbdb
```
```cypher
// 4a. Reviews of Titanic: compare the model's judgment with sentiment_gt
MATCH (m:Movie) WHERE m.title = 'Titanic'
MATCH (r:Review)-[:REVIEWS]->(m)
WITH r ORDER BY r.id LIMIT 100
RETURN r.sentiment_gt AS truth,
       llm('google/gemini-2.5-flash', 'is the sentiment of the movie review {{r.text}} {negative BOOLEAN}') AS negative,
       substring(r.text, 1, 50) AS text;
CALL llm_usage() RETURN calls, input_rows, llm_rows;

// 4b. Extract the genre from the plot and compare it with genre_gt
MATCH (m:Movie) WHERE m.plot IS NOT NULL
WITH m ORDER BY m.id LIMIT 5
RETURN m.title, m.genre_gt, llm('google/gemini-2.5-flash', 'what is the main {genre STRING} (one word) of the movie with plot {{m.plot}}') AS genre;

// 4c. Semantic aggregation: summarize all reviews of a movie in one sentence
MATCH (m:Movie)<-[:REVIEWS]-(r:Review) WHERE m.title = 'Titanic'
RETURN m.title, count(r) AS reviews, llm_agg(r.text, 'google/gemini-2.5-flash', 'summarize in one sentence what the critics think: {summary STRING}') AS summary;
```

**Expected output** (measured on 2026-09-29):
- **4a**: 12 rows. 3 reviews have no text, so the model result is empty (NULL; these rows are not sent to the model). The judgments for the other 9 all match truth. Usage is `calls=1, input_rows=9, llm_rows=9`.
- **4b**:

  | m.title | m.genre_gt | genre |
  |---|---|---|
  | 'Neath Canadian Skies | Western | Western |
  | -30- | Drama | Drama |
  | ...All the Marbles | Comedy | Comedy |
  | ...Around | Drama | Drama |
  | 06/05 | Mystery & thriller, Drama | Thriller |

- **4c**: `Titanic | 12 | Critics generally praise the film for its character-driven storytelling, ...`, using 1 call.

Don't exit yet; continue with Step 5.

## Step 5: Observe M1's "always push down" behavior (free, mock only)

> ⚠️ This step **must use `'mock'`**. With the semi-mask disabled, a real model would make more than 5,000 calls.

```cypher
CALL llm_max_calls=100000;

// 5a. Disable the semi-mask: the LLM predicate applies to a full scan of Review
CALL enable_semi_mask=false;
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
CALL llm_usage() RETURN calls, input_rows;

// 5b. Enable the semi-mask (the default)
CALL enable_semi_mask=true;
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
CALL llm_usage() RETURN calls, input_rows;

// 5c. Inspect the physical plan
EXPLAIN MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
```

**Expected output** (measured on 2026-09-29):

| | calls | input_rows |
|---|---|---|
| 5a semi-mask disabled | 5,248 | 83,706 |
| 5b semi-mask enabled | 1 | 9 |

In the 5c plan, the `_LLM_CALL(...)` in `FILTER[1]` sits directly on Review's `SCAN_NODE_TABLE[0]`; on the right-hand side, `SEMI_MASKER[7]` passes the ids of the reviews reachable from Titanic to that scan.

**Interpretation**: In M1, an LLM predicate that references only one node variable is always placed on that node's scan, i.e., it is "always pushed down" (`src/planner/plan/plan_join_order.cpp:383-385`). This query is cheap only thanks to the hash join's SIP semi-mask, and whether the semi-mask is used is a cost-based decision that does not know LLM calls are expensive (`src/planner/plan/append_join.cpp:41`: it is disabled when the probe side is more than 5 times larger than the build side). M2 will make the planner account for LLM cost itself.

> **Update (2026-09-30, M2c)**: since M2c, the default value of `semantic_placement` is `cost`, so the planner accounts for LLM cost itself. In 5a, with the semi-mask disabled, the predicate is automatically placed after the join, and the result becomes `calls=1, input_rows=9`; 5b is unchanged. To reproduce the M1 results above, first run `CALL semantic_placement='pushdown';`. See [llm_m2_changes_en.md](llm_m2_changes_en.md) for details.

## Step 6: Observe the flat-input problem (free)

```cypher
// 6a. LLM evaluated in RETURN after the join: the input is flat, so each call has only 1 row
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' RETURN r.id, llm('mock', 'is {{r.text}} {negative BOOLEAN}');
CALL llm_usage() RETURN calls, input_rows;

// 6b. Insert WITH ... ORDER BY ... LIMIT to accumulate the results before evaluating
MATCH (m:Movie) WHERE m.title = 'Titanic' MATCH (r:Review)-[:REVIEWS]->(m) WITH r ORDER BY r.id LIMIT 100 RETURN r.id, llm('mock', 'is {{r.text}} {negative BOOLEAN}');
CALL llm_usage() RETURN calls, input_rows;
```

**Expected output**: 6a gives `calls=9, input_rows=9` (9 rows, 9 calls); 6b gives `calls=1, input_rows=9`.

**Interpretation**: `llm()` batches only within a single vector (up to 2048 rows). After a join the input is often flat, with only 1 row per vector, so nothing can be batched.

> **Update (2026-09-30, M2b)**: this problem is solved by `semantic_batching` (on by default): 6a now also gives `calls=1, input_rows=9`. Run `CALL semantic_batching=false;` to reproduce the M1 results above. See [llm_m2_changes_en.md](llm_m2_changes_en.md) for details.

Type `:quit` to exit.

## Step 7: Accuracy evaluation (about 12 calls)

```bash
python3 scripts/llm/eval_semantic_movies.py \
  --lbug build/release/tools/shell/lbug \
  --db ~/lbug_data/semantic_movies.lbdb --limit 200
```

**Measured results** (2026-09-29, `google/gemini-2.5-flash`, first 200 reviews by `Review.id`):
```
model=google/gemini-2.5-flash reviews=200 batch_size=16 threads=16
accuracy=0.911 precision=0.744 recall=0.842 f1(negative)=0.790 unanswered=8
confusion: tp=32 fp=11 tn=143 fn=6
usage: calls=12 input_rows=192 llm_rows=192 cache_hits=0 failed_rows=0 prompt_tokens=8610 completion_tokens=2220
wall_time_s=1.9
```
- `unanswered=8` counts reviews with no text, which by design are not sent to the model; it does not mean model calls failed (`failed_rows=0`).
- The model's answers vary slightly from run to run, so your numbers may differ a little.
- Tunable parameters: `--limit` (sample size), `--batch-size` (rows per request), `--threads` (concurrent requests), `--model` (switch models).

## Clearing data (optional)

The steps above create these files under `~/lbug_data`:

| Path | Size (measured) | What it is |
|---|---|---|
| `~/lbug_data/demo.lbdb` | about 128K | The small example database from Step 2 |
| `~/lbug_data/semantic_movies.lbdb` | about 42M | The movie graph database loaded in Step 3 |
| `~/lbug_data/semantic_movies/` | about 33M | The intermediate CSVs and `load.cypher` generated by the load script |

A Ladybug database is a single file, so there are two ways to clear the data.

### Option 1: Delete the database files (most thorough, recommended)

First type `:quit` in the shell to exit (the file is locked while the database is open), then:
```bash
rm ~/lbug_data/demo.lbdb
rm ~/lbug_data/semantic_movies.lbdb
rm -r ~/lbug_data/semantic_movies
rm -f ~/lbug_data/*.wal     # .wal files are left behind if the last session did not exit cleanly; deletes nothing if there are none
ls ~/lbug_data              # confirm the directory is empty
```
To regenerate the data when needed, rerun Step 3 (about 15 seconds); the small database from Step 2 is recreated as an empty database the next time you open it in the shell.

### Option 2: Keep the database files and clear them from inside

Open the shell, for example `build/release/tools/shell/lbug ~/lbug_data/semantic_movies.lbdb`.

To delete only the data and keep the schema:
```cypher
MATCH (n) DETACH DELETE n;      // delete all nodes and their edges
MATCH (n) RETURN count(*);      // should return 0
```

To delete the schema as well, drop the relationship tables before the node tables; otherwise the drop fails because a relationship table still references the node table:
```cypher
CALL show_tables() RETURN name, type;   // list the tables
DROP TABLE REVIEWS;
DROP TABLE WORKED_ON;
DROP TABLE Review;
DROP TABLE Person;
DROP TABLE Movie;
```
`demo.lbdb` has only one table, so `DROP TABLE Review;` is enough. If you created your own model macros, delete them with `DROP MACRO <macro_name>;`.

Deleting data inside the database does not necessarily shrink the file right away; to free disk space, use Option 1.

**No cleanup needed for**:
- The automated tests in Step 1 use the system temporary directory and clean up after themselves.
- `build/` contains build outputs, not data; if you delete it, you will need to rebuild (about 6 minutes).

## Ladybug Explorer web UI (optional)

[Ladybug Explorer](https://github.com/LadybugDB/explorer) is the official web UI. It lets you write Cypher in the browser, view the graph schema, and browse results as a graph or a table.

**The engine is our own Ladybug build**, so `llm()`, `llm_agg()`, `llm_generate()` and settings such as `CALL semantic_placement=...` all work in the web UI. On startup the explorer server picks its engine in this order (`explorer/src/server/utils/LbugModule.js`):
1. the `LBUG_NODEJS_PATH` environment variable (a build directory, an entry file, or a package name; set it to `@ladybugdb/core` to force the npm package);
2. the locally compiled Node.js addon in `ladybug/tools/nodejs_api/build/`;
3. the official `@ladybugdb/core` published on npm (no `llm()`; running it fails with `Catalog exception: function LLM does not exist.`).

**The official Docker image cannot open our databases.** The latest image is only `0.19.1` (whose engine reads storage versions up to 43; the `dev` tag mentioned in the README does not actually exist), while our Ladybug 0.21.0 build writes storage version 47. We therefore **run it from source**, as described below.

### Installation (one time only)

Requires Node.js (v24.15.0 tested; the README recommends v20) and npm.

**1. Build Ladybug's Node.js addon.** `ladybug/tools/nodejs_api/` is the source of upstream [ladybug-nodejs](https://github.com/ladybugdb/ladybug-nodejs) at `313a5477` (the submodule commit pinned by upstream `d7225cea5`), checked into the francis repository as plain files:
```bash
cd ~/Desktop/iPDb/ladybug/tools/nodejs_api
npm install --include=dev --no-audit --no-fund   # build dependencies: cmake-js, node-addon-api, ...
cd ~/Desktop/iPDb/ladybug
make nodejs                                      # turns on BUILD_NODEJS in build/release and builds; only the addon is compiled if the core library is already built
ls tools/nodejs_api/build/lbugjs.node            # the build output
```
`make nodejs` writes `BUILD_NODEJS=TRUE` into the CMake cache of `build/release`. After changing C++ code, run `make test-build-release` or `cmake --build build/release` as usual and the addon is rebuilt too; **then restart explorer** to pick up the new code.

At startup explorer compares the modification times of the addon and of the sources in `ladybug/src`. When the sources are newer, the log has a warning (`The Lbug Node.js module is older than the engine sources ...`): rebuild before starting, because an old addon lacks what was added to the engine since. Queries that use it fail, and an addon from before G3 makes the server process exit on `start_node(e)`. G1–G4 and `STATE` in patterns are all in the engine, so they run in explorer once the addon is current (the G3, G4 and STATE queries of the slide deck were run in the UI on 2026-11-11).

> ⚠️ Do not load the addon with `require("./build")` from inside `tools/nodejs_api`: Node first matches the sibling `build.js` (the packaging script), which starts by deleting the `build/` directory. Write `require("./build/index.js")` instead.

**2. Install explorer's dependencies and build the frontend.** The francis repository already includes `explorer/`; `node_modules/`, `dist/` and the sample datasets in `datasets/` are not in the repository:
```bash
cd ~/Desktop/iPDb/explorer
npm install --no-audit --no-fund
# Build the frontend (about 40 seconds)
NODE_OPTIONS="--max-old-space-size=4096" npm run build
# (Optional) download explorer's bundled sample datasets for the Datasets page
npm run fetch-datasets
```
Keep `sassOptions: { charset: false }` in `vue.config.js`. Without it, the production CSS starts with a BOM, which cssnano folds into the following Bootstrap license comment and treats as a selector; Bootstrap's `:root` variables are then dropped and the page falls back to Times.

**After the engine's grammar changes, regenerate the editor's parser.** Keyword highlighting and autocompletion in the editor use a parser generated from the engine's grammar (`src/utils/CypherParser/`, checked in). After `ladybug/src/antlr4/Cypher.g4` or `keywords.txt` changes (G3 step 4 added `STATE` and `INITIAL`, for example), regenerate it and rebuild the front end:
```bash
cd ~/Desktop/iPDb/explorer
npm run generate-grammar        # needs Java; generates src/utils/CypherParser/ from the grammar in ../ladybug
NODE_OPTIONS="--max-old-space-size=4096" npm run build
```
Queries run without this step (the engine parses them); only the new keywords are not highlighted or offered.

If you are setting it up from the official source without the francis repository, clone it first, then upgrade the engine from 0.19.1 to 0.21.0. The resulting explorer uses only the npm package and has no `llm()`; to get `llm()`, also build the addon as in step 1 and point `LBUG_NODEJS_PATH` at it:
```bash
git clone --depth 1 https://github.com/LadybugDB/explorer.git explorer
cd explorer
npm install @ladybugdb/core@0.21.0 @ladybugdb/wasm-core@0.21.0 --save-exact --no-audit --no-fund
NODE_OPTIONS="--max-old-space-size=4096" npm run build
```

### Starting

First generate the database (Step 3) and exit any lbug shell that has it open. `llm()` reads the key from the environment of the explorer server process, so start it from a terminal where `OPENROUTER_API_KEY` is set:
```bash
cd ~/Desktop/iPDb/explorer
echo ${OPENROUTER_API_KEY:+key is set}     # key is set
LBUG_DIR=~/lbug_data LBUG_FILE=semantic_movies.lbdb MODE=READ_ONLY npm run serve-prod
```
**Expected log** (the first line shows that the locally built engine is in use):
```
info: Using Lbug Node.js module from local ladybug build: .../ladybug/tools/nodejs_api/build/index.js
info: Lbug Node.js module built at 11/10/2026, 8:06:04 PM
info: Using database file: semantic_movies.lbdb
info: Access mode: READ_ONLY
info: Version of Lbug: 0.21.0
info: Storage version of Lbug: 47
info: Deployed server started on port: 8000
```
Then open http://localhost:8000 in a browser.

Tunable environment variables:
- Remove `MODE=READ_ONLY` for read-write mode, which lets you modify data from the web UI. `llm()` works in read-only mode too.
- Add `PORT=8001` if the port is already in use.
- `LBUG_BUFFER_POOL_SIZE=<bytes>` sets the memory limit.
- `LBUG_NODEJS_PATH=<directory or package>` switches to a different engine (see the start of this section).

Try these in the web UI's query editor (the second one makes about 1 LLM call):
```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' RETURN m, r;

MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic'
RETURN r.critic, r.sentiment_gt,
       llm('google/gemini-2.5-flash', 'is the sentiment of the movie review {{r.text}} {negative BOOLEAN}') AS negative;
```
**Expected result** (measured 2026-09-30): 12 rows shown as a table; `negative` is NULL for the 3 rows whose review text is empty, and the rest agree with `sentiment_gt`.

In explorer, `CALL llm_usage()` reports **cumulative** counts for the server's connection (there is only 1 connection by default, and every query from the web UI adds to it), unlike a freshly opened lbug shell.

### Stopping

**If it is running in the foreground**: press `Ctrl+C` in the terminal where you started it.

**If that terminal has been closed, or it was started in the background**: find the process by its port and kill it:
```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN     # show the process listening on port 8000 (COMMAND should be node)
kill $(lsof -ti tcp:8000 -sTCP:LISTEN)
lsof -nP -iTCP:8000 -sTCP:LISTEN     # no output means it has stopped
```
If you started it on a different port, replace 8000 with that port number.

### (Optional) The official Docker image, and removing the container completely

The official image ships with sample datasets and is good for trying explorer on its own, but it cannot open our databases (see above). Pass `--name` when starting it to make removal easier later:
```bash
docker run -d --name lbug-explorer -p 8000:8000 --rm ghcr.io/ladybugdb/explorer:latest
```
Then open http://localhost:8000 and load a sample dataset from Datasets in the top-right corner.

**To remove it completely**, run these in order:
```bash
# 1. Stop the container; if it was started with --rm, it is removed automatically once stopped
docker stop lbug-explorer

# 2. If the container still exists (e.g., it was started without --rm), force-remove it
docker rm -f lbug-explorer

# 3. Confirm no explorer containers remain (including stopped ones)
docker ps -a --filter "ancestor=ghcr.io/ladybugdb/explorer"

# 4. Remove the image to free disk space
docker rmi ghcr.io/ladybugdb/explorer:latest
docker images ghcr.io/ladybugdb/explorer    # no output means it has been removed

# 5. If you no longer need Docker, quit Docker Desktop
osascript -e 'quit app "Docker"'
```
If you don't remember the container name, first find its CONTAINER ID with `docker ps -a --filter "ancestor=ghcr.io/ladybugdb/explorer"`, then run `docker rm -f <CONTAINER ID>`.

> ⚠️ Do not clean up with `docker system prune` or `docker container prune`: they delete **all** stopped containers, including ones unrelated to this project (for example, `minikube` on this machine). Use only the explorer-specific commands above.

### Removing explorer entirely

`explorer/` is now part of the francis repository. First stop the server as described above, then choose what you need:

If you only want to free disk space (about 1GB, mostly dependencies), delete the dependencies and build outputs that are not in the repository; you can restore them later by rerunning the "Installation" section:
```bash
rm -rf ~/Desktop/iPDb/explorer/node_modules ~/Desktop/iPDb/explorer/dist
```

To remove explorer from the project for good, delete it with git so the repository stays in sync:
```bash
cd ~/Desktop/iPDb
git rm -r explorer        # you must commit afterwards for it to be removed from the francis repository
rm -rf explorer           # remove leftovers git does not track, such as node_modules and dist
```
Neither option affects the databases in `~/lbug_data`, or `ipdb/` and `ladybug/`.

## AI agent interface: MCP server (optional)

Lets AI agents such as Claude Code query the database and use `llm()` directly. `ladybug/tools/mcp_server/` is the source of upstream [mcp-server-ladybug](https://github.com/LadybugDB/mcp-server-ladybug) at `e8ebd42` (PyPI 0.1.3), with the engine replaced by our build of the Python binding `ladybug/tools/python_api/` (upstream [ladybug-python](https://github.com/ladybugdb/ladybug-python) at `0176c78`, the submodule commit pinned by upstream `d7225cea5`).

Changes from upstream:
- The startup banner goes to stderr. It used to go to stdout, which carries the MCP protocol in stdio mode, so clients reported `Failed to parse JSONRPC message`.
- New `--read-only`: opens the database read-only, so it can share a database with explorer in read-only mode.
- New `--load-extensions`; by default the official json/duckdb extensions are not loaded. They are built against the released engine and are not guaranteed to work with our modified one; upstream downloads them into `~/.lbdb/extension/` automatically.
- The `query` tool description introduces the semantic operators, and a new prompt `semantic-operators-guide` covers `llm()`, `llm_agg()`, `llm_generate()`, the prompt syntax and the cost settings (all its examples were run).
- `pyproject.toml` no longer depends on the PyPI `ladybug` package, which would shadow our build.

### Installation (one time only)

**1. Build the Python binding.** `make python` writes `BUILD_SHELL=FALSE` into the `build/release` cache, so override it with `EXTRA_CMAKE_FLAGS`; otherwise later `cmake --build build/release` runs stop rebuilding the shell:
```bash
cd ~/Desktop/iPDb/ladybug
make python EXTRA_CMAKE_FLAGS="-DBUILD_SHELL=TRUE"
ls tools/python_api/build/ladybug/_lbug.cpython-312-darwin.so    # the build output
```
The build uses the `python3` CMake finds (anaconda 3.12.2 on this machine); the virtual environment below must use the same minor version. After changing C++ code, rebuild `build/release` incrementally as usual; the Python binding is rebuilt too and takes effect when the MCP server restarts.

**2. Create a virtual environment and install the MCP server** (outside the repository, in `~/.venvs/ladybug-mcp`):
```bash
uv venv ~/.venvs/ladybug-mcp --python /opt/homebrew/anaconda3/bin/python3
uv pip install --python ~/.venvs/ladybug-mcp/bin/python -e ~/Desktop/iPDb/ladybug/tools/mcp_server
# put our build directory on sys.path with a .pth file
echo ~/Desktop/iPDb/ladybug/tools/python_api/build > ~/.venvs/ladybug-mcp/lib/python3.12/site-packages/semladybug-local-build.pth
~/.venvs/ladybug-mcp/bin/python -c "import ladybug; print(ladybug.__file__)"
# should print .../ladybug/tools/python_api/build/ladybug/__init__.py
```

**3. Register it with Claude Code** (local scope: only for `~/Desktop/iPDb`, stored in `~/.claude.json`, not in the repository). The key is only referenced as a variable and expanded at launch:
```bash
cd ~/Desktop/iPDb
claude mcp add-json ladybug --scope local '{"type":"stdio",
  "command":"'$HOME'/.venvs/ladybug-mcp/bin/mcp-server-ladybug",
  "args":["--db-path","'$HOME'/lbug_data/semantic_movies.lbdb","--read-only"],
  "env":{"OPENROUTER_API_KEY":"${OPENROUTER_API_KEY}"}}'
claude mcp get ladybug        # Status: ✔ Connected
```
New Claude Code sessions then have the `mcp__ladybug__query` tool. Drop `--read-only` to write data, but then explorer and the lbug shell cannot open the same database at the same time. To remove it: `claude mcp remove ladybug -s local`.

### Verification

```bash
cd ~/Desktop/iPDb
claude -p "Call the ladybug query tool once with: WITH 'a total waste of time' AS t RETURN llm('google/gemini-2.5-flash', 'is the sentiment of {{t}} {negative BOOLEAN}') AS negative;" \
  --allowedTools "mcp__ladybug__query" --max-turns 3 < /dev/null
```
**Expected result**: `negative` is `True`. Measured 2026-10-07: asked to find the 3 most-reviewed movies and then judge 5 Titanic reviews with `llm()`, Claude Code took 7 turns and answered correctly (Skyfall 389, The Dark Knight 343, Iron Man 3 331) with 1 `llm()` call.

## Regression tests (optional, about 7 minutes)

```bash
ctest --test-dir build/release/test -j 8 --output-on-failure
```
Results on 2026-09-29: of 2,845 tests, all 1,661 that could run passed. All 1,182 failures were caused by the `dataset` submodule not being fetched (with errors such as `dataset/tinysnb/schema.cypher doesn't exist` / `Table person does not exist`) and are unrelated to M1. To run those tests, first run `git submodule update --init dataset`.

## FAQ

| Symptom | Cause and fix |
|---|---|
| `llm: no API key found for model ...` | `OPENROUTER_API_KEY` is not set in the current terminal. Open a new terminal, or run `source ~/.zshrc` |
| `llm: this query needs more than llm_max_calls=... model calls` | The cost limit was hit (by default 1,000 calls per `llm` expression). First narrow the scope with `WITH … LIMIT`; if you really need more, raise it with `CALL llm_max_calls=<n>;` |
| `llm: request to ... failed with HTTP 4xx: ...` | Invalid key, wrong model id, or insufficient balance; check the API's message in the error |
| `Parser exception` | The statement is missing its trailing `;`, or it uses syntax Ladybug does not support (such as `count{...}` subqueries) |
| Using a real model on a large table | First confirm the scale with mock or `WITH … LIMIT`. M1 does not optimize predicate placement, so a single-variable predicate is applied to the entire node table |

## Related files

| File | Contents |
|---|---|
| `src/function/llm/llm_runtime.cpp` | Deduplication, caching, batching, concurrency, retries, HTTP requests, the mock model |
| `src/function/llm/prompt_template.cpp` | Parsing `{{input}}` and `{output TYPE}`, JSON conversion |
| `src/function/llm/llm_functions.cpp` | Rewriting of `llm` / `llm_agg`, exec/select for `_llm_call` |
| `src/function/llm/llm_table_functions.cpp` | `llm_generate`, `llm_usage` |
| `test/test_files/function/llm.test` | Mock tests |
| `scripts/llm/load_semantic_movies.py` | Loads SemanticMovies |
| `scripts/llm/eval_semantic_movies.py` | Sentiment classification accuracy evaluation |
| `docs/llm_semantic_operators.md` | Feature description (syntax, settings, execution, limitations; in Chinese) |
