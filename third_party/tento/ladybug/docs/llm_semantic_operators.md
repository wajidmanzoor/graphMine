# LLM semantic operators (M1, M2, M3, M5 phases 1–3, G1–G4)

Ladybug can call a large language model from Cypher, in the spirit of the iPDB paper
(arXiv:2601.16432): LLM calls act as semantic projections, selections, aggregates, UNWIND sources
and table generators. M1 adds the functions and the runtime. M2a lets the planner move `llm()`
predicates after the joins (`semantic_placement`), M2b re-batches rows that would reach `llm()` one
at a time (`semantic_batching`), M2c makes the planner choose the placement by cost: by default
each `llm()` predicate goes wherever it sends fewer distinct inputs to the model, and M2d makes
LIMIT stop model calls early (`semantic_limit`). The M2f evaluation (`docs/llm_m2f_evaluation.md`)
added a shared request pool, per-operator model usage in `PROFILE` and two planner fixes. M3 phase 1
sends whole nodes, relationships and paths as clean JSON, lets a placeholder pick properties
(`{{n {.name, .allergens}}}`), and lets `llm()` expressions of one statement that ask the same
question share their answers (`llm_share_cache`). M3 phase 2 judges `llm()` predicates on the
intermediate and end nodes of a variable-length path only for the nodes the path search reaches
(`semantic_path_pruning`). M3 phase 3 asks the model at plan time whether a predicate on a whole
path, or on a pair of unconnected nodes, can be split into cheaper predicates, and rewrites it if
so (`semantic_path_decomposition`, `semantic_join_decomposition`). M3 phase 4 estimates the
selectivity of semantic predicates by judging a few random nodes before planning
(`semantic_selectivity_samples`), and counts a predicate on the end of a variable-length path as
judged only for the nodes the search reaches. M3 phase 5 keeps model answers across statements and
processes, keyed by the question and the input (`llm_persistent_cache`). M5 phase 1 batches
`llm()` in UNWIND and SET, retries rows a batched reply leaves out together with other rows, and
adds maintenance of the kept answers (per-question listing, selective clearing, compaction, a
maximum age). M5 phase 2 refines the cost model (known answers, rare predicates, cheap conditions on
the same node, the search direction of paths). M5 phase 3 judges `llm()` predicates of shortest
path searches only for the nodes and edges the search reaches, and lets a placeholder say whether a
relationship goes to the model with its endpoints (`{{r, INC}}`) or without them (`{{r, EXC}}`).
G1 lets a set of nodes and the relationships among them go to the model as one input, a subgraph
whose edges refer to its nodes (`subgraph()`). G3 lets a predicate in a recursive pattern read the endpoints of each edge the
search scans (`start_node(r)`, `end_node(r)`) and the relationship before it on the path
(`previous(r)`), and adds a search whose state the model updates at every step
(`semantic_traverse`); the same state can be written in the pattern itself,
`(r, n | STATE s = ... INITIAL ... WHERE ...)` (G3 step 4). G4 orders rows into requests by the content they share and lists shared
values once per request (`llm_batch_order`, `llm_shared_context`, `llm_batch_tokens`).

## Functions

| Function | Semantic operator | Example |
|---|---|---|
| `llm(model, prompt)` | projection / selection | `WHERE llm('gemini', 'is {{r.text}} {negative BOOLEAN}')` |
| `llm_agg(value, model, prompt)` | aggregate (one answer per group) | `RETURN d.name, llm_agg(m.plot, 'gemini', 'summarize the {style STRING}')` |
| `llm_score(model, prompt[, low, high])` | score (an integer on a scale, 1 to 10 by default); the single sort key of an `ORDER BY ... LIMIT` can stop early | `RETURN r.id, llm_score('gemini', 'How negative is this review? {{r.text}}') AS s ORDER BY s DESC LIMIT 5` |
| `CALL llm_generate(model, prompt)` | relation (table generation) | `CALL llm_generate('gemini', 'list US maturity {label STRING} and {description STRING}') RETURN *` |
| `subgraph(nodes, rels)`, `subgraph(paths)` | — (builds an input) | `WITH p, subgraph(fs, ks) AS g RETURN llm('gemini', 'is there a friend who knows none of the others in {{g {.firstName}}} {yes BOOLEAN}')` |
| `CALL semantic_traverse(graph, sources, model, prompt)` | — (a search with a state the model writes) | `CALL semantic_traverse('T', [1, 2], 'gemini', 'changes so far: {{state}} ... {state STRING}', direction := 'bwd') RETURN source.id, node.id, state` |
| `(r, n \| STATE s = llm(...) INITIAL '...' WHERE ...)` in a variable-length pattern | — (a state the model writes at every relationship of a path) | `MATCH (p:Post)<-[r:replyOf* 1..4 (e, n \| STATE s = llm('gemini', 'changes so far: {{s}} ... {state STRING}') INITIAL '0' WHERE s <> '2')]-(c:Comment) RETURN p.id, c.id, s` |
| `CALL llm_build_graph(model, description)` | — (the model designs a schema; the engine creates and fills it) | `CALL llm_build_graph('gemini', 'R1 research universities in Indiana, their computer science professors and the professors\' research areas')` |
| `CALL llm_graph_plan(model, description)` | — | the design and the statements `llm_build_graph` would run, without running them |
| `CALL llm_usage()` | — | model calls, rows and tokens since the previous `llm_usage()` call |

A LIST output feeds `UNWIND` directly:
`MATCH (m:Movie) UNWIND llm('gemini', 'list the {themes LIST<STRING>} in {{m.plot}}') AS t RETURN t, count(*)`.

## Prompt syntax

* `{{var}}` or `{{var.prop}}` is an input. It is bound like the same expression written in the
  query, so the variable must be in scope.
* `{{var {.prop1, .prop2}}}` passes only the listed properties of a node, relationship or struct,
  as a JSON object such as `{"name":"Regular cola","sugar_g":39.0}`. Use it to keep long texts,
  ground-truth columns or sensitive fields out of the prompt.
* Whole nodes, relationships and paths are sent as JSON, without internal ids and without NULL
  properties:
  * a node: `{"label":"Product","properties":{"name":"Regular cola",...}}`;
  * a relationship: `{"type":"FLIGHT","from":{"label":"Airport","code":"JFK"},"to":{...},
    "properties":{...}}`. `from` and `to` give the endpoints' labels and primary keys, in the stored
    direction even when the pattern is undirected; they are left out when they cannot be written
    (see Known limitations);
  * a path (`MATCH p = ...`, or a variable-length relationship variable): the list of its nodes
    and relationships in path order, each relationship with `"direction":"forward"` or
    `"backward"` relative to the path;
  * a subgraph (G1, see Subgraphs below): `{"nodes":[{"ref":"n0","label":...,"properties":{...}},
    ...],"edges":[{"type":...,"from":"n0","to":"n1","properties":{...}},...]}`.
