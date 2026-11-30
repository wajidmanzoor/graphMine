# LadybugDB 语义算子 M3：改动记录（第一期至第三期）

- 日期：2026-10-06（第一、二期）、2026-10-07（第三期）
- 基线：提交 `07e4101ac1`（"m2 all"）；本文的改动尚未提交
- 计划见 [llm_roadmap.md](llm_roadmap.md) 第 2.3 节（原计划见[archive/llm_roadmap_2026-10-08_full.md](archive/llm_roadmap_2026-10-08_full.md)第 4 节），M1–M2 的总结见 [llm_m1_m2_summary.md](llm_m1_m2_summary.md)；第二期的设计见 [llm_m3_phase2_design.md](llm_m3_phase2_design.md)
- 第 1–10 节是第一期，第 11–23 节是第二期，第 24 节起是第三期（设计见 [llm_m3_phase3_design.md](llm_m3_phase3_design.md)）

## 1. 概述

M3 分四期进行。第一期做三项改动集中在函数层、不影响规划器的改进：

1. **跨表达式共享缓存**：同一条语句里提出同一个问题的多个 `llm()` 表达式共用一个运行时，因此共用缓存、去重和并发上限。
2. **节点、边、路径的结构化序列化**：`{{n}}`、`{{e}}`、`{{p}}` 发给模型的内容改成干净的 JSON，去掉内部编号；单独的一条边带上两个端点的标签和主键。
3. **属性选择**：占位符可以写成 `{{n {.name, .allergens}}}`，只把列出的属性发给模型。

另外有两处顺带的改动：修复了网络连接被服务端关闭时进程被 SIGPIPE 杀死的问题（第 6 节），以及为测试新增了 `mock:echo` 模型（第 7 节）。

## 2. 改动清单

| 文件 | 改动 |
|---|---|
| `src/include/function/llm/llm_runtime.h` | `LlmInputReference`（解析占位符和属性列表）；`LlmPromptTemplate` 增加 `inputNames`（模型看到的输入名）和 `canonicalInstruction`（去掉变量名的指令）；边输入包装结构体的字段名常量 |
| `src/function/llm/prompt_template.cpp` | 占位符解析支持属性列表（花括号配对）；生成输入名和规范化指令；`valueToJson` 增加点、边、路径和边输入包装结构体的序列化 |
| `src/function/llm/llm_functions.cpp` | 属性列表绑定成 STRUCT；单独的边包装成带端点的 STRUCT；`shareRuntime` 在同一条语句内复用运行时；序列化为 `null` 的输入按 NULL 处理 |
| `src/function/llm/llm_runtime.cpp` | 请求里用 `inputNames`；`mock:echo`；请求用的 socket 设置 `SO_NOSIGPIPE` |
| `src/include/binder/expression_binder.h` | `getSharedFunctionState()`：同一条语句内函数绑定之间共享的状态 |
| `src/include/main/client_config.h`、`settings.h`、`src/main/settings.cpp`、`db_config.cpp` | 新设置 `llm_share_cache`（BOOL，默认 true） |
| `test/test_files/function/llm.test` | 新增 `LlmStructuredInputs` 用例 |
| `docs/llm_semantic_operators.md` | 用法说明：输入格式、属性列表、共享缓存、`mock:echo` |

## 3. 跨表达式共享缓存

**问题。** M1 的缓存属于一个绑定后的表达式。梵高航线的直接写法里，路径中间点的条件和终点的条件问的是同一个问题（"这个机场所在的城市是否在欧洲、并且有展出梵高作品的博物馆"），只是一个写 `{{n.code}}`、一个写 `{{t.code}}`，于是两个表达式各自把 6,072 个机场问一遍。

**做法。** 绑定 `llm()` 或 `llm_agg()` 时，计算一个"问题键"，在本条语句的绑定器里查找；已有同样的键就让新表达式的绑定数据指向已有的运行时，否则登记自己的运行时。键由五部分组成：模型配置（含所有设置）、函数种类（逐行或聚合）、规范化指令、输出字段的名字和类型、各输入的数据类型。规范化指令把每个输入写成"位置 + 属性路径"，例如 `{{n.code}}` 和 `{{t.code}}` 都写成 `` `$1.code` ``，所以只差变量名的提示词得到相同的键；输入按第一次出现的顺序编号，因此"比较 a.x 和 b.x"与"比较 b.x 和 a.x"也相同，而两边的行在运行时里本来就按各自的输入顺序排列，语义一致。加入输入的数据类型是为了避免把不同类型的值混在一起，例如两个不同点表的整个节点不会共用答案。共享的运行时同时共享 `llm_max_calls`、并发上限和 `PROFILE` 计数。

绑定器每条语句新建一个，所以共享的范围正好是一条语句；不同查询之间不共享。新设置 `llm_share_cache`（默认开）可以关掉，用于对比实验。

**实测（Gemini 2.5 Flash，梵高航线直接写法，2026-10-06）。**

| | M2f 评估中的同一查询（cost 模式） | 共享缓存 |
|---|---|---|
| 到达模型函数的输入 | 18,216 | 18,216 |
| 实际发给模型的输入 | 18,216 | **12,144**（终点的 6,072 个全部命中缓存） |
| 调用次数 | 1,140–1,156 | **840** |
| prompt / completion token | 约 40 万 / 19.5 万 | **29.2 万 / 13.0 万** |

找到的航线数是 112,011，在评估时三次运行的 88,311–99,253 之外，这反映的是模型回答本身的波动（评估报告第 12.4 节），不是共享造成的：共享只改变哪些输入需要发送，不改变每个输入的答案如何产生。

## 4. 节点、边、路径的结构化序列化

**问题。** 原来点、边、路径都走序列化的默认分支，发出去的是 Ladybug 自己的 `toString()` 文本，例如 `{_ID: 0:1, _LABEL: Product, name: Regular cola, ...}`。其中 `_ID` 这类内部编号对模型没有意义；单独一条边的两个端点只以内部编号出现（`(1:0)-{...}->(1:1)`），模型无法知道它连接的是哪两个点。

**格式。** 现在三种值都序列化成 JSON，并且跳过值为 NULL 的属性：

```json
{"label":"Product","properties":{"name":"Regular cola","category":"drink","sugar_g":39.000000,...}}
{"type":"FLIGHT","from":{"label":"Airport","code":"JFK"},"to":{"label":"Airport","code":"AMS"},"properties":{"flight_no":"KL642",...}}
[{"label":"Airport","properties":{"code":"LAX",...}},{"type":"FLIGHT","direction":"forward","properties":{...}},{"label":"Airport","properties":{"code":"JFK",...}},...]
```

路径按路径顺序交替列出点和边，每条边标明它是顺着路径（`forward`）还是逆着路径（`backward`）。命名路径（`MATCH p = ...`）包含起点和终点；可变长关系变量（`-[r*1..3]->` 里的 `r`）只包含中间点，这时序列以边开头和结尾。方向通过比较边的源点内部编号和相邻点的内部编号得到。

**边的端点。** 边的值本身只有端点的内部编号，没有端点的属性。所以在绑定 `{{e}}` 时，如果它是一条非递归的边，就把它包装成一个结构体 `{__llm_rel: e, __llm_src: 端点, __llm_dst: 端点}`，其中端点是 `{__llm_id: 内部编号, label: 表名, <主键名>: 主键值}`；序列化时识别这个包装，输出 `type`、`from`、`to` 和 `properties`。包装只在两个端点各自只可能属于一张点表时进行。端点不写标签时（例如 `()-[e:FLIGHT]->()`），按边表的（源表，目的表）组合推断：另一端或边表确定之后，常常只剩一张表。对无向模式（`-[e]-`），模式里写在左边的点不一定是存储时的源点，所以序列化时比较内部编号来决定谁是 `from`、谁是 `to`；回归测试里专门检查了从电影一侧匹配影评时，边仍然写成"从影评到电影"。

**去重键的变化。** 序列化结果同时是去重和缓存的键。去掉内部编号以后，所有属性都相同的两个点会共用一个答案。点表都有主键，所以不同的点不会碰撞；属性完全相同的两条平行边共用答案，在语义上也是正确的。

**实测（Gemini 2.5 Flash，小图：3 个商品、4 个机场、3 个航班）。**

| 查询 | 旧格式：prompt token | 新格式：prompt token | 回答 |
|---|---|---|---|
| `{{n}}` 商品是否适合糖尿病人 | 407 | 380 | 相同 |
| `{{e}}` 航班上能否看到日出，并说出航线 | 435 | 446 | 是否看到日出相同；旧格式下模型说不出航线，只能回答航班号（"AA2"），新格式下正确回答 LAX-JFK、AMS-CDG、JFK-AMS |
| `{{p}}` 变长路径是否适合艺术爱好者 | 1,057 | 896 | 相同 |

## 5. 属性选择

**语法。** 占位符可以在变量后面跟一个属性列表：`{{n {.ingredients, .sugar_g}}}`，变量可以是点、边或结构体。列出的属性按顺序组成一个 JSON 对象发给模型，例如 `{"name":"Regular cola","sugar_g":39.000000}`。占位符的结束位置按花括号配对确定，所以 `{{n {.a}}}` 末尾的三个右花括号能被正确解析。

**绑定。** 绑定器对每个属性分别绑定属性表达式（点和边用 `bindNodeOrRelPropertyExpression`，结构体用 `bindStructPropertyExpression`），再用 `struct_pack` 组成一个结构体，字段名就是属性名。属性不存在时沿用 Ladybug 自己的报错（`Cannot find property year for m.`）；对字符串这类没有属性的值写属性列表，或者写成 `{{m {title}}}`（缺少点号），会给出专门的错误信息。

**输入名。** 模型在请求里看到的输入名是去掉属性列表后的变量名（例如 `n`），只有当两个输入的变量名相同时（例如同时写了 `{{n}}` 和 `{{n {.name}}}`），才用完整的写法区分。

**实测。** 商品的例子只发三个属性时，prompt token 从整个节点的 380 降到 280（少 26%），回答相同。这项功能的另一个用途是不把标准答案列或敏感字段发给模型。

## 6. 顺带的修复：网络连接断开时进程被杀死

**问题。** 实验时一条梵高查询的进程以退出码 141 结束，没有任何输出。141 表示进程收到了 SIGPIPE：在 macOS 上，向一个已经被服务端关闭的连接写数据时，系统默认发出 SIGPIPE，直接终止整个进程。用 M2f 时的程序重跑同一查询也一样，说明这不是本期改动引入的，而是运行时一直存在的健壮性问题，只是这次碰上了网络波动。对嵌入式数据库来说，一次网络中断就让宿主进程退出是不可接受的。

**修复。** 请求用的 HTTP 客户端在创建 socket 时设置 `SO_NOSIGPIPE`（在定义了这个选项的平台上），写失败时返回普通的错误，交给已有的退避重试；重试用尽后查询以一个普通的错误结束，进程继续运行。

**验证。** 用一个本地服务模拟"读到请求开头就用 RST 关闭连接"，向它发送一个 40 万字符的提示词：旧程序以退出码 141 结束且没有输出；新程序报出 `llm: request to http://127.0.0.1:18731/v1 failed after 4 attempts: Failed to write connection`，并继续执行了后面的语句。

## 7. 测试工具：`mock:echo`

为了在回归测试里精确检查发给模型的内容，离线模型新增一个变体：模型名为 `mock:echo` 时，STRING 输出直接返回这一行序列化后的全部输入（一个 JSON 数组）。其他输出类型和其他 `mock` 模型的行为不变。

## 8. 验证

- 新增 e2e 用例 `function~llm.LlmStructuredInputs`：点（含 NULL 属性被跳过）、有向边、反向书写的有向边、两端都不写类型的无向边、命名路径（方向为 backward）、属性列表（点和边）、三种错误信息，以及共享缓存打开和关闭时的发送行数（4 个输入，打开时发送 2 个，关闭时 3 个）。
- 原有的 `function~llm`、`optimizer~semantic_placement`、`optimizer~semantic_limit` 和 lambda 函数的用例全部通过。
- 完整回归测试（2026-10-06，`ctest -j 10 --timeout 600`）：2,861 个通过 2,859 个。两个失败里，一个是改代码之前就失败的 parquet 测试（`dictionary_bug~orb383_relationship_projection_obfuscated.AnonymousParquetDeleteReload`）；另一个是 `MultiCopyTest.MultipleNodeGroups` 超时，它在之前两次并行的完整回归里分别用了 715 秒和 483 秒，这次超过了设定的 600 秒上限，单独重跑 9 秒通过。

## 9. 局限

- 边的 `from` / `to` 只在两个端点各自只可能属于一张点表时填写；一个端点可能属于多张表时，只发边本身。
- 属性列表只支持一层属性（`{{n {.a}}}`），不支持 `{{n {.a.b}}}`，也还没有排除某些属性的写法。
- 共享缓存只在一条语句内有效，不跨查询；共享的表达式合用一份调用上限和 `PROFILE` 计数，`PROFILE` 里两个算子显示的是同一份用量。
- 规划器的代价模型不知道共享：第二个表达式的输入会命中缓存，但代价估计仍按它要单独发送计算。

