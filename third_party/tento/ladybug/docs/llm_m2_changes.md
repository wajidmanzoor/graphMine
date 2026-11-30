# LadybugDB 语义算子 M2：改动记录（M2a–M2d，以及 M2f 中的改进）

- 基线：M1（`docs/llm_m1_changes.md`）
- 日期：2026-09-30
- 状态：M2a–M2d 已提交（`m2abc`、`m2 mostly done`）；M2f 评估中做的改进（第 7 节）于 2026-10-03 完成，已在本地编译并验证，尚未提交。评估结果见 [llm_m2f_evaluation.md](llm_m2f_evaluation.md)
- 阶段划分见 `docs/llm_roadmap.md`：原来的 M2（规划层）和 M3（执行层）已合并为 M2，按 M2a、M2b……编号

## 1. 概述

| 子阶段 | 做了什么 | 新设置项 |
|---|---|---|
| **M2a** 放置 | 带 `llm()` 的 WHERE 谓词可以放到 MATCH 的所有 join 之后，模型只看到通过了 join 的行 | `semantic_placement = pushdown`（默认）/ `pullup` |
| **M2b** 跨向量批处理 | 昂贵表达式（过滤或投影）的输入如果不是直接来自节点扫描，先把行攒起来，再按每批最多 2,048 行交给它，一次请求处理一整批 | `semantic_batching = true`（默认）/ `false` |
| **M2c** 按代价自动放置 | 把 pushdown 和 pullup 两种计划都规划出来，估计每种放法要向模型发送多少个**不同的输入**，选总代价低的；另外三条规则让昂贵谓词总在便宜谓词之后执行；runtime 不再重复请求其他线程正在问的输入 | `semantic_placement = cost`（**新默认值**） |
| **M2d** LIMIT | 语义过滤在 LIMIT 下面时分片判断，通过的行够了就停；不是排序键的 LLM 投影（包括 `llm_agg`）挪到 ORDER BY / LIMIT 之后，只对留下的行调用；cost 模式知道上拉后能提前停止 | `semantic_limit = true`（默认）/ `false` |
| **M2f** 评估中的改进 | cost 只数有边的节点；LIMIT 一次只判断一片、按通过率决定大小；runtime 用请求池代替按波发送，并发上限由每个 llm 表达式的所有线程共享；PROFILE 里显示每个算子的 LLM 用量；有多个 llm 条件时比较所有放置组合，规划器和优化器用同一个先后顺序 | `llm_threads` 默认 16 → 64，含义改为每个 llm 表达式的上限 |

**和原计划的调整**：
- 原计划 M2a 是"代价模型计入 LLM 调用"、M2b 才做 pullup。代价只有在存在多个候选方案时才有意义，而 pullup 就是第一个候选方案，也能直接验证，所以先做 pullup，代价模型放到 M2c。
- 原计划的跨向量批处理是 M3 里的两个新物理算子 SemanticBuild / SemanticProbe。实际实现时发现可以复用 Ladybug 已有的 `ACCUMULATE` 算子达到同样的效果，所以 M2b 没有新增物理算子；专用算子作为可选的 M2e 保留。

## 2. 改动清单

