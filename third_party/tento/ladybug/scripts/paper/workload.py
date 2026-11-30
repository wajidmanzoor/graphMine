"""The workload of the paper's experiments on Tentō (docs/llm_paper_workload.md, section 4).

Every query is written with the model as {M}; the runner replaces it with the name of a model
macro (see MODELS). A query is a list of statements: the statements in `setup` run before the
measurement, the statements in `query` are measured together (model usage and time), and the rows
of every statement in `query` are kept. `ablations` are the settings of our own comparison runs
(section 3 of the workload document), each a list of CALL statements run before `setup`.
"""

REALLMS_URL = "https://reallms.rescloud.iu.edu/direct/v1"

# REALLMS allows at most 4 requests in flight per API key ("max_parallel_requests", seen in its
# HTTP 429 replies on 2026-11-12). With 4 requests in flight some were still refused, probably
# because the service frees a slot a little after the reply, so its models send at most 3 at a
# time, and no two processes should use the key at once.
# OpenRouter refused requests for Gemini 3.8 Flash with HTTP 429 ("model_limit_rpm", high
# demand) when several systems sent 64 requests at a time, so every system sends at most 16
# requests at a time to OpenRouter, and two systems do not use the same model at the same time.
# Model macros. platform: which API key the process must have (the engine reads one key per
# process, OPENROUTER_API_KEY first, then LLM_API_KEY), so OpenRouter and REALLMS models run in
# separate processes.
MODELS = {
    "g38": {"platform": "openrouter", "model": "google/gemini-3.8-flash", "threads": 16},
    "h55": {"platform": "openrouter", "model": "anthropic/claude-haiku-5.5", "threads": 16},
    "r_gemma": {"platform": "reallms", "model": "gemma-4-31B-it", "base_url": REALLMS_URL,
                "threads": 3},
    "r_gptoss": {"platform": "reallms", "model": "gpt-oss-120b", "base_url": REALLMS_URL,
                 "threads": 3},
    "r_qwen": {"platform": "reallms", "model": "qwen3.8-27b", "base_url": REALLMS_URL,
               "threads": 3},
    # Gemini 3.8 Flash with OpenRouter's reasoning effort "low", for the comparison with BigQuery,
    # whose AI functions barely think (Google's bill, 2026-11-13). The engine has no option for
    # the effort, so the requests go through a usage proxy started with --reasoning low.
    "g38low": {"platform": "openrouter", "model": "google/gemini-3.8-flash",
               "base_url": "http://127.0.0.1:18124/v1", "threads": 16},
    # The offline model of the regression tests, to check the workload without network.
    "mock": {"platform": "mock", "model": "mock"},
    # The reference model, for approximate ground truth (one row per request, no optimization).
    "o55": {"platform": "openrouter", "model": "anthropic/claude-opus-5.5", "threads": 16},
}


def macro_statement(name):
    m = MODELS[name]
    fields = [f"model: '{m['model']}'", "temperature: 0"]
    if "base_url" in m:
        fields.append(f"base_url: '{m['base_url']}'")
    if "threads" in m:
        fields.append(f"threads: {m['threads']}")
    return f"CREATE MACRO {name}() AS {{{', '.join(fields)}}};"


# Rows per request (user, 2026-11-14): first a check on W2 and W5 (does Tentō's batching, 16 rows
# a request by default, lower its quality on open answers?), then an ablation study on Haiku only:
# 1, 4, 16 (default) and 64 rows a request on W1 and W11 (yes or no) and W2 and W5 (open answers),
# with W18 as the counterexample (its no_batching is 1 row). Not in Tables 3 and 4.
BATCH_CHECK = {"batch1": ["CALL llm_batch_size=1;"], "batch4": ["CALL llm_batch_size=4;"],
               "batch64": ["CALL llm_batch_size=64;"]}


SHYAMALAN = "p.name = 'Shyamalan, M. Night' AND w.role = 'director'"
NEGATIVE = "Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}"
VANGOGH = ("Is the city served by the airport with IATA code {{%s.code}} in Europe, and does a "
           "museum or gallery in that city exhibit works by Vincent van Gogh? {yes BOOLEAN}")
THREAD_PROMPT = ("We follow a forum thread from a post down through its replies and count how "
                 "many times the subject changes. Changes so far: {{state}}. Message: "
                 "{{end_node(rel).content}} Reply to it: {{start_node(rel).content}} If the reply "
                 "and the message discuss no subject in common, the subject changes once more. "
                 "Give the new count as {state STRING} (just the number).")

# The 100 start posts of W15, as in the G3 evaluation (scripts/llm/eval_g3.py, step3).
W15_POSTS = ("MATCH (p:Post)<-[:replyOf_Post]-(c:Comment)<-[:replyOf_Comment*2..2]-(d:Comment) "
             "WHERE p.content STARTS WITH 'About ' AND c.content STARTS WITH 'About ' AND "
             "d.content STARTS WITH 'About ' WITH DISTINCT p ORDER BY p.id LIMIT 100 RETURN p.id;")

