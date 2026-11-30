# LadybugDB 语义算子 M5：改动记录

- 日期：2026-10-08
- 基线：提交 `07e4101ac1`（"m2 all"）加上 M3 的全部改动
- 计划见 [llm_roadmap.md](llm_roadmap.md) 第 4 节；第一期的设计见 [llm_m5_phase1_design.md](llm_m5_phase1_design.md)，第二期的设计见 [llm_m5_phase2_design.md](llm_m5_phase2_design.md)，第三期的设计见 [llm_m5_phase3_design.md](llm_m5_phase3_design.md)
- 第一期已提交（`850e12d4ab`）；第二、三期于 2026-10-28 一起提交
- M5 的整体评估（三期合起来和 M5 之前的程序对比）见 [llm_m5_evaluation.md](llm_m5_evaluation.md)

# 第一期：运行时和小修补

## 1. 概述

M5 补齐 M1–M3 各期留下的缺口。第一期做五项局部的改动，都不改变查询的含义：

1. 批量回复里缺失的行，带着同批已经回答过的几行一起重试，而不是单独重试；
2. `UNWIND` 和 `SET` 里的 `llm()` 先由一个投影批量算出，而不是一行一次调用；
3. 答案缓存记录每个答案的保存时间和所属的问题，可以按问题列出、按问题或模型清空、压缩文件；
4. 答案缓存的最长保存时间（`llm_answer_max_age`），用来应对模型提供方在同一个名字下更新模型；
5. 单独一条边作为输入时，端点可能在多张点表里也能写出标签和主键。

## 2. 改动清单

| 文件 | 改动 |
|---|---|
| `src/function/llm/llm_runtime.cpp`、`src/include/function/llm/llm_runtime.h` | 缺失行带上下文重试；`mock:drop`；运行时把问题编号、问题信息和最长保存时间交给答案缓存 |
| `src/planner/plan/append_accumulate.cpp`、`append_unwind.cpp`、`plan_update.cpp`、`src/include/planner/planner.h` | `appendExpensiveProjectionIfNecessary`：UNWIND 和 SET 之前先投影出昂贵的表达式 |
| `src/function/llm/llm_answer_store.cpp`、`src/include/function/llm/llm_answer_store.h` | 文件格式第 2 版（保存时间、问题行）；读第 1 版；按问题汇总；按问题或模型清空；压缩；最长保存时间 |
| `src/function/llm/llm_table_functions.cpp`、`llm_functions.h`、`function_collection.cpp` | `llm_answers()` 改为每个问题一行；`llm_clear_answers(<问题编号或模型>)`；`llm_compact_answers()` |
| `src/function/llm/llm_functions.cpp`、`prompt_template.cpp` | 多张点表的端点；序列化时跳过为空的端点字段 |
| `src/include/main/client_config.h`、`settings.h`、`src/main/settings.cpp`、`db_config.cpp` | 新设置 `llm_answer_max_age`（UINT64，秒，默认 0 表示不限） |
| `test/test_files/function/llm.test` | 新增 `LlmRetryWithContext`、`LlmBatchedUnwindAndSet`、`LlmAnswerStoreMaintenance`、`LlmRelationshipEndpointsInSeveralTables`；`LlmAnswerStore` 按新的 `llm_answers()` 更新 |
| `scripts/llm/eval_m5_retry.py`、`scripts/llm/eval_m5_batching.py`（新） | Gemini 实测 |

## 3. 缺失行带上下文重试

**问题。** 运行时把 16 行打包进一个请求，模型按行编号回答。回复里缺了某几行（或者某几行的答案无法解析）时，以前把每一行单独再问一次。M3 评估发现，只有一个代码的机场节点（`{"label":"Airport","properties":{"code":"LHR"}}`）要靠同批的其他行才看得出代码是 IATA 代码：单独问"这个机场在欧洲吗"时，伦敦希思罗、巴黎戴高乐都被回答"否"。单独重试会让这类行的答案变差。

**做法。** 缺失的行先一起重试一次，请求里再附上最多 3 个本批已经回答过的行，缺失的行排在前面，附带行的新回答丢弃。整批都缺失时（例如回复无法解析），就是把整批再发一次。仍然缺失的行，最后才单独重试。调用次数不变或更少：以前每个缺失行一次调用，现在先一次调用重试全部缺失行。

**测试用的模型。** 新增离线模型 `mock:drop`：在多行请求里漏掉最后一行，对单行请求不给回答。用它可以确定地检验重试的方式：旧做法下漏掉的行单独重试，得不到回答而失败；新做法下它们在带上下文的重试里排在前面，得到回答。

## 4. `UNWIND`、`SET` 里的 `llm()` 打包

**问题。** `MATCH (n:Item) UNWIND llm(... {{n.txt}} ...) AS w` 和 `MATCH (n:Item) SET n.x = llm(...)` 都是一行一次调用：UNWIND 和 SET 算子在扁平的输入上逐行求值表达式，M2b 的跨向量打包管不到它们。100 行就是 100 次调用。用户的变通是先 `WITH n, llm(...) AS v`，再 `SET n.x = v`（7 次调用）。

**做法。** 规划器在 UNWIND 和 SET 之前检查要求值的表达式，如果是昂贵的（调用 `llm()` 等），就先加一个投影把它算出来。投影保留作用域里原有的全部表达式，并带有 M2b 的打包，所以表达式一次拿到整批的行；UNWIND 和 SET 再求值同一个表达式时，发现它已经在作用域里，直接引用算好的列。`semantic_batching=false` 时不加投影，恢复逐行调用。

`MERGE` 的 `ON CREATE SET` / `ON MATCH SET` 和 `CREATE` 里的属性值没有改。

