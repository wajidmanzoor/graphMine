# 语义算子上手指南：启动、导入数据和测试查询

本文讲三件事：怎么编译和启动这个仓库里的 Ladybug，怎么导入测试数据（包括之前演示和评估用过的例子），以及能直接复制运行的测试查询。测试按数据集分章：每章是一个数据库，第一节讲怎么建库或导入，后面每一节是这个库上的一项测试。所有查询都在 2026-10-29 用 M5 完成后的 `main` 实际跑过（9.7、9.8 节用的是 G1 的程序）。用 `google/gemini-2.5-flash` 跑的查询，给出当时的结果和调用次数；用离线 `mock` 模型跑的查询，结果每次都一样。

相关文档：

- [llm_semantic_operators.md](llm_semantic_operators.md)：语法、设置和执行细节的完整说明（英文）；
- [llm_graph_agg.md](llm_graph_agg.md)：图上的语义聚合 `llm_path_agg` 和 `llm_sg_agg`；
- [llm_roadmap.md](llm_roadmap.md)：M1–M5 各期做了什么，以及设计、改动和评估文档的索引；
- [llm_m1_reproduction.md](llm_m1_reproduction.md)：网页界面 Ladybug Explorer 的安装和启动。

**目录**

0. 最快的路径
1. 准备：编译、API key、回归测试
2. 启动和使用：shell、脚本、Python、模型、设置和用量
3. 运行测试之前：数据集一览、约定、按功能查找
4. 影评小库（`demo.lbdb`）
5. 城市道路（`roads.lbdb`）
6. 人际关系（`people.lbdb`）
7. SemanticMovies（`semantic_movies.lbdb`）
8. OpenFlights（`flights.lbdb` 及两个变体）
9. LDBC SNB SF0.1（`ldbc.lbdb`）
10. 用模型建知识图谱（`kg.lbdb`、`kg_edges.lbdb`）
11. 评估脚本
12. 常见问题
13. 清理

## 0. 最快的路径

```bash
cd ~/Desktop/iPDb/ladybug
cmake --build build/release -j 10          # 已经编译过时只做增量编译
mkdir -p ~/lbug_data/guide
build/release/tools/shell/lbug ~/lbug_data/guide/demo.lbdb
```

在 `lbug>` 提示符后粘贴 4.1 节的建库语句，再依次粘贴 4.2–4.7 节的查询。不想调用真实模型时，把查询里的 `'gemini'` 换成 `'mock'`。

## 1. 准备

### 1.1 编译

需要 CMake、Ninja（`brew install ninja`）和 OpenSSL 3（`brew install openssl@3`）。第一次完整编译（包括测试程序）在 10 核的 Mac 上约 6 分钟：

```bash
cd ~/Desktop/iPDb/ladybug
make test-build-release EXTRA_CMAKE_FLAGS="-DBUILD_SHELL=TRUE"
```

之后只改了源文件时，做增量编译即可：

```bash
cmake --build build/release -j 10
```

| 产物 | 路径 |
|---|---|
| 命令行 shell | `build/release/tools/shell/lbug` |
| e2e 测试 | `build/release/test/runner/e2e_test` |
| 规划器测试 | `build/release/test/planner/planner_tests` |

下文的命令都在 `~/Desktop/iPDb/ladybug` 下运行，`lbug` 指 `build/release/tools/shell/lbug`。可以设一个别名：

```bash
alias lbug=~/Desktop/iPDb/ladybug/build/release/tools/shell/lbug
```

### 1.2 API key

`llm()` 默认通过 OpenRouter 调用模型。在 `~/.zshrc` 里加一行，然后**新开一个终端**：

```bash
export OPENROUTER_API_KEY=sk-or-...
```

检查是否生效（只显示"已设置"，不显示 key 本身）：

```bash
echo ${OPENROUTER_API_KEY:+已设置}
```

Ladybug 从运行它的进程的环境变量 `OPENROUTER_API_KEY`（或 `LLM_API_KEY`）读取 key，不会写进数据库、计划或保存的答案里。建议在 OpenRouter 上给这个 key 设一个额度上限。只用 `mock` 模型时不需要 key。

### 1.3 先跑一遍回归测试（免费）

测试只用离线的 mock 模型，不需要网络和 key：

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*:*semantic*:*shortest_path*"
build/release/test/planner/planner_tests
```

两个命令最后分别输出 `[  PASSED  ] 29 tests.` 和 `[  PASSED  ] 33 tests.`。

完整回归约 10 分钟：

```bash
cd build/release/test && ctest -j 10
```

2,882 个测试里 2,881 个通过。唯一失败的是 `AnonymousParquetDeleteReload`，它与语义算子无关，在我们改代码之前就失败。

## 2. 启动和使用

### 2.1 交互式 shell

```bash
lbug ~/lbug_data/guide/demo.lbdb             # 打开数据库文件，不存在就新建
lbug                                         # 内存数据库，退出后数据就没了
lbug -r ~/lbug_data/semantic_movies.lbdb     # 只读打开
```

- 每条语句以 `;` 结尾。可以一次粘贴多条，也可以分几行写。
- `:quit` 退出，`:help` 列出命令，`:schema` 显示表结构。
- 结果默认以表格（box）显示，列多时中间的列显示为 `...`。可以在 `RETURN` 里只取需要的列，或者用 `:max_width 250`、`:max_rows 100` 放宽显示，用 `:mode csv` 改成 CSV 输出。
- 一个数据库文件同一时间只能被一个读写进程打开，否则会报 `IO exception: Could not set lock on file`。这时先在另一个窗口里 `:quit`。
- 只读打开时不能建表、建宏或写数据，模型的回答也不会保存下来（7.17 节）。
- 一个数据库就是一个文件。同一目录下还可能有 `<库名>.wal`（上次没有正常退出时留下）和 `<库名>.llm_answers`（保存的模型回答）。

### 2.2 用脚本批量运行

```bash
lbug ~/lbug_data/guide/demo.lbdb -b -m csv < queries.cypher
```

`-b` 关掉进度条，`-m csv` 输出 CSV，`-s` 不打印耗时，`-i setup.cypher` 在启动时先运行一个脚本（适合放每次都要的设置）。

也可以从 Python 调用。这需要编译时打开了 Python 接口（`make python`），Python 的版本要和编译时一致（本机是 anaconda 的 3.12）：

```bash
PYTHONPATH=tools/python_api/build python3 - <<'EOF'
import os, ladybug
db = ladybug.Database(os.path.expanduser("~/lbug_data/guide/demo.lbdb"), read_only=True)
conn = ladybug.Connection(db)
result = conn.execute("MATCH (r:Review) RETURN r.id, llm('mock', 'is {{r.text}} {negative BOOLEAN}') "
                      "AS negative ORDER BY r.id LIMIT 3")
while result.has_next():
    print(result.get_next())
EOF
```

输出 `[1, False]`、`[2, True]`、`[3, False]`。用真实模型时，Python 进程的环境里同样要有 `OPENROUTER_API_KEY`。

### 2.3 选模型

`llm()`、`llm_agg()`、`llm_generate()` 的第一个参数是模型，有三种写法：

| 写法 | 例子 | 说明 |
|---|---|---|
| 模型 id | `llm('google/gemini-2.5-flash', '...')` | OpenRouter 上的模型；`llm_base_url` 可以换成其他 OpenAI 兼容的服务 |
| 宏 | `llm('gemini', '...')` | 一个无参数的宏保存整套配置，见下 |
| 离线 mock | `llm('mock', '...')` | 不联网、不花钱、结果固定，用于测试，见下 |

宏存在数据库里，每个库只需建一次（只读打开时建不了）：

```cypher
CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};
CREATE MACRO local_llama() AS {model: 'llama3.1', base_url: 'http://localhost:11434/v1'};
CREATE MACRO gemini_web() AS {model: 'google/gemini-2.5-flash:online', temperature: 0, batch_size: 1};
```

宏可以设置 `model`、`base_url`、`temperature`、`batch_size`、`threads`、`max_calls`、`timeout_ms`。`:online` 是 OpenRouter 的联网搜索，按次另外收费（10.6 节）。

mock 模型的规则：

| 模型 | 回答 |
|---|---|
| `mock` | BOOLEAN：输入里有负面词（bad、awful、terrible、worst、hate、crash、crashed、boring、negative、broken）就为真；STRING：输入的第一个词（`llm_agg` 返回 `<n> values`）；INT64：输入的字节数；DOUBLE：词数 + 0.5；LIST<STRING>：输入转小写后的所有词；`llm_generate` 固定返回 3 行 |
| `mock:echo` | STRING 输出返回模型实际会收到的输入（JSON），用来查看发给模型的内容（4.8 节） |
| `mock:decompose` | 规划时的改写问题按固定规则回答（8.8 节）；`mock` 对改写问题一律回答"不能拆" |

**本文的约定。** 用 Gemini 的查询都写成 `llm('gemini', ...)`，所以每个库第一次读写打开时先运行上面第一行 `CREATE MACRO gemini() ...`（库里已经有这个宏时会报已存在，可以忽略）。把查询里的 `'gemini'` 换成 `'mock'` 就能离线运行同一条查询，用来检查语法、计划和 EXPLAIN；但 mock 的回答不同，所以结果和调用次数也会不同。

### 2.4 设置和用量统计

设置用 `CALL <名字>=<值>;` 修改，用 `CALL current_setting('<名字>') RETURN *;` 查看。设置只对当前连接（这个 shell）有效，重开 shell 后恢复默认值。常用的：

| 设置 | 默认 | 作用 | 见 |
|---|---|---|---|
| `llm_max_calls` | 1000 | 每个 `llm()` 表达式在一条查询里最多调用几次，防止意外花钱 | 4.10 |
| `llm_batch_size` | 16 | 一次请求打包几行 | 4.10、12 |
| `llm_threads` | 64 | 发往同一个模型服务地址、同时在途的请求数，所有 `llm()` 表达式和语句合计；遇到限流（HTTP 429）可以调小 | 12 |
| `llm_persistent_cache` | true | 跨语句、跨进程保存模型的回答，以后直接用 | 7.17 |
| `semantic_placement` | `cost` | 语义谓词放在哪里：`cost`、`pushdown`、`pullup` | 7.10 |
| `semantic_batching` | true | 把一行一行到达的输入攒成批再调用模型 | 7.11 |
| `semantic_limit` | true | LIMIT 够了就停止调用模型 | 7.13、7.14 |
| `semantic_path_pruning` | true | 路径搜索中只判断走到的点和边 | 5.2、8.2 |
| `semantic_path_decomposition`、`semantic_join_decomposition` | true | 规划时问模型能否把谓词拆开 | 8.8、8.10 |
| `semantic_selectivity_samples` | 32 | 规划前抽样估计选择率的样本数，0 表示固定按 10% 估计 | 7.16 |
| `semantic_input_cost` | 10000 | 一个约 50 token 的模型输入，按多少行 join 的工作量计；调小时规划器更愿意多判断、少做图上的工作 | 8.7 |
| `llm_share_cache` | true | 一条语句里问同一个问题的 `llm()` 共享答案 | 4.11 |

完整的列表见 [llm_semantic_operators.md](llm_semantic_operators.md) 的 Settings 一节。

`CALL llm_usage() RETURN *;` 返回上一次调用 `llm_usage()` 以来的模型用量（读一次就清零），包括规划时的抽样和提问：

| 列 | 含义 |
|---|---|
| `calls` | 模型请求数（包括重试） |
| `input_rows` | 到达 `llm()` 的行数 |
| `llm_rows` | 去重、查缓存之后真正发给模型的输入数 |
| `cache_hits` | 没有发给模型的行（重复的输入、已经问过的输入、保存的答案） |
| `stored_hits` | 其中从保存的答案里取到的 |
| `failed_rows` | 重试之后模型仍然没有回答的行（结果为 NULL） |
| `prompt_tokens`、`completion_tokens` | token 数 |

box 显示时列多会被省略，所以下文都写成 `CALL llm_usage() RETURN calls, input_rows, llm_rows, ...` 只取需要的列。

### 2.5 其他入口

- **网页界面 Ladybug Explorer**：在浏览器里写查询、看图，引擎是我们自己编译的 Ladybug，可以用 `llm()`。安装和启动见 [llm_m1_reproduction.md](llm_m1_reproduction.md) 的"Ladybug Explorer 网页界面"一节。
- **MCP 服务器**：`tools/mcp_server/`，让 Claude Code 等 AI 助手通过 MCP 发 Cypher 查询，见它的 README。
- **GPU 图算法过程**：见 [gpu_procedures.md](gpu_procedures.md)。

## 3. 运行测试之前

### 3.1 数据集一览

| 数据 | 库文件 | 规模 | 主要用来测 | 章 |
|---|---|---|---|---|
| 影评小库 | `~/lbug_data/guide/demo.lbdb` | 3 部电影、7 条影评 | 四种算子、输入写法、报错、共享答案 | 4，粘贴建库 |
| 城市道路 | `~/lbug_data/guide/roads.lbdb` | 6 个城市、8 条路 | 可变长路径、最短路径 | 5，粘贴建库 |
| 人际关系 | `~/lbug_data/guide/people.lbdb` | 7 个人、4 个住户 | 用模型判断关系类型、关系谓词 | 6，粘贴建库 |
| SemanticMovies | `~/lbug_data/semantic_movies.lbdb` | 4,999 部电影、178,472 人、91,258 条影评 | 真实数据上的选择、投影、聚合、放置、攒批、LIMIT、选择率、答案保存 | 7，导入约 1 分钟 |
| OpenFlights | `~/lbug_data/m2f/flights.lbdb` | 6,072 个机场、37,041 条航线 | 路径、最短路径、关系连同端点、代价模型 | 8 |
| OpenFlights（只有代码） | `~/lbug_data/m2f/flights_code.lbdb` | 同上，没有标准答案列 | 整条路径的谓词、SET 写入 | 8 |
| OpenFlights（加国家表） | `~/lbug_data/m2f/flights_country.lbdb` | 同上，加 235 个国家 | 两个节点的谓词（连接分解） | 8 |
| LDBC SNB SF0.1 | `~/lbug_data/m2f/ldbc.lbdb` | 1,528 人、135,701 个帖子 | 多跳模式、LIMIT、社交网络上的路径 | 9，导入约 45 秒 |
| 知识图谱 | `~/lbug_data/guide/kg.lbdb`、`kg_edges.lbdb` | 从空库开始 | 让模型生成节点和边 | 10 |

本机上 SemanticMovies、OpenFlights 的三个库和 LDBC 都已经生成好了，可以直接用；7.1、8.1、9.1 节给出从头生成的命令。

**演示用的一份副本。** `scripts/llm/build_demo_dbs.py` 把上表的 10 个库放进 `~/lbug_data/demo/`：大库从上面的位置复制，小库按 4.1、5.1、6.1、10.1、10.8 节的建库语句生成；每个库都有 `gemini()` 宏，没有保存的答案。它还写一个 `catalog.json`，Ladybug Explorer 的 Database 对话框据此列出这些库，选一个就切换过去（[llm_m1_reproduction.md](llm_m1_reproduction.md) 的 Explorer 一节）。演示会改库（保存答案、10 章建图），重来时加 `--force` 重建，先关掉打开着这些库的 shell 和 Explorer。

```bash
python3 scripts/llm/build_demo_dbs.py            # 已有的库保留
python3 scripts/llm/build_demo_dbs.py --force    # 全部重建
```

> **标准答案列不要进 prompt。** SemanticMovies 的 `sentiment_gt`、`genre_gt`、`lang_gt` 和 OpenFlights 的 `gt_name`、`gt_city`、`gt_country` 是评估用的标准答案。`{{r.text}}`、`{{a.code}}` 这样只发一个属性没有问题；但 `{{n}}`、`{{p}}`（整个节点、整条路径）会把节点的全部属性发给模型，标准答案也在里面。需要发整个节点或整条路径时，用只有代码的 `flights_code.lbdb`，或者用 `{{n {.code}}}` 列出要发的属性。

### 3.2 约定

1. 每个库第一次读写打开时，先建宏 `CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};`（2.3 节）。
2. 默认情况下，模型的回答会保存下来，同样的问题第二次运行时直接使用，不再调用模型。除非小节里另有说明，下面的调用次数都是在 `CALL llm_persistent_cache=false;` 下测的，想得到同样的数字就先运行这一句。
3. 大查询先放宽调用上限：`CALL llm_max_calls=10000;`。
4. 每条查询后可以用 `CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits;` 看用量。用量包括规划时的抽样，所以 `input_rows` 可能比查询本身的行数多（例如多出 32 个样本）。
5. Gemini 的回答每次可能略有不同，隔几周可能变化很大（[llm_m5_evaluation.md](llm_m5_evaluation.md) 第 6 节）。下面的结果是用来判断"跑通了、量级对"的参考，不是固定答案。用 mock 的查询结果是固定的。
6. prompt 是 Cypher 的单引号字符串，里面不能有撇号（`critics' views` 要写成 `the views of the critics`）。

