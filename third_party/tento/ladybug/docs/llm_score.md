# 语义打分 `llm_score` 和 `ORDER BY ... LIMIT` 的提前停止（2026-11-11）

- 基线：提交 `e7dc7b8b05`（G1–G4 整体评估之后）
- 起因：BigQuery 有 `AI.SCORE`，让模型按一个标准给每行打分，再 `ORDER BY ... LIMIT` 取前几名。我们原来只能用 `llm()` 输出一个数再排序，每一行都要问模型，`LIMIT` 帮不上忙。这一期加一个打分函数，并让 `ORDER BY 打分 LIMIT k` 能提前停止。

## 1. 用法

```cypher
llm_score(model, prompt)             -- 1 到 10 分
llm_score(model, prompt, low, high)  -- low 到 high 分，都是整数常量，low < high
```

- prompt 里只写要评什么和 `{{...}}` 输入，不写 `{name TYPE}` 输出；分数就是输出。
- 返回 INT64。输入为 NULL 的行不问模型，分数是 NULL。
- 模型的回答超出刻度时，截到刻度的两端。

```cypher
-- 最负面的 5 条影评
MATCH (r:Review) WHERE r.text IS NOT NULL
RETURN r.id, left(r.text, 60), llm_score('gemini', 'How negative is this movie review? {{r.text}}') AS s
ORDER BY s DESC LIMIT 5;
```

**实现成改写。** `llm_score(model, prompt, low, high)` 在绑定时改写成 `llm()` 的内部调用 `_llm_call`，prompt 后面接一句 `Answer with an integer {score INT64} from <low> to <high>, where <low> is the least and <high> is the most.`。所以攒批、去重、共享答案、保存答案、用量统计都和 `llm()` 一样。刻度记在绑定数据里（`LlmCallBindData::scoreRange`），规划器靠它知道最高分和最低分。

**写在 `WHERE` 里**时它就是一个普通的语义谓词（`WHERE llm_score(...) >= 8 ... LIMIT 3`），原有的 LIMIT 提前停止照常生效。

## 2. 提前停止的规则

排序需要所有的行，所以 `ORDER BY ... LIMIT k` 原本没法提前停。打分函数的刻度是已知的，这就有了一个可以停的条件：

> 已经有 k 行拿到了刻度上排在最前面的分数时，剩下的行不可能排到它们前面，可以不再问模型。

- `ORDER BY s DESC LIMIT k`：有 k 行是最高分（默认 10）就停。
- `ORDER BY s ASC LIMIT k`：有 k 行是最低分（默认 1）就停。
- `SKIP n LIMIT k`：需要 n + k 行。

停下时，已经打过分的行全部交给排序，没打分的行丢掉。结果是这条查询的一个正确答案：返回的 k 行都是并列第一的分数；并列的行里返回哪几行本来就不确定（没有第二个排序键）。**没凑够 k 行最好的分数时，所有行都会打分，结果和不提前停止完全一样。**

**NULL 的处理。** Ladybug 的 `ORDER BY` 把 NULL 当作最大的值：降序时排在最前，升序时排在最后。

- 升序：NULL 分数排在最后，不算在 k 行里，不需要特别处理。
- 降序：NULL 分数排在最高分前面。分数是 NULL 的原因是输入为 NULL，这不用问模型就能知道。所以降序时，输入为 NULL 的行总是直接交给排序，并且算在 k 行里；停止问模型之后，算子还会把剩下的输入读完，把其中输入为 NULL 的行交给排序（不调用模型）。这样无论是否提前停止，结果都符合 `ORDER BY` 的规则。
- 模型对某一行回答失败时分数也是 NULL，这无法预先知道，不在保证之内。
- 实际使用时，降序查询应该加 `WHERE 输入 IS NOT NULL`，否则没有文本的行会排在最前面。这是 `ORDER BY` 原有的规则，和提前停止无关。

**什么时候不提前停。**

- 有第二个排序键（`ORDER BY s DESC, r.id`）：并列最高分的行之间有顺序，需要全部的行。
- 排序键是打分之上的表达式（`ORDER BY s + 1`）。
- 打分和 `LIMIT` 之间有会丢行的算子（`WHERE`、连接、聚合、`DISTINCT`）。打分下面的 `WHERE` 和连接不影响。
- `LIMIT` 不在查询的最外层（和原有的 LIMIT 提前停止相同）。
- `CALL semantic_limit=false;`