WORKLOAD = {
    # 1 Semantic projection
    "W1": {"feature": 1, "db": "semantic_movies.lbdb", "ablations": BATCH_CHECK, "query": [
        f"MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE {SHYAMALAN} "
        f"RETURN r.id, llm('{{M}}', '{NEGATIVE}') AS negative;"]},
    "W2": {"feature": 1, "db": "semantic_movies.lbdb", "ablations": BATCH_CHECK, "query": [
        "MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500 "
        "RETURN m.id, llm('{M}', 'What is the main {genre STRING} (one word) of the movie with "
        "the plot {{m.plot}}?') AS genre;"]},
    # 2 Semantic selection
    "W3": {"feature": 2, "db": "semantic_movies.lbdb", "query": [
        f"MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE {SHYAMALAN} "
        f"AND llm('{{M}}', '{NEGATIVE}') RETURN m.title, count(*) AS negative_reviews "
        "ORDER BY m.title;"]},
    # pushdown (2026-11-23, ablation table): the placement of the first version, where the
    # semantic predicate goes to the scan of the posts, below the joins, and cannot stop early.
    "W4": {"feature": 2, "db": "ldbc.lbdb", "ablations": {"no_limit_stop": [
        "CALL semantic_limit=false;"], "pushdown": ["CALL semantic_placement='PUSHDOWN';"]},
        "query": [
        "MATCH (p:Person)-[:knows]-(:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post) "
        "WHERE p.id = 35184372089981 AND f.id <> 35184372089981 AND post.content <> '' AND "
        "llm('{M}', 'Does the post {{post.content}} mention an athlete (a sports player)? "
        "{yes BOOLEAN}') RETURN post.id, f.firstName + ' ' + f.lastName AS author LIMIT 5;"]},
    # 3 Several outputs
    "W5": {"feature": 3, "db": "semantic_movies.lbdb", "ablations": BATCH_CHECK, "query": [
        "MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500 "
        "WITH m, llm('{M}', 'Give the main {genre STRING} (one word) and the release "
        "{year INT64} of the movie {{m.title}} with the plot {{m.plot}}') AS info "
        "RETURN m.id, info.genre AS genre, info.year AS year;"]},
    # 4 Semantic aggregation
    "W6": {"feature": 4, "db": "semantic_movies.lbdb", "query": [
        f"MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE {SHYAMALAN} "
        "RETURN m.title, count(r.text) AS reviews, llm_agg(r.text, '{M}', 'These are reviews of "
        "one film. Summarize in one {sentence STRING} what the critics think of it.') AS summary;"]},
    # 5 Semantic score
    "W7": {"feature": 5, "db": "semantic_movies.lbdb", "ablations": {"no_limit_stop": [
        "CALL semantic_limit=false;"]}, "query": [
        "MATCH (r:Review) WHERE r.text IS NOT NULL RETURN r.id, llm_score('{M}', 'How negative "
        "is this movie review? {{r.text}}') AS s ORDER BY s DESC LIMIT 5;"]},
    "W8": {"feature": 5, "db": "semantic_movies.lbdb", "query": [
        f"MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE {SHYAMALAN} "
        "AND r.text IS NOT NULL RETURN m.title, avg(llm_score('{M}', 'How much did the reviewer "
        "like the movie? {{r.text}}', 1, 5)) AS score ORDER BY score DESC;"]},
    # 6 Table generation
    "W9": {"feature": 6, "db": "semantic_movies.lbdb", "query": [
        "CALL llm_generate('{M}', 'List the US film maturity ratings (MPAA) as {label STRING} "
        "with a short {description STRING}') RETURN *;"]},
    # 7 Semantic join
    "W10": {"feature": 7, "db": "flights_country.lbdb", "ablations": {"no_join_rewrite": [
        "CALL semantic_join_decomposition=false;"]}, "query": [
        "MATCH (a:Airport), (c:Country) WHERE a.code IN ['JFK', 'LHR', 'CDG', 'NRT', 'SYD', "
        "'GRU', 'YYZ', 'FRA', 'MAD', 'DEL', 'JNB', 'MEX'] AND llm('{M}', 'Is the airport with "
        "IATA code {{a.code}} located in the country {{c.name}}? {yes BOOLEAN}') "
        "RETURN a.code, c.name ORDER BY a.code;"]},
    # no_vector_batching (2026-11-23, ablation table): no ACCUMULATE below the semantic
    # predicate, so that its rows arrive one per vector and each becomes a request.
    "W11": {"feature": 7, "db": "semantic_movies.lbdb", "ablations": {
        **BATCH_CHECK, "no_vector_batching": ["CALL semantic_batching=false;"]}, "query": [
        "MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.critic = 'James Berardinelli' AND "
        "llm('{M}', 'Does the movie review {{r.text}} of the movie {{m.title}} express a "
        "negative opinion of it? {yes BOOLEAN}') RETURN r.id;"]},
    # 8 Semantic predicates in recursive patterns
    # no_share_cache (2026-11-23, ablation table): the stops and the end, which ask the same
    # question, each keep their own answers.
    "W12": {"feature": 8, "db": "flights.lbdb", "ablations": {"no_path_pruning": [
        "CALL semantic_path_pruning=false;"], "no_share_cache": ["CALL llm_share_cache=false;"]},
        "query": [
        "MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE llm('{M}', '"
        + VANGOGH % "n" + "'))]->(t:Airport) WHERE llm('{M}', 'Does the airport with IATA code "
        "{{s.code}} serve New York City? {yes BOOLEAN}') AND llm('{M}', '" + VANGOGH % "t" +
        "') RETURN count(*) AS routes, count(DISTINCT t) AS end_airports, "
        "collect(DISTINCT t.code) AS end_codes;"]},
    "W13": {"feature": 8, "db": "flights.lbdb", "ablations": {"no_path_pruning": [
        "CALL semantic_path_pruning=false;"]}, "query": [
        "MATCH (s:Airport)-[r:FLIGHT* 1..2 (e, n | WHERE llm('{M}', 'Is the flight {{e, INC}} a "
        "domestic flight within the United States, i.e. are both of its airports in the United "
        "States? {yes BOOLEAN}'))]->(t:Airport) WHERE s.code = 'HNL' "
        "RETURN DISTINCT t.code;"]},
    # 9 Semantic predicates on whole paths
    "W14": {"feature": 9, "db": "flights_code.lbdb", "ablations": {"no_path_rewrite": [
        "CALL semantic_path_decomposition=false;"]}, "query": [
        "MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..2]->(t:Airport) WHERE s.code = 'JFK' AND "
        "llm('{M}', 'Is {{p}} a trip on which every stop after the start is an airport located "
        "in Europe? {yes BOOLEAN}') RETURN properties(nodes(p), 'code') AS route;"]},
    # 10 Stateful traversal
    "W15": {"feature": 10, "db": "ldbc.lbdb", "posts": W15_POSTS, "query": [
        "MATCH (p:Post)<-[r:replyOf_Post|:replyOf_Comment* 1..4 (rel, node | STATE state = "
        f"llm('{{M}}', '{THREAD_PROMPT}') INITIAL '0' WHERE state <> '2' AND "
        "start_node(rel).content STARTS WITH \"About \" AND end_node(rel).content STARTS WITH "
        "\"About \")]-(c:Comment) WHERE p.id IN {POSTS} RETURN p.id, c.id, state;"]},
    # 11 Subgraphs as model input
    "W16": {"feature": 11, "db": "ldbc.lbdb", "query": [
        "MATCH (p:Person)-[:knows]-(f:Person) WITH p, collect(DISTINCT f) AS fs, "
        "collect(DISTINCT id(f)) AS ids WHERE size(fs) >= 4 AND size(fs) <= 10 "
        "OPTIONAL MATCH (a:Person)-[k:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids "
        "WITH p, fs, collect(k) AS ks WITH p, subgraph(fs, ks) AS g "
        "RETURN p.id, llm('{M}', 'Here are the friends of a person and the friendships among "
        "them: {{g {.firstName}}}. Is there a friend who knows none of the other friends? "
        "{yes BOOLEAN}') AS isolated;"]},
    "W17": {"feature": 11, "db": "ldbc.lbdb", "query": [
        "CALL project_graph('kg', ['Person'], ['knows']);",
        "CALL gpu_louvain('kg') WITH node, louvain_id WITH louvain_id, collect(node) AS ms, "
        "collect(id(node)) AS ids WHERE size(ms) >= 20 AND size(ms) <= 100 "
        "OPTIONAL MATCH (a:Person)-[e:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids "
        "WITH louvain_id, ms, collect(e) AS es WITH louvain_id, size(ms) AS members, "
        "size(es) AS friendships, subgraph(ms, es) AS g RETURN members, friendships, "
        "llm('{M}', 'Here is a community of people in a social network and the friendships "
        "among them: {{g {.firstName, .lastName, .gender, .browserUsed, .language}}}. Give a "
        "{summary STRING} of the community in two sentences, and its three "
        "{central LIST<STRING>} members (full names of those with the most friendships inside "
        "the community).') AS answer;"]},
    # 12 Writing answers back
    "W18": {"feature": 12, "db": "flights_code.lbdb", "ablations": {"no_batching": [
        "CALL llm_batch_size=1;"], "batch4": BATCH_CHECK["batch4"],
        "batch64": BATCH_CHECK["batch64"]}, "setup": [
        "ALTER TABLE Airport ADD country STRING;"], "query": [
        "MATCH (a:Airport) WHERE a.code < 'ATZ' SET a.country = llm('{M}', 'In which "
        "{country STRING} is the airport with IATA code {{a.code}}?');",
        "MATCH (a:Airport) WHERE a.country IS NOT NULL RETURN a.code, a.country;"]},
    # W19 (user, 2026-11-15: keep this form): the model designs the schema of the graph from a
    # description, and the engine creates the tables and fills them (llm_build_graph.cpp). The
    # earlier W19 wrote the schema and the three fill statements by hand (results moved to
    # tento.bak-20261115-w19-v1). The last result is the rows of every table it built.
    "W19": {"feature": 12, "db": "kg.lbdb", "needs": ["LLM_BUILD_GRAPH"], "query": [
        "CALL llm_build_graph('{M}', '3 universities in Indiana, USA that are classified as R1 "
        "(very high research activity), with their city; for each university, 2 well-known "
        "computer science professors currently on its faculty, with the main research area of "
        "each professor');"]},
    # 13 Semantic aggregation over the structure of the graph (docs/llm_graph_agg.md). `needs`:
    # functions the engine must have; run_tento.py skips the query on an engine without them.
    # W20: each of W15's threads (a post and every reply below it) summarized as one structure.
    "W20": {"feature": 13, "db": "ldbc.lbdb", "posts": W15_POSTS, "needs": ["LLM_PATH_AGG"],
            "query": [
        "MATCH p = (post:Post)<-[:replyOf_Post|:replyOf_Comment* 1..8]-(:Comment) "
        "WHERE post.id IN {POSTS} RETURN post.id, count(*) AS replies, llm_path_agg(p, '{M}', "
        "'This is a forum thread: a post and the replies under it. Summarize in one "
        "{sentence STRING} what the thread is about and how people reacted.', ['content']) "
        "AS summary ORDER BY post.id;"]},
    # W21: the employees of each company with 20 to 40 of them (20 groups), as the subgraph of
    # the employees and the friendships among them. The model is not told what the group is.
    # LDBC draws names by country, so the country of the company is a commonality to find; the
    # central members can be checked against the degrees inside the group. (Louvain finds only
    # one community of 20 to 100 people in this graph, the one of W17; interest groups of that
    # size have almost no friendships among their members.)
    "W21": {"feature": 13, "db": "ldbc.lbdb", "needs": ["LLM_SG_AGG"], "query": [
        "MATCH (o:Organisation)<-[:workAt]-(m:Person) WITH o, collect(DISTINCT m) AS ms, "
        "count(DISTINCT m) AS members WHERE members >= 20 AND members <= 40 "
        "UNWIND ms AS m OPTIONAL MATCH (m)-[e:knows]->(:Person) "
        "RETURN o.name AS company, members, llm_sg_agg(m, e, '{M}', 'These people form a group "
        "in a social network; the relationships are their friendships. Say in one sentence what "
        "the members have in {common STRING}, give the {country STRING} that most of them most "
        "likely come from, and name the three {central LIST<STRING>} members (full names of "
        "those with the most friendships inside the group).', ['firstName', 'lastName', "
        "'gender', 'browserUsed']) AS answer ORDER BY company;"]},
    # 14 Images as inputs (2026-11-15, user: tests of the image inputs, not in the paper's
    # tables). `test`: run_tento.py runs the query only when it is named in --queries. The
    # engine must have {{x, IMAGE}} (llm_image.cpp) and, for W24, images := in llm_build_graph.
    # W22 (test): a join of descriptions and images that uses the image vectors as its join
    # index. As SemBench ecomm Q8 on SemBench's own sample of 500 products of the Fashion Product
    # Images dataset (sf500, made by SemBench's download.py; ecomm_sf500.lbdb, products.json in
    # ~/lbug_data/ecomm_sf500, the images in ~/lbug_data/paper_eval/sembench_ecomm; user,
    # 2026-11-18: it replaces fashion500, our own sample of 497 products, which was deleted), with
    # descriptions of 2,000 characters or more (10 products; SemBench's 3,000 leaves one in this
    # sample): which of the 500 product images fit each description. The database holds the image vectors (Image) and the vectors
    # of title and description (ProductText), both google/gemini-embedding-2 (768 dimensions, one
    # space), each with an HNSW index. With semantic_join_knn = k the engine turns the join into a
    # top-k search of the image index from each long description (VECTOR_KNN_JOIN; the filtered
    # side is the source) and asks the model about those candidate pairs only; no_index judges all
    # 5,000 pairs. Ground truth: each description fits its own product's image.
    "W22": {"feature": 14, "db": "ecomm_sf500.lbdb", "test": True,
            "ablations": {"default": ["CALL semantic_join_knn=3;"],
                          "knn1": ["CALL semantic_join_knn=1;"],
                          "no_index": ["CALL semantic_join_knn=0;"]},
            "setup": ["LOAD EXTENSION '{EXT}/vector/build/libvector.lbug_extension';"], "query": [
        "MATCH (d:ProductText), (i:Image) WHERE size(d.description) >= 2000 AND llm('{M}', "
        "'The image {{i.file, IMAGE}} fits the description: {{d.title}} {{d.description}} "
        "{fits BOOLEAN}') RETURN d.id, i.id ORDER BY d.id, i.id;"]},
    # W23 (test): an image join whose predicate is an equality in disguise, as SemBench ecomm Q9 on
    # sf500: the products under 800 in one of six plain colours, every ordered pair of
    # different products judged on its two images (same kind of object, same dominant colour).
    # Join decomposition (on by default) asks the model, at plan time, whether the question splits
    # into one value per image; if so, the pairs are a hash join on the values. Both sides read
    # Product.image, so both use the same extraction instruction and share one runtime: each
    # image is asked once (28 rows). Before this was fixed (2026-11-15, on fashion500, 35 products),
    # the two sides could get
    # differently worded instructions, and one run asked 70 rows with F1 0.56. With the fix,
    # five runs on Haiku asked 35 rows each, with F1 between 0.57 and 0.84: the planner's
    # instruction sets how fine the labels are.
    # no_decomposition judges all 756 pairs. Ground truth: the same article_type and
    # base_colour.
    "W23": {"feature": 14, "db": "ecomm_sf500.lbdb", "test": True,
            "ablations": {"no_decomposition": ["CALL semantic_join_decomposition=false;"]},
            "query": [
        "MATCH (a:Product), (b:Product) WHERE a.id <> b.id AND a.price < 800 AND b.price < 800 "
        "AND a.base_colour IN ['Black', 'Blue', 'Red', 'White', 'Orange', 'Green'] "
        "AND b.base_colour IN ['Black', 'Blue', 'Red', 'White', 'Orange', 'Green'] "
        "AND a.colour1 = '' AND a.colour2 = '' AND b.colour1 = '' AND b.colour2 = '' "
        "AND llm('{M}', 'Determine whether both images display objects of the same category "
        "(e.g., both are shoes, both are bags, etc.) and whether these objects share the same "
        "dominant surface color. Disregard any logos, text, or printed graphics on the objects. "
        "There might be other objects in the images. Only focus on the main object. Base your "
        "comparison solely on object type and overall surface color. {{a.image, IMAGE}} "
        "{{b.image, IMAGE}} {same BOOLEAN}') RETURN a.id, b.id ORDER BY a.id, b.id;"]},
    # W24 (test; W23 until 2026-11-15): a graph built from images (llm_build_graph with images :=) on the first 100
    # images of Visual Genome v1.2 (vg100.lbdb; images and annotations in ~/lbug_data/vg100, the
    # annotations in gt.json, kept out of the database so that no table name collides with the
    # model's design). The description is the one that found the most relationships in the
    # evaluation of 2026-11-15 (docs/llm_semantic_operators.md, Building a graph from images).
    # The answer store is turned back on for this query: its statements (merge the entities,
    # link them to their images, create the relationships) ask the same question about each
    # image and read the kept answer; the copy of the database has no answers, so a run still
    # starts from nothing. The last two statements return what was built, for the evaluation.
    # images16 (2026-11-23, ablation table): up to 16 images in a request, as before
    # llm_batch_images limited a request to four distinct images.
    "W24": {"feature": 14, "db": "vg100.lbdb", "test": True, "needs": ["LLM_BUILD_GRAPH"],
            "ablations": {"images16": ["CALL llm_batch_images=16;"]},
            "setup": ["CALL llm_persistent_cache=true;"], "query": [
        "CALL llm_build_graph('{M}', 'a scene graph of each photo: every visible object "
        "(people, animals, vehicles, buildings, furniture, clothing, body parts and other "
        "things) is a node of one single node table, with its name and its attributes such as "
        "colour, material and state as properties, and every relationship between two objects "
        "is a relationship of one single relationship table whose predicate is a property, such "
        "as on, has, wearing, next to, holding or in front of', images := 'Img.file');",
        "MATCH (n)-[:IN_IMAGE]->(i:Img) RETURN i.id, label(n), n ORDER BY i.id;",
        "MATCH (a)-[r]->(b), (a)-[:IN_IMAGE]->(i:Img) WHERE label(r) <> 'IN_IMAGE' "
        "RETURN i.id, label(r), r, a, b ORDER BY i.id;"]},
}

