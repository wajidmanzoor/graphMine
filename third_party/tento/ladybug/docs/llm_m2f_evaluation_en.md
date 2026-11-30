# LadybugDB Semantic Operators M2f: Evaluation Report

- Date: 2026-10-03
- Model: `google/gemini-2.5-flash` (via OpenRouter), temperature 0
- Programs under test:
  - **M1**: built from commit `ab7b266367`; only M1's function layer, so llm predicates are always attached to the scan;
  - **M2d**: commit `827e89c544` (M2a–M2d);
  - **M2f**: M2d plus the improvements made during the evaluation (Sections 7 and 13), not yet committed. The program for each stage was copied and kept separately; the differences are listed in Section 15.
- Script: `scripts/llm/eval_m2f.py` (`run` runs the experiments, `report` produces the tables). The raw output and the results of each group are in `~/lbug_data/m2f/results/` (outside the repository; they can be deleted and regenerated at any time).
- Scope:
  - **Part 1** (Sections 1–9): a step-by-step comparison on SemanticMovies, and sweeps of batch size and concurrency;
  - **Part 2** (Sections 11–14): the LDBC SNB social network (multi-hop, many-to-many, variable-length paths), the Van Gogh routes on OpenFlights, and placement with several llm conditions.

## 1. Experimental setup

### 1.1 Data and ground truth
SemanticMovies has 4,999 movies, 91,258 reviews (83,706 with text), and 178K people. REVIEWS is MANY_ONE (a review belongs to one movie), and WORKED_ON is many-to-many.

- **Review-level question**: "is this review negative". The ground truth is `sentiment_gt`; 39% of the reviews with text are negative. Note that it is the critic's rating of the whole movie (Rotten Tomatoes' fresh / rotten), while the data contains only a one-sentence excerpt. The model judges excerpts that recommend the movie but criticize it as negative; this is noise in the ground truth itself.
- **Movie-level question**: "based on its plot, is this a horror film". The ground truth is whether `genre_gt` includes Horror (426 movies, 8.5%). The 87 movies without a genre label are excluded.

### 1.2 Queries
| ID | Case | Query (abbreviated) | Size | Metric |
|---|---|---|---|---|
| S1 | Foreign-key side, the join removes almost all rows | Negative reviews of *The Big Sleep* | 6 reviews | F1 |
| S2 | Foreign-key side, three-hop pattern | Negative reviews of the movies directed by Shyamalan (Person–WORKED_ON–Movie–REVIEWS–Review) | 605 reviews | F1 |
| S3 | Primary-key side | Horror films among the movies reviewed by Roger Ebert | 808 movies | F1 |
| S4 | Primary-key side, semi-mask in the opposite direction | Horror films among the movies with a review mentioning "masterpiece" | 205 movies | F1 |
| S5 | The join removes no reviews | Horror films among all reviewed movies | 3,038 movies (of 4,999) | F1 |
| S6 | Predicate reads two variables | Which of James Berardinelli's reviews are negative about the movie they review (reads the review and the title) | 446 reviews | F1 |
| S7 | Projection after a join | Whether each review of the movies directed by Tim Burton is negative | 663 reviews | Accuracy |
| S8 | Predicate after an aggregation | Horror films among the movies with ≥ 50 reviews (`WITH m, count(*) AS n WHERE n >= 50 AND llm(...)`) | 551 movies | F1 |
| S9 | Single table + LIMIT | Any 10 negative reviews | — | Precision |
| S9L | Same, LIMIT 100 | Any 100 negative reviews | — | Precision |
| S10 | Join + LIMIT | Any 10 negative reviews and their movie titles | — | Precision |
| S11 | Projection after a sort | Whether the first 20 movies by title are horror films | 20 / 4,912 movies | Accuracy |
| S12 | `llm_agg` after a sort | Summarize the reviews of the first 3 movies by title | 3 / 2,977 groups | No ground truth |
| S13 | Rare predicate + LIMIT | Any 10 horror films (about 8.5% of movies are) | — | Precision |
| B1 | Batch size sweep | Whether each of the first 480 reviews by id is negative | 480 reviews | Accuracy |
| B2 | Concurrency sweep | 2,048 reviews, exactly one vector, handed to the runtime at once (128 requests) | 2,048 reviews | Accuracy |

S9L and S13 were added during the experiments (Section 7.2).

### 1.3 Configurations
| Configuration | Program and settings | Meaning |
|---|---|---|
| **M1** | M1 program, default settings | Always attached to the scan, no batching, no early stopping under LIMIT |
| **R0** | M2d program, `semantic_placement='pushdown'`, `semantic_batching=false`, `semantic_limit=false` | M1 + the three rules from M2c that have no switch and are always on (cheap predicates first, ANDs split, no push-down below aggregations) |
| **PD** | M2d program, `semantic_placement='pushdown'` | Batching and LIMIT handling on, always attached to the scan |
| **PU** | M2d program, `semantic_placement='pullup'` | Batching and LIMIT handling on, always placed after the join |
| **CO** | M2d program, default settings | cost + batching + LIMIT handling, i.e. M2d's default behavior |

Queries with no placement choice (S9, S11, S12) are not run under PD and PU, since their plans are the same as under CO. Without the LIMIT handling, S12 takes several minutes per run, so among those configurations only M1 was run.

### 1.4 Methodology
- Each group runs read-only in a fresh shell process: first `CALL llm_usage()` to reset the counters, then the query, then `llm_usage()` is read. The number of calls, rows reaching the model, distinct inputs sent to the model, and tokens all come from it.
- Execution time is the "executing" time reported by the shell, excluding compilation.
- Where the llm filter is placed: `EXPLAIN LOGICAL` is run once under the same configuration to check whether there is a join below the llm filter. This is recorded as scan / join / agg (after an aggregation); `+stop` means the filter stops early under a LIMIT.
- Quality: selection queries are scored by F1 (comparing the returned ids with the ground truth), LIMIT queries by precision only, and projection queries by accuracy.

## 2. Main results: M1 → M2d
All numbers are from the first run with the semi-mask on (the default).

