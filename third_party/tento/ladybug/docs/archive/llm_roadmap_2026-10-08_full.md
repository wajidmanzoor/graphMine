> 存档：这是 2026-10-08 整理之前的路线图全文，保留 M2 各子阶段的设计推演、实测表格和梵高航线小图试验等细节。现行的路线图见 [../llm_roadmap.md](../llm_roadmap.md)。

# LadybugDB 语义算子：M1–M3 阶段规划

本文介绍在 LadybugDB（原 Kuzu，Cypher 图数据库）中实现 iPDB 式 LLM 语义算子的三个阶段：每个阶段的目标、对应的 iPDB 论文章节、要改动的 Ladybug 组件，以及验收方式。

- 参考：iPDB 论文（Kumarasinghe et al., arXiv:2601.16432），Marton et al. openCypher 关系代数（arXiv:1705.02844）
- 基线：LadybugDB 0.21.0（提交 `d7225cea5`）；代码在私有仓库 semladybug（本地 `~/Desktop/iPDb`）的 `ladybug/` 目录，`main` 分支
- 状态（2026-10-08）：**M1、M2、M3 已完成**。M2 包括 M2a–M2d 和评估 M2f（M2e 根据评估不需要做）。M3 分五期完成：第一期（跨表达式共享缓存、结构化序列化、属性选择）、第二期（可变长路径上的语义条件只判断遍历到的点和边）、第三期（规划时调用模型的路径谓词分解和语义连接分解）、第四期（抽样估计选择率、放置考虑按需判断）、第五期（语义结果物化，做成跨语句、跨进程保存模型答案的持久化缓存），见 [llm_m3_changes.md](../llm_m3_changes.md)；M3 的整体评估见 [llm_m3_evaluation.md](../llm_m3_evaluation.md)，功能与优化的总结见 [llm_m3_summary.md](../llm_m3_summary.md)。各期留下的缺口打包为 **M5**（第 7 节），分三期：运行时和小修补、代价模型、图遍历的覆盖面（2026-10-08 确定）。
- **编号调整（2026-09-30）**：原来的 M2（规划层）和 M3（执行层）合并为一个 M2，下面按 M2a、M2b……编号；原 M4 改为 M3，原 M5 改为 M4。M1 的文档保留写作时的编号。
- **取消 M4（2026-10-01）**：原计划的 M4 是"语法和 catalog"，让写法和 iPDB 完全一致（`CREATE LLM MODEL`、`WHERE LLM gemini PROMPT '...'`、`AGG LLM`，模型定义存进 catalog）。现有的 `llm()` / `llm_agg()` 函数写法加上模型宏已经足够易读，所以不再做。
- 相关文档：[llm_m1_changes.md](../llm_m1_changes.md)（M1 改动记录）、[llm_m2_changes.md](../llm_m2_changes.md)（M2 改动记录）、[llm_m1_reproduction.md](../llm_m1_reproduction.md)（复现步骤）、[llm_semantic_operators.md](../llm_semantic_operators.md)（功能说明）

---

## 1. 总体思路

### 1.1 Ladybug 由哪些组件组成

Ladybug 的核心代码在 `src/` 下，按组件分成 16 个目录（头文件在 `src/include/` 下的同名目录里）。一条查询依次经过下面这些阶段，入口在 `src/main/client_context.cpp`（query → prepare → execute）：

```
Cypher 文本
  → parser（解析成语法树）
  → binder（对照 catalog 绑定名字和类型）
  → planner（生成逻辑计划）
  → optimizer（改写逻辑计划）
  → processor/map（PlanMapper：逻辑计划 → 物理计划）
  → processor（多线程执行物理计划）
  → QueryResult

旁路：catalog（元数据）、storage（数据）、transaction（事务）
被多个阶段共用：function（内置函数）、expression_evaluator（表达式求值）、common（基础类型）
```

| 组件目录 | 文件数 | 作用 | 关键文件 | 哪个阶段会改 |
|---|---|---|---|---|
| `antlr4` | 3 | Cypher 语法定义。生成的解析器提交在 `third_party/antlr4_cypher/` | `Cypher.g4`、`keywords.txt` | 不改 |
| `parser` | 37 | 用 ANTLR 把 Cypher 文本解析成语法树，再由 Transformer 转成 `Statement` / `ParsedExpression` | `parser.cpp`、`transformer.cpp`、`transform/` | 不改 |
| `binder` | 85 | 对照 catalog 解析变量、属性、函数和类型；把 MATCH 模式建成 QueryGraph，WHERE 按 AND 拆开；输出 `BoundStatement` | `binder.cpp`、`bind/`、`bind_expression/`、`expression_visitor.cpp` | M1（一处）、M2（`isExpensive` 识别） |
| `catalog` | 17 | 模式对象：节点表、关系组（含多重性）、函数、宏、序列、类型、索引、图 | `catalog.cpp`、`catalog_entry/` | 不改（模型配置用 M1 的零参数宏保存） |
| `planner` | 101 | 生成逻辑计划：按 query part 规划；MATCH 用动态规划枚举 join 顺序；代价模型和基数估计 | `planner.cpp`、`plan/plan_join_order.cpp`、`join_order/cost_model.cpp`、`join_order/cardinality_estimator.cpp`、`operator/` | M2 |
| `optimizer` | 24 | 按固定顺序执行约 18 个改写步骤：过滤/投影/LIMIT 下推、hash join 的 SIP semi-mask、TopK、factorization 等 | `optimizer.cpp`、`filter_push_down_optimizer.cpp`、`acc_hash_join_optimizer.cpp` | M2、M3 |
| `processor` | 205 | `map/`：PlanMapper，把逻辑算子翻译成物理算子；`operator/`：物理算子（扫描、extend、过滤、投影、hash join、聚合、排序、递归 extend 等）；`processor.cpp`：按 sink 切 pipeline、多线程执行；`result/`：结果表 | `processor.cpp`、`map/plan_mapper.cpp`、`operator/` | M2、M3（递归 extend） |
| `expression_evaluator` | 13 | 在向量上计算表达式（函数、CASE、字面量、引用等），每个线程一份 | `function_evaluator.cpp` | 不改（M1 通过它的接口运行） |
| `function` | 193 | 所有内置函数：标量、聚合、改写、表函数；GDS 图算法（`gds/`）；函数注册表 | `function_collection.cpp`、`llm/`（M1 新增） | M1（主体） |
| `graph` | 6 | GDS 和可变长路径遍历使用的图抽象 | `on_disk_graph.cpp` | M3 |
| `storage` | 143 | 节点表（按 node group 列存）、关系表（CSR，正/反向各一份）、缓冲区管理、WAL、checkpoint、统计信息、索引 | `table/`、`wal/`、`stats/`、`buffer_manager/` | M3（可选） |
| `transaction` | 4 | 事务管理（MVCC），提交和回滚 | `transaction.cpp` | 不改 |
| `main` | 19 | 对外接口和查询生命周期：`Database`、`Connection`、`ClientContext`、设置项 | `client_context.cpp`、`settings.cpp`、`db_config.cpp` | M1（5 个设置项）、M2（`semantic_placement`、`semantic_batching`） |
| `common` | 99 | 公共基础：类型和值、`ValueVector`、`DataChunk`、异常、文件系统、任务调度（`task_system/`）、序列化 | — | 不改 |
| `extension` | 9 | 扩展的安装、加载和扩展点（Transformer/Binder/Planner/Mapper 钩子）。扩展源码在单独的子模块 `extension/` 里 | `extension.cpp`、`extension_installer.cpp` | 不改（M1 复用了其中查找 CA 证书的函数） |
| `c_api` | 11 | C 语言接口 | — | 不改 |