# SemBench Movie (sembench_movie.py; user, 2026-11-16: the next experiment): SemBench's ten
# queries on its 2,000 reviews (sembench_movie.lbdb: Movie, Review with one node per review row,
# REVIEWS). The prompts are SemBench's (the BigQuery queries), with Tentō's typed output added;
# the ground truth and quality come from sembench_movie.py. Kept out of WORKLOAD, so that the
# default runs, the appendix and Tables 3 and 4 are unchanged; run_tento.py runs them when named.
from sembench_movie import ANT_MAN, OPPOSITE, POSITIVE, REVIEW2, RUBRIC, SAME, TAKEN  # noqa: E402

_POS = POSITIVE + "{{r.reviewText}} {positive BOOLEAN}"
_OF_TAKEN = f"MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.id = '{TAKEN}'"
_OF_ANT_MAN = f"MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.id = '{ANT_MAN}'"
_PAIRS = ("MATCH (r1:Review)-[:REVIEWS]->(m:Movie)<-[:REVIEWS]-(r2:Review) WHERE "
          f"m.id = '{ANT_MAN}' AND r1.reviewId <> r2.reviewId AND llm('{{M}}', '%s{{{{r1.reviewText}}}}"
          f"{REVIEW2}{{{{r2.reviewText}}}} {{%s BOOLEAN}}') RETURN m.id, r1.reviewId, r2.reviewId")