| 组件 | 文件 | 子阶段 | 改动 | 为什么 |
|---|---|---|---|---|
| Main | `src/include/main/client_config.h` | M2a、M2b、M2c | 新增枚举 `SemanticPlacement { PUSHDOWN, PULLUP, COST }` 和 `SemanticPlacementUtils`；默认值 `SEMANTIC_PLACEMENT = COST`（M2a、M2b 时是 `PUSHDOWN`）、`SEMANTIC_BATCHING = true`；字段 `semanticPlacement`、`semanticBatching` | 照 `SubNodeGroupMorselScope` 的写法 |
| Main | `src/include/main/settings.h`、`src/main/settings.cpp` | M2a、M2b | 新增 `SemanticPlacementSetting`（`semantic_placement`，STRING，大小写不敏感，非法值报错 `Cannot parse ... as a semantic placement. Supported inputs are [PUSHDOWN, PULLUP, COST]`）和 `SemanticBatchingSetting`（`semantic_batching`，BOOL） | 用 `CALL` 切换，方便做对比实验 |
| Main | `src/main/db_config.cpp` | M2a、M2b | 把两个设置项注册进 `options[]` | 否则 `CALL` 找不到它们 |
| Binder | `src/include/binder/expression_visitor.h`、`src/binder/expression_visitor.cpp` | M2a | 新增 `ExpressionVisitor::isExpensive(expr)`：表达式里任何位置调用了带 `ScalarFunction::isExpensive` 标记的函数就返回 true | 复用 M1 加的标记识别"昂贵表达式"。和 Ladybug 自带的 `isRandom` 不同，它对所有表达式类型都往下递归，所以 `NOT llm(...)`、`llm(...) = 'yes'` 也能认出来 |
| Planner | `src/planner/plan/plan_join_order.cpp`（`planQueryGraphCollection`） | M2a、M2c | M2a：`PULLUP` 时，昂贵谓词不分配给任何 query graph，走"剩余谓词"路径；剩余谓词里便宜的排在前面。M2c：拆成两层，外层按设置决定每个昂贵谓词是否上拉（`COST` 时两种都规划一遍再选），内层按 `pullUpPredicates` 逐个谓词规划 | 见 3.1、5.1 |
| Planner | `src/planner/plan/plan_semantic_placement.cpp`（新增）、`src/include/planner/planner.h` | M2c | `Planner::chooseSemanticPlacement`：从两份候选计划里估计每个昂贵谓词的不同输入数、预测 semi-mask，按代价决定是否上拉 | 见 5.1–5.3 |
| Planner | `src/planner/join_order/cardinality_estimator.cpp`、`.h` | M2c | 新增 `getNumDistinctValues(expr)`，把已有的列不同值统计（NDV）开放给放置逻辑 | 例如 prompt 只读 `{{m.genre}}` 时，不同输入不会超过类型数 |
| Common | `src/include/common/constants.h` | M2c | `PlannerKnobs::EXPENSIVE_FUNCTION_INPUT_COST = 10000` | 一个不同输入的代价，单位和 join 代价相同（行） |
| Planner | `src/include/planner/planner.h`、`src/planner/plan/append_accumulate.cpp` | M2b | 新增 `Planner::appendSemanticBatchIfNecessary(expressions, plan)` | 见 4.1 |
| Planner | `src/planner/plan/append_filter.cpp`、`src/planner/plan/append_projection.cpp` | M2b、M2c | M2b：`appendFilter` 和 `appendProjection` 开头调用上面的函数。M2c：`appendFilters` 把便宜谓词排在前面；`appendFilter` 把含昂贵函数的 AND 拆成几个过滤 | 见 4.1、5.4 |
| Optimizer | `src/optimizer/filter_push_down_optimizer.cpp`（`appendFiltersStatsAware`） | M2c | 昂贵谓词排在所有便宜谓词之后，便宜谓词之间仍按选择率排序 | 见 5.4 |
| Optimizer | `src/optimizer/group_key_predicate_push_down_optimizer.cpp` | M2c | 不把昂贵谓词下推到聚合之下 | 见 5.4 |
| Function | `src/function/llm/llm_runtime.cpp`、`src/include/function/llm/llm_runtime.h` | M2c | `inFlight` 表：某个输入正在被别的线程请求时，等它的结果，不再重复请求 | 见 5.5 |
| 测试 | `test/test_files/optimizer/semantic_placement.test`（新增） | M2a、M2b、M2c | 三个 CASE：`SemanticPlacement`、`SemanticBatching`、`SemanticPlacementCost`；默认值改成 `COST` 之后，测 pushdown 的地方显式设置 `pushdown` | 见 8.2 |
| 测试 | `test/planner/semantic_placement_test.cpp`（新增）、`test/planner/CMakeLists.txt` | M2c、M2d、M2f | 10 个规划器单元测试，直接检查优化后的计划里 llm 过滤放在哪、会不会提前停止 | 见 8.3 |
| Main | `client_config.h`、`settings.h`、`settings.cpp`、`db_config.cpp` | M2d | 新设置项 `semantic_limit`（BOOL，默认 true） | 见 6.4 |
| Optimizer | `src/optimizer/limit_push_down_optimizer.cpp`、`.h`、`src/optimizer/optimizer.cpp` | M2d | 遇到昂贵谓词的 FILTER 时，把 skip + limit 告诉它（不再往下推） | 见 6.1 |
| Planner | `src/include/planner/operator/logical_filter.h` | M2d | `LogicalFilter` 新增 `limitNum`（`setLimitNum` / `getLimitNum`），EXPLAIN 里 FILTER 多一行 `stops after N rows` | 见 6.1 |
| Processor | `src/include/processor/operator/filter.h`、`src/processor/operator/filter.cpp`、`src/processor/map/map_filter.cpp` | M2d | 所有线程共享的 `FilterLimitState`；`Filter::selectUntilLimit` 按翻倍的分片判断，够了就停 | 见 6.1 |
| Planner | `src/planner/plan/plan_projection.cpp` | M2d | 有 LIMIT 时，不是排序键的昂贵投影挪到 LIMIT 之后，之前只携带它的输入 | 见 6.2 |
| Planner | `src/planner/plan/append_accumulate.cpp` | M2d | M2b 的打包判断把 ORDER BY 当作整批的来源，并可以穿过 LIMIT 和 MULTIPLICITY_REDUCER | 见 6.2 |
| Planner | `src/planner/plan/plan_single_query.cpp`、`plan_read.cpp`、`planner.h`、`plan_semantic_placement.cpp` | M2d | `QueryGraphPlanningInfo::rowLimit`：只有一个 MATCH、后面只跟着带 LIMIT 的投影时记下 skip + limit；cost 比较时顶层谓词的输入数按它封顶 | 见 6.3 |
| 测试 | `test/test_files/optimizer/semantic_limit.test`（新增） | M2d | CASE `SemanticLimit` | 见 8.4 |
| Planner | `src/planner/plan/plan_semantic_placement.cpp` | M2f | 新增 `getConnectedFraction`：从关系的度数统计（`numActiveBoundNodes`）算出节点里"至少有一条模式里的边"的比例，估计不同输入数时只在这部分节点里做均匀假设 | 见 7.1 |
| Processor | `src/include/processor/operator/filter.h`、`src/processor/operator/filter.cpp` | M2f | `FilterLimitState::beginSlice` / `endSlice`：所有线程一次只判断一片；第一片是还差的行数 × 2，之后按通过率估算再加 50%，最多是已判断总行数的 2 倍 | 见 7.2 |
| Function | `src/function/llm/llm_runtime.cpp`、`src/include/function/llm/llm_runtime.h`、`src/include/main/client_config.h` | M2f | 新增 `LlmRuntime::callBatches`：请求池，每完成一个请求就补发一个；在途请求数按 runtime（一个 llm 表达式）计，所有线程共享；`llm_threads` 默认值 16 → 64 | 见 7.3 |
| Function / Processor | `src/include/function/function.h`、`src/include/expression_evaluator/*.h`、`src/expression_evaluator/*.cpp`、`src/include/processor/operator/physical_operator.h`、`physical_operator.cpp`、`filter.cpp`、`projection.{h,cpp}`、`llm_functions.cpp`、`llm_runtime.{h,cpp}` | M2f | `FunctionBindData::getProfileCounters`、`ExpressionEvaluator::collectProfileCounters`、`PhysicalOperator::getExtraProfilerAttributes`；每个 runtime 自己的用量计数；PROFILE 里 FILTER 和 PROJECTION 多一行 `LlmUsage` | 见 7.4 |
| Planner | `src/planner/plan/plan_semantic_placement.cpp`、`src/include/planner/planner.h` | M2f | `chooseSemanticPlacement` 的估计抽成 `estimateInputCost`；有 2–4 个 llm 条件时规划每一种上拉 / 下推组合，按整个计划的代价选择，更多时逐个翻转 | 见 7.5 |
| Planner / Optimizer | `src/planner/join_order/cardinality_estimator.{h,cpp}`、`plan_join_order.cpp`、`append_filter.cpp`、`src/optimizer/filter_push_down_optimizer.cpp` | M2f | `CardinalityEstimator::getNumDistinctExpensiveInputs`（原来 `plan_semantic_placement.cpp` 里的列统计上界）和 `orderPredicatesForEvaluation`：规划器和优化器用同一个顺序排列过滤 | 见 7.6 |
| 脚本 | `scripts/llm/eval_m2f.py`（新增） | M2f | 评估脚本：按配置运行查询（SemanticMovies 的 S*、LDBC 的 L*），记录用量、耗时、放置位置，对照标准答案 | 见 [llm_m2f_evaluation.md](llm_m2f_evaluation.md) |
| 脚本 | `scripts/llm/load_openflights.py`、`scripts/llm/eval_vangogh.py`（新增） | M2f | 把 OpenFlights 转成航线图；梵高航线的两种写法（直接、物化）的实验 | 见评估报告第 12 节 |
| 文档 | `docs/llm_semantic_operators.md`、本文、`docs/llm_m2f_evaluation.md`（新增）、`docs/llm_roadmap.md`、`docs/llm_m1_reproduction.md`、`docs/llm_m1_changes.md` | — | 设置项说明、改动记录、M2f 评估报告、重新编号后的阶段规划（2026-10-01 取消了原来的 M4）、M1 文档加编号说明 | |
| 其他 | `ladybug/.gitignore` | — | 忽略 `/dataset/` | 回归测试需要的测试数据从 `https://github.com/ladybugdb/dataset` 下载到 `ladybug/dataset`（约 435 MB），不提交进 francis |

## 3. M2a：放置

### 3.1 怎么实现
- **挂载点**：`planQueryGraphCollection` 先把每个 WHERE 谓词分配给能计算它的 query graph，分配到的谓词在 join order 枚举时尽早挂上（M1 的"永远下推"就发生在这里，`plan_join_order.cpp` 的 `planNodeScan`）。没分配到的谓词在最后统一 `appendFilter`。所以只要在分配时跳过昂贵谓词，它就自然落到所有 join 之后，join order 枚举本身不用改。
- **不会被 optimizer 推回去**：`FilterPushDownOptimizer` 只会把过滤推过 FILTER、CROSS_PRODUCT、扫描；遇到 HASH_JOIN、EXTEND、ACCUMULATE 等算子就停在它们上面（`filter_push_down_optimizer.cpp` 的 `visitOperator` 默认分支）。
- **OPTIONAL MATCH 语义不变**：可选部分由它自己的 `planQueryGraphCollection` 规划，被 pullup 的谓词挂在可选子计划的末尾、左外连接之前。
- **便宜谓词不受影响**：只有 `isExpensive` 为 true 的谓词会被跳过，同一个节点上的其他条件仍然贴在扫描上；剩余谓词里便宜的先执行（`std::stable_partition`）。