`src/` 以外还有：
- `third_party/`：ANTLR 生成的解析器、httplib、yyjson 等第三方代码；
- `tools/`：命令行 shell，以及各语言接口（子模块）；
- `test/`：测试；
- `scripts/`：脚本；
- `extension/`：子模块，本地没有检出；
- `dataset/`：回归测试用的测试数据，2026-09-30 从 `https://github.com/ladybugdb/dataset` 下载到本地，已在 `.gitignore` 里忽略，不提交。

### 1.2 "函数层 / 规划与执行层"是本文的叫法

这几个名字是为了概括每个阶段主要改哪一块而起的，**不是 Ladybug 定义的层级**。Ladybug 只有上面这些组件目录。对应关系如下：

| 本文的叫法 | 对应的 Ladybug 组件 | 说明 |
|---|---|---|
| 函数层（M1） | 主要是 `function`，加上少量 `binder` 和 `main` | Ladybug 有内置函数这个组件，但没把它叫作"层"。函数在 catalog 里注册，由 binder 绑定、由 `expression_evaluator` 执行，所以 M1 实际横跨了几个组件 |
| 规划与执行（M2） | `planner`（含代价模型和基数估计）+ `optimizer` + `processor`（含 `map/` 里的 PlanMapper 和 `operator/` 里的物理算子） | Ladybug 把它们当作前后几个独立阶段。本文把它们合成一个阶段，因为它们在解决同一个优化问题：**怎样安排逻辑算子和物理算子，才能更快、更省 token**。M2a 的实测也说明两者分不开：谓词放在哪决定了它的输入是不是 flat 的，而输入是不是 flat 决定了能不能打包 |

"逻辑计划"、"物理计划"、"planner / optimizer / processor"是数据库领域的通用术语，Ladybug 直接用它们给目录命名。介绍时建议这样说：**M1 改 function 组件，M2 改 planner、optimizer 和 processor，M3 做进一步的优化**，这样能和代码目录对应。

### 1.3 为什么在 Ladybug 上做

iPDB 在 DuckDB 上给 SQL 加入了语义算子，把 LLM 调用当作一等的关系算子来优化。我们在 Ladybug 上做同样的事，好处是**不需要把 Cypher 翻译成 SQL**：Marton 论文里的关系图代数算子，在 Ladybug 里都有直接对应的逻辑算子（`SCAN_NODE_TABLE`、`EXTEND`、`RECURSIVE_EXTEND`、`FILTER`、`HASH_JOIN`……），语义算子可以直接挂在上面。

图数据库还带来 SQL 里没有的研究点：
- **主键/外键信息是声明出来的。** REL TABLE 声明了多重性（MANY_ONE 等），planner 的统计里也有每个关系方向的 `boundKeysUnique`（从这一侧看每个节点最多一条边）。iPDB §6.9 的"主键侧 / 外键侧"规则可以直接使用这些信息。
- **遍历起点和方向就是 join 顺序。** 语义谓词放在哪里，要和从哪个节点开始遍历一起决定。
- **可变长路径的每跳谓词可以在遍历中剪枝。** 这里即使有去重，下推也往往比上拉更省，结论和 §6.9 相反。
- **factorized 执行**会影响每次调用能拿到多少行，从而影响能否打包（M2a 实测证实，见 3.2）。

三个阶段按"先跑通，再优化"的顺序安排：

| 阶段 | 主题 | 改动的 Ladybug 组件 | 对应 iPDB | 状态 |
|---|---|---|---|---|
| M1 | 函数层：语义算子能跑 | `function`、`binder`（少量）、`main` | §2（语义算子）、§5.1–5.4（算子内部优化） | ✅ 已完成 |
| M2 | 规划与执行：语义算子放在哪、怎么执行 | `planner`、`optimizer`、`processor`、`binder`（少量）、`main` | §4（PREDICT 算子）、§5.2 多行打包、§5.5 上拉、§5.6/§6.9 选择与 join 的顺序、§5.7 LIMIT 提前停止、§5.8 排序（部分） | ✅ 已完成（M2a–M2d、M2f） |
| M3 | 高级优化：语义 join、代价排序、可变长路径、节点/边/路径作为输入 | `optimizer`、`graph`、`processor`（递归 extend）、`function`（序列化）、`storage`（可选） | §5.8 代价排序、§5.9 语义 join 分解 | 进行中（第一、二期完成） |

**依赖关系**：M1 → M2 → M3。

---

## 2. M1：函数层——`function` 组件（已完成）

### 目标
在**不改语法、不改规划**的前提下，让所有语义算子能在 Cypher 里运行，并实现 iPDB 的算子内部优化。同时得到一个"不做放置优化"的基线，供后续阶段对比。

### 实现的功能
| 语义算子 | Cypher 写法 |
|---|---|
| 语义选择 σˢ | `WHERE llm('model', 'is {{r.text}} {negative BOOLEAN}')` |
| 语义投影 πˢ（多输出为 STRUCT） | `RETURN llm('model', 'extract the {genre STRING} and {year INT64} from {{m.plot}}')` |
| 语义 UNWIND ωˢ | `UNWIND llm('model', 'list the {themes LIST<STRING>} in {{m.plot}}') AS t` |
| 语义聚合 γˢ | `RETURN d.name, llm_agg(m.plot, 'model', 'summarize the {style STRING}')` |
| 语义关系 ρˢ | `CALL llm_generate('model', 'list {label STRING} and {description STRING}')` |
| 可变长路径的每跳语义谓词 | `-[:F*1..3 (r, n \| WHERE llm('model', '... {{r.note}} ...'))]->` |

### 主要做法
- `llm()` 是**改写函数**：绑定时把 prompt 里的 `{{var.prop}}` 绑定成子表达式，产出内部标量函数 `_llm_call(...)`。后面的 planner、mapper 和执行层都把它当普通函数处理。
- 运行时（LlmRuntime）放在函数的 bindData 里，由所有线程共享，负责：
  - 去重（§5.1）；
  - 按 `llm_batch_size` 多行打包（§5.2）；
  - 按 `llm_threads` 并发（§5.4）；
  - 结构化输出、按行 id 对齐回复、缺失行逐行重试、HTTP 重试。