_SCORE = f"llm_score('{{M}}', '{RUBRIC}{{{{r.reviewText}}}}', 1, 5)"
SEMBENCH_MOVIE = {
    "SM1": {"db": "sembench_movie.lbdb", "query": [
        f"MATCH (r:Review) WHERE llm('{{M}}', '{_POS}') RETURN r.reviewId LIMIT 5;"]},
    "SM2": {"db": "sembench_movie.lbdb", "query": [
        f"{_OF_TAKEN} AND llm('{{M}}', '{_POS}') RETURN r.reviewId LIMIT 5;"]},
    "SM3": {"db": "sembench_movie.lbdb", "query": [
        f"{_OF_TAKEN} AND llm('{{M}}', '{_POS}') RETURN count(*) AS positive_review_cnt;"]},
    "SM4": {"db": "sembench_movie.lbdb", "query": [
        f"{_OF_TAKEN} WITH llm('{{M}}', '{_POS}') AS positive RETURN CAST(sum(CASE WHEN "
        "positive THEN 1 ELSE 0 END) AS DOUBLE) / count(*) AS positivity_ratio;"]},
    "SM5": {"db": "sembench_movie.lbdb", "query": [_PAIRS % (SAME, "same") + " LIMIT 10;"]},
    "SM6": {"db": "sembench_movie.lbdb", "query": [_PAIRS % (OPPOSITE, "opposite") + " LIMIT 10;"]},
    "SM7": {"db": "sembench_movie.lbdb", "query": [_PAIRS % (OPPOSITE, "opposite") + ";"]},
    "SM8": {"db": "sembench_movie.lbdb", "query": [
        f"{_OF_TAKEN} WITH CASE WHEN llm('{{M}}', '{_POS}') THEN 'POSITIVE' ELSE 'NEGATIVE' END "
        "AS scoreSentiment RETURN scoreSentiment, count(*) AS count;"]},
    "SM9": {"db": "sembench_movie.lbdb", "query": [
        f"{_OF_ANT_MAN} RETURN r.reviewId, {_SCORE} AS reviewScore;"]},
    "SM10": {"db": "sembench_movie.lbdb", "query": [
        f"MATCH (r:Review)-[:REVIEWS]->(m:Movie) RETURN m.id AS movieId, avg({_SCORE}) AS "
        "movieScore;"]},
}

