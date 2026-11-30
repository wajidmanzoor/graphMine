# G3：带状态的遍历（改动记录和实测）

- 日期：2026-11-05
- 基线：提交 `78566f3492`
- 设计见 [llm_g3_design.md](llm_g3_design.md)；计划见 [llm_roadmap.md](llm_roadmap.md) 第 5.3 节

## 1. 第 1 步：关系上的条件读两端点

### 1.1 概述

递归模式 `(r, n | WHERE ...)` 的条件里，`start_node(r)` 和 `end_node(r)` 现在是搜索扫描到的每条边的存储起点和终点，和 `{{r, INC}}` 的 `from`、`to` 相同。传统谓词和语义谓词都能读它们的属性，`llm()` 的占位符也能写 `{{start_node(e).content}}`、`{{end_node(e) {.content}}}`、`{{start_node(e)}}`。

之前递归模式里写 `start_node(e)` 会段错误：`start_node` 返回关系的起点变量，递归模式的关系没有起点变量。

执行层没有改：M5 第三期为 `{{r, INC}}` 做的按层批量判断（`LazyRelPredicate`）已经按内部 id 读端点的属性，缺的只是写法。

### 1.2 改动清单

| 文件 | 改动 |
|---|---|
| `src/binder/bind/bind_graph_pattern.cpp`、`src/include/binder/binder.h` | 新方法 `Binder::bindScanEndpoints`：第一次用到时为递归模式的关系建两个隐藏的端点变量（原来在 `llm_functions.cpp` 里）；读了端点变量的合取项算作关系上的条件 |
| `src/function/pattern/start_end_node_function.cpp` | 参数是没有端点的关系（递归模式的关系）时，返回隐藏的端点变量 |
| `src/planner/plan/append_extend.cpp` | 读端点的合取项都按层判断，包括传统谓词；按层判断时传统谓词排在语义谓词前面；报错信息提到 `start_node`、`end_node` |
| `src/processor/map/map_recursive_extend.cpp` | 按层判断时总是带上端点的内部 id，整个端点（`{{start_node(e)}}`）才能求值 |
| `src/function/llm/prompt_template.cpp`、`src/include/function/llm/llm_runtime.h` | 新的 `LlmInputPath`：占位符的基础部分可以是 `start_node(...)`、`end_node(...)` 套住的变量，再接属性链；无效占位符的报错信息提到这种写法 |
| `src/function/llm/llm_functions.cpp` | 占位符按 `LlmInputPath` 绑定成函数调用加属性；`{{r, INC}}` 改用 `bindScanEndpoints` |
| `test/test_files/function/llm.test` | 新用例 `LlmPathRelationshipEndpointProperties`；两处报错信息 |
| `docs/llm_semantic_operators.md` | Variable-length paths 一节加"Endpoints of the scanned edges"，Prompt syntax 一处 |

### 1.3 测试

`LlmPathRelationshipEndpointProperties`（mock）：一条回复链 5 → 4 → 3 → 2 → 1 加 5 → 1，消息有话题 a、b。

| 检查 | 结果 |
|---|---|
| `start_node(e).topic = end_node(e).topic`，和普通的单边 MATCH 比较 | 相同：2→1、4→3、5→1 |
| 只读起点（`start_node(e).topic = 'b'`），两跳 | 4→3→2 能走，3→2 之后的边起点是 a，停 |
| 逆着箭头搜索、无向模式 | 端点仍按存储方向 |
| 占位符：属性、属性列表（函数名大小写和空格不限）、整个点；递归模式外 | `mock:echo` 的序列化 |
| 传统谓词和语义谓词一起、`semantic_path_pruning=false`、SHORTEST | 结果正确 |
| 同时读 `n` 和端点 | 绑定报错 |

`function~llm` 的 17 个用例、`start_end_node`、`recursive_join`、`shortest_path`、`path` 的 25 个用例都通过。

### 1.4 Gemini 实测（LDBC SF0.1，2026-11-05）

**问题。** 从 300 条 Comment 出发（内容以 "About " 开头、往上至少有 3 层 Comment 回复的前 300 条，按 id），沿 `replyOf_Comment` 往上走 1–4 层，只走"回复和被回复的消息讨论共同的话题"的边：

