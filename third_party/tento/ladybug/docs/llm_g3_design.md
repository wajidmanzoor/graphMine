# G3 设计：带状态的遍历

- 日期：2026-11-05
- 状态：已实现。第 1、2 步 2026-11-05，第 3 步 2026-11-06（第 5 节按实现修订），见 [llm_g3_changes.md](llm_g3_changes.md)
- 相关：[llm_roadmap.md](llm_roadmap.md) 第 5.3 节；合作伙伴幻灯片第 39–40、44–46、112–116、125 页；[llm_m3_phase2_design.md](llm_m3_phase2_design.md)（路径上的按需判断）；[llm_m5_changes.md](llm_m5_changes.md) 第三期（`{{r, INC}}`）

## 1. 问题

可变长路径的递归模式 `[e:T* 1..3 (r, n | WHERE ...)]` 里，条件按 AND 拆成两类：

- **点上的条件**只读中间点 `n`；
- **关系上的条件**只读当前这条关系 `r`。

两类都可以是传统谓词（`r.kind = 'x'`），也可以是语义谓词（`llm(...)`）。搜索每走一步，只看这一步本身，不知道这条关系连着什么，也不知道之前走过什么。G3 让判断带上更多的状态，分三步，每步可以单独交付：

| 步 | 判断能看到什么 | 例子 |
|---|---|---|
| 1 | 当前关系和它两端点的属性 | 回复链上，这条回复是否延续了被回复消息的话题 |
| 2 | 上一条关系和当前关系（两步窗口） | 航线上，第二段航班是否没有飞回第一段的出发国 |
| 3 | 由模型维护的、整个路径前缀的摘要 | 沿回复链往下走，摘要记录讨论到哪里，模型决定是否继续 |

## 2. 现状（2026-11-05 实测）

- **两端点只能以 `{{r, INC}}` 的形式给模型。** M5 第三期为递归模式的关系建了两个隐藏的点变量（存储方向的起点和终点），搜索判断扫描到的边时填入它们的内部 id，再按 id 读属性（`LazyRelPredicate`、`NodePropertyReader`）。但写法只有 `{{r, INC}}`，它只带两端的标签和主键。执行层已经能读两端的任意属性，缺的是写法。
- **`start_node(r)` 在递归模式里会崩溃。** `MATCH (c:Comment)-[:replyOf_Comment* 1..3 (e, n | WHERE start_node(e).length > 10)]->(x) ...` 段错误：`start_node` 返回关系的起点变量，而递归模式里的关系没有起点变量（空指针）。
- **判断不能看上一条关系。** 每条边最多判断一次，答案按边保存（`LazyRelPredicate` 的状态数组），与经过它的路径无关。
- **数据。** LDBC SF0.1（`ldbc.lbdb`）：151,043 条 Comment，其中 76,787 条回复 Comment、74,256 条回复 Post；从一条 Comment 往上的回复链最长 6 层（1 层 51,402 条，2 层 19,702，3 层 4,798，4 层 796）。消息内容大多以 "About <话题>, " 开头，可以作为"话题是否相同"的标准答案。OpenFlights（`flights.lbdb`）：6,072 个机场、37,041 条航线，机场有 `gt_country`，可以作为"是否飞回出发国"的标准答案。

## 3. 第 1 步：关系上的条件读两端点

### 3.1 写法和含义

在递归模式的条件里，`start_node(r)` 和 `end_node(r)` 是 `r` 存储方向的起点和终点，和 `{{r, INC}}` 里的 `from`、`to` 相同，与模式的箭头方向和搜索方向无关。它们可以用在任何关系上的条件里：

```cypher
-- 传统谓词
MATCH (c:Comment)-[:replyOf_Comment* 1..3 (e, n | WHERE end_node(e).length > 20)]->(x:Comment) ...
-- 语义谓词：这条回复是否延续了被回复消息的话题
MATCH (c:Comment)-[:replyOf_Comment* 1..4 (e, n | WHERE llm('gemini',
    'Does the reply {{start_node(e).content}} continue the topic of the message it replies to, {{end_node(e).content}}? {yes BOOLEAN}'))]->(root:Comment)
WHERE c.id = ... RETURN ...
```