**后续修正（2026-10-29）：join 之后的 `SET`。** 写上手指南（[llm_quickstart.md](llm_quickstart.md)）时发现，`MATCH (p:Professor)-[:FACULTY_AT]->(u:University) SET p.field = llm(... {{p.name}} ... {{u.name}} ...)` 仍然一行一次调用（6 个教授 6 次）。原因是 SET 之前本来就有一个普通的 ACCUMULATE（先读完再写），它保留 join 结果的分组，读回时一次只给出一个保存的元组；而 M2b 判断"输入是否已经成批"的 `deliversBatches` 把所有 ACCUMULATE 都当作成批的。现在只有输出只剩一个分组（所有列都压平）的 ACCUMULATE 才算成批，否则再加一个压平的 ACCUMULATE（`src/planner/plan/append_accumulate.cpp`）。prompt 只读一边的变量、或者先 `WITH ... AS v` 再 `SET` 时本来就是成批的，不受影响。新用例在 `LlmBatchedUnwindAndSet` 里：100 个 Item 各连一个 Tag，`SET n.x = llm(... {{t.name}} ... {{n.txt}} ...)` 从 100 次调用降到 7 次。上手指南的知识图谱例子里，这一步从 6 次降到 1 次。完整回归 2,882 个通过 2,881 个（还是那个 parquet 测试）。

## 5. 答案缓存的维护

**文件格式第 2 版。** 第五期的答案缓存每行只有键和答案，既不知道答案是什么时候保存的，也不知道它属于哪个问题，所以只能整个清空。第 2 版：

```
lbug-llm-answers 2
Q\t<问题编号>\t{"model": ..., "instruction": ...}         每个问题第一次出现时一行
<键>\t<保存时间（Unix 秒）>\t<问题编号>\t<答案的 JSON>     每个答案一行
```

问题编号是问题（模型、接口地址、temperature、任务种类、规范化指令、输出）的哈希的前 64 位；指令记成规范化的形式加上输出，例如 ``is `$1.text` ok `x` -> x BOOL``。第 1 版的文件仍然可以读：每行按字段的样子判断是哪一版，第 1 版的答案没有保存时间和问题，新答案按第 2 版的格式追加到同一个文件里。

**列出。** `CALL llm_answers() RETURN *` 改为每个问题一行：问题编号、模型、指令、答案数、最早和最晚的保存时间、文件路径。第 1 版留下的答案归在一个问题编号为空的行里。

**清空一部分。** `CALL llm_clear_answers('<问题编号或模型名>')` 清掉一个问题，或者一个模型的所有问题，返回清掉的答案数；不带参数时和第五期一样全部清空并删除文件。只清一部分时，把留下的答案写进一个临时文件再改名替换。

**压缩。** 输入改变以后，旧答案不再被用到；同一个键在最长保存时间过后被重新问，文件里会有两行。`CALL llm_compact_answers()` 重写文件，每个键只留最新的一行，并去掉超过 `llm_answer_max_age` 的答案，返回去掉的行数。"不再可能命中"的旧答案（例如属性改了以后旧值的答案）无法识别，因为数据可能再改回来，所以压缩不去掉它们，只能按时间或按问题清理。

以只读方式打开的数据库不写文件，清空和压缩只影响内存里的答案。

## 6. 最长保存时间

OpenRouter 的回复里只有模型名和提供方（例如 `google/gemini-2.5-flash`、`Google`），没有版本号（`system_fingerprint` 为空），所以无法发现提供方在同一个名字下更新了模型。新设置 `llm_answer_max_age`（秒，默认 0 表示不限）：超过这个时间的答案当作没有，重新问，新答案追加到文件，之后的查询用新的答案。第 1 版留下的答案没有保存时间，设了最长保存时间时一律当作过期。

## 7. 边的端点在多张点表时

**问题。** 单独一条边作为输入（`{{e}}`）时，第一期给它带上两个端点的标签和主键，但只在每个端点只可能属于一张点表时才这样做。端点不写标签、或者关系表连接多种点表时（例如 `Knows(FROM Person TO Person, FROM Person TO Company)`），端点就不写了，模型不知道这条边连到哪里。

**做法。** 端点可能属于多张点表时，绑定成"内部编号、端点的标签、各候选表的主键"组成的结构体，主键名相同的表共用一个字段；序列化时跳过为空的字段。于是一个端点在 Person 表里写成 `{"label":"Person","id":2}`，在 Company 表里写成 `{"label":"Company","code":"ACME"}`。候选表的主键和 `label` 同名、或者同名主键的类型冲突时，仍然不写端点。

## 8. 测试

**新用例**（`test/test_files/function/llm.test`，mock 模型）：

- `LlmRetryWithContext`：40 行、每批 16 行，`mock:drop` 每批漏掉一行。3 个漏掉的行都在带上下文的重试里得到回答：6 次调用（3 批 + 3 次重试），没有失败的行。
- `LlmBatchedUnwindAndSet`：100 个节点，`UNWIND llm(...)` 和 `SET n.x = llm(...)` 都是 7 次调用（以前 100 次），写入的值正确；`semantic_batching=false` 时 `SET` 回到 100 次。
- `LlmAnswerStoreMaintenance`：两个问题各 20 个答案，按问题列出（含指令和保存时间）；没有重复时压缩去掉 0 行；按模型清空 20 个；设了最长保存时间以后刚写的答案仍然命中；按问题编号清空 20 个。
- `LlmRelationshipEndpointsInSeveralTables`：一个人认识另一个人、也"认识"一家公司，两条边的端点分别写成 Person 的 `id` 和 Company 的 `code`。
- `LlmAnswerStore`（第五期）按新的 `llm_answers()` 改为每个问题一行。

另外在 shell 里检查了最长保存时间（设为 1 秒、等 2 秒，20 个答案全部重新问；压缩去掉 20 行重复和 1 行过期的答案）和第 1 版文件的读取（20 个答案命中；设最长保存时间以后重新问并按第 2 版保存）。内存数据库模式下 llm 的用例也全部通过。

