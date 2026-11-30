# M1 语义算子：测试与复现步骤

本文记录如何验证 LadybugDB 上 M1（函数层的 LLM 语义算子）的效果，包括命令、预期输出，以及 2026-09-29 的实测结果。
功能说明见同目录的 [llm_semantic_operators.md](llm_semantic_operators.md)。

## 代码版本

| 项 | 值 |
|---|---|
| 仓库 | 私有仓库 [zacharyzhijun/francis](https://github.com/zacharyzhijun/francis)（2026-10-10 由 semladybug 改名），本地在 `~/Desktop/iPDb`，分支 `main` |
| 目录结构 | `ipdb/`：iPDb 原仓库文件；`ladybug/`：LadybugDB 源码 + M1 改动；`explorer/`：Ladybug Explorer 网页界面 |
| LadybugDB 基线 | https://github.com/LadybugDB/ladybug 的提交 `d7225cea5`（版本 0.21.0） |
| M1 改动状态 | 已随 `Initial import` 提交推送到 francis 的 `main` |
| 模型 | OpenRouter 上的 `google/gemini-2.5-flash` |
| 数据 | `ipdb/` 目录里 iPDb 论文用的 SemanticMovies：`~/Desktop/iPDb/ipdb/benchmark/semantic_benchmark/data` |

M1 的改动包括：新增 `src/function/llm/`、`src/include/function/llm/`、`test/test_files/function/llm.test`、`scripts/llm/`、`docs/llm_*.md`，以及修改 8 个核心文件（函数注册、`ScalarFunction::isExpensive`、常量折叠、5 个 `llm_*` 设置项）。以上路径都相对于 `ladybug/`，完整清单见 [llm_m1_changes.md](llm_m1_changes.md)。

## 准备工作（只需做一次）

### 1. API key

在 `~/.zshrc` 里加一行，然后**新开一个终端**：
```bash
export OPENROUTER_API_KEY=sk-or-...
```
Ladybug 从环境变量 `OPENROUTER_API_KEY`（或 `LLM_API_KEY`）读 key，不会写进计划或数据库。建议在 OpenRouter 上给这个 key 设额度上限。

### 2. 编译

编译需要 CMake、Ninja（`brew install ninja`）和 OpenSSL 3（`brew install openssl@3`）。第一次完整编译大约 6 分钟（10 核 Mac），之后只改少量文件时是增量编译。

```bash
cd ~/Desktop/iPDb/ladybug
make test-build-release EXTRA_CMAKE_FLAGS="-DBUILD_SHELL=TRUE"
```

编译产物：
- 命令行 shell：`build/release/tools/shell/lbug`
- e2e 测试程序：`build/release/test/runner/e2e_test`

只改了源文件时，可以只做增量编译：
```bash
cmake --build build/release --config Release -j 10
```

## 第 0 步：检查环境

```bash
cd ~/Desktop/iPDb/ladybug
git -C ~/Desktop/iPDb branch --show-current   # main（francis 仓库）
echo ${OPENROUTER_API_KEY:+key已设置}      # key已设置
ls build/release/tools/shell/lbug
mkdir -p ~/lbug_data                      # 数据库放在仓库外面
```

## 第 1 步：自动测试（免费）

测试只用离线的 `mock` 模型，不需要网络和 key。
```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="function~llm.*"
```
**预期输出**：`[  PASSED  ] 1 test.`

测试内容：语义选择、STRUCT 输出和字段访问、LIST + UNWIND、`llm_agg`、`llm_generate`、NULL 处理、去重和分批计数、宏模型配置、调用上限，以及参数检查。

mock 模型的规则：
- BOOLEAN：输入里含有负面词（bad、awful、boring、worst 等）就为真；
- STRING：输入的第一个词（`llm_agg` 返回 `<n> values`）；
- INT64：输入的字节长度；
- LIST<STRING>：输入转小写后的所有词。

## 第 2 步：小例子体验四种语义算子（约 3 次调用）

```bash
build/release/tools/shell/lbug ~/lbug_data/demo.lbdb
```
在 `lbug>` 提示符后粘贴。每条语句以 `;` 结尾，可以一次粘贴多条：
```cypher
CREATE NODE TABLE Review(id INT64 PRIMARY KEY, text STRING);
CREATE (:Review {id: 1, text: 'An absolute masterpiece, I loved every minute.'}),
       (:Review {id: 2, text: 'Dull, predictable and far too long.'}),
       (:Review {id: 3, text: 'An absolute masterpiece, I loved every minute.'});

// 语义选择（布尔输出）
MATCH (r:Review) RETURN r.id, llm('google/gemini-2.5-flash', 'is the sentiment of {{r.text}} {negative BOOLEAN}') AS negative;

// 多个输出：结果是 STRUCT
MATCH (r:Review) RETURN r.id, llm('google/gemini-2.5-flash', 'extract the {tone STRING} (one word) and a {score INT64} from 1 to 10 of {{r.text}}') AS info;

// 让 LLM 生成一张表
CALL llm_generate('google/gemini-2.5-flash', 'list three US film maturity ratings as {label STRING} with a short {description STRING}') RETURN *;

// 统计：读一次就清零
CALL llm_usage() RETURN *;
```

**预期输出**（2026-09-29 实测）：

| 查询 | 结果 |
|---|---|
| 语义选择 | 1 → False，2 → True，3 → False |
| STRUCT 输出 | `{tone: positive, score: 10}`、`{tone: negative, score: 2}`、`{tone: positive, score: 10}` |
| 生成表 | G、PG、PG-13 三行，每行带描述 |
| `llm_usage` | `calls=3, input_rows=6, llm_rows=4, cache_hits=2, failed_rows=0` |

`llm_rows=4` 是因为第 1、3 条文本相同，每个查询里只送一次，这就是去重的效果。

输入 `:quit` 退出。

## 第 3 步：导入 SemanticMovies（约 15 秒）

```bash
python3 scripts/llm/load_semantic_movies.py \
  --source ../ipdb/benchmark/semantic_benchmark/data \
  --out ~/lbug_data/semantic_movies \
  --lbug build/release/tools/shell/lbug \
  --db ~/lbug_data/semantic_movies.lbdb
```
**预期输出**：
```
movies=4999 people=178472 worked_on_edges=279903 reviews=91258
wrote CSVs and load.cypher to .../semantic_movies
loaded into .../semantic_movies.lbdb
```

图的 schema 如下。带 `_gt` 的列是标准答案，只用于评估，**不要**写进 prompt：
```
Movie(id, title, runtime, plot, genre_gt, lang_gt)
Person(id, name, gender)
Review(id, text, critic, top_critic, created_on, sentiment_gt)   -- 35,921 NEGATIVE / 55,337 POSITIVE
(Person)-[:WORKED_ON {role, note}]->(Movie)   MANY_MANY
(Review)-[:REVIEWS]->(Movie)                 MANY_ONE
```

需要重建数据库时，删掉 `~/lbug_data/semantic_movies.lbdb`（以及同名的 `.wal` 文件，如果有）后重新运行这一步。

## 第 4 步：在真实数据上查询（约 3 次调用）

```bash
build/release/tools/shell/lbug ~/lbug_data/semantic_movies.lbdb
```
```cypher
// 4a. Titanic 的评论：模型判断和 sentiment_gt 对比
MATCH (m:Movie) WHERE m.title = 'Titanic'
MATCH (r:Review)-[:REVIEWS]->(m)
WITH r ORDER BY r.id LIMIT 100
RETURN r.sentiment_gt AS truth,
       llm('google/gemini-2.5-flash', 'is the sentiment of the movie review {{r.text}} {negative BOOLEAN}') AS negative,
       substring(r.text, 1, 50) AS text;
CALL llm_usage() RETURN calls, input_rows, llm_rows;

// 4b. 从剧情抽取类型，和 genre_gt 对比
MATCH (m:Movie) WHERE m.plot IS NOT NULL
WITH m ORDER BY m.id LIMIT 5
RETURN m.title, m.genre_gt, llm('google/gemini-2.5-flash', 'what is the main {genre STRING} (one word) of the movie with plot {{m.plot}}') AS genre;

// 4c. 语义聚合：把一部电影的所有评论总结成一句话
MATCH (m:Movie)<-[:REVIEWS]-(r:Review) WHERE m.title = 'Titanic'
RETURN m.title, count(r) AS reviews, llm_agg(r.text, 'google/gemini-2.5-flash', 'summarize in one sentence what the critics think: {summary STRING}') AS summary;
```

**预期输出**（2026-09-29 实测）：
- **4a**：12 行。其中 3 条评论没有文本，模型结果为空（NULL，不会发送给模型）。其余 9 条的判断与 truth 一致。统计为 `calls=1, input_rows=9, llm_rows=9`。
- **4b**：

  | m.title | m.genre_gt | genre |
  |---|---|---|
  | 'Neath Canadian Skies | Western | Western |
  | -30- | Drama | Drama |
  | ...All the Marbles | Comedy | Comedy |
  | ...Around | Drama | Drama |
  | 06/05 | Mystery & thriller, Drama | Thriller |

- **4c**：`Titanic | 12 | Critics generally praise the film for its character-driven storytelling, ...`，调用 1 次。

先别退出，接着做第 5 步。

## 第 5 步：观察 M1 的"永远下推"（免费，必须用 mock）

> ⚠️ 这一步**只能用 `'mock'`**。关掉 semi-mask 后，换成真实模型会产生 5,000 多次调用。

```cypher
CALL llm_max_calls=100000;

// 5a. 关掉 semi-mask：LLM 谓词作用在 Review 的全表扫描上
CALL enable_semi_mask=false;
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
CALL llm_usage() RETURN calls, input_rows;

// 5b. 打开 semi-mask（默认值）
CALL enable_semi_mask=true;
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
CALL llm_usage() RETURN calls, input_rows;

// 5c. 查看物理计划
EXPLAIN MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' AND llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN count(*);
```

**预期输出**（2026-09-29 实测）：

| | calls | input_rows |
|---|---|---|
| 5a 关掉 semi-mask | 5,248 | 83,706 |
| 5b 打开 semi-mask | 1 | 9 |

5c 的计划里，`FILTER[1]` 的 `_LLM_CALL(...)` 直接贴在 Review 的 `SCAN_NODE_TABLE[0]` 上；右侧的 `SEMI_MASKER[7]` 把 Titanic 能到达的评论 id 传给这个扫描。

**解读**：M1 里，只引用一个节点变量的 LLM 谓词总是放在该节点的扫描上，也就是"永远下推"（`src/planner/plan/plan_join_order.cpp:383-385`）。这个查询之所以便宜，全靠 hash join 的 SIP semi-mask，而 semi-mask 用不用是按代价决定的，并不知道 LLM 很贵（`src/planner/plan/append_join.cpp:41`：probe 侧超过 build 侧 5 倍时禁用）。M2 要让规划器自己考虑 LLM 的代价。

> **更新（2026-09-30，M2c）**：M2c 之后 `semantic_placement` 的默认值是 `cost`，规划器会自己考虑 LLM 的代价。5a 关掉 semi-mask 时，谓词被自动放到 join 之后，结果变成 `calls=1, input_rows=9`；5b 不变。要复现上面 M1 的结果，先运行 `CALL semantic_placement='pushdown';`。详见 [llm_m2_changes.md](llm_m2_changes.md)。

## 第 6 步：观察 flat 输入的问题（免费）

```cypher
// 6a. LLM 在 join 之后的 RETURN 里计算：输入是 flat 的，每次调用只有 1 行
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' RETURN r.id, llm('mock', 'is {{r.text}} {negative BOOLEAN}');
CALL llm_usage() RETURN calls, input_rows;

// 6b. 中间加 WITH ... ORDER BY ... LIMIT，先把结果攒起来再算
MATCH (m:Movie) WHERE m.title = 'Titanic' MATCH (r:Review)-[:REVIEWS]->(m) WITH r ORDER BY r.id LIMIT 100 RETURN r.id, llm('mock', 'is {{r.text}} {negative BOOLEAN}');
CALL llm_usage() RETURN calls, input_rows;
```

**预期输出**：6a 为 `calls=9, input_rows=9`（9 行调用 9 次）；6b 为 `calls=1, input_rows=9`。

**解读**：`llm()` 的批处理发生在一个向量内部（最多 2048 行）。join 之后输入常常是 flat 的，一个向量里只有 1 行，就没法打包。

> **更新（2026-09-30，M2b）**：这个问题已由 `semantic_batching`（默认开启）解决：6a 现在也是 `calls=1, input_rows=9`。运行 `CALL semantic_batching=false;` 可以复现上面 M1 的结果。详见 [llm_m2_changes.md](llm_m2_changes.md)。

输入 `:quit` 退出。

## 第 7 步：准确率评估（约 12 次调用）

```bash
python3 scripts/llm/eval_semantic_movies.py \
  --lbug build/release/tools/shell/lbug \
  --db ~/lbug_data/semantic_movies.lbdb --limit 200
```

**实测结果**（2026-09-29，`google/gemini-2.5-flash`，按 `Review.id` 取前 200 条）：
```
model=google/gemini-2.5-flash reviews=200 batch_size=16 threads=16
accuracy=0.911 precision=0.744 recall=0.842 f1(negative)=0.790 unanswered=8
confusion: tp=32 fp=11 tn=143 fn=6
usage: calls=12 input_rows=192 llm_rows=192 cache_hits=0 failed_rows=0 prompt_tokens=8610 completion_tokens=2220
wall_time_s=1.9
```
- `unanswered=8` 是没有文本的评论，按设计不送模型，并不是模型调用失败（`failed_rows=0`）。
- 模型的回答每次会有少量差异，复现时的数字可能略有不同。
- 可调的参数：`--limit`（样本数）、`--batch-size`（每次请求的行数）、`--threads`（并发请求数）、`--model`（换模型）。

## 清除数据（可选）

上面的步骤会在 `~/lbug_data` 下生成这些文件：

| 路径 | 大小（实测） | 是什么 |
|---|---|---|
| `~/lbug_data/demo.lbdb` | 约 128K | 第 2 步的小例子数据库 |
| `~/lbug_data/semantic_movies.lbdb` | 约 42M | 第 3 步导入的电影图数据库 |
| `~/lbug_data/semantic_movies/` | 约 33M | 导入脚本生成的中间 CSV 和 `load.cypher` |

Ladybug 的一个数据库就是一个文件，所以有两种清除方式。

### 方法一：删除数据库文件（最彻底，推荐）

先在 shell 里输入 `:quit` 退出（数据库打开时文件被占用），然后：
```bash
rm ~/lbug_data/demo.lbdb
rm ~/lbug_data/semantic_movies.lbdb
rm -r ~/lbug_data/semantic_movies
rm -f ~/lbug_data/*.wal     # 上次没正常退出时会留下 .wal 文件，没有就什么也不删
ls ~/lbug_data              # 确认已经空了
```
需要时重新运行第 3 步（约 15 秒）即可生成回来；第 2 步的小数据库在重新打开 shell 时会自动新建一个空库。

### 方法二：保留数据库文件，在库里清空

进入 shell，例如 `build/release/tools/shell/lbug ~/lbug_data/semantic_movies.lbdb`。

只删数据、保留表结构：
```cypher
MATCH (n) DETACH DELETE n;      // 删除所有节点和它们的边
MATCH (n) RETURN count(*);      // 应返回 0
```

连表结构一起删。要先删关系表，再删节点表，否则会因为有关系表引用而报错：
```cypher
CALL show_tables() RETURN name, type;   // 查看有哪些表
DROP TABLE REVIEWS;
DROP TABLE WORKED_ON;
DROP TABLE Review;
DROP TABLE Person;
DROP TABLE Movie;
```
`demo.lbdb` 里只有一张表，执行 `DROP TABLE Review;` 即可。自己建过模型宏的话，用 `DROP MACRO 宏名;` 删除。

在库里删除数据后文件不一定会马上变小；要释放磁盘空间，请用方法一。

**不需要清理的**：
- 第 1 步的自动测试使用系统临时目录，跑完会自动清理。
- `build/` 是编译产物，不属于数据；删掉后需要重新编译（约 6 分钟）。

## Ladybug Explorer 网页界面（可选）

[Ladybug Explorer](https://github.com/LadybugDB/explorer) 是官方的网页界面，可以在浏览器里写 Cypher、看图结构、以图或表的形式浏览结果。

**引擎用的是我们自己编译的 Ladybug**，所以可以在网页里直接跑 `llm()`、`llm_agg()`、`llm_generate()` 和 `CALL semantic_placement=...` 等设置。explorer 服务端启动时按下面的顺序选择引擎（`explorer/src/server/utils/LbugModule.js`）：
1. 环境变量 `LBUG_NODEJS_PATH`（编译目录、入口文件或包名；设成 `@ladybugdb/core` 就强制用 npm 包）；
2. `ladybug/tools/nodejs_api/build/` 里本地编译好的 Node.js 插件；
3. npm 上官方发布的 `@ladybugdb/core`（没有 `llm()`，执行会报 `Catalog exception: function LLM does not exist.`）。

**官方 Docker 镜像打不开我们的数据库。** 镜像最新只到 `0.19.1`（引擎最高读存储版本 43；README 里提到的 `dev` 标签实际不存在），而我们编译的 Ladybug 0.21.0 写出的是存储版本 47。所以下面采用**从源码运行**的方式。

### 安装（只需一次）

需要 Node.js（实测 v24.15.0 可用，README 推荐 v20）和 npm。

**1. 编译 Ladybug 的 Node.js 插件。** `ladybug/tools/nodejs_api/` 是上游 [ladybug-nodejs](https://github.com/ladybugdb/ladybug-nodejs) 在 `313a5477` 的源码（上游 `d7225cea5` 钉住的 submodule 版本），已作为普通文件放进 francis 仓库：
```bash
cd ~/Desktop/iPDb/ladybug/tools/nodejs_api
npm install --include=dev --no-audit --no-fund   # cmake-js、node-addon-api 等编译依赖
cd ~/Desktop/iPDb/ladybug
make nodejs                                      # 在 build/release 里打开 BUILD_NODEJS 并编译；核心库已编译过时只增量编译插件
ls tools/nodejs_api/build/lbugjs.node            # 编译产物
```
`make nodejs` 会把 `BUILD_NODEJS=TRUE` 写进 `build/release` 的 CMake 缓存。之后改了 C++ 代码，照常运行 `make test-build-release` 或 `cmake --build build/release`，插件会一起重编，**然后重启 explorer** 就能用上新代码。

explorer 启动时会比较插件和 `ladybug/src` 里源码的修改时间。源码比插件新时，日志里有一行警告（`The Lbug Node.js module is older than the engine sources ...`），这时要先重新编译再启动：旧插件没有之后加进引擎的功能，用到这些功能的查询会报错，G3 之前的插件遇到 `start_node(e)` 还会让服务进程退出。G1–G4 和模式里的 `STATE` 都在引擎里，插件是新的就能在 explorer 里运行（2026-11-11 在界面里跑过幻灯片上 G3、G4 和 STATE 的查询）。

> ⚠️ 不要在 `tools/nodejs_api` 目录里用 `require("./build")` 加载插件：Node 会先匹配到同名的 `build.js`（打包脚本），它会先删掉 `build/` 目录。要写成 `require("./build/index.js")`。

**2. 安装 explorer 的依赖并编译前端。** francis 仓库里已经包含 `explorer/`，`node_modules/`、`dist/` 和示例数据集 `datasets/` 不在仓库里：
```bash
cd ~/Desktop/iPDb/explorer
npm install --no-audit --no-fund
# 编译前端（约 40 秒）
NODE_OPTIONS="--max-old-space-size=4096" npm run build
# （可选）下载 explorer 自带的示例数据集，供 Datasets 页面使用
npm run fetch-datasets
```
`vue.config.js` 里的 `sassOptions: { charset: false }` 不能去掉：去掉以后，生产构建的 CSS 开头会带一个 BOM，cssnano 会把它和 Bootstrap 的版权注释当成选择器，于是 Bootstrap 的 `:root` 变量全部失效，页面字体会变成 Times。

**引擎的语法变了以后，重新生成编辑器的解析器。** 编辑器的关键字高亮和自动补全用的是从引擎语法生成的解析器（`src/utils/CypherParser/`，已提交在仓库里）。`ladybug/src/antlr4/Cypher.g4` 或 `keywords.txt` 变了以后（例如 G3 第 4 步加了 `STATE`、`INITIAL`），重新生成并编译前端：
```bash
cd ~/Desktop/iPDb/explorer
npm run generate-grammar        # 需要 Java；从 ../ladybug 的语法生成 src/utils/CypherParser/
NODE_OPTIONS="--max-old-space-size=4096" npm run build
```
不重新生成也能执行查询（查询由引擎解析），只是新关键字不高亮、不出现在补全里。

在没有 francis 仓库、从官方源码开始搭建时，要先克隆，再把引擎从 0.19.1 升到 0.21.0。这样得到的 explorer 只用 npm 包，没有 `llm()`；要用 `llm()`，还需要按第 1 步编译插件，并用 `LBUG_NODEJS_PATH` 指向它：
```bash
git clone --depth 1 https://github.com/LadybugDB/explorer.git explorer
cd explorer
npm install @ladybugdb/core@0.21.0 @ladybugdb/wasm-core@0.21.0 --save-exact --no-audit --no-fund
NODE_OPTIONS="--max-old-space-size=4096" npm run build
```

### 启动

先生成数据库（第 3 步），并退出正在打开这个数据库的 lbug shell。`llm()` 从 explorer 服务进程的环境变量里读 key，所以要在已经设置了 `OPENROUTER_API_KEY` 的终端里启动：
```bash
cd ~/Desktop/iPDb/explorer
echo ${OPENROUTER_API_KEY:+key已设置}      # key已设置
LBUG_DIR=~/lbug_data LBUG_FILE=semantic_movies.lbdb MODE=READ_ONLY npm run serve-prod
```
**预期日志**（第一行说明用的是本地编译的引擎）：
```
info: Using Lbug Node.js module from local ladybug build: .../ladybug/tools/nodejs_api/build/index.js
info: Lbug Node.js module built at 11/10/2026, 8:06:04 PM
info: Using database file: semantic_movies.lbdb
info: Access mode: READ_ONLY
info: Version of Lbug: 0.21.0
info: Storage version of Lbug: 47
info: Deployed server started on port: 8000
```
然后在浏览器打开 http://localhost:8000。

**在几个库之间切换。** 用 `scripts/llm/build_demo_dbs.py` 生成演示目录（上手指南 3.1 节）后，以它为 `LBUG_DIR` 启动（读写模式，演示里有写入）：
```bash
LBUG_DIR=~/lbug_data/demo LBUG_FILE=semantic_movies.lbdb npm run serve-prod
```
左侧栏的 **DB** 打开 Database 对话框，File-based 下的 **Dataset** 列出 `catalog.json` 里的库，选一个再点 Apply 就切换过去，不用重启。列表来自 `LBUG_CATALOG_DIR`（默认等于 `LBUG_DIR`）里的 `catalog.json`；没有这个文件时列出目录里所有的 `.lbdb`。切换时不能有正在执行的查询。`CALL` 设的会话设置（例如 `llm_persistent_cache`）在切换后回到默认值。

可调的环境变量：
- 去掉 `MODE=READ_ONLY` 就是读写模式，可以在网页里修改数据。只读模式下 `llm()` 照常可用。
- 端口被占用时加 `PORT=8001`。
- `LBUG_BUFFER_POOL_SIZE=<字节数>` 设置内存上限。
- `LBUG_NODEJS_PATH=<目录或包名>` 换用别的引擎（见本节开头）。

在网页的查询编辑器里可以试试（第二条约 1 次 LLM 调用）：
```cypher
MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic' RETURN m, r;

MATCH (r:Review)-[:REVIEWS]->(m:Movie) WHERE m.title = 'Titanic'
RETURN r.critic, r.sentiment_gt,
       llm('google/gemini-2.5-flash', 'is the sentiment of the movie review {{r.text}} {negative BOOLEAN}') AS negative;
```
**预期结果**（2026-09-30 实测）：12 行，表格显示；评论文本为空的 3 行 `negative` 是 NULL，其余和 `sentiment_gt` 一致。

`CALL llm_usage()` 在 explorer 里统计的是服务端连接上的**累计**值（默认只有 1 个连接，网页上的每条查询都会累加），和每次重开的 lbug shell 不同。

### 关闭

**在前台运行时**：在启动它的终端里按 `Ctrl+C`。

**终端已经关掉，或者是在后台启动的**：按端口找到进程再结束它：
```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN     # 查看占用 8000 端口的进程（COMMAND 应为 node）
kill $(lsof -ti tcp:8000 -sTCP:LISTEN)
lsof -nP -iTCP:8000 -sTCP:LISTEN     # 没有输出，说明已经关闭
```
如果启动时用了其他端口，把 8000 换成对应的端口号。

### （可选）官方 Docker 镜像，以及完整删除容器

官方镜像自带示例数据集，适合单独体验 explorer，但打不开我们的数据库（见上文）。启动时加上 `--name`，之后删除更方便：
```bash
docker run -d --name lbug-explorer -p 8000:8000 --rm ghcr.io/ladybugdb/explorer:latest
```
然后打开 http://localhost:8000，在右上角的 Datasets 里加载示例数据。

**完整删除**，按顺序执行：
```bash
# 1. 停止容器；启动时用了 --rm 的话，停止后容器会被自动删除
docker stop lbug-explorer

# 2. 如果容器还在（例如启动时没加 --rm），强制删除
docker rm -f lbug-explorer

# 3. 确认没有 explorer 的容器了（包括已停止的）
docker ps -a --filter "ancestor=ghcr.io/ladybugdb/explorer"

# 4. 删除镜像，释放磁盘空间
docker rmi ghcr.io/ladybugdb/explorer:latest
docker images ghcr.io/ladybugdb/explorer    # 没有输出，说明已经删除

# 5. 不再使用 Docker 时，退出 Docker Desktop
osascript -e 'quit app "Docker"'
```
如果不记得容器名，先用 `docker ps -a --filter "ancestor=ghcr.io/ladybugdb/explorer"` 找到它的 CONTAINER ID，再执行 `docker rm -f <CONTAINER ID>`。

> ⚠️ 不要用 `docker system prune` 或 `docker container prune` 来清理：它们会删除**所有**已停止的容器，包括和本项目无关的容器（例如这台机器上的 `minikube`）。请只用上面针对 explorer 的命令。

### 完全删除 explorer

`explorer/` 现在是 francis 仓库的一部分。先按上面的方法关闭服务，然后按需要选择：

只想释放磁盘空间（约 1GB，大部分是依赖），删掉不在仓库里的依赖和编译产物即可；以后重新运行"安装"一节就能恢复：
```bash
rm -rf ~/Desktop/iPDb/explorer/node_modules ~/Desktop/iPDb/explorer/dist
```

要把 explorer 从项目里彻底去掉，用 git 删除，这样仓库里的记录也会同步：
```bash
cd ~/Desktop/iPDb
git rm -r explorer        # 之后需要提交，francis 仓库里才会删除
rm -rf explorer           # 清掉 git 不跟踪的 node_modules、dist 等残留
```
两种方式都不会影响 `~/lbug_data` 里的数据库，也不会影响 `ipdb/` 和 `ladybug/`。

## AI agent 接口：MCP server（可选）

让 Claude Code 等 AI agent 直接查询数据库并使用 `llm()`。`ladybug/tools/mcp_server/` 是上游 [mcp-server-ladybug](https://github.com/LadybugDB/mcp-server-ladybug) 在 `e8ebd42`（PyPI 0.1.3）的源码，引擎换成了我们编译的 Python 绑定 `ladybug/tools/python_api/`（上游 [ladybug-python](https://github.com/ladybugdb/ladybug-python) 在 `0176c78`，即上游 `d7225cea5` 钉住的 submodule 版本）。

相对上游的改动：
- 启动信息写到 stderr。原来写在 stdout，而 stdio 模式下 stdout 是 MCP 协议通道，客户端会报 `Failed to parse JSONRPC message`。
- 新增 `--read-only`：只读打开数据库，可以和只读模式的 explorer 同时打开同一个库。
- 新增 `--load-extensions`，默认不加载官方 json/duckdb 扩展。官方扩展按发布版编译，和我们改过的引擎不保证兼容；上游默认会自动下载到 `~/.lbdb/extension/`。
- `query` 工具的描述里加了语义算子的简介，并新增 prompt `semantic-operators-guide`（`llm()`、`llm_agg()`、`llm_generate()`、prompt 语法和控制成本的设置；里面的示例都实测过）。
- `pyproject.toml` 去掉了对 PyPI `ladybug` 的依赖，否则官方引擎会盖掉我们的编译版。

### 安装（只需一次）

**1. 编译 Python 绑定。** `make python` 默认会往 `build/release` 的缓存里写 `BUILD_SHELL=FALSE`，所以要用 `EXTRA_CMAKE_FLAGS` 覆盖回来，否则之后 `cmake --build build/release` 不会再重编 shell：
```bash
cd ~/Desktop/iPDb/ladybug
make python EXTRA_CMAKE_FLAGS="-DBUILD_SHELL=TRUE"
ls tools/python_api/build/ladybug/_lbug.cpython-312-darwin.so    # 编译产物
```
编译用的是 CMake 找到的 `python3`（本机是 anaconda 的 3.12.2），下面的虚拟环境必须用同一个大版本的 Python。之后改了 C++ 代码，照常增量编译 `build/release` 即可，Python 绑定会一起更新，重启 MCP server 后生效。

**2. 建虚拟环境并安装 MCP server**（放在仓库外的 `~/.venvs/ladybug-mcp`）：
```bash
uv venv ~/.venvs/ladybug-mcp --python /opt/homebrew/anaconda3/bin/python3
uv pip install --python ~/.venvs/ladybug-mcp/bin/python -e ~/Desktop/iPDb/ladybug/tools/mcp_server
# 用 .pth 文件把我们的编译目录加到 sys.path
echo ~/Desktop/iPDb/ladybug/tools/python_api/build > ~/.venvs/ladybug-mcp/lib/python3.12/site-packages/semladybug-local-build.pth
~/.venvs/ladybug-mcp/bin/python -c "import ladybug; print(ladybug.__file__)"
# 应输出 .../ladybug/tools/python_api/build/ladybug/__init__.py
```

**3. 注册到 Claude Code**（local 作用域：只对 `~/Desktop/iPDb` 生效，写在 `~/.claude.json`，不进仓库）。key 只写成变量引用，启动时从环境展开：
```bash
cd ~/Desktop/iPDb
claude mcp add-json ladybug --scope local '{"type":"stdio",
  "command":"'$HOME'/.venvs/ladybug-mcp/bin/mcp-server-ladybug",
  "args":["--db-path","'$HOME'/lbug_data/semantic_movies.lbdb","--read-only"],
  "env":{"OPENROUTER_API_KEY":"${OPENROUTER_API_KEY}"}}'
claude mcp get ladybug        # Status: ✔ Connected
```
新开的 Claude Code 会话里就有 `mcp__ladybug__query` 工具。需要写入数据时去掉 `--read-only`，但这时不能同时用 explorer 或 lbug shell 打开同一个库。删除：`claude mcp remove ladybug -s local`。

### 验证

```bash
cd ~/Desktop/iPDb
claude -p "Call the ladybug query tool once with: WITH 'a total waste of time' AS t RETURN llm('google/gemini-2.5-flash', 'is the sentiment of {{t}} {negative BOOLEAN}') AS negative;" \
  --allowedTools "mcp__ladybug__query" --max-turns 3 < /dev/null
```
**预期结果**：`negative` 为 `True`。2026-10-07 实测，让 Claude Code 自己完成"找评论最多的 3 部电影，再用 `llm()` 判断 Titanic 的 5 条评论"，共 7 轮，结果正确（Skyfall 389、The Dark Knight 343、Iron Man 3 331），`llm()` 共 1 次调用。

## 回归测试（可选，约 7 分钟）

```bash
ctest --test-dir build/release/test -j 8 --output-on-failure
```
2026-09-29 的结果：2,845 个测试中能运行的 1,661 个全部通过。失败的 1,182 个全部是因为 `dataset` 子模块没有拉取（报错如 `dataset/tinysnb/schema.cypher doesn't exist` / `Table person does not exist`），与 M1 无关。要运行这些测试，需要先执行 `git submodule update --init dataset`。

## 常见问题

| 现象 | 原因和处理 |
|---|---|
| `llm: no API key found for model ...` | 当前终端没有 `OPENROUTER_API_KEY`。新开一个终端，或执行 `source ~/.zshrc` |
| `llm: this query needs more than llm_max_calls=... model calls` | 触发了费用上限（默认每个 `llm` 表达式 1,000 次）。先用 `WITH … LIMIT` 缩小范围；确实需要时用 `CALL llm_max_calls=<n>;` 调高 |
| `llm: request to ... failed with HTTP 4xx: ...` | key 无效、模型 id 写错或余额不足，看报错里 API 返回的信息 |
| `Parser exception` | 语句少了结尾的 `;`，或者用了 Ladybug 不支持的语法（比如 `count{...}` 子查询） |
| 在大表上用真实模型 | 先用 mock 或 `WITH … LIMIT` 确认规模。M1 不优化谓词位置，单变量谓词会作用在整张节点表上 |

## 相关文件

| 文件 | 内容 |
|---|---|
| `src/function/llm/llm_runtime.cpp` | 去重、缓存、分批、并发、重试、HTTP 请求、mock 模型 |
| `src/function/llm/prompt_template.cpp` | 解析 `{{输入}}` 和 `{输出 类型}`、JSON 转换 |
| `src/function/llm/llm_functions.cpp` | `llm` / `llm_agg` 的改写、`_llm_call` 的 exec/select |
| `src/function/llm/llm_table_functions.cpp` | `llm_generate`、`llm_usage` |
| `test/test_files/function/llm.test` | mock 测试 |
| `scripts/llm/load_semantic_movies.py` | 导入 SemanticMovies |
| `scripts/llm/eval_semantic_movies.py` | 情感分类准确率评估 |
| `docs/llm_semantic_operators.md` | 功能说明（语法、设置项、执行方式、限制） |