## 10. 复现

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release --target lbug_shell e2e_test -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="function~llm.*"
```

查看任意查询发给模型的内容：把模型换成 `mock:echo`，并把输出声明成一个 STRING，例如 `RETURN llm('mock:echo', 'describe {{e}} {s STRING}')`。

---

# 第二期：路径上的语义条件只判断遍历到的点

## 11. 概述

可变长路径上调用 `llm()` 的条件，以前要么在遍历之前对整张点表求值（路径中间点的条件 `(r, n | WHERE llm(...))`，以及被下推到扫描上的终点条件），要么在连接之后对结果行求值。梵高航线的直接写法因此要判断三次整张机场表（18,216 个输入），而从纽约出发真正走到的机场只有一小部分。第二期让这两类条件只判断遍历真正用到的点：

1. **中间点**：每一跳之前，判断这一跳要扩展的点（上一跳刚走到的点），不通过的点不再往外扩展。
2. **终点**：从每个起点搜索结束后，一次性判断这次搜索走到的终点，写结果时只写通过的终点。

两者共用一个新的执行期组件 `LazyNodePredicate`：它为每个点记录"未判断 / 通过 / 不通过"，在整条语句的所有起点之间共享，所以每个点最多判断一次；判断时按内部编号批量读取属性，用普通的表达式求值器求值，`llm()` 照常经过运行时，去重、缓存、打包、请求池和第一期的共享缓存都自动生效。查询结果和以前完全相同。新设置 `semantic_path_pruning`（默认开）可以关掉，恢复以前的做法。

本期只处理可变长连接（WALK、TRAIL、ACYCLIC）；最短路径类算法（SHORTEST、ALL SHORTEST、加权）保持现状。边上的条件见第 22 节。

## 12. 改动清单

| 文件 | 改动 |
|---|---|
| `src/include/processor/operator/lazy_node_predicate.h`、`src/processor/operator/lazy_node_predicate.cpp`（新） | `LazyNodePredicate`：每张点表一个状态数组；`resolve(点)` 挑出未判断的点，按编号读属性（`NodeTable::lookupMultiple`），每批最多 2,048 个，逐个合取项用 `select` 求值；`passes(点)` 查询结果；`resetForReuse()` 供缓存的计划再次执行。`LazyRelPredicate`（第 22 节）：扫描给定点的边并按边编号批量判断 |
| `src/include/processor/operator/recursive_extend_shared_state.h`、`src/processor/operator/recursive_extend.cpp` | 共享状态里放中间点和终点的 `LazyNodePredicate`；每轮扩展前的回调判断前沿上的点并移除不通过的点；搜索结束后收集可能写出的终点并批量判断；函数链快速路径在有按需条件时不启用 |
| `src/include/function/gds/gds_utils.h`、`src/function/gds/gds_utils.cpp` | `runRecursiveJoinEdgeCompute` 增加可选参数 `prepareIteration`，在每轮扩展当前前沿之前调用 |
| `src/include/function/gds/gds_frontier.h`、`src/function/gds/gds_frontier.cpp` | `FrontierPair::removeFromCurrentFrontier`：让当前前沿上的一个点本轮不被扩展 |
| `src/include/function/gds/rj_output_writer.h`、`src/function/gds/output_writer.cpp`、`variable_length_path.cpp` | 路径输出时检查终点的按需条件 |
| `src/include/planner/operator/extend/logical_recursive_extend.h`、`logical_recursive_extend.cpp` | 逻辑算子带上按需判断的中间点条件和终点条件，`EXPLAIN` 里显示 |
| `src/planner/plan/append_extend.cpp`、`plan_node_semi_mask.cpp`、`src/include/planner/planner.h` | 中间点条件按 AND 拆开：调用 `llm()` 且只引用路径节点的合取项交给 RECURSIVE_EXTEND 按需判断，其余的仍走整表扫描生成 semi-mask 的流水线 |
| `src/include/optimizer/semantic_path_pruning_optimizer.h`、`src/optimizer/semantic_path_pruning_optimizer.cpp`（新）、`optimizer.cpp` | 优化规则：终点的 `llm()` 过滤从终点表的扫描上移到 RECURSIVE_EXTEND |
| `src/processor/map/map_recursive_extend.cpp` | 为按需条件建 `LazyNodePredicate`：收集条件读的属性，按点表建扫描信息（和普通的点表扫描一样处理多表属性的类型转换） |
| `src/include/main/client_config.h`、`settings.h`、`src/main/settings.cpp`、`db_config.cpp` | 新设置 `semantic_path_pruning`（BOOL，默认 true） |
| `test/test_files/function/llm.test` | 新增 `LlmSemanticPathPruning` 用例 |
| `docs/llm_semantic_operators.md` | 用法说明：可变长路径一节、设置表、局限 |
| `src/processor/operator/recursive_extend.cpp`（第 21、22 节） | 多源 BFS 预先按层判断节点、边和终点条件；每轮扩展前批量判断前沿的边 |
| `src/function/gds/variable_length_path.cpp`、`output_writer.cpp`（第 22 节） | 边计算跳过不通过边条件的边；长度下限为 0 时起点的输出（原有问题） |
| `src/expression_evaluator/lambda_evaluator.cpp`、`list_slice_info.cpp`、`src/include/expression_evaluator/lambda_evaluator.h`（第 18 节） | lambda 参数的 state 用 `setState` 切换并由每个 lambda 自己保存（原有问题） |
| `src/binder/bind/bind_graph_pattern.cpp`、`src/binder/expression_visitor.cpp`、`src/function/llm/llm_functions.cpp`（第 22 节） | 递归模式的条件把边当整体使用时报错而不是崩溃 |
| `test/test_files/function/lambda/list_transform.test`、`test/test_files/recursive_join/lower_bound_zero_cycle.test` | 第 18、22 节的回归用例 |

## 13. 中间点：遍历中逐层判断

**以前。** 路径节点条件由规划器生成一条单独的流水线：扫描整张点表 → 过滤 → SEMI_MASKER，在 RECURSIVE_EXTEND 之前执行完，得到一个"路径节点 mask"。对可变长连接，这个 mask 不参与遍历：BFS 照常走到所有可达的点，mask 只在最后写路径时检查中间点。所以条件里有 `llm()` 时，整张表都要问一遍，不管遍历走不走到。

**现在。** RECURSIVE_EXTEND 对每个起点依次做一次 BFS，每一轮从当前前沿扩展出下一层。第 i 轮扩展的是第 i−1 轮刚走到的点，这些点（i ≥ 2 时）就是路径的中间点。所以在第 i 轮开始之前，先取出当前前沿上的所有点（按编号排序，使请求的分批不依赖哈希顺序），交给 `LazyNodePredicate::resolve` 判断，再把不通过的点从当前前沿上移除。规则如下：

- **起点不判断**：第 1 轮扩展的是起点，起点不是中间点。走回起点的路径里（WALK），起点在第 i ≥ 2 层作为中间点出现时照常判断，和以前写路径时的检查一致。
- **不通过的点仍然可以做终点**：它们已经作为"第 i−1 层走到的点"记在 BFS 图里，只是不再往外扩展，和以前"条件只约束中间点"的语义相同。
- **最后一层不判断**：到达长度上限的那一层不会被扩展。
- **写路径时不需要再检查**：被扩展过的点都已经通过，所以路径里出现的中间点都满足条件。
- **每层一个屏障**：一层的新点一起判断，请求是大批次的，可以并发发送；BFS 自身的计算量和模型调用相比可以忽略。

**便宜和昂贵的部分。** 规划时把节点条件按 AND 拆开。调用 `llm()`（`ExpressionVisitor::isExpensive`）、不含子查询、并且只引用路径节点的合取项放进逻辑算子，按需判断；其余合取项仍然用原来的整表扫描生成 semi-mask。执行时，semi-mask 作为预过滤：不在 mask 里的点直接记为不通过，不问模型。例如 `(r, n | WHERE n.country <> 'US' AND llm(...))` 只会问走到的、不在美国的机场。

**共享。** 状态数组属于这条语句的 RECURSIVE_EXTEND，在所有起点之间共享，所以一个机场即使出现在多个起点的搜索里，也只判断一次。RECURSIVE_EXTEND 本身单线程执行（每个起点依次搜索），`resolve` 在两轮扩展之间调用，写结果的多个线程只读状态，所以不需要额外的同步；组件内部仍然加了锁，防止以后被并发调用。

## 14. 终点：搜索结束后批量判断

**以前。** 终点条件（例如梵高查询里的 `llm(... {{t.code}} ...)`）是普通的 WHERE 条件。M2c 的代价模型如果把它下推，它就过滤终点表的扫描，再和 RECURSIVE_EXTEND 的输出按 `t._ID` 做 hash join（semi-mask 再从这一侧限制递归的输出）；这时整张表都要问一遍。第一期的共享缓存让它和中间点共用答案，但整张表还是问了一遍。

**现在。** 新的优化规则 `SemanticPathPruningOptimizer` 在 hash join 的 SIP 之前运行，寻找这样的结构：一个 INNER hash join 按某个点 X 的内部编号连接，一边是"若干 FILTER / PROJECTION + 扫描 X"，另一边（只经过不会改变行之间关系的算子：INNER hash join、PATH_PROPERTY_PROBE、FLATTEN、FILTER、PROJECTION、EXTEND、INTERSECT、CROSS_PRODUCT、SEMI_MASKER）是一个输出点为 X 的可变长 RECURSIVE_EXTEND。找到时，把扫描一侧中"调用 `llm()`、只引用 X、没有子查询、没有 LIMIT"的 FILTER 拿掉，作为终点条件交给 RECURSIVE_EXTEND。两种计划给出相同的行：原来是先算出所有路径再和满足条件的 X 连接，现在是只输出满足条件的终点再和所有 X 连接。

执行时，每个起点的搜索结束后，从 BFS 图里收集可能写出路径的终点：被长度不小于下限的路径走到、并且在终点的 semi-mask 里的点，下限为 0 时再加上起点本身。对这些点批量调用 `resolve`，写结果时只写通过的终点。要判断的点不会超过整张表，所以这个改写不依赖行数估计。

**和中间点共享答案。** 梵高查询里中间点和终点问的是同一个问题，第一期的共享缓存让它们共用一个运行时：一个机场作为中间点判断过，作为终点时直接命中缓存。

**只在已经朝终点扩展时生效。** 改写不改变连接顺序。如果规划器选择从终点一侧出发（例如把 `s.code IN [...]` 的行数估成表的 10%，觉得终点条件更有选择性），终点条件就成了起点条件，仍然在扫描上求值。让代价模型考虑按需判断是后续工作（第 19 节）。

## 15. EXPLAIN 和设置

`EXPLAIN` 在 RECURSIVE_EXTEND 上显示 `Lazy path node predicate: ...` 和 `Lazy output node predicate: ...`。梵高查询的逻辑计划从

```
HASH_JOIN(t)
  HASH_JOIN(s)
    PATH_PROPERTY_PROBE
      RECURSIVE_EXTEND
        DUMMY_SINK ← SEMI_MASKER ← FILTER(llm n) ← SCAN(n, 6,072)
    SEMI_MASKER ← FILTER(llm s) ← SCAN(s)
  SEMI_MASKER ← FILTER(llm t) ← SCAN(t, 6,072)
```

变成

```
HASH_JOIN(t)
  HASH_JOIN(s)
    PATH_PROPERTY_PROBE
      RECURSIVE_EXTEND [Lazy path node predicate: llm n; Lazy output node predicate: llm t]
    SEMI_MASKER ← FILTER(llm s) ← SCAN(s)
  SEMI_MASKER ← SCAN(t)