### 3.2 M2a 单独的实测（`semantic_batching` 还不存在时）
外键侧，The Big Sleep 的负面评论：
| 组合 | 调用次数 | 输入行数 | prompt token | 执行时间 |
|---|---|---|---|---|
| pushdown + semi-mask 开（M1 默认） | 1 | 6 | 297 | 1.0 秒 |
| pushdown + semi-mask 关 | **5,246** | **83,706** | 3,725,360 | 73 秒 |
| pullup + semi-mask 开 | 6 | 6 | 882 | 4.8 秒 |
| pullup + semi-mask 关 | 6 | 6 | 882 | 14.6 秒* |

主键侧，Roger Ebert 评过的 808 部电影里哪些是犯罪片（semi-mask 开）：
| 组合 | 调用次数 | 执行时间 | 返回片数 |
|---|---|---|---|
| pushdown | 52 | 5.6 秒 | 311 |
| pullup | **808** | **269 秒** | 352 |

\* 测量时回归测试在后台并行运行，CPU 负载较高。

**发现**：没有 semi-mask 时 pullup 效果巨大（5,246 次 → 6 次）；但 pullup 之后的行是 flat 的，一行一次请求，只要 semi-mask 生效，pullup 反而更差。原因是 hash join 的 probe 侧在 join 之前要 FLATTEN，join 之后每个向量只有一行，`selectLlmCall` 每次只拿到一行。这就是 M2b 要解决的问题。

## 4. M2b：跨向量批处理

### 4.1 怎么实现
`Planner::appendSemanticBatchIfNecessary`（`append_accumulate.cpp`）在过滤和投影之前检查：如果某个表达式是昂贵的（`isExpensive`），而且它的输入**不是直接来自节点扫描**，就先插入一个 `ACCUMULATE`：
1. `ACCUMULATE` 先把所有组展平，再把行存进 factorized table（物理计划里是 `RESULT_COLLECTOR`）；
2. 存进去的列都是 flat 的，所以读回来时（物理计划里是 `TABLE_FUNCTION_CALL`，即 `READ_FTABLE`）每个 morsel 最多 2,048 行，而且都在同一个非 flat 组里（`map_accumulate.cpp`：`maxMorselSize = table->hasUnflatCol() ? 1 : DEFAULT_VECTOR_CAPACITY`；`sink_util.cpp` 的 `mergeSchema`）；
3. 后面的 FILTER 或 PROJECTION 每次拿到一整批，`selectLlmCall` / `execLlmCall` 就能按 `llm_batch_size` 打包。

"直接来自节点扫描"的判断：从计划最后一个算子往下，只跳过 FILTER 和 PROJECTION，碰到 `SCAN_NODE_TABLE` 或已有的 `ACCUMULATE` 就认为输入已经是整批的；另外，如果表达式依赖的所有组都是 flat 的，也要打包。

**为什么不直接看 schema 里的组是不是 flat**：最初的版本只在"表达式依赖的所有组都是 flat"时打包，测试时发现漏掉了一种情况：hash join 输出里来自 build 侧的列，在 planner 的 schema 里是非 flat 组（因为一般情况下一个 key 可以匹配多行），但 join key 是唯一的节点 id 时，每次只匹配一行，执行时仍然一行一次调用。多插一个 `ACCUMULATE` 的代价只是把到达这里的行存一遍，和 LLM 调用相比可以忽略；漏插的代价是逐行调用，所以规则偏向"多插"。

### 4.2 覆盖的情况
| 情况 | 例子 | 打包前 | 打包后 |
|---|---|---|---|
| pullup 挪上去的过滤 | Big Sleep、Roger Ebert | 一行一次 | 一批一次 |
| 引用两个变量的谓词（pushdown 下也只能放在 join 之后） | `llm('... {{r.text}} ... {{m.title}} ...')` | 一行一次 | 一批一次 |
| join 之后的 `RETURN llm(...)` | M1 复现文档第 6a 步 | 9 行 9 次 | 1 次 |
| 直接在节点扫描上的过滤（M1 默认） | `MATCH (r:Review) WHERE llm(...)` | 本来就是整批 | 不变，不插入 `ACCUMULATE` |

`EXPLAIN` 里可以看到插入的算子，例如 pullup 的 Big Sleep 查询：`HASH_JOIN_PROBE → PROJECTION → RESULT_COLLECTOR → TABLE_FUNCTION_CALL → FILTER(_LLM_CALL)`。

### 4.3 M2b 的实测（Gemini 2.5 Flash）
| 查询 | 不打包 | 打包 |
|---|---|---|
| Big Sleep，pullup，semi-mask 开 | 6 次、4.8 秒 | **1 次、1.0 秒** |
| Big Sleep，pullup，semi-mask 关 | 6 次、14.6 秒 | **1 次、1.1 秒** |
| Roger Ebert × 犯罪片，pullup | 808 次、269 秒 | **51 次、7.2 秒**（pushdown 为 52 次、3.7–5.6 秒） |
| Titanic，join 之后 `RETURN llm(...)`（9 行） | 9 次、6.3 秒 | **1 次、1.1 秒** |
| Big Sleep，pushdown，semi-mask 开（M1 默认） | 1 次 | 1 次（计划不变） |

所有组合返回的结果都相同，只有 Roger Ebert 的例子例外：pushdown 和 pullup 的批组成不同，两次运行分别返回 311/312 部和 321/314 部。同一个设置多次运行也有差异，说明即使 temperature 为 0，模型的回答也不是完全确定的。

## 5. M2c：按代价自动放置

### 5.1 两个候选，按代价选
`semantic_placement = cost`（新默认值）时，`planQueryGraphCollection` 对含昂贵谓词的 MATCH 规划两遍：一遍所有昂贵谓词都 pushdown，一遍都 pullup。两遍用的都是原来的动态规划（DP），join order 枚举不变。然后 `chooseSemanticPlacement`（`plan_semantic_placement.cpp`）对每个昂贵谓词单独决定：

> 上拉 ⇔ （pushdown 的不同输入数 − pullup 的不同输入数）× 10,000 ＞ pullup 计划比 pushdown 计划多出来的 join 代价

- 代价按**不同输入数**算，而不是按行数，因为 runtime 会去重。10,000 是一个不同输入的代价（`PlannerKnobs::EXPENSIVE_FUNCTION_INPUT_COST`），单位和 join 代价一样是"行"：即使打包、并发，一次模型调用平摊到每个输入也要毫秒级，相当于处理几万行数据。
- 右边是 pullup 付出的代价：谓词不再帮 join 缩小输入。两种放法的不同输入数相等时（比如 join 不删行），这一项让 pushdown 胜出。
- 选出来的放法和两份候选之一相同时，直接用那份计划；几个昂贵谓词选择不同时，按选择再规划一遍。

**为什么不放进 DP 内部**：DP 里过滤的代价是 0，而 semi-mask 是 optimizer 在 DP 之后才决定的。在 DP 外比较两份完整计划，既不用改 join order 枚举，又能从计划形状预测 semi-mask（5.3）。