`EXPLAIN` 里，计算分数的 `PROJECTION` 会多一行 `stops after 5 rows with score 10`。

## 3. 执行

和 LIMIT 下面的语义谓词一样分片求值（`Filter::selectUntilLimit` 的对应物是 `Projection::evaluateUntilScoreLimit`）：

1. 拿到一个向量（最多 2,048 行）。降序时先找出输入为 NULL 的行（`LlmNullInputProbe`，不问模型）。
2. 其余的行按固定的伪随机顺序排列，一片一片打分。所有线程同一时刻只有一片在求值，一片内部的请求仍然并行。
3. 每片之后数一下有多少行拿到了最好的分数，够了就停。
4. 第一片的大小：假设刻度上每个分数一样常见，取"还缺的行数 × 刻度上分数的个数"（默认刻度下每缺 1 行取 10 行），至少一次请求的行数（16）。之后的片按目前见到的比例估计，最多是上一片的两倍（和谓词的规则相同，`FilterLimitState::beginSlice`）。
5. 其他要投影的表达式只对打过分的行求值。

## 4. 改动

| 位置 | 改动 |
|---|---|
| `function/llm/llm_functions.cpp`、`llm_functions.h` | 新函数 `LLM_SCORE`（两个重载）：`rewriteLlmScore` 改写成 `_llm_call`；`LlmCallBindData::scoreRange`；`execLlmCall` 把回答截到刻度内；`LlmCallFunction::getScoreRange(expr)` 给规划器用 |
| `function/llm/llm_runtime.cpp`、`llm_runtime.h` | `LlmNullInputProbe`：线程上有它时，`llm()` 类调用不问模型，只标出哪些行因为输入为 NULL 而得到 NULL |
| `function/function_collection.cpp` | 注册 `LlmScoreFunction` |
| `planner/operator/logical_projection.h` | `LogicalProjection::ScoreLimit`（打分表达式、行数、最好的分数、方向、刻度大小） |
| `optimizer/limit_push_down_optimizer.cpp` | `ORDER_BY` 分支：唯一的排序键是 `llm_score` 时，向下找到计算它的投影（中间只允许不丢行的算子），记下 `ScoreLimit` |
| `processor/operator/projection.cpp`、`projection.h`、`map/map_projection.cpp` | `ProjectionScoreLimit`；`Projection::evaluateUntilScoreLimit`、`takeNullInputRows`、`countBestScores`；`EXPLAIN` 的输出 |
| `processor/operator/filter.cpp`、`filter.h` | `FilterLimitState` 增加 `initialPassRate`（谓词仍是 0.5，行为不变）；`shuffle` 改成静态成员，供投影共用 |
| `test/test_files/optimizer/semantic_limit.test` | 新用例 `SemanticScoreLimit` |

语法没有变（只是多了一个函数名），所以 Explorer 的解析器不用重新生成；重新编译后 Node.js 模块里就有这个函数。

## 5. 验证

- **mock 回归用例** `SemanticScoreLimit`：分数和刻度；降序、升序、`SKIP`；排序键不在 `RETURN` 里、来自前面的 `WITH`；NULL 输入（降序时两行 NULL 排在最前，`LIMIT 2` 时 0 次调用）；最高分不够 k 行时全部打分；两个排序键、表达式不提前停；`WHERE` 里的打分；`semantic_limit=false`；三种报错。
- **随机对照**（mock，不在回归用例里）：6 组数据（300 到 9,000 行，有无 NULL，不同的分数分布）× 3 种模式（单表、连接、连接加条件）× 升降序 × 4 组 `SKIP`/`LIMIT` × `semantic_batching` 开关，共 288 种情况。每种情况下，提前停止开和关返回的分数序列都与按定义算出的前 k 名一致，返回的每一行的分数也都是它真实的分数。0 处不一致。
- **回归**：`*function~llm*:*semantic*:*shortest_path*:*order_by*:*projection*:*explain*` 65 个用例里 64 个通过，唯一失败的是原来就失败的 `AnonymousParquetDeleteReload`；`planner_tests` 37 个全部通过。完整回归（`ctest -j 10`）里失败的也只有这一个。

