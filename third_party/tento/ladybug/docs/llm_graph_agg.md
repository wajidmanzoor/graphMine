# 图上的语义聚合 `llm_path_agg` 和 `llm_sg_agg`（2026-11-13）

- 基线：提交 `b672b02737`，加上当时还没提交的实验改动
- 起因：`llm_agg` 概括的是一个分组里的一列值（一部电影的所有影评），关系数据库上的系统也有同样的函数（LOTUS 的 `sem_agg`、BigQuery 的 `AI.AGG`）。图数据库能做的更多：一个分组的行可以拼成一个图结构，比如一个帖子下面所有的回复链，或者一个社区的成员和他们之间的关系。这一期加两个聚合函数，让模型一次看到这个结构，回答关于它的一个问题。

## 1. 用法

```cypher
llm_path_agg(path, model, prompt [, properties])
llm_sg_agg(node, rel, model, prompt [, properties])
llm_sg_agg(node, model, prompt [, properties])
```

两个都是聚合函数，分组方式和 `llm_agg`、`count` 一样：`RETURN` 或 `WITH` 里其他不是聚合的表达式就是分组键，每个分组问模型一次。

- **`llm_path_agg`** 把分组里的所有路径合并成一个图。几条路径共有的点和边只出现一次，点按路径走到它们的先后顺序排列。分组里只有一条路径时，它概括的就是这一条路径（一条回复链）；按帖子分组时，它概括的是帖子下面整棵回复树。`path` 必须是命名路径（`MATCH p = ...`），定长和变长的都可以。
- **`llm_sg_agg`** 把分组里的点和边合并成一个子图：不重复的点，加上两个端点都在这些点里的不重复的边。通向分组之外的边会被去掉，所以把成员的所有边都传进来就行，不用自己筛。不传边时只有点集。
- `properties` 是一个属性名列表，比如 `['content']`。只有列出的属性会发给模型，点和边都按这个列表筛。不写就发全部属性。
- prompt 里只写问题和 `{name TYPE}` 输出，不写 `{{...}}` 输入：要聚合的东西在前面的参数里。输出可以是任何类型，也可以有多个。
- 没有点的分组不问模型，结果是 NULL。

```cypher
-- 一个帖子下面的整个讨论：帖子和所有回复、回复的回复
MATCH p = (post:Post)<-[:replyOf_Post|:replyOf_Comment*1..8]-(:Comment)
WHERE post.id IN [32693, 32756]
RETURN post.id, count(*) AS replies,
       llm_path_agg(p, 'gemini', 'This is a forum thread: a post and the replies under it. Summarize in one {sentence STRING} what the thread is about and how people reacted.', ['content']) AS summary;

-- 每一条回复链各概括一次：按链的最后一条回复分组
MATCH p = (post:Post)<-[:replyOf_Post|:replyOf_Comment*1..8]-(c:Comment)
WHERE post.id = 32693
RETURN c.id, llm_path_agg(p, 'gemini', 'Summarize this chain of replies in one {sentence STRING}.', ['content']);

-- 一个社区的成员有什么共同点，谁是中心
CALL project_graph('kg', ['Person'], ['knows']);
CALL gpu_louvain('kg') WITH node, louvain_id
WITH louvain_id, collect(node) AS ms WHERE size(ms) >= 20 AND size(ms) <= 100
UNWIND ms AS m
OPTIONAL MATCH (m)-[e:knows]->(:Person)
RETURN louvain_id, count(DISTINCT m) AS members,
       llm_sg_agg(m, e, 'gemini', 'These people form a community in a social network; the relationships are their friendships. Say in one sentence what the members have in {common STRING}, and name the three {central LIST<STRING>} members (full names of those with the most friendships inside the community).', ['firstName', 'lastName', 'gender', 'browserUsed', 'language']) AS answer;
```

