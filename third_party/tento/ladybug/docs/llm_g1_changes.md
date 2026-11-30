# G1：子图和邻域作为模型的输入（改动记录和实测）

- 日期：2026-10-29
- 基线：提交 `981361b8f9`（路线图 G1–G4）
- 设计见 [llm_g1_design.md](llm_g1_design.md)；计划见 [llm_roadmap.md](llm_roadmap.md) 第 5.1 节

## 1. 概述

G1 之前，一组点和边只能分别 `collect` 成两个列表交给模型，列表里的边只写类型和属性，不写两端，所以模型看不到拓扑（谁和谁相连）。G1 加了一个函数 `subgraph()`，把一组点和它们之间的边变成**一个**输入：每个点有一个局部编号，边用编号写出两端。

```json
{"nodes":[{"ref":"n0","label":"Person","properties":{"firstName":"Yang"}}, ...],
 "edges":[{"type":"knows","from":"n0","to":"n1","properties":{}}, ...]}
```

## 2. 改动清单

| 文件 | 改动 |
|---|---|
| `src/function/llm/llm_subgraph.cpp`（新）、`CMakeLists.txt` | `subgraph(nodes, rels)`、`subgraph(paths)`：去重、按内部 id 排序、只留两端都在点集里的边；内部函数 `_LLM_SUBGRAPH_KEEP` |
| `src/include/function/llm/llm_functions.h`、`src/function/function_collection.cpp` | 注册这两个函数 |
| `src/include/function/llm/llm_runtime.h` | 子图结构体的保留字段名；`isSubgraphType` |
| `src/function/llm/prompt_template.cpp` | 子图的序列化（第 1 节的格式；属性列表只写列出的属性） |
| `src/function/llm/llm_functions.cpp` | `{{g {.a, .b}}}` 的基础表达式是子图时，绑定成 `_LLM_SUBGRAPH_KEEP(g, ['a', 'b'])` |
| `src/binder/bind/bind_projection_clause.cpp` | 修复 Ladybug 原有的问题：由前一个 `WITH` 的聚合结果算出的值，不能再聚合（第 6 节） |
| `test/test_files/function/llm.test` | 新用例 `LlmSubgraphInputs` |
| `test/test_files/agg/simple.test`、`test/test_files/exceptions/binder/binder_error.test` | 上面那个修复的回归用例 |
| `docs/incidents/2026-10-29-nested-aggregation-through-with-alias.md`（新） | 上面那个修复的事故记录 |
| `scripts/llm/eval_g1.py`（新） | Gemini 实测（第 4 节） |
| `docs/llm_semantic_operators.md`、`llm_quickstart.md`、`llm_roadmap.md` | 新的 Subgraphs 一节、上手指南 9.7 节、状态 |

语义算子的规划器、代价模型、攒批和答案缓存都没有改：子图就是一个普通的输入值。

## 3. 测试

`LlmSubgraphInputs`（mock 模型）检查：

- 一个人的朋友和朋友之间的边；端点不在点集里的边被丢掉；
- 列表里有重复、`collect` 的顺序相反时，得到同一段 JSON；
- 没有边（`rels` 为 NULL）、`nodes` 为 NULL；
- `{{g {.name}}}` 只写 `name`；
- 路径重载，点来自两张表（`P`、`City`）；
- `RETURN subgraph(...)` 的值；
- 两行的子图相同时只问一次（`input_rows, llm_rows` = `2|1`）；
- `llm_agg` 聚合路径；`llm_agg` 聚合由 `collect` 的路径构造的子图（要靠第 6 节的修复）；
- 两种参数类型错误。

结果：LLM 相关的测试和第 6 节修复涉及的测试（`*agg~simple*:*binder_error*:*function~llm*:*semantic*:*shortest_path*`）38 个全部通过，planner 测试 33 个全部通过。完整回归见第 5 节。

## 4. Gemini 实测（LDBC SF0.1）

`scripts/llm/eval_g1.py`，模型 `google/gemini-2.5-flash`，2026-10-29。结果在 `~/lbug_data/m2f/results/g1/`。

**负载。** 取朋友数为 4–10 的 384 个人。每人收集朋友，以及朋友之间的 `knows`。问两个问题，标准答案由图算出：