- 每个 llm 表达式有调用次数上限（`llm_max_calls`，默认 1000），另有离线的 mock 模型用于测试。

### 结果
- 端到端测试通过。M1 时能运行的 1,661 个回归测试全部通过，其余 1,182 个因缺少 `dataset` 而无法运行；2026-09-30 下载 `dataset` 后，2,845 个中 2,844 个通过（唯一失败的 parquet 测试和 LLM 无关，改代码之前就存在）。
- SemanticMovies 数据集上用 `google/gemini-2.5-flash` 判断 200 条评论的情感（其中 192 条有文本）：准确率 0.911，负面类 F1 0.790，**12 次请求，耗时 1.9 秒**。

### M1 暴露的问题（M2 的出发点）
1. **永远下推**：单变量语义谓词总是放在节点扫描上。"Titanic 的负面评论"这个查询，关掉 SIP semi-mask 时要判断 83,706 行（5,248 次调用），打开时只判断 9 行（1 次调用）。便宜与否全看 semi-mask 碰巧开没开。→ **M2a**（放置）、**M2c**（按代价选择）（已解决）
2. **flat 输入无法打包**：join 之后的 RETURN 里，9 行要调用 9 次。→ **M2b**（已解决）
3. **LIMIT 不能提前停止**，而且 `RETURN llm(x) ORDER BY y LIMIT k` 会先对所有行调用 LLM。→ **M2d**（已解决）

---

## 3. M2：规划与执行——`planner` + `optimizer` + `processor`：语义算子放在哪、怎么执行

### 3.1 目标和子阶段
让系统**知道语义算子很贵**，从两个方向一起省：
- **放在哪（逻辑计划）**：该上拉时上拉，外键侧该先做时先做，主键侧晚做并去重。复现 iPDB §5.5 和 §6.9 的结论，并用图数据库的多重性和度数统计来做判断。这是本项目的核心研究内容。
- **怎么执行（物理计划）**：不管谓词放在哪，每次调用都尽量拿到一整批输入；LIMIT 够了就停。

| 子阶段 | 内容 | 改动的组件 | 状态 |
|---|---|---|---|
| **M2a** | 放置：`semantic_placement = pushdown / pullup` | `binder`（`isExpensive`）、`planner`、`main` | ✅ 2026-09-30 |
| **M2b** | 跨向量批处理：`semantic_batching`，flat 输入先攒成批再调用 | `planner`（复用 `ACCUMULATE`） | ✅ 2026-09-30 |
| **M2c** | 代价模型和自动放置：`semantic_placement = cost`（新默认值）；昂贵谓词总在便宜谓词之后；runtime 跨线程去重 | `planner`（代价、基数）、`optimizer`（过滤排序、聚合下推）、`function`（runtime） | ✅ 2026-09-30 |
| **M2d** | LIMIT 提前停止：`semantic_limit`；不是排序键的 LLM 投影（包括 `llm_agg`）挪到 ORDER BY / LIMIT 之后；cost 模式考虑 LIMIT | `optimizer`、`planner`、`processor` | ✅ 2026-10-01 |
| **M2e** | 专用语义算子 SemanticBuild / SemanticProbe：全局去重、统一调度并发 | `planner`、`processor` | 不做：跨批去重已由 M2c 解决，并发度已由 M2f 的请求池解决，两个数据集上都没有出现它要解决的瓶颈 |
| **M2f** | 评估：SemanticMovies 和 LDBC SNB 上对比 pushdown / pullup / cost；OpenFlights 上的梵高航线场景（3.7）；PROFILE 里显示每个语义算子的调用次数、token 和耗时 | `main`、`processor`、`planner`、`function` | ✅ 2026-10-03 |

### 3.2 M2a–M2d 的结果（详见 [llm_m2_changes.md](../llm_m2_changes.md)）
- **M2a**：`pullup` 把带 `llm()` 的谓词放到 MATCH 的所有 join 之后（利用 planner 原有的 "remaining predicates" 路径），便宜谓词仍留在扫描上，`OPTIONAL MATCH` 语义不变。
- **M2a 的实测问题**：pullup 之后的行是 flat 的，一行一次请求。只要 semi-mask 生效，pullup 反而更差（Big Sleep 1 次对 6 次；Roger Ebert × 犯罪片 52 次对 808 次、5.6 秒对 269 秒）。
- **M2b**：昂贵表达式的输入如果不是直接来自节点扫描，就先插入 `ACCUMULATE`，把行存进 factorized table 再按每批最多 2,048 行读出来。复用已有算子，没有新增物理算子。
- **M2b 之后**（Gemini 2.5 Flash）：

| 查询 | M1 默认 | pullup（M2a，不打包） | pullup + 打包（M2b） |
|---|---|---|---|
| Big Sleep 负面评论，semi-mask 开 | 1 次 | 6 次 | **1 次** |
| Big Sleep 负面评论，semi-mask 关 | 5,246 次（pushdown） | 6 次 | **1 次** |
| Roger Ebert × 犯罪片（semi-mask 开） | 52 次、5.6 秒 | 808 次、269 秒 | **51 次、7.2 秒** |
| join 之后的 `RETURN llm(...)`（Titanic，9 行） | 9 次、6.3 秒 | — | **1 次、1.1 秒** |

- **结论**：有了去重和打包，pullup 需要问的不同问题永远不会比 pushdown 多（到达 join 之后的行都来自扫描出来的行）。剩下的差别主要是额外的 join 和物化开销，以及批的组成不同带来的少量答案差异。
- **M2c**：两种放法都规划一遍，估计各自要发送多少个**不同输入**（预测 semi-mask 会不会缩小扫描，用关系的多重性判断 join 之后节点会不会重复，用列统计做上界），按"不同输入数 × 10,000 + join 代价"选择。另外：昂贵谓词总在便宜谓词之后执行，`WITH ... WHERE` 里的 AND 会被拆开，昂贵谓词不再被推到聚合之下；runtime 不再重复请求其他线程正在问的输入。
- **M2c 之后**（Gemini 2.5 Flash，默认设置）：

| 查询 | pushdown | pullup | cost 的选择 |
|---|---|---|---|
| Big Sleep 负面评论，semi-mask 开 | 1 次 | 1 次 | pushdown，1 次 |
| Big Sleep 负面评论，semi-mask 关 | 5,246 次 | 1 次 | **pullup，1 次** |
| Roger Ebert × 犯罪片，semi-mask 开 | 52 次、3.9 秒 | 51 次、7.2 秒 | pushdown，52 次 |
| 含 "masterpiece" 的评论的电影 × 犯罪片，semi-mask 开 | 313 次、35 秒 | 13 次、1.7 秒 | **pullup，13 次、2.0 秒** |
| 评论数 ≥ 50 的电影 × 犯罪片（AND 拆开前 / 后） | — | — | 190 次 → **35 次** |
| 4 位影评人的电影 × 犯罪片，pullup（runtime 去重前 / 后） | — | 2,079–2,093 个输入 → **1,845 个** | — |