```cypher
MATCH (c:Comment)-[r:replyOf_Comment* 1..4 (e, n | WHERE
    start_node(e).content STARTS WITH 'About ' AND end_node(e).content STARTS WITH 'About '
    AND llm('gemini', 'Do the reply {{start_node(e).content}} and the message it replies to,
        {{end_node(e).content}}, discuss a common subject? {yes BOOLEAN}'))]->(x:Comment)
WHERE c.id IN [...] RETURN c.id, x.id, length(r);
```

**标准答案。** LDBC 的消息由几段 "About X, ..." 拼成，一条消息可能提到几个话题。两条消息算"讨论共同的话题"，当一条消息的第一个话题 X 出现在另一条消息里。同一个查询把语义谓词换成这个传统谓词就得到标准答案的路径：

```cypher
(end_node(e).content CONTAINS split_part(start_node(e).content, ',', 1)
 OR start_node(e).content CONTAINS split_part(end_node(e).content, ',', 1))
```

最初用"两条消息的第一个话题相同"做标准答案，模型和它只有 0.69 的一致率；看了误判的边发现被回复的消息后面常常提到回复的话题，所以改成上面的定义。

**结果。**

| 写法 | 模型调用 | 输入 | 返回的路径 | 精确率 | 召回率 |
|---|---|---|---|---|---|
| 标准答案（传统谓词） | 0 | 0 | 302 | — | — |
| 第 1 步：递归模式里读两端点 | 35 | 542 | 445 | 0.61 | 0.90 |
| 每条候选边都判断一次（不剪枝） | 44 | 701 | — | — | — |
| 第 1 步之前的写法：四个固定长度的 MATCH 用 UNION ALL 连起来 | 36 | 1,567 | 434 | 0.63 | 0.91 |

- **按层判断只问走得到的边。** 4 层以内的候选边（两端都以 "About " 开头）共 701 条，第 1 步判断了 542 条：一条边不通过，它上面的边就不再问。模型说"是"的比例高（约 65%），省下的不多；通过率低时省得更多。
- **之前的写法。** 第 1 步之前，递归模式里只能用 `{{e, INC}}` 把两端的主键给模型，模型看不到内容，这个问题写不出来；只能按长度分别写固定长度的模式再合并。它的输入是 1,567 个（每个分支对自己的行求值，重复的输入由运行时去重，所以调用数接近），而且长度上限要写死在查询里。
- **质量。** 按边看，模型和标准答案的一致率是 0.845：101 个错误里 97 个是把不同话题判成相同（"common subject" 对模型来说比字面的话题宽，例如两位歌手）。路径的精确率因此只有 0.61：一条判错的边会把它上面整条链都带进结果。这是模型的判断问题，不是执行的问题；两种写法的精确率和召回率接近。

脚本：`scripts/llm/eval_g3.py step1`。

## 2. 第 2 步：两步窗口

### 2.1 概述

新函数 `previous(r)`：递归模式的条件里，路径上紧挨在 `r` 前面的那条关系，按模式从左到右的顺序，与搜索方向无关。用到它的合取项是对每一对相邻关系的条件，路径的第一条关系不检查。可以和第 1 步组合：`start_node(previous(r))`、`{{previous(r), INC}}`。只支持 WALK、TRAIL、ACYCLIC。

执行：

- **判断。** 每一层扩展之前，对前沿的每个点，取它在上一层的所有入边（BFS 图里这个点在上一层的父节点记录）和它的所有出边，组成（入边，出边）对，没判断过的对批量判断，答案按边对保存。两条边的属性从这个点扫描两个方向的邻接表读出，端点的属性按内部 id 读。
- **扩展。** 一条出边只有在这个点至少有一条入边与它组成通过的对时才走。
- **写出路径。** 从终点往回枚举时，接上的父记录必须和当前记录组成通过的对；有这种条件时不用不检查的快速枚举。
- **反向搜索。** 搜索从模式右端出发时，先走的边是 `r`，后走的边是 `previous(r)`。
- **多个起点。** 和点、关系上的语义谓词一样，先对所有起点逐层合并判断，每层记下通过的（边，到达的点），下一层用它们组成边对。

### 2.2 改动清单