完整回归（`ctest -j 10`，第一期全部改动）：2,878 个通过 2,877 个，唯一的失败仍是改代码之前就失败的 parquet 测试。

## 9. Gemini 实测（2026-10-08）

**`UNWIND` 和 `SET`。** `scripts/llm/eval_m5_batching.py`，`semantic_batching` 关闭（M5 之前的逐行调用）和打开交替运行，各两次：

| 语句 | 关闭打包 | 打开打包（M5） |
|---|---|---|
| `UNWIND llm(... {themes LIST<STRING>} ...)`：144 部电影的剧情各抽取最多三个主题 | 144 次调用，4.4 万 prompt token，61–66 秒 | **10 次调用**，2.2 万 prompt token，**4–5 秒** |
| `SET a.country = llm(...)`：296 个机场写入所在的国家 | 296 次调用，5.1 万 prompt token，286–310 秒 | **20 次调用**，0.70 万 prompt token，**4–7 秒** |

两种方式抽出的主题都是 431–432 个，296 个机场都写入了国家。打包以后 prompt token 少一半到七成：逐行调用时每个请求都要重复一遍指令和格式说明。打包时不同的主题写法少一些（257–258 种对 273–284 种），同一批里的回答用词更一致，这是批次上下文效应的一个温和的例子。

**缺失行的重试。** `scripts/llm/eval_m5_retry.py`：640 个机场，输入是整个节点（只有代码），每批 64 个，问"这个机场在欧洲吗"。改动前后各运行两次，`failed_rows` 都是 0，prompt token 完全相同（15,046），说明两次都没有发生重试：Gemini 在结构化输出下没有漏掉任何一行（每批 256 个时也没有）。调用次数比批数多 2 次，是因为 640 行分成几段到达模型、每段各自分批，不是重试。准确率在 0.889–0.897 之间，两种程序没有可见的差别。也就是说，这项改动对当前的模型影响很小，它的作用是在模型偶尔漏行时，不让漏掉的行因为单独重问而得到更差的回答；机制本身由 `mock:drop` 的回归用例确定地验证。

## 10. 局限

- 带上下文的重试只附带同一批里已经回答过的行；批大小设为 1 时没有可附带的行，单独问的问题仍然存在。
- `MERGE` 的 `ON CREATE SET` / `ON MATCH SET` 和 `CREATE` 里的属性值仍然逐行调用模型。
- 答案缓存无法识别"不再可能命中"的旧答案（输入改过以后旧值的答案），只能按时间或按问题清理。
- 最长保存时间是对"模型在同一个名字下变了"的近似处理：回复里没有版本号，无法精确发现。
- 选择性清空和压缩会重写整个文件；同时有别的进程在追加时，它们在重写期间追加的答案可能丢失（答案只是缓存，丢了只是重新问）。

## 11. 复现

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*"

# Gemini 实测（需要 OPENROUTER_API_KEY）
python3 scripts/llm/eval_m5_batching.py --lbug build/release/tools/shell/lbug \
    --movies ~/lbug_data/semantic_movies.lbdb --flights ~/lbug_data/m2f/flights_code.lbdb \
    --out ~/lbug_data/m2f/results/m5_phase1
python3 scripts/llm/eval_m5_retry.py --lbug build/release/tools/shell/lbug \
    --db ~/lbug_data/m2f/flights_code.lbdb --truth ~/lbug_data/m2f/flights_country.lbdb \
    --label after --out ~/lbug_data/m2f/results/m5_phase1