* `{{r, INC}}` and `{{r, EXC}}` (M5 phase 3; not case-sensitive) choose whether a relationship goes
  with its endpoints: `INC` requires `from` and `to` (a binder error when they cannot be written),
  `EXC` sends only `{"type":...,"properties":{...}}`. Without an option a single relationship is
  sent with its endpoints when they can be written. The option applies to a relationship variable
  only, not to a property list (`{{r {.a}}}` never has endpoints). The relationship of a recursive
  pattern's predicate, `(r, n | WHERE ...)`, has no endpoints in the pattern; there `{{r}}` is a
  binder error, `{{r, EXC}}` works like any other relationship predicate, and `{{r, INC}}` gives the
  stored source and destination of each edge the search scans. Their other properties are read with
  `start_node(r)` and `end_node(r)` (G3, see Variable-length paths). Such a predicate is always judged
  per search level (also with `semantic_path_pruning` off, since the scans cannot read the
  endpoints' keys), and needs every relationship table of the pattern to have the properties it
  sends.
* `{{x, IMAGE}}` (not case-sensitive) sends the image that `x` holds instead of its text: `x` is a
  STRING (a local path, a `file://` or http(s) URL, or a base64 data URI) or a BLOB. See Image
  inputs below.
* `{name TYPE}` is an output. TYPE is `STRING`, `BOOL`/`BOOLEAN`, `INT64`/`INTEGER`, `DOUBLE`, or
  `LIST<...>` / `TYPE[]` of those. One output gives a value of that type; several outputs give a
  STRUCT, e.g. `WITH m, llm('gemini', 'extract the {genre STRING} and {year INT64} of {{m.plot}}')
  AS info RETURN info.genre, info.year`.
  Without any output placeholder the result is a STRING named `result`.
* `{name STRUCT(field TYPE, ...)}` is an object output and `{name STRUCT(...)[]}` a list of objects
  (2026-11-15); a field's TYPE is any of the types above except STRUCT. A list of objects feeds
  `UNWIND`: `UNWIND llm(m, 'list the {people STRUCT(name STRING, age INT64)[]} in {{p.text}}') AS x
  RETURN x.name, x.age`. A STRUCT(...) that does not parse stays literal prompt text.
* Other braces are kept as literal prompt text. Model and prompt must be string literals.
* `llm_agg` prompts take no `{{...}}` inputs: the aggregated values are its first argument.

## Image inputs

`{{x, IMAGE}}` makes an input an image (2026-11-15):

```cypher
MATCH (p:Product)
RETURN p.id, llm('anthropic/claude-haiku-5.5', 'What {color STRING} is the item in {{p.file, IMAGE}}?');

MATCH (a:Img), (b:Img) WHERE a.id < b.id
  AND llm(m, 'Do {{a.file, IMAGE}} and {{b.file, IMAGE}} show the same product? {same BOOLEAN}')
RETURN a.id, b.id;
```

* `x` is a STRING or a BLOB (any other type is a binder error, as is a property list). A STRING is
  a local path, a `file://` URL, an http(s) URL (downloaded by Ladybug, not by the provider) or a
  base64 data URI. The bytes must be a PNG, JPEG, GIF, BMP, WebP or TIFF image, recognised by
  their first bytes; a file that cannot be read or is not an image fails the query, naming the
  path. A NULL input gives NULL, as for any input.
* In the request, a row gives each image input as a label, `"[image 1]"`, `"[image 2]"`, ...; the
  text of the request (instruction and rows) is followed by each image of the request once, after
  its label, then by the reply format. Rows that share an image share its label, so an image is
  sent once per request however many rows use it (also without `llm_shared_context`; labels are
  too short to be listed as shared values).
* A row serializes an image as `{"image":"sha256:<128-bit hash of the bytes>"}`. The cache, the
  deduplication of a vector's rows and the answer store key rows by it: the same picture under
  another path or URL, as a data URI or as a BLOB is the same input, and a file whose bytes change
  is asked again. Within one statement a path or URL is read once to hash it, and read again only
  if a request needs the image (its answer is not known).
* `llm_batch_images` (default 4; 16 until 2026-11-15) caps the distinct images of a request; the
  rows are cut into requests as before (`llm_batch_size`), and a request also closes when its next
  row would bring more images. Four rather than the 16 rows of text: with 16 images in one reply,
  the model listed fewer objects per image (see Building a graph from images). With
  `llm_batch_tokens`, an image counts as 1,000 tokens, once per request.
* `llm_usage()` and PROFILE report `request_images`, the images the requests carried (an image
  shared by rows of a request counts once).
* `llm_score` takes image inputs like `llm()`. Join decomposition handles predicates with image
  inputs (the extraction prompts keep the images; see Plan-time rewrites); path decomposition
  leaves them alone.
* The mock models see an image as its serialized form; `mock:echo` answers with it.

Measured on 2026-11-15 with Haiku 5.5 (`anthropic/claude-haiku-5.5`) on six synthetic 128×128
images (red and blue circles, green and red squares, a yellow triangle, black stripes):
shape and colour of each image, 6/6 correct (1 request carrying 6 images, 892 prompt tokens);
image-image join over the 15 pairs ("the same kind of shape"), precision and recall 2/2 (1 request,
15 rows, 6 images, 1,207 prompt tokens); image-text join of the 6 images and 6 captions,
precision and recall 6/6 (3 requests, 36 rows, 16 images, 3,235 prompt tokens). The same
question on a copy of an image under a new path was answered from the answer store. All of it:
7 requests, 6,701 prompt and 1,460 completion tokens, $0.0014, 9 seconds.

## kNN candidates for semantic joins

A semantic join compares every pair: `MATCH (c:Caption), (i:Img) WHERE llm(...)` asks the model
about |Caption| × |Img| pairs. When both sides have embeddings in one space (e.g. text and images
embedded with the same multimodal model, see `docs/llm_image_embedding.md`), a vector index can
propose candidates and the model judges only those.

Explicitly, with `VECTOR_KNN_JOIN` (vector extension):

```cypher
CALL VECTOR_KNN_JOIN('Caption', 'emb', 'Img', 'img_idx', 3) WITH src AS c, dst AS i
WHERE llm('anthropic/claude-haiku-5.5',
          'Does the caption {{c.text}} describe the image {{i.file, IMAGE}}? {match BOOLEAN}')
RETURN c.name, i.name;
```

`VECTOR_KNN_JOIN(source, source_property, target, target_index, k [, max_distance := d,
exclude_self := b, source_filter := q, target_filter := q, efs := n])`: source and target are a node
table or a projected graph. `source_filter` / `target_filter` (2026-11-15) are a Cypher query that
returns the nodes of the side's table to use, `MATCH (n:T) WHERE ... RETURN n`, as a projected
graph's query would, without creating a graph: the target's filter is a mask of the HNSW search
(each source gets its k nearest nodes among those that pass), the source's skips the sources that
fail it. A side takes a projected graph or a filter, not both; with the same table on both sides
both must be the same graph or the same query. `exclude_self` (default true for the same table)
leaves a node out of its own neighbours.

Automatically, with `CALL semantic_join_knn=k` (default 0, off): a MATCH that consists of just two
node patterns, both introduced by it (not bound by an earlier clause), each of one table with a
single HNSW index, the two indexed properties of the same type (element type and dimension, taken
as one embedding space), and whose WHERE has a BOOLEAN `llm()` predicate on both nodes, is replaced
by `CALL VECTOR_KNN_JOIN(<source table>, <its indexed property>, <other table>, <its index>, k)`
yielding the two nodes, with the same WHERE. The query is otherwise unchanged: the other conjuncts
stay, and the `llm()` predicate is batched as usual. The source is the side that the WHERE filters
with conditions of its own (no `llm()`), such as `size(d.description) >= 2000`, since only its
nodes that pass them keep their candidates; with both sides or neither filtered, the smaller
table. Each node of the source keeps its k nearest nodes of the other table: a node of the other
table may get no candidate at all. Without the vector extension loaded the setting does nothing.

How the planner evaluates a semantic join on two unconnected nodes, in this order (2026-11-15;
`bindMatchClause` in `bind_match.cpp`, `bind_semantic_rewrite.cpp`):

1. **Decomposition** (`semantic_join_decomposition`, on by default): a plan-time question asks
   whether the semantic predicate is the equality of one value extracted from each side (or, since
   2026-11-16, their difference over a closed list of values); if so, it becomes
   `LOWER(llm(extract a)) = LOWER(llm(extract b))`, a hash join on the extracted values, or
   `... <> ...`, a filter that still asks each side once per distinct input (see Plan-time
   rewrites).
2. **kNN candidates**: not decomposed, `semantic_join_knn = k > 0`, the structure above holds, and
   (with `semantic_join_knn_check`, on by default) a second plan-time question says that kNN
   candidates suit the semantic predicate: whether the pairs that pass it are mostly pairs whose
   contents are near in the embedding space. Suitable are judgements of how well two contents match
   as a whole (one fits, describes or depicts the other, they look alike, they show the same
   object); unsuitable are comparisons of an attribute read off each side (the same brand, the same
   year), whose answers are often far apart in the vector space. The answer is cached per process
   like decomposition's, counts as one call in `llm_usage()`, and a failed request counts as "not
   suitable". `semantic_join_knn_check = false` uses the candidates whenever the structure allows
   (the behaviour before the check).
3. **Every pair**, batched as usual.

`EXPLAIN` shows which: a `HASH_JOIN` on `LOWER(_LLM_CALL(...))` keys, the `VECTOR_KNN_JOIN` table
function, or a `CROSS_PRODUCT` with the `llm()` FILTER above it.

What the rewrite passes to `VECTOR_KNN_JOIN` (2026-11-15):

* **The WHERE's own conditions of each side** (conjuncts without `llm()` on one node only) go into
  `source_filter` / `target_filter`, written back as Cypher (properties, literals, comparisons,
  AND / OR / NOT, IS NULL, IN and scalar functions; a conjunct it cannot write stays after the
  search only, and a filter that does not bind is dropped). Before, the search ran on the whole
  target table and the conditions removed candidates afterwards: for W23 at k = 10, 45 of the 35 ×
  10 candidates were left. With the same table on both sides and different conditions on the two
  sides, only the target's filter is passed. Recall ceilings on fashion500 (the share of the
  answer pairs among the candidates, no model calls; `knn_ceiling.py`, self-joins without the node
  itself), conditions after the search → before it: W23 "the same kind and colour" 0.00 / 0.09 /
  0.16 → 0.17 / 0.27 / 0.67 at k = 1 / 3 / 10 (35 × k candidates instead of 5 / 21 / 45); "the same
  colour and brand" (Q10's pairs, price < 800) 0.20 / 0.43 / 0.55 → 0.29 / 0.45 / 0.57; "the same
  brand" (Q11's) 0.10 / 0.24 / 0.38 → 0.12 / 0.28 / 0.45; W22, whose target has no condition,
  1.00 at every k either way.
* **A self-join** (the same table on both sides): a node is its own nearest neighbour. When the
  WHERE rules the pair (a, a) out (`a <> b`, `id(a) <> id(b)`, or `a.key <> b.key` on the primary
  key), the search leaves the node out (`exclude_self := true`) and keeps k others. Otherwise
  (a, a) is a pair of the MATCH like any other, so it stays a candidate and the search takes k + 1
  (`exclude_self := false`), which gives each node k others besides itself. The result is then
  that of the cross product restricted to the candidates, (a, a) included.

Measured on 2026-11-15 with Haiku 5.5 on six synthetic images and their six captions, both embedded
with `google/gemini-embedding-2` (768 dimensions); each caption describes one image:

| | pairs judged | requests | images sent | prompt tokens | completion tokens | cost | time | precision | recall |
|---|---|---|---|---|---|---|---|---|---|
| full join | 36 | 3 | 8 | 2,963 | 858-911 | $0.00073-0.00075 | 2.3-2.8 s | 6/6 | 6/6 |
| `semantic_join_knn = 1` | 6 | 1 | 6 | 914 | 75 | $0.00013 | 1.2 s | 5/5 | 5/6 |
| `semantic_join_knn = 2` | 12 | 1 | 6 | 1,101 | 141-376 | $0.00018-0.00030 | 1.2-2.1 s | 6/6 | 6/6 |

The explicit and the automatic form judged the same pairs. The kNN step alone put every caption's
image among its candidates already at k = 1; the missed pair at k = 1 is the model's: judging only
the six true pairs together, it rejected one it accepted inside the full join (a batch-context
effect, not a candidate miss). The data set is too small to say more than that the plumbing works;
the evaluation on SemBench ecomm needs its images (not downloaded yet).

On SemBench's ecomm images (`fashion500`: 497 products of the Fashion Product Images dataset, our own
sample, deleted on 2026-11-18 when W22 and W23 moved to SemBench's own sample sf500;
Haiku 5.5, 2026-11-15; full table in `docs/llm_paper_workload.md`, section 5): joining product
descriptions of 2,000 characters or more (14 products) with the 497 product images, the full join
judged 6,958 pairs for $1.19 and accepted many images of similar products (F1 0.37); the nearest
image of each description (explicit k = 1) judged 14 pairs for $0.007 (F1 0.96), and
`semantic_join_knn = 3` 79 pairs for $0.039 (F1 0.80). For "white socks that fit a description"
(SemBench Q14) `semantic_join_knn = 3` judged 20 rows against 542 and found both answers (F1 1.00
against 0.80). Where the predicate is not similarity, kNN candidates miss answers: for "the same
category and the same dominant colour" (Q9) the 10 nearest images of each product held 44% of the
answer pairs, and the rewrite, which searches all products before the MATCH's other conditions
filter them, only 11%.

Limits: only a MATCH of two lone nodes is rewritten (a pattern with relationships, a third node or
an OPTIONAL MATCH is left alone); "the same space" is judged from the vector type alone; k is the
same for every node; candidate recall depends on the embedding model, and pairs the index does not
propose are never asked. The kNN check is the model's judgement of the semantic predicate's
wording, asked again in every process: Haiku 5.5 refuses to decompose "the same brand" and may or
may not decompose "the same kind of product" (2 of 5 times not), and what the check answers for
such predicates decides between kNN and every pair. Measured with Haiku 5.5 on fashion500
(2026-11-15, five fresh processes per query, `plan_choice.py`): "fits the description" and "look
alike" kept kNN 5 of 5 times; "the same brand" and "the same colour and brand", which went to kNN
4 or 5 times before the check, were judged pair by pair (5 of 5, and 4 of 5 with one
decomposition); "do they show the same product", which suits kNN, was called unsuitable 3 of 5
times (judged pair by pair: the same result at a higher cost). A three-way join is outside the
rewrite, and a decomposed equality inside it still stays a filter over a cross product. Conditions of a side that the rewrite cannot
write back as Cypher are applied after the search. Unrelated to the rewrite, Ladybug fails `MATCH (a:A) WITH a MATCH (a),
(b:B) WHERE ...` with "unordered_map::at: key not found" (any predicate); `MATCH (a:A) MATCH (a),
(b:B) WHERE ...` works.

## Subgraphs (G1)