### 5.2 估计不同输入数
对每个昂贵谓词，在两份计划里分别找到它的 FILTER，读输入的估计行数：
- **pushdown**：谓词贴在节点扫描上时，每行都是不同的节点，不同输入数 = 扫描经过便宜过滤之后的行数。如果预测 semi-mask 会缩小这个扫描（5.3），再乘以"另一侧的不同节点数 / 表的节点数"。
- **pullup**：join 之后的行都来自扫描出来的行，所以不会超过 pushdown 的数。另外 join 可能让同一个节点重复出现：
  - 从这个节点出发，每一跳都最多通向一个邻居（关系统计里的 `boundKeysUnique`，例如一条评论只属于一部电影）：节点不会重复，不同输入数 = 到达的行数；
  - 否则（例如一部电影有很多评论）：按均匀抽样估计，N 行从 D 个节点里抽，不同的约有 D·(1 − (1 − 1/D)^N) 个。
- **列统计上界**：不同输入数不超过 prompt 读取的各属性不同值个数的乘积，例如 prompt 只读 `{{m.genre}}` 时不超过类型数。
- **关掉 `semantic_batching` 时**：不直接来自节点扫描的行一行一个请求，这样的谓词每个输入按一整个请求（`llm_batch_size` 个输入）计算。

### 5.3 预测 semi-mask
pushdown 便宜不便宜，取决于 semi-mask（见 M1 复现文档第 5 步）。`getSemiMaskSourceRows` 在 pushdown 计划里，从谓词所在的扫描往上找以这个节点为 join key 的 HASH_JOIN，再按 `HashJoinSIPOptimizer` 的规则判断：
- 扫描在 probe 侧：inner join，并且 build 侧有过滤或 probe 侧超过 build 侧 5 倍时，build 侧会缩小这个扫描（build-to-probe）；
- 扫描在 build 侧：只有 build-to-probe 不成立、probe 侧有过滤或 extend、并且 probe 侧比 build 侧小时，probe 侧才会缩小它（probe-to-build）。

`enable_semi_mask=false` 时不做预测。两种情况在 SemanticMovies 上都会遇到：
- "Big Sleep 的负面评论"和"Roger Ebert 评过的犯罪片"：DP 把带 llm 的扫描放在 probe 侧，semi-mask 生效，cost 保留 pushdown；
- "含 masterpiece 的评论对应的电影是不是犯罪片"：DP 把电影扫描放在 build 侧（另一侧 extend 出来的结果做 build 代价更高），semi-mask 反过来去缩小那个 extend，pushdown 要判断全部 4,999 部电影，于是 cost 改成 pullup。

### 5.4 三条和设置无关的规则
| 规则 | 文件 | 修改前的问题 | 例子 |
|---|---|---|---|
| 同一位置的多个过滤，昂贵的排在所有便宜的之后 | `append_filter.cpp`（`appendFilters`）、`filter_push_down_optimizer.cpp`（`appendFiltersStatsAware`） | optimizer 按估计的选择率排序，`llm(...) = true` 被当成等值比较，估成 1%，排在 `CONTAINS`（10%）前面 | `WHERE llm(...) = true AND r.text CONTAINS 'masterpiece'` |
| 含昂贵函数的 AND 拆成几个过滤 | `append_filter.cpp`（`appendFilter`） | `WITH ... WHERE` 的整个条件是一个表达式；向量化执行的 AND 对两边都整列求值，便宜的一边起不到提前删行的作用 | `WITH m, count(*) AS n WHERE n >= 50 AND llm(...)` |
| 昂贵谓词不下推到聚合之下 | `group_key_predicate_push_down_optimizer.cpp` | 只读分组键的谓词会被推到聚合之前：每行算一次，而且跑在 `n >= 50` 这类过滤之前 | `WITH m.plot AS plot, count(*) AS n WHERE llm(... {{plot}} ...)` |

第三条在默认设置下很少触发：M2b 打包时插入的 ACCUMULATE 隔在过滤和聚合之间，优化器本来就推不过去，只有 `semantic_batching=false` 时才会发生。

### 5.5 runtime：正在请求中的输入只问一次
M2b 之后，pullup 的行按每批最多 2,048 行分给不同线程。同一个节点（比如一部被多位影评人评过的电影）可能同时出现在两批里，两个线程在缓存里都找不到，于是各发一次请求。现在 `LlmRuntime` 维护一个 `inFlight` 表：线程先登记自己要请求的输入；如果某个输入已经有别的线程在请求，就在发完自己的请求之后等那个结果。先发自己的、再等别人的，所以两个线程不会互相等死。请求失败时，等待的线程收到同样的异常。

### 5.6 实测（Gemini 2.5 Flash，SemanticMovies）
**放置**（调用次数、到达谓词的行数/不同输入数、执行时间）：
| 查询 | semi-mask | pushdown | pullup | **cost 的选择** |
|---|---|---|---|---|
| Big Sleep 的负面评论（外键侧） | 开 | 1 次 | 1 次 | **pushdown**：1 次、6 行、0.9 秒 |
| 同上 | 关 | 5,246 次、73 秒（M2a 实测） | 1 次 | **pullup**：1 次、6 行、1.0 秒 |
| Roger Ebert 评过的犯罪片（主键侧） | 开 | 52 次 | 51 次 | **pushdown**：52 次、808 行、3.9 秒 |
| 同上 | 关 | 未测 | 51 次 | **pullup**：51 次、809 行/808 个、7.2 秒 |
| 含 "masterpiece" 的评论对应的电影是不是犯罪片 | 开 | 313 次、4,999 行、35.3 秒、69.8 万 prompt token | 13 次、366 行/205 个、1.7 秒 | **pullup**：13 次、2.0 秒、3.1 万 prompt token |

最后一行是 cost 真正带来收益的例子：semi-mask 开着，pushdown 仍然要判断全部电影；cost 自动改成 pullup，调用次数少 24 倍，token 少 22 倍，耗时从 35 秒降到 2 秒。前四行 cost 都选中了已知较好的那一种。

**三条规则**（5.4）：
| 查询 | 修改前 | 修改后 |
|---|---|---|
| `MATCH (r:Review) WHERE llm(...) = true AND r.text CONTAINS 'masterpiece'` | 模型先看全部评论（83,706 条有文本，规模同 M2a 里 pushdown + semi-mask 关：约 5,246 次、73 秒） | 45 次、366 行、10.1 秒 |
| 评论数 ≥ 50 的电影里哪些是犯罪片（`WITH m, count(*) AS n WHERE n >= 50 AND llm(...)`） | 190 次、3,039 行、14.7 秒、41.6 万 prompt token | 35 次、551 行、6.2 秒、8.2 万 prompt token |

"修改前"一列：第二行用 `WHERE (n >= 50 AND llm(...)) = true` 复现（外面套一层比较，AND 就不会被拆开）；第一行没有单独运行，依据是计划：修改前 optimizer 先放估计行数最少的过滤，`llm(...) = true` 估为 912 行，`CONTAINS` 估为 9,125 行。

**runtime 去重**（5.5）：pullup 下，评论最多的 4 位影评人评过的电影是不是犯罪片。3,627 行，1,845 部不同的电影，读出来是两批，由两个线程并行判断。
| | 发送的输入 | 调用次数 | prompt token | 执行时间（每次运行） |
|---|---|---|---|---|
| 关掉 `inFlight`（临时编译的对照版本） | 2,093 / 2,079 | 132 / 131 | 28.2 万 / 27.9 万 | 16.7 / 8.2 秒 |
| 打开 | **1,845**（4 次运行都正好等于不同电影数） | 116–117 | 24.5 万 | 92.2 / 29.3 / 8.1 / 6.4 秒 |