```

结果在 `~/lbug_data/m2f/results/m5_phase1/`。

# 第二期：代价模型（2026-10-28）

## 1. 概述

M3 第四期让规划器在规划之前抽 32 个随机节点问模型，估计语义谓词的选择率，并按"要问模型多少个不同输入"选择放置位置和求值顺序。第二期修补这个代价模型的五个缺口，都只影响规划器的选择，不改变查询结果的定义：

1. **已有的答案。** 规划时另抽一组节点"探测"：只查语句缓存和答案缓存，不调用模型。已有答案的比例 h 让谓词的代价乘以 (1 − h)；
2. **稀有谓词。** 样本里通过的不超过 1 个时，样本翻倍（最多 4 倍，默认 128 个）；仍然不超过 1 个时问模型"大约多少行满足"，回答限制在样本的 95% 置信区间之内；
3. **中间点条件。** 递归模式里中间点的语义条件也抽样估计选择率 s，可变长路径每个起点的行数从 d × u 改为 d × (1 + s + … + s^(u−1))；
4. **便宜条件下抽样。** 同一个节点上有便宜条件时，只在通过它的行里抽样，估计的是语义谓词实际看到的那些行的通过率；
5. **搜索方向。** `x IN [...]` 按"列表长度 / 不同值个数"估计；查询里有可变长路径时，规划器分别规定每条路径从哪一端出发，各规划一次，按"连接代价 + 模型输入代价"比较整个计划。

## 2. 改动清单

| 文件 | 改动 |
|---|---|
| `src/function/llm/llm_runtime.cpp`、`src/include/function/llm/llm_runtime.h` | `LlmAnswerProbe`：线程上有它时，`llm()` 只查语句缓存和答案缓存，不调用模型、不计入 `llm_usage()` |
| `src/processor/operator/lazy_node_predicate.cpp`、`src/include/processor/operator/lazy_node_predicate.h` | `NodeSampler` 代替 `sampleNodePredicate`：可以续抽的随机序列（6.5 万行以内的表是全部行的一个打乱，更大的表随机抽取不重复）、可以只抽通过便宜条件的行；`judgeNodePredicate` |
| `src/planner/plan/plan_semantic_selectivity.cpp` | 收集要抽样的谓词（`WHERE` 里的谓词和它的便宜条件、递归模式的中间点条件）；样本翻倍；问模型；Wilson 区间；探测已有答案的比例 |
| `src/function/llm/llm_rewrite.cpp`、`src/include/function/llm/llm_rewrite.h` | 规划器问题 `estimateSelectivity`（"大约有多少行满足"） |
| `src/planner/join_order/cardinality_estimator.cpp`、`src/include/planner/join_order/cardinality_estimator.h` | 已有答案的比例；求值顺序按 `不同输入 × (1 − h) / (1 − 选择率)`；`IN` 列表的选择率；可变长路径的扩展率用中间点条件的选择率 |
| `src/planner/plan/plan_semantic_placement.cpp` | 输入代价乘以 (1 − h)；共用答案的一组谓词合计不超过表的全部输入；`planSemanticCost`：放置之后比较搜索方向 |
| `src/planner/plan/plan_join_order.cpp`、`src/planner/planner.cpp`、`src/include/planner/planner.h` | `QueryGraphPlanningInfo::recursiveBoundNodes` / `canExtendFrom`：规定可变长路径从哪一端出发；`semantic_placement = cost` 改由 `planSemanticCost` 规划 |
| `src/function/llm/llm_functions.cpp`、`src/include/function/llm/llm_functions.h` | `LlmCallFunction::getRuntime`：从绑定数据取运行时（规划器用来识别共用答案的谓词、取模型配置） |
| `src/include/main/database.h`、`src/function/llm/llm_table_functions.cpp` | 估计值记录便宜条件和模型的回答；`semantic_selectivity()` 新增 `condition`、`model_estimate` 两列 |
| `src/include/main/client_config.h`、`settings.h`、`src/main/settings.cpp`、`db_config.cpp` | 新设置 `semantic_selectivity_ask_model`（BOOL，默认 true） |
| `test/test_files/function/llm.test` | 新增 `LlmCostKnowsAnswers`、`LlmSelectivityConditionsAndPaths`、`LlmSearchDirection`；`LlmSelectivityEstimation` 关掉答案缓存并按翻倍的样本更新 |
| `scripts/llm/eval_m5_cost.py`（新） | Gemini 实测，第二期之前和之后的程序交替运行 |

## 3. 已有的答案

**探测。** 估计选择率之后，规划器为每个 `WHERE` 里的语义谓词另抽 128 个节点（4 倍样本数），在 `LlmAnswerProbe` 下求值。运行时对每个输入只查这个表达式的缓存（同一条语句里抽样问过的答案）和答案缓存（以前语句的答案）：有答案就返回，没有就返回 NULL，不调用模型，也不计入 `llm_usage()`。已有答案的比例 h = 有答案的输入数 / 输入数。

这组节点用和选择率样本不同的随机种子：估计选择率时问过的节点总是有答案，用它们会把 h 估得太高。

**用法。**

- 放置和搜索方向的代价：输入数 × (1 − h)。
- 多个谓词的求值顺序：`不同输入数 × (1 − h) / (1 − 选择率)` 小的先求值。一个谓词的答案全部已知时它不花钱，于是先求值，用它去掉的行减少别的谓词的输入。
- 同一条语句里问同一个问题的几个表达式共用答案（`llm_share_cache`，同一个运行时）。比较整个计划时，它们的代价合计不超过"这张表的全部不同输入"的代价。

**为什么不按问题统计答案数。** 答案缓存知道每个问题存了多少个答案，但不知道这些答案是不是这条查询要问的输入（例如以前只问过欧洲的机场）。探测直接看这条查询的输入，代价是规划时多读 128 个节点的属性并计算哈希，没有模型调用。

## 4. 稀有谓词

1. **翻倍。** 32 个样本里通过的不超过 1 个时，在同一个随机序列里接着抽，样本翻倍，直到通过的超过 1 个或者达到 128 个。追加的节点不会重复。
2. **问模型。** 仍然不超过 1 个，并且没有抽完整张表时，问一次模型（`estimateSelectivity`）：给出谓词的指令、表名和行数、输入是什么（以及便宜条件），问"大约有多少行满足，占多大比例"。回答被限制在样本的 95% Wilson 区间之内，下限至少是半行（0.5 / 行数）；模型的回答只能在样本允许的范围内移动估计值。请求失败或回答不可用时用样本的估计 (通过数 + 0.5) / (样本数 + 1)。

问题里**不写抽样的结果**。最初的写法附上了"128 行里有 1 行满足"，Gemini 把纽约的机场估成 1%–5%；去掉以后它数出纽约有三个机场，回答 3/6,072。抽样结果仍然通过置信区间约束估计值。

估计值连同样本数、通过数、模型的回答和便宜条件一起缓存在数据库上，`CALL semantic_selectivity()` 显示。`semantic_selectivity_ask_model=false` 关掉第 2 步。mock 模型不回答这个问题。

## 5. 中间点条件

`(r, n | WHERE llm(...{{n}}...))` 的中间点条件只读中间点 `n`，和 `WHERE` 里的谓词一样抽样（只对 `n` 的表）。可变长路径（WALK、TRAIL、ACYCLIC）每个起点的行数原来是 `d × u`（d 是平均度数，u 是最大长度），现在是 `d × (1 + s + … + s^(u−1))`：长度为 k 的路径有 k − 1 个中间点都要满足条件。s = 1 时和原来相同。最短路径类不变（第三期处理最短路径的按需判断时再考虑）。

## 6. 便宜条件下抽样

同一个节点上有只读这个节点、不含子查询的便宜条件时（`WHERE a.country = 'US' AND llm(...{{a.code}}...)`），抽样器先在一批随机行（每次 2,048 个）上求值便宜条件，只把通过的行交给语义谓词。估计的是"通过便宜条件的行里，语义谓词通过的比例"，正好是语义谓词过滤时看到的比例：便宜条件总是先求值（M3 第四期的求值顺序），语义谓词即使上拉到连接之后，看到的行也都已经通过了便宜条件。

一次最多抽 `64 × 需要的行数 + 4,096` 次；随机行里一个通过的都没有时，退回从整张表抽样（`condition` 列为空）。

## 7. 搜索方向

**`IN` 列表。** `x IN [v1, …, vn]`（绑定为 `LIST_CONTAINS(列表, x)`）原来和其他非等值条件一样按 10% 估计。现在：x 是主键时 n 行；有 x 的不同值个数 D 时 n / D；否则 n × 1%（等值条件的默认值）；最多为 1。

**比较方向。** 查询图里有可变长路径（不含最短路径类，最多 3 条）并且 `semantic_placement = cost` 时，规划器先按原来的方式选好放置，再对每一种"每条路径从哪一端出发"的组合各规划一次（规划器在连接顺序搜索里只允许从规定的一端扩展这条路径），放置分别取已选的和全部下推的（终点的按需判断需要谓词下推），按"连接代价 + 模型输入代价"选最便宜的计划。模型输入代价就是第四期的输入估计（已经考虑了按需判断只判断搜索到达的终点），加上第 1 项的 (1 − h)。一条路径时多规划 4 次，三条时 16 次。

## 8. 测试

**新用例**（`test/test_files/function/llm.test`，mock 模型）：

- `LlmCostKnowsAnswers`：1,000 个节点、两个谓词。先单独运行 b 上的谓词，答案存进答案缓存；再运行两个谓词的查询。b 的答案全部已知，排在前面，去掉一半的行：模型实际判断 531 行（a 的 64 个样本加 b 留下的 500 行中没被抽过的），1,000 行 b 全部来自答案缓存。不知道已有答案时 a 排在前面，模型要判断 1,000 行 a。
- `LlmSelectivityConditionsAndPaths`：组 3 的节点里一半是 bad，全表只有 5%。带着 `x.grp = 3` 抽样，估计 0.5，`condition` 列是 `EQUALS(x.grp,3)`；递归模式的中间点条件也出现在 `semantic_selectivity()` 里。
- `LlmSearchDirection`：2,000 个节点、每个两条出边。起点 `s.grp = 3`（200 个），终点的语义谓词很稀有（0.5%）。新的规划从起点出发，终点按需判断，模型判断 686 行（含 128 个样本）；`semantic_placement='pushdown'`（只看连接代价）时从终点出发，判断全部 2,000 个节点。起点是三个值的 `IN` 列表时只判断 15 个到达的终点。
- `LlmSelectivityEstimation`（第四期）：关掉答案缓存（否则第一条查询存下的答案会改变后面的顺序，这正是第 1 项）；a 的 32 个样本里通过的不超过 1 个，样本翻倍到 64 个，`input_rows` 从 1,114 变为 1,146。

完整回归（`ctest -j 10`）：2,881 个通过 2,879 个。失败的是改代码之前就失败的 parquet 测试，以及 `MultiCopyTest.MultipleNodeGroups` 超时（当时同时在编译基线程序）；后者单独重跑 8 秒通过。

## 9. Gemini 实测（2026-10-28）

`scripts/llm/eval_m5_cost.py`：第二期之前的程序（提交 `850e12d4ab`，另外编译）和之后的程序交替运行，各两次，`llm_threads=16`，不保留跨语句的答案（"已有的答案"一项除外）。两次运行的用量几乎相同，下表列第一次。

| 实验 | 之前 | 之后 |
|---|---|---|
| **已有的答案**：2001 年的 2,941 条影评，"负面"（常见）和"谈到音乐"（稀有）；"负面"的答案已由前一条查询存下 | 稀有的先求值：模型判断 3,002 行，206 次调用，12.5 万 prompt token，17 秒 | "负面"不花钱，先求值：**1,370–1,375 行，108–109 次调用，6.0 万 prompt token**，10–28 秒 |
| **搜索方向**：17 个代码以 BO 开头的机场，经一到两个航班到冰岛的机场 | 从终点出发，冰岛谓词对全部 **6,072** 个机场求值，381 次调用，29–30 秒 | 从起点出发，只判断到达的 **2,047** 个机场，**129 次调用，13–15 秒** |
| 搜索方向：纽约三个机场（`IN` 列表）经一到两个航班到欧洲 | 1,854 行，116 次调用 | 1,871 行，117 次调用（之前已经从起点出发） |
| **稀有谓词**：梵高航线的起点"服务纽约的机场"（真实 3/6,072 = 0.049%） | 0/32，估计 1.5%（高估 31 倍） | 1/128，模型回答 0.049%，限制到区间下限 **0.138%**（高估 2.8 倍） |
| 梵高航线整条查询 | 439 次调用，6,962 行，36–39 秒 | 446 次调用，7,058 行，40–41 秒（计划不变；多出来的是追加的样本和一次模型问题） |
| **便宜条件下抽样**：美国机场里在西海岸三州的比例（真实 116/1,251 = 9.3%） | 全表 0/32，估计 1.5% | 只在美国机场里抽，3/32，估计 **10.6%** |
| 便宜条件下抽样：2001 年影评里"负面"的比例（前一条查询得到 1,337/2,941 = 45%） | 全部影评，8/32，估计 26% | 只在 2001 年的影评里抽，15/32，估计 **47%** |

**结果的差别。** 冰岛的查询正确答案是 1 个（KEF）。之前的计划回答 2 个，之后的回答 5 个：同一个问题在不同的批次里得到不同的回答（批次上下文效应），之后的计划把到达的机场放在一起判断，误判更多。这是模型的行为，不是计划的错误，记作注意事项。其他实验的结果在两个程序之间的差别和同一程序两次运行之间的差别相当。

**没有改变计划的情况。** 梵高航线上，更准的起点估计没有改变计划：这条查询的计划在第四期已经从起点出发。中间点条件的选择率（梵高谓词，样本 3/32）改变了路径行数的估计，但这条查询里没有别的选择依赖它。

## 10. 局限

- 探测已有答案只针对 `WHERE` 里只读一个节点的谓词；路径上的谓词、两个节点的谓词仍按没有答案计算。
- 共用答案的一组谓词按"不超过全部输入"合计，没有估计它们的输入实际重叠多少。
- 稀有谓词的估计受限于样本：样本恰好抽到 1 个时，置信区间的下限（128 个样本时约 0.14%）高于真实比例的谓词仍会被高估。
- 搜索方向只在 `semantic_placement = cost` 时比较，最多 3 条可变长路径；最短路径类不参与（第三期）。
- 对整条路径的谓词、对两个节点的谓词，选择率仍按固定的 10%。
- 抽样和探测都要求表在本数据库里（附加的数据库不抽样）。

## 11. 复现

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*"

# 第二期之前的程序
git -C .. worktree add --detach ~/lbug_data/m5p1_src 850e12d4ab
mkdir -p ~/lbug_data/m5p1_build && cd ~/lbug_data/m5p1_build
cmake -DCMAKE_BUILD_TYPE=Release -DBUILD_SHELL=TRUE -DBUILD_TESTS=FALSE -DBUILD_PYTHON=FALSE \
    -DBUILD_NODEJS=FALSE -DBUILD_JAVA=FALSE ../m5p1_src/ladybug
cmake --build . --target lbug_shell -j 10
cd ~/Desktop/iPDb/ladybug

# Gemini 实测（需要 OPENROUTER_API_KEY）
python3 scripts/llm/eval_m5_cost.py --lbug build/release/tools/shell/lbug \
    --baseline ~/lbug_data/m5p1_build/tools/shell/lbug \
    --movies ~/lbug_data/semantic_movies.lbdb --flights ~/lbug_data/m2f/flights.lbdb \
    --out ~/lbug_data/m2f/results/m5_phase2 --truth
```