每小节开头注明用的模型和调用次数。调用次数都是 2026-10-29 实测的。

### 3.3 按功能查找

| 功能 | 阶段 | 小节 |
|---|---|---|
| 语义投影、选择、聚合、生成表 | M1 | 4.2–4.7、7.2–7.5 |
| 输入写法：整个点、属性列表、边、路径；看模型收到什么 | M1、M3 第一期 | 4.8、4.9 |
| 报错和调用上限 | M1 | 4.10 |
| 真实数据上的多跳模式、两个变量的谓词、聚合之后的谓词 | M1、M2 | 7.6–7.9、9.2、9.5 |
| 语义谓词放在哪里（下推、上拉、按代价） | M2 | 7.10 |
| 跨向量攒批；UNWIND、SET 攒批 | M2、M5 第一期 | 7.11、7.12、8.9、10.3 |
| LIMIT 提前停止 | M2 | 7.13、7.14、9.3、9.4 |
| 打分，按分数取前几名时提前停止（`llm_score`） | 2026-11-11 | 7.21 |
| EXPLAIN、PROFILE | — | 7.15 |
| 一条语句里共享答案 | M3 第一期 | 4.11 |
| 可变长路径中只判断走到的点和边 | M3 第二期 | 5.2、5.3、6.4、7.20、8.2、9.6 |
| 规划时改写（路径分解、连接分解） | M3 第三期 | 8.8、8.10 |
| 选择率估计 | M3 第四期、M5 第二期 | 7.16、8.3、8.6 |
| 跨语句保存答案及维护 | M3 第五期、M5 第一期 | 7.17、7.19 |
| 代价模型利用已保存的答案 | M5 第二期 | 7.18 |
| 搜索方向 | M5 第二期 | 8.7 |
| 最短路径中只判断走到的点和边 | M5 第三期 | 5.4–5.6、8.4 |
| 关系连同端点 `{{r, INC}}` / `{{r, EXC}}` | M5 第三期 | 4.8、8.5 |
| 子图作为输入 `subgraph()` | G1 | 9.7、9.8 |
| 图上的语义聚合：概括路径和子图（`llm_path_agg`、`llm_sg_agg`） | 2026-11-13 | 9.9、9.10 |
| 用模型生成节点和边 | — | 10.2–10.8 |

## 4. 影评小库（`demo.lbdb`）

一个只有 3 部电影、7 条影评的小库，用来看四种语义算子、输入怎么写和报错。4.2–4.7 节用 Gemini，保持默认设置（保存答案），共约 5 次调用；4.8–4.10 节用 mock，免费。

### 4.1 建库

```bash
mkdir -p ~/lbug_data/guide
lbug ~/lbug_data/guide/demo.lbdb
```

```cypher
CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};
CREATE NODE TABLE Movie(id INT64 PRIMARY KEY, title STRING, plot STRING);
CREATE NODE TABLE Review(id INT64 PRIMARY KEY, critic STRING, text STRING);
CREATE REL TABLE REVIEWS(FROM Review TO Movie, stars INT64);
CREATE (:Movie {id: 1, title: 'Titanic', plot: 'A young aristocrat falls in love with a poor artist aboard the ill-fated ship.'}),
       (:Movie {id: 2, title: 'Heat', plot: 'A crew of professional bank robbers is hunted by an obsessive police detective in Los Angeles.'}),
       (:Movie {id: 3, title: 'Up', plot: 'An old widower ties thousands of balloons to his house and flies to South America with a boy scout.'});
CREATE (:Review {id: 1, critic: 'Ann', text: 'An absolute masterpiece, I loved every minute.'}),
       (:Review {id: 2, critic: 'Bob', text: 'Boring, predictable and far too long.'}),
       (:Review {id: 3, critic: 'Cat', text: 'An absolute masterpiece, I loved every minute.'}),
       (:Review {id: 4, critic: 'Ann', text: 'The worst heist movie I have seen in years.'}),
       (:Review {id: 5, critic: 'Bob', text: 'Tense, stylish and brilliantly acted.'}),
       (:Review {id: 6, critic: 'Cat', text: 'Funny and moving; the first ten minutes made me cry.'}),
       (:Review {id: 7, critic: 'Dan'});
UNWIND [[1, 1, 5], [2, 1, 2], [3, 2, 5], [4, 2, 1], [5, 2, 4], [6, 3, 5], [7, 3, 3]] AS x
MATCH (r:Review), (m:Movie) WHERE r.id = x[1] AND m.id = x[2]
CREATE (r)-[:REVIEWS {stars: x[3]}]->(m);
```

影评 1 和 3 的文本相同（用来看去重），影评 7 没有文本（NULL 不发给模型）。影评 2、4 带有负面词，mock 和 Gemini 都会判为负面。

### 4.2 语义投影

Gemini，1 次调用。每条影评得到一个布尔值。

```cypher
MATCH (r:Review) RETURN r.id, r.text, llm('gemini', 'Does the movie review {{r.text}} express a {negative BOOLEAN} opinion?') AS negative ORDER BY r.id;
CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits, stored_hits;
```

影评 2、4 为 `True`，1、3、5、6 为 `False`，7 为空（NULL）。用量 `calls=1, input_rows=6, llm_rows=5, cache_hits=1`：7 条影评里 6 条有文本，其中 1 和 3 相同，只发了 5 个，一次请求。

### 4.3 语义选择

Gemini，0 次调用（接着 4.2 运行）。同样的问题放进 `WHERE`。

```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE llm('gemini', 'Does the movie review {{r.text}} express a {negative BOOLEAN} opinion?') RETURN m.title, r.text;
CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits, stored_hits;
```

返回 `Titanic | Boring, predictable and far too long.` 和 `Heat | The worst heist movie I have seen in years.`。`calls=0, stored_hits=5`：上一条已经问过同样的问题，答案直接取自保存的回答。

### 4.4 多个输出（STRUCT）

Gemini，1 次调用。结果是一个 STRUCT，用 `.字段名` 取出。

```cypher
MATCH (m:Movie) WITH m, llm('gemini', 'Give the main {genre STRING} (one word) and the release {year INT64} of the movie {{m.title}} with the plot {{m.plot}}') AS info
RETURN m.title, info.genre AS genre, info.year AS year ORDER BY m.title;
```

| m.title | genre | year |
|---|---|---|
| Heat | Crime | 1995 |
| Titanic | Romance | 1997 |
| Up | Animation | 2009 |

### 4.5 LIST 输出接 UNWIND

Gemini，1 次调用。

```cypher
MATCH (m:Movie) UNWIND llm('gemini', 'List at most three short {themes LIST<STRING>} of the movie with the plot {{m.plot}}') AS theme
RETURN m.title, theme ORDER BY m.title, theme;
```

9 行，例如 Heat 的 Crime、Heist、Police Chase。

### 4.6 语义聚合（`llm_agg`）

Gemini，1 次调用。每组得到一个回答，被聚合的值是 `llm_agg` 的第一个参数，prompt 里不能有 `{{...}}`。

```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
RETURN m.title, count(r.text) AS reviews, llm_agg(r.text, 'gemini', 'These are reviews of one film. Summarize in one {sentence STRING} what the critics think of it.') AS summary ORDER BY m.title;
```

Heat 有 3 条影评，总结为 "Critics are divided, with some praising it as a masterpiece and others criticizing it as the worst heist movie in years, ..."；Titanic 2 条，Up 1 条。

### 4.7 生成一张表（`llm_generate`）

Gemini，1 次调用。

```cypher
CALL llm_generate('gemini', 'List the US film maturity ratings (MPAA) as {label STRING} with a short {description STRING}') RETURN *;
CALL llm_usage() RETURN calls, input_rows, llm_rows, prompt_tokens, completion_tokens;
```

返回 G、PG、PG-13、R、NC-17 五行，每行带说明。

### 4.8 模型收到什么（`mock:echo`）

`mock:echo`，免费。`mock:echo` 把模型会收到的输入原样返回。

```cypher
MATCH (m:Movie) WHERE m.id = 1 RETURN llm('mock:echo', 'describe {{m}} {s STRING}') AS sent;
MATCH (m:Movie) WHERE m.id = 1 RETURN llm('mock:echo', 'describe {{m {.title}}} {s STRING}') AS sent;
MATCH (r:Review)-[e:REVIEWS]->(m:Movie) WHERE r.id = 1 RETURN llm('mock:echo', 'describe {{e}} {s STRING}') AS sent;
MATCH (r:Review)-[e:REVIEWS]->(m:Movie) WHERE r.id = 1 RETURN llm('mock:echo', 'describe {{e, EXC}} {s STRING}') AS sent;
MATCH p = (r:Review)-[:REVIEWS]->(m:Movie) WHERE r.id = 1 RETURN llm('mock:echo', 'describe {{p}} {s STRING}') AS sent;
MATCH (r:Review)-[:REVIEWS]->(m:Movie) RETURN m.title, llm_agg(r.text, 'mock:echo', 'summarize {s STRING}') AS sent ORDER BY m.title;
```

| 写法 | 模型收到的 |
|---|---|
| `{{m}}`：整个节点 | `[{"label":"Movie","properties":{"id":1,"title":"Titanic","plot":"A young aristocrat ..."}}]` |
| `{{m {.title}}}`：只发列出的属性 | `[{"title":"Titanic"}]` |
| `{{e}}`：关系连同两个端点的标签和主键 | `[{"type":"REVIEWS","from":{"label":"Review","id":1},"to":{"label":"Movie","id":1},"properties":{"stars":5}}]` |
| `{{e, EXC}}`：关系，不带端点 | `[{"type":"REVIEWS","properties":{"stars":5}}]` |
| `{{p}}`：整条路径，按顺序列出点和边 | `[[{"label":"Review",...},{"type":"REVIEWS","direction":"forward","properties":{"stars":5}},{"label":"Movie",...}]]` |
| `llm_agg`：一组的所有值 | Titanic：`{"values":["An absolute masterpiece, I loved every minute.","Boring, predictable and far too long."]}` |

其他规则：

