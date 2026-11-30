# 论文实验的负载（准备稿，2026-11-12）

这份文档只做准备：选哪些查询、用哪些数据、每个基线能不能写出来、标准答案从哪里来。还没有写任何基线的代码，也没有安装别的系统。带"待测试"的地方是没有跑过、需要先验证的。

## 1. 已经定下来的

来自相关工作文档里你的回复（"需要讨论的问题"第 8 点）和 2026-11-12 的对话：

| 事项 | 决定 |
|---|---|
| 基线 | iPDB、LOTUS、FlockMTL、BigQuery、Neo4j、Memgraph |
| 负载 | 12 个功能，每个 1–2 条查询，数据集不限；SemBench 里能翻译成 Cypher 的查询也可以用 |
| 指标 | 延迟、模型调用次数、token 和费用、结果质量 |
| 结果质量 | 模型的错误无法控制。仿照 iPDB 用 rank-precision；或者用一个贵的模型、不做任何优化、一条数据一条数据地问，得到近似的标准答案（Opus 5.5） |
| 规模 | LDBC SNB 规模因子 0.1 够用 |
| 被测模型（2026-11-12 定） | Claude Haiku 5.5 和 Gemini 3.8 Flash，走 OpenRouter；REALLMS 上的三个模型 gemma4、gpt-oss-120b、qwen3.8（印第安纳大学的共用平台，密钥在环境变量 `REALLMS_API_KEY`）。不用 gpt-6-luna |
| 参考模型 | Claude Opus 5.5，走 OpenRouter，逐行判断、不做任何优化 |
| 基线用的模型 | 基线都走 OpenRouter；BigQuery 只能用 Gemini，只比 Gemini 3.8 Flash。BigQuery 已不支持 Gemini 2.5 Flash，所以之前在 2.5 Flash 上的数字不能直接和它比 |
| 参考答案的范围 | Opus 5.5 只给三条查询找答案，放到所有实验的最后做（2026-11-12 定）：W4（各系统返回过的帖子，算 precision@5）、W5 的年份（500 部电影；类型用 `genre_gt`）、W12（在 Tentō 上用 Opus 跑 W12 本身，一次一行，得到参考路线集合）。其余查询用自带或按规则算出的标准答案：W1、W3、W7、W11 用 `sentiment_gt`；W8 用每部电影 `sentiment_gt` 的好评比例排序；W2、W5 的类型用 `genre_gt`（10 部没标注的去掉，回答和任一标注类型一致就算对）；W9 是固定的五个分级；W10、W13、W18 用 `gt_country`；W14 用 `gt_country` 加国家到大洲的对照表；W15 按话题标签的规则；W16 用图查询算；W21 用公司所在的国家和组内的度数（2026-11-13 加）。W6、W17 的摘要、W19 和 W20 的摘要不评质量，只比代价 |
| 重复次数 | 每组配置跑 3 遍，报告中位数 |
| 大查询 | 全表扫描的查询（W7 在基线上、W7 关掉提前停止）只跑一遍，五个模型都跑，包括 REALLMS（2026-11-12 定）。BigQuery 上的 W3、W7 也只跑一遍，跑到两小时上限：它的执行计划把 AI.IF 放在连接之前，W3 在全部 83,706 条影评上调用模型（不是连接后的 605 条）；吞吐约每分钟 800 次调用、约三分之一被 429 限流，所以都会超时（2026-11-12 实测，用户定；W3 超时，约 96,000 次调用，约 $18）。W4 原先也算在内，但它第一遍 34 分钟就跑完了（AI.IF 在连接之后，对 15,445 个带重复的连接结果逐行调用，没有去重），所以照常跑三遍 |
| 时间上限 | 每次运行最多两小时，任何平台、任何模型、任何查询都一样，包括 Tentō（2026-11-12 定）。超过的记为超时（timeout），并记下到那时为止的调用次数 |
| Neo4j | 放到最后，和 BigQuery 一起做。五个测试模型都能用，不改 Neo4j 的代码：GenAI 插件的 OpenAI provider 读服务器端配置 `$NEO4J_CONF/genai.conf` 里的 `genai.openai.baseurl`，把请求发到 `<baseurl>/responses`（OpenAI Responses API）；OpenRouter 和 REALLMS 都支持这个接口。指向计数代理即可（`genai.openai.baseurl=http://host.docker.internal:<端口>/v1`），换平台要重启容器（配置只在启动时读）。2026-11-12 测过：`ai.text.completion`（Gemini 3.8 Flash、Haiku 5.5）、`ai.text.structuredCompletion`、`ai.text.aggregateCompletion` 都通；REALLMS 的 `/responses` 也通。Vertex AI 那条路只能用亚洲区域的 gemini-3.5-flash 和 gemini-4-argon，不用 |
| 延迟 | 参考意义有限：REALLMS 是学生共用的平台，延迟可能较高；论文里说明这一点，跨系统的比较以调用次数、token、费用和结果质量为主 |
| 和 iPDB 的关系 | 论文里不描述；移植来的优化正文里不用讲，实验里可以出现 |
| 对比的原则 | 只在基线原生支持的功能上比较，不替基线手写等价的实现；图专属的功能（路径、状态、子图）不翻译成 SQL |
| 投稿 | PVLDB，2027 年 3 月 |

## 2. 数据集

| 数据集 | 库 | 规模 | 自带的标准答案 |
|---|---|---|---|
| SemanticMovies | `semantic_movies.lbdb` | 4,999 部电影，91,258 条影评（83,706 条有文本），演职人员和 `WORKED_ON` | 影评的 `sentiment_gt`，电影的 `genre_gt` |
| OpenFlights | `flights.lbdb`、`flights_code.lbdb`（只有代码）、`flights_country.lbdb`（加 235 个国家） | 6,072 个机场，`FLIGHT` | 机场的 `gt_country` |
| LDBC SNB SF0.1 | `ldbc.lbdb` | 社交网络：人、`knows`、帖子、评论、回复 | 没有；回复链的话题标签可以从文本规则得到（G3 用过） |
| 知识图谱 | `kg.lbdb`（空库） | 由模型生成 | 没有 |
| SemBench Movie | 还没导入 | 2,000 条影评（仓库自带的规模） | `scoreSentiment`，以及每条查询的标准 SQL |
| Fashion Product Images（测试用，W22、W23） | `ecomm_sf500.lbdb`（`Product`：属性、图片路径、图片向量；`ProductText`：标题和描述及其文本向量；`Image`：图片路径和图片向量；三个 HNSW 索引），商品数据在 `~/lbug_data/ecomm_sf500/products.json`，图片在 `~/lbug_data/paper_eval/sembench_ecomm/fashion-dataset/images/` | SemBench ecomm 的 sf500 样本：500 个商品，每个一张图（SemBench 的 `download.py`：DuckDB reservoir 抽 457 个，再加 43 个固定 id，和 SemBench 仓库里 BigQuery 在 sf500 上的 Q3 结果逐个吻合）。2026-11-18 起取代我们自己抽的 fashion500（497 个商品，已删除） | 商品自带的 `article_type`、`base_colour` 等属性 |
| Visual Genome v1.2（测试用，W24） | `vg100.lbdb`，图片和标注在 `~/lbug_data/vg100/` | 前 100 张图（id 1–100） | `gt.json`：人工标注的物体（名称、synset、属性）和关系 |

