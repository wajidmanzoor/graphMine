# G1 设计：子图和邻域作为模型的输入

- 日期：2026-10-29
- 状态：已实现（2026-10-29），改动和实测见 [llm_g1_changes.md](llm_g1_changes.md)
- 相关：[llm_roadmap.md](llm_roadmap.md) 第 5.1 节；合作伙伴幻灯片第 14、37–38、107–108 页；[llm_semantic_operators.md](llm_semantic_operators.md) 的 Prompt syntax 一节

G1 让一组点和它们之间的边作为**一个**输入交给模型，模型能看到拓扑。做法是加一个函数 `subgraph()`，并为它的值定一种序列化格式。

## 1. 现状（2026-10-29 实测）

- 整个点、单条边（带两端的标签和主键）、整条路径都能作为输入（M3 第一期，M5 第一、三期），`llm_agg` 也能聚合点和路径。
- 一组点和边只能分别收集：`collect(f)`、`collect(k)`。列表里的边只写类型和属性：

  ```
  [{"type":"knows","properties":{"creationDate":...}}, ...]
  ```

  边的值里有两端的内部 id，但内部 id 不发给模型，所以模型不知道每条边连着谁。
- `struct_pack(a := collect(r))` 在规划时报错 `Cannot evaluate internal ID r._ID: base variable _0_r is not in scope.`，而 `[collect(r)]`、`list_concat(rs, rs)` 都正常。这是 Ladybug 原有的问题，和 G1 无关，但 `subgraph()` 因此不借用 `struct_pack` 实现（4.1 节）。

## 2. 语法和含义

```
subgraph(nodes LIST<NODE>, rels LIST<REL>)   -- 一组点和一组边
subgraph(paths LIST<RECURSIVE_REL>)          -- 若干条路径的并
```

- 返回一个子图值。点按内部 id 去重，边也按内部 id 去重。只保留两端都在点集里的边，即诱导子图（幻灯片第 107 页的 E_induced）。端点不在点集里时，模型看不到这个端点的任何属性，所以丢掉这条边，而不是只写出一端。
- 顺序固定：点、边都按内部 id 排序。同样一组点和边，不论 `collect` 的顺序如何，都得到同一个值和同一段 JSON，因此去重、语句内共享答案和跨语句保存答案都能命中。
- `nodes` 是 NULL 时结果为 NULL（不发给模型）。`rels` 是 NULL 时按没有边处理：`OPTIONAL MATCH` 一条边都没找到时，`collect(k)` 的结果是 NULL。列表里的 NULL 元素忽略。
- 函数可以用在任何表达式里。常见写法是先 `WITH subgraph(...) AS g`，再在 prompt 里写 `{{g}}`。`{{g {.firstName, .creationDate}}}` 只保留点和边上的这些属性；某个点或边没有其中某个属性时不报错。

诱导子图的边要由查询自己收集。例如一个人的朋友和朋友之间的 `knows`：

```cypher
MATCH (p:Person)-[:knows]-(f:Person) WHERE p.id = 939
WITH p, collect(DISTINCT f) AS fs, collect(DISTINCT id(f)) AS ids
OPTIONAL MATCH (a:Person)-[k:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids
WITH p, fs, collect(k) AS ks
WITH p, subgraph(fs, ks) AS g
RETURN llm('gemini', 'Here are the friends of a person and the friendships among them: {{g {.firstName}}}. Is there a friend who knows none of the other friends? {yes BOOLEAN}');
```

这个人有 7 个朋友，朋友之间有 5 条边。用三角形模式（`(p)-[:knows]-(a)-[k:knows]->(b)-[:knows]-(p)`）收集到的边也是这 5 条，但三角形模式漏掉了和其他朋友都不认识的朋友，所以点仍要单独收集。

`fs` 不是分组键，所以不能写成 `WITH p, subgraph(fs, collect(k))`：按 Cypher 的规则，聚合表达式只能引用分组键，Ladybug 对此报 `Cannot evaluate expression with type AGGREGATE_FUNCTION`。要先 `collect`，再构造子图。

点来自不同的表时，用一个跨表的变量（例如 `MATCH (n)`）或路径重载收集，不要用 `[r, m]`、`rs + [m]` 拼接列表（见第 7 节）。

## 3. 序列化

```json
{"nodes":[{"ref":"n0","label":"Person","properties":{"firstName":"Ali"}},
          {"ref":"n1","label":"Person","properties":{"firstName":"Bao"}}],
 "edges":[{"type":"knows","from":"n0","to":"n1","properties":{}}]}
```

- 每个点有一个局部编号 `ref`（`n0`、`n1`……，按点的顺序）。边的 `from`、`to` 引用这个编号，方向是边存储的方向。编号带前缀、是字符串，避免和点自己的 `id` 属性混淆（LDBC 的 Person 就有 `id`）。
- 点、边各自的写法和单个点、单条边相同：标签或类型加属性，不写 NULL 属性，不写内部 id。
- 子图出现在 `llm_agg` 的值里、列表里或结构体里时，也这样写。

## 4. 实现

### 4.1 函数

`subgraph` 注册为普通的标量函数，有两个重载。返回类型是一个结构体，字段名是保留的：`__llm_subgraph_nodes LIST<NODE>`、`__llm_subgraph_rels LIST<REL>`，序列化按字段名识别它。M5 第一期的边端点结构体（`__llm_rel`、`__llm_src`、`__llm_dst`）也是这样做的。