结果在 `~/lbug_data/m2f/results/m5_phase2/`。

# 第三期：图遍历的覆盖面（2026-10-28）

## 1. 概述

第三期补两个图遍历上的缺口：

1. **最短路径类算法的按需判断。** SHORTEST、ALL SHORTEST、WSHORTEST、ALL WSHORTEST 的节点条件、边条件和 `WHERE` 里的终点条件，和可变长路径（M3 第二期）一样只判断搜索碰到的点和边：每轮扩展之前批量判断要扩展的点和它们的边，搜索结束后批量判断走到的终点；多个起点时一层一层地一起判断。
2. **边作为输入时选择带不带端点。** 占位符 `{{r, INC}}` 带端点，`{{r, EXC}}` 不带。递归模式里的边原来不能整体交给模型；现在 `{{r, EXC}}` 可以直接用，`{{r, INC}}` 在判断扫描到的边时给出它存储的起点和终点。

做第 1 项时发现最短路径的节点条件含义随搜索方向变化（第 3 节），按 2026-10-28 的决定改为只约束中间点。

## 2. 改动清单

| 文件 | 改动 |
|---|---|
| `src/function/gds/rec_joins.cpp`、`src/include/function/gds/rec_joins.h` | `SPPathFilter`：最短路径的扩展只从起点和通过节点条件的点出发（mask 或按需判断的答案），跳过不通过边条件的边 |
| `src/function/gds/{ssp,asp,wsp,awsp}_paths.cpp`、`{ssp,asp,wsp}_destinations.cpp` | 七个最短路径算法改用 `SPPathFilter`：节点条件从"检查邻居"改为"检查被扩展的点"；只输出终点的三个变体在有按需判断的边条件时读边的编号；写出时检查按需判断的终点条件 |
| `src/function/gds/output_writer.cpp`、`src/include/function/gds/rj_output_writer.h` | 按需判断的终点条件移到 `RJOutputWriter`，所有写出器共用 |
| `src/processor/operator/recursive_extend.cpp` | 最短路径也在每轮之前判断要扩展的点和边；收集走到的点，搜索结束后判断终点条件；多个起点一起判断时最短路径不扩展 mask 之外的点；`NbrScanner`、`isPossibleOutputNode` |
| `src/planner/plan/append_extend.cpp` | 按需判断不再限于可变长路径；读端点的边条件（`{{r, INC}}`）总是按层判断，关掉 `semantic_path_pruning` 时也一样 |
| `src/planner/operator/extend/logical_recursive_extend.cpp`、`.h` | `findVarLenExtendProducing` 改名 `findRecursiveExtendProducing`，也接受最短路径（`WHERE` 终点条件交给搜索） |
| `src/planner/plan/plan_semantic_placement.cpp` | 第二期的搜索方向比较也包括最短路径 |
| `src/function/llm/prompt_template.cpp`、`src/include/function/llm/llm_runtime.h` | 占位符选项 `INC` / `EXC`（不区分大小写，算进问题的规范形式）；不带端点的边结构（`REL_INPUT_TYPE`）和按存储方向给出端点的序列化 |
| `src/function/llm/llm_functions.cpp` | 绑定 `{{r, INC}}` / `{{r, EXC}}`；递归模式里为边建两个隐藏的端点变量 |
| `src/include/binder/expression/rel_expression.h`、`src/include/binder/expression_binder.h` | `RelExpression::setScanEndpoints`；`ExpressionBinder::getBinder` |
| `src/processor/operator/lazy_node_predicate.cpp`、`.h`、`src/processor/map/map_recursive_extend.cpp` | `NodePropertyReader`（按编号批量读点的属性）；`LazyRelPredicate` 按层收集边时记下每条边存储的两端，判断之前读出端点的主键 |
| `src/binder/bind/bind_graph_pattern.cpp` | 递归模式里 `{{r}}` 的错误信息提示 `INC` / `EXC` |
| `test/test_files/function/llm.test` | `LlmSemanticPathPruning` 的最短路径部分按新含义重写并扩充；新增 `LlmRelationshipEndpointOptions`；两处错误信息 |
| `scripts/llm/eval_m5_paths.py`（新） | Gemini 实测 |