- `{{var}}`、`{{var.prop}}` 是输入，变量必须在作用域里；`{名字 类型}` 是输出，类型可以是 STRING、BOOLEAN、INT64、DOUBLE 或它们的 LIST。没有输出占位符时，结果是名为 `result` 的 STRING。
- 输入里有 NULL 的行不发给模型，结果为 NULL；值为 NULL 的属性不出现在 JSON 里（例如影评 7 没有 `text`）。
- 一个 prompt 可以有多个输入，例如 `'Does the review {{r.text}} agree with the {{e.stars}} stars it gives? {agrees BOOLEAN}'`。

### 4.9 mock 的其他输出类型

`mock`，免费。

```cypher
MATCH (m:Movie) RETURN m.title, llm('mock', 'is {{m.plot}} sad {sad BOOLEAN}') AS sad, llm('mock', 'how long is {{m.plot}} {len INT64}') AS len, llm('mock', 'first word of {{m.plot}} {w STRING}') AS w ORDER BY m.title;
```

Heat `False | 94 | a`，Titanic `False | 78 | a`，Up `False | 99 | an`（INT64 是输入的字节数，STRING 是第一个词）。

### 4.10 报错和保护

`mock`，免费。

```cypher
CALL llm_max_calls=1;
CALL llm_batch_size=1;
MATCH (m:Movie) RETURN llm('mock', 'is {{m.title}} sad {sad BOOLEAN}');
CALL llm_max_calls=1000;
CALL llm_batch_size=16;
MATCH (m:Movie) RETURN llm('mock', m.title);
MATCH (m:Movie) RETURN llm('mock', 'is {{x.title}} sad {sad BOOLEAN}');
MATCH (r:Review) RETURN llm_agg(r.text, 'mock', 'summarize {{r.text}}');
```

| 情况 | 报错 |
|---|---|
| 调用次数超过上限 | `Runtime exception: llm: this query needs more than llm_max_calls=1 model calls for one llm expression. Raise the limit with CALL llm_max_calls=<n>.`（查询开始前就停下，不会花钱） |
| prompt 不是字符串常量 | `Binder exception: llm: the prompt argument must be a string literal.` |
| 变量不在作用域里 | `Binder exception: Variable x is not in scope.` |
| `llm_agg` 的 prompt 里有输入 | `Binder exception: llm_agg: the prompt must not contain {{...}} inputs; ...` |
| 没有设置 key | `Binder exception: llm: no API key found for model 'google/gemini-2.5-flash'. Set OPENROUTER_API_KEY (or LLM_API_KEY) in the environment of the process running Ladybug.` |
| 模型名写错 | `Runtime exception: llm: request to https://openrouter.ai/api/v1 failed with HTTP 400: {"error":{"message":"google/no-such-model is not a valid model ID", ...}}` |

### 4.11 一条语句里共享答案（`llm_share_cache`）

Gemini，各 2 次调用。

```cypher
CALL llm_persistent_cache=false;
MATCH (a:Movie), (b:Movie) WHERE a.title = 'Titanic'
RETURN b.title, llm('gemini', 'Is {{a.title}} a sad movie? {sad BOOLEAN}') AS a_sad, llm('gemini', 'Is {{b.title}} a sad movie? {sad BOOLEAN}') AS b_sad ORDER BY b.title;
CALL llm_usage() RETURN calls, input_rows, llm_rows, cache_hits;
CALL llm_share_cache=false;
-- 再运行一次同一条查询
```

两个 `llm()` 只是变量名不同，问的是同一个问题，所以共享答案：Titanic 只问一次，共发 3 个输入；关掉共享后发 4 个。

## 5. 城市道路（`roads.lbdb`）

一张 6 个城市、8 条路的小图，用来看路径搜索中的语义谓词。`-[r:Road* 1..3 (e, n | WHERE ...)]->` 里的 `n` 是路径的中间点，`e` 是路径上的边。语义谓词放在这里时，搜索只判断走到的点和边（`semantic_path_pruning`），没走到的不判断。本章的说明都带负面词，所以 mock 和 Gemini 的判断相同，结果也一样；Gemini 每条查询 0–3 次调用。

### 5.1 建库

```bash
lbug ~/lbug_data/guide/roads.lbdb
```

```cypher
CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};
CREATE NODE TABLE City(name STRING PRIMARY KEY, note STRING);
CREATE REL TABLE Road(FROM City TO City, km INT64, note STRING);
CREATE (:City {name: 'A', note: 'our starting point'}),
       (:City {name: 'B', note: 'quiet town, roads in good shape'}),
       (:City {name: 'C', note: 'bad flooding, all roads closed'}),
       (:City {name: 'D', note: 'busy market town'}),
       (:City {name: 'E', note: 'awful traffic jams all day'}),
       (:City {name: 'F', note: 'small fishing village'});
UNWIND [{s: 'A', t: 'B', km: 5, note: 'scenic coastal road'},
        {s: 'A', t: 'C', km: 1, note: 'short cut'},
        {s: 'B', t: 'D', km: 1, note: 'new highway'},
        {s: 'C', t: 'D', km: 1, note: 'new highway'},
        {s: 'D', t: 'E', km: 2, note: 'broken bridge, closed'},
        {s: 'B', t: 'F', km: 9, note: 'mountain pass'},
        {s: 'D', t: 'F', km: 1, note: 'country lane'},
        {s: 'E', t: 'F', km: 1, note: 'new highway'}] AS x
MATCH (s:City), (t:City) WHERE s.name = x.s AND t.name = x.t
CREATE (s)-[:Road {km: x.km, note: x.note}]->(t);
```

| 路 | km | 说明 |
|---|---|---|
| A→B | 5 | scenic coastal road |
| A→C | 1 | short cut |
| B→D | 1 | new highway |
| C→D | 1 | new highway |
| D→E | 2 | broken bridge, closed（有问题） |
| B→F | 9 | mountain pass |
| D→F | 1 | country lane |
| E→F | 1 | new highway |

城市 C（洪水）和 E（堵车）有问题，路 D→E 有问题。

### 5.2 可变长路径：中间点不能有问题

Gemini，1 次调用（6 个城市都在规划时的样本里）。

```cypher
MATCH (a:City)-[r:Road* 1..3 (e, n | WHERE NOT llm('gemini', 'Does the note {{n.note}} report a problem for travellers? {problem BOOLEAN}'))]->(b:City)
WHERE a.name = 'A' RETURN b.name, length(r) AS hops, properties(nodes(r), 'name') AS via ORDER BY hops, b.name;
```

返回 B 1 []、C 1 []、D 2 [B]、F 2 [B]、E 3 [B,D]、F 3 [B,D]。C 有问题，所以不从 C 继续走，但 C 本身可以是终点：点谓词只约束中间点。

### 5.3 可变长路径：路上不能有问题

Gemini，3 次调用。

```cypher
MATCH (a:City)-[r:Road* 1..3 (e, n | WHERE NOT llm('gemini', 'Does the road note {{e.note}} report a problem for travellers? {problem BOOLEAN}'))]->(b:City)
WHERE a.name = 'A' RETURN b.name, length(r) AS hops, properties(nodes(r), 'name') AS via ORDER BY hops, b.name;
```

返回 B 1 []、C 1 []、D 2 [C]、D 2 [B]、F 2 [B]、F 3 [C,D]、F 3 [B,D]。D→E 的桥断了，E 走不到。

### 5.4 最短路径（`SHORTEST`）

`SHORTEST`、`ALL SHORTEST`、`WSHORTEST(权重属性)`、`ALL WSHORTEST(权重属性)` 都支持语义谓词，搜索时只判断走到的点和边（M5 第三期）。和可变长路径一样，点谓词只约束**中间点**：不满足的点仍然可以是终点，但路径不会穿过它。终点也要满足时，把条件另外写进 `WHERE`。

```cypher
MATCH (a:City)-[r:Road* SHORTEST 1..3 (e, n | WHERE NOT llm('gemini', 'Does the note {{n.note}} report a problem for travellers? {problem BOOLEAN}'))]->(b:City)
WHERE a.name = 'A' RETURN b.name, length(r) AS hops, properties(nodes(r), 'name') AS via ORDER BY b.name;
```

按路段数最短：B 1 []、C 1 []、D 2 [B]、E 3 [B,D]、F 2 [B]。

### 5.5 所有最短路径（`ALL SHORTEST`）

先不加谓词，再加上谓词。

```cypher
MATCH (a:City)-[r:Road* ALL SHORTEST 1..3]->(b:City) WHERE a.name = 'A' AND b.name = 'D' RETURN properties(nodes(r), 'name') AS via;
MATCH (a:City)-[r:Road* ALL SHORTEST 1..3 (e, n | WHERE NOT llm('gemini', 'Does the note {{n.note}} report a problem for travellers? {problem BOOLEAN}'))]->(b:City)
WHERE a.name = 'A' AND b.name = 'D' RETURN properties(nodes(r), 'name') AS via;
```

不加谓词时到 D 有 [C] 和 [B] 两条；加上谓词后只剩 [B]：C 有问题，不能穿过。

### 5.6 带权最短路径（`WSHORTEST`）

```cypher
MATCH (a:City)-[r:Road* WSHORTEST(km) 1..3 (e, n | WHERE NOT llm('gemini', 'Does the note {{n.note}} report a problem for travellers? {problem BOOLEAN}'))]->(b:City)
WHERE a.name = 'A' RETURN b.name, cost(r) AS km, properties(nodes(r), 'name') AS via ORDER BY b.name;
```

按公里数最短：B 5、C 1、D 6 [B]、E 8 [B,D]、F 7 [B,D]。到 D 最近的路本来是 A→C→D（2 km），但 C 不能穿过，所以是 A→B→D（6 km）。到 F 的 A→B→D→F（7 km）比 A→B→F（14 km）近。

## 6. 人际关系（`people.lbdb`）

Alice 和六个人之间有五种关系，另外四个住户之间有三条邻居评价。这是之前演示过的两个例子。本章保持默认设置（保存答案）。

### 6.1 建库

```bash
lbug ~/lbug_data/guide/people.lbdb
```

```cypher
CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};
CREATE NODE TABLE Person(name STRING PRIMARY KEY);
CREATE REL TABLE KNOWS(FROM Person TO Person);
CREATE REL TABLE FRIEND_OF(FROM Person TO Person);
CREATE REL TABLE WORKS_WITH(FROM Person TO Person);
CREATE REL TABLE LIVES_NEAR(FROM Person TO Person);
CREATE REL TABLE ADMIRES_FROM_AFAR(FROM Person TO Person);
CREATE (:Person {name: 'Alice'}), (:Person {name: 'Bob'}), (:Person {name: 'Carol'}), (:Person {name: 'Dave'}),
       (:Person {name: 'Eve'}), (:Person {name: 'Frank'}), (:Person {name: 'Grace'});
MATCH (a:Person {name: 'Alice'}), (b:Person {name: 'Bob'}) CREATE (a)-[:KNOWS]->(b);
MATCH (a:Person {name: 'Carol'}), (b:Person {name: 'Alice'}) CREATE (a)-[:FRIEND_OF]->(b);
MATCH (a:Person {name: 'Alice'}), (b:Person {name: 'Dave'}) CREATE (a)-[:WORKS_WITH]->(b);
MATCH (a:Person {name: 'Eve'}), (b:Person {name: 'Alice'}) CREATE (a)-[:LIVES_NEAR]->(b);
MATCH (a:Person {name: 'Frank'}), (b:Person {name: 'Alice'}) CREATE (a)-[:ADMIRES_FROM_AFAR]->(b);
MATCH (a:Person {name: 'Bob'}), (b:Person {name: 'Grace'}) CREATE (a)-[:FRIEND_OF]->(b);
CREATE NODE TABLE Resident(name STRING PRIMARY KEY);
CREATE REL TABLE NEXT_DOOR(FROM Resident TO Resident, review STRING);
CREATE (:Resident {name: 'a'}), (:Resident {name: 'b'}), (:Resident {name: 'c'}), (:Resident {name: 'd'});
MATCH (x:Resident {name: 'a'}), (y:Resident {name: 'b'}) CREATE (x)-[:NEXT_DOOR {review: 'always helps us carry groceries'}]->(y);
MATCH (x:Resident {name: 'b'}), (y:Resident {name: 'c'}) CREATE (x)-[:NEXT_DOOR {review: 'awful neighbor, loud every night'}]->(y);
MATCH (x:Resident {name: 'c'}), (y:Resident {name: 'd'}) CREATE (x)-[:NEXT_DOOR {review: 'friendly and quiet'}]->(y);
```

### 6.2 用模型判断关系类型

Gemini，1 次调用。和 Alice 直接相连、关系类型说明两人私下认识的人：

```cypher
MATCH (a:Person {name: 'Alice'})-[e]-(b:Person) WITH b, label(e) AS rel
WHERE llm('gemini', 'Does the relationship type {{rel}} between two people imply that they know each other personally? {knows BOOLEAN}')
RETURN b.name, rel ORDER BY b.name;
```

返回 Bob（KNOWS）、Carol（FRIEND_OF）、Dave（WORKS_WITH）；LIVES_NEAR 和 ADMIRES_FROM_AFAR 被排除。

### 6.3 只沿着"认识"的关系走两跳

Gemini，1 次调用。先让模型从所有关系表里挑出这样的关系，再只沿着它们走：