## 6. 实测（Gemini 2.5 Flash，SemanticMovies，2026-11-11）

问题都是 `How negative is this movie review? {{r.text}}`，取最负面的 k 条（降序）。答案库关掉（`llm_persistent_cache=false`），每个数字跑一遍。

| 数据 | 刻度 | k | 提前停止 | 调用 | 输入 | 时间 |
|---|---|---|---|---|---|---|
| 全部有文本的影评，83,706 条 | 1–10 | 5 | 关 | 5,243 | 83,706 | 93.4 秒 |
| 同上 | 1–10 | 5 | 开 | 15 | 207 | 3.8 秒 |
| 同上 | 1–10 | 20 | 开 | 88 | 1,400 | 4.3 秒 |
| 同上 | 1–5 | 5 | 开 | 6 | 75 | 2.4 秒 |
| Roger Ebert 的影评，804 条 | 1–10 | 5 | 关 | 72 | 804 | 5.4 秒 |
| 同上 | 1–10 | 5 | 开 | 48 | 535 | 33.9 秒 |
| 同上 | 1–5 | 5 | 关 | 72 | 804 | 5.5 秒 |
| 同上 | 1–5 | 5 | 开 | 7 | 83 | 5.1 秒 |
| 同上，最不负面的 5 条（升序） | 1–10 | 5 | 开 | 3 | 46 | 3.1 秒 |

Roger Ebert 的 804 条影评上的分数分布：

| 刻度 | 分布（分数：条数） | 最高分占比 |
|---|---|---|
| 1–10 | 1：152，2：189，3：82，4：43，5：41，6：65，7：84，8：76，9：64，10：8 | 1% |
| 1–5 | 1：370，2：101，3：131，4：137，5：65 | 8% |

**怎么读这些数字。**

- **要打分的行数大约是 k ÷ 最高分的占比，和表的大小无关。** 全表 83,706 行、取 5 行，只打了 207 行的分：调用从 5,243 次降到 15 次，prompt token 从 3,902,518 降到 9,873，时间从 93.4 秒降到 3.8 秒。表越大，省得越多。
- **表小、最高分又少见时，提前停止不划算。** Ebert 的 804 条影评里只有 8 条是 10 分，要凑够 5 条得打完三分之二的行（535 行），只省了三分之一的调用。而片是一片一片顺序发出的，时间从 5.4 秒变成了 33.9 秒；不提前停止时 72 个请求一起发出，反而快。
- **刻度越粗，最高分越常见，越早停。** 同样的 804 条影评，用 1–5 的刻度时 5 分占 8%，只需要 83 行、7 次调用，时间和不提前停止相当。代价是分数的区分度变低。
- **升序同理**：这批影评里 1 分占 19%，所以"最不负面的 5 条"只要 46 行。

## 7. 局限

- **只在凑够 k 行最好的分数时才停。** 想要"分数最高的 k 行"而最高分又少见时，仍然要给大部分的行打分。可以考虑的扩展是允许近似（例如到 9 分就算数），但那样结果就不再是精确的前 k 名，这一期没有做。
- **片是顺序发出的。** 提前停止用调用次数换时间：需要的片多时，总时间会比一次全部发出更长（第 6 节 Ebert 的例子）。原有的 LIMIT 提前停止也是这样。
- **分数来自模型。** 同一批里的其他行会影响一行的分数（批内上下文的影响，见 [llm_batch_context_experiment.md](llm_batch_context_experiment.md)），提前停止与否打分的批次不同，所以同一行在两次运行里的分数可能不同。这里保证的是：返回的行在这一次运行里确实拿到了最好的分数。
- **模型回答失败得到的 NULL** 在降序时排在最前，无法预先知道（第 2 节）。
- **只支持整数刻度。** `AI.SCORE` 返回浮点数、没有固定范围；我们需要已知的上下界才能提前停止。

## 8. 复现

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="*semantic_limit*"
```

Gemini 的查询见上手指南 7.21 节。