SemanticMovies 和 SemBench Movie 都来自烂番茄影评数据；iPDB 的论文两个都用了。

## 3. 和每个基线比什么

原则（2026-11-12 定）：

- **只在基线原生支持的功能上比较。** 基线没有对应写法的功能，不替它手写一个等价的实现，表里记作"—"。用普通文本补全加客户端解析来近似也不算（2026-11-19 定：Memgraph 的 W5、W6，Neo4j 和 Memgraph 的 W8 因此在表 4 里标为不可表达，原来的运行记录保留在 baselines/ 下）。
- **关系数据库上的系统只参加固定模式的功能（1–7）。** 功能 8–12 是图上的功能，不翻译成 SQL，也不用递归 SQL 去模拟。
- **图专属的功能是我们要突出的。** 功能对比表里其他系统在这几行是空的；实验里用我们自己的系统做对照（关掉对应的功能或优化）。

"比"表示参加对比；"待测试"表示语法上可能支持，要先试一次；"—"表示不支持，不比较。

| 功能 | iPDB | LOTUS | FlockMTL | BigQuery | Neo4j | Memgraph |
|---|---|---|---|---|---|---|
| 1 语义投影 | 比 | 比（`sem_map`） | 比（`llm_complete`） | 比（`AI.GENERATE`） | 比（`ai.text.completion`） | 比（`llm.complete`） |
| 2 语义选择 | 比 | 比（`sem_filter`） | 比（`llm_filter`） | 比（`AI.IF`） | 比（函数写在 `WHERE` 里） | 比（函数写在 `WHERE` 里） |
| 3 多个输出 | 比 | 比（`sem_extract`） | 比（JSON 输出） | 比（带输出 schema） | 比（`structuredCompletion`） | — |
| 4 语义聚合 | 比（`LLM AGG`） | 比（`sem_agg`） | 比（`llm_reduce`） | 待确认有没有原生的聚合 | 比（`aggregateCompletion`） | — |
| 5 语义打分 | 比（整数输出再排序） | 比（`sem_topk`） | 比（`llm_rerank`） | 比（`AI.SCORE`） | —（2026-11-19 定：只有文本补全，由客户端把回答解析成数字，不算原生打分） | —（同 Neo4j） |
| 6 生成一张表 | 比（`FROM LLM ...`） | — | — | — | — | — |
| 7 语义连接 | 比 | 比（`sem_join`） | 比（连接条件里的 `llm_filter`） | 比（连接条件里的 `AI.IF`） | 比（函数读两个变量） | 比（函数读两个变量） |
| 8 递归模式里的语义谓词 | — | — | — | — | 待测试 | 待测试 |
| 9 整条路径上的语义谓词 | — | — | — | — | — | — |
| 10 带状态的遍历 | — | — | — | — | — | — |
| 11 子图作为输入 | — | — | — | — | — | — |
| 12 把回答写回图里 | — | — | — | — | 比（`SET`） | 比（`SET`） |
| 13 图上的语义聚合（2026-11-13 加） | — | — | — | — | — | — |

**各组功能怎么对比。**

| 功能 | 外部基线 | 我们自己的对照 |
|---|---|---|
| 1–7（固定模式） | 表里标"比"的系统；SemBench Movie 的 10 条也放在这一组 | 关掉各项优化（合批、位置、`LIMIT` 提前停止、连接改写） |
| 8（递归模式里的语义谓词） | Neo4j、Memgraph，如果测试通过 | 关掉路径剪枝（`semantic_path_pruning=false`，搜索前判断整张表） |
| 9（整条路径上的语义谓词） | 没有 | 关掉路径改写（`semantic_path_decomposition=false`，每条路径问一次） |
| 10（带状态的遍历） | 没有 | 每条候选边单独问一次、状态在应用程序里算（G3 测过：38 次调用、599 个输入） |
| 11（子图作为输入） | 没有 | 不同的分批方式和共享上下文（G4 的消融） |
| 12（写回图里） | Neo4j、Memgraph | 关掉合批（一行一次调用） |

**要先做的测试只剩两项**，都在图数据库上：

1. Neo4j：`ai.text.completion` 能不能写在量化路径模式的内联 `WHERE` 里，调用多少次。
2. Memgraph：`llm.complete` 能不能写在变长路径的过滤条件里。

测不通的话，功能 8 也记作"—"。原来列的递归 CTE 测试（iPDB、FlockMTL、BigQuery）不做了。

## 4. 查询清单

每条查询都取自已经在我们的系统上跑过的查询（上手指南或各期的评估），下面的调用次数是当时用 Gemini 2.5 Flash 测到的，只作参考；正式实验要按第 1 节的模型重跑。

### 功能 1：语义投影

**W1，SemanticMovies。** 一位导演的三部电影的每条影评是否负面。605 条影评；标准答案 `sentiment_gt`。

```cypher
MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review)
WHERE p.name = 'Shyamalan, M. Night' AND w.role = 'director'
RETURN r.id, llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}') AS negative;
```

**W2，SemanticMovies。** 从剧情抽取电影类型，取 500 部电影；标准答案 `genre_gt`。

```cypher
MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500
RETURN m.id, llm('gemini', 'What is the main {genre STRING} (one word) of the movie with the plot {{m.plot}}?') AS genre;
```

### 功能 2：语义选择

**W3，SemanticMovies。** 上手指南 7.7：一位导演的电影的负面影评（三跳模式）。43 次调用，605 个输入；标准答案 `sentiment_gt`。

```cypher
MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review)
WHERE p.name = 'Shyamalan, M. Night' AND w.role = 'director'
  AND llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}')
RETURN m.title, count(*) AS negative_reviews ORDER BY m.title;
```