## 3. 最短路径节点条件的含义

Ladybug 的最短路径在扩展邻居时检查节点条件的 mask，不通过的点根本走不到，所以条件约束"搜索起点之后的每一个点，包括终点"。规划器可以从模式的任一端开始搜索：从终点反向搜索时，条件落到了模式的起点上，不再约束模式的终点。同一条查询（起点 `a.name IN ['A', 'G']`，终点有语义条件）在 `semantic_placement = pushdown` 时返回 0 行、`pullup` 时返回 3 行；第二期之前的程序在这条查询上恰好从起点搜索，第二期改了 `IN` 列表的估计以后改为从终点搜索，问题因此暴露出来。

改为只约束中间点（2026-10-28 决定），和可变长路径一致，也和搜索方向无关：不通过的点仍然可以被走到、作为终点，但不从它继续扩展。不带权的最短路径每个点只走到一次，前沿和"已走到"共用一个数组，不能把点从前沿里删掉，所以改在扩展时检查被扩展的点（起点总是扩展）。这个改动对整表求值（mask）和按需判断都生效。上游的最短路径测试都在 `WHERE` 里另外给终点写了同样的条件，结果不变；`llm.test` 里原来"终点也受约束"的一条期望结果按新含义改了。

因为结果不再依赖方向，第二期的搜索方向比较也扩展到了最短路径。