```

`CALL semantic_path_pruning=false` 恢复以前的计划，用于对比。

## 16. 验证

**新旧结果对比（mock 模型）。** 在 OpenFlights 的一个副本上给机场加一列 `tag`，每 5 个机场有一个是 `'bad'`（共 1,215 个），mock 模型对含 "bad" 的输入回答 true，于是中间点和终点条件的通过率约 20%。用同一个程序分别在 `semantic_path_pruning` 打开和关闭时运行 137 个查询，比较完整的结果（每行的起点、终点、长度和中间点序列，排序后逐行比较）：

- WALK、TRAIL、ACYCLIC × 正向、反向、无向 × 长度下限 0、1、2（上限 3），起点为 JFK；
- 多个起点（JFK、LGA、EWR），以及由 `llm()` 条件选出的起点（冰岛的机场里 tag 为 bad 的）；
- 只有中间点条件、只有终点条件、两者都有、两者都是"便宜条件 AND 昂贵条件"；
- 命名路径、梵高查询的形状（三个条件）、最短路径、整个节点作为输入（`{{n}}`）、同时有边条件和节点条件。

137 个查询的结果全部相同，最大的一个有 115 万行。发给模型的输入数，例如 JFK 出发、`ACYCLIC 1..3`、中间点和终点都有条件时，从 12,144 降到 1,784；只有中间点条件时从 6,072 降到 626。

**回归测试。** 新增 e2e 用例 `function~llm.LlmSemanticPathPruning`：在一个 7 个城市的小图上，检查中间点按需判断（只判断 4 个点，关掉设置时判断 7 个，结果相同）、便宜条件作为预过滤（3 个）、终点条件（10 个输入，其中 6 个是终点）、长度下限为 0 时起点也作为候选终点、无向路径，以及最短路径不受影响。原有的 `function~llm` 用例全部通过。完整回归测试（2026-10-06，`ctest -j 10`）：2,862 个通过 2,861 个，唯一的失败是第一期就记录过的、改代码之前就失败的 parquet 测试（`dictionary_bug~orb383_relationship_projection_obfuscated.AnonymousParquetDeleteReload`）。

**其他检查。** 路径节点属于多张点表、其中一张没有条件引用的属性（按 NULL 处理）；整个节点作为输入；同一条查询在一个连接里执行两次（缓存的计划重新执行时状态数组被清空）。结果都和关掉设置时相同。

## 17. 实测（Gemini 2.5 Flash，2026-10-06）

**梵高航线直接写法。** 同一天、同一个程序，关闭和打开第二期各运行若干次（关闭时就是第一期的行为）：

| | 关闭（2 次） | 打开（3 次） |
|---|---|---|
| 到达模型函数的输入 | 18,216 | 7,600–7,715 |
| 实际发给模型的输入 | 12,144–12,145 | 6,882–6,911 |
| 调用次数 | 905–1,000 | 499–621 |
| prompt / completion token | 29.6 万 / 13.1 万 | 15.9–17.0 万 / 7.3 万 |
| 执行时间 | 73 秒 | 73–94 秒 |
| 通过的终点机场 | 83、73 | 61、55 |

起点条件在两种模式下都对整张表判断（6,072 个），所以打开以后剩下的输入里约 6,000 个是起点，中间点和终点合计只有约 1,600 个（以前是 12,144 个）。设计稿估计的"约 7,000"基本符合。

执行时间没有缩短。关闭时三个整表条件各自用满 64 个并发请求；打开时，每个起点、每一层都要等这一层的判断完成才能继续，第一层只有约 200 个点（13 个请求），用不满并发，于是时间由"起点数 × 层数"轮串行的往返决定。第 21 节把多个起点的同一层合并判断，解决了这个问题（以上数字是合并之前测的）。

**结果的差异来自模型，不是引擎。** 找到的航线数在关闭时为 82,768（起点 EWR、JFK），打开时为 43,215–51,402（起点在一次运行里是 EWR、JFK、NYM、NYO），通过的终点机场也不同。前面 mock 模型的 137 个查询说明，给定相同的回答，两种模式的结果完全相同；差异来自模型对同一个机场给出不同的回答：

- 起点条件在两种模式下的做法完全一样（整表判断），回答仍然在两次运行之间变化（NYM、NYO 有时被算作纽约），这是模型本身的波动；
- 关闭时两次运行的终点数就是 83 和 73。把两种模式找到的终点并集（95 个机场）逐个单独问一次（每个请求只有一个机场）作为参照，关闭时的结果和参照一致 46 个，打开时 54 个；参照本身也不可靠，例如把巴黎奥利（ORY）、伦敦斯坦斯特德（STN）判为否。这个问题按 IATA 代码判断，对 Gemini 2.5 Flash 来说本来就不稳定（M2f 评估里同一查询的航线数在 81,965–112,011 之间）。

**LDBC：从一个人出发、经过中文名的人的三跳朋友链。** 查询为 `MATCH (a:Person)-[k:knows* ACYCLIC 1..3 (r, n | WHERE llm(... {{n.firstName}} 是否常见的中文名 ...))]-(b:Person) WHERE a.id = ... AND llm(... {{b.firstName}} ...)`，起点是名为 Lei 的人（18 个朋友，1–3 跳能走到 1,340 人；全表 1,528 人）。每种模式运行 4 次：

| | 关闭 | 打开 |
|---|---|---|
| 到达模型函数的输入 | 3,056 | 947–978 |
| 实际发给模型的输入（名字去重后） | 587 | 348–359 |
| 调用次数 | 37–53 | 24–56 |
| prompt token | 1.25–1.44 万 | 0.77–1.15 万 |
| 执行时间 | 约 8 秒 | 约 7 秒 |
| 路径数 / 终点人数 | 3,928–3,941 / 147–148 | 2,772–3,142 / 130–146 |

打开以后发给模型的名字少了 40%，但路径数稳定地少一些。为了确认原因，单独做了一个对照实验，不经过路径：把从 Lei 出发两跳内走到的 316 个名字，分别放在"全部 587 个名字"中按批判断，和只在"这 316 个名字"中按批判断。前一种有 37 个被判为中文名，后一种 33 个；从"是"变成"否"的是 Min-Jung、Seung-Won（韩国名）、Yuki（日本名）、Anson、Mee，从"否"变成"是"的是 Cam。也就是说，同一批里中文名较多时，模型对边界情况更严格。打开第二期以后，一个请求里的 16 个名字来自遍历走到的人（这里大多是中文名），批的组成变了，回答随之变化；在这个例子里，变化后的回答反而更准确。这是把多行打包进一个请求带来的效应，第二期改变了打包的内容，但没有改变判断的语义。

## 18. 测试中发现并修复的问题：lambda 读错元素

做新旧对比时，最初用 `list_transform(nodes(f), x -> x.code)` 输出中间点序列，137 个查询里有 78 个在打开和关闭设置时不一致，而且两边都和显式写出的三跳模式 `(a)-[]->(b)-[]->(c)-[]->(d)` 对不上；直接输出 `nodes(f)`、用 `properties(nodes(f), 'code')` 或 `list_extract` 取元素都正确。查下来是 Ladybug 列表 lambda（`list_transform`、`list_filter` 和 `ANY` 等量词）原有的两个问题，和第二期、和 `llm()` 都无关，上游 `main` 也是同样的代码：

1. **结构体字段读错位置。** `x -> x.v` 里 `x` 是结构体（或节点、边）时，`x.v` 的结果就是列表数据向量的字段子向量。lambda 按片求值时只把参数向量自己的 state 换成"这一片的数据偏移"，字段子向量还留在旧 state 上，于是读的是数据向量的第 0..n−1 个元素。被过滤掉一部分行、列表数据超过 2,048 个元素，或者路径节点列表不是从偏移 0 按行存放时，读到的就是别的行的值。
2. **同一个列表上的多个 lambda 互相覆盖 state。** 参数向量就是列表的数据向量，同一个列表上的所有 lambda 共用它；每个 lambda 初始化时把它指向自己的 state，最后初始化的那个生效，其余 lambda 运行时设置的是别人的 state，例如 `x % 2 = 1` 全部返回 False。

修复：换 state 时改用会同步字段子向量的 `setState`；每个 lambda 记住自己的 state，求值前重新挂到共享的数据向量上。新增回归用例 `function~lambda~list_transform.ListLambdaStructFieldsAndSharedLists`。修复后，随机图上 `list_transform` 和 `properties()` 的结果完全一致，航班图上用 `list_transform` 输出的路径在打开和关闭第二期时都和参照一致。详细的分析、复现和验证见英文问题记录 [incidents/2026-10-06-list-lambda-struct-fields-and-shared-lists.md](incidents/2026-10-06-list-lambda-struct-fields-and-shared-lists.md)。

## 19. 局限

- **终点条件只在规划器已经朝终点扩展时按需判断。** 连接顺序和扩展方向仍然由代价模型决定，而代价模型还不知道按需判断的存在；`s.code IN [三个机场]` 这类条件的行数被估成表的 10%，规划器可能从终点一侧出发，这时终点条件仍然对整张表求值。后续可以让放置搜索把"交给 RECURSIVE_EXTEND"作为第三种放法参与比较（设计文档 3.3 节）。
- **起点条件不变。** 起点必须在搜索之前确定，仍然对候选起点逐个判断。
- **最短路径类算法不变。** 它们在扩展邻居时就检查 mask，并且把节点条件也用在终点上（回归用例里有说明），本期仍对整表求值。
- **边条件只在每张边表都有它读的属性时批量判断**，否则仍在扫描时逐个前沿节点判断（第 22 节）；条件不能把边当整体使用（`{{r}}`），只能用它的属性。
- **每层一个屏障。** 每一层要等这一层的判断完成才能继续；一层的点超过 2,048 个时分成几批依次判断（第 21 节）。
- **回答可能和整表判断不同。** 批的组成变了（以前按表的顺序 16 个一批，现在是遍历走到的点按编号 16 个一批），模型对边界情况的回答可能不同，见第 17 节。

## 20. 复现

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release --target lbug_shell e2e_test -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="function~llm.*"
```

对比某个查询打开和关闭第二期时的输入数：在查询前分别执行 `CALL semantic_path_pruning=true;` 和 `CALL semantic_path_pruning=false;`，查询后执行 `CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits;`。`EXPLAIN` 可以看到 RECURSIVE_EXTEND 上的按需条件。

## 21. 补充：多个起点的同一层合并判断

**问题。** 第 17 节的实测里，打开第二期以后执行时间没有缩短：RECURSIVE_EXTEND 对每个起点依次搜索，每个起点的每一层都要等一轮模型请求，一轮里的请求又常常用不满并发。

**做法。** 在逐个起点搜索之前，先从所有起点一起做一次不记录路径的多源 BFS：第 1 层是所有起点的邻居；之后每一层，先判断上一层走到的点，只从通过的点继续扩展。每层走到的点集合，正好是逐个起点搜索时这一层走到的点的并集：每个起点的前沿是"上一层前沿里通过条件的点"的邻居，而取并集对"取邻居"和"按条件筛选"都可以交换。所以多源 BFS 判断的点和逐个起点判断的点完全相同，只是一层只要一轮请求，而不是每个起点、每一层各一轮。终点条件也一样：把各层走到的、长度不小于下限的点合在一起（下限为 0 时加上起点），最后判断一次。之后逐个起点的搜索照常进行，需要的答案都已经在状态数组里，不再调用模型。

几点细节：

- 起点只有一个时不做（没有可以合并的）；有 LIMIT 被下推到 RECURSIVE_EXTEND 时也不做，因为逐个起点的搜索可能提前停止，事先判断会问到用不上的点。
- 多源 BFS 用和逐个起点搜索相同的邻接扫描（同样的方向、边上的便宜条件和终点 mask），所以走到的点集合一致。
- 一层的点超过 2,048 个时，`LazyNodePredicate` 分批判断，每批是一轮请求。

**验证。** 137 个查询的新旧对比全部相同（这一次用 `list_transform(nodes(f), x -> x.code)` 输出中间点序列，同时检验第 18 节的修复）；多起点查询判断的点数和合并之前完全相同（例如三个纽约机场出发、中间点和终点都有条件时都是 1,821 个）。回归用例里加了两个起点的情况（判断 5 个点）。

**耗时（本地模拟模型）。** OpenRouter 的 API key 过期，无法用 Gemini 实测，所以用一个本地的 OpenAI 兼容服务模拟：每个请求固定等待 1 秒，每一行按输入的哈希给出确定的回答（30% 为是），回答和同批的其他行无关。梵高查询的形状，中间点和终点都有条件：

| 起点 | 逐个起点判断（合并前） | 合并判断 | 关闭第二期（整表） |
|---|---|---|---|
| 5 个纽约机场 | 7.1 秒，115 次调用 | **4.1 秒**，112 次 | 6.2 秒，380 次 |
| 荷兰和比利时的 20 个机场 | 7.1 秒，115 次 | **3.1 秒**，111 次 | 6.2 秒，380 次 |

三种做法的结果相同（分别是 129,241 条和 191,771 条路径）。起点从 5 个增加到 20 个，逐个起点判断的时间没有明显增加，因为状态数组在起点之间共享，后面的起点大多直接用已有的答案；真正多出来的请求轮数来自前几个起点。合并以后比整表判断还快，调用次数不到整表判断的三分之一。

## 22. 补充：边条件的批处理

**问题。** 路径上的边条件 `(r, n | WHERE llm(... {{r.role}} ...))` 以前在扫描邻接表时判断：BFS 每扩展一个前沿节点，就对这个节点的边调用一次模型，并在这个线程里同步等待。前沿较小时 BFS 用单线程的稀疏模式，于是每个前沿节点一轮请求，依次进行。在 SemanticMovies 上从 Bess Flowers（63 部电影）出发找两跳合作者，第二层的 58 部电影就是 58 轮串行请求。

**做法。** 和节点条件一样拆分：边条件里调用 `llm()`、只读边的属性、并且图里每张边表都有这些属性的合取项，交给新的 `LazyRelPredicate`；其余合取项（包括便宜的边条件）留在扫描里。每一轮扩展之前（先去掉不通过节点条件的点之后），把前沿上所有点的边扫描一遍，读出边的编号和条件需要的属性，凑满 2,048 条就批量判断一次，按边的内部编号记下结果；扩展时 `VarLenJoinsEdgeCompute` 跳过不通过的边。多个起点时，第 21 节的多源 BFS 每层也先批量判断这一层的边，再沿通过的边走到下一层。每条边在一条语句里最多判断一次。`EXPLAIN` 在 RECURSIVE_EXTEND 上显示 `Lazy path rel predicate: ...`；设置仍是 `semantic_path_pruning`。

**验证。** 给 OpenFlights 副本的航线也加一列 `tag`（每 3 条有一条是 `'bad'`），在打开和关闭设置时运行 168 个查询，比较每行的起点、终点、长度、中间点序列和边编号序列：只有边条件、边条件加中间点条件、边条件加终点条件、"便宜的边条件 AND 昂贵的边条件 AND 节点条件"、三者都有，覆盖 WALK、TRAIL、ACYCLIC、三种方向、长度下限 0、1、2，以及多个起点和由 `llm()` 选出的起点；另有属性列表 `{{r {.tag}}}` 和最短路径。168 个全部相同；节点条件的 137 个查询用最终的程序重跑，也全部相同。回归用例 `LlmSemanticPathPruning` 加了边条件、边条件加节点条件（和关闭时比较）以及整条边的报错。完整回归（包含第 18、21、22 节的全部改动，`ctest -j 10`）：2,864 个通过 2,863 个，唯一的失败仍是改代码之前就失败的 parquet 测试。