### 2.1 Calls (prompt + completion tokens in parentheses)
| | M1 | R0 | PD | PU | CO |
|---|---|---|---|---|---|
| S1 | 1 (0.4k) | 1 (0.4k) | 1 (0.4k) | 1 (0.4k) | 1 (0.4k) |
| S2 | 43 (37k) | 43 (37k) | 43 (37k) | 38 (36k) | 43 (37k) |
| S3 | 51 (122k) | 51 (127k) | 51 (127k) | 51 (125k) | 51 (130k) |
| S4 | 313 (747k) | 313 (767k) | 329 (797k) | 13 (33k) | 13 (33k) |
| S5 | 313 (785k) | 313 (782k) | 313 (793k) | 211 (449k) | 313 (780k) |
| S6 | 446 (88k) | 446 (88k) | 28 (30k) | 28 (30k) | 28 (30k) |
| S7 | 663 (115k) | 663 (115k) | 42 (37k) | 42 (37k) | 42 (37k) |
| S8 | 313 (749k) | 38 (88k) | 35 (88k) | 35 (87k) | 35 (87k) |
| S9 | 1,305 (1,174k) | 1,304 (1,174k) | | | 23 (15k) |
| S10 | 1,186 (1,064k) | 1,185 (1,064k) | 1,185 (1,064k) | 24 (15k) | 23 (15k) |
| S11 | 313 (748k) | 313 (792k) | | | 2 (2.9k) |
| S12 | 262 (2,542k) | | | | 1 (0.5k) |
| **Total** | **5,209 calls (8.17M)** | | | | **575 calls (1.17M)** |

Across the 12 queries, M2d's default configuration makes 9.1× fewer calls than M1 and uses 7.0× fewer tokens, and execution time drops from 464 s to 65 s.

### 2.2 Where each step saves
- **M2c's fixed rules only (R0 vs M1)**: only S8 changed, from 313 calls to 38. M1 pushed the llm predicate, which reads only the group key, below the aggregation and asked about each movie as it was scanned; now the predicate stays above the aggregation, and `n >= 50` removes groups first.
- **Batching (PD vs R0)**: S6 drops from 446 calls to 28, S7 from 663 to 42, and execution time from about 160 s to 3–6 s. One request per row after the join becomes one request per batch. Tokens only drop about 3×, because per-row prompts are short to begin with; the savings are mainly in the number of requests and the waiting time.
- **cost placement (CO vs PD)**: S4 drops from 313 calls to 13. Here the semi-mask goes the other way, so pushdown has to judge all 4,999 movies; on the other queries, cost chooses the same as pushdown.
- **LIMIT (CO vs R0)**: S9 and S10 drop from about 1,300 calls to 23, S11 from 313 to 2, and S12's tokens from 2.54M to 483.

### 2.3 Execution time (seconds), with the position of the llm filter in parentheses
| | M1 | R0 | PD | PU | CO |
|---|---|---|---|---|---|
| S1 | 1.1 (scan) | 1.1 (scan) | 0.9 (scan) | 1.0 (join) | 0.9 (scan) |
| S2 | 3.1 (scan) | 20.9 (scan) | 18.8 (scan) | 10.1 (join) | 3.3 (scan) |
| S3 | 3.8 (scan) | 15.8 (scan) | 4.3 (scan) | 6.8 (join) | 19.2 (scan) |
| S4 | 15.2 (scan) | 31.1 (scan) | 27.0 (scan) | 1.7 (join) | 2.9 (join) |
| S5 | 18.6 (scan) | 97.2 (scan) | 17.3 (scan) | 9.0 (join) | 15.4 (scan) |
| S6 | 161.8 (join) | 160.8 (join) | 3.2 (join) | 4.8 (join) | 3.1 (join) |
| S7 | 143.2 | 147.7 | 6.1 | 5.5 | 6.1 |
| S8 | 25.0 (scan) | 2.2 (agg) | 6.3 (agg) | 5.0 (agg) | 5.1 (agg) |
| S9 | 28.9 (scan) | 28.7 (scan) | | | 2.7 (scan+stop) |
| S10 | 17.6 (scan) | 17.8 (scan) | 19.3 (scan) | 3.6 (join+stop) | 4.1 (join+stop) |
| S11 | 17.9 | 15.5 | | | 1.3 |
| S12 | 27.7 | | | | 1.3 |

Runs with the same plan and the same number of calls can differ in time by several times. For example, M1 and R0 both make 313 calls for S5, yet one takes 18.6 s and the other 97.2 s. This is not a difference between plans but the API occasionally serving slow requests: M2d sends requests in waves, and each wave waits for its slowest request to return (Sections 5 and 7.3). So time comparisons need multiple runs; call counts and tokens are the stable metrics.

### 2.4 Answer quality (F1 / accuracy / precision)
| | M1 | R0 | PD | PU | CO |
|---|---|---|---|---|---|
| S1 | 0.86 | 0.86 | 0.86 | 0.86 | 0.86 |
| S2 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 |
| S3 | 0.79 | 0.80 | 0.80 | 0.75 | 0.80 |
| S4 | 0.85 | 0.80 | 0.84 | 0.83 | 0.90 |
| S5 | 0.76 | 0.76 | 0.76 | 0.75 | 0.76 |
| S6 | 0.95 | 0.95 | 0.96 | 0.96 | 0.95 |
| S7 | 0.91 | 0.90 | 0.91 | 0.92 | 0.92 |
| S8 | 0.82 | 0.80 | 0.81 | 0.81 | 0.80 |
| S9 | 0.70 | 0.90 | | | 0.70 |
| S10 | 0.90 | 0.90 | 0.20 | 1.00 | 0.90 |
| S11 | 0.95 | 1.00 | | | 0.95 |

- The selection and projection queries (S1–S8) differ by no more than 0.05 across configurations, the same order of magnitude as the variation between repeated runs of one configuration (Section 5). The optimizations do not hurt answer quality.
- LIMIT queries look at only 10 rows, and which 10 rows they get is largely random. S10 scored 0.20 under PD: those 10 happened to all be reviews of *The Ides of March*, most of which recommend the movie overall but criticize it in the excerpt. The model reasonably judged them negative, while the ground truth says positive.
- F1 for horror films is between 0.75 and 0.90, lower than for sentiment. Judging genre from a plot is inherently harder than judging sentiment, and `genre_gt` is multi-label ("Mystery & thriller, Horror" and the like), so the model's boundaries don't fully match the labels'.

## 3. Did cost choose correctly?
S1–S5 and S10 have a real placement choice (the predicates in S6–S8 can only go after the join or the aggregation). Comparing cost's choice with whichever of pushdown and pullup made fewer calls:

| | pushdown | pullup | cost's choice | |
|---|---|---|---|---|
| S1 | 1 | 1 | scan, 1 | Optimal |
| S2 | 43 | 38 | scan, 43 | 13% more (see below) |
| S3 | 51 | 51 | scan, 51 | Optimal |
| S4 | 329 | 13 | join, 13 | Optimal |
| S5 | 313 | 211 | scan, 313 | 48% more; fixed in Section 7.1 |
| S10 | 1,185 | 24 | join, 23 | Optimal |

- **S2**: both placements ask about the same number of distinct reviews (605), so in terms of distinct inputs cost sees a tie and picks pushdown, which has the lower join cost. The 5-call difference comes from how batches are formed: under pushdown, the 605 rows are spread across several scan vectors, and the last batch of each vector is not filled to 16 rows; under pullup, the 605 rows are in one vector and need only 38 batches in total.
- **S5**: cost assumes that the reviews after the join fall uniformly on all 4,999 movies, so it thinks pullup would also have to ask about roughly 4,999 movies; in fact, only 3,038 movies have reviews.

## 4. With the semi-mask off
| | M1 | PD | PU | CO |
|---|---|---|---|---|
| S1 | 5,247 calls (4.7M tokens), 71.9 s | 5,244 calls, 72.8 s | 1 call, 0.9 s | join, 1 call, 0.9 s |
| S2 | 5,248 calls (4.7M), 75.2 s | 5,260 calls, 70.8 s | 38 calls, 5.0 s | join, 38 calls, 5.9 s |
| S3 | 313 calls, 17.0 s | 313 calls, 17.1 s | 51 calls, 7.4 s | join, 51 calls, 7.2 s |
| S4 | 313 calls, 16.4 s | 313 calls, 17.3 s | 13 calls, 8.8 s | join, 13 calls, 1.5 s |

- Without the semi-mask, pushdown has to judge the whole table: S1 and S2 each take 5,200+ calls and 4.7M tokens.
- cost automatically switched to pullup on all four queries, with the same number of calls as pullup. Together with Section 3, this shows that its predictions of whether the semi-mask takes effect are right under both settings.
- Answers: S1 has an F1 of 0.67 under PD, and 0.86 everywhere else. This time the 6 Big Sleep reviews were asked about in batches along with 80,000+ other reviews, sharing batches with them, and the answers changed. This is another example of batch composition affecting answers.

## 5. Variation across repeated runs (CO, 3 runs)
| | Calls | Execution time (s) | Quality | Jaccard of answers vs run 1 |
|---|---|---|---|---|
| S1 | 1 | 0.9–1.5 | 0.86 | 1.00, 1.00 |
| S2 | 43 | 2.9–3.3 | 0.94 | 0.98, 0.99 |
| S3 | 51 | 3.1–19.2 | 0.77–0.80 | 0.96, 0.93 |
| S4 | 13 | 1.8–2.9 | 0.83–0.90 | 0.84, 0.82 |
| S5 | 313 | 15.4–20.5 | 0.75–0.76 | 0.93, 0.95 |
| S6 | 28 | 3.1–3.2 | 0.95–0.96 | 0.97, 0.95 |
| S7 | 42 | 4.9–6.1 | 0.91–0.92 | 1.00, 1.00 |
| S8 | 35 | 4.7–5.1 | 0.78–0.81 | 0.81, 0.86 |
| S9 | 20–23 | 2.6–2.7 | 0.70–0.80 | 0.00, 0.00 |
| S10 | 20–25 | 2.6–4.1 | 0.80–1.00 | 0.00, 0.00 |
| S11 | 2 | 1.3–1.5 | 0.95–1.00 | 1.00, 1.00 |
| S12 | 1 | 1.3–1.5 | — | 1.00, 1.00 |

- Call counts are stable. LIMIT queries vary between 20 and 25 calls, depending on thread timing.
- Time varies a lot: S3 made 51 calls all three times, but took 3.1–19.2 s.
- Answers: for selection queries, the Jaccard between two runs is 0.81–1.00, so even at temperature 0 the model's answers are not fully deterministic. LIMIT queries have a Jaccard of 0: a LIMIT without ORDER BY returns any 10 rows each time, which the semantics allow, so different results across runs are expected.

## 6. Batch size and concurrency (compared with iPDB Figures 5 and 6)
### 6.1 Batch size (B1: 480 reviews, M2f program, `llm_threads=16`)
| `llm_batch_size` | Calls | Prompt / completion tokens | Execution time | Accuracy |
|---|---|---|---|---|
| 1 | 480 | 76,327 / 6,600 | 24.3 s | 0.92 |
| 4 | 120 | 32,067 / 5,328 | 7.7 s | 0.92 |
| 16 (default) | 30 | 21,183 / 5,406 | 3.1 s | 0.93 |
| 64 | 8 | 18,697 / 4,936 | 3.4 s | 0.92 |
| 256 | 2 | 18,300 / 6,026 | 12.7 s | 0.94 |

- The larger the batch, the fewer prompt tokens: every request repeats the system prompt and the output-format instructions, so batches of 16 use 72% fewer prompt tokens than one row per request. Beyond 16, the savings are small.
- Time first falls, then rises: with 256 rows per batch, only 2 requests are left, so there is no concurrency, and each reply is very long.
- On this task, accuracy does not depend on batch size (0.92–0.94).

### 6.2 Concurrency (B2: 2,048 reviews, 128 requests, handed to the runtime at once)
| `llm_threads` | M2d (sends in waves) | M2f (request pool) |
|---|---|---|
| 16 | 19.4 s | 12.4 s |
| 32 | 9.7 s | 7.1 s |
| 64 | 4.5 s | 3.8 s |
| 128 | 13.8 s (plus 16 single-row retries) | 3.4 s |

- Up to a concurrency of 64, time drops almost in proportion; OpenRouter did not rate-limit.
- M2d has to wait for the slowest request in each wave: at a concurrency of 128, all 128 requests go out at once, and a single slow request slows down the whole batch. The request pool (Section 7.3) sends a new request each time one finishes, and is faster and more stable at every concurrency level.
- Accuracy is 0.93 under every setting.

## 7. Problems found during the evaluation, and their fixes (the M2f changes)
Details of the code changes are in Section 7 of [llm_m2_changes_en.md](llm_m2_changes_en.md).

### 7.1 cost counts only nodes that have edges (S5)
**Problem**: when cost estimates how many distinct nodes pullup has to ask about, it assumes that the rows after the join fall uniformly on all scanned nodes. In S5, 91,258 reviews fall on 4,999 movies, so this assumption concludes that almost every movie will appear; pullup and pushdown tie, and pushdown is chosen. In fact, only 3,038 movies have reviews; the other 39% of the movies never appear in the join result.