占位符里允许以 `start_node(v)`、`end_node(v)` 开头，后面可以接属性链或属性列表：`{{start_node(e).content}}`、`{{end_node(e) {.content, .length}}}`、`{{start_node(e)}}`（整个点）。在递归模式之外，`start_node(r)` 照旧是模式里 `r` 的起点变量，占位符写法也一样适用。

### 3.2 要改的

| 组件 | 改动 |
|---|---|
| `start_node` / `end_node` 的绑定（`start_end_node_function.cpp`） | 参数是递归模式的关系（没有起点变量）时，返回它的隐藏端点变量，第一次使用时创建。创建端点变量的代码从 `llm_functions.cpp` 移到绑定器（`Binder::bindScanEndpoints`），两处共用 |
| 递归模式条件的分类（`bind_graph_pattern.cpp`） | 读了端点变量的合取项算作关系上的条件。同时读 `n` 和端点的仍然报错。整个端点变量（不是它的属性）只能作为 `llm()` 的输入，用在别处报错 |
| 规划（`append_extend.cpp`） | 读端点的合取项都按层批量判断，包括传统谓词（扫描邻接表时读不到端点的属性）；按层判断时传统谓词排在语义谓词前面，先过滤 |
| 占位符解析（`prompt_template.cpp`、`llm_functions.cpp`） | 基础部分允许 `start_node(...)`、`end_node(...)`（第 2 步加 `previous(...)`），可以嵌套，绑定成对应的函数调用 |

执行层不用改：`LazyRelPredicate` 已经按 id 读端点的属性。

### 3.3 验证

- mock 用例：传统谓词读端点属性的结果和用普通 MATCH 写出的等价查询相同（有向、无向、反向搜索、多个关系表）；`mock:echo` 检查占位符的序列化；`start_node(e)` 不再崩溃；报错用例。
- Gemini：回复链话题。从一组 Comment 出发沿 `replyOf_Comment` 往上走 1–4 层，条件是"这条回复延续了被回复消息的话题"。标准答案是两条消息 "About X" 的 X 相同。比较：读两端点内容的写法；只读当前边（`{{e, INC}}`，模型只看到 id，做不到）；以及等价的普通写法（把两端写成两个点的 MATCH 再连接，只能固定层数）。记录调用次数、准确率。

## 4. 第 2 步：两步窗口

### 4.1 写法和含义

`previous(r)` 是路径上紧挨在 `r` 前面的那条关系，按模式从左到右的顺序，与搜索方向无关。用到 `previous(r)` 的合取项是对**每一对相邻关系**的条件：一条长度为 k 的路径要满足 k−1 对；路径的第一条关系没有前一条，不检查这个合取项。

```cypher
-- 第二段航班不飞回第一段的出发国
MATCH p = (s:Airport)-[f:FLIGHT* 2..2 (r, n | WHERE llm('gemini',
    'A traveller flies from {{start_node(previous(r)).code}} to {{end_node(previous(r)).code}}, then to {{end_node(r).code}}. Is the last airport in a different country from the first? {yes BOOLEAN}'))]->(t:Airport)
WHERE s.code = 'JFK' RETURN ...
```

可以和第 1 步组合：`start_node(previous(r))`、`{{previous(r), INC}}`。

只支持 WALK、TRAIL、ACYCLIC。最短路径类算法每个点只记一个父节点，相邻对的条件会让"最短"的含义改变，本期报错。

### 4.2 执行

搜索的每一层仍然以点为前沿，但一个点能不能沿边 e 继续走，取决于它是经哪条边到达的：

- **判断。** 第 k+1 层扩展点 u 之前，取 u 在第 k 层的所有入边（BFS 图里 u 在第 k 层的父节点记录）和 u 的所有出边，组成 (入边, 出边) 对；没判断过的对批量判断，答案按边对保存。读属性时从 u 扫描两个方向的邻接表：一个方向得到入边的属性和另一端，另一个方向得到出边的属性和邻居。
- **扩展。** 沿出边 e 到达邻居，当且仅当 u 在第 k 层至少有一条入边 e' 使 (e', e) 通过。由归纳，BFS 图里第 k 层的每条记录都至少有一条满足所有相邻对的前缀，所以可达性是对的。
- **写出路径。** 从终点往回枚举时，接上的父记录必须和当前记录组成通过的边对（`dfsSlow` 的两处检查各加一个条件）。用到相邻对时不走 `dfsFast`。
- **反向搜索。** 搜索从模式的右端出发时，搜索里先走的边在模式里在后面，所以按 (后走的边, 先走的边) 作为 (`previous(r)`, `r`) 求值。
- **多个起点。** 和第 1 步一样先对所有起点逐层合并判断：每层记下通过的 (边, 到达的点)，下一层用它们组成边对。
- `semantic_path_pruning` 关掉时也按层判断（没有别的求值方式），和 `{{r, INC}}` 一样。