```cypher
CALL show_tables() WHERE type = 'REL' AND llm('gemini', 'Does the relationship type {{name}} between two people imply that they know each other personally? {knows BOOLEAN}')
WITH collect(name) AS ok
MATCH (a:Person {name: 'Alice'})-[e*1..2]-(b:Person) WHERE b.name <> 'Alice' AND all(x IN rels(e) WHERE label(x) IN ok)
RETURN DISTINCT b.name, ok ORDER BY b.name;
```

返回 Bob、Carol、Dave、Grace（Grace 经 Bob 的 FRIEND_OF 到达），`ok` 是 `[WORKS_WITH, FRIEND_OF, KNOWS]`。接着 6.2 运行时，5 个人际关系类型已经问过，只有 `NEXT_DOOR` 发给了模型。

### 6.4 邻居评价链（路径上的关系谓词）

Gemini，2 次调用（每跳一次）。

```cypher
MATCH (x:Resident {name: 'a'})-[e:NEXT_DOOR* 1..3 (r, n | WHERE NOT llm('gemini', 'Is the neighbor review {{r.review}} {negative BOOLEAN}?'))]->(y:Resident)
RETURN y.name, length(e) AS hops ORDER BY hops;
```

只返回 `b | 1`：b→c 的评价是负面的，所以 c、d 都走不到。

## 7. SemanticMovies（`semantic_movies.lbdb`）

iPDB 论文用的电影数据：电影、人和影评，带情感和类型的标准答案。打开库后先建宏（3.2 节），再运行 `CALL llm_persistent_cache=false;`（7.17–7.19 节除外）。7.10、7.11 节只用 mock。

### 7.1 导入

原始 CSV 在 `ipdb/` 目录里，导入脚本把它转成图，约 15 秒到 1 分钟：

```bash
python3 scripts/llm/load_semantic_movies.py \
  --source ../ipdb/benchmark/semantic_benchmark/data \
  --out ~/lbug_data/semantic_movies \
  --lbug build/release/tools/shell/lbug \
  --db ~/lbug_data/semantic_movies.lbdb
```

输出：

```
movies=4999 people=178472 worked_on_edges=279903 reviews=91258
wrote CSVs and load.cypher to .../semantic_movies
loaded into .../semantic_movies.lbdb
```

```
Movie(id, title, runtime, plot, genre_gt, lang_gt)
Person(id, name, gender)
Review(id, text, critic, top_critic, created_on, sentiment_gt)   -- 35,921 NEGATIVE / 55,337 POSITIVE
(Person)-[:WORKED_ON {role, note}]->(Movie)
(Review)-[:REVIEWS]->(Movie)
```

要重建时，先删掉 `~/lbug_data/semantic_movies.lbdb`（以及同名的 `.wal`、`.llm_answers`，如果有）再运行。

### 7.2 Titanic 影评的情感（投影）

Gemini，1 次调用。和标准答案对比：

```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic'
RETURN r.id, r.sentiment_gt AS truth, llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}') AS negative, left(r.text, 50) AS text ORDER BY r.id;
```

12 行：3 条没有文本，结果为 NULL；其余 9 条都判为不负面，和 `truth` 一致。

### 7.3 从剧情抽取类型

Gemini，1 次调用。

```cypher
MATCH (m:Movie) WHERE m.plot IS NOT NULL WITH m ORDER BY m.id LIMIT 5
RETURN m.title, m.genre_gt, llm('gemini', 'What is the main {genre STRING} (one word) of the movie with the plot {{m.plot}}?') AS genre;
```

`'Neath Canadian Skies` Western、`-30-` Drama、`...All the Marbles` Comedy、`...Around` Drama、`06/05` Thriller，和 `genre_gt` 一致。

### 7.4 一部电影的影评总结（`llm_agg`）

Gemini，1 次调用。

```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic'
RETURN m.title, count(r.text) AS reviews, llm_agg(r.text, 'gemini', 'These are reviews of one film. Summarize in one {sentence STRING} what the critics think of it.') AS summary;
```

9 条影评，总结为 "Critics generally praise the film as a well-acted, engaging, and compact version of the Titanic story, ..."。

### 7.5 四部电影里的恐怖片（选择）

Gemini，3 次调用。

```cypher
MATCH (m:Movie) WHERE m.title IN ['Up', 'Carrie', 'The Dark Knight', 'Austenland'] AND llm('gemini', 'Is the movie with the plot {{m.plot}} a horror movie? {yes BOOLEAN}') RETURN m.title, m.genre_gt;
```

只有 Carrie（`genre_gt` 为 Horror）。库里有两部 Carrie，另一部的 `genre_gt` 是 Drama，没有被选中。

### 7.6 一部电影的负面影评

Gemini，3 次调用，其中 32 个输入是规划时的抽样。

```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'The Big Sleep' AND llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}')
RETURN r.sentiment_gt AS truth, left(r.text, 60) AS text;
```

6 条影评里 4 条判为负面，其中 3 条的 `truth` 是 NEGATIVE。

### 7.7 一位导演的电影的负面影评（三跳模式）

Gemini，43 次调用，605 个输入。

```cypher
MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review)
WHERE p.name = 'Shyamalan, M. Night' AND w.role = 'director' AND llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}')
RETURN m.title, count(*) AS negative_reviews ORDER BY m.title;
```

After Earth 174、Lady in the Water 156、The Happening 151。

### 7.8 影评多的恐怖片（聚合之后的谓词）

Gemini，20 次调用，320 个输入。谓词在聚合之后，只判断影评不少于 100 条的电影。

```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WITH m, count(*) AS n
WHERE n >= 100 AND llm('gemini', 'Is the movie with the plot {{m.plot}} a horror movie? {yes BOOLEAN}') RETURN m.title, n ORDER BY n DESC;
```

36 部，例如 Red Riding Hood（212 条影评）、The Ring、Paranormal Activity。

### 7.9 两个变量的谓词

Gemini，28 次调用，446 个输入。谓词同时读影评和电影，只能放在 join 之后。

```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie)
WHERE r.critic = 'James Berardinelli' AND llm('gemini', 'Does the movie review {{r.text}} of the movie {{m.title}} express a negative opinion of it? {yes BOOLEAN}')
RETURN count(*) AS negative;
```

446 条里 218 条负面。

### 7.10 谓词放在哪里：下推、上拉、按代价

`mock`，免费。一个语义谓词可以放在节点扫描上（下推，`pushdown`），也可以放在 join 之后（上拉，`pullup`）；默认的 `cost` 按发给模型的不同输入数选择便宜的一种。下推时，如果 hash join 的 semi-mask 把扫描限制在 join 能匹配到的节点上，下推也很便宜；关掉 semi-mask 后，下推就要判断整张表。

```cypher
CALL llm_persistent_cache=false;
CALL llm_max_calls=100000;
CALL enable_semi_mask=false;
CALL semantic_placement='pushdown';
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
CALL llm_usage() RETURN calls, input_rows, llm_rows;
CALL semantic_placement='pullup';
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
CALL llm_usage() RETURN calls, input_rows, llm_rows;
CALL semantic_placement='cost';
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
CALL llm_usage() RETURN calls, input_rows, llm_rows;
CALL enable_semi_mask=true;
```

| 设置 | calls | input_rows |
|---|---|---|
| 关掉 semi-mask，`pushdown`（M1 的做法） | 5,243 | 83,735（整张影评表） |
| 关掉 semi-mask，`pullup` | 1 | 9 |
| 关掉 semi-mask，`cost`（默认） | 1 | 9 |
| 打开 semi-mask（默认），`cost` | 1 | 9 |

**不要在这里用真实模型跑 `pushdown`**：5,243 次调用。用 EXPLAIN 看计划，见 7.15 节。

其他行为（详见 [llm_semantic_operators.md](llm_semantic_operators.md)）：同一个节点上的便宜条件总是先算；几个语义谓词按估计的代价排序；`WITH ... count(*) AS n WHERE n > 10 AND llm(...)` 会先用 `n > 10` 过滤；语义谓词不会被挪到聚合之下，也不会挪出 `OPTIONAL MATCH`，所以结果不会变。

### 7.11 跨向量攒批

`mock`，免费。`llm()` 一次请求打包同一个向量里的行。join 之后一个向量常常只有一行，这时 `semantic_batching`（默认打开）会先把行攒起来，再整批交给 `llm()`。

```cypher
CALL llm_persistent_cache=false;
CALL llm_max_calls=100000;
CALL semantic_batching=false;
MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE p.name = 'Burton, Tim' AND w.role = 'director'
WITH r, llm('mock', 'is {{r.text}} {negative BOOLEAN}') AS negative RETURN count(*) AS reviews, count(negative) AS judged;
CALL llm_usage() RETURN calls, input_rows;
CALL semantic_batching=true;
MATCH (p:Person)-[w:WORKED_ON]->(m:Movie)<-[:REVIEWS]-(r:Review) WHERE p.name = 'Burton, Tim' AND w.role = 'director'
WITH r, llm('mock', 'is {{r.text}} {negative BOOLEAN}') AS negative RETURN count(*) AS reviews, count(negative) AS judged;
CALL llm_usage() RETURN calls, input_rows;
```

668 行，其中 663 行有文本。关掉攒批时调用 663 次（一行一次），打开时 42 次。

### 7.12 UNWIND 抽取主题（攒批）

Gemini，10 次调用。M5 第一期把攒批扩展到了 `UNWIND` 和 `SET`。以 G 开头的 144 部电影各列出至多三个主题：

```cypher
MATCH (m:Movie) WHERE m.title STARTS WITH 'G' AND m.plot IS NOT NULL
UNWIND llm('gemini', 'List the main {themes LIST<STRING>} of the movie with the plot {{m.plot}}, at most three.') AS theme
RETURN theme, count(*) AS movies ORDER BY movies DESC, theme LIMIT 8;
```

最常见的主题是 Crime（11 部）、Love、Survival（各 8 部）、Revenge（7 部）。同一条查询换成 `'mock'`，`semantic_batching=false` 时是 144 次调用，打开时 10 次。`SET` 的例子见 8.9、10.3 节。

### 7.13 LIMIT：判断够了就停

Gemini，3 次调用，32–34 个输入。随便 10 条负面影评：

```cypher
MATCH (r:Review) WHERE llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}') RETURN r.id, left(r.text, 60) AS text LIMIT 10;
```

谓词分片判断，通过的够 10 条就停。每一片是从一个向量里按打乱的顺序取的，所以返回的不是表里最前面的 10 条负面影评（2026-11-10 之前按行的顺序取片，表的前 20 行里碰巧有 17 条负面的，只要 2 次调用、20 个输入）。只有 LIMIT 和语义谓词之间没有会丢行的算子（ORDER BY、join、聚合、DISTINCT）时，谓词才能提前停下。LDBC 上的对比见 9.3、9.4 节（3–4 次对 145 次）。

### 7.14 LIMIT 下的投影和聚合

有 LIMIT 时，`llm()` 投影和 `llm_agg` 只给留下的行或组调用模型。

```cypher
// Gemini：ORDER BY ... LIMIT 下的投影（1 次调用）
MATCH (m:Movie) WHERE m.plot IS NOT NULL RETURN m.title, llm('gemini', 'Is the movie with the plot {{m.plot}} a horror movie? {yes BOOLEAN}') AS horror ORDER BY m.title LIMIT 5;
// mock：关掉 semantic_limit 对比
CALL semantic_limit=false;
CALL llm_max_calls=100000;
MATCH (m:Movie) WHERE m.plot IS NOT NULL RETURN m.title, llm('mock', 'is {{m.plot}} {horror BOOLEAN}') AS horror ORDER BY m.title LIMIT 5;
CALL semantic_limit=true;
// Gemini：llm_agg 只总结留下的 3 组（1 次调用）
MATCH (r:Review)-[:REVIEWS]->(m:Movie) RETURN m.title, llm_agg(r.text, 'gemini', 'These are reviews of one film. Summarize in one {sentence STRING} what the critics think of it.') AS summary ORDER BY m.title LIMIT 3;
```

| 查询 | 调用 |
|---|---|
| ORDER BY 下的投影，`semantic_limit=true` | 1 次，5 个输入 |
| 同上，`semantic_limit=false`（mock） | 313 次，4,999 个输入（每部电影都算） |
| ORDER BY 下的 `llm_agg` | 1 次，3 组 |

### 7.15 EXPLAIN 和 PROFILE

`mock`，免费。`EXPLAIN <查询>` 显示计划，`PROFILE <查询>` 执行并显示每个算子的统计。语义谓词在计划里显示为 `_LLM_CALL(...)`。注意 `EXPLAIN` 也会调用模型：规划前的抽样（7.16 节）和规划时的改写提问（8.8 节）都发生在规划阶段。

```cypher
EXPLAIN MATCH (r:Review) WHERE llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN r.id LIMIT 10;
CALL semantic_placement='pullup';
EXPLAIN MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN r.id;
CALL semantic_placement='cost';
PROFILE MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN r.id;
```

计划里要看的地方：

| 看什么 | 在哪里 |
|---|---|
| 谓词放在哪里 | `FILTER` 框里的 `_LLM_CALL(...)` 紧贴在 `SCAN_NODE_TABLE` 上是下推；在 `HASH_JOIN_PROBE` 之上是上拉 |
| 攒批 | 语义算子下面多出一对 `RESULT_COLLECTOR` / `TABLE_FUNCTION_CALL`（先物化再分批读回） |
| LIMIT 提前停止 | `FILTER` 框里有 `stops after 10 rows` |
| 路径搜索中按需判断 | `RECURSIVE_EXTEND` 框里有 `Lazy path node predicate`、`Lazy path rel predicate`、`Lazy output node predicate`（5.2、8.2 节） |
| 规划时的改写 | 改写后的谓词，例如 `Is this airport located in Europe? {{path_node}}`（8.8 节） |
| 每个算子的模型用量（PROFILE） | 算子框里的 `LlmUsage: calls=..., input_rows=..., rows_sent=..., stored_hits=..., failed_rows=..., prompt_tokens=..., completion_tokens=..., wait_ms=...` |