**耗时（本地模拟模型，每个请求 1 秒）。** SemanticMovies，从 Bess Flowers 出发的两跳合作者，边条件判断每条演职员记录 `{{r {.role, .note}}}` 是否是银幕上的表演角色：

| | 关闭（每个前沿节点一轮） | 打开（每层一批） |
|---|---|---|
| 执行时间 | 57.5 秒 | **3.1 秒** |
| 调用次数 | 58 | 19 |
| 结果 | 1,514 条路径，1,077 个合作者 | 相同 |

**测试中发现并修复的两个问题。** 第一次对比时有 15 个查询不一致，另有一个查询使进程崩溃，查下来是 Ladybug 原有的两个问题（上游 `main` 相同）：

1. **长度下限为 0 时，起点经环路被再次走到。** 长度为 0 的路径（起点到自身）不会输出；BFS 停留在稀疏模式时，回到起点的环路还会各输出两次。打开第二期以后前沿更小、更常停留在稀疏模式，所以只在打开时出现重复，而长度为 0 的行在两种模式下都缺失。修复：起点就是终点且下限为 0 时总是先写空路径；稀疏模式下起点已经在走到的点里时不再单独写一次。新增回归用例 `recursive_join/lower_bound_zero_cycle.test`（稀疏和稠密两种前沿）。
2. **递归模式的条件把边当整体使用时崩溃。** `(r, n | WHERE r IS NOT NULL)` 或 `llm('...', '{{r}}')` 会在绑定时段错误：递归模式内部的边变量没有端点，收集依赖变量的代码（以及第一期给 `{{r}}` 加端点的代码）直接解引用了空指针。修复：这两处先判断端点是否存在；这类条件改为报明确的绑定错误（"... uses r as a whole. A predicate in a recursive pattern can use the properties of r."）。`r.prop`、`label(r)`、`id(r)`、`{{r {.prop}}}` 不受影响。真正支持整条边需要扫描按方向提供端点编号，留作以后。

详细的分析和复现见英文问题记录 [incidents/2026-10-06-var-length-lower-bound-zero-and-recursive-rel-crash.md](incidents/2026-10-06-var-length-lower-bound-zero-and-recursive-rel-crash.md)。

## 23. Gemini 实测（第 21、22 节之后，2026-10-06）

换了新的 API key 以后，用最终的程序（包含第 18、21、22 节）重新实测，同一时段内关闭和打开交替运行。

**梵高航线直接写法。**

| | 关闭（2 次） | 打开（2 次） |
|---|---|---|
| 执行时间 | 113.7 秒、28.3 秒 | **24.5 秒、14.9 秒** |
| 调用次数 | 776、760 | 428、434 |
| 到达模型函数的输入 / 实际发送 | 18,216 / 12,144 | 7,523–7,669 / 6,817–6,925 |
| prompt / completion token | 29.0–29.3 万 / 13.0–13.1 万 | 16.0–16.3 万 / 7.1–7.2 万 |
| 起点 | EWR、JFK | EWR、JFK |
| 通过的终点机场 / 航线 | 77 / 83,233；85 / 91,044 | 52 / 27,052；62 / 41,097 |

第 17 节里打开以后执行时间没有缩短，这次两次都更快：第 21 节把多个起点的同一层合并判断以后，请求轮数不再随起点数增加。OpenRouter 的延迟在不同时段差别很大（关闭时同一查询两次分别是 114 秒和 28 秒），所以只比较同一时段交替运行的结果。

通过的终点机场在打开时一直较少：本节的 52、62 个，加上第 17 节的 55、61 个；关闭时是 73、77、83、85 个。差别来自模型的回答，而不是引擎（mock 和模拟模型下两种模式结果完全相同），但从 4 + 4 次运行看，它是系统性的，不只是随机波动；原因应该是批的组成不同（见下面的 SemanticMovies）。这个问题没有标准答案，第 17 节的"逐个单独问"参照本身也不可靠，所以无法判断哪种更准。

**SemanticMovies 边条件（第 22 节的查询）。**

| | 关闭（每个前沿节点一轮） | 打开（每层一批） |
|---|---|---|
| 执行时间 | 54.4 秒 | **5.4 秒** |
| 调用次数 | 59 | 20 |
| 发给模型的不同输入 | 280 | 280 |
| 路径 / 合作者 | 1,018 / 715 | 3,618 / 2,363 |

两种模式问的是同样的 280 个不同输入，模拟模型下结果完全相同，但 Gemini 下路径数相差三倍多。统计两种模式下出现在结果路径里的 (role, note) 组合，差别几乎全部来自两个出现次数很多的输入：role 为 NULL、note 为 `(uncredited)`（1,741 条边）和 role 为 NULL、note 为空（540 条边）。关闭时它们被判为否，打开时被判为是。role 为 NULL 的记录有 10.8 万条，本来就无法判断是不是表演角色。把这两个输入单独问（每个请求一行）各三次：前者 2 次否 1 次是，后者 3 次否，和关闭时一致。

关闭时，一个请求里是同一部电影的演职员记录，其中有大量明确的 actor、director 等；打开时，一个请求里是这一层所有电影的记录去重后按编号排列的值。批的组成不同，模型对边界输入的回答就不同。第 17 节 LDBC 的例子里，打开以后的回答更准确；这个例子里，打开以后的回答偏离了单独问时的回答。也就是说，这种效应的方向取决于问题和数据。

**结论。** 第二期的三项优化在两组真实查询上都显著减少了调用和 token，并缩短了执行时间（梵高 1.9–4.6 倍，边条件 10 倍），给定相同回答时结果完全相同。但所有把多行打包进一个请求的做法（M1 起的 `llm_batch_size`）都会让边界输入的回答依赖于同批的其他行，而第二期改变了每批的内容，这种依赖就显现为结果的差异。这是批处理本身的性质。后续的系统实验见 [llm_batch_context_experiment.md](llm_batch_context_experiment.md)：只改变同批的邻居，2.4–4.2% 的项会稳定翻转，不一致率是模型自身随机波动的 2.5–3 倍，方向因问题而异；第二期的批法在"机场是否在欧洲"这个有标准答案的问题上 F1 反而高 0.07–0.08。

# 第三期：规划时调用模型的两项改写

## 24. 概述

设计见 [llm_m3_phase3_design.md](llm_m3_phase3_design.md)。两类语义谓词的输入数随数据规模相乘：对整条路径的判断（`{{p}}`，每条路径一个输入）和对两个不相连变量的判断（每一对一个输入）。很多这样的谓词可以拆成只涉及单个点的谓词，但能不能拆取决于谓词的意思，所以第三期在**规划时**问一次模型：

1. **路径谓词分解**（`semantic_path_decomposition`）：把关于整条路径的条件拆成起点条件、终点条件、所有中间点（或至少一个中间点）的条件和所有边的条件。中间点和边的条件交给第二期，只判断搜索走到的点和边。
2. **语义连接分解**（`semantic_join_decomposition`，iPDB §5.9）：把关于 (a, b) 的条件改写成"从 a 抽出的值 = 从 b 抽出的值"，|A| × |B| 次判断变成 |A| + |B| 次抽取，再由优化器做成以抽取值为键的哈希连接。

按确认的决定：两项默认打开；`EXPLAIN` 也做改写，可以调用模型（回答在进程内跨查询缓存）；"至少一个中间点满足"本期也做；连接分解只处理互不相连的两个变量。

## 25. 改动清单

| 文件 | 改动 |
|---|---|
| `src/include/function/llm/llm_rewrite.h`、`src/function/llm/llm_rewrite.cpp`（新） | 规划时的两个问题：拼请求、要求结构化输出、解析回答、进程内缓存；`mock:decompose` 的固定规则 |
| `src/include/function/llm/llm_runtime.h`、`llm_runtime.cpp` | `LlmRuntime::ask`：发一个任意的系统提示和用户消息，计入调用上限和 `llm_usage()` |
| `src/include/function/llm/llm_functions.h`、`llm_functions.cpp`、`src/function/function_collection.cpp` | 内部函数 `_LLM_CONFIGURED(配置 JSON, prompt)`：用已经解析好的模型配置绑定一个 `llm()` 调用，改写出的新谓词用它继承原调用的配置 |
| `src/binder/bind/read/bind_semantic_rewrite.cpp`（新）、`bind_match.cpp`、`src/include/binder/binder.h`、`src/binder/bind/read/CMakeLists.txt` | 识别两类谓词、提问、绑定新的谓词、修改递归关系的节点和边条件 |
| `src/include/binder/expression/rel_expression.h` | `getRecursiveInfoUnsafe()`：改写需要修改已经绑定的递归关系 |
| `src/binder/expression_visitor.cpp` | `isExpensive` 检查 lambda 体 |
| `src/optimizer/filter_push_down_optimizer.cpp`、`.h` | 调用 `llm()` 的表达式等值条件作为哈希连接的键 |
| `src/include/main/client_config.h`、`settings.h`、`src/main/settings.cpp`、`db_config.cpp` | 新设置 `semantic_path_decomposition`、`semantic_join_decomposition`（BOOL，默认 true） |
| `test/test_files/function/llm.test` | 新增 `LlmPlanTimeRewrites` 用例 |
| `scripts/llm/eval_m3_rewrites.py`、`scripts/llm/planner_log_proxy.py`（新） | Gemini 实测；记录规划时的提问和回答的代理 |

## 26. 规划时的模型调用

**位置。** `Binder::bindMatchClause` 绑定完 WHERE 以后调用 `rewriteSemanticPredicates`。这时 MATCH 的变量都在作用域里，查询图也已经建好。只有 WHERE 里有昂贵的谓词、并且至少一个设置打开时才做：把 WHERE 按 AND 拆开，每个合取项先试路径谓词分解，再试连接分解，改写成功的合取项换成改写结果。改写以后的谓词和用户自己写出来的一样，后面的放置、打包、按需判断和共享缓存照常生效。

**请求。** 用原 `llm()` 的模型配置，系统提示说明这是查询改写任务，"只有对所有可能的输入都给出相同答案时才允许改写，不确定时回答不能拆"。用户消息给出原指令（`LlmPromptTemplate::instruction`，输入名放在反引号里）、每个输入的结构（节点的标签、属性名和类型；路径由哪些点和边组成）、要回答的问题和 JSON 格式。要求严格的结构化输出（可为空的字段用 `["string","null"]`）。请求失败、回答无法解析、模型回答不能拆，或者拆出来的部分全是空的，都不改写，查询照原样执行。

模型写出的条件会被拼进新的 `llm()` 提示词，里面的花括号会被当成占位符或输出声明，所以换成圆括号。

**缓存。** 回答按（模型配置、指令、输入的描述）缓存在进程里，跨查询、跨连接共享：同一个问题每个进程只问一次，`EXPLAIN`、准备语句和重复查询都直接用缓存。"不能拆"的回答也缓存；请求失败不缓存，下次再问。规划时的请求计入 `llm_usage()`（每个问题一次调用）。

**绑定新的谓词。** 新谓词用解析后的表达式（`ParsedExpression`）构造，再交给绑定器绑定。原调用的模型配置在绑定时已经合并了当时的设置（`llm_batch_size` 等）并存成 JSON 字面量，新谓词通过内部函数 `_LLM_CONFIGURED(配置 JSON, prompt)` 原样继承。路径改写里，模式变量在提示词中用固定的名字（`path_start`、`path_end`、`path_node`、`path_edge`、`path_rel`）引用，绑定时临时加进作用域，绑定完恢复（`bindWithAliases`）；查询里已经用了这些名字时不改写。所有新谓词先全部绑定成功，才修改查询；任何一个绑定失败都保持原样。

**测试用的模型。** `mock` 对规划时的问题一律回答不能拆，所以已有的 mock 测试不受影响。`mock:decompose` 按指令里的词给出固定的回答：路径谓词里有 "every node" 拆成起点、终点和中间点条件，"every stop after the start" 拆成终点和中间点条件，"some node" 拆成至少一个中间点满足，"every edge" 拆成边条件；两个变量的谓词里有 " same " 拆成两边各抽取一个键。改写出的条件仍由 mock 回答（BOOLEAN 输入里含 "bad" 为真；STRING 输出取输入的第一个词）。

## 27. 语义连接分解

**识别。** WHERE 的一个合取项是只有一个 BOOLEAN 输出的 `llm()`，它的每个输入只依赖一个模式变量，这样的变量恰好两个（a、b，各自可以有多个输入），并且 a、b 在 MATCH 的不同模式里（规划器会用笛卡尔积组合它们）。

**问模型的问题。** 告诉模型每一侧有哪些输入（名字和类型，节点给出标签和属性），问它：能否只用第一行的输入算出一个值、只用第二行的输入算出一个值，以两者相等作为答案？回答依次给出理由（`reason`）、答案取决于两个值的哪种关系（`comparison`：`equal`、`not equal`、`less than`、`greater than` 或 `other`）、能否拆（`decomposable`），能拆时再给出两边的抽取指令；值的写法不超过 50 种时列出全部写法（`values`），否则为 null。只有 `decomposable` 为真**并且** `comparison` 是 `equal` 时才改写（理由见第 29 节）。