**W4，LDBC。** 上手指南 9.3：朋友的朋友的帖子里提到运动员的，取 5 条。3–4 次调用（不提前停止 147 次）。没有自带的标准答案，用参考模型。

```cypher
MATCH (p:Person)-[:knows]-(:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post)
WHERE p.id = 35184372089981 AND f.id <> 35184372089981 AND post.content <> ''
  AND llm('gemini', 'Does the post {{post.content}} mention an athlete (a sports player)? {yes BOOLEAN}')
RETURN f.firstName + ' ' + f.lastName AS author, left(post.content, 60) AS post LIMIT 5;
```

### 功能 3：多个输出

**W5，SemanticMovies。** 一次调用给出类型和年份，500 部电影；类型的标准答案是 `genre_gt`。

```cypher
MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 500
WITH m, llm('gemini', 'Give the main {genre STRING} (one word) and the release {year INT64} of the movie {{m.title}} with the plot {{m.plot}}') AS info
RETURN m.id, info.genre AS genre, info.year AS year;
```

### 功能 4：语义聚合

**W6，SemanticMovies。** 一位导演的每部电影，把影评总结成一句话。3 组。没有标准答案，只比代价（不让参考模型打分，2026-11-12 定）。

```cypher
MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review)
WHERE p.name = 'Shyamalan, M. Night' AND w.role = 'director'
RETURN m.title, count(r.text) AS reviews,
       llm_agg(r.text, 'gemini', 'These are reviews of one film. Summarize in one {sentence STRING} what the critics think of it.') AS summary;
```

### 功能 5：语义打分

**W7，SemanticMovies。** 上手指南 7.21：全部有文本的影评里最负面的 5 条。15 次调用（不提前停止 5,243 次）；标准答案 `sentiment_gt`（返回的行里有多少确实是负面的）。

```cypher
MATCH (r:Review) WHERE r.text IS NOT NULL
RETURN r.id, llm_score('gemini', 'How negative is this movie review? {{r.text}}') AS s
ORDER BY s DESC LIMIT 5;
```

**W8，SemanticMovies。** 按影评的平均分给一位导演的电影排序（打分之后聚合，对应 SemBench Movie 的 Q10）。打分之上有聚合，不提前停止。

```cypher
MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review)
WHERE p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND r.text IS NOT NULL
RETURN m.title, avg(llm_score('gemini', 'How much did the reviewer like the movie? {{r.text}}', 1, 5)) AS score
ORDER BY score DESC;
```

### 功能 6：生成一张表

只和 iPDB 比。

**W9，不需要数据。** 上手指南 4.7。1 次调用；标准答案是五个分级（G、PG、PG-13、R、NC-17）。

```cypher
CALL llm_generate('gemini', 'List the US film maturity ratings (MPAA) as {label STRING} with a short {description STRING}') RETURN *;
```

### 功能 7：语义连接

**W10，OpenFlights 加国家表。** 上手指南 8.10：12 个机场和 235 个国家配对。改写后 19 次调用、247 个输入（不改写 178 次、2,820 个输入）；标准答案 `gt_country`。

```cypher
MATCH (a:Airport), (c:Country)
WHERE a.code IN ['JFK', 'LHR', 'CDG', 'NRT', 'SYD', 'GRU', 'YYZ', 'FRA', 'MAD', 'DEL', 'JNB', 'MEX']
  AND llm('gemini', 'Is the airport with IATA code {{a.code}} located in the country {{c.name}}? {yes BOOLEAN}')
RETURN a.code, c.name ORDER BY a.code;
```

**W11，SemanticMovies。** 上手指南 7.9：语义谓词同时读影评和电影，只能放在连接之后。28 次调用，446 个输入；标准答案 `sentiment_gt`。

```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
WHERE r.critic = 'James Berardinelli'
  AND llm('gemini', 'Does the movie review {{r.text}} of the movie {{m.title}} express a negative opinion of it? {yes BOOLEAN}')
RETURN count(*) AS negative;
```

### 功能 8：递归模式里的语义谓词

图专属：不翻译成 SQL。对照是关掉路径剪枝的我们自己，以及测试通过时的 Neo4j 和 Memgraph。

**W12，OpenFlights。** 上手指南 8.2：从纽约出发一到三段航班，起点之后每一站都是展出梵高作品的欧洲城市。446 次调用，7,068 个输入；80,407 条航线。没有自带的标准答案，用参考模型逐个机场判断。

```cypher
MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE llm('gemini', 'Is the city served by the airport with IATA code {{n.code}} in Europe, and does a museum or gallery in that city exhibit works by Vincent van Gogh? {yes BOOLEAN}'))]->(t:Airport)
WHERE llm('gemini', 'Does the airport with IATA code {{s.code}} serve New York City? {yes BOOLEAN}')
  AND llm('gemini', 'Is the city served by the airport with IATA code {{t.code}} in Europe, and does a museum or gallery in that city exhibit works by Vincent van Gogh? {yes BOOLEAN}')
RETURN count(*) AS routes, count(DISTINCT t) AS end_airports;
```

**W13，OpenFlights。** 上手指南 8.5：从檀香山出发一到两段美国国内航班，语义谓词在关系上、读关系的两端。152 次调用；标准答案用 `gt_country` 写成同样的传统谓词（348 个机场）。

```cypher
MATCH (s:Airport)-[r:FLIGHT* 1..2 (e, n | WHERE llm('gemini', 'Is the flight {{e, INC}} a domestic flight within the United States, i.e. are both of its airports in the United States? {yes BOOLEAN}'))]->(t:Airport)
WHERE s.code = 'HNL' RETURN count(DISTINCT t) AS reached;
```

备选：上手指南 8.4（最短路径，122 次调用，标准答案 `gt_country`）和 9.6（LDBC 三跳朋友链，25 次调用）。

### 功能 9：整条路径上的语义谓词

图专属：只在我们的系统上运行，对照是关掉路径改写。

**W14，OpenFlights（只有代码）。** 上手指南 8.8：从 JFK 出发一到两段航班，起点之后每一站都在欧洲；语义谓词读整条路径 `{{p}}`。改写成逐节点的语义谓词后 58 次调用。标准答案可以由 `gt_country` 加一张国家到大洲的表得到。

```cypher
MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..2]->(t:Airport)
WHERE s.code = 'JFK' AND llm('gemini', 'Is {{p}} a trip on which every stop after the start is an airport located in Europe? {yes BOOLEAN}')
RETURN count(*) AS routes, count(DISTINCT t) AS end_airports;
```