- **M2d**：LIMIT 下面的语义过滤分片判断，所有线程合计通过的行数够了就停；不是排序键的 LLM 投影挪到 ORDER BY / LIMIT 之后；cost 模式知道上拉之后能提前停止。
- **M2d 之后**（Gemini 2.5 Flash；"开"是 `semantic_limit=true`，即默认的 M2d 行为，"关"是 `semantic_limit=false`，即 M2d 之前的行为）：

| 查询 | 开 | 关 |
|---|---|---|
| `WHERE llm(...) RETURN ... LIMIT 10`（单表） | 52 次、210 行、13 秒 | 1,918 次、20,652 行、114 秒 |
| `RETURN m.title, llm(...) ORDER BY m.title LIMIT 5` | 1 次、5 行、2 秒 | 459 次、4,999 行、145 秒 |
| 评论 + 电影名，`WHERE llm(...) ... LIMIT 10` | 37 次（自动 pullup） | 1,722 次 |
| `llm_agg(...) ... ORDER BY m.title LIMIT 3` | 1 次、3 组、1.5 秒 | 341 次、2,943 组、410 秒 |


### 3.3 M2c：代价模型和自动放置（✅ 2026-09-30，详见 [llm_m2_changes.md](../llm_m2_changes.md) 第 5 节）

**最初的放置规则**（对只引用节点 m 的昂贵谓词，作为直觉）：
```
m 与其余部分之间的每一跳，从 m 这侧看都满足 boundKeysUnique？（MANY_ONE 的"多"端）
├─ 否（主键侧 / 多对多）──────────→ join 之后判断 + 去重
└─ 是 → 另一端有标签或属性过滤？
        ├─ 有（join 会删掉很多 m）──→ join 之后判断（上拉，§5.5）
        └─ 没有（join 不删行）──────→ 贴在 m 的扫描上（先选择，§6.9 外键侧）
```

**实际做法**：不写死这棵树，而是把 pushdown 和 pullup 两份完整计划都规划出来，按"不同输入数 × 10,000 + join 代价"比较（`plan_semantic_placement.cpp`）。树里的三种情况都由代价自动得出，另外还考虑了树里没有的 semi-mask：
| 情况 | 例子（SemanticMovies） | cost 的选择 |
|---|---|---|
| join 不删行 | 所有负面评论对应的电影 | pushdown（两边不同输入数相同，pushdown 的 join 代价更低） |
| join 删行，semi-mask 能缩小扫描 | Big Sleep 的评论、Roger Ebert 的电影 | pushdown（semi-mask 已经把扫描缩小到同样的节点） |
| join 删行，semi-mask 用不上 | semi-mask 关掉时的上面两个例子；含 masterpiece 的评论的电影 | pullup |

多重性统计（`boundKeysUnique`）用来判断 join 之后节点会不会重复，从而估计 pullup 的不同输入数。

**和原计划的差别**：
- 候选在 DP 之外比较，而不是放进 DP 内部：DP 里过滤的代价是 0，semi-mask 又是 optimizer 在 DP 之后才决定的。
- 没有强制 semi-mask：cost 选 pullup 加去重，调用次数和强制 semi-mask 的 pushdown 相同，不需要改影响所有查询的 SIP 规则。
- 多个过滤的顺序用"昂贵的排在所有便宜的之后"，而不是按 (1 − 选择率) / 代价 排序：所有昂贵谓词的代价相同，选择率又未知。
- 额外做了三件原计划里没有的事：`WITH ... WHERE` 里含 llm 的 AND 拆开执行；关掉 `semantic_batching` 时代价按逐行请求计算；runtime 的 `inFlight` 表让跨线程去重变得精确。

**验收情况**：
- ✅ 计划形状：`test/planner/semantic_placement_test.cpp` 的 7 个规划器单元测试；
- ✅ 调用次数：`semantic_placement.test` 新增 CASE `SemanticPlacementCost`；
- ✅ 真实模型：SemanticMovies 上比较 pushdown / pullup / cost（结果见 3.2）；
- 移到 M2f：LDBC SNB（`dataset/ldbc-sf01`）上 MANY_ONE（HAS_CREATOR、REPLY_OF）和多对多（KNOWS、LIKES）关系的语义查询。

**仍待研究的问题**：
- 语义谓词的选择率怎么估：现在仍是常数（0.1，等值比较 0.01）；可以考虑少量采样，或者用 prompt 特征建模；
- 相关性：例如"法语消息"往往集中在少数用户身上，均匀抽样的假设会高估 pullup 的不同输入数；
- pullup 的并发度：打包后的批集中在少数线程上，同样的调用次数可能比 pushdown 慢（3.9 秒对 7.2 秒）。（M2f 已解决：请求池和每个 llm 表达式共享的并发上限。）

### 3.4 M2d：LIMIT 提前停止和投影位置（✅ 2026-10-01，详见 [llm_m2_changes.md](../llm_m2_changes.md) 第 6 节）
- **LIMIT 提前停止**（§5.7）：LIMIT 下推优化器把 skip + limit 告诉 LIMIT 正下方的语义过滤；物理 Filter 按 max(2 × 还差的行数, 一批的大小) 开始、逐片翻倍判断，所有线程合计通过的行数够了就停。原计划担心 M2b 的 `ACCUMULATE` 先物化全部输入；实际只是引擎多存一遍 join 结果，模型调用仍然在过滤这里停下，所以没有改成分段读取。
- **投影位置**：有 LIMIT、没有 DISTINCT 时，不是排序键的 LLM 投影挪到 LIMIT 之后，排序前只携带它的输入列；`llm_agg` 也一样，只总结留下的那几组。
- **cost 模式考虑 LIMIT**（原计划没有）：只有一个 MATCH、后面只跟着带 LIMIT 的投影时，挂在计划最顶上的谓词输入数按 LIMIT 封顶，所以 join 不删行时也会上拉，以便提前停止。
- **验收**：调用次数随 k 增长（LIMIT 1 / 10 / 100：10 / 52 / 196 次），对应 iPDB 图 9；关掉时不论 k 都要判断约 2 万行（10 个线程各一个完整向量）。
- **还可以改进**：多个线程同时开始时，第一波会多判断一些行（LIMIT 100 时到达 2,251 行）。（M2f 已解决：所有线程一次只判断一片，LIMIT 100 降到约 200 行。）