**改写。** 原谓词换成

```
LOWER(_LLM_CONFIGURED(配置, 'L {{x.city}} Answer with exactly one of: v1; v2; ... {value STRING}')) =
LOWER(_LLM_CONFIGURED(配置, 'R {{y.name}} Answer with exactly one of: v1; v2; ... {value STRING}'))
```

两边各只引用一个变量，所以放置、打包和去重照常生效：a 的每个不同输入、b 的每个不同输入各问一次。两边都加 `LOWER`，避免只差大小写的写法对不上。

**提问写法的教训。** 第一版问题只说"能否从两边各算出一个值再比较"，Gemini 对"机场 {{a.code}} 是否位于国家 {{c.name}}"回答不能拆，理由是"需要外部知识才能从 IATA 代码得到国家"。它不知道抽取也由同一个模型完成。现在的问题写明两边的值"由同一个语言模型计算，模型可以使用自己的知识"，并举了机场和国家的例子；同时给出不能拆的例子（"第一个是否比第二个年长""两者是否相似"）。改了以后直接调用 Gemini 检查三个问题：机场和国家可拆，分级说明和剧情可拆并给出了分级的写法列表，"是否年长"不可拆。但第 29 节的系统检查发现，"国家 c 的面积是否大于机场 a 所在国家"仍有 2/3 被拆成"两国面积相等"，于是加了 `comparison` 字段（见上）。

**表达式作为哈希连接的键。** 改写后的等值条件两边都是表达式。原来的过滤下推只在两边都是现成的列时才把"笛卡尔积 + 等值条件"改成哈希连接（`filter_push_down_optimizer.cpp` 里有一个 "expr(left) = expr(right)" 的 TODO），所以改写后仍然先做笛卡尔积再逐对计算等式，虽然模型调用已经只有 |A| + |B| 次，笛卡尔积本身（例如 143 万行）还要算一遍。现在：等值条件两边各自只依赖笛卡尔积的一侧时，在两侧各加一个投影算出它，再按算出的值做哈希连接。

实现时遇到两个问题：

- WHERE 的谓词并不直接在笛卡尔积上面：M2b 为打包插入的 ACCUMULATE，以及中间的 PROJECTION、FLATTEN 把它们隔开，过滤下推到不了笛卡尔积，计划仍是 CROSS_PRODUCT 加 FILTER。现在过滤下推遇到这样的等值条件时，沿 ACCUMULATE、PROJECTION、FLATTEN 往下找到笛卡尔积（`findExpressionJoinCrossProduct`），把这个笛卡尔积单独换成哈希连接（`pushExpressionJoinKey`）。
- 设计里原本把它当作通用的改进，`lower(a.name) = lower(b.name)` 这样的普通查询也用哈希连接。完整回归里因此有 MERGE 相关的用例失败（例如 `merge_tinysnb` 的 Merge3 报 "Found NULL, which violates the non-null constraint of the primary key column"，以及 `MergeOnMatchSetTest`、`unwind` 的用例）：这些查询的计划里本来就有笛卡尔积加表达式等值条件，改成哈希连接以后 MERGE 依赖的计划形状变了。现在只对调用 `llm()` 的（`isExpensive`）等值条件这样做，普通查询的计划和原来一样，这些用例恢复通过。对普通查询做这项优化需要先弄清 MERGE 依赖的是什么，留作以后。

`EXPLAIN` 里，哈希连接两侧的投影显示 `LOWER(_LLM_CALL(...))` 键。

## 28. 路径谓词分解

**识别。** WHERE 的一个合取项是只有一个 BOOLEAN 输出、唯一输入是命名路径的 `llm()`，路径由一个可变长关系和两个端点组成：`p = (a)-[r*l..u]->(b)`。

**问模型的问题。** 给出原指令和路径的结构（长度范围；起点、中间点、终点的标签和属性；边的类型和属性；路径按顺序交替列出点和边），问它能否精确地拆成以下几部分的 AND：起点条件、终点条件、所有中间点（`all`）或至少一个中间点（`any`）的条件、所有边的条件。问题写明中间点严格位于起点和终点之间，不包括它们（见下面的"漏掉终点条件"）。每部分写成关于单个点（或单条边）的是/否问题，"会和这个点的 JSON 一起交给同一个语言模型，模型可以使用自己的知识"。依赖整条路径的问题（长度、站点顺序、站点之间的比较）要求回答不能拆。回答先给理由，再给各部分。

**改写。**

- 起点、终点条件加到 WHERE：`_LLM_CONFIGURED(配置, 'S {{path_start}} {yes BOOLEAN}')`，`path_start`、`path_end` 指向 a、b；
- 所有中间点的条件加到 r 的节点条件（与已有的条件 AND），由第二期的按需判断执行；
- 所有边的条件加到 r 的边条件，输入用边的全部属性 `{{path_edge {.p1, .p2}}}`（递归模式里不能把边当整体使用），由第二期的边条件批处理执行。边没有属性时模型无从判断，不改写。绑定递归关系时已经把边条件复制到了搜索用的 `graphEntry.relInfos[].predicate`，所以这里也要一起更新；
- 至少一个中间点的条件改写成 WHERE 里的 `ANY(path_node IN NODES(path_rel) WHERE _LLM_CONFIGURED(...))`。它不能在搜索中剪枝，但每个不同的点只问一次；
- 原来的 `{{p}}` 条件被替换掉；只有中间点和边的条件时，WHERE 里不剩任何部分，这个合取项直接去掉。

几部分的条件相同时（例如终点和中间点都是"这个机场在欧洲吗"），第一期的共享缓存让它们共用答案。

**顺带的修改：`isExpensive` 检查 lambda 体。** `ANY(x IN ... WHERE llm(...))` 里 lambda 体绑定后不在表达式的子节点里，`ExpressionVisitor::isExpensive` 看不到其中的 `llm()`，所以规划器不把它当作昂贵的谓词，也不为它插入跨向量打包：一个用 `any` 的 Gemini 试验查询里每一行路径发一次请求，超过了 1,000 次的调用上限。改成检查 lambda 体以后，这个查询用 120 次调用完成。

**实测中发现的问题：模型的拆法漏掉了终点条件。** 第一轮 Gemini 实测里，从 JFK 出发 1–3 跳的版本只判断了 785 个机场，和 1–2 跳的版本完全一样，而 1–3 跳应该多判断第三跳走到的终点；结果的精确率也只有 0.824。用 `planner_log_proxy.py` 记录规划时的请求和回答，发现模型回答 `"end": null, "intermediate": "Is this airport located in Europe?"`，理由却写着"拆成对每个中间点和终点的检查"：它把"中间点"理解成包括终点。改写因此只检查中间点，终点不在欧洲的路线也被保留。同样的问题在 1–2 跳的那次运行里没有出现，但这只是因为那次模型碰巧也给出了终点条件；之后用同样的请求再问，1–2 跳也回答 `end: null`。而我直接调用 API 时写的问题和引擎发出的只差一点（指令末尾没有引擎附带的输出名 `` `yes` ``），1–2 跳和 1–3 跳各问 10 次，20 次都给出了终点条件。也就是说，回答对措辞很敏感。

修复：在问题里写明"中间点是严格位于起点和终点之间的点，不包括它们；如果一个条件也要对起点或终点成立，必须同时写进 start 或 end"；并把回答里的 `reason` 放到第一个字段，让模型先解释再填各部分（结构化输出按 schema 的字段顺序生成，之前的理由写在最后，和前面的字段对不上）。改了以后，这个问题在 5 个进程里都给出了终点条件（第 29 节），实测重新运行（第 31 节）。这是模型回答的问题，不是引擎的问题，但它说明规划时的一个错误回答会悄悄改变查询结果：mock 测试覆盖不到这种错误，只能靠 `EXPLAIN` 检查改写结果，或者关掉设置。

**实测中发现的问题：标准答案泄漏。** 第一轮路径实测在 `flights_country.lbdb` 上运行，那里的 Airport 带着标准答案列（`gt_name`、`gt_city`、`gt_country`），而 `{{p}}` 和改写后的 `{{path_node}}` 都会把点的全部属性发给模型，所以模型直接看到了国家。之前的批次上下文实验和第一期以来的机场查询都只发 `{{x.code}}`，没有这个问题。现在路径实测改在只有 `Airport(code)` 和 `FLIGHT` 的副本 `flights_code.lbdb` 上运行，标准答案仍从 `flights_country.lbdb` 读取。

## 29. 规划时的判断是否可靠（Gemini 2.5 Flash，2026-10-07）

规划时的一个错误回答会悄悄改变查询结果，而 mock 测试覆盖不到，所以单独检查了模型的判断：7 个路径问题和 4 个两侧问题，有的可以拆、有的不能，每个问题在不同的进程里各问几次（回答按进程缓存，不同进程互相独立），用 `planner_log_proxy.py` 记录回答。路径问题针对从 JFK 出发 1–3 跳的路径（`flights_code.lbdb`），两侧问题针对 Airport × Country，输入是 `a.code` 和 `c.name`。

问题的措辞经过三版：第一版是第一轮实测用的；第二版写明"中间点不包括起点和终点"（第 28 节）；第三版把 `reason` 放到回答的第一个字段，并给两侧问题加了 `comparison` 字段（第 27 节）。

| 问题 | 应当 | 第二版（3 次） | 第三版（5 次） |
|---|---|---|---|
| 每一站（起点之后）都在欧洲 | 终点 + 所有中间点 | 3 次正确 | 5 次正确 |
| 每一站（起点之后）所在城市都有展出梵高作品的博物馆 | 终点 + 所有中间点 | 3 次不拆 | 4 次正确，1 次不拆 |
| 至少有一个中转站（严格在起点和终点之间）在日本 | 至少一个中间点 | 2 次正确，1 次不拆 | 5 次正确 |
| 从北美出发、到达亚洲 | 起点 + 终点 | 3 次正确 | 5 次正确 |
| 最多换一次国家 | 不拆 | 3 次不拆 | 5 次不拆 |
| 所有机场都在同一个国家 | 不拆 | 3 次不拆 | 5 次不拆 |
| 对游客来说是不是合理的行程 | 不拆 | 3 次不拆 | 5 次不拆 |
| 机场 a 位于国家 c | 拆成两边抽取国家 | 3 次正确 | 5 次正确 |
| 机场 a 和国家 c 在同一个大洲 | 拆成两边抽取大洲 | 3 次正确（带 7 个大洲的写法列表） | 5 次正确（带写法列表） |
| 国家 c 的面积大于机场 a 所在的国家 | 不拆 | **2 次错误地拆成"两国面积相等"**，1 次不拆 | 5 次不拆（`comparison` 为 `other` 或 `greater than`） |
| 国家 c 和机场 a 所在的国家接壤 | 不拆 | 3 次不拆 | 5 次不拆 |

第三版的 55 次回答里，该拆的 30 次里 29 次拆对（1 次梵高问题保守地不拆），不该拆的 25 次全部不拆，没有出现改变查询含义的回答。第二版"面积更大"的两次错误说明，只靠提示词里的反例不够：模型仍会把"比较两个值"当成"两个值相等"。`comparison` 字段让模型必须先说出是哪种比较，引擎只在它是 `equal` 时改写，这是一道结构上的检查。

两点观察：

- 模型写的条件偶尔带上原指令里的输出名，例如 "Is this airport in a city with ...? yes"（原指令在引擎里写成 "... paintings? `yes`"）。不影响执行，只是条件里多一个词。
- 抽取指令常常写成 "... IATA code ${a.code} ..."、"{c.name}"，花括号被换成圆括号以后成为 "$(a.code)"，模型仍然能理解（实测见第 31 节）。

样本很小，只能说明这些问题上的判断稳定，不能说明一般情况。规划时判断的可靠性和措辞有很大关系，这属于模型的问题，按项目的重点不再深入；引擎这边保证的是：判断不明确时不改写，`EXPLAIN` 显示改写结果，可以用设置关掉。

## 30. 验证（mock 和回归）

**回归用例 `LlmPlanTimeRewrites`**（`test/test_files/function/llm.test`，`mock:decompose`）：

- 路径：City/Road 小图上，"every node" 的改写结果和手写的起点、中间点、终点条件完全相同（D|1、F|1、F|2|[D]）；"every stop after the start"（终点 + 中间点）、"some node"（`any`）、"every edge"（带 `{.kind}` 的边条件）各得到预期的行；关闭 `semantic_path_decomposition` 时整条路径判断，结果不同（9 行）。
- 连接：Person(city) × Town(name)，"the same place" 改写成两边各抽取第一个词再比较，结果 p1|Paris、p2|Tokyo、p4|Paris，模型输入 7 个（4 个人 + 3 个镇）；关闭时 12 个输入（每一对一个），结果为空（mock 对整对判断为假）；普通的 `mock` 不改写，也是 12 个输入。
- 普通查询 `lower(x.city) = lower(y.name)` 保持笛卡尔积加过滤，结果正确。

**`EXPLAIN`。** 用 `mock:decompose` 和 Gemini 检查了改写后的计划：中间点条件显示为 `Lazy path node predicate: _LLM_CALL(..., Is this airport located in Europe? {{path_node}} {yes BOOLEAN})`，边条件显示为 `Lazy path rel predicate: ... {{path_edge {.kind}}} ...`，`any` 和终点条件在 FILTER 里，连接改写后是 HASH_JOIN，两侧的 PROJECTION 算出 `LOWER(_LLM_CALL(...))` 键。