### 4.3 要改的

| 组件 | 改动 |
|---|---|
| `previous` 函数 | 新的改写函数，只能在递归模式的条件里用，返回一个隐藏的关系变量（表和 `r` 相同），第一次使用时创建 |
| 条件分类和规划 | 用到 `previous(r)` 的合取项单独放：按层判断的"相邻对条件"。逻辑算子 `LogicalRecursiveExtend` 带上它，`EXPLAIN` 显示 |
| 执行 | 新组件 `LazyRelPairPredicate`：按边对保存答案，按上面的方式读两条边的属性和端点；`VarLenJoinsEdgeCompute` 的扩展检查、`PathsOutputWriter` 的枚举检查、`RecursiveExtend` 的按层判断和多起点的合并判断 |

### 4.4 验证

- mock 用例：用传统谓词写相邻对条件（例如两条边的属性满足某个关系），和用固定长度的普通 MATCH 写出的等价查询比较结果；WALK、TRAIL、ACYCLIC，正向和反向搜索，长度 1–4，单个和多个起点。
- Gemini：从 JFK 出发两段、三段航班，条件是"不飞回出发国"（标准答案用 `gt_country`）。比较调用次数和准确率；对照写法是把路径展开成固定长度的 MATCH，在 WHERE 里写同样的语义谓词（判断的是所有组合，不剪枝）。

## 5. 第 3 步：由模型维护的状态

2026-11-06 和用户确定：先做成过程，状态用有限取值，便于合并。

### 5.1 写法

```cypher
CALL project_graph('T', {'Post': 'n.content STARTS WITH "About "',
                         'Comment': 'n.content STARTS WITH "About "'},
                   ['replyOf_Comment', 'replyOf_Post']);
CALL semantic_traverse('T', [32484, 32756], 'gemini',
    'Changes so far: {{state}}. Message: {{end_node(rel).content}} Reply to it:
     {{start_node(rel).content}} ... Give the new count as {state STRING}.',
    source_table := 'Post', direction := 'bwd', max_depth := 4, initial_state := '0',
    drop_states := ['2'])
RETURN source.id, node.id, depth, state;
```

- 图用 `project_graph` 投影，起点是主键列表。
- 每一步，对每个（点，状态）和它的每条边，模型读提示词：`{{state}}`、`{{node}}`（到达的点）、`{{rel}}`（这条边，可以 `start_node(rel)`、`end_node(rel)`、`INC`、`EXC`）、`{{source}}`。输出 `{state STRING}`，可选 `{keep BOOLEAN}`；`drop_states` 里的状态结束分支。
- 同一起点、同一个点、文本相同的状态合并，每个（起点，点）最多 `width` 个，先到的留下；合并掉的不再扩展。
- 输出每个走到的状态：起点、点、深度、状态。

最初的草案里由模型输出 `keep` 决定是否继续；实测发现模型会把它和状态的含义混淆，所以加了 `drop_states`，让状态本身决定（见改动记录 3.4）。

### 5.2 风险

- 状态是自由文本时几乎不会相同，合并不起作用，状态数随深度增长；所以建议有限取值，并有 `width` 上限。
- 状态更新能分解成逐边判断时，逐边判断加应用里的计数更便宜也更准（改动记录 3.4）。状态更新分解不开的任务还没有带标准答案的数据集。

## 6. 顺序

1. 第 1 步：绑定和规划改动、mock 用例、Gemini 回复链实测，写改动记录 `llm_g3_changes.md`。
2. 第 2 步：`previous(r)` 和按边对判断，mock 用例，Gemini 航线实测。
3. 第 3 步：先定过程的参数，再实现和实测。

## 7. 不做的

- 最短路径类算法里的相邻对条件（4.1）。
- 长于两条边的窗口：第 3 步的摘要覆盖更一般的情况。
- BFS / DFS / best-first 的搜索策略选择（路线图 5.5）。