## 4. 最短路径的按需判断

和可变长路径相同，每一轮扩展之前：

1. 取这一轮要扩展的点（上一轮走到的点），第一轮是起点，不判断；
2. 对节点条件里昂贵的部分批量判断（只判断通过便宜部分 mask 的点），不通过的不扩展；
3. 对剩下的点的所有边批量判断边条件，扩展时跳过不通过的边。

最后一轮走到的点不会再被扩展，不判断。要判断的点因此是"离起点不到上限、只经过通过的点能走到的点"，而原来是整张表。

`WHERE` 里只读终点的昂贵条件交给搜索（`SemanticPathPruningOptimizer`，原来只对可变长路径）。最短路径没有 BFS 图可以事后列出走到的点，所以在搜索过程中收集：每轮之前的前沿就是上一轮走到的点；最后一轮走到的点是最后一轮扩展的点经过通过的边到达的邻居，搜索结束后扫描一次。然后对其中可能写出的点（在终点的表和 mask 里、不是起点）批量判断，写出器只查答案。

多个起点时沿用 M3 第二期的"所有起点一起走"：一个点在起点 s 的最短路径搜索里被判断，当且仅当只经过通过的点从 s 到它的最短距离小于上限，这正是它出现在一起走的某一层（最后一层之前）的条件，所以两者判断的点相同。最短路径额外不扩展 mask 之外的点（可变长路径的 mask 只在写出时检查中间点）。

## 5. 边的端点选项

**语法。** `{{r, INC}}`、`{{r, EXC}}`，选项写在花括号里面，不区分大小写，只能用在关系变量上（不能和属性列表一起用，不能用在点、路径和属性上）。选项算进问题的规范形式：`llm_share_cache` 不把 `INC` 和 `EXC` 当成同一个问题。不写选项时行为不变。

**`EXC`。** 绑定为一个结构：类型、边的内部编号（只用来让结构依赖这条边，不写进 JSON）、全部属性，序列化成 `{"type":...,"properties":{...}}`。单独一条边和递归模式里的边序列化相同。没有属性的边（例如 `FLIGHT`）只剩类型。

**单独一条边的 `INC`。** 和不写选项相同；写不出端点时（主键叫 `label`，或几张表同名的主键类型不同）报绑定错误，而不是悄悄省略。

**递归模式里的 `INC`。** 绑定时为递归模式里的边建两个隐藏的点变量，分别代表被扫描的边存储的起点和终点，`from` / `to` 读它们的标签和主键，JSON 和单独一条边相同。扫描邻接表时读不到这些点的主键，所以这样的条件总是按层判断（关掉 `semantic_path_pruning` 时也一样）：按层收集边时已经知道每条边的两端（正向扫描时被扩展的点是起点，反向扫描时是终点），判断之前用 `NodePropertyReader` 按编号批量读出端点的主键。按层判断要求模式的每张关系表都有条件读到的属性；`INC` 的边结构包含全部属性，所以几张属性不同的关系表配 `INC` 会报错，这时用 `EXC` 或属性列表。

## 6. 测试

**改动的用例**（`test/test_files/function/llm.test`，mock 模型）：

- `LlmSemanticPathPruning`：`Road` 加了长度属性 `km`。最短路径部分按只约束中间点重写：从 A 出发，C 不通过但仍是长度 1 的终点；只判断 B、C、D、F 四个点（原来整表 7 个）；ALL SHORTEST、WSHORTEST 的路径和代价；关掉按需判断时结果相同；`pushdown` 下多个起点加终点条件得到和 `pullup` 相同的 3 行（原来 0 行）；终点条件只判断走到的 4 个点；边条件按层判断；三个起点一起判断。递归模式里 `{{e}}` 的错误信息提示 `INC` / `EXC`。
- `LlmStructuredInputs`：无效占位符的错误信息列出新写法。

**新用例** `LlmRelationshipEndpointOptions`：端点在两张点表里的关系表。`{{e}}` 和 `{{e, INC}}` 相同，`{{e, exc}}` 不带端点；递归模式里 `{{e, INC}}` 的 JSON 和单独一条边完全相同，反向扫描到的边也按存储方向给出端点；`EXC` 在递归模式里；关掉 `semantic_path_pruning` 和最短路径里的 `INC`；四种错误。

另外用 mock 模型在 18 条最短路径查询上比较了 `semantic_path_pruning` 开和关、`semantic_placement` 取 `cost` / `pushdown` / `pullup` 共五种配置，结果全部相同；不带权的最短长度和"同样条件的可变长路径的最短长度"相同。