去重、排序和过滤在函数执行时完成，函数的结果就是规范的诱导子图，`RETURN subgraph(...)` 看到的也是它。执行函数自己写，不复用 `struct_pack`。实现时先验证：返回含点列表的结构体时，不会碰到第 1 节的规划错误。

路径重载把每条路径的点和边合并起来，再做同样的处理。

### 4.2 属性列表

`bindInputReference` 发现 `{{g {.a, .b}}}` 的基础表达式是子图时，不去找结构体字段，而是包一层内部函数 `_LLM_SUBGRAPH_KEEP(g, ['a', 'b'])`。它返回同样的点和边，加第三个字段 `__llm_subgraph_keep LIST<STRING>`，序列化时只写其中列出的属性。

### 4.3 序列化

`prompt_template.cpp` 的 `valueToJson` 识别子图结构体，按第 3 节写出。

### 4.4 其他组件

其他组件不用改。读子图的语义谓词按"读多个点的谓词"处理：选择率用固定的 10%，不抽样。子图通常在聚合之后构造，所以谓词也在聚合之后求值。按需判断和攒批照旧。

## 5. 不做的

- 由函数自己读存储取诱导边：标量函数不能扫描存储。
- 邻域的简写语法（例如 `{{neighborhood(p, 1)}}`）。
- 子图太大时截断或分块：等 G4 的 token 预算一起考虑。
- 修复 `struct_pack` 的规划错误：另行记录、另行处理。

## 6. 验证

### 6.1 mock 用例

在 `test/test_files/function/llm.test` 里新增一个用例，用 `mock:echo` 查看模型收到的内容：

- 点、边、端点不在点集里的边被丢掉；
- 重复的点和边去重；不同的 `collect` 顺序得到相同的 JSON；
- 多张点表的点；NULL 参数（`nodes` 为 NULL、`rels` 为 NULL）；空子图；
- 属性列表；路径重载；`llm_agg` 聚合路径和子图；
- `RETURN subgraph(...)` 的结果；
- 相同的子图在一条语句里只问一次。

### 6.2 Gemini 实测（LDBC SF0.1）

**拓扑问题，标准答案由图算出。** 取朋友数为 4–10 的 384 个人，每人收集朋友和朋友之间的 `knows`，问两个问题：

- Q1："有没有一个朋友和其他朋友都不认识？"标准答案是诱导子图里有没有度为 0 的点；
- Q2："这些朋友是不是连成一片？"标准答案是诱导子图是否连通。

比较三种输入：

1. 子图 `{{g {.firstName}}}`；
2. 点列表加边列表（现在的写法，边不带两端）；
3. 只有点列表。

前两种输入的 token 数相近，但只有子图能让模型看到拓扑，预期只有它的准确率明显高于基准率。指标：准确率、正类的精确率和召回率、调用次数、prompt token；每种各跑两次。

实现时加了两个诊断用的输入，用来区分是格式的问题还是模型读图的问题：子图加一个先写推理过程的输出（`{steps STRING}` 写在 `{yes BOOLEAN}` 之前）；在 Cypher 里拼出的邻接表（每个朋友带上他认识的其他朋友的名字，不需要对照编号）。

**写法的长度。** 同一个邻域分别写成子图，以及朋友列表加朋友之间每条边的路径列表（`collect(q)`，`q = (a)-[e:knows]->(b)`），都带全部属性，用 `mock:echo` 比较字符数，看子图是否更短。

**社区摘要（GraphRAG 式，第 93–95 页）。** 用 `gpu_louvain` 在 `knows` 上分社区，对最大的几个社区各用一个子图输入请模型概括。第二次运行应当是 0 次调用（答案已保存）。这个任务没有标准答案，只记录调用次数和 token。

## 7. 待定和发现的问题

- 函数名用 `subgraph`（已确认不和已有函数重名）。
- 端点不在点集里的边：设计里丢掉。另一种做法是保留这条边，把缺的一端写成 `null`。
- **Ladybug 原有的问题：不同表的点放进同一个列表时属性错位。** `[r, m]`、`[r] + [m]`、`list_concat([m], [r])` 都按第一个元素的点类型、按位置套用属性名，例如 Review 点显示成 `title: Ann, plot: An absolute masterpiece...`，没有报错。只有一个变量本身跨多张表时（`MATCH (n)`、路径里的点）类型才是各表属性的并集，结果正确。`subgraph()` 拿到的已经是错位的值，无法纠正。G1 的实测只用同一张表的点和路径重载，不受影响；这个问题另行修复（至少在类型不同时报错）。
- **Ladybug 原有的问题：`struct_pack` 打包聚合出来的点列表时规划出错**（第 1 节），另行处理。
- **Ladybug 原有的问题：由聚合结果算出的表达式不能再聚合**：`WITH count(x) AS c WITH c + 1 AS n RETURN sum(n)` 报 `nested aggregation`。子图由 `collect` 的结果构造，所以 `llm_agg` 聚合子图总会碰到它。已在 G1 里修复，见 [incidents/2026-10-29-nested-aggregation-through-with-alias.md](incidents/2026-10-29-nested-aggregation-through-with-alias.md)。