`subgraph(nodes LIST<NODE>, rels LIST<REL>)` and `subgraph(paths LIST<RECURSIVE_REL>)` (the union
of the paths' nodes and relationships) build one value that goes to the model as a graph:

* Nodes and relationships are deduplicated and ordered by internal id, so the same set gives the
  same value and the same JSON whatever the `collect` order; its answers are shared within a
  statement and kept across statements like any other input.
* Only relationships whose two endpoints are among the nodes are kept (the induced subgraph); the
  model would know nothing about an endpoint that is not.
* Each node gets a local reference (`"n0"`, `"n1"`, ...); edges give `from` and `to` as references,
  in the stored direction. Internal ids are not sent.
* NULL `nodes` gives NULL (nothing is sent); NULL `rels` means no edges. NULL list elements are
  skipped.
* `{{g {.a, .b}}}` keeps only those properties of every node and edge.
* `RETURN subgraph(...)` shows the value as a STRUCT with the reserved fields
  `__llm_subgraph_nodes` and `__llm_subgraph_rels`.

The query collects the edges itself (a scalar function cannot scan storage). Collect first and
build the subgraph in a later WITH; `subgraph(fs, collect(k))` next to a non-grouped `fs` is not
valid Cypher:

```cypher
MATCH (p:Person)-[:knows]-(f:Person) WHERE p.id = 939
WITH p, collect(DISTINCT f) AS fs, collect(DISTINCT id(f)) AS ids
OPTIONAL MATCH (a:Person)-[k:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids
WITH p, fs, collect(k) AS ks
WITH p, subgraph(fs, ks) AS g
RETURN llm('gemini', 'Here are the friends of a person and the friendships among them: {{g {.firstName}}}. Is there a friend who knows none of the other friends? {yes BOOLEAN}');
```

Nodes from several tables should come from one variable that spans the tables (`MATCH (n)`) or
from paths; a list put together from variables of different tables (`[r, m]`, `rs + [m]`) has
mismatched property names in Ladybug (see Known limitations). For questions about the structure (is
some node isolated, is the graph connected, who is central), put an output for the model's
reasoning before the answer, e.g. `... reason step by step in {steps STRING}, then answer {yes
BOOLEAN}`: outputs are requested in placeholder order, so the model reasons first. On LDBC friend
circles Gemini 2.5 Flash answered 0.74 and 0.80 of two such questions correctly without it and
0.98 and 0.995 with it. A subgraph predicate counts as a predicate on several nodes for the cost
model (fixed 10% selectivity, no sampling). There is no
size limit yet: a large neighborhood is one large input. Design and measurements:
`docs/llm_g1_design.md`, `docs/llm_g1_changes.md`.

## Building a graph from a description

`CALL llm_build_graph(model, description)` builds a graph on an empty (or any) database without a
hand-written schema. One model call designs it: node tables, each with a `STRING` key (the full
name of the entity) and typed properties (`STRING`, `INT64`, `DOUBLE`, `BOOLEAN`, `STRING[]`), and
relationship tables between them. The design also says how each table is reached: a *seed* table
is listed directly from the description (up to 50 entities); every other table is reached through
a relationship table, by asking, for each node on one side, which entities on the other side it
is related to (up to 20 per node). The engine checks the design (names, types, that every table
is reachable from a seed) and turns it into statements, run in this order:

1. `CREATE NODE TABLE IF NOT EXISTS` and `CREATE REL TABLE IF NOT EXISTS` for every table;
2. one `CALL llm_generate(...)` per seed table, with every property, and `MERGE` on the key; a
   seed table that already has nodes is not listed again (`llm_generate` keeps no answers, so a
   second listing would add other spellings of the same entities);
3. per relationship table, in an order where its expanding side already has nodes:
   `MATCH (s) UNWIND llm(..., {lbg_names STRING[]}) ... MERGE (o {key: name}) MERGE (s)-[:R]->(o)`;
4. one `llm()` question per node whose properties are still empty, and per relationship with
   properties;
5. a summary: the rows of every table it built (the only result shown).

The call is rewritten into these statements before it runs (like `create_fts_index`), so each
statement binds against the tables the earlier ones created. The usual optimizations apply to
them: rows are batched, equal inputs are asked once, and the answers are kept. The design is kept
in the answer store under the model and the description, so calling it again (after a failure, or
after `llm_graph_plan`) asks the model nothing new, and since the statements use
`IF NOT EXISTS` and `MERGE`, a second run fills in what the first left out. Forget a design with
`CALL llm_clear_answers('<question id>')` (`CALL llm_answers()` lists it).

`CALL llm_graph_plan(model, description) RETURN *` returns the model's reason for the design
(row 0) and every statement, with its kind (`node_table`, `rel_table`, `seed`, `expand`, `fill`,
`rel_fill`, `summary`) and table, without running them; edit and run them by hand to change the
design.

The prompts present the task as building a knowledge graph from general knowledge and ask for the
best-known entities first: asked "which computer science professors are on the faculty of this
university? give at most 15", Haiku 5.5 answered an empty list for every university.

Example (Haiku 5.5, empty database, 2026-11-15): *R1 research universities in Indiana, the
computer science professors on their faculty, and the PhD students those professors advised* gave
three node tables (ResearchUniversity, Professor, PhDStudent) and two relationship tables
(FACULTY_AT, ADVISED), and 5 universities, 42 professors and 3 PhD students in 10 model calls and
40 seconds; the same call again asked nothing (47 kept answers) and changed nothing. The model
named few PhD students: it answers an empty list when it does not know an entity's neighbors.

Limits: a node belongs to one table (the model is told to keep roles as properties); entities are
merged by their key, so two spellings of one name make two nodes; the facts are the model's; a new
database may get a somewhat different design for the same description.

### Building a graph from images

`CALL llm_build_graph(model, description, images := 'Table.property' [, samples := n])` (and the
same for `llm_graph_plan`) builds the graph from the images of a node table instead of from general
knowledge (2026-11-15). The property holds a path, URL or data URI (STRING) or the bytes (BLOB), as
for `{{x, IMAGE}}`.

1. One model call designs the schema from the description and `samples` images of the table (4 by
   default, at most 16; drawn at random with a fixed seed, skipping NULL images). Each node table is
   `global` (named entities that recur across images, keyed by their full name: one node however
   many images show it) or `per_image` (generic things such as "man 1", keyed within the image: the
   engine prefixes the key with the image's key, `<image key>/man 1`). Relationship tables connect
   entities seen in the same image.
2. The engine creates the tables and `IN_IMAGE` (from every node table to the image table).
3. One `llm()` question per image lists what it shows: one output per table, a list of objects
   (`{Person STRUCT(name STRING, pose STRING)[]}`, `{HOLDS STRUCT(source STRING, target STRING)[]}`,
   source and target being keys of listed entities). Per node table one statement MERGEs the
   entities (a property keeps the first value given) and another links each to its images; per
   relationship table one statement creates each relationship once per pair of entities. These
   statements ask the same question, so with the answer store (the default) each image is asked
   once and the later statements read the kept answers. Rows are batched as usual
   (`llm_batch_size`, `llm_batch_images`); with large images or many tables a smaller batch keeps
   the replies short.

The design is kept under the model, the description, the image property and `samples`, so a second
call asks nothing and adds nothing. Plan kinds: `node_table`, `rel_table`, `extract`, `link`,
`summary`.

Example (Haiku 5.5, the six synthetic test images, 2026-11-15): *the shapes drawn in the pictures,
their colours, and the colours themselves as entities shared across pictures* gave `Shape`
(per image, with `kind`), `Color` (global) and `HAS_COLOR`; the build asked one request for the six
images and found five shapes and four colours (red shared by the red circle and the red square).
The picture of black and white stripes gave nothing: the model did not take stripes for a shape.
Design: 1 request, 3 images, 1,772 prompt and 839 completion tokens, 7 s; build: 1 request, 6
images, 1,502 and 424 tokens, 4 s.

Evaluation on Visual Genome (2026-11-15). The first 100 images of Visual Genome v1.2 (ids 1-100;
annotations read from the official `relationships.json.zip` and `attributes.json.zip`): 2,425
distinct annotated object names (about 24 per image) and 1,855 distinct (subject, predicate,
object) triples (about 18.5 per image). Haiku 5.5 designed the schema once (4 sample images) for
each of two descriptions, and the extraction ran with each design under several prompts and batch
sizes. An extracted object is its key without the image prefix and number ("man 1" -> man) plus its
kind property when the design has one; a relationship is (subject, predicate, object), the
predicate being the table's name or its `predicate` property. Two scores: *lexical* (lower case,
singular, the same head noun or a WordNet lemma of the annotation's synset; the predicate must be
equal) and *judge* (Haiku 5.5 told which items match, allowing synonyms, more or less specific words
and predicates of about the same meaning; one request per 4 images). Precision is a lower bound:
Visual Genome does not annotate everything an image shows.

| design | extraction | per image: objects / rels | objects P / R (judge) | objects P / R (lexical) | rels P / R (judge) | rels P / R (lexical) | requests | prompt + completion tokens | cost | time |
|---|---|---|---|---|---|---|---|---|---|---|
| A | default, 4 images per request | 8.7 / 2.6 | 0.84 / 0.29 | 0.74 / 0.25 | 0.39 / 0.06 | 0.06 / 0.01 | 50 (25 refused, see below) | 103k + 69k | $0.045 | 20 s |
| A | plain (no framing, no context) | 9.2 / 2.0 | 0.82 / 0.30 | 0.73 / 0.27 | 0.40 / 0.05 | 0.04 / 0.01 | 51 | 104k + 68k | $0.044 | 24 s |
| A | exhaustive | 11.6 / 3.2 | 0.82 / 0.36 | 0.72 / 0.31 | 0.39 / 0.07 | 0.04 / 0.01 | 50 | 104k + 77k | $0.049 | 21 s |
| A | default, 1 image per request | 11.6 / 2.6 | 0.83 / 0.34 | 0.72 / 0.29 | 0.39 / 0.06 | 0.05 / 0.01 | 164 | 244k + 63k | $0.056 | 12 s |
| B | default, 4 images per request | 9.1 / 6.4 | 0.87 / 0.37 | 0.75 / 0.30 | 0.29 / 0.11 | 0.14 / 0.05 | 25 | 92k + 60k | $0.039 | 14 s |
| B | exhaustive | 11.4 / 8.3 | 0.83 / 0.41 | 0.71 / 0.34 | 0.29 / 0.13 | 0.12 / 0.05 | 25 | 93k + 76k | $0.047 | 17 s |
| B | default, 1 image per request | 12.2 / 8.5 | 0.84 / 0.40 | 0.72 / 0.33 | 0.25 / 0.11 | 0.11 / 0.04 | 100 | 200k + 77k | $0.059 | 10 s |

Design A (description: the physical objects, their attributes and the relationships between them)
gave 7 per-image node tables (Person, Animal, Vehicle, Building, Furniture, Clothing, Object) and a
global Brand, and 7 relationship tables of fixed meaning (WEARS, HOLDS, RIDES, SITS_ON, NEXT_TO,
PARKED_NEAR, ON_TOP_OF); design B (description: a scene graph with one node table and one
relationship table whose predicate is a property) gave `Object(name, category, main_color,
material, state, count)` and `RELATES_TO(predicate)`. The prompts: *default* is the one
llm_build_graph writes ("We are building a knowledge graph from a collection of images. Context:
..."), *plain* drops the framing and the context, *exhaustive* asks to annotate the photo for a
scene-graph dataset and to list every visible object, including small objects, parts and the
background, and every relationship. The seven extractions cost $0.34 in all, the judging $0.39,
each design call about $0.003.

What the numbers say: objects are listed with high precision (0.82-0.87 judged) and about a third
of the annotated ones are found; the design matters most for relationships: fixed relationship
tables cover few of Visual Genome's predicates (on, has, in, with are 60% of them), and a single
table with a predicate property doubles the relationships found (judged recall 0.06 -> 0.11-0.13),
at a lower precision. Asking for an exhaustive annotation raises recall at a small cost in
precision; the knowledge-graph framing, needed for the graph from a description (see above), makes
no difference here. One image per request lists more objects than four per request (12.2 against
9.1 per image): with several images in one reply, the model writes less about each. It doubles the
prompt tokens (the instruction is sent for every image) and, with 100 requests in parallel, takes
less time. The judge is the extracting model's family, which may favour its own wording; the
lexical scores are the strict bound.

Structured outputs: Anthropic models on OpenRouter refused design A's response schema (15 lists of
objects, HTTP 400 "The compiled grammar is too large"); the requests were then sent without the
schema and answered in JSON as the prompt asks. Since 2026-11-15 the runtime remembers for the
process which schemas a model refused and sends the first request of a large schema not tried yet
(2,000 characters or more) alone, so the others do not all fail at once: 12 images in 3 requests
took 4 requests instead of 6, and another question with the same schema 3. Design B's schema was
accepted. The 25 and 64 refused requests of the design A rows above were made before the change.

Limits: the facts are the model's reading of each image; global entities merge only when the model
spells them the same way (no dedup by similarity yet); a per-image entity listed under two keys in
one image becomes two nodes; images are sent as stored (see Image inputs). The node MERGE and the
links are separate statements because of a Ladybug bug: in a statement that continues after a
node MERGE, the UNWIND_DEDUP optimization keeps one row per merged key and drops the others, so
`... UNWIND ... MERGE (n:T {key: k}) MERGE (n)-[:E]->(img)` linked an entity seen in several images
to only one of them (`src/optimizer/unwind_dedup_optimizer.cpp`, not fixed).

## Models

The model argument is either an OpenAI-compatible model id (OpenRouter by default, e.g.
`google/gemini-2.5-flash`) or the name of a zero-argument macro holding a configuration:

```cypher
CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};
CREATE MACRO local_llama() AS {model: 'llama3.1', base_url: 'http://localhost:11434/v1'};
```

Recognized fields: `model`, `base_url`, `temperature`, `batch_size`, `threads`, `max_calls`,
`timeout_ms`. The API key is read from `OPENROUTER_API_KEY` (or `LLM_API_KEY`) in the environment of
the process running Ladybug and is never stored in plans or the catalog.

`mock` / `mock:<name>` is an offline deterministic model for tests: BOOLEAN = the input contains a
negative word (bad, awful, boring, worst, ...), STRING = first word of the input (`<n> values` for
`llm_agg`), INT64 = input length in bytes, DOUBLE = word count + 0.5, LIST<STRING> = lower-cased words.
`mock:echo` answers STRING outputs with the serialized inputs themselves (a JSON array), which
shows exactly what a real model would be sent; for `llm_agg` it answers each group with its input
fields as the request carries them (`{"values":[...]}`).

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `llm_base_url` | `https://openrouter.ai/api/v1` | chat-completions endpoint |
| `llm_batch_size` | 16 | rows packed into one request |
| `llm_batch_order` | `arrival` | how the rows to ask are ordered before they are cut into requests: `arrival`, `sort` or `cluster` (G4, see below) |
| `llm_shared_context` | false | a request lists the values several of its rows share once (G4) |
| `llm_batch_tokens` | 0 | estimated tokens of a request's rows (characters / 4); 0: only `llm_batch_size` limits a request (G4) |
| `llm_batch_images` | 4 | distinct images (`{{x, IMAGE}}` inputs) one request carries at most |
| `llm_threads` | 64 | model requests to one endpoint (`base_url`) in flight at once, over all `llm` expressions, statements and threads |
| `llm_max_calls` | 1000 | cost guard: max requests per `llm` expression per query |
| `llm_timeout_ms` | 120000 | read timeout of one request |
| `llm_plan_timeout_ms` | 20000 | read timeout of a question the planner itself asks the model (a plan-time rewrite, a selectivity estimate); such a question is tried twice, then the plan is made without its answer |
| `semantic_placement` | `cost` | where predicates that call `llm()` go (see below) |
| `semantic_batching` | `true` | re-batch rows before `llm()` when they would arrive one per call (see below) |
| `semantic_limit` | `true` | under a LIMIT, stop `llm()` predicates early and compute `llm()` projections only for the rows kept (see below) |
| `llm_share_cache` | `true` | `llm()` expressions of one statement that ask the same question share one cache (see below) |
| `semantic_path_pruning` | `true` | judge `llm()` predicates on the nodes and relationships of a variable-length or shortest path only for the ones the search reaches (see below) |
| `semantic_path_decomposition` | `true` | at plan time, ask the model whether an `llm()` predicate on a whole path splits into conditions on single nodes and relationships, and rewrite it if so (see below) |
| `semantic_join_knn` | 0 | k > 0: an `llm()` join predicate that join decomposition leaves alone is judged only on kNN candidate pairs from the two tables' HNSW indexes (see kNN candidates for semantic joins); 0: off |
| `semantic_join_knn_check` | `true` | with `semantic_join_knn` > 0, ask the model at plan time whether kNN candidates suit the join's semantic predicate, and use them only if so (otherwise every pair is judged); `false`: use them whenever the structure allows (see kNN candidates for semantic joins) |
| `semantic_join_decomposition` | `true` | at plan time, ask the model whether an `llm()` predicate on two nodes (unconnected, or in one pattern without a relationship between them) is the equality, or the difference over a closed list of values, of a value extracted from each, and rewrite it if so (see below) |
| `llm_answer_max_age` | 0 | kept answers older than this many seconds are asked again; 0 keeps them forever (see below) |
| `llm_persistent_cache` | `true` | keep `llm()` / `llm_agg()` answers across statements (in `<database>.llm_answers`) and reuse them (see below) |
| `semantic_selectivity_samples` | 32 | judge an `llm()` predicate on one node for this many random nodes before planning, to estimate the share of rows it keeps; 0 uses the fixed 10% (see below) |
| `semantic_selectivity_ask_model` | true | when (almost) no sampled node passes, ask the model what fraction of the rows pass, within the range the sample allows (see below) |
| `semantic_input_cost` | 10000 | what one `llm()` input of about 50 tokens costs the planner, in rows of join work; lower it for a fast or cheap model, so that graph work weighs more (G2, see below) |

Set them with `CALL llm_batch_size=8;`.

## Placement of semantic predicates (M2)

`semantic_placement` decides where the planner puts a WHERE predicate that calls an expensive
function such as `llm()` (a function whose `ScalarFunction::isExpensive` flag is set; the call may
be nested, e.g. `NOT llm(...)` or `llm(...) = 'yes'`):

* `cost` (default): plans the pattern both ways and keeps, for each such predicate, the placement
  with the lower estimated cost, where the cost of the predicate is the number of *distinct* inputs
  it sends to the model (the runtime deduplicates) times a large per-input constant, plus the usual
  join cost. Pulling up never sends more distinct inputs; it sends fewer when the joins remove
  nodes, unless the optimizer's semi-mask already narrows the pushed-down scan to the same nodes.
  The estimate predicts that semi-mask from the plan, knows when the joins can repeat a node (e.g.
  a movie with many reviews), counts only the nodes that have the pattern's edges at all (degree
  statistics: only movies with a review can come out of a join with reviews) and uses column
  statistics, e.g. a prompt that only reads `{{m.genre}}` has at most as many inputs as there are
  genres. The column statistics estimate the distinct values (a HyperLogLog, about 13% off), so
  they are not a cap: a plan that judges part of the nodes asks about the values those nodes hold,
  each value held by rows / values nodes (G2). Before G2 the estimate capped every plan, so on a
  column of distinct values estimated 15% low, a search reaching 85% of the nodes cost as much as
  judging all of them. One input costs `semantic_input_cost` (default 10000) rows of join work when it has
  about 50 tokens, and in proportion to 50 + its tokens otherwise (G2): an input of 500 tokens
  costs 5.5 times as much, one of 10 tokens 0.6 times. The tokens of a predicate's inputs are
  measured on the plan-time sample (see Selectivity estimates); without a sample every input
  counts as 50 tokens. With two to four such predicates in one MATCH it plans every combination
  of pushed-down and pulled-up predicates and keeps the cheapest whole plan (e.g. a movie predicate on the movie
  scan and a review predicate after the join), with more it moves one predicate at a time.