第三个查询和上手指南 9.8 节问的是同一件事。原来的写法要先 `collect` 成员和成员的内部 id，再用 `OPTIONAL MATCH ... WHERE id(a) IN ids AND id(b) IN ids` 找出成员之间的边，再 `collect` 一次，再用 `subgraph()` 拼起来，最后才调用 `llm()`。现在这些都由聚合函数做。

## 2. 模型收到什么

用 `mock:echo` 可以看到（不调用模型）。一个帖子、五条回复的讨论：

```cypher
MATCH p = (post:Msg)<-[:Reply*1..3]-(:Msg) WHERE post.id = 1
RETURN llm_path_agg(p, 'mock:echo', 'summarize the thread {s STRING}', ['content']);
```

```json
{"paths":{"nodes":[{"ref":"n0","label":"Msg","content":"Which city should I visit"},
                   {"ref":"n1","label":"Msg","content":"Oslo is great"},
                   {"ref":"n2","label":"Msg","content":"Too cold in winter"},
                   {"ref":"n3","label":"Msg","content":"Try Rome"},
                   {"ref":"n4","label":"Msg","content":"Rome is crowded"},
                   {"ref":"n5","label":"Msg","content":"Go in spring"}],
          "edges":{"Reply":[["n1","n0"],["n2","n1"],["n3","n0"],["n4","n3"],["n5","n4"]]}}}
```

- 这个帖子下面有五条回复链，帖子本身在五条链里都出现，合并后只写一次。
- 点的顺序是从帖子出发的深度优先顺序：先是第一条回复和它下面的回复，再是第二条回复和它下面的回复。做法是先把路径按点和边的内部 id 序列排序，再依次走每条路径，第一次遇到的点和边才写出来。排序还保证同一组路径不管以什么顺序收集，得到的输入都一样，保存的答案能命中。
- 边按类型分组，每条边写成 `[from, to]`，两个都是点的 `ref`，方向是存储方向（这里是回复指向被回复的消息）。边有要发送的属性时，属性是第三个元素：`["n0","n1",{"since":2020}]`。
- `llm_sg_agg` 的输入字段叫 `graph`，格式相同，点和边按内部 id 排序。
- 请求里有一句话向模型说明这个格式。

**为什么不沿用 `{{g}}` 的格式。** `subgraph()` 的值写成 `{"ref":..,"label":..,"properties":{..}}` 和 `{"type":..,"from":..,"to":..,"properties":{..}}`。在 LDBC 的讨论上，每条回复的内容平均只有三十多个字符，而这种写法每条回复要多写约 130 个字符的结构（第 3 节的 100 个帖子上，输入共 253,593 个字符）。新格式把属性和 `ref` 写在同一层，边按类型分组后每条只剩 `["n1","n0"]`，结构开销降到约 65 个字符（共 156,026 个字符）。属性名和 `ref`、`label` 重名时，这个点的属性仍然写进 `properties` 里。`{{g}}` 的格式没有改，G1 的结果和已经跑完的实验不受影响。

## 3. 和已有写法的比较

概括一个帖子下面的讨论，之前有三种写法。在 LDBC SF0.1 上取 100 个有 10 条以上回复的帖子（共 1,494 条回复链），用 `mock:echo` 量发给模型的输入长度：

| 写法 | 模型看到的 | 输入字符数 |
|---|---|---|
| `llm_agg(p, ...)` | 每条回复链是一条完整路径，带全部属性 | 1,240,572 |
| `llm_agg(properties(nodes(p), 'content'), ...)` | 每条回复链是一个内容列表，共有的开头重复出现 | 357,035 |
| `llm_path_agg(p, ..., ['content'])` | 合并后的讨论，每条消息一次，带回复关系 | 156,026 |
| `llm_agg(c.content, ...)` | 只有回复的内容，没有帖子，也不知道谁回复谁 | 54,268 |

`llm_path_agg` 比逐条发送回复链少 56% 的输入，同时保留了完整的回复结构。最后一种写法最短，但它是关系数据库上的做法：模型只拿到一袋回复，不知道哪条是回复哪条的。