### 功能 10：带状态的遍历

图专属：只在我们的系统上运行，对照是逐条边判断、状态在应用程序里算。

**W15，LDBC。** G3 的负载：100 个帖子下面的回复链，状态是换话题的次数，到 2 时不再延伸。36 次调用，约 550 个输入；标准答案由消息里的话题标签按规则算出（464 行），当时的精确率 0.70–0.71、召回率 0.73–0.74。查询的形状如下，完整的提示词在 `llm_g3_changes.md` 第 4 节。

```cypher
MATCH (p:Post)<-[r:replyOf_Comment|replyOf_Post* 1..4 (e, n |
        STATE s = llm('gemini', 'Changes so far: {{s}}. Message: {{end_node(e).content}}
            Reply: {{start_node(e).content}} ... {state STRING}') INITIAL '0'
        WHERE s <> '2')]-(c:Comment)
WHERE <100 个起点帖子>
RETURN p.id, c.id, length(r), s;
```

### 功能 11：子图作为输入

图专属：只在我们的系统上运行，对照是 G4 的几种分批方式。

**W16，LDBC。** 上手指南 9.7 和 G4 的消融：有 4 到 10 个朋友的每个人，把朋友和朋友之间的 `knows` 作为一个子图，问"有没有一个朋友和其他朋友都不认识"。384 个子图，24–25 次调用；标准答案由图查询直接算出，当时的准确率 0.997–1.000。

```cypher
MATCH (p:Person)-[:knows]-(f:Person)
WITH p, collect(DISTINCT f) AS fs, collect(DISTINCT id(f)) AS ids WHERE size(fs) >= 4 AND size(fs) <= 10
OPTIONAL MATCH (a:Person)-[k:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids
WITH p, fs, collect(k) AS ks
WITH p, subgraph(fs, ks) AS g
RETURN p.id, llm('gemini', 'Here are the friends of a person and the friendships among them: {{g {.firstName}}}. Is there a friend who knows none of the other friends? {yes BOOLEAN}') AS isolated;
```

**W17，LDBC。** 上手指南 9.8：一个社区作为子图，给出两句话的摘要和三个中心成员。1 次调用；中心成员可以和社区内度数最高的三个人对照。

### 功能 12：把回答写回图里

只和 Neo4j、Memgraph 比。

**W18，OpenFlights（只有代码）。** 上手指南 8.9：给 296 个机场写入国家。20 次调用；标准答案 `gt_country`。

```cypher
ALTER TABLE Airport ADD country STRING;
MATCH (a:Airport) WHERE a.code < 'ATZ'
SET a.country = llm('gemini', 'In which {country STRING} is the airport with IATA code {{a.code}}?');
```

**W19，知识图谱（空库）。** 上手指南 10.2、10.3：让模型列出大学和教授并建成节点和关系。3 次调用。没有标准答案，只比能不能写和代价。

### 功能 13：图上的语义聚合（2026-11-13 加）

图专属：只在我们的系统上运行。一个分组的行拼成一个图结构（路径合并成的图、成员和成员之间的关系），模型一次看到整个结构。函数和设计见 `llm_graph_agg.md`。要先重新编译实验用的 Python 引擎（`make python`）才能跑；在旧引擎上 `run_tento.py` 会跳过这两条，不记为失败。

**W20，LDBC。** 路径聚合：W15 的 100 个帖子，每个帖子下面的整个讨论（所有回复和回复的回复，最多 8 层）概括成一句话。按帖子分组，每组的回复链合并成一个图，共有的消息只出现一次。没有标准答案，只比代价；可以和"逐条发送回复链"的写法比输入长度（`llm_graph_agg.md` 第 3 节）。

```cypher
MATCH p = (post:Post)<-[:replyOf_Post|:replyOf_Comment* 1..8]-(:Comment)
WHERE post.id IN <W15 的 100 个帖子>
RETURN post.id, count(*) AS replies,
       llm_path_agg(p, 'gemini', 'This is a forum thread: a post and the replies under it. Summarize in one {sentence STRING} what the thread is about and how people reacted.', ['content']) AS summary
ORDER BY post.id;
```

**W21，LDBC。** 子图聚合：员工数在 20 到 40 之间的 20 家公司，每家的员工和员工之间的好友关系作为一个子图，问成员的共同点、大多数人可能来自的国家和三个中心成员。不告诉模型这是什么组。标准答案：国家是公司所在的国家（LDBC 按国家生成姓名），中心成员和组内度数最高的三个人对照（并列都算对）。

```cypher
MATCH (o:Organisation)<-[:workAt]-(m:Person)
WITH o, collect(DISTINCT m) AS ms, count(DISTINCT m) AS members WHERE members >= 20 AND members <= 40
UNWIND ms AS m OPTIONAL MATCH (m)-[e:knows]->(:Person)
RETURN o.name AS company, members,
       llm_sg_agg(m, e, 'gemini', 'These people form a group in a social network; the relationships are their friendships. Say in one sentence what the members have in {common STRING}, give the {country STRING} that most of them most likely come from, and name the three {central LIST<STRING>} members (full names of those with the most friendships inside the group).', ['firstName', 'lastName', 'gender', 'browserUsed']) AS answer
ORDER BY company;
```

为什么按公司分组：原本想用社区算法找出的社区，但在这个图上 Louvain 只分出一个 1,333 人的社区、一个 24 人的社区（就是 W17 用的那个），其余 171 个都是单人。LDBC 的兴趣小组（"Group for ..." 论坛）有 38 个是 20 到 40 人，但成员之间几乎没有好友关系（28 人里只有 2 条）。公司员工之间的好友关系多得多（每家 3 到 43 条），而且有一个能检验的共同点。

**试跑（2026-11-13，新编译的命令行，LDBC SF0.1 的副本，Haiku 5.5）。** W20：100 个分组，7 次调用，88,214 个输入 token、12,146 个输出 token；每句概括都说出了帖子的内容和回复的反应。W21：20 个分组，2 次调用，31,961 个输入 token、12,798 个输出 token；国家 20 家全对（16 家印度、3 家中国、1 家越南），共同点都答成姓名来自同一个国家，中心成员 60 个里 59 个在组内度数的前三名。

### 功能 14：图片作为输入（测试用，2026-11-15 加；是否进论文的表 3 由用户定）