**Fix**: Ladybug's relationship statistics already include the number of nodes with at least one edge of a given kind (`numActiveBoundNodes`, from the CSR degrees). cost now first uses it to narrow the range down to the nodes that can appear in the pattern's results, and only then applies the uniform assumption. S5 switches to pullup: 313 calls → about 211, and tokens 770K → 450K.

### 7.2 LIMIT: one slice at a time, sized by the pass rate (S9, S9L, S10, S13)
**Problem**: in M2d, every thread cut its own first slice of "rows still needed × 2". With 10 threads starting at once, even LIMIT 10 judged 200+ rows, and LIMIT 100 judged 2,000+ rows, about 10× what was needed.

**Fix** (two versions):
1. **First version**: all threads take turns, so only one slice is judged at a time (the requests within a slice are still concurrent). The first slice is "rows still needed × 2"; after that, the pass rate of the rows judged so far is used to estimate how many more rows are needed, plus a 50% margin. S9L dropped from about 2,200 rows to about 200. But S10 once went up to 251 rows: rows after the join are grouped by movie, the first 20-row slice happened to be reviews of a single movie with only 1 passing, and that pass rate projected 270 rows. The rare-predicate query S13 behaved the same way, going from 180 rows to 290.
2. **Second version (final)**: each slice is at most 2× the total number of rows judged so far, and while no rows have passed it also doubles this way. S10 is stable at 60 rows, and S13 drops to 120–150 rows.

This trades a little latency for fewer tokens: judging slice by slice may take one or two more round trips than M2d. Measured times are basically unchanged, with S13 slightly slower (3.4 → 5.0 s). A side benefit is that results are easier to reproduce: judging always starts from the same scan position, so the Jaccard of S9L's answers between two runs rose from 0–0.23 to 0.75–0.90.

### 7.3 Request pool: `llm_threads` becomes a cap shared per llm expression, default 64
**Problem**: M2d's runtime sent requests in waves of at most `llm_threads`, and waited for the whole wave to return before sending the next one, so one slow request held up the whole wave (the timing variation in Sections 2.3 and 5). In addition, `llm_threads` was counted per call: under pushdown, each scan thread could have up to 16, so 10 threads meant 160 in-flight requests; under pullup, all rows are in a single vector with only one thread calling, so there were only 16. So for the same number of calls, pullup was slower (the problem recorded in M2c).

**Fix**: the runtime maintains a request pool. Each time a request finishes, another one is sent, without waiting for the whole wave. In-flight requests are counted per llm expression, with the cap shared by all threads, and the default changes from 16 to 64 (based on Section 6.2: up to 64, time drops almost in proportion). Effects:
- the single-vector workload in Section 6.2 is faster at every concurrency level;
- non-LIMIT queries take roughly half the time (S3 4.6 → 2.7 s, S6 3.8 → 1.8 s, S7 5.0 → 2.1 s, S8 5.2 → 1.8 s);
- pullup is no longer penalized by low concurrency.

For local models or rate-limited services, lower it with `CALL llm_threads=<n>`.

### 7.4 PROFILE shows each operator's LLM usage
`PROFILE <query>` now shows an extra line in every FILTER and PROJECTION box that calls llm:

```
LlmUsage: calls=1, input_rows=9, rows_sent=1, failed_rows=0, prompt_tokens=..., completion_tokens=..., wait_ms=...
```

`rows_sent` is the number of distinct inputs actually sent to the model after deduplication and cache lookups. In the example above, the 9 Titanic reviews all read the same movie title, so only 1 input was sent. When a query has several llm expressions, you can see directly how much each operator spent, instead of having to infer it from the totals in `llm_usage()`.

### 7.5 Before and after the fixes (M2d vs M2f, default settings, 3 alternating runs each)
The two versions were run alternately, query by query, so that both encountered the same API latency conditions. Call counts and input counts are given as ranges; tokens and times are medians. The LIMIT queries use the final version from 7.2.

| | M2d: calls / inputs sent to the model / tokens / s | M2f: calls / inputs sent to the model / tokens / s |
|---|---|---|
| S1 | 1 / 6 / 0.4k / 1.0 | 1 / 6 / 0.4k / 0.9 |
| S2 | 43 / 605 / 37k / 3.0 | 43 / 605 / 37k / 3.0 |
| S3 | 51 / 808 / 126k / 4.6 | 51 / 808 / 125k / 2.7 |
| S4 | 13 / 205 / 33k / 1.7 | 13 / 205 / 33k / 1.7 |
| S5 | 313 / 4,998 / 775k / 17.8 | 210–213 / 3,038 / 448k / 8.5 |
| S6 | 28 / 446 / 30k / 3.8 | 28 / 446 / 30k / 1.8 |
| S7 | 42 / 663 / 38k / 5.0 | 42 / 663 / 37k / 2.1 |
| S8 | 35 / 551 / 88k / 5.2 | 35 / 551 / 87k / 1.8 |
| S9 | 20–23 / 212–248 / 15k / 2.7 | 4–5 / 42–57 / 3.4k / 3.1 |
| S9L | 143–145 / 2,223–2,246 / 127k / 5.0 | 13–15 / 198–222 / 12k / 4.7 |
| S10 | 22–28 / 217–312 / 14k / 3.0 | 5 / 59–60 / 3.6k / 3.0 |
| S11 | 2 / 20 / 3.0k / 1.4 | 2 / 20 / 2.9k / 1.4 |
| S12 | 1 / 3 / 0.5k / 1.5 | 1 / 3 / 0.5k / 1.5 |
| S13 | 15 / 180 / 29k / 3.4 | 9–11 / 120–150 / 20k / 5.0 |

Across the 14 queries (sum of medians): calls 732 → 460 (37% fewer), tokens 1.31M → 840K (36% fewer), execution time 59 → 41 s (30% less). Answer quality did not drop: for the selection and projection queries (S1–S8, S11), median F1 / accuracy is within 0.03 of M2d; for the LIMIT queries, median precision is no lower than M2d's (S9 0.70 → 0.80, S9L 0.89 → 0.95, S10 0.70 → 0.90, S13 0.56 → 0.67), but with only 10 or 100 rows this doesn't show that M2f judges more accurately.

**Placement also affects reproducibility**: after S5 switched to pullup, the Jaccard of answers across three runs dropped from 0.96 to 0.79. pushdown forms batches in scan order, so the batch composition is the same every time; pullup's input comes from the join, so the row order differs each time, the same movie may be batched with different movies, and the model's answers change with it.