* `pushdown` (the M1 behaviour): like any other predicate, as early as possible, usually directly
  on the node scan. Cheap when the semi-mask narrows the scan, very expensive when it does not.
* `pullup`: after all joins of its MATCH pattern, so the model only sees rows that survive the
  joins.

With every setting: cheap predicates on the same node stay on the scan and run first, even when
the expensive one looks more selective (`llm(...) = 'yes'` is estimated like an equality); several
expensive predicates at the same place run in the order of their estimated distinct inputs (fewer
first), in planning and in execution alike; a
conjunction such as `WITH m, count(*) AS n WHERE n > 10 AND llm(...)` is split so that `n > 10`
removes groups first; the predicate is never moved below an aggregate; and inside `OPTIONAL MATCH`
it stays in the optional part, so results do not change.

**Predicates across patterns (2026-11-19).** A MATCH of several patterns that no relationship
connects, such as `MATCH (s:Product), (l:Product), (u:Product), (x:Product)`, is planned pattern by
pattern and the patterns are then joined by cross products. A predicate that reads nodes of two
patterns, such as a semantic join (decomposed or not), used to run only after the last cross product,
over every combination of all patterns. Now it runs right after the first cross product that brings in
all of its nodes, and the planner takes next a pattern that such a predicate connects to the patterns
already joined (in the written order otherwise). SemBench E-Commerce Q11 (black shoes, bottom and
top and an accessory, all of one brand: four patterns, three "same brand" semantic joins) used to
materialize every combination of the four filtered product sets before the first semantic join and ran
out of memory on Gemini 3.8 Flash (the buffer pool filled up in all three runs). The cross products now
alternate with the semantic joins: s × l, the s–l semantic join, then × u, the l–u semantic join,
then × x, the u–x semantic join. A predicate across patterns is never pulled up, under any
`semantic_placement`: it runs after the joins of its patterns anyway, and pulled up after the last
cross product a decomposed one (an expensive equality) stayed a filter over every combination
instead of becoming a hash join. That is what happened in the third of three Gemini runs of Q11
after the first change: the planner's answers (decomposition, selectivity samples) differ from run
to run, that run pulled predicates up, and it ran out of memory again. After each cross product the
cheap predicates run first, then the expensive equalities that join its two inputs (each becomes a
hash join), then the other expensive predicates; an expensive filter between such an equality and
its cross product would keep the optimizer from finding the cross product. Pulled-up predicates of
one pattern still run after all cross products. Among the paper's queries only SemBench
E-Commerce Q10 (three patterns) and Q11 get a different plan (EXPLAIN of every query and ablation
on fresh copies of the databases, with and without join decomposition). Test:
`LlmSemanticJoinChain` in `test/test_files/function/llm.test`.

## Batching across vectors (M2)

`llm()` batches the rows of one vector. After a join, a vector often holds a single row, so a
filter or projection there would make one model request per row. With `semantic_batching` (on by
default), when an expression that calls `llm()` does not read straight from a node scan, the planner
first inserts an `ACCUMULATE`: the rows are materialized and scanned back in vectors of up to 2048
rows, so each call gets a whole batch. This covers pulled-up predicates, predicates over two
variables (which run after the join even with `pushdown`) and `RETURN llm(...)` after a join. A
filter directly on a node scan is left unchanged. `CALL semantic_batching=false` restores the
one-row-per-call behaviour for comparisons. Measurements: `docs/llm_m2_changes.md`.