| 文件 | 改动 |
|---|---|
| `src/include/binder/expression/rel_expression.h` | `RecursiveInfo::relPairPredicate`；递归模式的关系带一个隐藏的 `previousRel` |
| `src/binder/bind/bind_graph_pattern.cpp`、`src/include/binder/binder.h` | `Binder::bindPreviousRel`；用到 `previous(r)` 的合取项单独归类；报错：同时读 `n`、最短路径、`previous(previous(r))`、把关系整个用在 `llm()` 之外；隐藏端点名不重复下划线 |
| `src/function/pattern/start_end_node_function.cpp`、`src/include/function/schema/vector_node_rel_functions.h`、`src/function/function_collection.cpp` | 改写函数 `previous`；参数不是递归模式的关系时报错 |
| `src/planner/plan/append_extend.cpp`、`src/include/planner/operator/extend/logical_recursive_extend.h`、`src/planner/operator/extend/logical_recursive_extend.cpp` | 相邻对条件放进逻辑算子（传统谓词在前），`EXPLAIN` 显示 `Lazy path rel pair predicate` |
| `src/processor/operator/lazy_node_predicate.cpp`、`.h` | 新组件 `LazyRelPairPredicate`：按边对保存答案（读写分开加锁），`scanSteps`、`resolve`、`passes` |
| `src/processor/map/map_recursive_extend.cpp`、`src/include/processor/operator/recursive_extend_shared_state.h` | 创建组件，放进共享状态 |
| `src/processor/operator/recursive_extend.cpp` | 每层判断边对；多起点合并判断；需要关系 id；不走单链快速路径；重用时清空答案 |
| `src/function/gds/variable_length_path.cpp` | 扩展时检查边对 |
| `src/function/gds/output_writer.cpp`、`src/include/function/gds/rj_output_writer.h` | 枚举路径时检查边对；`canEnumerateFast` |
| `src/function/llm/prompt_template.cpp`、`src/include/function/llm/llm_runtime.h` | 占位符允许 `previous(...)` |
| `test/test_files/function/llm.test` | 新用例 `LlmPathConsecutiveRelationships` |
| `docs/llm_semantic_operators.md` | "Consecutive relationships (G3 step 2)"；两条已知限制 |
| `scripts/llm/eval_g3.py`（新） | 第 1、2 步的实测脚本 |

### 2.3 测试

**`LlmPathConsecutiveRelationships`（mock）。** 航线 A → B → C、B → D、C → D、D → A，A、C 在国家 x，B 在 y，D 在 z；条件是"一段航班不降落在上一段出发的国家"。

| 检查 | 结果 |
|---|---|
| 从 A 出发 1–3 段，和固定长度的 MATCH 比较 | B（1 段）、D（2 段）、A（3 段）；A → B → C 在 C 停 |
| 终点固定为 D（搜索从 D 出发，`r` 和 `previous(r)` 对调） | 5 条，和逐条推出的一致 |
| ACYCLIC，全部起点 | 12 条，和 Python 穷举一致 |
| 同样的条件写成 `mock:echo` 的语义谓词；`{{previous(r), INC}}` 的序列化 | 结果相同 |
| 全部起点时每个边对只判断一次 | 6 个输入 |
| 报错：读 `n`、SHORTEST、`previous(previous(r))`、递归模式之外 | 绑定报错 |

**在 OpenFlights 上和固定长度的 MATCH 比较（传统谓词，结果逐条数相同）。**

| 查询 | 路径数 |
|---|---|
| 从 JFK 出发 2 段 | 8,011 |
| 终点 JFK 的 2 段（搜索从 JFK 反向出发） | 7,923 |
| 从 JFK 出发 3 段 | 482,986 |
| 从 JFK、LHR、NRT 出发 1–3 段（多起点合并判断） | 436 / 29,762 / 1,634,223 |
| 从 KEF 出发 3 段的 TRAIL、ACYCLIC | 221,052 |
| 从 KEF 出发 2–3 段的无向模式（条件与边的存储方向无关） | 11,766 / 1,436,324 |

ACYCLIC 的比较里，Ladybug 的 ACYCLIC 允许终点等于起点（回到出发地的环），固定长度的写法要照这个含义写。另外，不加条件时 Ladybug 的 ACYCLIC 3 段（258,986 条）和"除起点终点外各点不同"的固定写法（254,293 条）就不一致，这是 G3 之前就有的差异，没有查。

`function~llm` 的 18 个用例、路径相关的 30 个用例、规划器的 37 个用例都通过。

### 2.4 Gemini 实测（OpenFlights，2026-11-05）

从 ANC（安克雷奇）出发 2–3 段航班，条件是"一段航班不降落在上一段出发的国家"，模型只看到机场代码：