执行时间主要取决于 OpenRouter 的延迟：一波请求要等最慢的那个返回，偶尔会有一个请求卡住几十秒。

**答案的差异**：同一个计划跑两次，返回的电影集合也不完全相同。masterpiece 那个查询，pullup 和 cost 用的是同一个计划，两次结果的 Jaccard 相似度是 0.79；pushdown 和 pullup 之间是 0.74。所以放置方式对答案的影响，和模型本身的不确定性（以及批的组成）在同一个量级。

### 5.7 和原计划的差别、局限
- **没有把候选放进 DP 内部**：原计划是让 DP 在每个子计划上考虑两种放法，实际是在 DP 外比较两份完整计划，原因见 5.1。代价是：如果 DP 选出的 pushdown 计划恰好用不上 semi-mask（5.3 的第三个例子），不会再去找能让 semi-mask 生效的其他 join 顺序，而是直接 pullup。按去重后的输入数，这两种做法一样。
- **没有强制 semi-mask**：原计划想在主键侧强制使用 semi-mask。有了 pullup 和去重之后，cost 选 pullup 得到的调用次数和"强制 semi-mask 的 pushdown"相同，所以不需要改 optimizer 的 SIP 规则（那会影响所有查询）。
- **选择率仍是常数**：语义谓词的选择率仍按 0.1 估（等值比较按 0.01）。它只影响谓词之后的 join 代价，不影响不同输入数的估计。
- **多重性规则的用法变了**：原计划用它构造决策树；现在用它判断 join 之后节点会不会重复，用来估计 pullup 的不同输入数。
- **相关性**：输入集中在少数节点上时，均匀抽样的假设会高估 pullup 的不同输入数，结果偏向 pushdown（也就是 M1 的行为）。
- **pullup 的并发度**：打包之后，一批 2,048 行由一个线程处理，同时最多发 `llm_threads` 个请求；pushdown 的扫描则分散在所有线程上。所以同样的调用次数，pullup 可能更慢（Roger Ebert 的例子：3.9 秒对 7.2 秒）。可以把打包后的批再切小，分给更多线程，留到 M2e/M2f 评估。（M2f 已解决：请求池和每个 llm 表达式共享的并发上限，见 7.3。）

## 6. M2d：LIMIT 提前停止和投影位置

### 6.1 语义过滤遇到 LIMIT 时提前停止
**问题**：Limit 算子按向量计数，而过滤一次判断一整个向量（最多 2,048 行）。10 个线程各拿一个向量同时开始，`WHERE llm(...) RETURN ... LIMIT 10` 也要判断约 2 万行。

**做法**：
- **优化器**：`LimitPushDownOptimizer` 原本把行数上限推给表函数、DISTINCT 等算子，遇到 FILTER 就停：过滤会删行，不能给它下面的算子定上限。现在遇到昂贵谓词的 FILTER 时，告诉它"skip + limit 行通过之后可以停"（`LogicalFilter::setLimitNum`），然后照旧停止下推。前提是从 LIMIT 到这个 FILTER 之间只有不删行的算子（PROJECTION、MULTIPLICITY_REDUCER、ACCUMULATE），所以每一行通过过滤的行到了 LIMIT 至少还是一行。
- **执行**：物理 Filter 多了一个所有线程共享的 `FilterLimitState`（需要的行数、已经通过的行数，每次执行开始时清零）。有它时不再一次判断整个向量，而是先判断 max(2 × 还差的行数, `llm_batch_size`) 行，不够再判断两倍大的下一片，以此类推；所有线程合计通过的行数够了就停，向量里剩下的行直接丢掉（LIMIT 本来也不会用到），这个线程也不再从下面取新的向量。
- `EXPLAIN`（逻辑和物理计划）里，这样的 FILTER 方框多一行 `stops after N rows`。

### 6.2 LLM 投影挪到 ORDER BY / LIMIT 之后
**问题**：`RETURN m.title, llm(...) AS s ORDER BY m.title LIMIT 5`：投影在排序之前，对全部 4,999 部电影调用模型，排序后只留 5 行。没有 ORDER BY 时也一样：投影在 LIMIT 之前，每个线程先对自己的整个向量调用。

**做法**（`plan_projection.cpp`）：
- 有 LIMIT、没有 DISTINCT 时，投影列表里调用昂贵函数、又不是排序键（也不是排序键的一部分）或分组键的表达式，改到 LIMIT 之后计算。排序之前只携带它的输入：每条路径上第一个便宜的子表达式（例如 `m.plot`），或者已经算好的分组键。
- **`llm_agg` 也适用**：它被改写成 `_LLM_AGG_CALL(..., COLLECT(r.text))`。COLLECT 在聚合里照常计算，调用模型的部分挪到 LIMIT 之后，只总结留下的那几组。
- **排序后的结果仍然整批**：ORDER BY 读回结果时每个向量最多 2,048 行，所以 M2b 的打包判断把 ORDER BY 当作整批数据的来源，并且可以穿过 LIMIT 和 MULTIPLICITY_REDUCER，不会多插 ACCUMULATE。TopK 的扫描是单线程的，排序不会被打乱。
- 计划形状是 `PROJECTION(llm) → LIMIT → MULTIPLICITY_REDUCER → PROJECTION → ORDER_BY`，TopK 优化器照常把 ORDER BY 和 LIMIT 合并成 TOP_K。

### 6.3 cost 模式考虑 LIMIT
**问题**：`MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE llm(... {{r.text}} ...) RETURN r.id, m.title LIMIT 10`：join 不删行，两种放法的不同输入数相同，M2c 会选 pushdown；但 pushdown 的谓词在 join 下面，用不上 6.1 的提前停止。

**做法**：一个 query part 只有一个 MATCH，后面只跟着带 LIMIT 的 RETURN/WITH（没有 ORDER BY、DISTINCT、聚合）时，planner 把 skip + limit 记在 `QueryGraphPlanningInfo::rowLimit`。cost 比较时，挂在候选计划最顶上的谓词（之后正好是 LIMIT）的输入数按 2 × limit / 选择率（0.1）封顶。于是上面的查询选 pullup，过滤会提前停止。

### 6.4 开关
`semantic_limit`（BOOL，默认 true）：关掉后 6.1–6.3 都不生效，复现 M2c 的行为，用于对比实验。

### 6.5 实测（Gemini 2.5 Flash，SemanticMovies）
| 查询 | 开：`semantic_limit=true`（默认，M2d） | 关：`semantic_limit=false`（M2d 之前的行为） |
|---|---|---|
| `MATCH (r:Review) WHERE llm(... negative ...) RETURN r.id LIMIT 1` | 10 次、137 行、2.5 秒 | — |
| 同上，`LIMIT 10` | **52 次、210 行、13.0 秒**、1.3 万 prompt token | 1,918 次、20,652 行、114 秒、98.9 万 prompt token |
| 同上，`LIMIT 100` | 196 次、2,251 行、20.3 秒 | — |
| `MATCH (m:Movie) RETURN m.title, llm('summarize the plot {{m.plot}} ...') ORDER BY m.title LIMIT 5` | **1 次、5 行、2.0 秒** | 459 次、4,999 行、145 秒、71.5 万 prompt + 26.1 万 completion token |
| `MATCH (r)-[:REVIEWS]->(m) WHERE llm(... {{r.text}} ...) RETURN m.title, r.id LIMIT 10` | cost 选 pullup：**37 次、217 行、16.4 秒** | pushdown：1,722 次、18,795 行、102 秒 |
| `RETURN m.title, llm_agg(r.text, ..., 'summarize what the critics think ...') ORDER BY m.title LIMIT 3` | **1 次、3 组、1.5 秒**、356 prompt token | 341 次、2,943 组、410 秒、243 万 prompt token |