**完整回归**（`ctest -j 10`，包含第三期全部改动、把表达式哈希连接限制在昂贵的等值条件以后）：2,865 个通过 2,864 个，唯一的失败仍是改代码之前就失败的 parquet 测试（`AnonymousParquetDeleteReload`）。之后只改了规划时提问的措辞和回答的解析（只影响非 mock 模型），llm、lambda、递归连接的 23 个用例重新运行全部通过。

## 31. Gemini 实测（2026-10-07）

用最终的程序（第三版提问）在同一时段运行两次，每次依次运行连接和路径的各种情况；规划时的回答用 `planner_log_proxy.py` 记录。第一轮实测（第一版提问）的路径结果有标准答案泄漏和漏掉终点条件两个问题（第 28 节），不再使用；它的连接结果在下面作为参考。

**语义连接分解：机场是否位于这个国家。** `MATCH (a:Airport), (c:Country) WHERE llm('Is the airport with IATA code {{a.code}} located in the country {{c.name}}?')`，标准答案是 `Airport.gt_country`。子集：按哈希取 200 个机场，国家限于它们所在的 69 个国家（13,800 对）。全表：6,072 个机场 × 235 个国家（142.7 万对），不分解时约需 9 万次调用，只运行分解后的版本。

| | 子集，不分解（2 次） | 子集，分解（2 次） | 全表，分解（2 次） |
|---|---|---|---|
| 发给模型的输入 | 13,800 | 269（200 + 69） | 6,307（6,072 + 235） |
| 调用次数 | 879、911 | 20、20 | 412、412 |
| prompt token | 42.8–43.3 万 | 0.73 万 | 15.5–15.7 万 |
| 执行时间 | 72.3、51.4 秒 | 22.2、10.1 秒 | 59.0、124.0 秒 |
| F1（精确率 / 召回率） | 0.43（0.53 / 0.36）、0.44（0.62 / 0.34） | 0.40（0.53 / 0.32）、0.52（0.54 / 0.51） | 0.46（0.46 / 0.46）、0.39（0.46 / 0.33） |

调用次数减少约 45 倍，prompt token 减少约 59 倍。两种写法的质量都不高，因为只给了 IATA 代码，很多小机场模型并不认识；分解后的 F1 和不分解的处在同一范围，第一轮也是如此（不分解 0.38，分解 0.55）。分解后的 F1 波动较大，取决于模型在规划时写的抽取指令：四次回答都判断可以拆、`comparison` 为 `equal`，但有的要求"国家的标准英文名"，有的要求"国家的全称"。国家有 235 个，超过 50 种，模型不给写法列表，于是两边对同一个国家可能写出不同的名字（例如全称 "United States of America" 和表里的 "United States"），召回率随之下降：全表的两次运行分别用了"标准英文名"和"全称"，F1 是 0.46 和 0.39。

**路径谓词分解：起点之后的每一站都在欧洲。** `MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..h]->(t:Airport) WHERE s.code = 'JFK' AND llm('Is {{p}} a trip on which every stop after the start is an airport located in Europe?')`，在只有机场代码的 `flights_code.lbdb` 上运行。标准答案是终点和所有中间点的 `gt_country` 都是欧洲国家；路径上有横跨两洲或归属不明的国家（俄罗斯、土耳其等）时，这条路径不计入比较。四次规划时的回答都是"终点 + 所有中间点：Is this airport located in Europe?"。

| | 1–2 跳，不分解（2 次） | 1–2 跳，分解（2 次） | 1–3 跳，分解（2 次） |
|---|---|---|---|
| 候选路径 | 11,984 | 11,984 | 829,516 |
| 发给模型的不同输入 | 11,984（路径） | 785、772（机场） | 983、980（机场） |
| 调用次数 | 749、781 | 53、67 | 129、129 |
| prompt token | 100.1–100.6 万 | 2.6–2.8 万 | 4.2 万 |
| 执行时间 | 45.5、52.8 秒 | 5.7、28.8 秒 | 35.5、17.2 秒 |
| F1（精确率 / 召回率） | 0.91（0.86 / 0.96）、0.92（0.89 / 0.96） | 0.98（0.99 / 0.96）、0.87（0.99 / 0.78） | 0.98（1.00 / 0.97）、0.97（0.99 / 0.95） |

1–2 跳时调用减少 11–15 倍，prompt token 减少 36–38 倍；1–3 跳的 83 万条候选路径不分解时根本无法执行（约 5 万次调用），分解后只判断 980 个机场。分解后精确率一直在 0.99 左右，而整条路径判断的精确率只有 0.86–0.89：模型对一整条路径常常放过其中不在欧洲的站。

分解后的召回率有一次只有 0.78。逐点判断让同一个机场在所有路线里得到同一个答案，这是它的优点，但也让错误集中：一个中转枢纽被错判为"不在欧洲"，经过它的所有路线都会丢失，而且第二期会在搜索中剪掉它，不再往外扩展。整条路径判断的错误则分散在各条路线上。这是模型回答的问题，前面批次上下文实验看到的效应（同一个输入在不同的批里得到不同的回答）在这里被放大了。

第一轮的 1–3 跳只判断了 785 个机场，F1 0.90（精确率 0.82），因为终点条件被漏掉了；现在多判断了第三跳走到的约 200 个终点，精确率回到 0.99 以上。

**其他观察。**

- 1–3 跳时有 22 万行到达终点条件，其中 980 个不同的机场：终点条件是计划顶部的一个 FILTER，对每一行路径查一次缓存，而不是第二期的"按需判断的终点条件"。原因是 M2c 的放置按代价选择了"在连接之后过滤"：它把"在终点表扫描上过滤"估计为判断整张表（6,072 个），不知道第二期会把这个位置的过滤改成只判断搜索走到的点。判断的不同机场数相同，代价只是 22 万次缓存查找。这是第二期已知的局限（放置不考虑按需判断），可以在第四期和选择率估计一起处理。
- OpenRouter 的延迟波动仍然很大（同一个查询两次分别用了 59 秒和 124 秒），执行时间只供参考。
- 规划时的提问本身每个查询一次调用、约 500 个 prompt token 和 100–150 个 completion token，相对于执行时的调用可以忽略。

**没有做的。** 设计里计划的 SemanticMovies"分级说明是否匹配剧情"（对照 iPDB 的 Q5）只在开发时直接调用 API 检查过模型能拆并给出分级的写法列表，没有在引擎里完整运行。

## 32. 局限

- **改写依赖模型的判断。** 模型错误地回答"可以拆"时，改写后的查询问的就不是用户的问题（第 28、29 节各有一个实例，都已通过改进提问避免，但不能排除别的问题上出现）。mock 测试只能检查引擎按回答正确改写，检查不了回答本身。`EXPLAIN` 显示改写后的谓词，两个设置可以分别关掉。
- **回答在进程内缓存，不同进程可能不同。** 同一个问题在一个进程里只问一次，结果稳定；换一个进程可能得到不同的拆法（第 29 节梵高问题 5 次里 1 次不拆）。缓存没有大小上限，也不会过期。缓存键包含完整的模型配置，改了 `llm_batch_size` 之类的设置会重新提问。
- **连接分解的范围。** 只处理恰好两个、互不相连的变量，只做等值比较（和 iPDB 相同）。两个变量沿边相连时（例如影评和它评论的电影）行数已经由边决定，没有做；三个以上变量的谓词也没有做。抽取值的写法不一致时会漏掉匹配；两边都加了 `LOWER`，值的写法不多时让两边从同一个列表里选，但模型给出的列表可能缺少某些值（例如国家的列表超过 50 种时不给）。
- **路径分解的范围。** 只处理由一个可变长关系和两个端点组成的命名路径；条件只能是"每个/至少一个中间点"和"每条边"，"至少一条边"、"恰好一个点"之类没有做。"至少一个中间点"不能在搜索中剪枝。边条件要求边有属性，并且每张边表都有这些属性（第二期的要求）。
- **表达式哈希连接键只用于调用 `llm()` 的等值条件。** 普通的 `lower(a.x) = lower(b.y)` 仍是笛卡尔积加过滤（第 27 节）。
- **规划时用原调用的模型。** 不能为规划时的问题单独指定一个更强的模型。
- **模型写的条件里的花括号换成圆括号。** 例如 "${a.code}" 变成 "$(a.code)"，模型仍能理解，但提示词不如原来干净。

## 33. 复现

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release -j 10

# mock 回归用例
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*"

# 只有机场代码的航线图（从 flights_country.lbdb 导出）
D=~/lbug_data/m2f
printf "COPY (MATCH (a:Airport) RETURN a.code) TO '$D/code_airports.csv' (header=false);\nCOPY (MATCH (a:Airport)-[:FLIGHT]->(b:Airport) RETURN a.code, b.code) TO '$D/code_flights.csv' (header=false);\n" \
    | build/release/tools/shell/lbug $D/flights_country.lbdb -b -r
printf "CREATE NODE TABLE Airport(code STRING PRIMARY KEY);\nCREATE REL TABLE FLIGHT(FROM Airport TO Airport);\nCOPY Airport FROM '$D/code_airports.csv' (header=false);\nCOPY FLIGHT FROM '$D/code_flights.csv' (header=false);\n" \
    | build/release/tools/shell/lbug $D/flights_code.lbdb -b

# 记录规划时提问的代理，然后运行实测（需要 OPENROUTER_API_KEY）
R=$D/results/m3_phase3
python3 scripts/llm/planner_log_proxy.py --port 18111 --log $R/planner_log.jsonl &
python3 scripts/llm/eval_m3_rewrites.py --lbug build/release/tools/shell/lbug \
    --db $D/flights_country.lbdb --path-db $D/flights_code.lbdb --out $R \
    --experiments join,path,planner --base-url http://127.0.0.1:18111/v1 \
    --planner-log $R/planner_log.jsonl