## 8. Conclusions
1. **M2's optimizations cut LLM calls on SemanticMovies by about an order of magnitude**. Across 12 queries, calls drop 9.1×, tokens 7.0×, and execution time 7.1× (M1 vs M2d), with no loss in answer quality. M2f's fixes cut calls by another 37%.
2. **Each optimization handles one class of queries**; none of them solves everything on its own:
   - batching handles predicates and projections after joins (S6, S7);
   - cost handles the cases where the semi-mask can't be used (S4, S5, and when the semi-mask is off);
   - the fixed rules handle aggregations (S8);
   - LIMIT handling covers S9–S13.
3. **cost chose correctly on 4 of the 6 queries with a placement choice**. Of the other two, S5 has been fixed, and S2's 13% gap comes from how batches are formed, not from placement. With the semi-mask off, it was correct on all 4 queries.
4. **Time variation comes mainly from the API**: with the same number of calls, slow runs can take several times longer. Compare approaches by calls and tokens, and take the median of several runs for time. The request pool clearly reduces this variation.
5. **Batch sizes between 16 and 64 work best**: smaller batches make tokens and requests explode, and larger ones leave too little concurrency; accuracy is unchanged from 1 to 256.
6. **Model answers are inherently nondeterministic**. At temperature 0, the Jaccard of answers between two runs of the same plan is only 0.8–1.0, and batch composition (which depends on placement and row order) also changes answers. Evaluation results should be compared against this baseline variation.
7. **M2e is not needed**: of the two problems it was meant to solve, cross-batch deduplication has been solved by M2c's `inFlight` table, and the lack of concurrency by the request pool. The LDBC and Van Gogh routes experiments in Part 2 didn't show the bottlenecks it targets either.

## 9. Limitations
- **Part 1 uses only one dataset and one model**. SemanticMovies has a simple graph structure (mostly one-hop MANY_ONE), which is why Part 2 was added.
- **Noise in the ground truth**: `sentiment_gt` is the rating of the whole review, and `genre_gt` is multi-label, so part of the disagreement between the model and the labels comes from the labels themselves. For LIMIT queries that look at only 10 rows, precision is only indicative.
- **Time depends heavily on API conditions**: the conclusions are based mainly on calls and tokens; time is only indicative.
- **Selectivity is still a constant** (0.1): it affects cost's estimate of the join cost after a predicate, but it did not cause a wrong choice on these queries.

## 10. Overview of Part 2
The data in Part 1 is structurally too simple. Part 2 uses two datasets that are more graph-like:
- **LDBC SNB social network**: many-to-many relationships (knows, likes), two-hop and variable-length paths;
- **OpenFlights route graph**: the Van Gogh routes scenario suggested by the user, with semantic conditions on every hop of the path.

In addition, the Van Gogh routes query has two llm conditions, which led to finding and fixing two problems in cost with several llm conditions (Section 13); the effect was measured with a new query, S14, on SemanticMovies. All experiments use the default values of `semantic_placement` and the other settings, and the program is M2f after the fixes in Section 7 (the fixes in Section 13 only affect queries with several llm conditions).

## 11. LDBC SNB
The data is LDBC SNB SF0.1 (`dataset/ldbc-sf01`). Under the LDBC data license, the results here are not official LDBC benchmark results; they only use its dataset.

### 11.1 Data and reference answers
1,528 people, 135,701 posts, 151,043 comments, and 14,073 `knows` pairs (each pair stored once). A few characteristics affect the experiment design:
- **Only 15,445 posts have text**; the rest are images. Each text is a concatenation of several Wikipedia snippets of the form "About <someone>, ...", each corresponding to one of the post's tags.
- **The comments include 100,000 short comments** ("cool", "no way!" and the like), with only 16 distinct texts among them; the other 50,000 are long snippets like the posts.
- **Topic question**: "does this post mention an athlete (a sports player)". Reference answer: the post has a tag whose class is Athlete (tennis, baseball, football, etc.), and its text really contains "About <that name>,". There are 2,871 such posts, 18.6% of the posts with text. For questions about the tags themselves ("is this tag the name of an athlete"), the reference answer is the tag's class.

(Along the way we found a Ladybug problem unrelated to LLMs: when a `list_filter` lambda references an outer column or node property and the input contains NULL lists, the result is wrong and differs from run to run. For example, the same statistic came out as 0, 95, and 320 with a lambda, and 1,806 without one. All the reference-answer queries were rewritten without lambdas. The problem has been fixed in this fork, and after the fix the lambda query above also gives 1,806. For the cause, the fix, and a second problem with empty lists in the same function, see [incidents/2026-10-03-list-filter-null-and-empty-lists.md](incidents/2026-10-03-list-filter-null-and-empty-lists.md).)

### 11.2 Queries
| ID | Case | Query | Size |
|---|---|---|---|
| L1 | Foreign-key side (MANY_ONE) | A person's own posts that mention an athlete | 40 posts |
| L2 | Many-to-many + one hop | Posts by a person's friends | 11 friends, 400 posts |
| L3 | Two-hop `knows` | Posts by friends of friends | 85 people, 2,795 rows / 2,315 posts |
| L4 | Variable-length `knows*1..2` | Posts by people within two hops | 2,840 rows / 2,360 posts |
| L5 | Many-to-many likes, many duplicates | Posts liked by the friends of one person (294 friends) | 6,506 rows / 870 posts |
| L6 | Primary-key side (tags shared by many posts) | Which tags of friends' posts are athletes | 1,503 rows / 905 tags (of 16,080) |
| L7 | Projection after a join, heavily duplicated text | Whether each reply under friends' posts expresses agreement | 1,961 replies / 660 distinct texts |
| L8 | After an aggregation | Which tags used by at least 20 posts are athletes | 605 tags |
| L9 | Two hops + LIMIT 10 | Any 10 posts by friends of friends that mention an athlete | — |
| L10 | `llm_agg` + ORDER BY + LIMIT 3 | The main topics of the posts of the first 3 people | 3 / 1,185 people |