- 关掉时，"LIMIT 10" 也要判断约 2 万行：10 个线程各自先判断完整个向量（10 × 2,048），LIMIT 才停下来。这个数和 k 基本无关，所以只跑了 k = 10。
- **结果质量**：按 `sentiment_gt` 核对返回的评论，LIMIT 1 是 1/1 条负面，LIMIT 10 是 10/10（关掉时 9/10），LIMIT 100 是 84/100，join 的例子 10/10（关掉时 8/10），和 M1 测出的约 0.91 的准确率一致。
- 调用次数比"行数 / 16"多：每一片的行数不一定是 16 的倍数（例如一片 20 行要发 16 + 4 两次请求），另外模型漏答的行会被逐行重试（M1 就有的机制）。
- 调用次数随 k 增长（10 → 52 → 196 次），而不是固定判断整个向量，这对应 iPDB 图 9 的现象。

### 6.6 局限
- 只有 LIMIT 和过滤之间没有会删行的算子时才生效。ORDER BY（要先排完）、聚合、DISTINCT、join（pushdown 时谓词在 join 下面）都会挡住。只有一个 MATCH 的查询里，cost 模式会尽量把谓词上拉到 LIMIT 正下方。
- 现有的 LIMIT 下推优化器从计划顶上往下找 LIMIT，中间只能隔着投影一类不改变行数的算子。`WITH ... LIMIT` 后面如果还有 MATCH 或聚合，就找不到这个 LIMIT，过滤不会提前停止；不过 6.2 的投影挪动仍然生效。cost 模式也只在只有一个 query part（`MATCH ... RETURN ... LIMIT`）时考虑 LIMIT。
- **多线程同时开始时会多判断一些行**：每个线程的第一片都按"还差的行数"计算，10 个线程同时开始，第一波最多判断 10 × 2k 行（LIMIT 100 时到达 2,251 行）。可以按正在工作的线程数分摊，或者把正在判断的行也算进去，留到 M2f 评估。（M2f 已解决：所有线程一次只判断一片，见 7.2。）
- 第一片至少 `llm_batch_size` 行，所以 LIMIT 1 也会判断 16 行（10 个线程同时开始时最多 160 行）。行数少了会多几轮往返，这是 token 和延迟之间的取舍。

## 7. M2f：评估中做的改进
M2f 是评估阶段（[llm_m2f_evaluation.md](llm_m2f_evaluation.md)）。评估中发现了下面几个问题，就地修复了。每一项的效果都按"修复前后交替运行"测过，数字见评估报告第 7 节。

### 7.1 cost 只数有边的节点
`chooseSemanticPlacement` 估计 pullup 的不同输入数时，假设 join 之后的行均匀地落在扫描出来的节点上。新增的 `getConnectedFraction` 先看模式里连到这个节点的每一条关系：用度数统计里"至少有一条这种边的节点数"（`PlannerRelDirectionStats::numActiveBoundNodes`，ANALYZE 统计里来自 CSR 的度数）除以节点总数，取各条关系里最小的比例。然后只在这部分节点里做均匀假设。同样的比例也用在 semi-mask 的估计里（mask 只会保留有边的节点）。只有 schema 统计、没有度数时，比例按 1 算，也就是原来的行为。

例子：`(r:Review)-[:REVIEWS]->(m:Movie)` 里，只有 3,038 / 4,999 部电影有评论。原来的估计认为 91,258 条评论会覆盖几乎全部 4,999 部电影；现在知道最多 3,038 部，于是 S5 改选 pullup。

新增规划器测试 `CostCountsOnlyConnectedNodes`：合成图里再加 101 部没有评论的电影（共 600 部，其中 499 部有评论）。断言 cost 选 pullup、只发 499 个输入；强制 pushdown 是 600 个。临时去掉这项修复时，这个测试会失败。

### 7.2 LIMIT：一次只判断一片
M2d 里每个线程各自切片，多个线程同时开始时第一波就判断了很多行。现在 `FilterLimitState` 里多了一个"正在判断的片"：
- `beginSlice`：等到没有别的线程在判断，再决定这一片的大小。第一片是还差的行数 × 2；之后按已判断行的通过率估算还需要多少行，再加 50%；还没有行通过时取已判断总行数的 2 倍。无论哪种情况，都不超过已判断总行数的 2 倍，最少 `llm_batch_size` 行。够了就返回 0。
- `endSlice`：记下判断了多少行、通过了多少行，唤醒等待的线程。

一片里的请求仍然在 runtime 里并发发出，所以排队判断不会让并发度掉到 1。输入是 flat 的（一个向量一行）时不排队，保持原来的做法，否则会变成一次只问一行。

"不超过已判断总行数的 2 倍"这个上限是第二版加的。第一版只按通过率估算，在 join 之后（同一部电影的评论排在一起）和稀有谓词上会因为样本太小而切得太大（评估报告 7.2 节）。

### 7.3 请求池和共享的并发上限
`LlmRuntime::resolve` 原来按波发请求：一波 `llm_threads` 个，全部返回才发下一波。新增的 `callBatches` 改成请求池：
- 起 min(批数, 上限) 个工作线程，每个线程完成一个请求就取下一批，不再等整波；
- 每个请求先要拿到 runtime 的一个名额（互斥量 + 条件变量计数）。名额按 runtime 计，也就是一个 llm 表达式在所有线程上的在途请求数不超过 `llm_threads`；
- 一个请求失败时，其他工作线程不再取新批，等它们结束后把第一个异常抛出去。原来的 `inFlight` 等待者也会收到同样的异常。

`llm_threads` 的含义因此从"每次调用的并发数"变成了"每个 llm 表达式的并发数"，默认值从 16 改为 64（评估报告 6.2 节：到 64 为止耗时几乎按比例下降）。不会死锁：线程等别人"正在问"的答案（M2c 的 `inFlight`）是在自己的请求全部结束、名额都已释放之后。

### 7.4 PROFILE 里的 LLM 用量
- **函数报告计数**：`FunctionBindData` 新增虚函数 `getProfileCounters()`，返回按显示顺序排列的（名字, 数值）。`LlmCallBindData` 返回它的 runtime 的计数：calls、input_rows、rows_sent、failed_rows、prompt_tokens、completion_tokens、wait_ms。
- **runtime 自己计数**：每个 `LlmRuntime` 有自己的 `LlmUsageStats`，和进程级的 `llm_usage()` 计数同时累加。另外记录线程在 `resolve` 里等待模型的时间（各线程相加）。
- **表达式汇总**：`ExpressionEvaluator::collectProfileCounters` 遍历表达式树，把同名计数相加。函数求值器加上自己 bindData 的计数。
- **算子显示**：`PhysicalOperator` 新增虚函数 `getExtraProfilerAttributes()`，由 `getProfilerKeyValAttributes` 合并进 PROFILE 的属性。FILTER 和 PROJECTION 用共用的 `getLlmUsageAttribute` 输出一行 `LlmUsage: calls=..., ...`。合成一行是因为 PROFILE 的属性存在无序的 map 里，分成几行顺序会乱。

所有线程上的求值器副本共享同一个 runtime，所以 PROFILE 打印的原始算子能看到全部线程的用量。