UNWIND and SET evaluate their expression one row at a time. With `semantic_batching`, an expensive
expression there (`UNWIND llm(...) AS t`, `SET n.x = llm(...)`) is first computed by a projection
that keeps everything else in scope and gets whole batches; UNWIND and SET then read the computed
column (M5 phase 1). 100 nodes take 7 requests instead of 100. `MERGE ... ON CREATE / ON MATCH SET`
and property values in `CREATE` are not covered.

## LIMIT (M2)

With `semantic_limit` (on by default):

* A WHERE predicate that calls `llm()` and sits right below a LIMIT (only projections in
  between, e.g. `MATCH (r:Review) WHERE llm(...) RETURN r.id LIMIT 10`) is evaluated in slices,
  one slice at a time over all threads: first twice the rows still missing (at least
  `llm_batch_size`), then as many rows as the pass rate seen so far says are still needed (plus
  50%), but at most twice the previous slice, until skip + limit rows have passed.
  The slices are drawn from each vector (up to 2,048 rows) in a fixed shuffled order, so that
  every slice is a random sample of the vector: rows that pass often arrive together (the posts
  of one author after a join), and slices that follow the order of the rows then see a pass rate
  far from the vector's. The rows of a slice are still evaluated, and the rows that pass
  returned, in their order in the vector. When an ORDER BY is below the predicate the slices
  follow the order of the rows instead, and the LIMIT keeps the first rows that pass (`EXPLAIN`:
  `stops after N rows in order`). (Until November 2026 slices always followed the order of the
  rows and could be twice all rows evaluated so far; `docs/llm_case_limit_early_stop.md` tells
  what that cost.)
  The requests of a slice still run concurrently. `EXPLAIN` shows `stops after N rows` in the
  filter's box. With `semantic_placement = cost`, a single MATCH followed by `RETURN ... LIMIT k`
  prefers the placement where the predicate can stop early.
* With a LIMIT and no DISTINCT, an `llm()` projection that is not a sort key is computed after
  ORDER BY/SKIP/LIMIT, only for the rows kept, e.g. `RETURN m.title, llm(...) ORDER BY m.title
  LIMIT 5` makes 5 calls, not one per movie. This also applies to `llm_agg`: only the groups the
  LIMIT keeps are summarized.

* `ORDER BY llm_score(...) LIMIT k`, with the score as the only sort key and no operator that
  drops rows between the score and the LIMIT: the projection that computes the score evaluates
  it in slices (as the filter above does) and stops asking the model once skip + limit rows
  sort first, since no other row can sort before them. Under DESC those are the rows with the
  top score of the scale, under ASC the rows with the bottom score. NULL sorts as the largest
  value: under DESC the rows with a NULL input (hence a NULL score, known without the model)
  always go on to the sort and count towards the limit, also after the stop; under ASC they
  sort last and do not count. The first slice holds the rows needed if every score of the
  scale were as frequent (10 rows for each row still needed, on the default scale). When fewer
  than skip + limit rows reach the best score, every row is scored and the result is the same
  as without the early stop. `EXPLAIN` shows `stops after N rows with score S` in the
  projection's box. In a WHERE, `llm_score(...) >= 8` is a predicate like any other. See
  `docs/llm_score.md` for the rule, the NULL handling and measurements (83,706 reviews, top 5:
  5,243 calls without the stop, 15 with it).

`CALL semantic_limit=false` restores the earlier behaviour for comparisons. Measurements:
`docs/llm_m2_changes.md`.

## Variable-length paths (M3 phase 2)

With `semantic_path_pruning` (on by default), for variable-length joins (WALK, TRAIL, ACYCLIC):

* The part of a path node predicate `(r, n | WHERE ...)` that calls `llm()` is not evaluated on the
  whole node table before the search. Instead, before each hop the search judges the nodes it is
  about to extend (the nodes reached by the previous hop) and does not extend the ones that fail.
  The source is not judged (it is not an intermediate node), nor are the nodes of the last hop.
  Conjuncts that do not call `llm()` still filter the whole table up front, and only reached
  nodes that pass them are judged.
* A predicate that calls `llm()` and reads only the end node of the path (e.g. `WHERE llm(...
  {{t.code}} ...)` for `-[*1..3]->(t)`) is judged, after the search from each start node, only on
  the nodes the search reached, when the plan extends the path towards that node. Without this,
  the predicate filters a scan of the whole node table that is then joined with the path.
* The part of a relationship predicate that calls `llm()` (and reads only properties of the
  relationship that every relationship table of the pattern has) is not evaluated while scanning
  the edges of one frontier node at a time. Before each hop, the edges of all nodes about to be
  extended are judged in batches, and the search follows only the passing ones. Conjuncts that do
  not call `llm()` stay in the scans.
* With several start nodes, the nodes and edges are judged one level at a time for all start nodes
  together (a search from all of them at once, before the per-start-node searches), so a level
  costs one round of requests instead of one per start node.
* Each node and each edge is judged at most once per query, over all start nodes; with
  `llm_share_cache` an intermediate node and an end node asking the same question share the
  answer.
* `EXPLAIN` shows `Lazy path node predicate: ...`, `Lazy path rel predicate: ...` and
  `Lazy output node predicate: ...` in the RECURSIVE_EXTEND box.

The rows are the same as without pruning. `CALL semantic_path_pruning=false` restores the earlier
behaviour for comparisons. Measurements: `docs/llm_m3_changes.md`.

**Shortest paths (M5 phase 3).** SHORTEST, ALL SHORTEST, WSHORTEST and ALL WSHORTEST searches are
pruned the same way: path node and relationship predicates are judged before each iteration for the
nodes it extends and their edges, an end node predicate after the search for the nodes it reached,
and several start nodes level by level together. As in variable-length joins, the path node
predicate applies to the intermediate nodes only: a node that fails it can still be the end of a
shortest path, but no path continues through it (with or without pruning). Until M5 phase 3 a
shortest path search also kept failing nodes from being the end of a path, which made the result
depend on the direction the planner searched in; write a condition on the end node in `WHERE` when
the end must pass it too. Measurements: `docs/llm_m5_changes.md` (phase 3).

**Endpoints of the scanned edges (G3 step 1).** In a recursive pattern's predicate
`(r, n | WHERE ...)`, `start_node(r)` and `end_node(r)` are the stored source and destination of
each edge the search scans: the same nodes as `from` and `to` of `{{r, INC}}`, in the stored
direction whatever the arrow of the pattern and the direction of the search. Their properties can be
read by traditional predicates (`end_node(r).length > 20`) and by semantic predicates, also in
placeholders:

```cypher
MATCH (c:Comment)-[:replyOf_Comment* 1..4 (e, n | WHERE llm('gemini',
    'Do the reply {{start_node(e).content}} and the message it replies to, {{end_node(e).content}},
     discuss a common subject? {yes BOOLEAN}'))]->(x:Comment)
WHERE c.id = 32493 RETURN x.id;
```

A placeholder may put `start_node(...)`, `end_node(...)` or `previous(...)` (step 2) in place of a
variable, followed by a
property chain or a property list: `{{start_node(e).content}}`, `{{end_node(e) {.content}}}`,
`{{start_node(e)}}` (the whole node). Outside recursive patterns they give the endpoints of the
pattern's relationship. A conjunct that reads them is judged per search level for the edges of the
nodes about to be extended (as `{{r, INC}}`), also when it is a traditional predicate and also with
`semantic_path_pruning` off, because the scans cannot read the endpoints; traditional conjuncts run
before semantic ones. A conjunct cannot read both `n` and an endpoint. Measurements:
`docs/llm_g3_changes.md`.

**Consecutive relationships (G3 step 2).** `previous(r)` is the relationship just before `r` on
the path, in the pattern's left-to-right order whatever the direction of the search. A conjunct that
uses it is a condition on every pair of consecutive relationships of the path; the first
relationship has no previous one and is not checked by such a conjunct. It combines with the
endpoints: `start_node(previous(r))`, `{{previous(r), INC}}`.

```cypher
-- no flight lands in the country the previous flight left from
MATCH (s:Airport)-[f:FLIGHT* 2..3 (r, n | WHERE llm('gemini',
    'A traveller flies from the airport with IATA code {{start_node(previous(r)).code}} to
     {{end_node(previous(r)).code}}, then on to {{end_node(r).code}}. Is the last airport in a
     different country from the first one? {yes BOOLEAN}'))]->(t:Airport)
WHERE s.code = 'ANC' RETURN t.code, length(f);
```

Before each hop the search judges, in batches, the pairs (edge that reached a node, edge the node is
about to follow) not judged before, and follows an edge only after a reaching edge whose pair
passes; writing the paths checks every pair again. Each pair is judged at most once per query, and
several start nodes are judged level by level together. Such conjuncts are always judged this way
(also traditional predicates, and with `semantic_path_pruning` off), and `EXPLAIN` shows them as
`Lazy path rel pair predicate`. Supported in WALK, TRAIL and ACYCLIC patterns, not in shortest path
searches; a conjunct cannot read `n` together with `previous(r)`, and `previous(previous(r))` is an
error.

## Graph-aware batching (G4)

By default the distinct inputs an `llm()` call receives (up to a vector of 2,048 rows at a time) are
cut into requests of `llm_batch_size` rows in the order they arrive, and every row writes its inputs
in full. Rows often share content: the plot of a movie in the rows of its reviews, a message in the
two reply edges it is on, a node in several subgraphs.

* `llm_shared_context = true`: a request first lists the values at least two of its rows share
  (any JSON value of the inputs at least 32 characters long, at any depth: a text, a node, a
  property object), each once as `"@1"`, `"@2"`, ..., and the rows use those names. The listing is
  used only when it makes the request shorter. Answers are still kept per full input. Not used for
  `llm_agg`.
* `llm_batch_order = 'sort'` groups rows by the longest value they share with another row;
  `'cluster'` fills each request greedily with the rows that share the most characters with what it
  already holds. Both only matter with shared context, and only when rows sharing content arrive
  apart.
* `llm_batch_tokens = N` closes a request once its rows would exceed about N tokens (with shared
  context, an input value repeated in the request counts once), so with a larger `llm_batch_size`
  more short or overlapping rows go into one request.
* `llm_usage()` reports `request_chars`, the characters of rows and shared values the requests
  carried (also for mock models).

Shared context pays when the shared values are background (a plot under its reviews: 57% fewer
prompt tokens, same accuracy). It hurt when the shared values are what is compared (messages of
reply edges) and with subgraph inputs and a question about their structure (the node properties
several subgraphs share become `"@k"` names: 6-22% fewer prompt tokens, accuracy 1.00 to 0.89-0.92,
longer and less reliable replies). All three settings are off by default. Measurements:
`docs/llm_g4_changes.md`.

## State in a recursive pattern (G3 step 4)

A variable-length pattern can carry a state along each path, written in its predicate:

```cypher
MATCH (p:Post)<-[r:replyOf_Post|:replyOf_Comment* 1..4 (e, n |
        STATE s = llm('gemini', 'We follow a forum thread from a post down through its replies and
            count how many times the subject changes. Changes so far: {{s}}. Message:
            {{end_node(e).content}} Reply to it: {{start_node(e).content}} If the reply and the
            message discuss no subject in common, the subject changes once more. Give the new count
            as {state STRING} (just the number).')
        INITIAL '0'
        WHERE s <> '2' AND start_node(e).content STARTS WITH 'About '
              AND end_node(e).content STARTS WITH 'About ')]-(c:Comment)
WHERE p.id IN [32484, 32756]
RETURN p.id, c.id, length(r), s;
```