计划很宽，在 shell 里看时可以先 `:max_width 400`。

### 7.16 两个谓词的先后（选择率估计）

Gemini，230 次调用。规划前，Ladybug 对只读一个节点的语义谓词随机抽 32 个节点判断，估计它留下多少行，用来决定几个谓词的先后、join 的顺序和搜索方向。估计值可以用 `CALL semantic_selectivity() RETURN *;` 查看。

```cypher
CALL llm_persistent_cache=false;
MATCH (r:Review) WHERE r.created_on STARTS WITH '2001' AND r.text IS NOT NULL
  AND llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}')
  AND llm('gemini', 'Is the music or the soundtrack of the movie discussed in the movie review {{r.text}}? {yes BOOLEAN}')
RETURN count(*) AS n;
CALL semantic_selectivity() RETURN condition, samples, passed, model_estimate, selectivity;
```

29 条。`semantic_selectivity()` 有两行：负面谓词 32 个样本通过 20 个，估计 0.62；音乐谓词通过 3 个，估计 0.106。所以先判断更少通过的音乐谓词（2,941 条），再只对通过的判断负面。`condition` 列是 `STARTS_WITH(r.created_on,2001) AND IS_NOT_NULL(r.text)`：只在满足便宜条件的行里抽样（M5 第二期）。`CALL semantic_selectivity_samples=0;` 回到固定的 10%。

### 7.17 跨语句保存答案

Gemini，3 次调用，然后 0 次。`llm_persistent_cache` 默认打开，这里显式打开；库要读写打开。

```cypher
CALL llm_persistent_cache=true;
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}') RETURN count(*) AS negative;
CALL llm_usage() RETURN calls, input_rows, llm_rows, stored_hits;
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}') RETURN count(*) AS negative;
CALL llm_usage() RETURN calls, input_rows, llm_rows, stored_hits;
CALL llm_answers() RETURN *;
```

第一次 3 次调用（含 32 个抽样），第二次 `calls=0, stored_hits=9`。退出 shell 再打开也一样。答案保存在数据库旁边的 `semantic_movies.lbdb.llm_answers` 里，按"问题 + 输入"保存：改了 prompt、输出类型或模型，就是另一个问题；节点的数据变了，输入也就变了，会重新问。`llm_answers()` 每个问题一行：

| question | model | instruction | answers | oldest | newest | path |
|---|---|---|---|---|---|---|
| `a13a44cd2efb9c8c` | google/gemini-2.5-flash | ``Does the movie review `$1.text` express a negative opinion of the movie? `yes` -> yes BOOL`` | 41 | ... | ... | .../semantic_movies.lbdb.llm_answers |

### 7.18 已保存的答案影响代价

Gemini，202 次调用，然后 108 次。接着 7.17 运行：

```cypher
MATCH (r:Review) WHERE r.created_on STARTS WITH '2001' AND r.text IS NOT NULL
  AND llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}') RETURN count(*) AS negative;
CALL llm_usage() RETURN calls, input_rows, llm_rows, stored_hits;
MATCH (r:Review) WHERE r.created_on STARTS WITH '2001' AND r.text IS NOT NULL
  AND llm('gemini', 'Does the movie review {{r.text}} express a negative opinion of the movie? {yes BOOLEAN}')
  AND llm('gemini', 'Is the music or the soundtrack of the movie discussed in the movie review {{r.text}}? {yes BOOLEAN}')
RETURN count(*) AS n;
CALL llm_usage() RETURN calls, input_rows, llm_rows, stored_hits;
```

第一条把 2001 年 2,941 条影评的"负面"答案保存下来（202 次调用，1,337 条负面）。第二条和 7.16 节是同一个查询，但现在"负面"的答案都有了，规划器先用它（不花钱）过滤，再只对负面的影评问音乐：108 次调用，`stored_hits=2941`，结果同样是 29 条；没有保存答案时是 230 次（M5 第二期）。

### 7.19 维护保存的答案

不调用模型。这些过程都要写 `RETURN`：

```cypher
CALL llm_clear_answers('b9148082d6ba76ba') RETURN *;   // 删掉一个问题的答案（问题 id 取自 llm_answers()；也可以写模型名，删掉这个模型的所有答案）
CALL llm_compact_answers() RETURN *;                    // 重写文件，每个输入只留最新的答案，去掉过期的
CALL llm_answer_max_age=3600;                           // 超过 1 小时的答案重新问（0 = 永不过期，默认）
CALL llm_clear_answers() RETURN *;                      // 全部删掉，连同文件
```

`removed` 列是删掉的答案数。测量调用次数时用 `CALL llm_persistent_cache=false;`，这样每次都从头问模型。只读打开的库会读取保存的答案，但不写入新答案。

### 7.20 两跳合作者（路径上的关系谓词）

Gemini，20 次调用。女演员 Bess Flowers 的两跳合作者，路径上每条演职记录都必须是银幕上的表演：

```cypher
CALL llm_persistent_cache=false;
MATCH p = (a:Person)-[w:WORKED_ON* 2..2 (e, n | WHERE llm('gemini', 'Is the film credit {{e {.role, .note}}} an acting part on screen? {yes BOOLEAN}'))]-(b:Person)
WHERE a.name = 'Flowers, Bess' RETURN count(*) AS paths, count(DISTINCT b) AS coworkers;
```

1,047 条路径，742 个合作者；280 个输入（3,892 行到达 `llm()`，其余是重复）。

### 7.21 打分，按分数取前几名（`llm_score`）

Gemini，约 15 次调用，约 200 个输入，约 4 秒。全部有文本的影评（83,706 条）里最负面的 5 条：

```cypher
CALL llm_persistent_cache=false;
MATCH (r:Review) WHERE r.text IS NOT NULL
RETURN r.id, left(r.text, 60) AS text, llm_score('gemini', 'How negative is this movie review? {{r.text}}') AS s
ORDER BY s DESC LIMIT 5;
```

返回 5 条 10 分的影评，例如 `It's sick. It's vile. It's deeply unpleasant.`。`llm_score(model, prompt)` 让模型给每行打 1 到 10 的整数分；`llm_score(model, prompt, low, high)` 换刻度。prompt 里只写要评什么和 `{{...}}` 输入。

打分是 `ORDER BY ... LIMIT k` 唯一的排序键时，凑够 k 行刻度上最好的分数（降序是最高分，升序是最低分）就不再问模型：别的行不可能排到它们前面。`EXPLAIN` 里计算分数的 `PROJECTION` 多一行 `stops after 5 rows with score 10`。2026-11-11 实测：

| 写法 | 调用 | 输入 | 时间 |
|---|---|---|---|
| 上面的查询 | 15 | 207 | 3.8 秒 |
| 先执行 `CALL semantic_limit=false;`（每行都打分，约 390 万 prompt token） | 5,243 | 83,706 | 93.4 秒 |
| `LIMIT 20` | 88 | 1,400 | 4.3 秒 |
| 刻度换成 `llm_score('gemini', '...', 1, 5)` | 6 | 75 | 2.4 秒 |

几点要注意（详见 [llm_score.md](llm_score.md)）：

- **降序时加 `WHERE r.text IS NOT NULL`。** `ORDER BY` 把 NULL 当作最大的值，没有文本的影评分数是 NULL，降序时会排在最前面。这张表里有 7,552 条这样的影评。
- **要打分的行数大约是 k ÷ 最高分的占比，和表的大小无关。** 表小、最高分又少见时不划算：Roger Ebert 的 804 条影评里只有 8 条 10 分，取 5 条要打 535 行的分，而且片是顺序发出的，用了 34 秒；不提前停止是 72 次调用、5 秒。这种情况可以用粗一点的刻度（1–5 时 7 次调用、83 个输入、5 秒），或者关掉 `semantic_limit`。
- **有第二个排序键（`ORDER BY s DESC, r.id`）时不提前停。**
- **写在 `WHERE` 里**（`WHERE llm_score(...) >= 8 ... LIMIT 3`）时它是普通的语义谓词，按 7.13 节的规则提前停。

## 8. OpenFlights（`flights.lbdb` 及两个变体）

机场和直飞航线，图里只有机场代码；城市、国家这些信息都要靠模型从代码判断。本章用三个库：`flights.lbdb`（8.2–8.7 节）、只有代码的 `flights_code.lbdb`（8.8、8.9 节）、加了国家表的 `flights_country.lbdb`（8.10 节）。每个库打开后先建宏，再运行 `CALL llm_persistent_cache=false;` 和 `CALL llm_max_calls=10000;`。

### 8.1 导入