### 11.3 Results (calls / tokens / execution time / F1 or precision / position of the llm filter)
| | M1 | R0 | PD | PU | CO |
|---|---|---|---|---|---|
| L1 | 997 / 911k / 17.8 s / 1.00 / scan | | 997 / 912k / 21.4 s / 1.00 / scan | 3 / 2.4k / 1.7 s / 1.00 / join | 3 / 2.4k / 1.6 s / 1.00 / join |
| L2 | 997 / 913k / 16.7 s / 0.95 / scan | | 997 / 913k / 21.7 s / 0.95 / scan | 25 / 23k / 1.5 s / 0.95 / join | 25 / 24k / 1.9 s / 0.95 / join |
| L3 | 997 / 915k / 16.7 s / 0.96 / scan | | 997 / 918k / 21.8 s / 0.96 / scan | 146 / 136k / 4.2 s / 0.97 / join | 146 / 136k / 4.0 s / 0.93 / join |
| L4 | 997 / 916k / 15.2 s / 0.96 / scan | | 997 / 917k / 21.4 s / 0.96 / scan | 149 / 139k / 4.2 s / 0.94 / join | 149 / 139k / 3.9 s / 0.92 / join |
| L5 | 997 / 915k / 16.5 s / 0.94 / scan | | 998 / 916k / 128.4 s / 0.94 / scan | 57 / 52k / 2.1 s / 0.95 / join | 56 / 51k / 2.1 s / 0.95 / join |
| L6 | 61 / 31k / 2.4 s / 0.94 / scan | | 61 / 31k / 1.8 s / 0.95 / scan | 57 / 31k / 1.6 s / 0.93 / join | 57 / 31k / 1.9 s / 0.94 / join |
| L7 | 670 / 114k / 60.1 s | 660 / 113k / 58.1 s | | | 42 / 35k / 2.0 s |
| L8 | 1,005 / 568k / 43.2 s / 0.96 / scan | 43 / 21k / 1.6 s / 0.92 / agg | | | 38 / 20k / 1.6 s / 0.93 / agg |
| L9 | 203 / 185k / 6.5 s / 1.00 / scan | | 203 / 188k / 7.2 s / 1.00 / scan | 5 / 3.7k / 2.5 s / 1.00 / join+stop | 10 / 7.7k / 3.9 s / 0.78 / join+stop |
| L10 | 98 / 623k / 243.8 s | 90 / 550k / 21.6 s | | | 1 / 2.3k / 1.0 s |

**Total** (10 queries): M1 makes 7,022 calls with 6.09M tokens in 439 s; M2f's default configuration makes 527 calls with 450K tokens in 24 s. Calls and tokens both drop about 13×, and execution time 18×. The gap is larger than on SemanticMovies (9×).

Other observations:
- **cost's choices**: on the 7 queries with a placement choice (L1–L6, L9), cost always chose the placement with the fewest calls (for L6 it was 57 vs 61, essentially a tie).
- **With the semi-mask off** (L6): pushdown has to judge all 16,080 tags, taking 1,005 calls; cost automatically switches to pullup, taking 57.
- **Deduplication**: L5 has 6,506 rows but sent only 870 distinct inputs; L7 has 1,961 rows but sent only 660.
- **Answer quality**: F1 for mentioning an athlete is between 0.92 and 1.00, since deciding which category a person's name belongs to is easy for the model; there is no systematic difference between configurations. The Jaccard of answers across three repeated runs is 0.86–1.00.

### 11.4 Why M1 always judges the whole table here
In L1–L5, M1 and pushdown judged all 15,445 posts with text, even though L1 needs only 40. The reason is the direction of the join:
- The planner considers filters free, so the post scan with the llm filter is estimated at only 1,357 rows, which looks small, and it is chosen as the **build side** of the hash join;
- The semi-mask can only pass from the build side to the probe side, so the llm filter has to run over all posts first, and its result is then used to narrow the other side.

SemanticMovies' S1 is the opposite (the scan with llm is on the probe side), so the semi-mask takes effect there. In other words, whether M1's "always attach to the scan" is cheap depends on which side of the join the planner happens to put the scan on. M2c's semi-mask prediction recognizes this situation, and cost chose pullup on all of these queries.

## 12. Van Gogh routes (OpenFlights)

### 12.1 Data and scenario
- **Data**: OpenFlights airports and routes (`data/airports.dat`, `data/routes.dat`, ODbL license, data from around 2014). Converted to a graph with `scripts/llm/load_openflights.py`: 6,072 airports with an IATA code (nodes), and 37,041 direct routes (directed edges, keeping only one per pair of airports).
- **Codes only**: the graph contains only airport codes. OpenFlights' own name, city, and country are stored in the `gt_name`, `gt_city`, and `gt_country` columns as reference answers, and the queries do not read these columns.
- **Scenario**: starting from New York, find routes of one to three flights on which the city of every airport after the start is in Europe and has a museum exhibiting works by Van Gogh. From New York's three airports, 215 airports are reachable in one hop and 1,835 in two.
- **Script**: `scripts/llm/eval_vangogh.py`, which copies a clean database before every run.

Two forms (the full queries are in Section 3.7 of the roadmap):
- **Direct form**: a single path query with llm conditions on the start, on the intermediate nodes of the path, and on the end, all reading only the airport code;
- **Materialized form**:
  1. llm maps each airport to a city, country, and continent, which are stored with SET;
  2. each European city is asked once whether it exhibits works by Van Gogh, also asking for the museum names, which are stored too;
  3. an ordinary path query runs on the stored properties.

### 12.2 Measurements
| Form | Configuration | Calls | Inputs sent to the model | Tokens | Execution time | Routes found |
|---|---|---|---|---|---|---|
| Direct | M1 | 1,140 | 18,216 | 590K | 43.6 s | 93,399 |
| Direct | pushdown | 1,156 | 18,216 | 600K | 35.8 s | 81,965 |
| Direct | pullup | — | — | — | Out of memory, failed | — |
| Direct | cost (3 runs) | 1,140–1,156 | 18,216 | 600K | 27.6–35.3 s | 88,311–99,253 |
| Materialized | (3 runs) | 430–431 | about 6,860 | 330K | 26.5–32.4 s | 6,851–10,072 |

Usage of each step of the materialized form (range over 3 runs):

| Step | Calls | Inputs sent to the model | Execution time |
|---|---|---|---|
| 1. Airport → city, country, continent | 380 | 6,072 | 19.8–26.1 s |
| 2. European city → Van Gogh | 50–51 | 787–792 cities (about 1,005 European airports) | 6.2–7.8 s |
| 3. Path query | 0 | 0 | 0.02–0.03 s |