* `STATE s = <expression> [INITIAL <constant>]` comes first in `(e, n | ...)`, before the optional
  `WHERE`. The state of a path is `INITIAL` (a constant; the empty string by default) at the left
  node of the pattern, and after each relationship the value of the expression. In the expression,
  `s` is the state before the relationship, `e` the relationship (its properties, `start_node(e)`,
  `end_node(e)`, `{{e, INC}}`, `{{e, EXC}}`) and `n` the node the relationship reaches (also when
  that is the end of the path, unlike in `WHERE`, where `n` is an intermediate node). The
  expression must be a STRING: usually `llm()` with one output `{state STRING}`, but any
  expression works (`s + n.kind`).
* A conjunct of `WHERE` that reads `s` is a condition on the state after each relationship (and on
  the initial state): a path whose state fails it is not returned and not extended. Such a
  conjunct can read only `s`; the other conjuncts are conditions on nodes and relationships as
  before.
* Outside the pattern `s` is the state at the end of the path, usable in `WHERE` and `RETURN`.
  There is a row per path, as for any variable-length pattern; a state does not change which paths
  the pattern has.
* The state runs along the pattern from left to right whatever the arrows, so the search always
  starts from the left node (the planner does not choose the direction for such a pattern).
* The search extends all sources level by level. For each level it asks the expression once per
  distinct (state before, relationship, node reached), in batches, so paths that meet in a node
  with the same state share the next questions, as `semantic_traverse` does by merging states.
  Conditions on intermediate nodes and on relationships are judged before, so the expression is
  not asked for steps they exclude; a condition on the end node (in the outer `WHERE`) after.
  With a LIMIT the sources are searched in groups that double in size.
* WALK, TRAIL and ACYCLIC patterns; not shortest paths, and not together with `previous(e)`.
  `STATE` and `INITIAL` are not reserved words. `EXPLAIN` shows `State: ...` in the box of the
  recursive extend.

Design and measurements: `docs/llm_g3_step4_design.md`, `docs/llm_g3_changes.md` (section 4).

## Stateful traversal (G3 step 3)

The table function below is the earlier form of the same search (the state in a pattern, above,
is planned with the rest of the MATCH). It merges equal states at a node and returns each state
once, and takes its sources as a list of primary keys.

`CALL semantic_traverse(graph, sources, model, prompt, ...)` searches a projected graph
(`CALL project_graph`) from the source nodes, carrying a state written by the model:

```cypher
CALL project_graph('T', {'Post': 'n.content STARTS WITH "About "',
                         'Comment': 'n.content STARTS WITH "About "'},
                   ['replyOf_Comment', 'replyOf_Post']);
CALL semantic_traverse('T', [32484, 32756], 'gemini',
    'We follow a forum thread from a post down through its replies and count how many times the
     subject changes. Changes so far: {{state}}. Message: {{end_node(rel).content}} Reply to it:
     {{start_node(rel).content}} If the reply and the message discuss no subject in common, the
     subject changes once more. Give the new count as {state STRING} (just the number).',
    source_table := 'Post', direction := 'bwd', max_depth := 4, initial_state := '0',
    drop_states := ['2'])
RETURN source.id, node.id, depth, state;
```

* `sources` is a list of primary keys of the source table (`source_table`, needed when the graph has
  several node tables).
* At every step, for each state (node, state text) and each edge of its node in `direction`
  (`'fwd'`, the default, `'bwd'` or `'both'`), the model answers the prompt. The prompt can use
  `{{state}}` (the current state; `initial_state`, empty by default, at the sources), `{{node}}`
  (the node the edge reaches), `{{rel}}` (the edge: its properties, `{{rel, INC}}`,
  `{{rel, EXC}}`, `start_node(rel)`, `end_node(rel)` in the stored direction) and `{{source}}`.
* Outputs: `{state STRING}`, the new state, required; `{keep BOOLEAN}`, optional, false ends the
  branch. A state listed in `drop_states` also ends the branch.
* States of the same source at the same node are merged when their texts are equal (ignoring case
  and spacing); at most `width` (4) different states per source and node are kept, the first ones
  reached. A merged state is not extended again, so a state is reported once, at the smallest
  depth. `max_depth` (3) bounds the steps.
* The result has a row per state reached in one or more steps: `source`, `node` (both nodes),
  `depth` and `state`.
* All states of a level are asked together, in batches; each (state, edge, node reached) question
  is asked once per call (also per source if the prompt uses `{{source}}`).

Give the model a state with a few possible values (a count, a label from a short list) so that
states merge, and let `drop_states` end a branch: in the G3 measurements, asking the model for
`{keep BOOLEAN}` as well made it stop branches it should have continued. When the state update is an
edge-level judgment plus bookkeeping, as in the example, judging every edge once and keeping the
state in the application is as cheap and was more accurate. Measurements: `docs/llm_g3_changes.md`.

## Plan-time rewrites (M3 phase 3)

Two kinds of semantic predicates have one input per combination of rows: a predicate on a whole
path (`{{p}}` for `p = (a)-[*1..3]->(b)`, one input per path) and a predicate on two nodes that the
MATCH does not connect (one input per pair). Many of them can be split into predicates whose
inputs are single nodes, but whether a predicate can be split depends on what it means. So, while
binding the MATCH, the binder asks the model once: it sends the predicate's instruction and a
description of its inputs (labels, property names and types), and asks for a structured answer.
If the model says the predicate can be split, the binder replaces it with the parts, which are
ordinary `llm()` calls with the original model configuration; otherwise, or if the request fails
or the answer cannot be used, the query runs as written.

**Path predicates** (`semantic_path_decomposition`). A conjunct of WHERE that is an `llm()` call
with one BOOLEAN output and a single input, a named path `p = (a)-[r*l..u]->(b)`. The model may
split it into a condition on the start node, on the end node, on every intermediate node (or on
at least one intermediate node), and on every relationship, each a yes/no question about one node
or relationship. The rewrite puts

* the start and end conditions into WHERE (`llm(..., 'S {{path_start}} {yes BOOLEAN}')`, with
  `path_start` / `path_end` naming `a` / `b`);
* the "every intermediate node" condition into the node predicate of `r`, and the "every
  relationship" condition into its relationship predicate with all properties of the relationship
  (`{{path_edge {.p1, .p2}}}`); with `semantic_path_pruning` the search judges only the nodes and
  edges it reaches;
* the "at least one intermediate node" condition into WHERE as
  `any(path_node IN nodes(r) WHERE llm(...))`, judged once per distinct node.

For example, `WHERE llm(m, 'Is {{p}} a trip on which every stop after the start is an airport
located in Europe? {yes BOOLEAN}')` became, with Gemini 2.5 Flash, a node predicate and an end-node
predicate, both "Is this airport located in Europe?". The rewrite is not done when the pattern has
other shapes (e.g. several relationships in `p`), when the model asks for an edge condition but the
relationship has no properties, or when the query already uses one of the names `path_start`,
`path_end`, `path_node`, `path_edge`, `path_rel`.

**Predicates on two nodes** (`semantic_join_decomposition`). A conjunct of WHERE that is an
`llm()` call with one BOOLEAN output whose inputs each depend on one pattern node, with exactly two
such nodes `a` and `b`, either in different patterns of the MATCH (so the plan would join them with
a cross product) or, since 2026-11-16, in one pattern without a relationship between them (see
below). The model may answer that the predicate holds exactly when a value extracted from `a`'s
inputs alone equals a value extracted from `b`'s inputs alone, give the two extraction
instructions, and, if the value has at most 50 forms, list them. The answer must also name the
comparison between the two values (`equal`, `not equal`, `less than`, `greater than` or `other`);
only `equal` and `not equal` are rewritten, so that "is a larger than b" is not turned into an
equality, and `not equal` only with a list of at least two values (two free-form values can differ
in spelling alone). The predicate becomes

```
lower(llm(m, 'F {{a.x}} Answer with exactly one of: v1; v2; ... {value STRING}')) =
lower(llm(m, 'G {{b.y}} Answer with exactly one of: v1; v2; ... {value STRING}'))
```

(with `<>` for `not equal`), which asks the model once per distinct input of `a` and once per
distinct input of `b` instead of once per pair: all calls of one `llm()` expression share one
cache. The answer also says (`other`, 2026-11-16) whether a row can fit none of the listed values
and then makes the answer no for every pair it is in: a mixed or neutral review is in no pair of
"both are positive or both are negative" or of "one is positive and the other is negative".
Without it Claude Haiku 5.5 declined SemBench Movie's pairs of reviews ("a neutral or mixed review
would need a third value"). With `other`, and always for `not equal`, the extraction may answer
"none", and each side compares by its value's position in the list,
`nullif(list_position(['v1', 'v2', ...], lower(llm(...))), 0)`, which is NULL for an answer outside
the list: such a row satisfies neither `=` nor `<>`, where as a string it would differ from every
listed value. The planner is told that the question judges a row by the value it leans to, so
the extraction gives a row the value that fits it best and none only if no value fits at all: with
"clearly positive, else none" Haiku left 44 of the 128 reviews of SemBench's SM7 without a value
(F1 0.54). Measured on SM7 with Haiku (2026-11-16, one run each): asked per pair, 1,024 calls,
$0.74, 252 s, F1 0.78; split, 15 calls, $0.006, 11 s, F1 0.73 (precision 0.85, recall 0.64; 113
reviews got a value). The optimizer turns the cross product and an equality into a hash join whose
keys are the two expressions, computed in a projection on each side. (Expression join keys are
used only for equalities that call `llm()`; other equalities between expressions keep the cross
product and the filter.) The decomposition is an approximation: when the two sides spell the same
value differently, the pair is lost.

With image inputs (2026-11-15) the inputs are described to the model as images, and the question
gets a paragraph saying that a question about images is itself a visual judgement of each
picture, so that borderline pictures alone do not make a decomposition inexact: a question about
attributes that can be read off each picture (the kind of object, its colour) may be split, one
that compares the pictures otherwise (do they look alike, does the image fit this description)
may not. Without the paragraph Haiku 5.5 refused to split "do both images show the same kind of
object in the same dominant colour" (SemBench ecomm Q9), naming borderline colours; with it, it
split that question into "<object type>|<colour>" per image with a fixed list of colours, and kept
refusing the other two. The extraction prompts keep the images (`{{a.image,IMAGE}}`). On Q9
(fashion500, 35 products, 1,190 ordered pairs, Haiku 5.5): 35 rows asked in 10 requests (one is
the planner question), $0.015 and 10 s, F1 0.77, against 1,190 rows, $0.68 and 76 s, F1 0.62 for
the pairwise question. A hand-written extraction with "one or two lower-case words" for the kind
reached F1 0.97: the model's own instruction asked for a single noun, which put shirts and
t-shirts together.

The model writes one extraction instruction for each side. When both sides read the same
properties of the same tables (a self-join such as Q9), both sides use the first one
(2026-11-15). Before, two wordings could label the same picture differently, so the two sides
disagreed on equal inputs, the result was not symmetric, and every image was asked twice. In one
run of W23 the model wrote two different instructions: 70 rows were asked and F1 was 0.56, while
other runs asked 35 rows. With one instruction, the two calls ask the same question up to
variable names and share one runtime: each image is asked once and gets one value. In five runs
of W23 the engine asked 35 rows (10 to 12 requests, $0.015 to $0.016), and every result was
symmetric. F1 was 0.72, 0.84, 0.57, 0.84 and 0.74: the planner question is asked again in every
run, and the instruction it gets back sets how fine the labels are (a single noun puts shirts and
t-shirts together).