```cypher
MATCH (s:Airport)-[f:FLIGHT* 2..3 (r, n | WHERE llm('gemini',
    'A traveller flies from the airport with IATA code {{start_node(previous(r)).code}} to
     {{end_node(previous(r)).code}}, then on to {{end_node(r).code}}. Is the last airport in a
     different country from the first one? {yes BOOLEAN}'))]->(t:Airport)
WHERE s.code = 'ANC' RETURN ...;
```

标准答案用 `gt_country` 写成同样的传统谓词。ANC 的 2 段航线有 1,285 条，其中 239 条不回到美国。

| 写法 | 模型调用 | 输入 | 返回的航线 | 精确率 | 召回率 | 时间 |
|---|---|---|---|---|---|---|
| 标准答案（传统谓词） | 0 | 0 | 17,578（2 段 239，3 段 17,339） | — | — | 0.1 秒 |
| 第 2 步：`previous(r)` | 1,380 | 22,062 | 16,859 | 0.987 | 0.946 | 39.2 秒 |
| 第 2 步之前：2 段、3 段两个固定长度的 MATCH 用 UNION ALL 连起来，每三个相邻机场一个语义谓词 | 1,368 | 84,961 | 17,256 | 0.998 | 0.980 | 25.5 秒 |

- **调用次数相同。** 两种写法问的是同一批（三个机场）组合：第 2 步每个边对问一次，共 22,062 个；固定长度的写法对每一行求值（84,961 个输入），但运行时把相同的输入去重，实际发给模型的组合和调用次数几乎一样。第 2 步的好处是一个查询写任意长度，并且不先展开所有路径再判断。
- **第 2 步更慢（39.2 秒对 25.5 秒）。** 每层的边对按 2,048 个一组依次判断，一组的请求全部返回后才发下一组，每组都要等最慢的请求；固定长度的写法由几个流水线线程同时求值，请求槽一直有活。让同一层的几组同时发出是后续的改进。
- **质量。** 两种写法的精确率都接近 1；第 2 步的召回率低一些（0.946 对 0.980）：批的组成不同，模型对一些边界组合的回答不同（批次上下文效应），不是执行的问题。

脚本：`scripts/llm/eval_g3.py step2`。

## 3. 第 3 步：由模型维护的状态

### 3.1 概述

新过程 `CALL semantic_traverse(graph, sources, model, prompt, ...)`，按设计第 5 节先做成过程，状态用有限取值（2026-11-06 和用户确定）：

- **输入。** 用 `project_graph` 投影出的图（可以带点的过滤条件），起点是起点表的主键列表（图里有几张点表时用 `source_table` 指定）。
- **每一步。** 对每个状态（点，状态文本）和这个点在 `direction` 方向上的每条边，模型读一次提示词。提示词里可以用：
  - `{{state}}`：当前状态，起点的状态是 `initial_state`；
  - `{{node}}`：边到达的点；
  - `{{rel}}`：这条边，可以写属性、`{{rel, INC}}`、`{{rel, EXC}}`、`start_node(rel)`、`end_node(rel)`；
  - `{{source}}`：起点。

  输出 `{state STRING}` 是新状态；`{keep BOOLEAN}` 可选，为假时这条分支结束；状态在 `drop_states` 里时分支也结束。
- **合并和宽度。** 同一起点、同一个点上文本相同（不计大小写和空白）的状态合并；每个（起点，点）最多保留 `width` 个不同的状态，先到的留下。合并掉的状态不再扩展，所以每个状态只在最小的深度报告一次。
- **批量。** 同一层的所有状态一起问，每个（状态，边，到达的点）只问一次。
- **输出。** 每个至少走了一步的状态一行：`source`、`node`（都是点，可以取属性）、`depth`、`state`。

### 3.2 改动清单

| 文件 | 改动 |
|---|---|
| `src/function/llm/semantic_traverse.cpp`（新） | 过程的绑定（提示词在单独的作用域里绑定，检查输出）、逐层执行、两个输出点的属性连接；可选参数 `max_depth`（3）、`width`（4）、`direction`（`fwd`）、`initial_state`、`source_table`、`drop_states` |
| `src/include/function/llm/llm_functions.h`、`src/function/function_collection.cpp`、`src/function/llm/CMakeLists.txt` | 注册 `SEMANTIC_TRAVERSE` |
| `src/include/processor/operator/lazy_node_predicate.h`、`.cpp` | 按方向扫描边的 `EdgeScans` 移到头文件，过程和第 2 步共用 |
| `test/test_files/function/llm.test` | 新用例 `LlmSemanticTraverse` |
| `docs/llm_semantic_operators.md` | "Stateful traversal (G3 step 3)"，函数表一行 |
| `scripts/llm/eval_g3.py` | `step3` |