# SemBench E-Commerce (sembench_ecomm.py; user, 2026-11-18: SemBench's own sample sf_500; SEi is its
# query Qi): the prompts are SemBench's BigQuery queries (files/ecomm/queries/dialects/bigquery),
# with Tentō's typed outputs; their relational pre-filters are kept as traditional predicates.
# The data are ecomm_sf500.lbdb (build_ecomm_lbdb.py), the database of W22 and W23: Product with SemBench's attributes and the
# image file, and, for the joins of descriptions and images (SE8, SE14), ProductText and Image with
# their vectors and HNSW indexes, as in W22. A classification names its categories in the prompt
# and asks for one of them, since BigQuery's AI.CLASSIFY lists them. Kept out of WORKLOAD, as
# SEMBENCH_MOVIE; run_tento.py runs them when named.
_EC = "ecomm_sf500.lbdb"
_IMG_OF = " If there are multiple products in the picture, always refer to the most promiment one."
_CATEGORIES = (
    "Dress: A dress is a one-piece outer garment that is worn on the torso, hangs down over the "
    "legs, and often consist of a bodice attached to a skirt. Bottomwear: Bottomwear refers to "
    "clothing worn on the lower part of the body, such as trousers, jeans, skirts, shorts, and "
    "leggings. Socks: Socks are a type of clothing worn on the feet, typically made of soft fabric, "
    "designed to provide comfort and warmth. Topwear: Topwear refers to clothing worn on the upper "
    "part of the body, such as shirts, blouses, t-shirts, and jackets. Innerwear: Innerwear refers "
    "to clothing worn beneath outer garments, typically close to the skin, such as underwear, "
    "bras, and undershirts. Answer with exactly one of: Dress, Bottomwear, Socks, Topwear, "
    "Innerwear. {category STRING}")