- **孤立**："有没有一个朋友和其他朋友都不认识？"，即诱导子图里有没有度为 0 的点。正类 241 个，全答"是"的准确率是 0.628。
- **连通**："这些朋友是不是连成一片？"，即诱导子图是否连通。正类 111 个，全答"否"的准确率是 0.711。

**输入。**

| 输入 | 写法 |
|---|---|
| 子图 | `subgraph(fs, ks)`，`{{g {.firstName}}}` |
| 点列表加边列表 | G1 之前的写法：朋友的名字列表，加上 `{{ks}}`（边只有类型和属性，没有两端） |
| 只有点 | 朋友的名字列表 |
| 邻接表（诊断用） | 不用 `subgraph()`，在 Cypher 里拼出每个朋友的名字和他认识的其他朋友的名字，模型不需要对照编号 |
| 加"推理"（诊断用） | 同一种输入，在 `{yes BOOLEAN}` 前加一个输出 `{steps STRING}`，请模型先逐步推理。运行时用 JSON schema 约束输出，字段按占位符的顺序排列，所以模型先写推理、再作答 |

### 4.1 每个邻域单独问（`--batch-size 1`，每种 384 次调用，跑一次）

| 输入 | 孤立：准确率 | 精确率 / 召回率 | 连通：准确率 | 精确率 / 召回率 | prompt token（孤立） | 输出 token（孤立） |
|---|---|---|---|---|---|---|
| 子图 | 0.737 | 0.797 / 0.780 | 0.802 | 0.680 / 0.595 | 149,886 | 4,224 |
| 点列表加边列表 | 0.573 | 0.818 / 0.411 | 0.732 | 0.654 / 0.153 | 132,308 | 4,232 |
| 只有点 | 0.469 | 0.595 / 0.481 | 0.682 | 0.378 / 0.153 | 63,214 | 4,416 |
| 邻接表 | 0.570 | 0.963 / 0.328 | 0.818 | 0.629 / 0.901 | 94,904 | 4,224 |
| **子图加推理** | **0.982** | 0.976 / 0.996 | **0.995** | 0.991 / 0.991 | 157,566 | 71,230 |
| 点列表加边列表加推理 | 0.620 | 0.874 / 0.461 | 0.734 | 0.528 / 0.766 | 139,988 | 260,715 |
| 只有点加推理 | 0.435 | 0.615 / 0.266 | 0.357 | 0.273 / 0.739 | 70,893 | 41,285 |

### 4.2 默认攒批（每次调用 16 个邻域）

前三种输入各跑两次，子图加推理也跑两次：

| 输入 | 孤立：准确率 | 召回率 | 连通：准确率 | 召回率 | 调用 | prompt token（孤立） |
|---|---|---|---|---|---|---|
| 子图 | 0.693、0.654 | 0.946、0.929 | 0.779、0.768 | 0.802、0.748 | 24 | 97,470 |
| 点列表加边列表 | 0.591、0.609 | 0.510、0.436 | 0.698、0.695 | 0.216、0.090 | 24 | 78,452 |
| 只有点 | 0.443、0.482 | 0.390、0.452 | 0.596、0.565 | 0.450、0.396 | 24 | 13,686 |
| **子图加推理** | **0.992、1.000** | 0.996、1.000 | **0.987、0.984** | 0.991、1.000 | 27–30 | 约 105,000 |

### 4.3 结论