### 3.3 测试

`LlmSemanticTraverse`（`mock:echo`，状态就是发给模型的输入）：图 1 → 2、1 → 3、2 → 4、3 → 4。

| 检查 | 结果 |
|---|---|
| 状态只取决于到达的点：两条路到 4 的状态相同 | 合并成一个，3 行 |
| `drop_states`（不计大小写） | 4 被丢掉 |
| 上一步的状态进入下一步的问题，`initial_state` | 状态逐步嵌套，两条路到 4 仍然相同、合并 |
| 状态取决于边的属性：到 4 有两个状态；`width := 1` | 4 行；3 行，留下先到的 |
| 反向、`{{source}}`、`start_node(rel)`、`end_node(rel)`；双向、多个起点、`{{rel, INC}}` | 序列化和结果正确 |
| 每个（状态，边）只问一次 | 4 个输入 |
| 报错：没有 `{state STRING}`、`{{rel}}` 整个、未知参数、主键不存在 | 绑定或运行时报错 |

`function~llm` 的 19 个用例和 function、exceptions、match、filter、路径相关的共 283 个用例都通过。

### 3.4 Gemini 实测（LDBC SF0.1，2026-11-06）

**问题。** 从 100 个帖子出发（内容以 "About " 开头、下面至少有两层 Comment 回复的前 100 个，按 id），沿回复往下走最多 4 层，只走以 "About " 开头的消息。状态是"到目前为止话题换了几次"，换到 2 次时这条分支结束：

```cypher
CALL project_graph('T', {'Post': 'n.content STARTS WITH "About "',
                         'Comment': 'n.content STARTS WITH "About "'},
                   ['replyOf_Comment', 'replyOf_Post']);
CALL semantic_traverse('T', [...], 'gemini',
    'We follow a forum thread from a post down through its replies and count how many times the
     subject changes. Changes so far: {{state}}. Message: {{end_node(rel).content}} Reply to it:
     {{start_node(rel).content}} If the reply and the message discuss no subject in common, the
     subject changes once more. Give the new count as {state STRING} (just the number).',
    source_table := 'Post', direction := 'bwd', max_depth := 4, width := 4,
    initial_state := '0', drop_states := ['2'])
RETURN source.id, node.id, depth, state;
```

这个状态是整条路径的计数，两步窗口表达不了。**标准答案**用第 1 步的标签（一条消息的第一个话题出现在另一条里算没换话题），在 Python 里按同样的规则搜索（同一起点、同一个点、同一计数只算一次），得到 464 个（起点，点，计数）。

| 写法 | 模型调用 | 输入 | 返回的状态 | 精确率 | 召回率 | 时间 |
|---|---|---|---|---|---|---|
| 标准答案 | 0 | 0 | 464 | — | — | — |
| `semantic_traverse`，提示词只输出 `{state STRING}`，`drop_states := ['2']` | 36 | 560 | 493 | 0.720 | 0.765 | 5.0 秒 |
| 同上，但提示词另外输出 `{keep BOOLEAN}`（"新计数是否不超过 1"），不用 `drop_states` | 29 | 435 | 328 | 0.787 | 0.556 | 6.5 秒 |
| 每条候选边单独问一次（第 1 步的问题），计数在应用里做 | 38 | 599 | 507 | 0.765 | 0.836 | 5.2 秒 |

- **让模型输出 `keep` 不可靠。** 第一次实测让模型同时回答新计数和是否继续，召回率只有 0.556。看第 1 层（计数从 0 开始，换一次话题变成 1，应该继续）：逐边判断里模型认为换了话题的 66 条边中，有 40 条在这次的结果里不见了，而它们只要计数正确、继续走就会出现，说明模型把"话题换了"当成了"停"。是否继续可以由状态决定，所以加了 `drop_states`，提示词只要新状态，召回率升到 0.765。
- **按需判断。** 过程只问从保留下来的状态走得到的边：560 个输入，同一条边在计数 0 和 1 下各问一次算两个；候选边一共 599 条。
- **这个任务里，逐边判断更好。** 换话题的计数可以分解成"每条边是否换了话题"加上应用里的加一，逐边判断的调用差不多（38 对 36），召回率更高（0.836 对 0.765）：模型在一个直接的问题上比在"带着计数判断"上答得准。`semantic_traverse` 的用处在状态更新分解不开的场合（例如状态是讨论到的话题列表、或者要根据前面所有内容决定的标签），这类任务还没有带标准答案的数据集，没有实测。