The equality becomes a hash join also below cheap conditions on both sides (2026-11-15). In W23,
`a.id <> b.id` was a FILTER between the decomposed equality and the cross product, and the
optimizer (`findExpressionJoinCrossProduct` in `filter_push_down_optimizer.cpp`) looked for the
cross product only through ACCUMULATE, PROJECTION and FLATTEN: the equality stayed a filter over
every pair, 2,380 rows (1,190 pairs, two keys each) reached the two `llm()` calls, and only the
cache kept the model from being asked more than 35 rows. It now also passes a FILTER that is not
expensive and needs both sides; the hash join goes below it, and the condition applies to the
join's output. It still stops at an expensive FILTER (an `llm()` filter above the join would be
asked about more rows) and at a FILTER on one side, which must keep reducing the rows whose keys
are asked.

When decomposition is declined, `semantic_join_knn` is set and both tables have an HNSW index of
one vector type, a second planner question asks whether kNN candidates suit the semantic
predicate (see kNN candidates for semantic joins, `semantic_join_knn_check`). It describes the
inputs as the decomposition question does, says that each row has an embedding and that only the
nearest rows of the other side would be asked, and asks for `{"reason", "knn_suitable"}`: true for
judgements of how well two contents match as a whole, false for attributes read off each side and
compared, for orders and differences, and when in doubt. Unlike the rewrite questions it does not
ask whether the plan is exact: the candidates are an approximation the query turned on. mock:
`mock:decompose` says suitable for instructions with "look alike" or "fit"; the other mock models
always say suitable.

**Cost and caching.** The answer to a planner question is cached for the lifetime of the process,
keyed by the model configuration, the instruction and the input description, so a question is
asked once per process, including for `EXPLAIN` and prepared statements; a failed request is not
cached and is asked again next time. The planner's requests count in `llm_usage()` (one call
each). `EXPLAIN` runs the rewrite, so it can call the model, and shows the plan that will run: the
new predicates appear as `_LLM_CALL(...)` with the condition the model wrote, in FILTER boxes, in
`Lazy path node predicate` / `Lazy path rel predicate` lines, or as the hash join's keys.

**Offline models.** `mock` answers every planner question with "cannot be split", so queries on
the mock model are not rewritten. `mock:decompose` answers by fixed rules for regression tests:
"every node" splits a path predicate into start, end and intermediate conditions, "every stop
after the start" into end and intermediate, "some node" into "at least one intermediate node",
"every edge" into an edge condition, " same " splits a predicate on two nodes into extracting
a key from each, and " opposite " into keys that must differ (values `red`, `blue`, with
`other`: a key outside them is in no pair).

The rewrite changes the query if the model's answer is wrong, and the answer can differ between
processes. `CALL semantic_path_decomposition=false` and `CALL semantic_join_decomposition=false`
turn the rewrites off. Measurements: `docs/llm_m3_changes.md`.

## Selectivity estimates (M3 phase 4)

The cost model needs the share of rows a semantic predicate keeps: it decides which of several
predicates on the same rows runs first, how many rows the joins after a predicate see, and how
far a LIMIT reads. Without an estimate every predicate keeps 10%. With
`semantic_selectivity_samples` = K (default 32), before planning a MATCH each conjunct of WHERE
that calls an expensive function and reads a single node of the pattern is judged for K random
nodes of that node's tables (the same nodes every time; all of them if the table has at most K),
and its selectivity is estimated as (passed + 0.5) / (judged + 1). The predicate is evaluated as
written, through the statement's `llm()` runtime, so the sampled answers stay in its cache: when
the plan judges the whole table anyway, sampling costs nothing extra; otherwise at most K inputs.
Sampling is skipped when no plan choice depends on it (a single node, no relationship, at most
one such predicate), and a failed sample (e.g. the model cannot be reached) falls back to 10%.

The estimates are used for:

* the order of several semantic predicates evaluated one after another: by
  `distinct inputs × input size / (1 - selectivity)`, so a predicate with few or short inputs,
  or one that removes most rows, goes first (with equal estimates the order is the same as
  before; the input size is the factor of the Placement section);
* the rows after a semantic filter, hence the cost of the joins after it and the placement of the
  other predicates;
* the number of rows a predicate right below a LIMIT reads before it stops: `2 × LIMIT /
  selectivity`.

Estimates are kept on the database, keyed by the predicate, its tables and their numbers of
rows, so later queries, `EXPLAIN` and prepared statements reuse them; a table that grows or
shrinks is sampled again. `CALL semantic_selectivity() RETURN *` lists them (predicate, condition,
tables, samples, passed, model_estimate, selectivity, input_tokens). `input_tokens` is the average
length of the predicate's serialized inputs (characters / 4), measured on the lookup sample of
*Known answers* below (G2). Sampling calls count in `llm_usage()`. Note
that `EXPLAIN` samples too, like the plan-time rewrites.

**M5 phase 2 refinements.**

* *Cheap conditions.* With cheap predicates on the same node (`a.country = 'US' AND llm(...)`),
  only nodes passing them are sampled (the `condition` column); the estimate is the share among
  the rows the semantic predicate actually sees.
* *Rare predicates.* A sample with at most one pass is doubled, up to 4K nodes. If it still has at
  most one, the model is asked once what fraction of the rows pass (without being told the
  sample), and its answer is clamped to the sample's 95% Wilson interval (`model_estimate`).
  `semantic_selectivity_ask_model=false` turns the question off.
* *Known answers.* A second sample of 4K nodes is only looked up, never sent to the model: the
  share h of inputs already answered (in the statement's cache or the answer store) scales the
  predicate's cost by 1 - h, both in placement and in the evaluation order
  (`distinct inputs × (1 - h) / (1 - selectivity)`).
* *Paths.* The node predicate of a variable-length relationship, `(r, n | WHERE llm(...))`, is
  sampled too; a path then adds `degree × (1 + s + ... + s^(u-1))` rows per start node instead of
  `degree × u`.
* *Search direction.* `x IN [v1, ..., vn]` keeps n / (distinct values of x) of the rows. With
  `semantic_placement = cost` and up to three variable-length relationships, the planner plans
  each choice of the end each search starts from and keeps the cheapest by join cost plus model
  inputs, so that an end-node predicate is judged lazily from the cheap, selective end.

**G2: cheap conditions on other nodes.** In a pattern with such a predicate, every cheap WHERE
conjunct on a single node that the statistics do not estimate (anything but an equality or an IN
list: a range, `STARTS WITH`, `CONTAINS`, ...) is judged for 1,000 random nodes of its tables
(all of them if there are fewer), with no model call, and keeps (passed + 0.5) / (judged + 1) of
the rows instead of 10%. How many nodes a search judges depends on how many it starts from: on
OpenFlights, `s.code STARTS WITH 'BO'` keeps 17 airports, estimated at 21; at 10% (607 airports)
two flights would reach almost every airport, and the planner would judge all 6,072 first. These
estimates are not kept on the database and not listed by `semantic_selectivity()`; `EXPLAIN
LOGICAL` shows them as the filter's cardinality.

**End-node predicates of a path.** A predicate on the end node of a variable-length path that sits
on the end node's scan, joined with the path, is judged by the path search only for the end nodes
it reaches (M3 phase 2). The placement cost now counts it that way instead of as the whole table,
so the predicate stays on the scan rather than moving after the joins, where every path row
reaches it and the answers come in many small batches: on OpenFlights (paths of one to three
flights from JFK) this halves the model calls.

The end nodes a search reaches are counted from its paths: `d + d² + ... + d^u` per start node for
degree d and up to u hops (`d^i × s^(i-1)` of length i with a node predicate of selectivity s),
at most one per relationship (and per node for a shortest path), and then as many distinct nodes
as that many draws from the end node's table give (G2). Before G2 the count was read from the
search operator's row estimate, which the planner never set, so a search was taken to judge about
one node: searching from 1,000 end nodes that reach every start node looked cheaper than judging
the start nodes first and searching from the 1% that pass. The join rows of a search are
estimated as before (`degree × u` times `recursive_pattern_factor`); the number of paths only
counts the nodes a search judges.

Limitations: 32 samples cannot tell a 0.05% predicate from a 1% one (both usually have no pass);
the sample is drawn from the whole table, independently of cheap conditions on the same node; and
predicates that read several nodes (e.g. on a whole path, or on two nodes) keep the fixed 10%.

## Answers kept across statements (M3 phase 5)

With `llm_persistent_cache` (on by default), every answer `llm()` or `llm_agg()` gets from the
model is kept by the database under a key made of the question and the input it was about: the
model, endpoint and temperature, the task (row or aggregate), the instruction with variable names
replaced by positions (so `{{n.code}}` and `{{t.code}}` match), the output names and types, and
the serialized input row (the same JSON the model sees). A later statement, or a later process,
that asks the same question about the same input takes the answer from there instead of the
model. Batch size, threads and limits are not part of the key.

* Because the input is part of the key, an answer never outlives its data: after
  `SET n.text = ...` the node has a new key and is asked again; new nodes are asked; everything
  else is reused. A changed prompt, output type or model is a different question.
* A database on disk keeps the answers in `<database file>.llm_answers`, an append-only text file
  (format 2: a version line; a `Q\t<question id>\t{"model": ..., "instruction": ...}` line per
  question; then `<128-bit key in hex>\t<unix seconds>\t<question id>\t<answer as JSON>` per
  answer), read on first use. Answers are appended in one write per batch, so several processes
  can share the file. Files of format 1 (`<key>\t<answer>`, written by M3 phase 5) are still read.
  An in-memory database keeps the answers in memory for the lifetime of the database object.
* A database opened read-only reads the file but does not add to it.
* Answers the model failed to give are not kept. `llm_generate` and the plan-time questions of
  phase 3 are not kept; the plan-time samples of phase 4 are (they are ordinary `llm()` answers).
* `CALL llm_usage()` has a `stored_hits` column (inputs answered from the store), also shown as
  `stored_hits` in `PROFILE`. `cache_hits` (inputs that reached the function minus inputs sent)
  includes them.
* `CALL llm_answers() RETURN *` lists the kept answers per question: question id, model,
  instruction (canonical form with outputs, e.g. ``is `$1.text` ok `x` -> x BOOL``), number of
  answers, oldest and newest, and the file. Answers of format 1 have no question.
* `CALL llm_clear_answers() RETURN removed` forgets all answers and removes the file;
  `CALL llm_clear_answers('<question id or model>') RETURN removed` forgets one question's answers,
  or those of every question of a model, and rewrites the file. (These procedures, like
  `llm_compact_answers`, need a `RETURN`.)
* `CALL llm_compact_answers() RETURN removed` rewrites the file with the latest answer per key and
  without answers older than `llm_answer_max_age`. (Answers to inputs that changed cannot be
  recognized as dead, since the data may change back; clear them by question or age.)
* With `llm_answer_max_age` = N > 0, answers older than N seconds are asked again (the provider may
  have changed the model behind a name; replies carry no model version). Answers of format 1, whose
  age is unknown, count as too old.

The answers are not part of the database's transactions: they are a cache, and losing them only
means asking again. Turn the store off with `CALL llm_persistent_cache=false` for measurements that
must start cold.

## Execution

* Rows whose inputs contain NULL are not sent; their result is NULL.
* Within one evaluation, identical inputs are sent once (deduplication); answers are cached for
  the lifetime of the bound expression and shared by all worker threads. A thread that meets an
  input another thread is asking for right now waits for that answer instead of asking again.
* With `llm_share_cache` (default on), `llm()` expressions of one statement that ask the same
  question share one runtime: same model configuration, same prompt up to variable names (inputs
  are compared by position and properties, so `{{n.code}}` and `{{t.code}}` match), same output
  and input types. In a path query whose intermediate and end nodes carry the same question, each
  airport is then asked once instead of twice. The shared runtime also shares `llm_max_calls`
  and the `PROFILE` counters.
* A failed write to a connection the server closed (SIGPIPE on macOS) is an ordinary network error
  that is retried, not a signal that ends the process.
* Distinct inputs are packed `llm_batch_size` rows per request, each row tagged with an id. At
  most `llm_threads` requests to one endpoint (`base_url`) are in flight, counted over all `llm`
  expressions, statements and worker threads of the process; a request starts as soon as another
  one returns, so one slow request does not hold up the others. (Before G2 the limit was per
  `llm` expression, so a filter evaluating two predicates at once had twice the requests in
  flight: faster than a plan that evaluates them one after the other with the same calls, which
  the cost model, counting inputs, cannot see; and more requests than the setting says to a
  provider that limits them.) Structured output (`response_format: json_schema`) is requested and dropped
  automatically if the model rejects it.
* Rows missing from a batched answer are retried together, with up to three answered rows of the
  batch so that the model still sees other rows (an input can need them, e.g. a bare airport code),
  and only then one at a time (M5 phase 1); if the model still gives no usable
  answer the result is NULL and `failed_rows` is incremented.
* HTTP 429/5xx and network errors are retried with exponential backoff (3 retries); other HTTP
  errors (bad key, unknown model) fail the query with the API's message. A question the planner
  asks the model itself (a plan-time rewrite, a selectivity estimate) has its own, shorter timeout
  (`llm_plan_timeout_ms`, 20 seconds) and one retry; if it is not answered the plan is made
  without it. (With the timeout and retries of ordinary requests, one request the provider never
  answered held planning up for four minutes.)
* The conditions of a recursive pattern on consecutive relationships (`previous(r)`), the state of
  a pattern and `semantic_traverse` evaluate `llm()` for all pairs or steps of a search level.
  They work on up to 8 vectors (2,048 rows each) at a time, so that the requests of one vector do
  not wait for the slowest request of the vector before.

## PROFILE

`PROFILE <query>` shows, in the box of every FILTER and PROJECTION that evaluates `llm()` or
`llm_agg`, one `LlmUsage` line for that operator: `calls` (model requests, including retries),
`input_rows` (rows that reached the function), `rows_sent` (distinct inputs sent to the model after
deduplication and caching), `failed_rows`, `prompt_tokens`, `completion_tokens`, `request_images`
(images sent, see Image inputs) and `wait_ms` (time
the worker threads spent waiting for answers, summed over threads). `CALL llm_usage()` still reports
the totals of all queries since its previous call.

## Known limitations

* The selectivity of a semantic predicate is estimated from a sample only when it reads a single
  node (see Selectivity estimates); a predicate on several variables, a path or a subgraph keeps
  the fixed 0.1. A sample of 32 nodes cannot tell a pass rate of 1% from 10%, so close estimates
  can be decided by small differences in input length.
* `llm()` deduplicates and batches the rows of one vector (up to 2,048) at a time; rows of
  different vectors meet only in the cache. `llm_batch_order` orders rows within a vector.
* LIMIT stops `llm()` predicates early only when nothing that can drop rows (ORDER BY, joins,
  aggregation, DISTINCT) separates them, and only for a LIMIT the optimizer reaches from the top of
  the plan through projections (not `WITH ... LIMIT` followed by another MATCH or an aggregation).
  With a rare predicate the pass rate of the first slices is a noisy estimate, so more rows than
  needed can reach the model (up to about twice as many). Which rows a LIMIT without ORDER BY
  returns is arbitrary: the predicate judges a shuffled sample of each vector, not its first
  rows.
* `llm_generate` calls the model when the query runs, not at bind time.
* Image inputs are sent as they are stored: Ladybug does not resize or re-encode them, so an image
  over a provider's limit (e.g. 5 MB per image for Claude) or in a format the provider does not
  take (BMP and TIFF for most) fails the request. Images are read and downloaded one at a time by
  the thread evaluating the expression, before its rows are batched. Within a statement a path is
  known by the hash of its first read: a file that changes during the statement is sent with its
  new bytes under the old key. The answer store keys an image by its bytes only, so two encodings
  of one picture are two inputs.
* A relationship's `from` and `to` carry the endpoint's label and primary key; when an endpoint can
  be in several node tables, only its own table's key is written (M5 phase 1). They are left out
  (and `{{r, INC}}` is a binder error) when a primary key is named `label` or keys of the same name
  have different types.
  Placeholders take one property level in a property list (`{{n {.a}}}`, not
  `{{n {.a.b}}}`).
* An end-node predicate is judged lazily only when the plan extends the path towards that node.
  The planner compares the two directions of up to three variable-length or shortest paths by
  their join and model costs (M5 phase 2, extended to shortest paths in phase 3). Predicates on the
  start node are still evaluated on all candidate start nodes.
* In a recursive pattern, `{{r, INC}}` needs every relationship table of the pattern to have the
  properties the relationship struct sends (all properties of all its tables); with relationship
  tables of different properties use `{{r, EXC}}` or a property list.
* `start_node(r)` and `end_node(r)` mean different things for an undirected pattern: for the
  relationship of an ordinary pattern `(a)-[r]-(b)` they are the pattern's left and right nodes (as
  in Ladybug before G3), for the relationship of a recursive pattern's predicate the stored source
  and destination of the scanned edge (G3). For a directed pattern both are the stored source and
  destination.