1. **只有子图把拓扑交给了模型。** 没有子图时，写了推理也只到"全猜多数类"的水平：点列表加边列表是 0.620 和 0.734，只有点是 0.435 和 0.357。有子图、写推理时是 0.98–1.00。
2. **模型不推理就读不好子图。** 不写推理时，子图只有 0.74 和 0.80，比多数类高 0.1 左右。人 939 的例子里，Carlos 和其他朋友都不认识，模型却回答没有这样的朋友；加上推理就答对了（[llm_quickstart.md](llm_quickstart.md) 9.7 节）。推理的代价是输出 token：每个邻域约 185–210 个。单独问时，时间从 16 秒增加到 33–36 秒。
3. **格式本身不是瓶颈。** 不需要对照编号的邻接表，不写推理时也只有 0.57 和 0.82。孤立问题上它的召回率只有 0.33：一个朋友的 `"knows":null` 常被忽略。写了推理以后，用编号的子图已经接近全对，所以保留第 1 节的格式。
4. **写推理时，攒批不损失准确率。** 默认攒批（16 个邻域一次调用）是 0.98–1.00，调用从 384 次降到 27–30 次。多出的 3–6 次调用是长回复里漏掉的行，按 M5 第一期的做法带上下文重试。prompt token 也更少：约 105,000，单独问时是 158,000，因为指令按批共享。不写推理时，攒批让子图的准确率下降 2–8 个点（孤立 0.737 对 0.693、0.654，连通 0.802 对 0.779、0.768），这又是批次上下文效应（[llm_batch_context_experiment.md](llm_batch_context_experiment.md)）。
5. **token。** 只写名字时，子图比点列表加边列表多 24% 的 prompt token（97,470 对 78,452），因为多了编号、标签和两端。带全部属性时，子图比"朋友列表加每条边的路径"短一半多：792,881 对 1,729,410 个字符，后者是前者的 2.18 倍，因为路径把两端的点又写了一遍。
6. **模型行为的注意事项**（不是数据库的问题，按项目约定只记录）：
   - 点列表加边列表写推理、问孤立时，有一个回复写得很长：输出 token 共 260,715 个，耗时 272 秒。
   - 结构问题要在答案前加推理输出，否则准确率有限。这是 prompt 写法，[llm_semantic_operators.md](llm_semantic_operators.md) 的 Subgraphs 一节写了这个建议。运行时没有自动加。

### 4.4 社区摘要（GraphRAG 式）

`project_graph` 加 `gpu_louvain`，在 `knows` 上分社区。SF0.1 上分出：

- 一个 1,333 人的大社区，放不进一个 prompt；
- 一个 24 人的社区；
- 171 个没有 `knows` 的人。

所以只演示 24 人的社区（26 条边）：一个子图输入，带名字、性别、浏览器、语言，请模型写两句摘要并说出三个中心成员。

- 1 次调用，1,487 个 prompt token。
- 模型说出的三个中心成员是 Otto Becker、Kenji Matsudaira、Guillermo Irigoyen，和社区内度数最高的三个人（11、7、5）一致。
- 摘要本身很空泛，因为这几个属性没什么可说的。
- 再运行一次是 0 次调用：子图的点和边按内部 id 排序，同一个社区得到同一个输入，命中保存的答案。查询见 [llm_quickstart.md](llm_quickstart.md) 9.8 节。

## 5. 完整回归

`ctest -j 10`，包含第 6 节的绑定器修复：2,883 个通过 2,882 个。唯一失败的 `AnonymousParquetDeleteReload` 在 G1 之前就失败。

## 6. 发现的 Ladybug 原有问题

实现和实测时发现三个 Ladybug 原有的问题，都和语义算子无关。第 3 个挡住了 `llm_agg` 聚合子图，已经修复；前两个没有修：

1. **不同表的点放进同一个列表时属性错位。** `[r, m]`、`[r] + [m]`、`list_concat([m], [r])` 都按第一个元素的点类型、按位置套用属性名，例如 Review 点显示成 `title: Ann, plot: An absolute masterpiece...`，不报错。一个变量本身跨多张表时（`MATCH (n)`、路径里的点）结果正确。
2. **`struct_pack(a := collect(r))` 在规划时出错**：`Cannot evaluate internal ID r._ID: base variable _0_r is not in scope.`
3. **由聚合结果算出的值不能再聚合（已修复）。** 例如 `UNWIND [1, 2, 3] AS x WITH x % 2 AS g, count(x) AS c WITH g, c + 1 AS n RETURN sum(n)`，报 `Expression SUM(n) contains nested aggregation`。标准 Cypher 允许这样写；直接写 `WITH g, c AS n` 则正常。
   - **原因。** 检查嵌套聚合时，`NestedAggCollector` 一直钻进 `n` 背后的表达式 `c + 1`，找到 `count(x)`；这时 `c` 已经不在作用域里。
   - **对 G1 的影响。** 子图都由 `collect` 的结果构造，所以 `llm_agg(g, ...)` 总会碰到这个错误。
   - **修复。** 遇到作用域里已有的列时不再往下钻。同一个文件里的 `getAggregateExpressions` 本来就这样处理。真正的嵌套（`SUM(c + COUNT(*))`）仍然报错。
   - 详见 [incidents/2026-10-29-nested-aggregation-through-with-alias.md](incidents/2026-10-29-nested-aggregation-through-with-alias.md)。