### 3.5 M2e：专用语义算子（可选）
M2b 用 `ACCUMULATE` 解决了"一次只有一行"的问题，跨线程的重复请求也已由 M2c 的 `inFlight` 表解决。剩下的限制是：批大小最多 2,048 行（一个 morsel），打包后的批集中在少数线程上、并发度不够。如果 M2f 的评估显示这些限制有明显影响，再新增一个相当于 iPDB PREDICT 算子的物理算子。（M2f 的结论：并发度不够已由请求池解决，2,048 行的上限在实验里没有造成可见的影响，所以 M2e 大概率不需要。）原来的设计：
- **SemanticBuild（sink）**：跨数据块、跨线程收集所有不同的输入，放进共享表（按输入去重）。收集完后统一批量并发调用，写法参照 HashAggregate 按分区并行 finalize 的方式（`src/include/processor/operator/aggregate/base_aggregate.h`）。
- **SemanticProbe**：按输入键把结果接回每一行。

| 组件 | 文件 | 改什么 |
|---|---|---|
| Planner | `src/include/planner/operator/logical_operator.h`、新增 `src/planner/operator/logical_semantic.{h,cpp}`、`src/include/optimizer/logical_operator_visitor.h` | 新的 SEMANTIC 逻辑算子 |
| Mapper | `src/processor/map/plan_mapper.cpp`、新增 `src/processor/map/map_semantic.cpp`、`src/include/processor/plan_mapper.h` | 映射成物理算子 |
| Processor | 新增 `src/processor/operator/semantic/semantic_build.{h,cpp}`、`semantic_probe.{h,cpp}` | 两个新物理算子 |

### 3.6 M2f：评估（✅ 2026-10-03，详见 [llm_m2f_evaluation.md](../llm_m2f_evaluation.md)）
**第一部分：SemanticMovies**
- **逐级对比**：14 个查询，覆盖外键侧、主键侧、两个变量的谓词、join 之后的投影、聚合之后的谓词、LIMIT、排序后的投影和 `llm_agg`。用真正的 M1 程序作基线（提交 `ab7b266367` 单独编译）。12 个查询合计，M2d 比 M1 少 9.1 倍调用、7.0 倍 token、7.1 倍执行时间，答案质量不变。
- **批大小和并发**（对照 iPDB 图 5、图 6）：批大小在 16–64 之间最合适，准确率和批大小无关；并发到 64 为止，耗时几乎按比例下降。

**第二部分：LDBC SNB 和梵高航线**
- **LDBC SNB**（10 个查询：多对多、两跳、可变长路径、点赞、标签、回复）：M1 → M2f 少 13 倍调用、13.6 倍 token、18 倍执行时间。M1 在 5 个查询里都判断了整张帖子表：带 llm 的扫描恰好落在 join 的 build 侧，semi-mask 用不上。
- **梵高航线**（OpenFlights，6,072 个机场）：
  - 直接写法每次查询要问 18,216 个输入；物化写法一共只要 430 次调用，之后的路径查询 0 次调用。
  - 遍历真正用到的机场只有约 13%。
  - 只给代码时，模型对大机场的国家判断准确率约 91%，对冷门机场只有 50–70%。

**评估中修复的问题**（[llm_m2_changes.md](../llm_m2_changes.md) 第 7 节）：
1. cost 只数有边的节点；
2. LIMIT 一次只判断一片，按通过率决定大小；
3. 请求池和每个 llm 表达式共享的并发上限，`llm_threads` 默认 64；
4. PROFILE 里的 `LlmUsage`；
5. 有多个 llm 条件时比较所有放置组合；
6. 规划器和优化器对多个 llm 过滤用同一个先后顺序。

第 1–4 项让 SemanticMovies 上的调用再少 37%。第 5–6 项让"负面评论 + 恐怖片"这种两个条件的查询从 5,394 次调用降到约 920 次。

**留给 M3 的结论**：
- 路径里的节点条件只判断遍历到的节点；
- 相同的问题跨表达式共享缓存；
- 语义谓词的选择率需要估计：常数 0.1 在"是不是纽约的机场"上差了 200 倍；
- 事实类的语义属性适合先物化。

### 3.7 评估场景：梵高航线（图 + 语义）
**场景**：艺术爱好者从纽约出发，想找一条航线，路上每个机场所在的城市都有展出梵高作品的博物馆或美术馆。数据只有机场（节点）和航班（有向边），没有城市信息，所以三件事都要问 LLM：
- "纽约"对应哪几个机场；
- 每个机场在哪个城市、属于哪个大洲；
- 这个城市有没有梵高作品。

相比电影评论，这个场景把语义判断放进了可变长路径的每一跳，是"语义 + 图"结合得最紧的例子。

**两种写法**：
```cypher
// 写法一：路径里直接调用 LLM（n 是中间机场，不含起点和终点，所以终点 t 单独判断）
MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE llm('gemini',
        'Is the city served by airport {{n.code}} in Europe, and does a museum or gallery
         in that city exhibit works by Vincent van Gogh? {yes BOOLEAN}'))]->(t:Airport)
WHERE llm('gemini', 'Does airport {{s.code}} serve New York City? {yes BOOLEAN}')
  AND llm('gemini', '...同样的问题，问 {{t.code}}...')
RETURN length(f) AS hops, properties(nodes(p), 'code') AS route ORDER BY hops;

// 写法二：先物化，再做普通路径查询
MATCH (a:Airport)
WITH a, llm('gemini', 'For the airport with IATA code {{a.code}}, give the {city STRING} it serves,
             its {country STRING} and its {continent STRING}') AS info
SET a.city = info.city, a.country = info.country, a.continent = info.continent;
MATCH (a:Airport) WHERE a.continent = 'Europe'
WITH a, llm('gemini', 'Do museums or galleries in {{a.city}}, {{a.country}} exhibit works by
             Vincent van Gogh? Answer {yes BOOLEAN} and list those {museums STRING[]}') AS vg
SET a.van_gogh = vg.yes, a.museums = vg.museums;
MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE n.van_gogh)]->(t:Airport)
WHERE s.city = 'New York' AND t.van_gogh
RETURN properties(nodes(p), 'code');
```

**小图试验**（2026-10-03，Gemini 2.5 Flash；18 个真实机场代码、31 条手工航线）：
| | 调用次数 | 到达模型的行 | 耗时 | 结果 |
|---|---|---|---|---|
| 写法一 | 6 | 54（18 个机场 × 3 个 `llm()` 表达式） | 4 秒 | 27 条路线 |
| 写法二：机场 → 城市 | 2 | 18 | 1.8 秒 | 一次性 |
| 写法二：城市 → 梵高（只问欧洲） | 1 | 13 | 1.8 秒 | 一次性 |
| 写法二：路径查询 | **0** | 0 | 2 毫秒 | 13 条路线 |