`workload.py` 里标了 `test`，`run_tento.py` 只在 `--queries` 点名时才跑。需要能读图片的引擎（`{{x, IMAGE}}`；W22 还要向量扩展，W24 还要 `llm_build_graph` 的 `images :=`），说明在 `docs/llm_semantic_operators.md` 的 Image inputs 和 Building a graph from images。

**W22，以图片向量为 join 索引的描述配图。** 仿 SemBench ecomm Q8（Q8b）：描述至少 2,000 字的 10 个商品（SemBench 的 3,000 字在这个样本里只剩 1 个），问 500 张商品图里哪些符合各自的描述。库里存了图片向量（`Image`）和标题加描述的文本向量（`ProductText`），都是 `google/gemini-embedding-2`、768 维、同一个空间，各有一个 HNSW 索引。默认配置 `semantic_join_knn=3`：引擎从每个长描述出发（带过滤条件的一边作源）在图片的 HNSW 索引上取 top-3，模型只判断这些候选对；`knn1` 取 top-1；`no_index` 两两全判（5,000 对）。查询在 `setup` 里加载向量扩展，`run_tento.py` 把 `{EXT}` 换成仓库的 `extension/` 目录。标准答案：每段描述配它自己商品的图。

**W23，同类同色的图片 join（拆解）。** 仿 SemBench ecomm Q9：价格低于 800、主色是六种纯色之一（且没有第二、三种颜色）的 28 个商品，每个有序对只看两张商品图，判断是不是同一类东西、主色是否相同。默认配置开着 join 拆解：规划时问模型这个问题能不能拆成"每张图一个值、比较是否相等"，能拆就每张图问一次（28 行），再按值做 hash join；`no_decomposition` 两两全判（756 对）。标准答案：`article_type` 和 `base_colour` 都相同的对。

**W24，用图片建图（2026-11-15 前叫 W23）。** `llm_build_graph` 加 `images := 'Img.file'`：模型先看 4 张样例图设计 schema，再每张图问一次，抽出物体和关系建成图，每个物体连到它所在的图片。描述用 2026-11-15 评估里关系找得最多的"场景图"说法（一张节点表，一张以谓词为属性的关系表）。runner 默认关掉 answer store，这条查询在 `setup` 里打开：合并实体、连图片、建关系几条语句问的是同一个问题，靠存下的答案每张图只问一次；拷来的库没有答案，每次运行仍从零开始。后两条语句返回建出的物体和关系，供评估用；标准答案是 `gt.json`，评分方法同 `llm_semantic_operators.md` 里的评估（物体和关系的精确率、召回率）。

**W24 试跑（2026-11-15，worktree 的引擎，Haiku 5.5，当时叫 W23）。** 先用当时的默认每个请求 16 张图：8 次调用，70,611 + 57,466 个 token，$0.036，42 秒，713 个物体、474 条关系；按评估里的严格词形匹配，物体精确率 0.66、召回率 0.22，关系 0.09、0.02。改成默认每个请求 4 张图（`llm_batch_images`，2026-11-15）后：26 次调用（1 次设计，25 次抽取），104 张图，95,362 + 66,597 个 token，$0.043，25 秒，1,084 个物体（每张图 10.8 个）、729 条关系；物体 0.77、0.32，关系 0.13、0.04。一个回复里图越多，模型对每张写得越少。

**runner 运行（2026-11-15，worktree 的引擎，Haiku 5.5，`run_tento.py --models h55 --queries W22 W23 W24`，默认配置各 3 次，消融各 1 次；W22、W23 当时在 fashion500 上，497 个商品，W22 有 14 个长描述、全判 6,958 对，W23 有 35 个商品、全判 1,190 对）。** 结果文件和评分脚本在 `~/lbug_data/paper_eval/tento_images/`（`score_w22_w23.py`、`score_w24.py`）。"问的行"是去重后真正发给模型的行；请求数含规划时的 1 次（W23 的拆解）。

| 查询 | 配置 | 问的行 | 请求 | 图片 | 输入 + 输出 token | 费用 | 时间 | 质量 |
|---|---|---|---|---|---|---|---|---|
| W22 | 默认 `semantic_join_knn=3`，3 次 | 42 | 10 | 36 | 164,207 + 4,025–4,214 | $0.018 | 8.0–10.1 s | F1 0.703 / 0.684 / 0.684（R 0.93） |
| W22 | `knn1` | 14 | 5 | 14 | 63,772 + 1,530 | $0.007 | 7.5 s | F1 0.963（P 1.00，R 0.93） |
| W22 | `no_index`（全判） | 6,958 | 453 | 869 | 10,870,792 + 211,369 | $1.193 | 105 s | F1 0.368（P 0.23，R 1.00） |
| W23 | 默认（拆解），修复前 3 次（结果移到 `before_w23_fix/`） | 70 / 35 / 35 | 23 / 13 / 11 | 70 / 35 / 35 | 287,681 + 3,228 等 | $0.030 / 0.016 / 0.015 | 22.5 / 15.0 / 10.5 s | F1 0.560 / 0.969 / 0.774 |
| W23 | 默认，修复后 5 次 | 35 | 10–12 | 35 | 143,983–144,424 + 1,765–3,031 | $0.015–0.016 | 10.5–12.8 s | F1 0.724 / 0.838 / 0.571 / 0.838 / 0.738，结果都对称 |
| W23 | `no_decomposition`（全判） | 1,190 | 439 | 1,609 | 6,561,152 + 44,169 | $0.678 | 92.7 s | F1 0.537（P 0.45，R 0.67） |
| W24 | 默认，3 次 | 300 到达，100 问 | 26 / 26 / 28 | 104 | 93,862–96,387 + 57,653–64,388 | $0.038–0.042 | 25–28 s | 物体 P 0.73–0.75、R 0.29–0.30；关系 P 0.10–0.13、R 0.03–0.04（906–1,083 个物体，653–763 条关系） |

要点：
- **W22**：HNSW 候选把判断的对从 6,958 减到 42（k=3）或 14（k=1），费用从 $1.19 降到 $0.018 或 $0.007，F1 从 0.37 升到 0.70 或 0.96。全判时模型把许多相似商品的图也判成"符合"（P 0.23），候选少了反而更准。三次默认运行几乎一样。
- **W23 的波动来自规划。** 拆解时，规划模型给两边各写一条抽取 prompt。修复前，两条措辞相同时两边共用一个运行时（`shareRuntime`），每张图问一次（35 行）；措辞不同时，每张图被问两次（70 行），同一张图可能得到两个不同的值，第 1 次运行只找回 44% 的对，结果也不对称。修复（2026-11-15，`bind_semantic_rewrite.cpp`）：两边读同一张表的同一属性时，两边都用第一条 prompt。修复后 5 次都只问 35 行，结果都对称，费用约 $0.015，是全判（$0.68）的 1/44。F1 仍在 0.57 和 0.84 之间：每次运行都重新问规划问题，模型写的抽取 prompt 决定标签有多细（只要一个名词时，衬衫和 T 恤会归成一类）。这是模型行为，记作限制。
- **W24**：每次 26–28 个请求、约 $0.04、半分钟，物体的词形精确率约 0.74；VG 的标注不全，词形匹配又严格，召回率只是下限。