### 7.5 多个 llm 条件：比较所有放置组合
原来的规则逐个判断每个 llm 条件该不该上拉，判断时用的是"全部下推"和"全部上拉"两个极端计划。有多个条件时，最好的计划可能是混合的。例如"负面评论，并且所评的电影是恐怖片"：电影条件贴在扫描上能先缩小 join，评论条件放到 join 之后就只需要判断恐怖片的评论。但原来的规则是在"全部上拉"的计划里评估评论条件，那里电影条件也被拉上去了，于是评论看起来要判断全部 8 万多条。

现在 `chooseSemanticPlacement` 分两步：
- **估计**抽成了 `estimateInputCost`：给定一个计划里某个条件所在的位置，和它在"全部下推"计划里的位置，算出它要发给模型的不同输入数 × 单价。只有一个条件时，判断和原来完全一样。
- **搜索**：有 2–4 个条件时，把每一种上拉 / 下推组合都规划成完整计划（最多 16 个，每个毫秒级），比较"join 代价 + 各条件的输入代价"，选最小的；超过 4 个时，从三个起点（全部下推、全部上拉、原规则的结果）中最便宜的出发，逐个翻转，直到不再变好。

新增规划器测试 `CostMixesPlacementsOfSeveralPredicates`：合成图上同时有评论条件和电影条件时，电影条件应该在扫描上、评论条件应该在 join 之后。把穷举关掉（`MAX_EXHAUSTIVE = 0`）时，这个测试会失败。

### 7.6 规划器和优化器用同一个先后顺序
同一个位置上有多个 llm 过滤时，它们的先后顺序也影响代价：先执行能删掉更多行、或者不同输入更少的那个更好。原来规划器按 WHERE 里的顺序排它们，优化器（`appendFiltersStatsAware`）之后又按估计的行数重新排序；两个 llm 条件的估计行数相同（选择率都是 0.1），顺序就取决于它们在谓词集合里的位置，结果和规划器相反。7.5 的搜索估计的是规划器的顺序，执行的却是优化器的顺序，于是会选错计划。

现在两边都调用 `CardinalityEstimator::orderPredicatesForEvaluation`：
- 便宜条件在前，保持原来的相对顺序；
- llm 条件之间，不同输入少的在前（`getNumDistinctExpensiveInputs`：函数参数列的不同值个数的乘积，比如电影剧情约 4,500 种，评论文本 8 万多种）；
- 最后按表达式的唯一名字定序，保证两边结果一样。

优化器只在便宜条件之间按估计行数挑选，llm 条件保持这个顺序。用 mock 在评估的全部 25 个查询上对比过：只有带两个 llm 条件的 S14 计划变了，其余都不变。

## 8. 验证

### 8.1 完整回归测试
- 下载 `dataset` 之前（M1 时）：2,845 个中 1,182 个因缺数据失败。
- 下载 `dataset` 之后、M2 之前（基线）：**2,845 个中 2,844 个通过**，唯一失败的是 `dictionary_bug~orb383_relationship_projection_obfuscated.AnonymousParquetDeleteReload`（parquet 删除后重新加载，期望 1 行、实际 0 行，和 LLM 无关）。另有 258 个是 Ladybug 自己标为 Disabled 的测试。
- M2a 之后：2,846 个中 2,845 个通过，唯一失败的仍是上面那个 parquet 测试。
- M2b 之后：**2,847 个中 2,846 个通过**（多出的 2 个是新增的两个 CASE），唯一失败的仍是上面那个 parquet 测试。
- M2c 之后：**2,855 个中 2,854 个通过**（多出的 8 个是 7 个规划器单元测试和 1 个新 CASE），唯一失败的仍是上面那个 parquet 测试。
- M2d 之后：**2,857 个中 2,856 个通过**（多出的 2 个是规划器测试 `CostStopsEarlyUnderLimit` 和 CASE `SemanticLimit`），唯一失败的仍是上面那个 parquet 测试。
- M2f 第一部分的改进（7.1–7.4）之后：**2,858 个中 2,857 个通过**（多出的 1 个是规划器测试 `CostCountsOnlyConnectedNodes`），唯一失败的仍是上面那个 parquet 测试。
- M2f 第二部分的改进（7.5、7.6）之后：**2,859 个中 2,858 个通过**（多出的 1 个是规划器测试 `CostMixesPlacementsOfSeveralPredicates`），唯一失败的仍是上面那个 parquet 测试。

### 8.2 `semantic_placement.test`（mock 模型，不联网）
小图：2 部电影、6 条评论（1 条没有文本）。M2c 把默认值改成 `cost` 之后，前两个 CASE 里测 pushdown 的地方都显式写了 `CALL semantic_placement='pushdown'`。

`SemanticPlacement`（关掉 semi-mask，用 `llm_usage().input_rows` 看有多少行到达谓词）：
| 情况 | pushdown | pullup |
|---|---|---|
| Titanic 的负面评论 | 5 行 | **2 行** |
| `NOT llm(...)`，Heat | 5 行 | **3 行** |
| `r.id > 2 AND llm(...)` | — | 3 行（`r.id > 2` 仍在扫描上） |
| OPTIONAL MATCH | 结果相同，包括没有负面评论的电影保留一行 NULL | 同左 |

`SemanticBatching`（看 `llm_usage().calls`）：
| 情况 | 结果 |
|---|---|
| 两个变量的谓词，`semantic_batching=false` | 5 行 5 次 |
| 两个变量的谓词，`semantic_batching=true` | 5 行 **1 次** |
| pullup 的 Heat 查询 | 3 行 1 次 |
| join 之后的 `RETURN llm(...)` | 3 行 1 次，结果正确（包括 NULL） |
| `EXISTS { ... WHERE llm(...) }` | pushdown 和 pullup 结果相同 |

`SemanticPlacementCost`（M2c，默认设置，看 `llm_usage().input_rows`）：
| 情况 | 修改前 | 修改后 |
|---|---|---|
| Titanic 的负面评论，关掉 semi-mask | 5 行（pushdown） | **2 行**（cost 选了 pullup） |
| `llm(...) = true AND r.text STARTS WITH 'T'`（单个节点） | 5 行（llm 先算） | **2 行**（`STARTS WITH` 先算） |
| `WITH m, count(*) AS n WHERE n > 2 AND llm(...) = false` | 2 个分组（AND 两边一起算） | **1 个分组**（`n > 2` 先删掉 Titanic） |

另外验证了两个设置项的默认值（`semantic_placement` 现在是 `COST`）和非法值的报错信息。M1 的 `llm.test` 不用改，仍然通过。