## 4. 实现

和 `llm_agg` 一样，两个函数都在绑定时改写：

```
llm_path_agg(p, model, prompt, props)
  -> _llm_path_agg_call(config, prompt, _llm_subgraph_keep(_llm_path_graph(collect(p)), props))
llm_sg_agg(n, e, model, prompt, props)
  -> _llm_sg_agg_call(config, prompt, _llm_subgraph_keep(subgraph(collect(n), collect(e)), props))
llm_sg_agg(n, model, prompt)
  -> _llm_sg_agg_call(config, prompt, _llm_node_graph(collect(n)))
```

- `collect` 是普通的聚合，分组由它完成。外面是标量函数，所以分组的攒批、去重、一条语句内共享答案、跨语句保存答案、用量统计都和 `llm_agg` 相同。两个分组得到同一个图时只问一次。
- `_llm_path_graph(paths)` 是新的内部函数，按第 2 节说的顺序合并路径。`_llm_node_graph(nodes)` 把点集包成没有边的子图。`subgraph()` 和 `_llm_subgraph_keep` 是 G1 已有的。
- 运行时多了两种任务（`LlmTaskKind::SUBGRAPH_AGGREGATE`、`PATH_AGGREGATE`）。它们决定请求里说明输入的那句话、保存答案用的键，以及图用新格式序列化（`llm::graphAggregateToJson`）。
- `mock` 对 STRING 输出回答图的大小（`6 nodes, 5 edges`），方便写测试。

改动的文件：`src/function/llm/llm_functions.cpp`（两个改写和注册）、`llm_subgraph.cpp`（合并路径）、`prompt_template.cpp`（新格式）、`llm_runtime.cpp`（任务种类、说明、mock）、`src/include/function/llm/llm_functions.h`、`llm_runtime.h`、`src/function/function_collection.cpp`。

## 5. 用真实模型试跑

LDBC SF0.1，Claude Haiku 5.5，第 1 节的第一个和第三个查询。共 2 次调用、3 个分组，4,305 个 prompt token、1,107 个输出 token。

- 两个帖子（12 条和 17 条回复）各得到一句概括，说出了帖子的内容和回复的反应（多数是 "yes"、"thanks"、"no way!" 这样的短回复，少数引用了类似的文字）。
- 24 人的社区：模型说出的三个中心成员是 Otto Becker、Kenji Matsudaira、Guillermo Irigoyen，和社区内度数最高的三个人一致（上手指南 9.8 节用图查询核对过）。共同点一项，模型回答说这几个属性上看不出共同点，这符合数据：LDBC 的这些属性是随机生成的。

## 6. 测试

`test/test_files/function/llm.test` 的 `LlmGraphAggregates`：两种函数发出的输入、分组、属性列表、只有点、`OPTIONAL MATCH` 没有边、没有点、定长路径、经过 `WITH` 的路径、相同的图只问一次、属性和 `ref`/`label` 重名，以及三种报错。

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*:*semantic*:*shortest_path*"   # 39 个通过
build/release/test/planner/planner_tests                         # 37 个通过
```

## 7. 还没做的

- **图太大时分层聚合。** 现在一个分组的图整个放进一次请求。LDBC SF0.1 上最大的社区有 1,333 人，放不进去。可以按图的结构切块（路径按先后切段，子图按连通的小块切），每块先概括，再把各块的概括连同块之间的边合起来问一次。这是这项功能最值得做的优化。
- **回复链之间共享前缀的概括。** 按回复链分组时，相邻的链有共同的开头。可以让共同开头的概括只算一次。
- **实验用的 Python 引擎还没有重新编译**，论文实验跑的仍然是 11 月 13 日 03:06 的版本。要在实验里用这两个函数，需要先 `make python`。
- 论文的查询集已经加了 W20（路径聚合）和 W21（子图聚合），见 `llm_paper_workload.md` 的功能 13，附录也已重新生成（2026-11-13）。