**试验暴露的问题**：
- **路径里的节点条件会先对整张节点表求值**（`Planner::getNodeSemiMaskPlan`：扫描节点表 → 过滤 → semi-mask，然后才遍历），所以写法一每次查询都要问遍所有机场。换成全球约 7 千多个机场，每次查询要 1 千多次调用。
- **同一个问题被问了两遍**：`n` 和 `t` 上的问题相同，但它们是两个 `llm()` 表达式，缓存不共享。
- **机场 ≠ 城市**：EWR 被映射到 Newark，KEF 被映射到 Keflavik（实际服务的是雷克雅未克）。所以用城市名字符串选起点不可靠，要问"是否属于纽约都市区"。伦敦有多个机场，"有没有梵高"应该按城市问一次；写法二靠 runtime 的去重自动做到了这一点。
- **准确性**：两种写法对罗马、雅典、里斯本的判断不一致；奥斯陆国家博物馆和罗马国家现代艺术馆都有梵高作品，模型却答"没有"。"馆藏"也不等于"正在展出"（模型给出的慕尼黑新绘画陈列馆正在闭馆整修）。物化时同时存下博物馆名，方便人工核对；要实时展讯需要能联网搜索的模型。
- Ladybug 的每跳条件只能引用边 `r` 或只引用节点 `n`，同一个 `llm()` 不能同时读两者。

**正式实验**（M2f，✅ 已完成，结果见 [llm_m2f_evaluation.md](../llm_m2f_evaluation.md) 第 12 节）：
- 数据用 OpenFlights（约 7 千多个机场、约 6.7 万条航线）。它的机场表本身带城市和国家列：导入时去掉，模拟"没有城市信息"；再拿原来的列当标准答案，测 LLM 映射的准确率。
- 比较写法一、写法二，以及 M3 的"遍历中剪枝"实现之后的写法一。指标是调用次数、token、耗时和路线集合的差异。

**扩展："走遍所有梵高城市"**：这是覆盖一组点的路线问题，和旅行商问题同类，Cypher 的路径模式不适合。做法是先物化、查出城市集合，城市少时在 Cypher 里枚举只经过这些城市的路径并检查覆盖；城市多时先用 `* SHORTEST` 算城市两两之间的最短航线，再用贪心或小规模旅行商算法排顺序。另外要先定规则：允不允许在没有梵高的城市转机。

---

## 4. M3：高级优化

### 目标
实现 iPDB 剩下的逻辑优化，并利用图数据库特有的结构（可变长路径、边的物化）。

### 内容
| 优化 | 对应 iPDB | 做法 | 要改的地方 |
|---|---|---|---|
| **语义 join 分解** ✅ 第三期完成（只处理互不相连的两个变量；实现在绑定器里，不是单独的优化规则，见 [llm_m3_changes.md](../llm_m3_changes.md) 第 24 节起） | §5.9 | 对"笛卡尔积 + 引用两边的语义谓词"，在规划时调用一次 LLM，把谓词拆成两边各一个语义投影，再加一个普通比较（例如"CPU 和主板是否兼容"拆成两边各抽取"插槽类型"再做等值 join）。有 LIMIT 时不分解；设置项可以关掉，用来在质量和效率之间取舍 | 新增 `src/optimizer/semantic_join_decomposition_optimizer.{h,cpp}`，在 `optimizer.cpp` 里注册；入口是 `plan_join_order.cpp` 里跨图谓词形成的笛卡尔积 |
| **基于代价的语义算子排序** ✅ 第四期完成（规划时对 32 个随机节点抽样估计选择率，用于排序、行数和 LIMIT；放置考虑按需判断的终点） | §5.8 | 多个语义谓词作用在同一条路径上时，先执行预测代价低、选择率高的。M2f 已经按"不同输入数"排序（`orderPredicatesForEvaluation`），并比较所有放置组合；剩下的是**选择率估计**：现在一律按 0.1，梵高航线上"是不是纽约的机场"实际是 0.05%。可以考虑少量采样，或者用 prompt 特征建模 | `cardinality_estimator.cpp`（`estimateFilter`、`orderPredicatesForEvaluation`） |
| **可变长路径的语义剪枝** ✅ 第二期完成（中间点、终点、边条件批处理、多起点同层合并；最短路径未做） | —（图特有） | 每跳谓词在遍历中剪枝（M1 已能运行）；优化重复判断，把语义节点谓词从"先对全表跑一遍生成 semi-mask"（`plan_node_semi_mask.cpp` 的 `getNodeSemiMaskPlan`）改成"只判断遍历到的节点"。梵高航线（3.7）是主要的验证场景：M2f 实测整表要判断 6,072 个机场，遍历真正用到的只有约 800 个 | `src/graph/on_disk_graph.cpp`、`src/planner/plan/append_extend.cpp`、`src/planner/plan/plan_node_semi_mask.cpp`、`src/processor/operator/recursive_extend.cpp` |
| **语义结果物化** ✅ 第五期完成（按确认的方向做成持久化答案缓存：答案按问题和输入内容存在数据库旁边的文件里，跨语句、跨进程复用，输入改了自然不命中；物化成列和自动改写没有做） | 类似 iPDB 的 CREATE EMBEDDING | 抽取出的属性写成新列（`ALTER TABLE` + `SET n.x = llm(...)`），语义 join 的结果写成新的关系（`CREATE (a)-[:COMPATIBLE]->(b)`），以后的查询直接用普通的 EXTEND。梵高航线的小图试验已验证 `SET a.x = llm(...)` 可用，物化后路径查询不再调用模型 | 现有 Cypher 已经能做；可以加一个便捷的表函数。还要研究：什么时候值得物化（查询会重复多少次）、物化结果过时了怎么办 |
| **跨表达式共享缓存** ✅ 第一期完成 | —（M1 的已知限制） | 同一个查询里模型、prompt 完全相同的多个 `llm()` 表达式共用一份缓存（梵高航线里 `n` 和 `t` 上的问题相同，现在各问一遍，各 6,072 个） | binder 绑定 `_LLM_CALL` 时按（模型配置, prompt）复用同一个 `LlmRuntime`（`src/function/llm/llm_functions.cpp`） |
| **节点、边、路径的结构化序列化** ✅ 第一期完成 | —（图特有） | 现状（2026-10-06 实测）：`{{n}}`、`{{e}}`、`{{p}}`（定长和变长路径）已经可以直接写进提示词，商品、航班、路线三个例子都能得到合理回答。但它们走 `valueToJson` 的默认分支，发出去的是 Ladybug 的 `toString()` 文本：带 `_ID`、`_LABEL` 这类对模型没有意义的内部字段；边的两端只有内部编号（例如 `(1:0)`），模型不知道端点是哪两个点，航班的例子能答对只是因为时间字符串里碰巧带了时区名。改成干净的 JSON：节点为 `{"label": ..., 属性...}`；边为 `{"type": ..., "from": {端点的标签和主键}, "to": {...}, 属性...}`；路径按顺序交替列出节点和边。去掉内部编号后，属性完全相同的点会共用一个答案（去重键随之改变），语义上是正确的 | `src/function/llm/prompt_template.cpp`（`valueToJson` 增加 NODE、REL、RECURSIVE_REL 分支）；边的端点主键需要在绑定时一并取出，或在序列化时按内部编号查表 |
| **序列化时选择属性** ✅ 第一期完成 | — | 现状：`{{n}}` 会发出节点的全部属性，包括标准答案列（例如 `Movie.genre_gt`）和可能敏感的字段，长文本也白白增加 token。现在的变通是先在 `WITH` 里拼一个结构体，例如 `WITH n, {name: n.name, allergens: n.allergens} AS info`，再写 `{{info}}`（已验证发出的是 `{"name":...,"allergens":[...]}`）。计划在占位符里直接支持 Cypher 的 map projection 写法 `{{n {.name, .allergens}}}`，并考虑提供排除列的写法 | `prompt_template.cpp`（解析占位符）、`llm_functions.cpp`（按投影把输入绑定成 STRUCT） |
| **路径谓词分解** ✅ 第三期完成（起点、终点、所有中间点、至少一个中间点、所有边） | 类似 §5.9 的语义 join 分解（图特有） | 对整条路径的语义谓词（`{{p}}`），每条不同的路径都是一个不同的输入，路径数随跳数爆炸（梵高航线：88,311 条路线，而机场只有 6,072 个）。同一个点在不同路径里还可能得到矛盾的判断（2026-10-06 实测：纽约在一条路线里被判为"有梵高"，在另两条里被判为"没有"）。规划时调用一次 LLM，判断这个谓词能否拆成"每个点（或每条边）都满足 X"或"至少有一个满足 X"：能拆的改写成对每个点的判断（中间点用逐跳条件 `(r, n \| WHERE llm(...))`，起点和终点单独加条件），每个点只问一次；不能拆的（例如整个行程是否合理、转机时间够不够）保留整条路径的判断。设置项可以关掉 | 新的优化规则（`src/optimizer/`），执行部分复用"可变长路径的语义剪枝" |
| **按相似度去重**（可选） | iPDb 代码里的聚类去重 | 用向量索引把近似重复的输入聚成一组，只发代表行，再抽样验证 | 需要 vector 扩展 |
| **覆盖式路线**（可选） | —（图特有） | 梵高航线的扩展版"走遍所有梵高城市"（见 3.7） | 主要在查询和外部算法层面，不一定要改引擎 |