脚本：`scripts/llm/eval_g3.py step3`。

## 4. 第 4 步：把状态写进 MATCH 模式（2026-11-10）

### 4.1 概述

第 3 步的 `semantic_traverse` 是表函数：在投影出的图上单独运行，起点是手写的主键列表，不和 MATCH 的其他部分一起规划。第 4 步把同样的状态写进递归模式（设计见 [llm_g3_step4_design.md](llm_g3_step4_design.md)）：

```cypher
MATCH (p:Post)<-[r:replyOf_Post|:replyOf_Comment* 1..4 (e, n |
        STATE s = llm('gemini', '... Changes so far: {{s}}. Message: {{end_node(e).content}}
            Reply to it: {{start_node(e).content}} ... {state STRING} (just the number).')
        INITIAL '0'
        WHERE s <> '2' AND start_node(e).content STARTS WITH 'About '
              AND end_node(e).content STARTS WITH 'About ')]-(c:Comment)
WHERE p.id IN [32484, 32756]
RETURN p.id, c.id, length(r), s;
```

- `STATE s = <表达式> [INITIAL <常量>]` 写在 `(e, n | ...)` 里、`WHERE` 之前。路径在模式左端点处的状态是 `INITIAL`，每多一条边，新状态是表达式的值。表达式里 `s` 是走这条边之前的状态，`e` 是这条边（属性、`start_node(e)`、`end_node(e)`、`{{e, INC}}`），`n` 是这条边到达的点。表达式必须是 STRING。
- `WHERE` 里读 `s` 的合取项是对状态的条件，每走一条边之后检查（初始状态也检查）；不通过的路径不返回、不再延伸。这样的合取项只能读 `s`。
- 模式外面的 `s` 是路径终点处的状态，可以用在 WHERE、RETURN 里。每条路径一行；状态不改变模式有哪些路径。
- 状态沿模式从左到右累积，所以这种模式总是从左端点开始搜（规划器不为它选方向）。
- 同一层里，表达式按（走这条边之前的状态，边，到达的点）去重后成批求值；中间点、边上的条件先判断，被它们排除的步不问。有 LIMIT 时起点分组搜索，每组的大小翻倍。
- 只支持 WALK、TRAIL、ACYCLIC，不支持最短路径，不能和 `previous(e)` 同时用。`STATE`、`INITIAL` 不是保留字。

上面这个例子（Gemini，2026-11-10）：5 行，2 次调用，8 个输入，和第 3 节 `semantic_traverse` 的例子结果相同。

### 4.2 改动清单

| 层 | 文件 | 改动 |
|---|---|---|
| 语法 | `src/antlr4/Cypher.g4`、`src/antlr4/keywords.txt`；生成的 `third_party/antlr4_cypher/*`、`scripts/antlr4/*`、`tools/shell/include/keywords.h` | `iC_RecursiveComprehension` 里可以写 `iC_RecursiveState`：`STATE 变量 = 表达式 (INITIAL 表达式)?`，后面可以接 `WHERE`；`STATE`、`INITIAL` 是非保留关键字 |
| 解析 | `rel_pattern.h`、`transform_graph_pattern.cpp` | `RecursiveRelPatternInfo` 增加状态名、状态表达式、初始值 |
| 绑定 | `bind_graph_pattern.cpp`、`rel_expression.h`、`rec_joins.h/.cpp` | 状态绑定成递归关系的一个虚拟属性（和 `length(r)` 一样），模式里外都用名字 `s` 指向它；读 `s` 的合取项归为状态条件；`RJBindData` 带上状态、更新表达式、状态条件、初始值；检查类型、关系属性在每张关系表里都有、不含子查询、不和 `previous()` 同用 |
| 规划 | `planner.cpp`、`plan_join_order.cpp`、`plan_semantic_placement.cpp`、`append_extend.cpp`、`logical_recursive_extend.cpp`、`variable_length_path.cpp` | `RelExpression::canSearchFrom`：带状态的模式只从左端点扩展；结果列增加状态；EXPLAIN 显示 `State: ...` |
| 执行 | `recursive_extend.cpp`（`StatePathSearch`）、`recursive_extend.h`、`recursive_extend_shared_state.h`、`map_recursive_extend.cpp` | 有状态时走单独的搜索：所有起点一起逐层扩展路径前缀；每层先检查中间点条件（掩码和逐层判断的语义谓词）、边条件，再对这层的步去重、成批求状态，检查状态条件，写出路径（终点掩码和终点上的语义谓词照旧）；TRAIL、ACYCLIC 的检查和不带状态时一致 |
| 执行 | `step_evaluator.h/.cpp`（新） | `StepEvaluator`：对一批"步"（状态、边、两端点、到达的点、起点）求一个表达式，几个向量同时进行；`PathState`：状态编号、答案表、状态条件。`semantic_traverse` 也改用 `StepEvaluator` |
| 测试 | `test/test_files/function/llm.test` | 新用例 `LlmPathState` |
| 脚本 | `scripts/llm/eval_g3.py` | `step3` 增加一行 `g3_match`：同一个状态写在 MATCH 模式里 |