* Of the predicates in a recursive pattern, the planner's costs and path-count estimates use only
  the node predicate's selectivity. Relationship predicates (with or without endpoints),
  conditions on consecutive relationships (`previous(r)`) and the state of a pattern with its
  conditions are not counted, so they do not affect the search direction or the placement of
  other semantic predicates.
* A pattern with a state is always searched from its left node; a query that can only be planned
  from the other end (e.g. a correlated subquery whose only bound node is the right one) is a
  binder error. A state condition can read only the state, and a pattern has one state.
* `ACYCLIC` means that the intermediate nodes of a path are pairwise distinct (Ladybug's
  definition, not GQL's): the source and the destination are not checked, so `a -> b -> a -> b`
  is returned. Until 2026-11-10 the check was off by one node (it compared the source and left
  out the last intermediate node), which changed the result of patterns with 4 or more
  relationships (`docs/incidents/2026-11-10-acyclic-check-off-by-one-node.md`). A state in the
  pattern follows the same rule.
* The answer store keys answers by the model name; replies carry no model version, so a model
  changed behind a name is only noticed through `llm_answer_max_age` or by clearing its answers.
  Compaction keeps answers to inputs that changed (they may change back).
* Plan-time rewrites trust the model's answer to the planner question; a wrong "can be split"
  changes the result (`EXPLAIN` shows the rewrite). Join decomposition handles only two nodes in
  different patterns or in one pattern without a relationship between them, not nodes joined by a
  relationship, and only equality and difference; path decomposition only a path made of one
  variable-length relationship and its two end nodes.
* Ladybug issues found in G1 (not specific to the LLM functions, not fixed yet): a list built from
  node variables of different tables (`[r, m]`, `rs + [m]`, `list_concat`) takes the first
  element's node type and maps the other nodes' properties by position, without an error; and
  `struct_pack(a := collect(r))` fails at plan time. (A third, a "nested aggregation" error for
  `WITH count(x) AS c WITH c + 1 AS n RETURN sum(n)`, which blocked `llm_agg` over subgraphs, is
  fixed: `docs/incidents/2026-10-29-nested-aggregation-through-with-alias.md`.)

## Scripts

A hands-on guide in Chinese (building, starting the shell, then one chapter per test dataset with
its loading steps and test queries, measured results, and an index by feature) is
`docs/llm_quickstart.md`.

* `scripts/llm/load_semantic_movies.py` converts the iPDB SemanticMovies CSVs into a graph
  (Movie, Person, Review; WORKED_ON, REVIEWS) and loads it with the shell.
* `scripts/llm/eval_semantic_movies.py` classifies review sentiment with `llm()` and reports
  accuracy/F1 against `Review.sentiment_gt` plus `llm_usage()` numbers.
* `scripts/llm/eval_m2f.py` runs the M2f evaluation: queries on SemanticMovies and on the LDBC SNB
  SF0.1 graph (`dataset/ldbc-sf01`) under different settings and binaries, with model usage, timing,
  plan placement and accuracy against the ground truth (`docs/llm_m2f_evaluation.md`).
* `scripts/llm/load_openflights.py` turns the OpenFlights airports and routes (ODbL) into a flight
  graph with airport codes only; `scripts/llm/eval_vangogh.py` runs the Van Gogh route scenario on
  it, once with `llm()` inside the path query and once materializing city and Van Gogh labels
  first.
* `scripts/llm/eval_m3.py` runs the M3 evaluation: six queries with every M3 optimization off
  (M2), on (defaults), and with one optimization off at a time (`docs/llm_m3_evaluation.md`).
* `scripts/llm/eval_m3_answer_store.py` measures the answer store: a query run several times
  against materializing first, queries that share questions, and a query after some inputs
  changed.
* `scripts/llm/eval_m3_selectivity.py` measures the selectivity estimates (two predicates on the
  same reviews, and the Van Gogh route query) with sampling on and off.
* `scripts/llm/eval_m5_cost.py` measures the M5 phase 2 cost model against the binary before it;
  `scripts/llm/eval_m5_paths.py` measures M5 phase 3 (shortest path queries with pruning on and off,
  and `{{e, INC}}` in a recursive pattern against the ground truth).
* `scripts/llm/eval_m5.py` runs the M5 evaluation: the program before M5 phases 2 and 3 and the
  current one, alternating, on the six queries of the M3 evaluation and the queries added by the
  three M5 phases (`docs/llm_m5_evaluation.md`).
* `scripts/llm/eval_m3_rewrites.py` measures the plan-time rewrites (airports × countries, and
  paths from JFK whose stops after the start are in Europe) with each rewrite on and off;
  `scripts/llm/planner_log_proxy.py` forwards requests to OpenRouter and logs the planner's
  questions and answers.
* `scripts/llm/eval_g3.py` measures G3: endpoint properties (`step1`), `previous(r)` (`step2`),
  and the stateful search as `semantic_traverse` and as a state in the pattern (`step3`), each
  against a ground truth. `scripts/llm/eval_g4.py` runs the G4 ablation (batch order, shared
  context, token budget) on reviews with plots, reply edges and subgraphs of friends.
* `scripts/llm/eval_g1.py` runs the G1 evaluation: topology questions about the friends of LDBC
  persons, answered from a subgraph, from separate node and edge lists, and from the nodes only,
  against answers computed from the graph (`docs/llm_g1_changes.md`).

Tests (mock model only; no network or key needed): `test/test_files/function/llm.test`,
`test/test_files/optimizer/semantic_placement.test`, `test/test_files/optimizer/semantic_limit.test`
and `test/planner/semantic_placement_test.cpp` (plan shapes under `semantic_placement` and
`semantic_limit`).