### 验收（结果见 [llm_m3_evaluation.md](../llm_m3_evaluation.md) 第 8 节）
- 语义 join 查询（例如 SemanticMovies 里"评级描述与剧情匹配"，对照 iPDB 的 Q5）在分解前后的调用次数、耗时和 F1。
- 两个语义谓词不同顺序下的调用次数，对照 iPDB 表 8。
- LDBC SNB 上 `KNOWS*1..3` 加每跳语义谓词：比较先枚举路径再判断和在遍历中剪枝的调用次数。
- 梵高航线（OpenFlights）：写法一在"全表求值"和"遍历中剪枝"两种实现下的调用次数；共享缓存前后 `n` 和 `t` 的重复调用；物化和不物化的总代价随查询次数的变化。
- 序列化和属性选择：节点、边、路径三种输入在新旧格式下的 prompt token 数和回答质量；用 mock 模型或请求日志检查发出的内容，确认内部编号和未选择的属性（尤其是 `_gt` 列）不会进入提示词。
- 路径谓词分解：梵高航线上用 `{{p}}` 写的查询在分解前后的调用次数，以及同一个城市在不同路径里判断的一致性；另取几个不能分解的路径问题，确认它们没有被改写。

---

## 5. 贯穿各阶段的评估方案

### 数据集
| 用途 | 数据集 | 说明 |
|---|---|---|
| 单元测试 | 测试文件里建的小图 + mock 模型 | 结果确定、免费、不需要网络，可放进 CI |
| 主要开发和准确率 | SemanticMovies（iPDB 同款数据，已有导入脚本） | 4,999 部电影（带 genre 和 lang 标准答案）、91,258 条评论（带情感标准答案）、17.8 万人；天然有 MANY_ONE 和 MANY_MANY 关系 |
| 图特有优化（M2、M3） | LDBC SNB Interactive，SF0.1（`dataset/ldbc-sf01`，已下载） | MANY_ONE（HAS_CREATOR、REPLY_OF）、多对多（KNOWS、LIKES）、可变长 KNOWS；帖子和评论带文本 |
| 语义 + 路径（M2f、M3） | OpenFlights（待下载） | 约 7 千多个机场、约 6.7 万条航线；导入时去掉城市和国家列，留作标准答案。用于梵高航线场景（3.7） |
| 跨系统对比（可选） | SemBench 的 movie 数据集 | iPDB 论文也用了它 |

实验和验收一律用真实模型（`google/gemini-2.5-flash`，经 OpenRouter）；mock 只用于入库的回归测试。

### 指标
- **LLM 调用次数、token 数**：由 `llm_usage` 提供，是最主要的指标。
- **端到端耗时**。
- **结果质量**：F1 或准确率，与标准答案对比；没有标准答案时，与不做优化的计划的结果对比。注意即使 temperature 为 0，模型在多次运行之间和不同批组成之间也会有少量差异。

### 对比基线
- M1 的"永远下推"（`semantic_placement=pushdown`，`semantic_batching=false`）；
- 关掉或打开 SIP semi-mask；
- iPDB 论文里报告的数字（同一数据集、同类查询）。

---

## 6. 风险和待定事项