数据来自 [OpenFlights](https://github.com/jpatokal/openflights)（ODbL 许可，航线大约是 2014 年的快照）。机场的名称、城市和国家放在 `gt_name`、`gt_city`、`gt_country` 列里，只当标准答案用。

```bash
mkdir -p ~/lbug_data/m2f/openflights
curl -L -o ~/lbug_data/m2f/openflights/airports.dat \
    https://raw.githubusercontent.com/jpatokal/openflights/master/data/airports.dat
curl -L -o ~/lbug_data/m2f/openflights/routes.dat \
    https://raw.githubusercontent.com/jpatokal/openflights/master/data/routes.dat
python3 scripts/llm/load_openflights.py --source ~/lbug_data/m2f/openflights \
    --out ~/lbug_data/m2f/openflights/csv \
    --lbug build/release/tools/shell/lbug --db ~/lbug_data/m2f/flights.lbdb
```

用 2026-10-03 下载的文件，输出 `airports=6072 flights=37041`；上游更新后，数字可能略有不同。

```
Airport(code, gt_name, gt_city, gt_country)
(Airport)-[:FLIGHT]->(Airport)       -- 无属性
```

另外两个版本由 `flights.lbdb` 生成（运行前先退出打开着这些库的 shell）：

```bash
D=~/lbug_data/m2f
# 加国家表：flights.lbdb 加上 Country(name)，235 个国家，取自 gt_country 的不同值
cp $D/flights.lbdb $D/flights_country.lbdb
printf "CREATE NODE TABLE Country(name STRING PRIMARY KEY);\nMATCH (a:Airport) WHERE a.gt_country IS NOT NULL AND a.gt_country <> '' WITH DISTINCT a.gt_country AS name CREATE (:Country {name: name});\n" \
    | build/release/tools/shell/lbug $D/flights_country.lbdb -b
# 只有代码：Airport(code) 和 FLIGHT，没有标准答案列
printf "COPY (MATCH (a:Airport) RETURN a.code) TO '$D/code_airports.csv' (header=false);\nCOPY (MATCH (a:Airport)-[:FLIGHT]->(b:Airport) RETURN a.code, b.code) TO '$D/code_flights.csv' (header=false);\n" \
    | build/release/tools/shell/lbug $D/flights.lbdb -b -r
printf "CREATE NODE TABLE Airport(code STRING PRIMARY KEY);\nCREATE REL TABLE FLIGHT(FROM Airport TO Airport);\nCOPY Airport FROM '$D/code_airports.csv' (header=false);\nCOPY FLIGHT FROM '$D/code_flights.csv' (header=false);\n" \
    | build/release/tools/shell/lbug $D/flights_code.lbdb -b
```

### 8.2 梵高航线（可变长路径）

`flights.lbdb`；Gemini，446 次调用，约 25 秒。从纽约出发一到三段航班，起点之后每一站都是展出梵高作品的欧洲城市：

```cypher
MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..3 (r, n | WHERE llm('gemini', 'Is the city served by the airport with IATA code {{n.code}} in Europe, and does a museum or gallery in that city exhibit works by Vincent van Gogh? {yes BOOLEAN}'))]->(t:Airport)
WHERE llm('gemini', 'Does the airport with IATA code {{s.code}} serve New York City? {yes BOOLEAN}')
  AND llm('gemini', 'Is the city served by the airport with IATA code {{t.code}} in Europe, and does a museum or gallery in that city exhibit works by Vincent van Gogh? {yes BOOLEAN}')
RETURN count(*) AS routes, count(DISTINCT t) AS end_airports;
```

80,407 条航线，74 个终点机场；7,068 个输入。中间点和终点问的是同一个问题，同一个机场只问一次（`llm_share_cache`）。`CALL semantic_path_pruning=false;` 会改为在搜索前判断整张表（6,072 个机场），结果相同，调用更多。

### 8.3 很少通过的谓词的选择率

`flights.lbdb`；接着 8.2 运行，不再调用模型。梵高航线的起点谓词"服务纽约"只对 6,072 个机场里的 3 个成立。样本里至多一个通过时，样本加倍（最多 4 倍，即 128 个）；仍然至多一个通过时，问模型一次"大约多少比例的行通过"，再把回答限制在样本允许的范围（95% 置信区间）内。

```cypher
CALL semantic_selectivity() RETURN *;
```

`model_estimate` 列就是模型的回答（评估时是 0.049%，真实值 3/6,072 也是 0.049%）。

### 8.4 纽约经欧洲到冰岛（最短路径）

`flights.lbdb`；Gemini，122 次调用。

```cypher
MATCH (s:Airport)-[f:FLIGHT* SHORTEST 1..3 (r, n | WHERE llm('gemini', 'Is the airport with IATA code {{n.code}} in Europe? {yes BOOLEAN}'))]->(t:Airport)
WHERE s.code IN ['JFK', 'LGA', 'EWR'] AND llm('gemini', 'Is the airport with IATA code {{t.code}} in Iceland? {yes BOOLEAN}')
RETURN s.code, t.code, t.gt_country, length(f) AS flights ORDER BY s.code, t.code;
```

正确答案是 JFK→KEF 和 EWR→KEF 两条直飞，都找到了。这次一共返回 14 行，多出来的是模型把其他机场也判成"在冰岛"（`t.gt_country` 一列能看出来），多数是挪威、瑞典的机场，也有津巴布韦的 HRE。搜索走到的机场是成批判断的，同一批里北欧机场集中，模型容易被同批的其他行带偏。这是模型的问题，见 [llm_m5_evaluation.md](llm_m5_evaluation.md) 第 6 节。M5 之前，这条查询因为搜索方向的问题返回 0 行（[incidents/2026-10-28-shortest-path-node-predicate-direction.md](incidents/2026-10-28-shortest-path-node-predicate-direction.md)）。

### 8.5 檀香山出发的国内航班（`{{e, INC}}` / `{{e, EXC}}`）

`flights.lbdb`；Gemini。在路径的关系谓词里，`{{e, INC}}` 把每条边连同两个端点（标签和主键）发给模型，`{{e, EXC}}` 只发边本身。`FLIGHT` 边没有属性，所以只有带上端点，模型才知道这是哪两个机场之间的航班。

```cypher
// 一到两段美国国内航班（152 次调用）
MATCH (s:Airport)-[r:FLIGHT* 1..2 (e, n | WHERE llm('gemini', 'Is the flight {{e, INC}} a domestic flight within the United States, i.e. are both of its airports in the United States? {yes BOOLEAN}'))]->(t:Airport)
WHERE s.code = 'HNL' RETURN count(DISTINCT t) AS reached, count(DISTINCT CASE WHEN t.gt_country = 'United States' THEN t.code END) AS in_us;
// 同样的问题，不带端点（1 次调用）
MATCH (s:Airport)-[r:FLIGHT* 1..2 (e, n | WHERE llm('gemini', 'Is the flight {{e, EXC}} a domestic flight within the United States, i.e. are both of its airports in the United States? {yes BOOLEAN}'))]->(t:Airport)
WHERE s.code = 'HNL' RETURN count(DISTINCT t) AS reached, count(DISTINCT CASE WHEN t.gt_country = 'United States' THEN t.code END) AS in_us;
// 标准答案
MATCH (s:Airport)-[r:FLIGHT* 1..2 (e, n | WHERE n.gt_country = 'United States')]->(t:Airport)
WHERE s.code = 'HNL' AND t.gt_country = 'United States' RETURN count(DISTINCT t) AS truth;
```

| 写法 | 到达 | 其中在美国 | 调用 |
|---|---|---|---|
| `{{e, INC}}` | 354 | 346 | 152 |
| `{{e, EXC}}` | 944 | 348 | 1 |
| 标准答案 | 348 | 348 | — |

`EXC` 时每条边发给模型的都是同一个 `{"type":"FLIGHT","properties":{}}`，只问了一次，模型答"是"，于是所有航班都通过了。

### 8.6 西海岸机场（同一节点上的便宜条件）

`flights.lbdb`；Gemini，6 次调用。

```cypher
MATCH (a:Airport)-[:FLIGHT]->(b:Airport)
WHERE a.gt_country = 'United States' AND llm('gemini', 'Is the airport with IATA code {{a.code}} in California, Oregon or Washington State? {yes BOOLEAN}') AND b.gt_country = 'Canada'
RETURN count(DISTINCT a) AS airports;
```

7 个机场。便宜条件 `a.gt_country = 'United States'` 先算；选择率只在美国机场里抽样，估计约 10%（真实 9.3%）；M5 之前在全表抽样，估计 1.5%。

### 8.7 BO 开头的机场到冰岛（搜索方向）

`flights.lbdb`；Gemini，130 次调用。

```cypher
MATCH (s:Airport)-[:FLIGHT*1..2]->(t:Airport)
WHERE s.code STARTS WITH 'BO' AND llm('gemini', 'Is the airport with IATA code {{t.code}} in Iceland? {yes BOOLEAN}')
RETURN DISTINCT t.code, t.gt_country ORDER BY t.code;
```

规划器比较从两端出发的代价，从 17 个以 BO 开头的机场出发，只判断搜索走到的约 2,000 个机场；M5 之前判断全部 6,072 个，要 381 次调用。G2 起，`STARTS WITH` 这类统计信息估不了的条件在规划前抽样估计（`EXPLAIN LOGICAL` 里 BO 开头的机场估成 21 个，实际 17 个），规划器也据此算搜索会走到多少个机场。正确答案只有 KEF，这次返回 7 个，多出来的是模型把挪威、格陵兰等地的机场判成"在冰岛"（同 8.4 节，模型的问题）。

### 8.8 整条路径的谓词（路径分解）

`flights_code.lbdb`（只有代码；`{{p}}` 会发出路径上所有点的全部属性）；Gemini，58 次调用。整条路径上的谓词每条路径一个输入。规划时，Ladybug 问模型能否把它拆成单个点、单条边上的条件，能拆就改写（M3 第三期）。

```cypher
// 从 JFK 出发一到两段航班，起点之后每一站都在欧洲
MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..2]->(t:Airport)
WHERE s.code = 'JFK' AND llm('gemini', 'Is {{p}} a trip on which every stop after the start is an airport located in Europe? {yes BOOLEAN}')
RETURN count(*) AS routes, count(DISTINCT t) AS end_airports;
// 看改写成了什么
EXPLAIN MATCH p = (s:Airport)-[f:FLIGHT* ACYCLIC 1..2]->(t:Airport)
WHERE s.code = 'JFK' AND llm('gemini', 'Is {{p}} a trip on which every stop after the start is an airport located in Europe? {yes BOOLEAN}')
RETURN count(*) AS routes;
```

2,848 条路线，346 个终点。EXPLAIN 里能看到改写后的谓词：`Lazy path node predicate: ... Is this airport located in Europe? {{path_node}}` 和 `Lazy output node predicate: ... {{path_end}}`，也就是"每个中间点和终点都在欧洲"，搜索时按需判断（这次模型还加了一个起点条件 `Is this node an airport? {{path_start}}`，不影响结果）。不改写的话，每条路径都要发给模型。把 `'gemini'` 换成 `'mock:decompose'` 可以离线看到同样形状的改写（条件是固定的 `Is this node ok?`）。`CALL semantic_path_decomposition=false;` 关掉这种改写。

### 8.9 SET 写入国家（物化）

`flights_code.lbdb` 的副本；Gemini，20 次调用。会改数据库，先复制一份：

```bash
cp ~/lbug_data/m2f/flights_code.lbdb ~/lbug_data/guide/flights_set.lbdb
lbug ~/lbug_data/guide/flights_set.lbdb
```

```cypher
CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};
CALL llm_persistent_cache=false;
ALTER TABLE Airport ADD country STRING;
MATCH (a:Airport) WHERE a.code < 'ATZ' SET a.country = llm('gemini', 'In which {country STRING} is the airport with IATA code {{a.code}}?');
CALL llm_usage() RETURN calls, input_rows;
MATCH (a:Airport) WHERE a.country IS NOT NULL RETURN a.country, count(*) AS airports ORDER BY airports DESC LIMIT 5;
```

296 个机场写入国家，20 次调用（M5 之前一行一次，296 次）。最多的是 United States（92 个）、Australia（13）、India、Turkey（各 11）、France（10）。

join 之后的 SET 也攒批，prompt 可以读 join 两边的变量（10.3 节）。`MERGE` 的 `ON CREATE SET` / `ON MATCH SET` 和 `CREATE` 里的属性值目前仍然一行一次调用模型。

梵高航线也有物化版本：先用 `SET` 给每个机场写城市、国家、大洲，再给欧洲城市写"有没有梵高作品"，最后用普通的路径查询读这些属性。这样每个机场只问一次，以后的查询不再花钱。完整流程在 `scripts/llm/eval_vangogh.py`（`--ways materialize`），结果见 [llm_m2f_evaluation.md](llm_m2f_evaluation.md)。

### 8.10 机场 × 国家（连接分解）

`flights_country.lbdb`；Gemini，19 次调用。两个互不相连的节点上的谓词每对节点一个输入。规划时，Ladybug 问模型它是不是"两边各抽一个值再比较是否相等"，是就改写（M3 第三期）。

```cypher
MATCH (a:Airport), (c:Country)
WHERE a.code IN ['JFK', 'LHR', 'CDG', 'NRT', 'SYD', 'GRU', 'YYZ', 'FRA', 'MAD', 'DEL', 'JNB', 'MEX']
  AND llm('gemini', 'Is the airport with IATA code {{a.code}} located in the country {{c.name}}? {yes BOOLEAN}')
RETURN a.code, c.name, a.gt_country ORDER BY a.code;
CALL llm_usage() RETURN calls, input_rows, llm_rows;
CALL semantic_join_decomposition=false;
-- 再运行一次同一条查询
```

| 设置 | 调用 | 输入 | 结果 |
|---|---|---|---|
| 改写（默认） | 19 | 247（12 个机场 + 235 个国家） | 12 行，全对 |
| `semantic_join_decomposition=false` | 178 | 2,820（12 × 235 对） | 15 行，多了 FRA–France、JNB–Namibia、MAD–Portugal |

改写后，谓词变成"从机场代码抽取国家名 = 把国家名规范化"，两边各问一次，再用 hash join 连接（EXPLAIN 里是 `HASH_JOIN` 两侧各一个 `_LLM_CALL`）。这是近似：两边写法不一致时会漏掉。只给小机场的代码时，模型常常猜不出国家（例如代码以 KE 开头的 14 个机场只对了 1 个），这是模型的问题。想看规划时问了什么、答了什么，可以用 `scripts/llm/planner_log_proxy.py`（第 11 节）。

## 9. LDBC SNB SF0.1（`ldbc.lbdb`）

LDBC 社交网络基准的人、帖子、标签和关注关系。打开库后先建宏，再运行 `CALL llm_persistent_cache=false;`。`scripts/llm/eval_m2f.py` 里还有 L1–L10 十个 LDBC 查询，带标准答案和准确率计算（第 11 节）。

### 9.1 导入

仓库里自带 SF0.1 数据（`dataset/ldbc-sf01`）。导入约 45 秒：

```bash
L=$PWD/dataset/ldbc-sf01
{ cat $L/schema.cypher; sed "s|\"\([A-Za-z_0-9]*\.csv\)\"|\"$L/\1\"|" $L/copy.cypher; } \
    | build/release/tools/shell/lbug ~/lbug_data/m2f/ldbc.lbdb -b
```

导入后有 1,528 个 `Person`、135,701 个 `Post`，以及 `Comment`、`Tag`、`TagClass`、`Forum` 等表和 `knows`、`Post_hasCreator`、`Post_hasTag` 等关系。帖子正文是帖子标签对应的 DBpedia 摘要片段（`About <名字>, ...`）。按 LDBC 的数据许可，用它得到的结果不是官方的 LDBC 基准测试结果。

### 9.2 一个人的帖子里提到运动员的

Gemini，5 次调用（40 个帖子 + 32 个抽样）。

```cypher
MATCH (post:Post)-[:Post_hasCreator]->(p:Person)
WHERE p.id = 10995116278291 AND post.content <> '' AND llm('gemini', 'Does the post {{post.content}} mention an athlete (a sports player)? {yes BOOLEAN}')
RETURN left(post.content, 70) AS post;
```

7 条，多数关于网球运动员 Paul Capdeville。

### 9.3 朋友的朋友的帖子：LIMIT 提前停止

Gemini，3–4 次调用。随便 5 条：

```cypher
MATCH (p:Person)-[:knows]-(:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post)
WHERE p.id = 35184372089981 AND f.id <> 35184372089981 AND post.content <> '' AND llm('gemini', 'Does the post {{post.content}} mention an athlete (a sports player)? {yes BOOLEAN}')
RETURN f.firstName + ' ' + f.lastName AS author, left(post.content, 60) AS post LIMIT 5;
```

5 条；判断够了就停。2026-11-10 实测：3–4 次调用、48–64 个输入（含 32 个抽样，6 遍）。经过：最初是 4 次调用、64 个输入；G2 之后便宜条件的估计变了，连接顺序随之改变，帖子按作者排在一起，通过的帖子扎堆，前面几片通过率很低，算出的最后一片过大（288 行）并一次发出，变成 29 次调用、464 个输入（[llm_g2_changes.md](llm_g2_changes.md) 第 8 节）；2026-11-10 先把每片限制成最多是上一片的两倍（9 或 17 次调用），再改成在一个向量里按打乱的顺序取片，不再依赖行怎么排（[llm_post_g4_fixes.md](llm_post_g4_fixes.md) 第 1 节，完整经过见 [llm_case_limit_early_stop.md](llm_case_limit_early_stop.md)）。

### 9.4 同上加 DISTINCT 和 ORDER BY：不能提前停

Gemini，145 次调用。

```cypher
MATCH (p:Person)-[:knows]-(:Person)-[:knows]-(f:Person)<-[:Post_hasCreator]-(post:Post)
WHERE p.id = 35184372089981 AND f.id <> 35184372089981 AND post.content <> '' AND llm('gemini', 'Does the post {{post.content}} mention an athlete (a sports player)? {yes BOOLEAN}')
RETURN DISTINCT f.firstName + ' ' + f.lastName AS author, left(post.content, 60) AS post ORDER BY author, post LIMIT 5;
```

5 条；要先判断所有帖子才能排序，共 2,314 个输入。

### 9.5 常用标签里的运动员（聚合之后的谓词）

Gemini，38 次调用。至少被 20 个帖子用过的标签里，哪些是运动员：

```cypher
MATCH (post:Post)-[:Post_hasTag]->(t:Tag) WITH t, count(*) AS n
WHERE n >= 20 AND llm('gemini', 'Is {{t.name}} the name of an athlete (a sports player)? {yes BOOLEAN}')
RETURN t.name, n ORDER BY n DESC LIMIT 10;
```

Sammy_Sosa（337）、Ivan_Ljubičić（245）、Paradorn_Srichaphan（220）、Mariano_Rivera（214）等。

### 9.6 三跳朋友链（路径上和终点的点谓词）

Gemini，25 次调用。一个人三跳之内的朋友链，路径上和终点的人都有常见的中文名：

```cypher
CALL llm_max_calls=10000;
MATCH p = (a:Person)-[k:knows* ACYCLIC 1..3 (r, n | WHERE llm('gemini', 'Is {{n.firstName}} a common Chinese given name? {yes BOOLEAN}'))]-(b:Person)
WHERE a.id = 19791209301138 AND llm('gemini', 'Is {{b.firstName}} a common Chinese given name? {yes BOOLEAN}')
RETURN count(*) AS paths, count(DISTINCT b) AS end_persons;
```

2,876 条路径，131 个终点。

### 9.7 一个人的朋友圈作为子图（G1）

一个人的朋友和朋友之间的 `knows` 作为一个输入（`subgraph()`），模型能看到谁和谁相连。先用 `mock:echo` 看模型收到什么（不调用模型）：

```cypher
MATCH (p:Person)-[:knows]-(f:Person) WHERE p.id = 939
WITH p, collect(DISTINCT f) AS fs, collect(DISTINCT id(f)) AS ids
OPTIONAL MATCH (a:Person)-[k:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids
WITH p, fs, collect(k) AS ks
WITH p, subgraph(fs, ks) AS g
RETURN llm('mock:echo', '{{g {.firstName}}} {s STRING}') AS sent;
```

```
{"nodes":[{"ref":"n0","label":"Person","properties":{"firstName":"Yang"}},{"ref":"n1",...,"firstName":"Abdullah"}},
          ...,{"ref":"n5",...,"firstName":"Carlos"}},{"ref":"n6",...,"firstName":"Alejandro"}}],
 "edges":[{"type":"knows","from":"n0","to":"n1","properties":{}},{"type":"knows","from":"n0","to":"n4",...},
          {"type":"knows","from":"n2","to":"n6",...},{"type":"knows","from":"n6","to":"n3",...},{"type":"knows","from":"n6","to":"n4",...}]}
```

7 个朋友，朋友之间 5 条边，Carlos（`n5`）和其他朋友都不认识。几点要注意：

- 要先 `collect` 再在下一个 `WITH` 里构造子图。`WITH p, subgraph(fs, collect(k))` 不行，因为 `fs` 不是分组键。
- 朋友之间的边要查询自己收集（`OPTIONAL MATCH ... WHERE id(a) IN ids AND id(b) IN ids`）。`subgraph()` 只保留两端都在点集里的边。

Gemini，1 次调用。问模型有没有和其他朋友都不认识的朋友，并让它先写推理过程：

```cypher
MATCH (p:Person)-[:knows]-(f:Person) WHERE p.id = 939
WITH p, collect(DISTINCT f) AS fs, collect(DISTINCT id(f)) AS ids
OPTIONAL MATCH (a:Person)-[k:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids
WITH p, fs, collect(k) AS ks
WITH p, subgraph(fs, ks) AS g
RETURN llm('gemini', 'Here are the friends of a person and the friendships among them: {{g {.firstName}}}. Is there a friend who knows none of the other friends? Before answering, reason step by step in {steps STRING}. Then answer {yes BOOLEAN} and give their {names LIST<STRING>}.') AS answer;
```

`{yes: True, names: [Carlos]}`，`steps` 里逐个朋友列出了他认识谁。约 400 个 prompt token、280 个输出 token。

`{steps STRING}` 写在 `{yes BOOLEAN}` 前面，模型就先写推理、后作答。去掉它，同一个查询在这次试跑里回答了 `False`（错）。在 384 个人上的实测（`scripts/llm/eval_g1.py`，见 [llm_g1_changes.md](llm_g1_changes.md)）：

- 子图输入、不写推理时，准确率是 0.74；
- 写推理后是 0.98；
- 只给朋友名单和不带端点的边列表时，即使写推理，也只到“全猜多数类”的水平（0.62 和 0.73）。

### 9.8 一个社区作为子图（G1，GraphRAG 式摘要）

Gemini，1 次调用。`gpu_louvain` 在 `knows` 上分社区（要先 `project_graph`）。要验证再运行时不调用模型，需要读写打开库，并打开 `llm_persistent_cache`。SF0.1 上分出一个 1,333 人的大社区、一个 24 人的社区和 171 个没有 `knows` 的人，所以这里只取 20–100 人的社区：

```cypher
CALL llm_persistent_cache=true;
CALL project_graph('kg', ['Person'], ['knows']);
CALL gpu_louvain('kg') WITH node, louvain_id
WITH louvain_id, collect(node) AS ms, collect(id(node)) AS ids WHERE size(ms) >= 20 AND size(ms) <= 100
OPTIONAL MATCH (a:Person)-[e:knows]->(b:Person) WHERE id(a) IN ids AND id(b) IN ids
WITH louvain_id, ms, collect(e) AS es
WITH louvain_id, size(ms) AS members, size(es) AS friendships, subgraph(ms, es) AS g
RETURN members, friendships, llm('gemini', 'Here is a community of people in a social network and the friendships among them: {{g {.firstName, .lastName, .gender, .browserUsed, .language}}}. Give a {summary STRING} of the community in two sentences, and its three {central LIST<STRING>} members (full names of those with the most friendships inside the community).') AS answer;
```

24 人、26 条边，约 1,500 个 prompt token。模型说出的三个中心成员是 Otto Becker、Kenji Matsudaira、Guillermo Irigoyen，和社区内度数最高的三个人（11、7、5）一致。摘要本身很空泛（这几个属性没什么可说的）。再运行一次是 0 次调用：子图的点和边按内部 id 排序，同一个社区得到同一个输入，答案已经保存。核对度数：

```cypher
CALL gpu_louvain('kg') WITH node, louvain_id
WITH louvain_id, collect(node) AS ms, collect(id(node)) AS ids WHERE size(ms) >= 20 AND size(ms) <= 100
UNWIND ms AS m
OPTIONAL MATCH (m)-[:knows]-(o:Person) WHERE id(o) IN ids
RETURN m.firstName + ' ' + m.lastName AS member, count(o) AS degree ORDER BY degree DESC LIMIT 3;
```

### 9.9 概括一个帖子下面的讨论（`llm_path_agg`）

`llm_path_agg` 是聚合函数：把一个分组里的所有路径合并成一个图，共有的点和边只出现一次，再问模型一次。这里按帖子分组，一个帖子下面所有的回复链合起来就是整个讨论。最后一个参数列出要发给模型的属性。说明见 [llm_graph_agg.md](llm_graph_agg.md)。

先用 `mock:echo` 看模型收到什么（不调用模型）：

```cypher
MATCH p = (post:Post)<-[:replyOf_Post|:replyOf_Comment*1..8]-(:Comment) WHERE post.id = 32693
RETURN llm_path_agg(p, 'mock:echo', 'summarize {s STRING}', ['content']) AS sent;
```

```
{"paths":{"nodes":[{"ref":"n0","label":"Post","content":"About Pope Benedict XVI, ..."},
                   {"ref":"n1","label":"Comment","content":"yes"}, ..., {"ref":"n12","label":"Comment","content":"yes"}],
          "edges":{"replyOf_Post":[["n1","n0"],["n2","n0"],...,["n12","n0"]],
                   "replyOf_Comment":[["n7","n6"],["n8","n6"],["n9","n6"]]}}}
```

帖子和 12 条回复各出现一次；`n7`、`n8`、`n9` 是对回复 `n6` 的回复。

Haiku，1 次调用（两个分组在一次请求里）。先定义模型宏：

```cypher
CREATE MACRO h55() AS {model: 'anthropic/claude-haiku-5.5', temperature: 0};
MATCH p = (post:Post)<-[:replyOf_Post|:replyOf_Comment*1..8]-(:Comment) WHERE post.id IN [32693, 32756]
RETURN post.id, count(*) AS replies,
       llm_path_agg(p, 'h55', 'This is a forum thread: a post and the replies under it. Summarize in one {sentence STRING} what the thread is about and how people reacted.', ['content']) AS summary;
```

两个帖子（12 条和 17 条回复）各得到一句概括。把 `RETURN post.id` 换成回复链的最后一条回复 `c.id`（模式里写 `(c:Comment)`），就是每条回复链各概括一次。

### 9.10 一个社区的成员有什么共同点（`llm_sg_agg`）

`llm_sg_agg(node, rel, ...)` 把分组里的点和它们之间的边合并成一个子图。和 9.8 节问的是同一件事，但不用自己收集成员之间的边：把成员的所有 `knows` 都传进来，通向社区之外的边会被去掉。

Haiku，1 次调用：

```cypher
CALL project_graph('kg', ['Person'], ['knows']);
CALL gpu_louvain('kg') WITH node, louvain_id
WITH louvain_id, collect(node) AS ms WHERE size(ms) >= 20 AND size(ms) <= 100
UNWIND ms AS m
OPTIONAL MATCH (m)-[e:knows]->(:Person)
RETURN louvain_id, count(DISTINCT m) AS members,
       llm_sg_agg(m, e, 'h55', 'These people form a community in a social network; the relationships are their friendships. Say in one sentence what the members have in {common STRING}, and name the three {central LIST<STRING>} members (full names of those with the most friendships inside the community).', ['firstName', 'lastName', 'gender', 'browserUsed', 'language']) AS answer;
```

24 人。三个中心成员是 Otto Becker、Kenji Matsudaira、Guillermo Irigoyen，和 9.8 节核对过的度数最高的三个人一致。共同点一项，模型说这几个属性上看不出共同点（LDBC 的这些属性是随机生成的）。

## 10. 用模型建知识图谱（`kg.lbdb`、`kg_edges.lbdb`）

从空库开始，让模型列出印第安纳州的研究型大学、它们的计算机教授、教授的博士生和学生现在的公司，建成一张图。这是之前演示过的例子，用来测试 `llm_generate`、`UNWIND` + `MERGE`、`SET` 和 `llm()` 写进 `WITH`。模型的知识可能不准（人名、师生关系、公司都可能编出来），所以这里只看机制，不看事实。本章用新建的库，保持默认设置。

### 10.1 建表

```bash
lbug ~/lbug_data/guide/kg.lbdb
```

```cypher
CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};
CREATE NODE TABLE University(name STRING PRIMARY KEY, city STRING);
CREATE NODE TABLE Professor(name STRING PRIMARY KEY, field STRING);
CREATE NODE TABLE Student(name STRING PRIMARY KEY);
CREATE NODE TABLE Company(name STRING PRIMARY KEY);
CREATE REL TABLE FACULTY_AT(FROM Professor TO University);
CREATE REL TABLE ADVISED(FROM Professor TO Student);
CREATE REL TABLE WORKS_AT(FROM Student TO Company);
```

### 10.2 生成大学（`llm_generate` + `CREATE`）

Gemini，1 次调用。

```cypher
CALL llm_generate('gemini', 'List 3 universities in Indiana, USA that are classified as R1 (very high research activity): {name STRING} and {city STRING}') WITH name, city CREATE (:University {name: name, city: city});
MATCH (u:University) RETURN u.name, u.city;
```

这次是 Indiana University Bloomington、Purdue University、University of Notre Dame。

### 10.3 教授和研究方向（`UNWIND` + `MERGE`，join 之后的 `SET`）

Gemini，2 次调用：每所大学列两位教授（1 次），再给 6 位教授写研究方向（1 次）。`SET` 的 prompt 读 join 两边的变量，仍然整批调用。

```cypher
MATCH (u:University) UNWIND llm('gemini', 'List 2 well-known computer science professors currently on the faculty of {{u.name}}. Give full names: {names STRING[]}') AS pname MERGE (p:Professor {name: pname}) MERGE (p)-[:FACULTY_AT]->(u);
MATCH (p:Professor)-[:FACULTY_AT]->(u:University) SET p.field = llm('gemini', 'What is the main research area of {{p.name}}, a computer science professor at {{u.name}}? Answer in a few words: {field STRING}');
MATCH (p:Professor)-[:FACULTY_AT]->(u:University) RETURN u.name, p.name, p.field ORDER BY u.name, p.name;
```

### 10.4 博士生（`llm()` 写进 `WITH`）

Gemini，1 次调用。每位教授至多两个博士生：

```cypher
MATCH (p:Professor)-[:FACULTY_AT]->(u:University) WITH p, llm('gemini', 'List up to 2 people who completed their PhD under the supervision of {{p.name}} at {{u.name}}. Give full names, and return an empty list if you are not sure: {names STRING[]}') AS names UNWIND names AS sname MERGE (s:Student {name: sname}) MERGE (p)-[:ADVISED]->(s);
MATCH (p:Professor)-[:ADVISED]->(s:Student) RETURN p.name, s.name ORDER BY p.name, s.name;
```

### 10.5 学生现在的公司

Gemini，1 次调用。

```cypher
MATCH (p:Professor)-[:ADVISED]->(s:Student) WITH s, llm('gemini', '{{s.name}} completed a PhD under {{p.name}}. Which company does {{s.name}} work for now? Return the company name, or an empty string if the person works in academia or you are not sure: {company STRING}') AS c WHERE c <> '' MERGE (co:Company {name: c}) MERGE (s)-[:WORKS_AT]->(co);
MATCH (u:University)<-[:FACULTY_AT]-(p:Professor)-[:ADVISED]->(s:Student) OPTIONAL MATCH (s)-[:WORKS_AT]->(c:Company) RETURN u.name, p.name, s.name, c.name ORDER BY u.name, p.name, s.name;
MATCH (n) RETURN label(n) AS node_type, count(*) AS n ORDER BY node_type;
MATCH ()-[r]->() RETURN label(r) AS edge_type, count(*) AS n ORDER BY edge_type;
```

10.2–10.5 这次的结果：3 所大学，6 位教授，10 个学生，9 家公司；边 ADVISED 10、FACULTY_AT 6、WORKS_AT 9。共 5 次调用。

### 10.6 联网核对（`:online`）

可选，12 次调用，按次另外收费。`:online` 让模型先搜索网页再回答。

```cypher
CREATE MACRO gemini_web() AS {model: 'google/gemini-2.5-flash:online', temperature: 0, batch_size: 1};
MATCH (p:Professor)-[:FACULTY_AT]->(u:University) RETURN p.name, u.name, llm('gemini_web', 'Is {{p.name}} currently a faculty member at {{u.name}}? {answer BOOLEAN}') AS still_there ORDER BY p.name;
MATCH (p:Professor)-[:FACULTY_AT]->(u:University) RETURN p.name, llm('gemini_web', 'List up to 2 people who completed their PhD under the supervision of {{p.name}} at {{u.name}}. Give full names, and return an empty list if you are not sure: {names STRING[]}') AS students ORDER BY p.name;
```

联网后列出的学生和 10.4 节不同，可以拿来对比模型凭记忆回答的可靠程度。

### 10.7 电影分级（同一个库）

Gemini，2 次调用。

```cypher
CREATE NODE TABLE Movie(title STRING PRIMARY KEY);
CREATE NODE TABLE Rating(label STRING PRIMARY KEY, description STRING);
CREATE REL TABLE RATED(FROM Movie TO Rating);
UNWIND ['Titanic', 'Toy Story', 'The Dark Knight', 'Pulp Fiction', 'Frozen'] AS t CREATE (:Movie {title: t});
CALL llm_generate('gemini', 'list US maturity ratings for films (MPAA): {label STRING} and {description STRING}') WITH label, description CREATE (:Rating {label: label, description: description});
MATCH (g:Rating) WITH collect(g.label) AS labels MATCH (m:Movie) WITH m, llm('gemini', 'Which of these MPAA ratings {{labels}} does the movie {{m.title}} have? Answer with exactly one of them: {rating STRING}') AS r MATCH (g:Rating {label: r}) MERGE (m)-[:RATED]->(g);
MATCH (m:Movie) OPTIONAL MATCH (m)-[:RATED]->(g:Rating) RETURN m.title, g.label ORDER BY m.title;
```

### 10.8 两种建边方式的对比（`kg_edges.lbdb`）

Gemini，6 次调用。先从 SemanticMovies 导出 9 部电影的剧情，再在新库里让模型给电影分级。"选一个"每部电影问一次，"逐对判断"每个（电影, 分级）问一次。

```bash
printf "COPY (MATCH (m:Movie) WHERE m.id IN [1682149, 2438174, 1749793, 1761343, 1682150, 2469355, 1961288, 2360583, 1703394] RETURN m.id AS id, m.title AS title, m.plot AS plot ORDER BY m.id) TO '$HOME/lbug_data/guide/movies_with_plot.csv' (header=true);\n" \
    | lbug ~/lbug_data/semantic_movies.lbdb -b -r
lbug ~/lbug_data/guide/kg_edges.lbdb
```

```cypher
CREATE MACRO gemini() AS {model: 'google/gemini-2.5-flash', temperature: 0};
CREATE NODE TABLE Movie(id INT64 PRIMARY KEY, title STRING, plot STRING);
CREATE NODE TABLE Rating(label STRING PRIMARY KEY, description STRING);
CREATE REL TABLE RATED(FROM Movie TO Rating);
CREATE REL TABLE FITS(FROM Movie TO Rating);
COPY Movie FROM '/Users/zachiu11/lbug_data/guide/movies_with_plot.csv' (header=true);
CALL llm_generate('gemini', 'list US maturity ratings for films (MPAA): {label STRING} and {description STRING}') WITH label, description CREATE (:Rating {label: label, description: description});
// 选一个：每部电影一次（1 次调用，9 个输入）
MATCH (g:Rating) WITH collect(g.label + ': ' + g.description) AS ratings MATCH (m:Movie) WITH m, llm('gemini', 'Film ratings: {{ratings}}. Read the plot below and pick the rating this film most likely has. Plot: {{m.plot}}. Answer with the label only, exactly as written before the colon: {rating STRING}') AS r MATCH (g:Rating {label: r}) MERGE (m)-[:RATED]->(g);
// 逐对判断：每个（电影, 分级）一次（4 次调用，45 个输入）
MATCH (m:Movie), (g:Rating) WHERE llm('gemini', 'Plot of a film: {{m.plot}}. The rating {{g.label}} means: {{g.description}}. Would this film most likely get this rating? {yes BOOLEAN}') MERGE (m)-[:FITS]->(g);
MATCH (m:Movie) OPTIONAL MATCH (m)-[:RATED]->(a:Rating) OPTIONAL MATCH (m)-[:FITS]->(b:Rating) RETURN m.id, m.title, a.label AS rated_choose_one, collect(b.label) AS fits_pairwise ORDER BY m.title, m.id;
```

`COPY ... FROM` 的路径要写成绝对路径（Cypher 字符串里的 `~` 不会展开），换成你自己的主目录。这次的结果：每部电影一条 RATED 边，例如 Up 是 PG、The Dark Knight 是 PG-13；FITS 边 27 条，一部电影常常"适合"好几个分级（Titanic 是 R 和 NC-17）。逐对判断时模型看不到其他分级，所以结果和"选一个"不一致。

## 11. 评估脚本

`scripts/llm/` 下的脚本把上面的很多查询组合成可重复的实验，记录调用次数、时间和准确率。都需要 `OPENROUTER_API_KEY`（`sim_llm_server.py` 和只用 mock 的部分除外），用 `--help` 看参数。

| 脚本 | 做什么 | 数据 | 规模 | 文档 |
|---|---|---|---|---|
| `eval_semantic_movies.py` | 影评情感分类的准确率、F1 | SemanticMovies | `--limit 200` 约 12 次调用 | [llm_m1_reproduction.md](llm_m1_reproduction.md) |
| `eval_m2f.py` | S1–S14（电影）、L1–L10（LDBC）在 M1、`pushdown`、`pullup`、`cost` 等配置下的用量和准确率 | SemanticMovies、LDBC | 按查询和配置选择 | [llm_m2f_evaluation.md](llm_m2f_evaluation.md) |
| `eval_vangogh.py` | 梵高航线：查询里直接调用模型 vs 先物化 | OpenFlights | 直接调用约 450 次 | [llm_m2f_evaluation.md](llm_m2f_evaluation.md) |
| `batch_context_experiment.py` | 同一批里的其他行对模型回答的影响 | 电影、机场 | | [llm_batch_context_experiment.md](llm_batch_context_experiment.md) |
| `eval_m3.py` | M3 的六个查询，每项优化单独关掉对比 | 全部 | 约 30 分钟、1.6 万次调用 | [llm_m3_evaluation.md](llm_m3_evaluation.md) |
| `eval_m3_rewrites.py` | 规划时改写，开和关 | OpenFlights | | [llm_m3_changes.md](llm_m3_changes.md) |
| `eval_m3_selectivity.py` | 选择率估计，开和关 | 电影、OpenFlights | | [llm_m3_changes.md](llm_m3_changes.md) |
| `eval_m3_answer_store.py` | 保存答案的效果 | 电影 | | [llm_m3_changes.md](llm_m3_changes.md) |
| `eval_m5_batching.py` | UNWIND 和 SET 的攒批 | 电影、OpenFlights | | [llm_m5_changes.md](llm_m5_changes.md) |
| `eval_m5_retry.py` | 漏行重试 | OpenFlights | | [llm_m5_changes.md](llm_m5_changes.md) |
| `eval_m5_cost.py` | M5 第二期的代价模型，和之前的程序对比 | 电影、OpenFlights | | [llm_m5_changes.md](llm_m5_changes.md) |
| `eval_m5_paths.py` | 最短路径的按需判断、`{{e, INC}}` | OpenFlights | | [llm_m5_changes.md](llm_m5_changes.md) |
| `eval_m5.py` | M5 整体评估：M5 之前和之后的程序在 15 个查询上交替运行 | 全部 | 约 25 分钟、1.1 万次调用 | [llm_m5_evaluation.md](llm_m5_evaluation.md) |
| `eval_g1.py` | 朋友圈的拓扑问题：子图、点列表加边列表、只有点三种输入，和图算出的答案对比 | LDBC | 默认约 1 分钟、约 290 次调用；`--batch-size 1` 时每个问题、每种输入 384 次 | [llm_g1_changes.md](llm_g1_changes.md) |
| `eval_g2.py` | 先判断还是先遍历：在合成图上改变通过率、扇出、路径长度和终点数，比较几种强制的计划和规划器自己的选择 | 自己生成的合成图，模拟服务回答 | 完整网格 336 组参数，约一个半小时，不花钱 | [llm_g2_changes.md](llm_g2_changes.md) |

两个辅助工具：

- `planner_log_proxy.py`：转发请求到 OpenRouter，并记录规划时的改写问题和回答。启动后在 lbug 里 `CALL llm_base_url='http://127.0.0.1:18111/v1';`。
- `sim_llm_server.py`：模拟一个 OpenAI 兼容的服务，回答只取决于输入的哈希，可以设延迟和通过率，用来测时间和攒批，不花钱。`--request-log` 会记下每个请求里的行，可以看出引擎是怎么打包的。几个常用参数：
  - `--latency`：每次调用固定等待的秒数；
  - `--latency-per-1k-tokens`：每 1,000 个 prompt token 再等待的秒数，用来模拟长输入更慢；
  - `--pass-percent`：布尔输出为真的比例（可以是小数）。prompt 里写 `pass=S%` 时按 S 回答，同一个服务就能同时回答不同通过率的谓词。

## 12. 常见问题

**第二次运行同一条查询，调用次数是 0。** 答案保存下来了（7.17 节）。测量时先 `CALL llm_persistent_cache=false;`，或者用 `CALL llm_clear_answers() RETURN *;` 清掉。

**`this query needs more than llm_max_calls=... model calls`。** 调大上限：`CALL llm_max_calls=10000;`。这个检查在调用模型之前进行，报错时没有花钱。

**HTTP 429。** 提供方限流。Ladybug 会自动退避重试 3 次；仍然失败时，把并发调小（`CALL llm_threads=16;`），过一两分钟再跑。

**`Could not set lock on file`。** 这个库已经被另一个进程读写打开，先在另一个窗口里 `:quit`。

**结果和本文不一样。** 模型的回答本来就会变，同一个模型名后面的模型也可能被提供方换掉（[llm_m5_evaluation.md](llm_m5_evaluation.md) 第 6 节）。用 `'mock'` 的查询结果是固定的，可以用来判断引擎本身有没有变化。

**模型的答案明显错了**（例如把挪威的机场判成在冰岛）。一批里的其他行会影响模型的回答，见 [llm_batch_context_experiment.md](llm_batch_context_experiment.md)。`CALL llm_batch_size=1;` 可以排除这个影响，但调用次数会成倍增加。

**prompt 里有撇号时报语法错误。** prompt 是单引号字符串，换个说法避开撇号。

**`EXPLAIN` 也花了钱。** 规划前的抽样和规划时的改写提问发生在规划阶段，`EXPLAIN` 也会做。可以先 `CALL semantic_selectivity_samples=0;`，以及关掉两种改写。

**想看发给模型的到底是什么。** 把模型换成 `'mock:echo'`（4.8 节）；或者启动 `sim_llm_server.py --request-log ...`，再 `CALL llm_base_url='http://127.0.0.1:<端口>/v1';`。

**改了 C++ 代码之后。** `cmake --build build/release -j 10` 增量编译，然后重开 shell。正在跑的实验会用到 `build/release` 下的程序时，不要在实验进行中编译。

## 13. 清理

本文用到的新文件都在 `~/lbug_data/guide/` 下，评估用的库在 `~/lbug_data/` 和 `~/lbug_data/m2f/` 下。先在 shell 里 `:quit`，再删除：

```bash
rm -r ~/lbug_data/guide                  # 本文的小例子、知识图谱、SET 用的副本
find ~/lbug_data ~/lbug_data/m2f -maxdepth 1 -name '*.llm_answers' -delete   # 保存的模型回答（不影响数据）
```

SemanticMovies、OpenFlights 和 LDBC 的库也被评估脚本使用，没有必要不要删除；需要时按 7.1、8.1、9.1 节重新生成。只想清掉库里的宏：`DROP MACRO gemini;`。