_APPAREL = ("MATCH (p:Product) WHERE p.master_category = 'Apparel' AND NOT p.sub_category IN "
            "['Saree', 'Apparel Set', 'Loungewear and Nightwear'] ")
_SAME_LOOK = ("The images depict products with the same primary base color, e.g., both are black, "
              "both are white, and both products are from the same brand. The description of the "
              "first product is {{%s.title}} {{%s.description}} and the image of the first product "
              "is {{%s.image, IMAGE}} The description of the second product is {{%s.title}} "
              "{{%s.description}} and the image of the second product is {{%s.image, IMAGE}} "
              "{same BOOLEAN}")
_SAME_BRAND = ("You will receive and image and the description of two products. Determine whether "
               "they are from the same brand. The description of the first product is as follows: "
               "{{%s.title}} {{%s.description}} And the image of the first product is "
               "{{%s.image, IMAGE}}The description of the second product is as follows: "
               "{{%s.title}} {{%s.description}} And the image of the second product is "
               "{{%s.image, IMAGE}} {same BOOLEAN}")
_WEAR = ("You will receive an image and a description of a product. Determine whether the "
         "product %s" + _IMG_OF + " The description of the product is as follows: {{%s.title}} "
         "{{%s.description}} {{%s.image, IMAGE}} {yes BOOLEAN}")