| 事项 | 影响的阶段 | 说明 |
|---|---|---|
| 选择率估计不准 | M2c、M3 | 放置和排序决策依赖选择率。第四期改为规划时抽样（32 个随机节点）；样本小，分辨不了很稀有的谓词（0.05% 和 1% 都多半是 0 个通过），多个变量的谓词仍按 10%。在线校正（用执行时的通过率修正）没有做：会让同一个查询的计划随历史变化，不利于复现 |
| 改动 DP 规划器影响现有计划 | M2c | 已处理：DP 本身没有改，新逻辑只在 MATCH 里有带 `isExpensive` 的谓词时启用，`semantic_placement='pushdown'` 保留 M1 行为；完整回归测试中唯一失败的仍是改代码之前就存在的 parquet 测试 |
| 物化和 factorized 执行的配合 | M2b、M2e | M2b 在 planner 里插入 `ACCUMULATE`，FactorizationRewriter 在优化的最后会重新安排 FLATTEN；planner schema 里的"非 flat 组"不代表执行时每次有多行（唯一 join key 只匹配一行），所以 M2b 的判断以"输入是否直接来自节点扫描"为准 |
| 批组成影响答案 | M2 全部 | 同样的输入在不同批里可能得到不同答案；评估时要报告结果差异。M2c 实测：同一个计划跑两次，结果集合的 Jaccard 相似度只有 0.79，和不同放置之间的差异（0.74）差不多 |
| 语义 join 分解的质量损失 | M3 | iPDB 报告 F1 下降约 0.04–0.1；需要设置项让用户选择 |
| 路径谓词分解改变了查询的含义 | M3 | 如果 LLM 把一个不能拆的路径谓词误判为可拆，改写后的结果就不再是用户要问的问题。已按此处理：只在模型明确回答可拆时改写，`EXPLAIN` 显示改写结果，设置项可以关掉。2026-10-07 实测中出现过一次：模型的拆法漏掉了终点条件（它把"中间点"理解成包括终点），改写后的结果多出不该有的路线；已在规划时的提问里写明中间点不含起点和终点（[llm_m3_changes.md](../llm_m3_changes.md) 第 28 节）。这类错误无法完全排除 |
| 批次上下文效应：同一请求里的其他行会改变一行的回答 | M1–M3 | 2026-10-07 实测（[llm_batch_context_experiment.md](../llm_batch_context_experiment.md)）：只换同批的邻居，2.4–4.2% 的项稳定翻转，方向因问题而异。凡是改变批组成的优化在真实模型下都会让少量回答变化；评估需多次运行、换顺序并报告范围，论文里"结果不变"的说法要限定在确定性模型下 |
| 模型输出的不确定性 | 全部 | temperature 设为 0，并用查询内缓存保证同一输入只有一个答案；不同运行之间仍可能有少量差异 |
| 费用 | 全部 | 默认调用上限 `llm_max_calls`；大规模实验前先调高上限；建议给 API key 设额度上限 |

---

## 7. M5：补齐各期留下的缺口（2026-10-07 加入，2026-10-08 确定分期）

M1–M3 每一期都有一些为了控制范围而没有做的情况，记在各期文档的"局限"里。M5 把它们集中起来，在 M3 完成之后处理。编号接在已取消的 M4 之后。2026-10-08 补充了 M3 第四、五期和 M3 评估中发现的问题，并确定分三期进行（见下），完成后做 M5 的整体评估，用 M3 评估的六个查询加上各期新增的查询。

### 第一期：运行时和小修补

| 项 | 来自 | 现状 | 做法 |
|---|---|---|---|
| 逐行重试缺少上下文 | M3 评估 | 批量回复缺了某一行时单独重试这一行；只有一个代码的节点要靠同批的其他行才答得对，单独重试时回答更差 | 缺失的行并进下一批，或者和几个已经回答过的行一起重发，而不是单独发送；用"单独问时答错的机场"验证 |
| `UNWIND`、`SET` 里的 `llm()` 打包 | M2b | 这两种位置的 `llm()` 还不能跨向量打包 | 按 M2b 的方式在它们之前攒批 |
| 答案缓存的维护 | M3 第五期 | 文件只增不减，没有压缩；只能整个清空 | 压缩命令（去掉重复和不再可能命中的答案）；按模型、按问题清空 |
| 模型在同一个名字下变了 | M3 第五期 | 键里只有模型的名字，提供方更新模型时旧答案继续被使用 | 保存答案的时间（接口提供版本号时也保存），可以设置过期时间 |
| 边的端点只在单表时填写 | M3 第一期 | 单独一条边序列化时，`from` / `to` 只在端点只可能属于一张点表时填写 | 序列化时按端点所在的表补上标签和主键 |

### 第二期：代价模型

| 项 | 来自 | 现状 | 做法 |
|---|---|---|---|
| 代价模型知道已有的答案 | M3 第四、五期 | 放置、排序和选择率估计按"要问多少个不同输入"计算，不考虑其中有多少已经由跨表达式共享或答案缓存回答 | 估计输入数时扣除已有答案的比例 |
| 稀有谓词的选择率 | M3 第四期 | 规划时只抽 32 个随机节点，分辨不了都很稀有的谓词（0.05% 和 1% 都估成 1.5%），梵高航线的起点谓词高估约 30 倍 | 样本里通过数很少时追加样本，或者问模型"大约有多少行满足"，再和样本给出的上限结合 |
| 中间点条件的选择率 | M3 第四期 | 递归模式里中间点条件的选择率没有用来估计路径搜索的行数；对整条路径、对两个节点的谓词仍按 10% | 用中间点条件的通过率修正可变长路径每一层的行数 |
| 独立性假设 | M3 第四期 | 样本从整张表取，不考虑同一节点上便宜条件的筛选 | 只在通过便宜条件的行里抽样 |
| 终点条件的搜索方向 | M3 第二期 | 终点条件只在规划器正好朝终点方向搜索时才按需判断；连接顺序的选择不知道按需判断 | 选择连接顺序和搜索方向时考虑按需判断，起点和终点都有语义条件时从更稀有的一边出发 |

### 第三期：图遍历的覆盖面

| 项 | 来自 | 现状 | 做法 |
|---|---|---|---|
| 最短路径类算法的按需判断 | M3 第二期 | SHORTEST、ALL SHORTEST、加权最短路径仍对整张表求值语义节点条件 | 最短路径的搜索也按层先批量判断前沿，和可变长路径相同 |
| 边作为输入时选择带不带端点 | M3 第二期 | 单独一条边（`{{e}}`）总是带上两个端点的标签和主键；递归模式里的边（`(r, n \| WHERE llm('... {{r}} ...'))`）因为扫描时没有端点，整体使用是绑定错误，只能用边的属性 | 在占位符后面加一个选项（2026-10-08 决定）：`{{r}}, INC` 带端点，`{{r}}, EXC` 不带端点。`EXC` 只序列化边的类型和属性，递归模式里可以直接使用；`INC` 在递归模式里需要扫描边时提供端点。不写选项时保持现在的行为（单独一条边带端点） |

### 不做的（2026-10-08 决定）

| 项 | 来自 | 决定 |
|---|---|---|
| 沿边相连的两个变量的连接分解 | M3 第三期 | 不做（收益不确定） |
| 用 `llm_generate` 代替逐个判断 | M2f | 不做（会改变结果，且模型可能列不全） |
| 普通查询用表达式作哈希连接键 | M3 第三期 | 不做（和语义算子无关，牵涉 MERGE 的计划形状） |
| ACYCLIC 的定义 | M2f 梵高航线 | 沿用 Ladybug 的定义（只要求中间点不重复，起点和终点可以和中间点重复），不改成 GQL 的定义；在文档里写清楚 |
| 只读打开时不积累答案 | M3 第五期 | 保持只读不写，也不加允许写的设置项 |

讨论过、但还没决定是否做的图特有功能（不列入 M5）：虚拟边标签（`-[f:LLM 'likely to be friends']->`，编译时调用一次模型翻译成真实的边类型），以及两人之间没有边时由模型判断"可能是朋友"的链接预测。