### 8.3 `test/planner/semantic_placement_test.cpp`（规划器单元测试，mock 模型）
e2e 测试只能比较结果，看不出谓词放在哪里，所以另写了 C++ 测试，用 `TestRunner::getLogicalPlan` 拿到优化后的逻辑计划，检查 llm 过滤的输入里有没有 join。数据是合成的：499 部电影、5,000 条评论（每部电影约 10 条），50 位影评人各写 100 条、分别评了 100 部不同的电影。
| 测试 | 检查什么 |
|---|---|
| `FixedPlacements` | `pushdown` 放在扫描上，`pullup` 放在 join 之后 |
| `CostKeepsPushdownWhenTheSemiMaskNarrowsTheScan` | 一部电影的评论：带 llm 的评论扫描在 probe 侧，semi-mask 生效，cost 保留 pushdown，只有 11 行到达谓词 |
| `CostPullsUpWhenTheScanIsNotNarrowed` | 一位影评人评过的电影：pushdown 要判断 499 部电影（电影扫描在 build 侧，semi-mask 方向相反），cost 选 pullup，只有 100 行；关掉 semi-mask 后"一部电影的评论"也改成 pullup |
| `CostKeepsPushdownWhenJoinsDoNotFilter` | join 不删行时，不管谓词在关系的哪一侧，都留在扫描上 |
| `CostAccountsForUnbatchedRows` | 关掉 `semantic_batching` 后，join 之后一行一个请求：cost 改回 pushdown（32 次调用；强制 pullup 是 100 次） |
| `CostMixesPlacementsOfSeveralPredicates`（M2f） | 评论条件和电影条件同时出现：电影条件在扫描上、评论条件在 join 之后；去掉 7.5 的穷举时这个测试失败 |
| `CostCountsOnlyConnectedNodes`（M2f） | 600 部电影里只有 499 部有评论：cost 选 pullup，只发 499 个输入（强制 pushdown 是 600 个）；去掉 7.1 的修复时这个测试失败 |
| `CostStopsEarlyUnderLimit`（M2d） | 评论加电影名 `LIMIT 10`：cost 选 pullup，llm 过滤带着 "10 行后停止"，到达模型的行数不到 500；关掉 `semantic_limit` 后回到扫描上，至少判断一个完整向量（2,048 行） |
| `CheapPredicatesFirst` | `llm(...) = true AND r.critic = ...`：llm 过滤的下面是 critic 过滤 |
| `ExpensivePredicateStaysAboveAggregate` | 关掉打包时，只读分组键的 llm 谓词仍在聚合之上；`n > 5 AND llm(...)` 被拆开，`n > 5` 先算 |

为了确认测试确实能发现问题，临时撤掉对应的修改重新编译：撤掉 optimizer 的排序后 `CheapPredicatesFirst` 失败，撤掉聚合下推的检查后 `ExpensivePredicateStaysAboveAggregate` 失败；恢复后全部通过。M2d 之后合成数据里每 5 条评论有 1 条带 "bad"，让 mock 模型判为负面，这样 LIMIT 的测试才有行能通过过滤。

### 8.4 `semantic_limit.test`（M2d，mock 模型，不联网）
同样的小图，`llm_batch_size=1`，让过滤的第一片尽量小（还差的行数的两倍）。看 `llm_usage().input_rows`：
| 情况 | 开：`semantic_limit=true`（默认） | 关：`semantic_limit=false` |
|---|---|---|
| `WHERE llm(...) RETURN r.id LIMIT 1` | 2 行（第一片是评论 1、2，评论 2 通过） | 5 行 |
| `LIMIT 2`、`SKIP 1 LIMIT 1` | 4 行（一片 4 条） | — |
| `RETURN r.id, llm(...) ORDER BY r.id LIMIT 2` | 2 行 | 5 行 |
| `llm_agg(...) ... ORDER BY m.title LIMIT 1` | 1 组 | 2 组 |
| llm 本身是排序键、或在 DISTINCT 里 | 5 行（必须全算） | — |

两种设置下返回的结果都相同；另外检查了 `semantic_limit` 的默认值。

## 9. 对后续阶段的影响
1. **有了去重和打包，pullup 需要问的不同问题永远不会比 pushdown 多**：到达 join 之后的行都来自扫描出来的行，所以 pullup 的不同输入是 pushdown 的子集。剩下的差别主要是额外的 join 和物化开销，以及批组成不同带来的少量答案差异。
2. **M2c 之后**，默认设置下 llm 谓词放在哪由代价决定，用户不用再手动选择。剩下没有建模的是语义谓词的选择率和输入之间的相关性（5.7）。
3. **M2d 之后**，LIMIT 能让语义过滤提前停止、让 LLM 投影只算留下的行。原计划担心 M2b 的 `ACCUMULATE` 会先物化全部输入：实际影响的只是引擎自己的工作量（join 结果先存一遍），模型调用仍然在过滤这里提前停止，所以没有改成分段读取。
4. **M2e（专用语义算子）大概率不需要**：它要解决的两个问题，跨批去重已由 M2c 的 `inFlight` 表做到精确，并发度不够已由 M2f 的请求池解决（7.3）。如果之后在 LDBC 上没有出现新的瓶颈，建议不做。

## 10. 复现
```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release --config Release -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="*semantic_placement*:*semantic_limit*:*function~llm.*"
ctest --test-dir build/release/test -j 8 --timeout 900     # 完整回归测试，约 12 分钟
```
Gemini 实验：在 SemanticMovies 库上依次运行（`CALL llm_usage()` 先清零）：
```cypher
CALL semantic_placement='pushdown';   -- 或 'pullup'
CALL semantic_batching=true;          -- false 时复现 M2a 的逐行调用
CALL enable_semi_mask=false;          -- 对比时关闭；默认是 true
CALL llm_max_calls=20000;             -- pushdown + semi-mask 关 需要约 5,300 次请求
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
WHERE m.title = 'The Big Sleep' AND llm('google/gemini-2.5-flash', 'is {{r.text}} {negative BOOLEAN}')
RETURN r.id;
CALL llm_usage() RETURN *;
```
主键侧的例子：
```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
WHERE r.critic = 'Roger Ebert' AND llm('google/gemini-2.5-flash', 'is {{m.plot}} about {crime BOOLEAN}')
RETURN DISTINCT m.title;
```
M2c 的例子（默认就是 `cost`；对比时用 `CALL semantic_placement='pushdown';`）：
```cypher
// semi-mask 开着时 pushdown 也要判断全部 4,999 部电影，cost 改成 pullup
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
WHERE r.text CONTAINS 'masterpiece' AND llm('google/gemini-2.5-flash', 'is {{m.plot}} about {crime BOOLEAN}')
RETURN DISTINCT m.title;
// AND 被拆开，n >= 50 先删掉分组；写成 WHERE (n >= 50 AND llm(...)) = true 可以复现修改前的行为
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WITH m, count(*) AS n
WHERE n >= 50 AND llm('google/gemini-2.5-flash', 'is {{m.plot}} about {crime BOOLEAN}')
RETURN m.title;
```
用 `EXPLAIN LOGICAL <查询>` 可以看到 llm 过滤的位置：贴在 `SCAN_NODE_TABLE` 上是 pushdown，在 `HASH_JOIN` 和 `ACCUMULATE` 之上是 pullup。规划器单元测试：
```bash
build/release/test/planner/planner_tests --gtest_filter="SemanticPlacement*"
```
M2d 的例子（默认 `semantic_limit=true`；对比时用 `CALL semantic_limit=false;`）：
```cypher
// 够 10 条负面评论就停
MATCH (r:Review) WHERE llm('google/gemini-2.5-flash', 'is {{r.text}} {negative BOOLEAN}')
RETURN r.id, r.sentiment_gt LIMIT 10;
// 只总结排序后留下的 5 部电影
MATCH (m:Movie)
RETURN m.title, llm('google/gemini-2.5-flash', 'summarize the plot {{m.plot}} in one {sentence STRING}') AS s
ORDER BY m.title LIMIT 5;
// 只总结留下的 3 组
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
RETURN m.title, llm_agg(r.text, 'google/gemini-2.5-flash', 'summarize what the critics think in one {sentence STRING}') AS s
ORDER BY m.title LIMIT 3;
```