### 4.3 测试

`LlmPathState`（mock）：5 个点、6 条边，有环。

| 检查 | 结果 |
|---|---|
| 状态是常量时，路径和不带 STATE 的同一模式一样（WALK、TRAIL、ACYCLIC，有向和无向，各长度的路径数） | 完全相同 |
| 状态从左到右累积（`s + n.kind`），模式外读到终点处的状态，路径变量照常 | 8 条路径各自的状态正确 |
| `mock:echo` 看到走这条边之前的状态、边的属性和端点、到达的点；`{{e, EXC}}`、`{{e, INC}}`、`{{n}}` | 正确 |
| 状态条件剪掉路径；和点条件、边条件一起用；初始状态不通过时没有结果 | 正确 |
| 下界 0 返回起点和初始状态；箭头向左的模式仍从左端点累积 | 正确 |
| 模式外对状态、对终点的条件；一个查询里两个带状态的模式 | 正确 |
| 去重：两条路径带着相同状态到达同一个点，下一步每条边只问一次 | 6 个输入，不去重是 8 个 |
| LIMIT：只搜第一组起点 | 2 个输入，不停是 24 个 |
| 报错：最短路径、非 STRING、状态条件读了别的变量、和 `previous()` 同用、INITIAL 不是常量、变量重名 | 6 条报错 |

另外在 OpenFlights 上用传统表达式做了两个大规模的对照（不调用模型）：`STATE st = n.gt_country ... WHERE st <> 'Canada'` 和等价的边条件 `end_node(r).gt_country <> 'Canada'`，从 ANC 出发 1–3 段，各长度的路径数完全相同（34、1,225、58,539）；把状态表达式换成 `llm('mock:echo', ...)`，12,663 个步分 7 个向量同时求值，结果也相同。

完整回归（`ctest --test-dir build/release/test -j 8`，2026-11-10，包含 [llm_post_g4_fixes.md](llm_post_g4_fixes.md) 的修复）：2,892 个通过 2,891 个；加上 4.5 的 ACYCLIC 修复和它的新用例后 2,893 个通过 2,892 个。唯一失败的仍是 `AnonymousParquetDeleteReload`。

### 4.4 Gemini 实测（LDBC SF0.1，2026-11-10）

第 3 节的负载（100 个帖子，状态是换话题的次数，到 2 时结束），同一个提示词分别用 `semantic_traverse` 和 MATCH 模式里的 STATE（变量名取成一样，模型收到的提示词逐字相同），各跑 4 遍（前两遍 MATCH 里变量叫 `s`、`e`，后两遍叫 `state`、`rel`，结果没有区别）：

| 写法 | 模型调用 | 输入 | 返回的行 | 精确率 | 召回率 | 时间 |
|---|---|---|---|---|---|---|
| 标准答案 | 0 | 0 | 464 | — | — | — |
| `semantic_traverse`（第 3 步） | 36 | 559–562 | 493–498 | 0.72–0.74 | 0.78 | 5.4–6.1 秒 |
| MATCH 模式里的 STATE（第 4 步） | 36 | 550–554 | 480–487 | 0.70–0.71 | 0.73–0.74 | 5.6–7.1 秒 |
| 每条候选边单独问一次，计数在应用里做 | 38 | 599 | 498–510 | 0.76–0.80 | 0.84–0.86 | 3.0–4.5 秒 |