- **pullup failed**: with the start condition pulled up as well, paths have to be enumerated from all 6,072 airports, and memory runs out. cost correctly avoided this, keeping all three conditions on the scans.
- **Direct form**: each of the three llm expressions asks about all 6,072 airports, 18,216 inputs in total. The condition on the intermediate nodes is a node condition in the path pattern, which Ladybug evaluates over the whole node table first to build a semi-mask before it starts the traversal.
- **Materialized form**: about 1/3 of the direct form's calls. After materialization, changing the start or the number of hops no longer requires asking the model.
- **Airports the traversal actually uses**: according to the materialized labels, only 769–799 airports are reachable from New York through Van Gogh cities, i.e. 13%. If node conditions judged only the airports the traversal reaches (M3's plan), the direct form's 18,216 inputs could drop to about 2,400 (about 800 for each of the 3 expressions), and even fewer with a shared cache.

### 12.3 Accuracy of airport → city
Compared with the countries in OpenFlights itself (counting aliases such as Myanmar / Burma as matches):

| Airports | Share with the correct country |
|---|---|
| All 6,072 | 63% |
| Major airports with 20+ routes (725) | 91% |
| 1–19 routes (2,532) | 70% |
| No routes (2,815) | 50% |

Given only the code, the model doesn't recognize obscure IATA codes and guesses (placing US airports in Australia or China, for example). The airports the route queries actually use are mostly major ones, where accuracy is around 90%. Different spellings of country names (e.g. Czechia vs Czech Republic) account for only a small part. City names vary even more (Milan / Milano, Luxembourg City / Luxemburg), so a strict match on city is only 52%; that number mainly reflects spelling differences, not the share of wrong answers.

### 12.4 Why the two forms' answers differ so much
The direct form finds about 90,000 routes, the materialized form only 7,000–10,000, and the Jaccard between them is only 0.05–0.07. The reason is how the question is asked:
- The direct form asks in one go whether the city of this airport is in Europe and whether it exhibits works by Van Gogh, so the model has to judge three things together, and its answers lean lenient. It considers 113 airports to qualify, including obviously doubtful places such as Fuerteventura, Dubrovnik, Malta, and Pisa.
- Step 2 of the materialized form asks per city and also asks for the museum names, so its answers are much more conservative: 51 airports in 27–34 cities, mostly cities with well-known collections such as Amsterdam, Paris, London, Vienna, Munich, Moscow, and Saint Petersburg.

There is no ground truth for where Van Gogh's works are, so neither form can be called definitely right, but spot checks show clearly more false positives in the direct form. Repeated runs of the same form are also unstable: the Jaccard of the route sets across the three cost runs of the direct form is 0.61–0.69 (0.60–0.76 when the M1 and pushdown runs are included), and the three runs of the materialized form found 27, 33, and 34 Van Gogh cities (route-set Jaccard 0.38–0.52). For questions like this that require factual knowledge, the model's own uncertainty is large.

### 12.5 Lessons for M3
1. **Node conditions in paths should judge only the nodes the traversal reaches**: currently the whole table (6,072 airports) has to be judged, while only about 800 are actually needed.
2. **Identical questions should share a cache**: in the direct form, the questions on the intermediate nodes and on the end are exactly the same (only the variable names differ), yet each is asked separately.
3. **The selectivity of semantic predicates needs to be estimated**: cost estimates "is this a New York airport" at the default 10% (607 airports), while in fact there are only 3. With this estimate, it can't see the benefit of a mixed plan with the start pushed down and the end pulled up.
4. **Scenarios suited to materialization**: semantic attributes that rarely change, are queried many times, and need manual checking (cities, categories, labels) are better materialized first. Materialization also splits the question into several simpler steps, which makes the answers more reliable.

## 13. Fixes in Part 2: several llm conditions
The Van Gogh routes query has two llm conditions, and analyzing its plan revealed two problems with cost when there are several llm conditions. They were measured with a new query, S14, on SemanticMovies: **"negative reviews whose movie is a horror film"**. The two conditions are on the two sides of the join, and the reference answer requires both labels to hold.

### 13.1 Combined placement
M2c's rule decided for each llm condition individually whether to pull it up, using two extreme plans to make the decision: "everything pushed down" and "everything pulled up". That works with a single condition; with several, the best plan may be a mix. In S14:
- the movie condition sits on the movie scan and selects the horror films, so the join becomes much smaller;
- the review condition goes after the join, so only reviews of horror films need to be judged.

The old rule evaluated the review condition in the "everything pulled up" plan, where the movie condition had been pulled up too, so the review condition looked as if it had to judge every review. It therefore chose the opposite combination: reviews on the scan, judging 80,000+ of them.

**Fix**: with 2–4 llm conditions, every pullup/pushdown combination is planned as a complete plan (at most 16, each taking milliseconds), and the cheapest by "join cost + distinct inputs of all llm conditions × 10,000" is chosen; with more, conditions are flipped one at a time starting from the best starting point.

### 13.2 The planner and the optimizer use the same order
After the previous fix, S14 chose "movie on the scan, review after the join", but in measurements "both after the join" was better: with the movie condition run first, only the 3,038 movies that have reviews need to be judged, instead of all 4,999. The search didn't pick that plan because the planning and optimization phases disagreed about the order of the two llm conditions:
- when estimating "everything pulled up", the planner assumed the review condition runs first, following the order in WHERE, and would judge all 91,258 rows;
- when the optimizer reordered the two filters at the end, it happened to put the movie condition first.

So the search was not estimating the plan that was actually executed. **Fix**: the planner and the optimizer use the same ordering rule (`CardinalityEstimator::orderPredicatesForEvaluation`):
- cheap conditions come first;
- among llm conditions, the one with fewer distinct inputs comes first (estimated from the distinct-value counts of the argument columns: about 4,500 plots versus 80,000+ reviews);
- remaining ties are broken by expression name, so both sides agree.

### 13.3 Measurements (S14, Gemini 2.5 Flash)
| Version / configuration | Plan | Calls | Inputs sent to the model | Tokens | Execution time | F1 |
|---|---|---|---|---|---|---|
| M1 | Both on the scans | 5,561 | 88,587 | 5.44M | 84.0 s | 0.69 |
| pushdown | Both on the scans | 5,557 | 88,550 | 5.46M | 122.8 s | 0.70 |
| pullup | Both after the join | 913 | 14,003 | 1.07M | 18.3 s | 0.68 |
| cost, before the fixes | Review on the scan, movie after the join | 5,394 | 85,858 | 5.04M | 115.5 s | 0.69 |
| cost, after fix 13.1 (3 runs) | Movie on the scan, review after the join | 943–962 | about 15,200 | 1.33M | 21.6–22.4 s | 0.70–0.71 |
| **cost, after fixes 13.1 and 13.2 (3 runs)** | **Both after the join, movie first** | **915–921** | **about 14,000** | **1.07M** | **17.6–21.8 s** | **0.69–0.70** |

The final cost picks the plan that measured best, with 6× fewer calls and 5× fewer tokens than M1. F1 is about the same under every configuration (0.68–0.71); the task requires both labels to hold at once, so it is lower than for single-condition queries. None of the other queries, which have only one llm condition, changed plans (placements were compared with the mock model on all 25 queries).

## 14. Summary (both parts)
1. **M2's optimizations cut LLM calls by an order of magnitude on both datasets**, with no change in answer quality:
   - SemanticMovies: 12 queries, M1 → M2d makes 9× fewer calls; M2f's fixes cut another 37%.
   - LDBC: 10 queries, M1 → M2f makes 13× fewer calls, uses 13.6× fewer tokens, and takes 18× less execution time.
2. **The more complex the graph, the more cost matters**:
   - on LDBC, M1's "always attach to the scan" judged the entire post table in 5 queries, because the scan with llm happened to land on the build side of the join, where the semi-mask couldn't be used;
   - on the Van Gogh routes, blindly pulling up makes path enumeration run out of memory.
   
   cost chose correctly in both cases.
3. **With several llm conditions, the best plan is often a mix**, and the order of the conditions also affects cost. M2f makes cost compare all combinations and makes the planner and optimizer use the same order.
4. **The selectivity of semantic predicates is the biggest remaining unknown**: the constant 0.1 was off by 200× on an extremely rare condition like "is this a New York airport", which kept cost from seeing a better plan.
5. **For semantic attributes in a graph, "materialize first, then query" is often better**: it takes only 1/3 of the direct form's calls, later queries don't call the model at all, and splitting the question into steps makes the answers more conservative and easier to check.
6. **The nondeterminism of model answers needs to be evaluated separately**: repeated runs of the same query give answer Jaccards between 0.4 and 1.0, depending on the type of question. Questions that require factual knowledge (Van Gogh) are the least stable, and category judgments (athletes) the most stable.
7. **The direction for M3 is clearer**: node conditions in paths should judge only the nodes the traversal reaches (about 87% fewer inputs on the Van Gogh routes), identical questions should share a cache across expressions, and the selectivity of semantic predicates should be estimated.

## 15. Reproduction
```bash
cd ~/Desktop/iPDb/ladybug
# 1. The database for the experiments (used read-only)
python3 scripts/llm/load_semantic_movies.py --source ../ipdb/benchmark/semantic_benchmark/data \
    --out ~/lbug_data/m2f/semantic_movies_csv --lbug build/release/tools/shell/lbug \
    --db ~/lbug_data/m2f/semantic_movies.lbdb
# 2. The M1 baseline program: extract ladybug/ from commit ab7b266367 and build it separately
git -C .. archive ab7b266367 ladybug | tar -x -C ~/lbug_data/m2f/m1-src
cmake -S ~/lbug_data/m2f/m1-src/ladybug -B ~/lbug_data/m2f/m1-src/ladybug/build/release \
    -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTS=FALSE
cmake --build ~/lbug_data/m2f/m1-src/ladybug/build/release --target lbug_shell -j 8
# 3. Run the experiments (requires OPENROUTER_API_KEY). Completed groups are skipped, so it can be interrupted and resumed at any time.
python3 scripts/llm/eval_m2f.py run --db ~/lbug_data/m2f/semantic_movies.lbdb \
    --out ~/lbug_data/m2f/results/main --lbug build/release/tools/shell/lbug \
    --lbug-m1 ~/lbug_data/m2f/m1-src/ladybug/build/release/tools/shell/lbug \
    --queries S1,S2,S3 --configs M1,R0,PD,PU,CO [--semi-mask off] [--repeat 3]
python3 scripts/llm/eval_m2f.py report --out ~/lbug_data/m2f/results/main --csv runs.csv

# 4. Part 2: LDBC SNB (L1–L10 read this database)
D=$PWD/dataset/ldbc-sf01
{ cat $D/schema.cypher; sed "s|\"\([A-Za-z_0-9]*\.csv\)\"|\"$D/\1\"|" $D/copy.cypher; } \
    | build/release/tools/shell/lbug ~/lbug_data/m2f/ldbc.lbdb
python3 scripts/llm/eval_m2f.py run --db ~/lbug_data/m2f/ldbc.lbdb --out ~/lbug_data/m2f/results/ldbc \
    --lbug build/release/tools/shell/lbug --queries L1,L2,L3 --configs PD,PU,CO

# 5. Part 2: Van Gogh routes (first download data/airports.dat and data/routes.dat from github.com/jpatokal/openflights)
python3 scripts/llm/load_openflights.py --source ~/lbug_data/m2f/openflights \
    --out ~/lbug_data/m2f/openflights/csv --lbug build/release/tools/shell/lbug \
    --db ~/lbug_data/m2f/flights.lbdb
python3 scripts/llm/eval_vangogh.py run --db ~/lbug_data/m2f/flights.lbdb \
    --out ~/lbug_data/m2f/results/vangogh --lbug build/release/tools/shell/lbug \
    --ways direct:CO,materialize --repeat 3
python3 scripts/llm/eval_vangogh.py report --out ~/lbug_data/m2f/results/vangogh
```
The combinations of experiment scripts used for this report are `run_main.sh`, `run_sweep.sh`, `run_compare.sh`, `run_compare_limit.sh`, `run_ldbc.sh`, `run_vangogh.sh`, and `run_s14.sh` under `~/lbug_data/m2f/`. During the experiments, the programs were copied to `~/lbug_data/m2f/bin/`, so that rebuilding in the middle of an experiment wouldn't change the program under test:

| Program | Contents |
|---|---|
| `lbug-m1` | Commit `ab7b266367` (M1) |
| `lbug-m2d` | Commit `827e89c544` (M2a–M2d) |
| `lbug-m2f-v1` | M2d + the four improvements in Section 7, with the first version of LIMIT slicing |
| `lbug-m2f` | Same, with the final version of LIMIT slicing (used for the Part 1 comparison, LDBC, and the Van Gogh routes) |
| `lbug-m2f2` | `lbug-m2f` + the combined placement from 13.1 |
| `lbug-m2f3` | `lbug-m2f2` + the unified order from 13.2 (the final version) |