完整回归：见第 9 节。

## 7. Gemini 实测（2026-10-28）

`scripts/llm/eval_m5_paths.py`，`llm_threads=16`，不保留跨语句的答案。最短路径的两条查询在同一个程序上交替运行 `semantic_path_pruning` 关（和第三期之前一样整表求值，终点条件也不交给搜索）和开，各两次；两条查询里终点条件都蕴含节点条件，所以两种设置下查询的含义相同。两次运行的用量几乎相同，下表列第一次。

| 实验 | 整表求值（关） | 按需判断（开） |
|---|---|---|
| **梵高航线（最短路径）**：从纽约的机场出发，一到三段，起点之后的每个机场都要服务有梵高作品的欧洲城市 | 764 次调用，12,144 行（起点条件和梵高条件各对全部 6,072 个机场），26.7 万 prompt token，64–68 秒；236–244 条路线 | **443–444 次调用，7,027–7,028 行**（梵高条件只判断约 956 个机场），15.1 万 prompt token，**43–45 秒**；166–170 条路线 |
| **冰岛（最短路径）**：纽约三个机场（`IN` 列表）经欧洲的机场、一到三段到冰岛的机场 | 454 次调用，7,195–7,197 行，15.3 万 prompt token，38–47 秒 | **129 次调用，2,018–2,023 行**，4.3 万 prompt token，**15–16 秒** |

梵高航线里起点条件（"服务纽约"）仍对全部 6,072 个机场求值，它不在路径上；按需判断省下的是梵高条件的 5,100 多个机场。冰岛查询省下的是欧洲条件（原来整表）和冰岛条件（原来在连接之后判断约 1,100 个终点）。

**结果的差别。** 两种设置的结果不同（梵高航线约一半的路线不同；冰岛查询每次 10–16 行，同一设置的两次运行之间也差 8 行）。为了分清是引擎还是模型造成的，在数据库副本上先关掉按需判断运行一次并保存答案，再打开按需判断运行，第二次的答案全部来自答案缓存（各只有 1 次调用，是规划时问模型的选择率问题）：两条查询的结果**完全相同**（做了两次：梵高 246 = 246、252 = 252 条路线，冰岛 10 = 10、16 = 16 行）。所以差别来自模型：按需判断把搜索到达的机场放在一起问，整表求值按代码顺序把全表的机场分批问，同一个机场在不同的批次里得到不同的回答（批次上下文效应）。"城市里有没有梵高作品"本身也比较主观。冰岛查询的错误主要是把挪威和格陵兰的机场（ANX、HAU、SFJ、GOH 等）答成冰岛，两种设置都有。这些是模型的行为，记作注意事项。

**`{{e, INC}}`**：从檀香山出发、一到两段、每一段都是美国国内航班的路径能到达的机场。`FLIGHT` 没有属性，模型只能从航班的两端判断。第三期之前递归模式不能把边整体交给模型（绑定错误）。

| 写法 | 判断的边 | 调用 | 到达的机场 | 和标准答案（348 个）比较 |
|---|---|---|---|---|
| `{{e, INC}}` | 2,412 条（第一段 51 条，第二段只扩展国内航班到达的机场） | 152 次，11.9 万 prompt token，13–14 秒 | 353–354 个 | 精确率 0.977–0.980，召回率 0.994 |
| `{{e, EXC}}` | 3,779 条，但输入全是 `{"type":"FLIGHT","properties":{}}`，去重后只问 1 次 | 1 次 | 944 个（模型回答"是"，所有航班都被跟随） | 精确率 0.369 |

`INC` 多出的 7–8 个机场里 6 个是美国海外领地（波多黎各、关岛、塞班、美属维尔京群岛；标准答案按国家字段，不算美国），真正判错的是墨西哥和萨尔瓦多各一个；漏掉 2 个（AOO、MUE）。两次运行的输入和调用完全相同。

## 8. 局限

- 最短路径的节点条件改为只约束中间点（第 3 节），终点要满足时需要在 `WHERE` 里另写。这改变了终点不满足节点条件时的结果（原来不出现，现在出现）。
- 第二期的中间点条件选择率（路径行数按 d × (1 + s + … + s^(u−1)) 估计）仍只用于可变长路径；最短路径的行数估计没有改。
- 不带权的最短路径有终点 mask 时会在所有终点都走到后提前结束；`WHERE` 终点条件交给搜索以后没有这个 mask，搜索进行到长度上限（要判断的点仍不多于走到的点）。
- 递归模式里的 `{{r, INC}}` 要求模式的每张关系表有相同的属性；`INC` 的端点只有标签和主键，没有端点的其他属性（需要时把端点的条件写成节点条件）。
- 边条件按层判断的是要扩展的点的全部边，包括通向已经走到的点的边（和原来扫描时判断的边相同）；不带权的最短路径其实用不到这些边。

## 9. 测试和复现

完整回归（`ctest -j 10`）：2,882 个通过 2,881 个（新增 `LlmRelationshipEndpointOptions`）。唯一失败的是改代码之前就失败的 `AnonymousParquetDeleteReload`。上游的最短路径测试（`shortest_path_node_filter.test` 等）、GDS 和 LDBC 测试都在 `WHERE` 里另外写了终点条件或不用节点条件，不受最短路径含义改动的影响。

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*:*shortest_path*"

# Gemini 实测（需要 OPENROUTER_API_KEY）
python3 scripts/llm/eval_m5_paths.py --lbug build/release/tools/shell/lbug \
    --flights ~/lbug_data/m2f/flights.lbdb --out ~/lbug_data/m2f/results/m5_phase3
```

结果在 `~/lbug_data/m2f/results/m5_phase3/`（`paths_*.json`、`same_answers.json`、`run.log`）。