```

`flights_country.lbdb` 是 `flights.lbdb` 加上 `Country(name)` 表（235 个国家，取自 `gt_country` 的不同值）。结果在 `~/lbug_data/m2f/results/m3_phase3/`：`results_round1_*.json` 是第一轮（第一版提问、路径实测有标准答案泄漏），`results_planner_v2.json`、`results_planner_v3.json` 是第 29 节的两版，`results_final_*.json` 是第 31 节。

# 第四期：语义谓词的选择率估计，以及放置考虑按需判断

## 34. 概述

设计见 [llm_m3_phase4_design.md](llm_m3_phase4_design.md)。第四期解决代价模型里的两个盲点：

1. **选择率一律按 10%。** 现在规划之前对只读一个节点的语义谓词抽样：随机取 32 个节点，用这个谓词判断，估计它能留下多少行。估计值用于多个语义谓词的先后顺序、谓词之后的行数，以及 LIMIT 下要读多少行。
2. **放置不知道第二期的按需判断。** 路径终点上的语义谓词放在终点表的扫描上时，第二期只判断搜索走到的终点，但代价模型按判断整张表来估，于是把它挪到连接之后。现在代价模型识别这种情况，按"走到的不同终点数"估计。

和第三期一样默认打开，`EXPLAIN` 也会抽样（结果按数据库缓存）；`semantic_selectivity_samples` 设为 0 时回到固定的 10%。

## 35. 改动清单

| 文件 | 改动 |
|---|---|
| `src/include/processor/operator/lazy_node_predicate.h`、`.cpp` | `LazyNodePredicate::create`（从 `map_recursive_extend.cpp` 移过来）；`sampleNodePredicate`：对随机节点判断谓词，返回通过数和判断数 |
| `src/processor/map/map_recursive_extend.cpp` | 改用 `LazyNodePredicate::create` |
| `src/planner/plan/plan_semantic_selectivity.cpp`（新）、`plan_read.cpp`、`src/include/planner/planner.h`、`CMakeLists.txt` | `Planner::estimateSemanticSelectivities`：规划 MATCH 之前为符合条件的谓词抽样 |
| `src/include/planner/join_order/cardinality_estimator.h`、`.cpp` | 保存选择率；`estimateFilter` 用它；`orderPredicatesForEvaluation` 按"不同输入数 / (1 − 选择率)"排序 |
| `src/planner/plan/plan_semantic_placement.cpp` | LIMIT 封顶用估计的选择率；识别会变成按需判断的终点谓词 |
| `src/include/planner/operator/extend/logical_recursive_extend.h`、`.cpp`、`src/optimizer/semantic_path_pruning_optimizer.cpp` | 寻找可变长 RECURSIVE_EXTEND 的函数抽成 `LogicalRecursiveExtend::findVarLenExtendProducing`，优化器和代价模型共用 |
| `src/include/main/database.h`、`src/main/database.cpp` | 每个数据库的估计缓存 |
| `src/function/llm/llm_table_functions.cpp`、`llm_functions.h`、`function_collection.cpp` | `CALL semantic_selectivity()`：列出缓存的估计 |
| `src/include/main/client_config.h`、`settings.h`、`src/main/settings.cpp`、`db_config.cpp` | 新设置 `semantic_selectivity_samples`（UINT64，默认 32） |
| `test/test_files/function/llm.test` | 新增 `LlmSelectivityEstimation`；已有的四个用例和放置单元测试关掉抽样（见第 38 节） |
| `scripts/llm/eval_m3_selectivity.py`（新） | Gemini 实测 |

## 36. 规划时抽样估计选择率

**哪些谓词。** `Planner::planMatchClause` 在规划之前调用 `estimateSemanticSelectivities`。对 WHERE 的每个合取项：调用昂贵函数、只依赖一个变量、这个变量是查询图里的节点、不含子查询，并且节点的表都在本地存储里（不是附加的数据库）。依赖多个变量的谓词（例如对整条路径的判断）仍按 10%。只有一个节点、没有关系、最多一个这样的谓词时不抽样：没有任何决策依赖这个估计。

**怎么抽样。** `sampleNodePredicate` 在节点所有表的行里不放回地随机取 K 个位置（默认 32），跳过已删除的行；表里的行不超过 K 时全部取。然后用 `LazyNodePredicate`（第二期）读出这些节点的属性、求值这个谓词。谓词按原样求值，所以 `llm()` 走的是本条语句的运行时：抽样问过的答案留在缓存里，执行时同样的节点不再问。谓词放在扫描上时抽样不多花调用；放在别处时最多多问 K 个输入。选择率 = (通过数 + 0.5) / (判断数 + 1)，加 0.5 是为了样本里一个都没通过时不估成 0。抽样出错（例如网络不通）时不估计，按 10% 规划，查询执行时自己会报错。

随机数的种子由谓词、表和样本数决定，用 FNV-1a 哈希（`std::hash` 在不同的标准库里结果不同），位置用 `mt19937_64` 取模（`uniform_int_distribution` 在不同的标准库里结果也不同），所以同一个查询在任何平台上都抽到同样的节点，回归测试的数字可以写死。

**缓存。** 估计按（谓词的文本、表名和行数、样本数）存在数据库对象上（`Database::getSemanticSelectivity` / `setSemanticSelectivity`），同一个数据库上重复的查询、`EXPLAIN` 和准备语句不再抽样；表的行数变了就重新抽样。缓存放在数据库对象上而不是进程里，所以测试里新建的数据库不会用到别的数据库的估计。`CALL semantic_selectivity() RETURN *` 列出所有估计（谓词、表、样本数、通过数、选择率）。

**用在哪里。**

- `CardinalityEstimator::estimateFilter`：有估计的谓词，过滤之后的行数 = 输入行数 × 选择率。规划器和优化器（`appendFiltersStatsAware`、`CardinalityUpdater`）用的是同一个估计器，所以两边一致。
- `orderPredicatesForEvaluation`：语义谓词之间按 `不同输入数 / (1 − 选择率)` 从小到大排。先执行 p1 再执行 p2 的代价是 c1 + s1·c2，p1 在前更好当且仅当 c1/(1 − s1) < c2/(1 − s2)，代价用不同输入数表示；两者的不同输入数都未知时，更稀有的在前。没有估计时选择率都是 10%，顺序和以前相同。
- `estimateInputCost` 的 LIMIT 封顶：`2 × LIMIT / 估计的选择率`。

## 37. 放置考虑按需判断的终点

第二期的 `SemanticPathPruningOptimizer` 把满足以下条件的过滤改成 RECURSIVE_EXTEND 上"按需判断的终点条件"：过滤在一个内连接的一侧，这一侧只有过滤和投影，下面是终点的扫描，连接键是终点的内部编号，另一侧经过不改变行之间关系的算子到达一个输出点正是这个终点的可变长 RECURSIVE_EXTEND。M2c 的代价模型在比较放置时看的是规划器的候选计划，原来把这样的下推谓词按"扫描的全部行"估计输入数。

现在 `collectSemanticFilters` 对每个在扫描上的语义过滤，沿计划从根往下检查同样的条件（`getLazyOutputRows`，寻找 RECURSIVE_EXTEND 的函数和优化器共用）。满足时，下推的输入数取"搜索的路径数在终点表里的不同值个数"和原来估计的较小者。这和上拉时（连接之后）的输入数估计用的是同一个公式，于是两种放法的输入数相同，连接代价更低的下推胜出，终点谓词就留在扫描上，被改成按需判断。只在 `semantic_path_pruning` 打开时这样估计。

为什么值得：两种放法判断的不同终点相同，但上拉以后行是一条条路径，按 morsel 分给各个线程，每个 morsel 里没问过的终点只有几个，发出去的批常常凑不满。第三期的 1–3 跳查询（第 31 节）实测，判断的不同机场都是约 990 个，上拉 128–135 次调用，按需判断 64–65 次。

## 38. 测试

**已有测试。** 抽样会改变两类已有测试的结果：

- 很多用例检查 `llm_usage()` 的精确数字。抽样的输入也计入用量（这是真实的代价），测试里的表又很小（不超过 32 行时整张表都被抽样），所以 `input_rows` 等数字变了。
- 放置单元测试 `CostMixesPlacementsOfSeveralPredicates` 的计划变了：mock 模型对"剧情是否关于犯罪"一律回答否，抽样估计为 1.5%，于是"两个谓词都上拉"和预期的"电影谓词在扫描上、影评谓词上拉"估计的模型输入几乎相同（按手算约 576 对 579，差别只来自小基数取整成整数），选哪个取决于这点噪声。实际执行两者都只判断 499 部电影，模型代价相同。

这些测试检查的是 M2、第二期的逻辑在固定 10% 下的行为，所以在 `semantic_placement.test`、`semantic_limit.test` 和 `llm.test` 的 `LlmSemanticOperators`、`LlmSemanticPathPruning` 开头，以及放置单元测试的 `SetUp` 里设置 `semantic_selectivity_samples=0`，并写明原因。

**新用例 `LlmSelectivityEstimation`**（mock 模型，答案含 "bad" 为真）：

- Item 表 1,000 行，a 列 5% 含 "bad"、1,000 个不同值，b 列 50% 含 "bad"、700 个不同值。两个谓词各读一列。不抽样时 b（不同值更少）在前：1,000 + 500 = 1,500 行到达模型；抽样时按 1,000/0.95 < 700/0.5，a 在前：32 + 32 个样本，加上 1,000 + 50 = 1,114 行；同一个查询再运行一次不再抽样：1,050 行。
- 可变长路径：从 0 号点出发 1–2 跳的 15 条路径终止于 7 个不同的点，终点谓词留在扫描上、被按需判断，7 行到达模型；强制上拉时 15 行。
- `CALL semantic_selectivity()` 列出两个估计：a 的 32 个样本 0 个通过（估计 0.015），b 的 11 个通过（0.348）。

写这个用例时发现，不抽样时两个谓词的顺序由不同值个数的统计决定，而这个统计是近似的（900 和 1,000 个不同值时顺序反过来），所以用例里把差别拉大到 700 对 1,000。

**回归。** 完整回归（`ctest -j 10`，第四期除 `semantic_selectivity()` 以外的全部改动）：2,871 个通过 2,870 个，唯一的失败仍是改代码之前就失败的 parquet 测试。加上 `semantic_selectivity()` 以后，llm、放置、LIMIT、lambda、递归连接相关的 39 个用例全部通过。

## 39. Gemini 实测（2026-10-07）

用 `scripts/llm/eval_m3_selectivity.py`，每个查询关掉抽样（`semantic_selectivity_samples=0`，即固定的 10%）和打开（32）交替运行两次。

**两个谓词的顺序。** SemanticMovies 里 2001 年的 2,941 条影评，同时要求"表达了负面看法"和"谈到了电影的配乐"。两个谓词都读 `{{r.text}}`，不同输入数相同；没有估计时按名字排序，"Does ... negative" 排在 "Is the music ..." 前面，于是常见的那个先执行。

| | 关掉抽样（2 次） | 打开抽样（2 次） |
|---|---|---|
| 调用次数 | 309、308 | 228、230 |
| 到达模型函数的输入 | 4,272、4,273 | 3,056、3,056（含 64 个抽样输入） |
| prompt token | 19.0 万 | 13.8 万 |
| 执行时间 | 28.8、53.8 秒 | 29.6、50.3 秒 |
| 结果行数 | 24、26 | 22、21 |

"负面"通过约 45%（1,331 条），所以先执行它时"配乐"还要判断 1,331 条；先执行"配乐"时"负面"只判断几十条。调用减少 26%，prompt token 减少 28%。执行时间没有缩短：两个谓词依次执行，轮数相同，时间主要由 OpenRouter 的延迟决定（同一设置两次分别是 29 秒和 54 秒）。结果行数在 21–26 之间波动，是模型对边界输入的回答随批的组成变化（第 23 节），两个谓词的 AND 在逻辑上和顺序无关。

**放置考虑按需判断的终点。** 第三期的 1–3 跳查询（从 JFK 出发，起点之后每一站都在欧洲，在 `flights_code.lbdb` 上），默认设置：

| | 第四期之前的程序（同一天，2 次） | 第四期（2 次） |
|---|---|---|
| 终点谓词 | 连接之后的 FILTER | 按需判断（`Lazy output node predicate`） |
| 调用次数 | 135、128 | 66、65 |
| 发给模型的不同输入 | 980、990 | 1,005、996（含抽样） |
| prompt token | 4.3、4.2 万 | 3.3 万 |
| 执行时间 | 52.1、16.4 秒 | 13.0、16.9 秒 |

强制下推（`semantic_placement='pushdown'`）在第四期之前也是 64–65 次调用，和第四期的默认计划相同。不同输入数多了约 15 个：终点谓词的抽样有一部分机场不是搜索走到的终点。

**梵高航线（检查有没有变差）。** `flights.lbdb` 上的直接写法，三个语义谓词（起点、每个中间点、终点）。两种设置下的计划相同：起点谓词在扫描上，中间点和终点按需判断。调用次数 432–437 对 433–436，prompt token 都是 16.2–16.4 万，没有差别。起点谓词判断整张表，抽样的 32 个机场正好被执行复用。

**抽样本身的代价。** 每个被抽样的谓词多出约 2 次调用（32 个输入，每批 16 个），在规划时进行，编译时间多约 1 秒；谓词判断整张表时这些答案全部被执行复用。估计按数据库缓存，同一个数据库上再运行同一个查询不再抽样。

## 40. 局限

- **样本小。** 32 个样本分辨不了都很稀有的谓词（0.05% 和 1% 多半都是 0 个通过，估计都是 1.5%）。梵高航线实测：起点谓词"服务纽约的机场"（3/6,072）0/32，估计 1.5%，比 10% 准，但仍高估 30 倍；终点谓词"在欧洲并有梵高作品"1/32，估计 4.5%（M2f 时模型对全表的回答约 113/6,072 = 1.9%）。两个谓词的抽样共 4 次调用、64 个输入。
- **只估计只读一个节点的谓词。** 对整条路径、对两个节点的谓词仍按 10%；递归模式里中间点条件的选择率没有用来估计路径搜索的行数（RECURSIVE_EXTEND 的行数估计本身也很粗）。
- **独立性假设。** 样本从整张表里取，不考虑同一个节点上便宜条件的筛选，也不考虑多个语义谓词之间的相关性。
- **没有在线校正。** 执行时其实知道每个谓词的真实通过率，可以用来修正估计；没有做，因为那样同一个查询的计划会随运行历史变化，不利于复现和测试。
- **排序的代价用不同输入数表示。** 不同输入数来自近似的统计（第 38 节），两个谓词的不同输入数接近时，排序可能被统计误差左右。
- **抽样的答案只在本条语句里复用。** 缓存在数据库上的是估计值，不是答案；下一条语句如果判断同样的节点，要重新问。

## 41. 复现

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*:*semantic_placement*:*semantic_limit*"
build/release/test/planner/planner_tests --gtest_filter="SemanticPlacementTest.*"

# Gemini 实测（需要 OPENROUTER_API_KEY）
python3 scripts/llm/eval_m3_selectivity.py --lbug build/release/tools/shell/lbug \
    --movies ~/lbug_data/semantic_movies.lbdb --flights ~/lbug_data/m2f/flights.lbdb \
    --out ~/lbug_data/m2f/results/m3_phase4
```

三跳查询的数字用第 31 节的 `eval_m3_rewrites.py --experiments path` 或直接在 shell 里运行；结果在 `~/lbug_data/m2f/results/m3_phase4/`。

# 第五期：语义结果物化——跨语句保存模型的答案

## 42. 概述

设计见 [llm_m3_phase5_design.md](llm_m3_phase5_design.md)。路线图里的"语义结果物化"原本的设想是把抽取出的属性写成新列、把语义连接的结果写成新的边。用 Cypher 已经能手工做到（`ALTER TABLE` 加列，`WITH n, llm(...) AS v SET n.x = v`），但要用户改写查询、自己判断什么时候值得物化，数据改了还要自己更新。确认的方向（2026-10-07）是让数据库自己保存模型的答案：每个答案按（问题，输入内容）存进数据库旁边的文件，以后的语句和进程直接复用，查询不用改。设置 `llm_persistent_cache`，默认打开。

## 43. 改动清单