**join 做法选择的修复（2026-11-15 晚，主目录的引擎）。** planner 对 semantic join 的选择顺序不变：先问能不能拆解，不能拆、设了 `semantic_join_knn` 且结构满足时用 kNN 候选，否则逐对判断。这次改了四处（`docs/llm_semantic_operators.md` 的 kNN candidates for semantic joins 和 Plan-time rewrites）：

1. **拆解后不再退化成 cross product**（`filter_push_down_optimizer.cpp`）：`a.id <> b.id` 这样两边都用到的便宜过滤夹在拆出的等式和 cross product 之间时，hash join 照样放到它下面。W23 到达 `llm()` 的行从 2,380 降到 70（35 张图 × 两边），问模型的仍是 35 行。
2. **自连接的 kNN 只在查询排除 (a, a) 时才排除自己**：WHERE 里有 `a <> b`、`id(a) <> id(b)` 或主键不等时传 `exclude_self := true`；否则 (a, a) 本来就是 MATCH 的一对，保留它并取 k+1 个，让每个节点仍有 k 个别的候选。（`VECTOR_KNN_JOIN` 对同一张表本来默认排除自己，所以以前的问题是没写 `a <> b` 的查询丢了 (a, a)，不是自己占了名额。）
3. **两边自己的普通过滤条件在搜索之前套上**：改写把它们写回 Cypher，作为 `VECTOR_KNN_JOIN` 新的 `source_filter` / `target_filter` 参数（一个 `MATCH (n:T) WHERE ... RETURN n` 查询，和投影图的过滤一样做成 HNSW 搜索的 mask）。
4. **新的规划问题 `semantic_join_knn_check`（默认开）**：拆解被拒、kNN 结构满足时，再问模型 kNN 候选适不适合这个 semantic predicate（整体是否匹配 → 适合；读出某个属性再比较 → 不适合）；不适合就逐对判断。关掉恢复以前的行为。

Haiku 5.5 实测（`run_tento.py --models h55 --queries W22 W23 --configs default --runs 3`，结果在 `~/lbug_data/paper_eval/tento_images/after_join_fix/`）：

| 查询 | 问的行 | 到达 `llm()` 的行 | 请求 | 图片 | 输入 + 输出 token | 费用 | 时间 | 质量 |
|---|---|---|---|---|---|---|---|---|
| W22 修前（3 次） | 42 | 42 | 10 | 36 | 164,207 + 4,025–4,214 | $0.018–0.019 | 8.0–10.1 s | F1 0.703 / 0.684 / 0.684 |
| W22 修后（3 次） | 42 | 42 | 14 / 11 / 14 | 36 | 164,991 + 3,478–4,590 | $0.018–0.019 | 9.0–11.0 s | F1 0.684 / 0.684 / 0.703 |
| W23 修前（修了共用指令后的 5 次） | 35 | 2,380 | 10–12 | 35 | 143,983–144,424 + 1,765–3,031 | $0.015–0.016 | 10.5–12.8 s | F1 0.57–0.84 |
| W23 修后（3 次） | 35 | 70 | 10 | 35 | 144,001–144,523 + 2,035–2,789 | $0.015–0.016 | 11.3–14.8 s | F1 0.838 / 0.733 / 0.899，都对称 |

W22 每次多一个规划请求（kNN 检查，输入多 784 token）；11 到 14 次请求之间的差别是重试，token 完全一样。W23 的 hash join 不改变问模型的行数（以前靠缓存去重），只是去掉了 2,310 行逐对比较；F1 的波动仍来自每次重新问的拆解问题。

规划选择重新统计（`join_choice/plan_choice.py`，每条查询 5 个新进程，只发规划请求；修后结果 `after_join_fix/plan_choice_5_after.json`）：

| join | 修前 | 修后 |
|---|---|---|
| W22 描述配图 | kNN 5 | kNN 5 |
| Q14 白袜子配描述 | kNN 5 | kNN 5 |
| 是不是同一类商品（文→图） | 拆解 3，kNN 2 | 拆解 3，kNN 1，逐对 1 |
| W23 同类同色 | 拆解 5（cross product） | 拆解 5（hash join） |
| Q10 的两两条件：同色同品牌 | kNN 4，拆解 1 | 逐对 4，拆解 1 |
| Q11 的两两条件：同品牌 | kNN 5 | 逐对 5 |
| 两张图看起来像不像 | kNN 5 | kNN 5 |
| 是不是同一件商品 | kNN 5 | kNN 2，逐对 3 |
| Q10 原样三路 join | 拆解 4（cross product），逐对 1 | 拆解 2（cross product），逐对 3 |

kNN 召回上限（`knn_ceiling.py`，不调模型；自连接都排除自己；候选数 / 召回）：

| join | k=1 修前 → 修后 | k=3 修前 → 修后 | k=10 修前 → 修后 |
|---|---|---|---|
| W22 描述配图 | 14 / 1.00 → 14 / 1.00 | 42 / 1.00 → 42 / 1.00 | 140 / 1.00 → 140 / 1.00 |
| W23 同类同色 | 5 / 0.00 → 35 / 0.17 | 21 / 0.09 → 105 / 0.27 | 45 / 0.16 → 350 / 0.67 |
| Q10 的两两条件 | 124 / 0.20 → 188 / 0.29 | 361 / 0.43 → 564 / 0.45 | 1,062 / 0.55 → 1,880 / 0.57 |
| Q11 的两两条件 | 124 / 0.10 → 188 / 0.12 | 361 / 0.24 → 564 / 0.28 | 1,062 / 0.38 → 1,880 / 0.45 |