_FITS = ("The image {{i.file, IMAGE}} fits the description: {{d.title}} {{d.description}}")


def _llm(prompt):
    return f"llm('{{M}}', '{prompt}')"


SEMBENCH_ECOMM = {
    "SE1": {"db": _EC, "query": [
        "MATCH (p:Product) WHERE " + _llm("The product is a backpack from Reebok: {{p.title}} "
                                          "{{p.description}} {yes BOOLEAN}") + " RETURN p.id;"]},
    "SE2": {"db": _EC, "query": [
        "MATCH (p:Product) WHERE " + _llm(
            "The image shows a (pair of) sports shoe(s) that feature the colors yellow and "
            "silver. {{p.image, IMAGE}} {yes BOOLEAN}") + " RETURN p.id;"]},
    "SE3": {"db": _EC, "query": [
        "MATCH (p:Product) RETURN p.id, " + _llm(
            "Extract the brand name from the following product description. Only return the "
            "brand name, nothing else: {{p.title}} {{p.description}} {category STRING}")
        + " AS category;"]},
    "SE4": {"db": _EC, "query": [
        "MATCH (p:Product) WHERE p.base_colour IN ['Black', 'Blue', 'Red', 'White', 'Orange', "
        "'Green'] RETURN p.id, " + _llm(
            "Extract the primary color of the product in the image. Only return the base color, "
            "nothing else: {{p.image, IMAGE}} {category STRING}") + " AS category;"]},
    "SE5": {"db": _EC, "query": [
        _APPAREL + "RETURN p.id, " + _llm(
            "You are given a description of a product. Your task is to classify the product. "
            "The product description is as follows: {{p.title}} {{p.description}} The categories "
            "are: " + _CATEGORIES) + " AS category;"]},
    "SE6": {"db": _EC, "query": [
        _APPAREL + "RETURN p.id, " + _llm(
            "You are given an image of a product. Your task is to classify the product. "
            "{{p.image, IMAGE}} The categories are: " + _CATEGORIES) + " AS category;"]},
    "SE7": {"db": _EC, "query": [
        "MATCH (a:Product), (b:Product) WHERE a.price <= 500 AND b.price <= 500 AND " + _llm(
            "You will be given two product descriptions. Do both product descriptions describe "
            "products of the same category from the same brand, e.g., both are t-shirts from "
            "Adidas? The first product description is: {{a.title}} - {{a.description}} The "
            "second product description is: {{b.title}} - {{b.description}} {same BOOLEAN}")
        + " RETURN a.id, b.id;"]},
    # SE8 and SE14 join descriptions and images with the image index proposing three candidates
    # per description, as W22 (the setting is off unless a query turns it on).
    "SE8": {"db": _EC, "setup": [
        "LOAD EXTENSION '{EXT}/vector/build/libvector.lbug_extension';",
        "CALL semantic_join_knn=3;"], "query": [
        "MATCH (d:ProductText), (i:Image) WHERE size(d.description) >= 3000 AND "
        + _llm(_FITS + " {fits BOOLEAN}") + " RETURN d.id, i.id;"]},
    "SE9": {"db": _EC, "query": [
        "MATCH (a:Product), (b:Product) WHERE a.id <> b.id AND a.price < 800 AND b.price < 800 "
        "AND a.base_colour IN ['Black', 'Blue', 'Red', 'White', 'Orange', 'Green'] "
        "AND b.base_colour IN ['Black', 'Blue', 'Red', 'White', 'Orange', 'Green'] "
        "AND a.colour1 = '' AND a.colour2 = '' AND b.colour1 = '' AND b.colour2 = '' AND "
        + _llm("Determine whether both images display objects of the same category (e.g., both "
               "are shoes, both are bags, etc.) and whether these objects share the same dominant "
               "surface color. Disregard any logos, text, or printed graphics on the objects. "
               "There might be other objects in the images. Only focus on the main object. Base "
               "your comparison solely on object type and overall surface color. "
               "{{a.image, IMAGE}} {{b.image, IMAGE}} {same BOOLEAN}")
        + " RETURN a.id, b.id;"]},
    "SE10": {"db": _EC, "query": [
        "MATCH (s:Product), (l:Product), (u:Product) WHERE "
        + " AND ".join(f"{x}.base_colour IN ['Black', 'Blue', 'Red', 'White'] AND {x}.price <= 1000"
                       for x in "slu")
        + " AND " + _llm("The image depicts a (pair of) shoe(s), sandal(s), flip-flop(s)."
                         + _IMG_OF + " {{s.image, IMAGE}} {yes BOOLEAN}")
        + " AND " + _llm("The image depicts a piece of apparel that can be worn on the lower part "
                         "of the body, like pants, shorts, skirts, ..." + _IMG_OF
                         + " {{l.image, IMAGE}} {yes BOOLEAN}")
        + " AND " + _llm("The image depicts a piece of apparel that can be worn on the upper part "
                         "of the body, like t-shirts, shirts, pullovers, hoodies, but still require "
                         "some sort of clothing on the lower body, which means, e.g., not a dress."
                         + _IMG_OF + " {{u.image, IMAGE}} {yes BOOLEAN}")
        + " AND " + _llm(_SAME_LOOK % ("s", "s", "s", "l", "l", "l"))
        + " AND " + _llm(_SAME_LOOK % ("l", "l", "l", "u", "u", "u"))
        + " RETURN s.id, l.id, u.id;"]},
    "SE11": {"db": _EC, "query": [
        "MATCH (s:Product), (l:Product), (u:Product), (x:Product) WHERE x.price <= 500 AND "
        + _llm(_WEAR % ("can be worn on the feet, like shoes, sandals, flip-flops, ... The "
                        "predominant color of the depicted product should be black.", "s", "s", "s"))
        + " AND " + _llm(_WEAR % ("can be worn on the lower part of the body, like pants, shorts, "
                                  "skirts, ... The predominant color of the depicted product should "
                                  "be black. Do not consider swimwear.", "l", "l", "l"))
        + " AND " + _llm(_WEAR % ("can be worn on the upper part of the body, like t-shirts, "
                                  "shirts, pullovers, hoodies, but still require some sort of "
                                  "clothing on the lower body, which means, e.g., not a dress. The "
                                  "predominant color of the depicted product should be black. Do "
                                  "not consider swimwear.", "u", "u", "u"))
        + " AND " + _llm(_WEAR % ("a watch or some jewellery or a bag. A bag might be a handbag or "
                                  "a (gym) backpack or some other type of bag.", "x", "x", "x"))
        + " AND " + _llm(_SAME_BRAND % ("s", "s", "s", "l", "l", "l"))
        + " AND " + _llm(_SAME_BRAND % ("l", "l", "l", "u", "u", "u"))
        + " AND " + _llm(_SAME_BRAND % ("u", "u", "u", "x", "x", "x"))
        + " RETURN s.id, l.id, u.id, x.id;"]},
    "SE12": {"db": _EC, "query": [
        "MATCH (p:Product) WHERE p.master_category IN ['Accessories', 'Apparel', 'Footwear'] AND "
        + _llm("Does the following description describe a product from either Adidas or Puma? "
               "{{p.title}} {{p.description}} {yes BOOLEAN}")
        + " WITH p, " + _llm(
            "You are given a product description and an image of the product. The product "
            "contains a fashion item (clothing, shoes, accessories, etc). There might be multiple "
            "fashion items in the image, especially when a model is presenting them. If this is "
            "the case, focus only on the primary fashion item and use the description to "
            "determine which item in the image is of interest. Extract the {brand STRING} name "
            "from the description and/or image, in lower-case letters, and classify the product "
            "into a {category STRING}: accessories, apparel or footwear. The description and the "
            "image are as follows: {{p.title}} {{p.description}} {{p.image, IMAGE}}")
        + " AS info RETURN p.id, info.brand, info.category;"]},
    "SE13": {"db": _EC, "query": [
        "MATCH (p:Product) WHERE " + _llm(
            "You will receive a description of what a customer is looking for together with an "
            "image and a textual description of the product. Determine if they both match. I am "
            "looking for a running shirt for men with a round neck and short sleeves, preferably "
            "in blue or black, but not bright colors like white. Also definitely not green. It "
            "should be suitable for outdoor running in warm weather. If the t-shirt is not green, "
            "it should at least feature a striped design. The product has the following image "
            "{{p.image, IMAGE}} and textual description {{p.title}} {{p.description}} "
            "{match BOOLEAN}") + " RETURN p.id;"]},
    # SE14: per product under 130, the image that fits its description best among those that
    # fit it and show white socks (SemBench: ARRAY_AGG ... ORDER BY AI.SCORE LIMIT 1).
    "SE14": {"db": _EC, "setup": [
        "LOAD EXTENSION '{EXT}/vector/build/libvector.lbug_extension';",
        "CALL semantic_join_knn=3;"], "query": [
        "MATCH (d:ProductText), (i:Image) WHERE d.price < 130 AND "
        + _llm(_FITS + " {fits BOOLEAN}") + " AND "
        + _llm("The image {{i.file, IMAGE}} depicts white socks {yes BOOLEAN}")
        + " WITH d, i, llm_score('{M}', '" + _FITS + "', 1, 10) AS s "
        "WITH d, max(s) AS top, collect({id: i.id, s: s}) AS cands UNWIND cands AS c "
        "WITH d, top, c WHERE c.s = top WITH d, min(c.id) AS image RETURN image;"]},
}