| 文件 | 改动 |
|---|---|
| `src/include/function/llm/llm_answer_store.h`、`src/function/llm/llm_answer_store.cpp`（新） | 答案缓存：键（SHA-256 的前 128 位）、读入文件、查找、追加（一次 `write`）、清空 |
| `src/include/function/llm/llm_runtime.h`、`llm_runtime.cpp` | 运行时持有缓存和键的前缀；`resolve` 先查语句内缓存，再查答案缓存，模型的新答案写回；`stored_hits` 计数；`outputsFromJson` / `outputsToJson`：模型回复和保存的答案共用一种"输出对象"格式 |
| `src/function/llm/llm_functions.cpp` | 绑定 `llm()` / `llm_agg()` 时把数据库的答案缓存交给运行时；`PROFILE` 增加 `stored_hits` |
| `src/include/main/database.h`、`src/main/database.cpp` | 每个数据库一个答案缓存，第一次使用时创建 |
| `src/function/llm/llm_table_functions.cpp`、`llm_functions.h`、`function_collection.cpp` | `llm_usage()` 增加 `stored_hits` 列；`CALL llm_answers()`、`CALL llm_clear_answers()` |
| `src/include/main/client_config.h`、`settings.h`、`src/main/settings.cpp`、`db_config.cpp` | 新设置 `llm_persistent_cache`（BOOL，默认 true） |
| `test/test_files/function/llm.test`、`test/planner/semantic_placement_test.cpp`、`semantic_placement.test`、`semantic_limit.test` | 新增 `LlmAnswerStore`、`LlmAnswerStoreReload`；检查精确用量的已有用例关掉答案缓存 |
| `scripts/llm/eval_m3_answer_store.py`（新）；其他评估脚本 | 实测；以前的评估脚本都关掉答案缓存，保证每次测量从零开始 |

## 44. 做法

**键。** 一个答案的键是下面几部分的 SHA-256（取前 128 位，32 个十六进制字符）：模型、接口地址、temperature；任务种类（`llm()` 或 `llm_agg()`）；第一期的规范化指令（变量名换成位置，所以 `{{n.code}}` 和 `{{t.code}}` 是同一个问题）；输出字段的名字和类型；以及这一行发给模型的输入，即语句内去重用的那个 JSON。批大小、并发、调用上限、超时不进键，它们不改变问的是什么。

**不会用到过时的答案。** 输入的内容在键里：节点的属性改了，序列化就变了，旧答案不再被用到；新插入的节点是新键；提示词、输出类型、模型任何一项改了也是新键。唯一发现不了的是模型提供方在同一个名字下换了模型，为此提供 `llm_clear_answers()`。旧答案不会被删除，只是不再被用到，文件不压缩。

**文件。** 磁盘数据库的答案存在 `<数据库文件>.llm_answers`：第一行是版本标记 `lbug-llm-answers 1`，之后每行一个答案，`<键>\t<答案的 JSON>`。答案的 JSON 是模型回复里这一行的输出对象，例如 `{"yes":true}` 或 `{"genre":"plot","words":13,"tags":[...]}`，读回时和解析模型回复用同一个函数（`outputsFromJson`），所以 STRUCT、LIST 等输出类型都能原样还原。第一次用到时整个文件读进内存的哈希表；之后每次 `resolve` 拿到一批新答案，就用一次 `write`（`O_APPEND`）追加到文件末尾，多个进程同时追加也不会交错。读的时候跳过格式不对的行（例如进程中途退出留下的半行）和版本不对的文件。内存数据库没有文件，答案只存在内存里，在数据库对象的生命周期内跨语句复用。测试框架每次删除整个数据库目录，旁边的答案文件也一起删除，测试之间不会互相影响。

为什么不存成数据库里的一张表：`llm()` 多半在只读查询里执行，写表要在只读事务中间另开写事务，会和用户的事务争锁，也不能用在只读打开的数据库上。答案只是缓存，丢了可以重新问，不需要事务保证。

**只读打开时**只读不写。评估脚本都用只读方式打开数据库，并且显式关掉答案缓存。

**运行时。** `LlmRuntime::resolve` 对每一行：先查本条语句的缓存；没有就查答案缓存，命中时直接作为答案（同时放进语句内缓存，计入 `stored_hits`）；剩下的才去重、打包、发给模型。模型的答案回来以后，成功的部分（不为 NULL）写进答案缓存，一批一次写入。`llm_agg()` 的输入是一组值的列表，同样适用。第四期规划时的抽样也是普通的 `llm()` 求值，所以它的答案同样被保存；`llm_generate` 和第三期规划时的问题不保存。

**观测和控制。** `llm_usage()` 新增最后一列 `stored_hits`；`PROFILE` 的 `LlmUsage` 行在 `rows_sent` 之后增加 `stored_hits`。`CALL llm_answers() RETURN *` 返回答案数和文件路径（内存数据库为 NULL），`CALL llm_clear_answers()` 清空并删除文件，返回清掉的答案数。`CALL llm_persistent_cache=false` 关掉时既不读也不写。

**实现中发现的问题。** 第一版求键时把 `SHA256::finishSHA256` 的输出当成 32 字节的原始哈希，再转一次十六进制；实际上它已经输出 64 个十六进制字符，写进 32 字节的缓冲区造成栈溢出。测试时从文件里看到键是"十六进制的十六进制"才发现，已改正。另外 `jsonToValue` 不支持 STRUCT，第一版保存多输出的答案后读回来字段全是空的；改为和解析模型回复共用 `outputsFromJson`。

## 45. 测试

**新用例**（mock 模型）：

- `LlmAnswerStore`：40 个节点，第一次 40 个输入发给模型；同一个查询再运行，0 次调用、40 个 `stored_hits`；换变量名、只查前 8 个节点的查询，8 个命中；改一个节点的文本、插入一个节点以后再运行，只有这 2 个发给模型，其余 39 个命中；换一个问题不命中；关掉设置时不命中；`llm_answers()` 返回 83（第一个问题 42 个、第二个 41 个），清空以后重新全部发给模型。
- `LlmAnswerStoreReload`（只在磁盘数据库上运行）：运行一次，`-RELOADDB` 重新打开数据库，再运行，0 次调用、40 个命中。
- 内存数据库模式（`IN_MEM_MODE=true`）下 llm 的用例也全部通过（重新打开的用例跳过）。

**已有测试。** 很多用例在同一个用例里用不同的设置重复同一个查询，比较用量；有了答案缓存，后面的查询会命中。这些用例检查的是各项优化本身的用量，所以和第四期一样在开头关掉答案缓存（`semantic_placement.test`、`semantic_limit.test`、`llm.test` 的四个用例、放置单元测试的 `SetUp`），失败的只有用量数字，答案都正确。

**回归。** 完整回归（`ctest -j 10`，第五期全部改动）：2,871 个通过 2,870 个，唯一的失败仍是改代码之前就失败的 parquet 测试。

**顺带发现并修复的显示问题。** 准备 M3 评估时，SemanticMovies 合作者查询的 `EXPLAIN` 里没有 `Lazy path rel predicate`，看起来像第二期的边条件批处理失效了。在规划器里加调试输出，发现谓词通过了所有检查；用 mock 模型比较打开和关闭时的调用次数（20 对 59，和第 22 节相同），确认它确实被按需判断。问题出在 Ladybug 自带的计划打印器：它按逗号把参数拆成多行，遇到 `(` 而没有 `)` 的一段就当作函数调用的开始，遇到下一段带 `)` 的就结束，嵌套的调用（这里是属性列表绑定成的 `STRUCT_PACK(r.role,r.note)`）会让它从内层重新开始，丢掉前面的整段。只有一个属性时 `STRUCT_PACK(r.role)` 的括号在同一段里，所以显示正常。改为按括号深度计数、只在最外层的逗号处拆分，新增 API 测试 `ExplainKeepsNestedCallsWhole`。同一个启发式还会截掉调用的后半段：主键查找的 `Key: STRUCT_EXTRACT(row,event_id)` 被打印成 `Key: STRUCT_EXTRACT(row)`，上游的 `ApiTest.UnwindQueryPrimaryKeyLookup` 期望的正是这个截断的输出，改为完整的输出。修复以后的完整回归：2,874 个用例，除 parquet 测试外，只有这个期望要改的测试失败，改后通过（API 测试 127 个全部通过）。英文问题记录见 [incidents/2026-10-08-explain-drops-nested-call-parameters.md](incidents/2026-10-08-explain-drops-nested-call-parameters.md)。

## 46. Gemini 实测（2026-10-08）

用 `scripts/llm/eval_m3_answer_store.py`，每次运行是一个新的进程，在可写的数据库副本上打开答案缓存，从空的缓存开始。

**同一个查询重复运行 vs 先物化再查询。** 梵高航线（OpenFlights）。直接写法：在一个路径查询里问三个问题（起点是否服务纽约、中间点和终点是否在欧洲并有梵高作品）。物化写法（M2f 的做法）：先对 6,072 个机场各问一次城市、国家、大洲，写成新列；再对欧洲的城市问是否有梵高作品，写成新列；之后的路线查询只读这些列。

| | 第 1 次 | 第 2 次 | 第 3 次 | 第 4 次 | 累计调用 |
|---|---|---|---|---|---|
| 直接写法 + 答案缓存：调用次数 | 661 | 2 | 0 | 0 | 663 |
| 直接写法 + 答案缓存：执行时间 | 98.8 秒 | 2.9 秒 | 1.1 秒 | 1.0 秒 | |
| 直接写法 + 答案缓存：航线 | 47,938 | 47,938 | 47,938 | 47,938 | |
| 物化：调用次数（物化两步 908 + 51 次，111 + 9 秒） | 0 | 0 | 0 | 0 | 959 |
| 物化：执行时间 | 0.3 秒 | 0.2 秒 | 0.2 秒 | 0.3 秒 | |

直接写法第一次发出 6,954 个输入、19.7 万 prompt token；第二次只补问了第一次模型没有给出答案的 3 个输入；之后完全不调用模型，执行时间从 99 秒降到 1 秒左右，四次的结果完全一样（以前每次运行航线数都不同，见第 23 节）。物化写法要对每个机场抽取三个字段（6,072 个输入、25.9 万 prompt token），比直接写法第一次还贵；之后的查询更快（0.2–0.3 秒，读列而不是查缓存），但它回答的是另一组问题，航线数（17,560）和直接写法不同，这一点 M2f 已经分析过（问法不同，模型的回答也不同）。

也就是说，有了答案缓存以后，"在查询里直接问"在第二次运行起就接近物化的代价，并且只问查询真正用到的输入，不用事先决定物化什么。物化仍然适合需要人工核对、要被很多不同查询以不同方式使用的属性（例如城市、国家）。

**不同的查询共用答案。** 同一个数据库上依次运行：

| 查询 | 调用次数 | 发给模型的输入 | 来自缓存 | 说明 |
|---|---|---|---|---|
| 梵高航线，从纽约出发，1–3 跳 | 515 | 6,915 | 0 | 从空缓存开始 |
| 同上，从伦敦出发 | 495 | 6,084 | 760 | 起点问题是新问题（6,072 个机场都要问）；中间点和终点的问题和纽约的相同，走到的机场里 760 个已有答案，只多问 12 个 |
| 从纽约出发，1–2 跳 | 2 | 2 | 6,749 | 全部问题都问过 |

起点条件对整张表判断，所以换一个起点问题仍然要问 6,072 个机场；路径上的问题则大部分复用。

**数据改变以后。** SemanticMovies，两个谓词作用在 2001 年的 2,941 条影评上（第 39 节的查询）。第一次 326 次调用、3,056 个输入（含抽样）；然后修改其中 100 条影评的文本，再运行一次：13 次调用、104 个输入发给模型（100 条被修改的影评，加上其中通过第一个谓词的 4 条在第二个谓词上），2,951 个来自缓存，执行时间从 69 秒降到 13 秒。没有被修改的影评没有再问。

## 47. 局限

- **模型名不变、模型变了。** 键里只有模型的名字。提供方在同一个名字下更新模型时，旧答案会继续被使用，直到 `CALL llm_clear_answers()`。
- **文件只增不减。** 输入改了以后旧答案不再被用到，但仍留在文件里；没有压缩，也没有容量上限。
- **只读打开时不写。** 评估脚本和只读打开的 explorer 不会积累答案。
- **不是事务的一部分。** 回滚的语句里得到的答案仍然保存（它们只依赖输入，不依赖事务的结果，所以这是可以接受的）；另一个进程追加的答案要到下次打开数据库才会被读到。
- **代价模型不知道缓存。** 放置和选择率估计仍按"要问多少个不同输入"计算，不考虑其中有多少已经有答案；缓存很满时，规划器可能为了少问几个输入而选择本来不必要的计划。
- **答案按键复用，不按语义复用。** 措辞不同但意思相同的问题、写法不同但内容相同的输入都是不同的键。

## 48. 复现

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release -j 10
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm.LlmAnswerStore*"
build/release/test/api/api_test --gtest_filter="ApiTest.ExplainKeepsNestedCallsWhole"

# Gemini 实测（需要 OPENROUTER_API_KEY），在 out/work 下的可写副本上运行
python3 scripts/llm/eval_m3_answer_store.py --lbug build/release/tools/shell/lbug \
    --flights ~/lbug_data/m2f/flights.lbdb --movies ~/lbug_data/semantic_movies.lbdb \
    --out ~/lbug_data/m2f/results/m3_phase5
```

结果在 `~/lbug_data/m2f/results/m3_phase5/`：`results_direct.json` 是直接写法的四次运行，`results_rest.json` 是物化、不同查询和数据改变（物化的第一次尝试在第二步之后因脚本把 `SET` 不返回结果当成错误而中断，修正后整个重跑，用的是重跑的结果）。