要点和限制：
- kNN 检查把“同品牌”“同色同品牌”这类和向量不相关的判断从 kNN 换回逐对（召回上限只有 0.1–0.6），“符合描述”“看起来像”仍走 kNN。
- 检查是模型的判断，会波动：“是不是同一件商品”本该适合 kNN，Haiku 5 次里有 3 次说不适合（于是逐对，结果不变、只是贵）；“同一类商品”拆解 3 次、kNN 1 次、逐对 1 次。Haiku 仍拒绝拆“同品牌”。这些是模型行为，记作限制，没有对着测试调提示词（提示词里的例子是作者、年份、件数）。
- 三路 join 不在 kNN 的结构范围内；拆出的等式在三路 join 里仍是 cross product（第 1 项只处理两边的 cross product）。
- 测试：核心 2,901 个全过（新加 `LlmJoinDecompositionSelfJoin`）；vector 92 个全过（新加 `SemanticJoinKnnSelfJoinFilters`、`SemanticJoinKnnCheck`）；algo 70 个通过、8 个 `GDS_*` 失败（`ICEBUG_ENABLED=OFF` 的预期）；llm 扩展 1 个通过；扩展 C++ 测试 3 个全过。

## 5. SemBench

[SemBench](https://github.com/SemBench/SemBench)（PVLDB 19(8)，2026）有六个场景、约 70 条查询，自带 LOTUS、Palimpzest、ThalamusDB、BigQuery、FlockMTL 的写法和标准答案。我们的系统只处理文本，所以能用的是只涉及文本和表的查询：

| 场景 | 数据 | 能翻译成 Cypher 的查询 | 说明 |
|---|---|---|---|
| Movie | 文本、表 | 全部 10 条 | 电影和影评两张表，对应两种节点和一种关系 |
| MMQA | 表、文本、图片 | 16 条里的 13 条（q1、q3a–g、q4、q5、q6a–c） | 其余 3 条要看图片 |
| E-commerce | 文本、图片 | 14 条里的 4 条（q1 过滤、q3 映射、q5 分类、q7 文本连接） | 其余涉及图片 |
| Medical | 文本、图片、音频 | 10 条里的 3 条（过敏症状、痤疮患者的平均年龄、由症状给出病名） | 其余涉及 X 光片、皮肤照片、肺音 |
| Cars | 文本、图片、音频 | 10 条里的 2 条（出过事故的车、按投诉给部件分类） | 其余涉及图片和录音 |
| Animals | 图片、音频 | 0 条 | 没有文本 |

**能翻译，但都不是图查询。** 这些查询最多是两张表的连接，没有路径和递归。它们的用处在"能翻译成 SQL 的固定模式"这一组对比里：BigQuery、FlockMTL、LOTUS 的写法 SemBench 已经给了，iPDB 的论文也在 Movie 场景上报告过结果，标准答案现成。

**建议只用 Movie 场景的 10 条。** 它和我们的功能对应得最好：

| SemBench Movie | 内容 | 对应我们的功能 |
|---|---|---|
| Q1、Q2 | 5 条正面影评（任意电影、指定电影） | 语义选择加 `LIMIT` 提前停止 |
| Q3、Q4 | 指定电影的正面影评数、正面比例 | 语义选择加聚合 |
| Q5、Q6 | 10 对情感相同、相反的影评 | 语义连接加 `LIMIT` |
| Q7 | 所有情感相反的影评对 | 语义连接 |
| Q8 | 正面和负面影评各多少 | 语义投影之后分组 |
| Q9 | 给每条影评打 1 到 5 分 | 语义打分 |
| Q10 | 按影评的平均分给电影排序 | 语义打分加聚合 |

翻译的方式：`Movies` 和 `Reviews` 各建一种节点，`Reviews.id`（电影的 id）变成一条 `REVIEWS` 关系；SQL 里的 `AI.IF` 换成 `WHERE llm(...)`，`AI.SCORE` 换成 `llm_score(..., 1, 5)`，自连接换成同一部电影的两条影评的模式。数据是仓库里自带的 2,000 条影评，还没有导入。

### SemBench ecomm 的图片查询（测试，2026-11-15）

数据：`fashion500`（497 个商品，和 SemBench sf500 同源同规则，随机部分不同；2026-11-18 已删除，W22、W23 改用 SemBench 的 sf500）。模型 Haiku 5.5，每个请求最多 4 张图，每次都重新问（不用存下的答案），不在规划时抽样。查询和 prompt 照 SemBench 的 BigQuery 版本，普通条件照它的预过滤；标准答案按 SemBench 的标准 SQL 在样本上算。Q4、Q6 是 ARI，其余 F1。Q8 在样本里只有 1 个商品的描述 ≥3000 字，另加 Q8b（≥2000 字，14 个商品）看级联。Q14 只做 join 和"白袜子"过滤，没做每个商品取最佳一张。脚本：scratchpad 的 `ecomm_queries.py`。

| 查询 | 做法 | 发给模型的行 | 请求 | 图片 | 输入 + 输出 token | 费用 | 时间 | 质量 |
|---|---|---|---|---|---|---|---|---|
| Q2 黄银运动鞋 | 过滤 | 497 | 148 | 497 | 1,726,774 + 8,945 | $0.177 | 25 s | F1 0.59（P 0.42，R 1.00） |
| Q4 主色 | 映射 | 309 | 90 | 309 | 1,113,117 + 5,067 | $0.114 | 17 s | ARI 0.70 |
| Q6 五类 | 分类 | 249 | 78 | 249 | 986,487 + 5,351 | $0.101 | 18 s | ARI 0.71（20 件 Topwear 答成 Dress，多是库尔塔一类） |
| Q8 描述配图 | 全 join | 497 | 161 | 497 | 2,466,557 + 20,829 | $0.257 | 31 s | F1 1.00（标准答案 1 对） |
| Q8 | 显式 kNN k=1 | 1 | 1 | 1 | 4,081 + 115 | $0.0005 | 2 s | F1 1.00 |
| Q8 | `semantic_join_knn=3` | 8 | 8 | 8 | 42,998 + 777 | $0.005 | 5 s | F1 1.00 |
| Q8b（≥2000 字） | 全 join | 6,958 | 452 | 869 | 10,869,575 + 211,549 | $1.193 | 40 s | F1 0.37（P 0.23，R 1.00） |
| Q8b | 显式 kNN k=1 | 14 | 4 | 14 | 62,555 + 1,036 | $0.007 | 3 s | F1 0.96（P 1.00，R 0.93） |
| Q8b | 显式 kNN k=3 | 42 | 11 | 36 | 162,990 + 3,756 | $0.018 | 6 s | F1 0.72 |
| Q8b | `semantic_join_knn=3` | 79 | 20 | 79 | 355,573 + 6,963 | $0.039 | 8 s | F1 0.80 |
| Q8b | `semantic_join_knn=10` | 269 | 87 | 269 | 1,221,372 + 18,819 | $0.132 | 16 s | F1 0.62 |
| Q9 同类同色（35 个商品，1,190 个有序对） | 全 join | 1,190 | 445 | 1,609 | 6,561,152 + 43,641 | $0.678 | 76 s | F1 0.62（P 0.53，R 0.75） |
| Q9 | 显式 kNN k=10（先过滤） | 350 | 146 | 476 | 1,973,612 + 14,264 | $0.205 | 30 s | F1 0.48（R 0.44） |
| Q9 | 显式 kNN k=3（先过滤） | 105 | 49 | 156 | 640,257 + 4,761 | $0.066 | 13 s | F1 0.21（R 0.13） |
| Q9 | `semantic_join_knn=10` | 45 | 16 | 58 | 238,053 + 2,486 | $0.025 | 7 s | F1 0.19（R 0.11） |
| Q10 鞋 + 下装 + 上装 | 三路 join | 1,110 | 635 | 1,536 | 5,730,158 + 67,952 | $0.607 | 222 s | F1 0.00（返回 83 组，标准答案 2 组） |
| Q11 全黑四件套 | 四路 join | 2,260 | 725 | 2,510 | 10,112,788 + 69,415 | $1.046 | 139 s | F1 0.64（P 0.67，R 0.61） |
| Q12 Adidas/Puma 的 JSON | 过滤 + 映射 | 539 | 48 | 64 | 460,168 + 14,273 | $0.053 | 11 s | F1 0.96 |
| Q13 跑步 T 恤 | 过滤 | 497 | 154 | 497 | 1,907,148 + 19,402 | $0.200 | 27 s | F1 0.76（P 0.89，R 0.67） |
| Q14 白袜子配描述 | 全 join + 过滤 | 542 | 168 | 504 | 1,771,225 + 11,550 | $0.183 | 32 s | F1 0.80 |
| Q14 | `semantic_join_knn=3` | 20 | 5 | 17 | 59,160 + 527 | $0.006 | 7 s | F1 1.00 |
| Q14 | `semantic_join_knn=10` | 45 | 10 | 35 | 108,871 + 1,282 | $0.012 | 10 s | F1 0.80 |

"发给模型的行"是去重后真正问的行；Q10、Q11 到达函数的行（含重复）是 2,050,152 和 72,928。全部合计约 $5.1。

要点：
- **kNN 候选对描述配图（Q8、Q8b、Q14）又省又准。** Q8b 全 join 判 6,958 对、$1.19，模型把很多相似商品的图也判成"符合描述"（精确率 0.23）；HNSW 取每个描述最近的一张图只判 14 对、$0.007，F1 0.96。Q14 的级联连"白袜子"过滤也只用在候选图上（20 行对 542 行）。
- **同类同色（Q9）不适合 kNN。** 图片向量近的未必同类同色（模特穿着和平铺的照片离得远），先过滤再取 k=10 也只找回 44% 的对；自动改写在全部 497 个商品上取 top-k 再套过滤，候选大多被过滤掉，召回只有 11%。
- **Q10 是模型判断的问题。** 两组标准答案的三件都通过了各自的过滤，但"同色同品牌"的判断对这几对都答"否"，同时接受了 83 组别的组合。SemBench 上 Q10 也普遍很低（见下）。
- **Q6** 的错误集中在上装判成连衣裙（数据集把库尔塔归为 Topwear）。

SemBench 发表的 sf500 结果（Gemini 2.5 Flash，他们的样本，只作参照）：

| 查询 | LOTUS | BigQuery | Palimpzest | ThalamusDB |
|---|---|---|---|---|
| Q2 | 0.67 / $0.35 / 212 s | 0.62 / $0.34 / 25 s | 0.67 / $0.38 / 47 s | 0.57 / $0.31 / 116 s |
| Q4 | 0.46 / $0.22 / 130 s | 0.72 / $0.20 / 19 s | 0.48 / $0.24 / 31 s | — |
| Q6 | 0.98 / $0.19 / 129 s | 0.95 / $0.19 / 15 s | 0.93 / $0.44 / 75 s | — |
| Q8 | 0.18 / $0.35 / 204 s | 1.00 / $0.48 / 21 s | 0.17 / $0.53 / 87 s | 0.00 / $0.30 / 517 s |
| Q9 | — | 0.69 / $0.15 / 30 s | 0.67 / $0.21 / 79 s | 0.04 / $0.31 / 416 s |
| Q10 | 0.00 / $0.35 / 144 s | 0.10 / $1.45 / 59 s | 0.22 / $0.81 / 200 s | — |
| Q11 | 0.76 / $0.42 / 180 s | 0.50 / $1.99 / 82 s | 0.80 / $0.57 / 106 s | — |
| Q12 | 0.61 / $0.12 / 47 s | 0.91 / $0.10 / 25 s | 0.00 / $0.15 / 22 s | — |
| Q13 | 0.67 / $0.41 / 211 s | 0.83 / $0.38 / 23 s | 0.87 / $0.45 / 54 s | — |
| Q14 | 1.00 / $0.37 / 215 s | 1.00 / $0.37 / 31 s | — | — |

## 6. 还需要你定的

1. **REALLMS 上的三个模型是哪三个，接口地址是什么。** 我看到桌面上有一个保存 REALLMS 密钥的文件，没有打开。正式实验时需要模型名和地址；密钥我会按环境变量的方式读取，不打印。
2. **Opus 5.5 做参考模型时走哪个接口**（OpenRouter 还是别的）。
3. **Neo4j 用哪个模型服务。** 它的插件支持 OpenAI、Azure OpenAI、Vertex AI 和 Bedrock；能不能指向 REALLMS 或 OpenRouter 的地址，需要测试。（已解决，见第 1 节：配置 `genai.openai.baseurl`，走 Responses API。）
4. **BigQuery 的项目和计费账号。**

## 7. 下一步（按顺序）

1. 做第 3 节的两项测试（Neo4j、Memgraph），确定功能 8 有没有外部基线。
2. 导入 SemBench Movie，把 10 条查询翻译成 Cypher 并在我们的系统上跑通。
3. 定下每条查询的标准答案：自带的直接用；没有的用参考模型逐行判断。
4. 按第 3 节的表，为每个基线写出它参加对比的查询（W1–W11 和 SemBench Movie；W12、W13、W18、W19 只涉及 Neo4j 和 Memgraph），统一用第 1 节的模型，记录延迟、调用次数、token 和质量。