- **调用和输入相同。** 回复链是树，每个点只有一条路径，所以每条路径一行和合并状态后每个状态一行是一回事；两种写法问的是同一批（状态，边，点）。
- **召回率差 4 个点，来自分批的顺序，不是执行。** 用 `mock:echo` 核对过，同一步里模型收到的输入逐字相同。区别在起点的顺序：`semantic_traverse` 按给出的主键顺序（帖子 id 递增，相邻的帖子常在同一个论坛），MATCH 按点在表里的存储顺序，所以同一个问题落在不同的批里。只看第 1 层的 203 个问题（状态都是 0）：`semantic_traverse` 两遍之间回答完全相同，MATCH 两遍之间 98% 相同，而两种写法之间只有 84% 相同（准确率 0.867 对 0.82）。这是批次上下文效应：这一次是相近的消息放在一批里答得更好，和 G4 回复边那组相反。
- **结论不变。** 这个任务里逐边判断仍然更好；带状态的两种写法用在状态更新分解不开的场合。MATCH 里的写法多出来的是：起点由查询选出，结果接着用在后面的子句里，终点、LIMIT 和别的模式一起规划。

脚本：`scripts/llm/eval_g3.py step3`（`g3_match` 一行）。

### 4.5 发现的一个 Ladybug 已有问题：ACYCLIC 的检查（2026-11-10 已修复）

`ACYCLIC` 的检查（`PathsOutputWriter::isAppendAcyclic`）并不保证路径无环：路径的点 v0 … vL 里只比较 v0 … v(L-2)，而且只比较相隔两步以上的点。所以路径可以在最后两步回到前面的点，长度不超过 3 的模式完全不检查。例：图 a→b、b→a、a→c、c→d，`MATCH (s {id:'a'})-[r* ACYCLIC 1..4]->(t)` 返回 a→b→a、a→b→a→b、a→b→a→c。上手指南 8.2 节的梵高航线用的是 `ACYCLIC 1..3`，这个长度下检查不起作用。

**修复（同一天，按要求）。** Ladybug 的定义（上游的测试也是这样期望的）是：路径的中间点两两不同，起点和终点不参加比较，所以 a→b→a→b 仍然返回。原来的检查错开了一个点：枚举路径的栈里每一项存的是边的出发点，不是到达点，代码把栈的第一项当成终点跳过，实际跳过的是最后一个中间点，而起点反而参加了比较。改成：候选的点是中间点时和栈里所有的点比较，是起点时不比较（`PathsOutputWriter::isAppendAcyclic`、`isReplaceTopAcyclic`）；带状态的搜索用同样的规则（`StatePathSearch::canExtendAcyclic`）。

- 上面的图现在返回 a→b→a、a→b→a→b、a→b→a→c，以及 a→b→a→c→d（原来被漏掉：起点 a 又作为中间点出现）；x→b、b→c、c→b、b→d 的图上 x→b→c→b→d 不再返回（b 两次作为中间点）。
- 在三个小图上，`ACYCLIC 1..6` 和"中间点两两不同的 WALK"逐条路径（点和边）比较，三种方向、所有起点，完全相同；加不加 STATE 也相同。
- 上界不超过 3 的模式结果不变（两个中间点相邻，除非有自环否则必然不同），所以梵高航线、LDBC 朋友链和 M3 的对比查询的数字都不受影响。
- 新用例 `AcyclicIntermediateNodes`（`recursive_join/semantic_empty.test`）；`LlmPathState` 里 ACYCLIC 的期望值随之更新。事故记录：[incidents/2026-11-10-acyclic-check-off-by-one-node.md](incidents/2026-11-10-acyclic-check-off-by-one-node.md)。

## 5. 后续

- 第 2.4 节说的"同一层的边对分组依次判断"已经改了：边对、带状态的步现在最多 8 个向量同时求值（见 [llm_post_g4_fixes.md](llm_post_g4_fixes.md)），`previous(r)` 的 39.2 秒降到 26.8–28.2 秒，和固定长度的写法（25.8–27.8 秒）持平。
- 规划器不把递归模式里关系上的条件、相邻对条件和状态算进代价，见算子文档的已知限制。
- 带状态的模式只能从左端点搜；状态条件只能读状态；一个模式一个状态。状态更新分解不开的任务需要带标准答案的数据集才能评估。
- `ACYCLIC` 的检查已修复，见 4.5。定义没有改成 GQL 的（任何点都不重复）：起点和终点仍然可以和中间点重复。
