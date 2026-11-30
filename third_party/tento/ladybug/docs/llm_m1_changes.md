# LadybugDB 语义算子 M1：改动记录

本文逐个组件、逐个文件记录为了在 LadybugDB 中实现 iPDB 式 LLM 语义算子（第一阶段 M1）所做的全部改动，说明每处改动的用途，以及为什么这样改。

- 基线：LadybugDB `main` 分支，提交 `d7225cea5`（版本 0.21.0）
- 代码位置：私有仓库 zacharyzhijun/francis（本地 `~/Desktop/iPDb`）的 `ladybug/` 目录；iPDb 原仓库文件在同一仓库的 `ipdb/` 目录。M1 改动已随 `Initial import` 提交推送到 `main` 分支
- 参考：iPDB 论文（Kumarasinghe et al., arXiv:2601.16432），Marton et al. openCypher 关系代数（arXiv:1705.02844）
- 日期：2026-09-29
- **阶段编号说明（2026-09-30）**：本文写于重新编号之前。之后原来的 M2（规划层）和 M3（执行层）合并为 M2（按 M2a、M2b……编号），原 M4 改为 M3，原 M5 改为 M4；2026-10-01 又取消了这个 M4（语法和 catalog，即本文说的 M5）。本文正文保留写作时的编号；当前规划见 [llm_roadmap.md](llm_roadmap.md)，M2 的改动见 [llm_m2_changes.md](llm_m2_changes.md)。

---

## 1. 概述

### 1.1 M1 的目标

M1 是整个扩展计划（M1–M5）的第一步。目标是**不改 Cypher 语法、不改查询规划**，只在函数层实现语义算子，让下面这些查询能跑起来：

| 语义算子（iPDB 记号） | Cypher 写法 | 实现 |
|---|---|---|
| 语义选择 σˢ | `WHERE llm(model, 'is {{r.text}} {negative BOOLEAN}')` | 标量函数的 select 路径 |
| 语义投影 πˢ | `RETURN llm(model, 'extract the {genre STRING} and {year INT64} from {{m.plot}}')` | 标量函数，多输出返回 STRUCT |
| 语义 UNWIND ωˢ | `UNWIND llm(model, 'list the {themes LIST<STRING>} in {{m.plot}}') AS t` | 返回 LIST 的标量函数 |
| 语义聚合 γˢ | `RETURN d.name, llm_agg(m.plot, model, 'summarize the {style STRING}')` | 绑定时改写为 `collect()` + 标量函数 |
| 语义关系 ρˢ | `CALL llm_generate(model, 'list {label STRING} and {description STRING}')` | 表函数 |
| — | `CALL llm_usage()` | 调用次数、行数、token 统计 |

同时实现了 iPDB 论文 §5.1–5.4 的**算子内部优化**：输入去重（Tuple Input Deduplication）、多行打包（Multi-row Marshaling）和并发调用（Intra-Operator Parallelization）。另外还有结构化输出、失败逐行重试、调用次数上限这几项工程保障。

**M1 不涉及的部分**：规划层的语义谓词放置（iPDB §5.5/§5.6，属于 M2）、跨向量批处理的物理算子（M3）、语义 join 分解和基于代价的排序（M4），以及语法和 catalog（M5）。

### 1.2 改动规模

| 类别 | 文件数 | 行数 |
|---|---|---|
| 修改的核心文件 | 8 | +119 / −1 |
| 新增 C++ 源码和头文件 | 7 | 1,807 |
| 新增 CMake | 1 | 18 |
| 新增测试 | 1 | 130 |
| 新增脚本 | 2 | 255 |
| 新增文档 | 3（含本文） | — |

### 1.3 Ladybug 由哪些组件组成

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

| 组件目录 | 文件数 | 作用 | 关键文件 | M1 是否改动 |
|---|---|---|---|---|
| `antlr4` | 3 | Cypher 语法定义。生成的解析器提交在 `third_party/antlr4_cypher/` | `Cypher.g4`、`keywords.txt` | 否 |
| `parser` | 37 | 用 ANTLR 把 Cypher 文本解析成语法树，再由 Transformer 转成 `Statement` / `ParsedExpression` | `parser.cpp`、`transformer.cpp`、`transform/` | 否（`llm(...)` 按普通函数调用解析） |
| `binder` | 85 | 对照 catalog 解析变量、属性、函数和类型；把 MATCH 模式建成 QueryGraph，WHERE 按 AND 拆开；输出 `BoundStatement` | `binder.cpp`、`bind/`、`bind_expression/`、`expression_visitor.cpp` | **是**：`expression_visitor.cpp` 改一处（第 4 节）；另外 `llm()` 的改写函数在绑定阶段运行 |
| `catalog` | 17 | 模式对象：节点表、关系组（含多重性）、函数、宏、序列、类型、索引、图 | `catalog.cpp`、`catalog_entry/` | 否（新函数通过 `function_collection.cpp` 注册进 catalog；模型配置用已有的宏） |
| `planner` | 101 | 生成逻辑计划：按 query part 规划；MATCH 用动态规划枚举 join 顺序；代价模型和基数估计 | `planner.cpp`、`plan/plan_join_order.cpp`、`join_order/` | 否（M2 改） |
| `optimizer` | 24 | 按固定顺序执行约 18 个改写步骤：过滤/投影/LIMIT 下推、hash join 的 SIP semi-mask、TopK、factorization 等 | `optimizer.cpp`、`filter_push_down_optimizer.cpp`、`acc_hash_join_optimizer.cpp` | 否（M2、M4 改） |
| `processor` | 205 | `map/`：PlanMapper，把逻辑算子翻译成物理算子；`operator/`：物理算子；`processor.cpp`：按 sink 切 pipeline、多线程执行；`result/`：结果表 | `processor.cpp`、`map/plan_mapper.cpp`、`operator/` | 否（M3 改） |
| `expression_evaluator` | 13 | 在向量上计算表达式（函数、CASE、字面量、引用等），每个线程一份 | `function_evaluator.cpp` | 否（M1 的函数通过它的 exec/select 接口运行） |
| `function` | 193 | 所有内置函数：标量、聚合、改写、表函数；GDS 图算法（`gds/`）；函数注册表 | `function_collection.cpp` | **是**：新增 `llm/` 子目录（M1 主体），并修改注册表、CMake 和 `scalar_function.h`（第 3 节） |
| `graph` | 6 | GDS 和可变长路径遍历使用的图抽象 | `on_disk_graph.cpp` | 否 |
| `storage` | 143 | 节点表（按 node group 列存）、关系表（CSR，正/反向各一份）、缓冲区管理、WAL、checkpoint、统计信息、索引 | `table/`、`wal/`、`stats/`、`buffer_manager/` | 否 |
| `transaction` | 4 | 事务管理（MVCC），提交和回滚 | `transaction.cpp` | 否 |
| `main` | 19 | 对外接口和查询生命周期：`Database`、`Connection`、`ClientContext`、设置项 | `client_context.cpp`、`settings.cpp`、`db_config.cpp` | **是**：新增 5 个设置项（第 5 节） |
| `common` | 99 | 公共基础：类型和值、`ValueVector`、`DataChunk`、异常、文件系统、任务调度（`task_system/`）、序列化 | — | 否 |
| `extension` | 9 | 扩展的安装、加载和扩展点（Transformer/Binder/Planner/Mapper 钩子）。扩展源码在单独的子模块 `extension/` 里 | `extension.cpp`、`extension_installer.cpp` | 否（复用了其中查找 CA 证书的 `ExtensionUtils::getCaCertPath`） |
| `c_api` | 11 | C 语言接口 | — | 否 |

`src/` 以外还有：
- `third_party/`：ANTLR 生成的解析器，以及 M1 用到的 httplib、yyjson 等第三方代码；
- `tools/`：命令行 shell，以及各语言接口（子模块）；
- `test/`：测试，M1 新增了一个测试文件；
- `scripts/`：脚本，M1 新增了 `llm/`；
- `extension/` 和 `dataset/`：两个子模块，本地没有检出。

### 1.4 "函数层 / 规划层 / 执行层"是本文的叫法

本文和阶段规划（[llm_roadmap.md](llm_roadmap.md)）里的"函数层（M1）/ 规划层（M2）/ 执行层（M3）"，是为了概括每个阶段主要改哪一块而起的名字，**不是 Ladybug 定义的层级**。Ladybug 只有上面这些组件目录。对应关系如下：

| 本文的叫法 | 对应的 Ladybug 组件 | 说明 |
|---|---|---|
| 函数层（M1） | 主要是 `function`，加上少量 `binder` 和 `main` | Ladybug 有内置函数这个组件，但没把它叫作"层"。函数在 catalog 里注册，由 binder 绑定、由 `expression_evaluator` 执行，所以 M1 实际横跨了几个组件 |
| 规划层（M2） | `planner`（含代价模型和基数估计）+ `optimizer` | Ladybug 把两者当作前后两个独立阶段：planner 生成逻辑计划，optimizer 再改写它。本文把它们合称"规划层" |
| 执行层（M3） | `processor`（含 `map/` 里的 PlanMapper 和 `operator/` 里的物理算子）+ `expression_evaluator` | Ladybug README 的说法是 "vectorized and factorized query processor"，没有"执行层"这个名字 |

"逻辑计划"、"物理计划"、"planner / optimizer / processor"是数据库领域的通用术语，Ladybug 直接用它们给目录命名。介绍时建议这样说：**M1 改 function 组件，M2 改 planner 和 optimizer，M3 改 processor**，这样能和代码目录一一对应。

### 1.5 一条语义查询在 Ladybug 中的执行路径

以 `MATCH (r:Review) WHERE llm('google/gemini-2.5-flash', 'is {{r.text}} {negative BOOLEAN}') RETURN r.id` 为例，★ 标出本次新增或修改的代码：

```
Parser（未改）
  llm(...) 按普通函数调用解析
      │
Binder
  ExpressionBinder::bindFunctionExpression：catalog 里 LLM 是 REWRITE 函数
  ★ rewriteLlm（llm_functions.cpp）
      · 解析 prompt 模板：{{r.text}} 是输入，{negative BOOLEAN} 是输出
      · 把 {{r.text}} 当作 r.text 绑定成子表达式
      · 解析模型配置（宏或模型 id），加上 llm_* 设置项，序列化成 JSON 字面量
      · 产出 _LLM_CALL(配置JSON, prompt, r.text)
  ★ bindLlmCall：从环境变量加载 API key，建 LlmRuntime，放进 bindData
  ★ ConstantExpressionVisitor：isExpensive 的函数不做常量折叠
      │
Planner / Optimizer（未改）
  单变量谓词直接放在 SCAN_NODE_TABLE(Review) 上面（M1 基线）
      │
PlanMapper（未改）  → FILTER 算子 + FunctionExpressionEvaluator
      │
Processor（未改）
  每个线程复制一份 evaluator（bindData 里的 shared_ptr 让所有线程共享同一个 LlmRuntime）
  FILTER 对每个向量（最多 2048 行）调用一次 selectFunc
      │
★ selectLlmCall → LlmRuntime::resolve（llm_runtime.cpp）
      · 跳过 NULL 输入 → 去重 → 查缓存 → 未命中的按 llm_batch_size 分批
      · 最多 llm_threads 个请求并发 → HTTP POST /chat/completions（OpenRouter）
      · 按行 id 解析 JSON 回复 → 缺失的行逐行重试 → 写入缓存
      · 把选中的行位置写回 SelectionVector
```

---

## 2. 改动总览

| 组件 | 文件 | 类型 | 用途（一句话） |
|---|---|---|---|
| Function | `src/include/function/llm/llm_runtime.h` | 新增 | LLM 运行时的数据结构和接口 |
| Function | `src/function/llm/prompt_template.cpp` | 新增 | prompt 模板解析、类型解析、配置和 JSON 转换 |
| Function | `src/function/llm/llm_json.h` | 新增 | 模块内部的 JSON 工具函数声明 |
| Function | `src/function/llm/llm_runtime.cpp` | 新增 | 去重、缓存、分批、并发、重试、HTTP、mock 模型 |
| Function | `src/include/function/llm/llm_functions.h` | 新增 | 6 个函数的声明和模型配置解析接口 |
| Function | `src/function/llm/llm_functions.cpp` | 新增 | `llm`/`llm_agg` 的绑定期改写、`_llm_call` 的 bind/exec/select |
| Function | `src/function/llm/llm_table_functions.cpp` | 新增 | `llm_generate`、`llm_usage` 两个表函数 |
| Function | `src/function/llm/CMakeLists.txt` | 新增 | 编译目标，启用 HTTPS |
| Function | `src/function/CMakeLists.txt` | 修改 | 加入 `llm` 子目录 |
| Function | `src/function/function_collection.cpp` | 修改 | 把 6 个函数注册进内置函数表 |
| Function | `src/include/function/scalar_function.h` | 修改 | 给标量函数加 `isExpensive` 标记 |
| Binder | `src/binder/expression_visitor.cpp` | 修改 | 昂贵函数不参与常量折叠 |
| Main | `src/include/main/client_config.h` | 修改 | 5 个 LLM 配置项的默认值和字段 |
| Main | `src/include/main/settings.h` | 修改 | 5 个设置项的声明 |
| Main | `src/main/settings.cpp` | 修改 | 5 个设置项的读写和校验 |
| Main | `src/main/db_config.cpp` | 修改 | 把 5 个设置项注册到 `CALL <设置>=<值>` |
| 测试 | `test/test_files/function/llm.test` | 新增 | 端到端测试（只用 mock 模型） |
| 工具 | `scripts/llm/load_semantic_movies.py` | 新增 | 把 iPDB 的 SemanticMovies 数据集导入成图 |
| 工具 | `scripts/llm/eval_semantic_movies.py` | 新增 | 情感分类准确率和调用统计评估 |
| 文档 | `docs/llm_semantic_operators.md` | 新增 | 功能说明 |
| 文档 | `docs/llm_m1_reproduction.md` | 新增 | 测试与复现步骤 |
| 文档 | `docs/llm_m1_changes.md` | 新增 | 本文 |

---

## 3. Function 组件（`src/function/`、`src/include/function/`）

Function 组件是 Ladybug 放所有内置函数（标量、聚合、改写、表函数）的地方。M1 的主体代码都在这里，放在新的子目录 `llm/` 下。

**为什么放在核心代码而不是扩展（extension）里**：
- Ladybug 的扩展代码在一个单独的 git 子模块里（`extension/`），当前没有检出。
- 扩展只能注册函数，改不了 planner 和 optimizer（`src/optimizer/optimizer.cpp` 里的优化步骤是固定列表）。M2、M3 必须改核心代码。
- 放在核心里，M1 到 M3 的代码在一起，便于迭代。

### 3.0 先看一个例子：`WHERE llm(...)` 从头到尾怎么走

3.1–3.11 按文件列出了每处改动。文件比较多，直接看不容易抓住主线，所以这里先用一个例子，把一条带 LLM 谓词的查询从 parser 走到 processor，说明每一步经过哪个文件的哪个函数、我们的代码在哪里接进去。1.5 节是这条路径的概览，这里补上具体的中间结果。

#### 3.0.1 Ladybug 的函数怎么工作

读下面的内容前，需要知道 Ladybug 函数的三点：

1. **函数有几种类型。** 标量函数（每行一个结果，如 `upper(x)`）、聚合函数、改写函数（REWRITE，绑定时把自己**替换成另一个表达式**，如自带的 `id(n)` 会被直接换成节点的内部 ID 表达式 `n._ID`，见 `src/function/pattern/id_function.cpp`）、表函数（用 `CALL` 调用，产生一张表）。M1 用到了其中三种：改写、标量、表函数。
2. **标量函数一次处理一个向量。** 执行时引擎一次交给函数一个向量，最多 2048 行，而不是一行一行地调用。我们能把多行打包发给模型，靠的就是这一点。
3. **每个函数表达式带一份 bindData。** 绑定时生成，之后每次执行都会拿到它。我们把 LLM 运行时（缓存、计数器、模型配置）放在里面。

所有内置函数都登记在 `function_collection.cpp`，启动时由 `Catalog::registerBuiltInFunctions` 放进 catalog，binder 根据登记的类型决定走哪条绑定路径。

M1 的整体结构是**两层函数加一个运行时**：

```
用户写的：    llm('mock', 'is {{r.text}} {negative BOOLEAN}')
                │  绑定阶段：改写函数 llm 把自己换掉（rewriteLlm）
                ▼
实际执行的：  _LLM_CALL('<模型配置 JSON>', 'is {{r.text}} {negative BOOLEAN}', r.text)
                │  执行阶段：每拿到一个向量调用一次（selectLlmCall / execLlmCall）
                ▼
LlmRuntime：  跳过 NULL → 去重 → 查缓存 → 分批 → 并发请求 → 按 id 解析 → 写回结果
```

#### 3.0.2 例子

数据和 `test/test_files/function/llm.test` 一样：6 条评论，其中 3 条文本相同，1 条没有文本。为了看到分批，把批大小设成 2（测试文件用默认的 16，所以那里是 1 次请求）。

```cypher
CALL llm_batch_size=2;
MATCH (r:Review) WHERE llm('mock', 'is {{r.text}} {negative BOOLEAN}') RETURN r.id;
```

| r.id | r.text | mock 的回答 |
|---|---|---|
| 1 | Great acting and music | false |
| 2 | Awful pacing, boring plot | true |
| 3 | Great acting and music | false（复用第 1 行的答案） |
| 4 | The worst heist movie | true |
| 5 | Great acting and music | false（复用第 1 行的答案） |
| 6 | NULL | NULL（不发送） |

结果是 `r.id = 2, 4`。随后 `CALL llm_usage()` 显示 `calls=2, input_rows=5, llm_rows=3, cache_hits=2, failed_rows=0`（在我们的构建上实测）。

整条查询由 `ClientContext`（`src/main/client_context.cpp`）驱动：`parseQuery`（464）解析；`prepareNoLock`（527）里依次建 `Binder`（548）、`Planner`（559）、调用 `Optimizer::optimize`（561）；`executeNoLock`（645）里由 `PlanMapper::getPhysicalPlan`（697）生成物理计划，再交给 `QueryProcessor::execute`（718）执行。下面按这个顺序走。★ 表示我们新增的代码。

#### 3.0.3 第 1 步 Parser：只是一个普通的函数调用（未改）

| 函数 | 位置 | 做什么 |
|---|---|---|
| `Parser::parseQuery` | `src/parser/parser.cpp:21` | 运行 ANTLR4 生成的 Cypher 解析器，得到解析树 |
| `Transformer::transformMatch` | `src/parser/transform/transform_reading_clause.cpp:27` | 把 `oC_Match` 变成 `MatchClause`，WHERE 部分经 `transformWhere` 存进去 |
| `Transformer::transformFunctionInvocation` | `src/parser/transform/transform_expression.cpp:480` | 把 `oC_FunctionInvocation` 变成 `ParsedFunctionExpression` |

Parser 的输出：

```
MatchClause
  pattern: (r:Review)
  where:
    ParsedFunctionExpression "LLM"
      [0] ParsedLiteral 'mock'
      [1] ParsedLiteral 'is {{r.text}} {negative BOOLEAN}'
```

语法不需要任何改动。此时 `{{r.text}}` 只是字符串里的几个字符，还没有任何东西知道它指的是变量 `r`。

#### 3.0.4 第 2 步 Binder：改写成 `_LLM_CALL`，并创建运行时

| 函数 | 位置 | 做什么 |
|---|---|---|
| `Binder::bindMatchClause` → `bindWhereExpression` | `src/binder/bind/read/bind_match.cpp:61`、`src/binder/binder.cpp:110` | 绑定 WHERE 表达式 |
| `ExpressionBinder::bindFunctionExpression` | `src/binder/bind_expression/bind_function_expression.cpp:23` | 在 catalog 里查 `LLM`，类型是 `REWRITE_FUNCTION_ENTRY` |
| `ExpressionBinder::bindRewriteFunctionExpression` | 同文件 `:130` | 先绑定两个字面量参数，再调用该函数的 `rewriteFunc` |
| ★ `rewriteLlm` | `src/function/llm/llm_functions.cpp:143` | 见下 |
| `ExpressionBinder::bindScalarFunctionExpression` | 同文件 `:46` / `:68` | 绑定 `_LLM_CALL`，调用它的 `bindFunc` |
| ★ `bindLlmCall` | `llm_functions.cpp:194` | 见下 |

`rewriteLlm` 做三件事：

1. `LlmPromptTemplate::parse`（`prompt_template.cpp:77`）：`{{r.text}}` 是**输入**；`{negative BOOLEAN}` 是**输出**，名字 `negative`，类型 BOOL。只有一个输出，所以整个函数返回 BOOL。
2. `llm::resolveModelConfig`（`llm_functions.cpp:336`）：`'mock'` 不是宏名，直接当模型名；再读取 `llm_batch_size=2` 等设置项，序列化成一段配置 JSON。
3. `bindInputReference`（`llm_functions.cpp:93`）：把 `{{r.text}}` 构造成 `r.text` 的解析树再绑定，效果和在查询里直接写 `r.text` 一样（写错变量名会得到 binder 的正常报错）。

改写前后：

```
before  llm('mock', 'is {{r.text}} {negative BOOLEAN}')
after   _LLM_CALL('{"model":"mock","batch_size":2,...}', 'is {{r.text}} {negative BOOLEAN}', r.text)
```

接着绑定 `_LLM_CALL` 时，`bindLlmCall` 用 `LlmModelConfig::fromJson` 读回配置，用 `loadApiKey` 从环境变量读 key（key 不进入计划），再解析一次模板、检查参数个数（每个 `{{}}` 输入对应一个参数），由输出决定返回类型 BOOL，最后创建**一个** `LlmRuntime`，用 `shared_ptr` 放进 `LlmCallBindData`（`llm_functions.cpp:179`）。

绑定完成后的表达式：

```
ScalarFunctionExpression _LLM_CALL
  function : execLlmCall · selectLlmCall · isExpensive = true
  children : [配置 JSON 字面量, prompt 字面量, r.text]
  bindData : LlmCallBindData
               runtime → LlmRuntime { config, prompt, cache, 调用计数 }
```

最后，`ExpressionBinder::bindExpression`（`src/binder/expression_binder.cpp:92`）会检查新表达式能否常量折叠。这个例子有 `r.text` 输入，本来就不是常量；但如果 prompt 里没有任何 `{{}}` 输入，所有参数都是字面量，就会被折叠（在编译阶段调用模型）。`isExpensive` 标记阻止的就是这种情况，见 3.0.8 和 4.1。

#### 3.0.5 第 3–5 步 Planner、Optimizer、PlanMapper：当作普通的过滤条件（未改）

| 函数 | 位置 | 做什么 |
|---|---|---|
| `Planner::planMatchClause` | `src/planner/plan/plan_read.cpp:32` | 把 WHERE 按 AND 拆成谓词 |
| `appendFilters` → `appendFilter` | `src/planner/plan/plan_join_order.cpp:383-385`、`append_filter.cpp:15` | 谓词只用到 `r`，扫描完 Review 就立刻加一个 `LogicalFilter` |
| `CardinalityEstimator::estimateFilter` | `src/planner/join_order/cardinality_estimator.cpp:346` | 非等值谓词的选择率统一是 0.1：6 行 → 估计 1 行；LLM 调用本身没有代价 |
| （Optimizer） | `src/optimizer/` | 没有针对它的处理，过滤条件留在原位 |
| `PlanMapper::mapFilter` | `src/processor/map/map_filter.cpp:11` | `LogicalFilter` → 物理 `Filter` 算子 |
| `ExpressionMapper::getFunctionEvaluator` | `src/processor/map/expression_mapper.cpp:171` | 为 `_LLM_CALL` 建 `FunctionExpressionEvaluator`；其构造函数复制一份 function 和 bindData（`function_evaluator.cpp:17-22`） |

我们构建上的 `EXPLAIN` 输出（精简）：

```
RESULT_COLLECTOR[3]   r.id
PROJECTION[2]         r.id
FILTER[1]             _LLM_CALL({"model":"mock",...}, ...)
SCAN_NODE_TABLE[0]    Review: r.id, r.text
```

这几步 M1 都没有改。这就是 M1 的基线：后面的规划层工作（M2）要改的正是 LLM 谓词的位置和代价。

#### 3.0.6 第 6 步 Processor：一次处理一个向量

| 函数 | 位置 | 做什么 |
|---|---|---|
| `Filter::getNextTuplesInternal` | `src/processor/operator/filter.cpp:26` | 从 SCAN 拉下一个数据块（这里 6 行，最多 2048 行），调用 `expressionEvaluator->select(selVector)` |
| `FunctionExpressionEvaluator::selectInternal` | `src/expression_evaluator/function_evaluator.cpp:46` | 先计算子表达式（得到 `r.text` 向量），再调用 `function->selectFunc` |
| ★ `selectLlmCall` | `llm_functions.cpp:270` | 收集候选位置；`readRow`（`:224`）读每行输入，第 6 行 `r.text` 是 NULL，跳过；其余 5 行一次交给 `runtime.resolve()` |
| ★ `LlmRuntime::resolve` | `src/function/llm/llm_runtime.cpp:253` | 每行返回一个 BOOL（见 3.0.7） |
| ★ `selectLlmCall`（续） | `llm_functions.cpp:270` | 把回答为 true 的位置写回 SelectionVector |

```
selVector before  [0, 1, 2, 3, 4, 5]   r.id 1–6
selVector after   [1, 3]               r.id 2, 4
```

Filter 把剩下的两行交给 PROJECTION，最终输出 `r.id = 2, 4`。

如果是 `RETURN llm(...)`（投影而不是过滤），走的是 `execLlmCall`（`llm_functions.cpp:236`），用同一个运行时，只是把结果写进结果向量。

#### 3.0.7 LlmRuntime 内部：6 行进来，2 次请求出去

`resolve` 拿到 5 行（第 6 行已跳过）：

1. **去重、查缓存。** 每行的输入 JSON 拼成键（`joinKey`）。三条 "Great acting and music" 是同一个键，只需要问一次，剩 **3 个不同的文本**。缓存里还没有答案，3 个都要问。
2. **分批。** 按 `llm_batch_size=2` 分成两批：`[Great…, Awful…]` 和 `[The worst…]`。发之前 `reserveCalls(2)` 检查 `llm_max_calls` 上限。
3. **并发。** 两批用 `std::async` 同时发出（一波最多 `llm_threads` 个）。每批由 `callBatch`（`:322`）调用 `requestBatch`（`:337`）；真实模型再经 `complete`（`:503`）发 HTTP 请求。
4. **写回。** 按 id 把答案对回每一行，复用的行拷贝同一个答案，结果存进缓存。

第一批实际发出的 user 消息（system 消息说明"你是数据库查询里的数据处理函数，逐行独立处理，只回复一个 JSON 对象"）：

```
Instruction: is `r.text` `negative`

Every row provides the input field(s): `r.text`.
For every row, produce the output field(s): `negative` (boolean).

Rows:
[{"id":0,"r.text":"Great acting and music"},
{"id":1,"r.text":"Awful pacing, boring plot"}]

Reply with {"results":[{"id":<row id>, ...output fields}]} containing exactly one result per row and keeping each row's id.
```

请求里同时带上由输出字段生成的 JSON schema（`response_format: json_schema`）。模型的回复：

```json
{"results":[{"id":0,"negative":false},{"id":1,"negative":true}]}
```

mock 模型不联网，按规则直接拼出这样的回复（文本含 awful、worst 等负面词时为 true），然后走**同一套**解析代码。回复里缺了某个 id 的行，`callBatch` 会单独再问一次；还是没有答案就返回 NULL，`failed_rows` 加 1。

最终：calls=2（两批）、input_rows=5、llm_rows=3、cache_hits=5−3=2，和 3.0.2 的实测一致。

#### 3.0.8 四个"为什么"

1. **为什么用改写函数？** 普通标量函数只拿到参数的值，prompt 对它来说只是一个字符串，看不出 `{{r.text}}` 对应哪一列。改写函数在 binder 里运行，能把占位符当作查询里的 `r.text` 绑定成真正的输入列，作用域检查也由 binder 完成；planner 也因此知道这个谓词依赖 `r`。详见 3.8 的第 1 条。
2. **为什么把运行时放进 bindData？** 每个工作线程有自己的 evaluator，构造时复制 bindData（`function_evaluator.cpp:21`）。`LlmCallBindData::copy()` 复制的是同一个 `shared_ptr`，所以所有线程共用一个缓存和一个调用计数，去重和 `llm_max_calls` 上限按表达式生效，而不是按线程。详见 3.3。
3. **为什么给每行加 id？** 模型偶尔会漏掉或打乱批里的某一行。按 id 对齐只影响那一行，并单独重试；按顺序对齐的话，后面每一行的答案都会错位。详见 3.6.2。
4. **为什么要 `isExpensive`（"昂贵"）标记？** 所有参数都是常量的表达式，binder 会在编译阶段直接算出结果，把字面量放进计划。`llm('mock', 'is this good {ok BOOLEAN}')` 没有 `{{}}` 输入，看起来就是常量，不加标记的话，EXPLAIN 或预编译时就会调用模型，答案也被固化在计划里。原来的 `ConstantExpressionVisitor::visitFunction` 只按名字跳过了 `nextval`、`rand`、`gen_random_uuid`；我们在 `ScalarFunction` 里加了一个字段 `isExpensive`（默认 false），`_LLM_CALL` 和 `_LLM_AGG_CALL` 设为 true，visitor 遇到它就不折叠。以后其他昂贵的函数（比如 embedding 调用）只要设这个标记即可。实测：`EXPLAIN RETURN llm('mock', 'is this good {ok BOOLEAN}')` 的计划里仍然是 `_LLM_CALL(...)`，之后 `CALL llm_usage()` 的 calls 是 0。详见 3.11 和 4.1。

#### 3.0.9 每个文件负责例子里的哪一步

| 文件 | 负责哪一步 | 详细说明 |
|---|---|---|
| `llm_functions.cpp` | 第 2 步的改写和绑定（`rewriteLlm`、`bindLlmCall`）；第 6 步读输入、写回结果（`selectLlmCall`、`execLlmCall`） | 3.8 |
| `prompt_template.cpp` | 第 2 步解析 `{{输入}}` 和 `{输出 类型}`；把数据库里的值转成 JSON；把模型回复转回数据库的值 | 3.4 |
| `llm_runtime.cpp` | 3.0.7 的全部：去重、缓存、分批、并发、拼请求、HTTP、按 id 解析、漏行重试、mock 模型 | 3.6 |
| `llm_runtime.h` | 上面用到的数据结构：prompt 模板、模型配置、调用统计、运行时 | 3.3 |
| `llm_functions.h` | 6 个函数的名字和 `resolveModelConfig` 的声明 | 3.7 |
| `llm_json.h` | 模块内部 JSON 工具函数的声明 | 3.5 |
| `llm_table_functions.cpp` | 不在这个例子里：`llm_generate` 和例子最后用到的 `llm_usage` | 3.9 |
| `function_collection.cpp` | 启动时把 `LLM` 登记为 REWRITE、`_LLM_CALL` 登记为 SCALAR，第 2 步才查得到 | 3.10 |
| `scalar_function.h` | `isExpensive` 字段 | 3.11 |
| 两个 `CMakeLists.txt` | 编译新目录，打开 HTTPS 支持 | 3.1、3.2 |

下面 3.1–3.11 按文件逐个说明。

### 3.1 `src/function/llm/CMakeLists.txt`（新增，18 行）

**内容**：
- 定义目标库 `lbug_llm_function`，包含 4 个 `.cpp`。
- 非 WASM 构建时调用 `find_package(OpenSSL 3)`，并为这个目标定义 `CPPHTTPLIB_OPENSSL_SUPPORT`。
- 把目标文件追加到 `ALL_OBJECT_FILES`，最终链接进 `lbug` 库。

**为什么**：
- 运行时要用 HTTPS 调用 OpenRouter。仓库里已经带了 `third_party/httplib`（cpp-httplib），核心库在非 WASM 构建时也已经链接了 OpenSSL 3（根目录 `CMakeLists.txt:518-527`），所以**没有引入新的第三方依赖**。
- 原来只有扩展安装器那个目标打开了 httplib 的 HTTPS 支持（`src/extension/CMakeLists.txt:60`），所以要给新目标单独定义这个宏。只定义在这个目标上，不影响其他代码。

### 3.2 `src/function/CMakeLists.txt`（修改，+1 行）

**改动**：加入 `add_subdirectory(llm)`。
**为什么**：让 CMake 编译新目录。按字母顺序放在 `list` 和 `map` 之间，与其他子目录的写法一致。

### 3.3 `src/include/function/llm/llm_runtime.h`（新增，131 行）

LLM 运行时的全部数据结构和接口。其他文件都依赖它。

| 结构 / 函数 | 行号 | 用途 |
|---|---|---|
| `LlmOutputField` | 21 | 一个输出字段：名字 + Ladybug 逻辑类型 |
| `LlmPromptTemplate` | 33 | 解析后的 prompt：原文、替换后的指令文本、输入列表、输出列表 |
| `LlmPromptTemplate::parse` | 40 | 解析 `{{输入}}` 和 `{输出 类型}` |
| `LlmPromptTemplate::getResultType` | 43 | 一个输出就是该类型，多个输出是 STRUCT |
| `LlmModelConfig` | 47 | 模型 id、base URL、API key、temperature、批大小、并发数、调用上限、超时 |
| `LlmModelConfig::loadApiKey` | 62 | 从环境变量读 key |
| `LlmModelConfig::toJson / fromJson` | 64–65 | 配置的序列化（**不含 API key**） |
| `LlmUsageStats` | 69 | 进程级原子计数器：calls、inputRows、llmRows、failedRows、promptTokens、completionTokens |
| `LlmTaskKind` | 80 | `ROW`（每行一个答案）/ `AGGREGATE`（每组一个答案） |
| `LlmRuntime` | 89 | 运行时：`resolve()` 按行解答，`generate()` 生成表 |
| `valueToJson` | 127 | 把 Ladybug 的 `Value` 转成 JSON 文本 |

**为什么这样设计**：
- **`LlmRuntime` 与表达式绑定，由所有线程共享。** Ladybug 的执行模型是每个工作线程复制一份 pipeline，每份 evaluator 都会调用 `bindData->copy()`（`src/expression_evaluator/function_evaluator.cpp:21`）。只要把 `LlmRuntime` 放进 `shared_ptr` 由 bindData 持有，所有线程的副本就共享同一个缓存和计数器，去重才能跨线程生效。这也是探索代码时找到的最小改动方案，不需要改执行层。
- **统计是进程级的，而且读一次就清零。** 这样 `CALL llm_usage()` 能在两条查询之间准确反映中间那条查询的调用量，便于做实验对比。
- **配置里不存 API key**，这样 key 不会出现在 EXPLAIN 的计划、表达式名字或日志里。

### 3.4 `src/function/llm/prompt_template.cpp`（新增，459 行）

| 函数 | 行号 | 用途和规则 |
|---|---|---|
| `isInputReference` | 31 | 输入占位符必须是 `变量` 或 `变量.属性`（允许多级，如 `a.b.c`） |
| `parseOutputType` | 46 | 支持 `STRING/VARCHAR/TEXT`、`BOOL/BOOLEAN`、`INT/INT64/INTEGER/BIGINT`、`DOUBLE/FLOAT/REAL/NUMBER`，以及 `LIST<T>` 或 `T[]`（不允许嵌套列表） |
| `LlmPromptTemplate::parse` | 77 | 扫描原文：`{{x}}` 记为输入（同名只记一次）；`{名字 类型}` 记为输出（重名报错）；**不符合格式的花括号保留为普通文字**；没有任何输出时默认一个 STRING 输出 `result`。占位符在指令里替换成反引号包裹的名字 |
| `getResultType` | 133 | 一个输出返回该类型；多个输出返回 `STRUCT(字段…)` |
| `LlmModelConfig::isMock` | 155 | 模型名是 `mock` 或以 `mock:` 开头时，使用离线模型 |
| `LlmModelConfig::loadApiKey` | 159 | 先读 `OPENROUTER_API_KEY`，再读 `LLM_API_KEY`；非 mock 模型找不到 key 时，在**绑定阶段**报错 |
| `toJson / fromJson` | 175 / 192 | 配置的 JSON 序列化（用 yyjson 解析） |
| `jsonQuote` | 216 | JSON 字符串转义（引号、反斜杠、控制字符） |
| `valueToJson` | 258 | 布尔和整数原样输出；浮点数非有限时加引号；LIST/ARRAY 转成数组；STRUCT 转成对象；其他类型（字符串、节点、日期等）用 `toString()` 再加引号 |
| `typeToJsonSchema / typeToPromptName` | 312 / 327 | 输出类型对应的 JSON schema 片段和 prompt 里的类型描述 |
| `jsonToValue` | 346 | 把模型回复转成目标类型，**尽量宽容**：BOOL 接受 true/false、yes/no、1/0；INT64 接受数字或字符串里的第一个整数（如 "about 42"、"$1,200"）；DOUBLE 接受数字或数字字符串；LIST 接受数组，单个值时包成一个元素的列表；转换失败返回该类型的 NULL |
| `parseModelReply` | 443 | 从回复里截取第一个 `{`/`[` 到最后一个 `}`/`]` 再解析，容忍代码块标记和前后的说明文字 |

**为什么**：
- **占位符语法沿用 iPDB 论文**（`{{输入}}`、`{输出 类型}`），便于和论文对照；类型名兼容 Cypher 和 SQL 两种习惯。
- **保留不符合格式的花括号**，这样 prompt 里可以正常写 JSON 示例之类的文字。
- **用 `valueToJson` 作为去重和缓存的键**：它对同一个值输出同一段文本，所以可以直接当作键。LIST 转成真正的 JSON 数组（而不是 `toString()`），这样 `llm_agg` 收集到的每个值边界清楚。
- **`jsonToValue` 很宽容**，因为真实模型的输出不总是严格符合类型。能解释的就解释，解释不了就返回 NULL，不让整条查询失败。

### 3.5 `src/function/llm/llm_json.h`（新增，31 行）

**内容**：模块内部 JSON 工具函数的声明（`jsonQuote`、`typeToJsonSchema`、`typeToPromptName`、`jsonToValue`、`parseModelReply`）。
**为什么**：这些函数在 `prompt_template.cpp` 里实现，被 `llm_runtime.cpp` 使用，但不需要对外公开。所以放在 `src/function/llm/` 下，而不是 `src/include/` 下。

### 3.6 `src/function/llm/llm_runtime.cpp`（新增，574 行）

整个 M1 的核心，对应 iPDB 论文 §5.1–5.4。

| 函数 | 行号 | 用途 |
|---|---|---|
| `LlmUsageStats::get` | 21 | 进程级单例 |
| `ROW_SYSTEM_MESSAGE` 等常量 | 28–36 | 最大重试次数 3；系统提示词 |
| `joinKey` | 39 | 一行所有输入的 JSON 拼成缓存键 |
| `objectSchema / arraySchema` | 61 / 76 | 生成结构化输出用的 JSON schema |
| mock 模型：`mockText`、`mockWords`、`mockIsNegative`、`mockFieldJson` | 91–181 | 离线、确定性的模型实现（规则见 3.6.4） |
| `parseEndpoint` | 188 | 把 base URL 拆成 `协议://主机:端口` 和路径前缀 |
| `extractContent` | 205 | 从 chat completions 的响应里取出回答文本，累加 token 用量；响应里有 `error` 字段时抛异常 |
| `LlmRuntime::reserveCalls` | 243 | 调用次数上限检查 |
| `LlmRuntime::resolve` | 253 | 去重 → 查缓存 → 分批 → 并发 → 写缓存 |
| `LlmRuntime::callBatch` | 322 | 发一批；批量回复里缺失或无法解析的行逐行重试 |
| `LlmRuntime::requestBatch` | 337 | 组装一批请求（真实模型或 mock），按行 id 解析回复 |
| `LlmRuntime::generate` | 436 | `llm_generate` 的一次调用和解析 |
| `LlmRuntime::complete` | 503 | HTTP 请求、重试和错误处理 |

#### 3.6.1 `resolve`：去重、缓存、分批、并发

1. 每行输入先拼成键，在锁内查缓存。命中的直接返回；没命中的按键去重，同一个键只记一次请求，同时记下它对应的所有行位置。
2. 把没命中的输入按 `llm_batch_size` 切成若干批，**先调用 `reserveCalls(批数)` 检查调用上限**，再发请求。
3. 以 `llm_threads` 为一波，用 `std::async` 并发发送各批，等这一波全部返回再发下一波。
4. 结果写回每个对应的行位置，并存入缓存。没有得到答案的行计入 `failedRows`，结果为 NULL，**不写入缓存**（下次还会重试）。

**为什么**：
- 去重直接对应 iPDB §5.1。图查询里 expand 会让同一个值重复出现很多次，去重比在 SQL 里更重要。
- 分批对应 §5.2，并发对应 §5.4。
- Ladybug 引擎本身没有任何异步机制（探索代码时确认过），所以并发只能在函数内部自己实现。
- 按"波"并发，是为了不超过 `llm_threads` 设定的同时在途请求数，也就间接控制了请求速率。

#### 3.6.2 `requestBatch` 和 `callBatch`：多行打包协议

请求内容：
- **system**：说明这是数据库查询中的数据处理函数，要逐行独立处理，只回复一个 JSON 对象。
- **user**：
  - `Instruction: <替换后的指令>`；
  - 输入字段说明（`AGGREGATE` 模式下说明 `values` 是一组值的列表）；
  - 输出字段和类型；
  - 本批所有行，格式是 `[{"id":0,"r.text":"..."}, {"id":1,...}]`；
  - 要求回复 `{"results":[{"id":..., 输出字段...}]}`，每行一个结果并保留 id。
- **response_format**：`json_schema`，strict 模式，schema 由输出字段生成。

解析回复时**按 id 对齐**；缺少 id 时退回按数组位置对齐。单输出时字段缺失算"没有答案"；多输出时只要有一个字段就算有答案，缺失的字段为 NULL。

`callBatch`：一批里没有答案的行，**逐行再请求一次**（每次也计入调用上限）。

**为什么**：
- **用 id 对齐，而不是像 iPDB 那样按顺序对齐。** 模型漏掉或打乱某一行时，按顺序对齐会让后面所有行错位，按 id 对齐只影响那一行。
- **逐行重试**对应 iPDB §5.4 里"一批失败时退回逐行执行"的做法，但只重试缺失的行，不重发整批。

#### 3.6.3 `complete`：HTTP 请求和错误处理

- 请求 `POST {base_url}/chat/completions`。请求头带 `Authorization: Bearer <key>`，以及 OpenRouter 建议的 `HTTP-Referer` 和 `X-Title`。temperature 取配置值，默认 0。
- HTTPS 证书用 `extension::ExtensionUtils::getCaCertPath()` 找（复用扩展安装器的逻辑，支持 `SSL_CERT_FILE` 等环境变量和常见路径）。
- 超时：连接 30 秒，读取为 `llm_timeout_ms`（默认 120 秒），写入 60 秒。
- 错误处理策略：

| 情况 | 处理 |
|---|---|
| HTTP 200 | 取回答，累加 token；响应体里有 `error` 字段时抛异常 |
| HTTP 400 且带了 `response_format` | 认为模型不支持结构化输出：关掉这个运行时的 schema，**不计入重试次数**再发一次（prompt 本身已经要求输出 JSON） |
| HTTP 429 或 5xx，或网络错误 | 指数退避（1 秒、2 秒、4 秒）后重试，最多 3 次，仍失败就抛异常 |
| 其他 4xx（key 无效、模型 id 写错、余额不足等） | 立即抛异常，附上 API 返回的前 300 个字符 |

**为什么**：
- 结构化输出能显著降低解析失败的概率，但不是所有模型都支持，所以做成自动降级。
- **非行级的错误（key、模型名、网络）必须让查询失败并给出明确信息。** 如果把它们也转成 NULL，用户会得到一张全是 NULL 的结果表，却不知道原因。只有行级的内容问题（某一行的回答无法解析）才返回 NULL。

#### 3.6.4 mock 模型

模型名为 `mock` 或 `mock:<任意名>` 时不走网络，直接按规则生成回复，然后走和真实模型**完全相同的解析路径**：

| 输出类型 | mock 规则 |
|---|---|
| BOOLEAN | 输入里含有负面词（bad、awful、terrible、worst、hate、crash、crashed、boring、negative、broken）时为 true |
| STRING | 输入的第一个词（小写）；`llm_agg` 返回 `<n> values` |
| INT64 | 输入的字节长度 |
| DOUBLE | 词数 + 0.5 |
| LIST<STRING> | 输入转小写后的所有词；LIST<INT64/DOUBLE> 是每个词的长度 |
| `llm_generate` | 固定生成 3 行：`字段名_1..3`、1..3、1.5..3.5 等 |

**为什么**：测试需要确定、免费、离线的结果。mock 也会生成 JSON 回复并走同一套解析代码，所以测试覆盖的是真实的协议解析逻辑，而不只是函数框架。

### 3.7 `src/include/function/llm/llm_functions.h`（新增，58 行）

**内容**：6 个函数结构体（`LlmFunction`="LLM"、`LlmAggFunction`="LLM_AGG"、`LlmCallFunction`="_LLM_CALL"、`LlmAggCallFunction`="_LLM_AGG_CALL"、`LlmGenerateFunction`="LLM_GENERATE"、`LlmUsageFunction`="LLM_USAGE"），以及 `llm::resolveModelConfig`。
**为什么**：这是 Ladybug 函数的标准写法，每个函数一个结构体，包含静态的 `name` 和 `getFunctionSet()`，供 `function_collection.cpp` 注册。`resolveModelConfig` 同时被标量函数和表函数使用，所以放在头文件里。

### 3.8 `src/function/llm/llm_functions.cpp`（新增，401 行）

| 函数 | 行号 | 用途 |
|---|---|---|
| `getStringLiteral` | 29 | 要求模型和 prompt 参数是字符串字面量 |
| `applyModelValue` | 47 | 把宏的值（字符串或 STRUCT）应用到配置上 |
| `bindInputReference` | 93 | 把 `{{a.b}}` 构造成解析树里的 `ParsedVariableExpression` / `ParsedPropertyExpression`，再用 `ExpressionBinder::bindExpression` 绑定 |
| `bindCollect` | 116 | 用已绑定的子表达式手工构造 `collect(x)` 聚合表达式 |
| `rewriteLlm` | 143 | `llm(model, prompt)` → `_LLM_CALL(配置JSON, prompt, 输入…)` |
| `rewriteLlmAgg` | 160 | `llm_agg(x, model, prompt)` → `_LLM_AGG_CALL(配置JSON, prompt, collect(x))` |
| `LlmCallBindData` | 179 | 持有 `shared_ptr<LlmRuntime>`，`copy()` 时共享同一个运行时 |
| `bindLlmCall` | 194 | 内部函数的绑定：解析配置 JSON、加载 key、解析模板、检查参数个数、创建运行时 |
| `readRow` | 224 | 读一行的输入（第 3 个参数起），任意输入为 NULL 时整行跳过 |
| `execLlmCall` | 236 | 投影路径：收集向量里被选中的行 → `resolve` → `copyFromValue` 写回结果向量 |
| `selectLlmCall` | 270 | 过滤路径：收集候选位置 → `resolve` → 把结果为 true 的位置写回 SelectionVector |
| `makeCallFunction` | 321 | 构造内部函数：参数类型 `{ANY}` 可变长、返回类型 ANY（由 bindData 决定）、`isExpensive = true` |
| `llm::resolveModelConfig` | 336 | 读 `llm_*` 设置项；有同名的零参数宏时（先按原名、再按大写名查）绑定并求值，应用到配置上 |
| 4 个 `getFunctionSet` | 372–394 | `LLM`：REWRITE `{STRING, STRING}`；`LLM_AGG`：REWRITE `{ANY, STRING, STRING}`；两个内部函数：SCALAR |

**关键设计和原因**：

1. **为什么用"改写函数 + 内部标量函数"两层，而不是直接写一个标量函数？**
   - `{{r.text}}` 写在 prompt 字符串里，普通标量函数拿不到它对应的列。Ladybug 的 REWRITE 函数在绑定阶段能拿到 `ExpressionBinder`（`src/include/function/rewrite_function.h`），可以把占位符当作查询里写的表达式来绑定，作用域检查、属性解析都由 binder 负责。
   - 改写后的 `_LLM_CALL` 以普通子表达式的形式带上这些输入，后面的 planner、mapper 和执行层完全不用知道 LLM 的存在。
   - 这样 M5 加语法糖时也只需要在 transformer 里把 `LLM m PROMPT '...'` 改写成 `llm(...)` 调用，后面的代码不用动。

2. **为什么内部函数的参数声明成可变长 `ANY`？**
   - 输入的个数和类型由 prompt 决定（可能是字符串、整数、节点、列表……）。可变长 `ANY` 能匹配任意组合（`BuiltInFunctionsUtils::matchVarLengthParameters`）。
   - bindData 里的 `paramTypes` 设成每个参数自己的类型，binder 就不会插入隐式类型转换（`bind_function_expression.cpp` 里的 `implicitCastIfNecessary` 路径）。

3. **为什么把配置序列化成第一个参数（JSON 字面量）？**
   - 宏只能在改写阶段解析，因为要用 `ExpressionBinder` 绑定宏的表达式；内部函数的 bindFunc 拿不到 binder。所以改写阶段把解析好的配置固化成字面量传下去。
   - 副作用是好的：EXPLAIN 里能直接看到每个 LLM 调用用的模型和批大小。表达式的唯一名字也会随配置变化，所以不同配置的调用不会被当成同一个表达式合并。

4. **为什么必须实现 `selectFunc`？**
   - WHERE 里的函数走 `FunctionExpressionEvaluator::selectInternal`。如果 `selectFunc` 为空，引擎会退回调用 `execFunc`，但**不传 bindData**（`src/expression_evaluator/function_evaluator.cpp:46-58`），运行时就拿不到了。
   - `selectLlmCall` 先把候选位置复制到本地数组，再往 SelectionVector 的 buffer 里压缩写回，因为传进来的 SelectionVector 可能就是输入向量 state 里的同一个对象。这和引擎自带的 `updateSelectedPos` 做法一致。
   - 输入全是 flat 时，只返回 true/false，不改 SelectionVector，与引擎约定一致。

5. **为什么 `llm_agg` 不写成真正的聚合函数？**
   - Ladybug 的聚合函数只能有一个输入向量，update/finalize 阶段拿不到 bindData，而且 finalize 一次只处理一个组、没有批处理的钩子。写成聚合函数的话，每个组都要单独调用一次 LLM，无法打包、并发或去重。
   - 改写成 `_LLM_AGG_CALL(collect(x))` 之后，引擎先用现成的 `collect` 把每组的值收集成列表，LLM 调用变成聚合结果上的标量表达式。这样多个组可以像普通行一样打包、并发、去重。
   - `bindCollect` 手工构造 `collect` 表达式，复刻 `ExpressionBinder::bindAggregateFunctionExpression` 的逻辑，因为那个接口只接受解析树，而改写函数拿到的参数已经绑定过了。

6. **NULL 语义**：任意输入为 NULL 时，这一行不发送给模型，结果为 NULL；在 WHERE 里就被过滤掉。这与 SQL/Cypher 里大多数函数"遇到 NULL 返回 NULL"的习惯一致，也避免为空输入白白花钱。

### 3.9 `src/function/llm/llm_table_functions.cpp`（新增，153 行）

| 结构 / 函数 | 行号 | 用途 |
|---|---|---|
| `LlmGenerateBindData` | 18 | 持有列定义和运行时；行数在绑定时未知，先设为 0 |
| `LlmGenerateSharedState` | 30 | 继承 `SimpleTableFuncSharedState`，保存模型生成的所有行 |
| `bindGenerate` | 37 | 读取两个字面量参数，解析模板（不允许 `{{}}` 输入），解析模型配置、加载 key，用输出字段定义结果列（支持 `YIELD` 改名） |
| `initGenerateSharedState` | 63 | **执行时**才调用 `runtime->generate()`，行数由此确定 |
| `generateTableFunc` | 69 | 按 morsel 把行写进输出向量 |
| `LlmUsageBindData / bindUsage` | 90 / 99 | 7 列 INT64：calls、input_rows、llm_rows、cache_hits、failed_rows、prompt_tokens、completion_tokens |
| `usageTableFunc` | 113 | 读取并清零计数器；`cache_hits = input_rows − llm_rows` |

**为什么**：
- **在执行时（而不是绑定时）调用模型**，这样 EXPLAIN 或预编译语句不会产生费用。Ladybug 的 `SimpleTableFunc` 默认要求绑定时就知道行数，所以我自定义了共享状态，在初始化时调用模型并确定行数。
- `llm_generate` 只接受字面量参数，因为 Ladybug 的表函数参数只能是字面量、参数或 pattern。要按行生成，用返回 LIST 的 `llm()` 加 `UNWIND` 即可。
- **`llm_usage` 读一次就清零**，便于实验：先调用一次清零，再跑查询，再调用一次读取这条查询的用量。

### 3.10 `src/function/function_collection.cpp`（修改，+6 行）

**改动**：在第 18 行加入头文件，在第 259–262 行的内置函数表里注册：
```cpp
REWRITE_FUNCTION(LlmFunction), REWRITE_FUNCTION(LlmAggFunction),
SCALAR_FUNCTION(LlmCallFunction), SCALAR_FUNCTION(LlmAggCallFunction),
TABLE_FUNCTION(LlmGenerateFunction), TABLE_FUNCTION(LlmUsageFunction),
```
**为什么**：Ladybug 启动时，`Catalog::registerBuiltInFunctions` 会读取这张表，把函数放进 catalog。注册的类型决定 binder 走哪条绑定路径（`bind_function_expression.cpp:24-44`）：`LLM` 和 `LLM_AGG` 注册成 REWRITE，在绑定时改写；两个内部函数注册成 SCALAR；另外两个注册成 TABLE，用于 `CALL`。

### 3.11 `src/include/function/scalar_function.h`（修改，+2 行）

**改动**：`ScalarFunction` 新增字段 `bool isExpensive = false;`（第 33 行），带注释。`_LLM_CALL` 和 `_LLM_AGG_CALL` 设为 true（`llm_functions.cpp:328`）。
**为什么**：
- 引擎原来没有任何"昂贵"或"易变"的概念，唯一相关的判断是 `ExpressionVisitor::isRandom`，它写死了 `rand` 和 `gen_random_uuid` 两个函数名。
- 不能把 LLM 函数加进 `isRandom`：投影规划和 FactorizationRewriter 会对"随机"表达式强制逐行执行（flatten all），批处理就完全失效了。
- 新字段目前用于禁止常量折叠（见 4.1），**M2 的规划层也会用它**来识别需要延后放置的谓词。
- 它是 `ScalarFunction` 的普通成员，`copy()` 走拷贝构造，会自动带上。

---

## 4. Binder 组件（`src/binder/`）

### 4.1 `src/binder/expression_visitor.cpp`（修改，+3 行）

**改动**：在 `ConstantExpressionVisitor::visitFunction` 里（第 313 行）加入：
```cpp
if (funcExpr.getFunction().isExpensive) {
    return false;
}
```
**用途**：带 `isExpensive` 标记的函数永远不被当作常量表达式。
**为什么**：
- 如果 `llm()` 的参数全是常量（例如 prompt 里没有 `{{}}` 输入），binder 会认为整个表达式是常量，在规划阶段就提前求值（例如 `with_clause_projection_rewriter.cpp:91`、`append_unwind.cpp:17`）。结果是在 **EXPLAIN 或预编译时就调用了模型**，产生意外费用，调用时机也不可控。
- 加了这个判断后，LLM 调用只会在执行阶段发生。

---

## 5. Main 组件（配置，`src/main/`、`src/include/main/`）

新增 5 个设置项，用法是 `CALL llm_batch_size=8;`，查询用 `CALL current_setting('llm_batch_size') RETURN *;`。

| 设置项 | 类型 | 默认值 | 含义 |
|---|---|---|---|
| `llm_base_url` | STRING | `https://openrouter.ai/api/v1` | 兼容 OpenAI 接口的服务地址 |
| `llm_batch_size` | UINT64 | 16 | 一次请求打包的行数 |
| `llm_threads` | UINT64 | 16 | 同时在途的请求数 |
| `llm_max_calls` | UINT64 | 1000 | 每个 llm 表达式在一条查询里的请求数上限（费用保护） |
| `llm_timeout_ms` | UINT64 | 120000 | 单次请求的读取超时（毫秒） |

### 5.1 `src/include/main/client_config.h`（修改，+16 行）

**改动**：`ClientConfigDefault` 新增 5 个默认值常量（第 77–82 行）；`ClientConfig` 新增 5 个字段（第 130–139 行），都带注释。
**为什么**：Ladybug 所有会话级设置都存在 `ClientConfig` 里，默认值集中放在 `ClientConfigDefault`。完全按现有写法添加。

### 5.2 `src/include/main/settings.h`（修改，+35 行）

**改动**：新增 5 个设置结构体（第 189–221 行），每个都有 `name`、`inputType`、`setContext`、`getSetting`。
**为什么**：这是 Ladybug 设置项的固定写法（参照 `ThreadsSetting`、`HomeDirectorySetting`）。

### 5.3 `src/main/settings.cpp`（修改，+53 行）

**改动**：
- 5 个设置项的 `setContext` / `getSetting` 实现。
- 新增静态辅助函数 `getPositiveUint`（第 376 行）：值为 0 时抛出 `RuntimeException("<设置名> must be at least 1.")`。
**为什么**：批大小、并发数、调用上限或超时为 0 都没有意义，会导致死循环或所有查询失败，所以在设置时就拒绝。

### 5.4 `src/main/db_config.cpp`（修改，+3 / −1 行）

**改动**：在 `options[]` 数组里注册 5 个设置项（第 30–32 行）。唯一删除的一行是原来的最后一项，它的结尾需要从 `};` 改成逗号，内容没变。
**为什么**：只有注册在这个数组里的设置项，才能被 `CALL <名>=<值>` 和 `current_setting()` 找到，`ClientContext::getCurrentSetting` 也靠它查找。

**为什么没有把 API key 做成设置项**：核心代码的设置项没有"保密"标记，`CALL llm_api_key='...'` 可能会出现在查询日志里。扩展选项倒是有保密标记（`addExtensionOption(..., isConfidential)`），但 M1 不做成扩展。所以 M1 只从环境变量读 key。

---

## 6. 测试（`test/test_files/function/llm.test`，新增，130 行）

Ladybug 的端到端测试格式：用 `-DATASET CSV empty` 从空库开始，在文件里建表、插数据，每条 `-STATEMENT` 后面写预期结果。全部使用 `mock` 模型，**不需要网络和 API key**，可以放进 CI。

| 测试内容 | 验证点 |
|---|---|
| 建 Movie、Review 和 REVIEWS（MANY_ONE），插 2 部电影、6 条评论（其中 3 条文本相同，1 条文本为 NULL） | 测试数据 |
| 语义选择 `WHERE llm('mock', 'is {{r.text}} {negative BOOLEAN}')` | 结果为 2、4；NULL 行被过滤 |
| `llm_usage` | `calls=1, input_rows=5, llm_rows=3, cache_hits=2, failed_rows=0`（去重生效，NULL 不发送） |
| 多输出投影 | 返回 `{genre: cops, words: 24}` 形式的 STRUCT |
| `WITH … AS info RETURN info.genre, info.words` | STRUCT 字段访问 |
| `UNWIND llm(… LIST<STRING> …)` | 语义 UNWIND 展开 5 行 |
| `llm_agg` | 每组一个答案（`3 values`、`2 values`） |
| `llm_generate` | 生成 3 行，列类型正确 |
| `CALL llm_batch_size=2` + `current_setting` | 设置项读写 |
| 批大小为 2 时的投影 + `llm_usage` | 3 个不同文本分 2 批：`calls=2` |
| `CREATE MACRO mockmodel() AS {model: 'mock:v1', batch_size: 1}` | 宏配置生效（`calls=2, llm_rows=2`） |
| `llm_max_calls=1` 且批大小为 1 | 触发费用保护，报错信息准确 |
| prompt 不是字面量 / `llm_agg` 的 prompt 带 `{{}}` | 绑定阶段报错，信息准确 |

---

## 7. 工具脚本（`scripts/llm/`，新增）

### 7.1 `load_semantic_movies.py`（157 行）

把 `ipdb/benchmark/semantic_benchmark/data` 里的 SemanticMovies CSV（iPDB 论文使用的数据：JOB 子集加 Rotten Tomatoes 评论）转成图，并用 lbug shell 导入：
```
Movie(id, title, runtime, plot, genre_gt, lang_gt)
Person(id, name, gender)
Review(id, text, critic, top_critic, created_on, sentiment_gt)
(Person)-[:WORKED_ON {role, note}]->(Movie)   MANY_MANY
(Review)-[:REVIEWS]->(Movie)                 MANY_ONE
```
**处理的数据问题**：
- 源数据里的 `movie.csv` 有重复的电影 id，按 id 去重。
- 字段里的换行都替换成空格，以便 Ladybug 的并行 CSV 读取器切分文件。
- 显式指定 `QUOTE` 和 `ESCAPE`。
- 演职员关系表取名 `WORKED_ON`，因为 `CAST` 是 Cypher 保留字。
- 带 `_gt` 后缀的是标准答案列，只用于评估，不能写进 prompt。

**为什么选这个数据集**：它就是 iPDB 论文使用的数据，查询可以直接对照。它自带标准答案（评论情感、电影类型和语言），能算准确率。它还天然有 MANY_ONE（Review→Movie）和 MANY_MANY（Person→Movie）两种关系，正好用于 M2 验证主键侧和外键侧的规则。

### 7.2 `eval_semantic_movies.py`（98 行）

对前 N 条评论（按 id 排序）用 `llm()` 判断是否负面，与 `sentiment_gt` 对比，输出准确率、精确率、召回率、F1（负面类）、混淆矩阵、`llm_usage` 和耗时。批大小、并发数和模型都可以通过参数调整，用来做批大小与准确率、调用次数之间取舍的实验。

---

## 8. 文档（`docs/`，新增）

| 文件 | 内容 |
|---|---|
| `llm_semantic_operators.md` | 功能说明：函数、prompt 语法、模型配置、设置项、执行方式、已知限制 |
| `llm_m1_reproduction.md` | 测试和复现步骤（含预期输出和实测结果）、清除数据、Explorer 网页界面、回归测试、常见问题 |
| `llm_m1_changes.md` | 本文 |

---

## 9. 没有改动的组件，以及原因

| 组件 | 目录 | M1 为什么不改 | 计划在哪一步改 |
|---|---|---|---|
| Parser | `src/antlr4/`、`src/parser/` | `llm(...)` 就是普通函数调用，现有语法已经能解析 | M5：加入 `LLM m PROMPT '...'` 语法糖，在 transformer 里改写成 `llm()` |
| Planner | `src/planner/` | M1 的目标是先让功能跑通，并得到"不做放置优化"的基线 | M2：扣下昂贵谓词、加入过滤代价、按主键/外键侧放置 |
| Optimizer | `src/optimizer/` | 同上 | M2/M4：语义谓词放置、按代价排序、SIP 方向、语义 join 分解 |
| PlanMapper / 物理算子 | `src/processor/` | 函数内部已能在一个向量里批处理 | M3：新增跨向量、跨线程批处理的 SEMANTIC 算子，以及 LIMIT 提前停止 |
| Storage | `src/storage/` | 语义结果可以用现有的 `ALTER TABLE` + `SET` 持久化 | M4：按需要 |
| Catalog 条目类型 | `src/catalog/` | 模型配置先用零参数宏代替 | M5：`CREATE LLM MODEL` 正式条目 |

**M1 的规划行为（基线）**，由 `EXPLAIN` 确认：
- 只引用一个节点变量的 `llm()` 谓词，总是直接放在该节点的 `SCAN_NODE_TABLE` 上（`src/planner/plan/plan_join_order.cpp:383-385`），也就是"永远下推"。
- 如果 hash join 用了 probe-to-build 方向的 SIP semi-mask，这个扫描只会读能到达的节点，效果相当于 iPDB §6.9 里"主键侧晚做 + 去重"。但 semi-mask 用不用是按代价决定的，并不知道 LLM 很贵（`src/planner/plan/append_join.cpp:41`：probe 侧超过 build 侧 5 倍时禁用）。
- 实测：查询 Titanic（12 条评论）中的负面评论时，关掉 semi-mask 会把 83,706 行送去判断（5,248 次调用），打开时只送 9 行（1 次调用）。这是 M2 要解决的问题。

---

## 10. 关键设计决策汇总

| # | 决策 | 考虑过的其他方案 | 选择的原因 |
|---|---|---|---|
| 1 | 代码放在核心 `src/function/llm/` | 做成扩展 | 扩展改不了 planner/optimizer；扩展子模块未检出 |
| 2 | M1 不改语法，用 `llm('model','prompt')` | 先加 `LLM … PROMPT` 语法 | 改语法要重新生成 ANTLR 解析器；函数形式已经能覆盖全部语义算子；语法糖放到 M5 |
| 3 | 改写函数 + 内部标量函数 | 单个标量函数 | 只有改写函数能拿到 ExpressionBinder，从而绑定 prompt 里的 `{{}}` 占位符 |
| 4 | 运行时放进 bindData 的 `shared_ptr` | 放在 ClientContext 或全局 | 自动在所有线程和 evaluator 副本之间共享，生命周期和表达式一致，不需要改执行层 |
| 5 | 新增 `isExpensive` 标记 | 复用 `isRandom` | `isRandom` 会强制逐行执行，批处理失效 |
| 6 | `llm_agg` = `collect()` + 标量函数 | 写成聚合函数 | 聚合函数的 finalize 一次只处理一个组、拿不到 bindData，无法批处理 |
| 7 | 按行 id 对齐批量回复 | 按顺序对齐（iPDB 的做法） | 漏行或乱序时只影响那一行，不会整批错位 |
| 8 | 行级问题返回 NULL，系统级错误让查询失败 | 一律返回 NULL | 避免"结果全是 NULL 却不知道原因" |
| 9 | 模型配置用零参数宏 | 新增 catalog 条目 | 宏本来就会持久化；新增条目要改约 12 个核心文件，放到 M5 |
| 10 | API key 只从环境变量读 | 设置项 `llm_api_key` | 核心设置项没有保密标记，可能出现在日志里 |
| 11 | `llm_generate` 在执行时调用模型 | 在绑定时调用 | EXPLAIN 和预编译不应产生费用 |
| 12 | 调用次数上限（默认 1000） | 不设上限 | M1 不优化谓词位置，大表上很容易误发几千次请求 |
| 13 | 离线 mock 模型 | 只做真实调用测试 | 测试需要确定、免费、可放进 CI；mock 走同一套解析代码 |

---

## 11. 验证结果（2026-09-29）

### 11.1 编译
- `make test-build-release EXTRA_CMAKE_FLAGS="-DBUILD_SHELL=TRUE"` 通过。基线完整编译约 6 分钟（10 核 Mac）。
- 新代码没有产生新的编译警告；按仓库规范用 clang-format 18 格式化过。

### 11.2 端到端测试
- `function~llm.LlmSemanticOperators` 通过。运行时刻意去掉了 API key 环境变量，证明 mock 路径不依赖网络。

### 11.3 完整回归测试（`ctest`）
- 共 2,845 个测试，其中 **1,661 个通过，1,182 个失败**。
- 逐一分类了失败原因，**全部**来自未检出的 `dataset` 子模块：
  - 1,174 个的报错是 `dataset/.../*.cypher doesn't exist` 或 `Table ... does not exist`；
  - 6 个 parquet 版本的测试需要先把数据集转成 parquet，数据集缺失导致转换没有产出；
  - 2 个 `CopyTest` 读的是 `dataset/snap/twitter/csv/twitter-nodes.csv`。
- 能运行的测试没有任何失败。要运行其余测试，需要先 `git submodule update --init dataset`。

### 11.4 真实模型调用（OpenRouter，`google/gemini-2.5-flash`）
- 语义选择、STRUCT 输出和 `llm_generate` 结果都正确。3 个查询共 3 次请求，6 行输入中只有 4 行送给模型（去重生效）。
- **SemanticMovies 情感分类**（按 id 取前 200 条）：
  - 8 条没有文本，按设计不发送，结果为 NULL；
  - 其余 192 条：准确率 0.911，精确率 0.744，召回率 0.842，负面类 F1 0.790；
  - **只用了 12 次请求**（16 行一批），12 个请求并发，总耗时 1.9 秒，`failed_rows=0`。

### 11.5 可变长路径的每跳语义剪枝（mock 模型）
小图：a→b（"great colleague"）、b→c（"awful neighbor"）、a→d（"nice friend"）。
```cypher
MATCH (x:U {name:'a'})-[e:F*1..3 (r, n | WHERE NOT llm('mock', 'is {{r.note}} {bad BOOLEAN}'))]->(y:U)
RETURN y.name;
```
- 结果是 b、d：负面的边 b→c 在遍历中被剪掉，c 不可达。
- `llm_usage`：`calls=2, input_rows=5, llm_rows=3`。边在遍历中被判断了 5 次，但只有 3 个不同的文本送给模型，说明 evaluator 重建时共享缓存生效。

---

## 12. 已知限制

1. **没有规划层优化**：单变量谓词总是放在节点扫描上，费用高低取决于 SIP semi-mask 是否恰好启用（见第 9 节）。→ M2
2. **flat 输入无法打包**：批处理只在一个向量（最多 2048 行）内部进行。join 之后输入常常是 flat 的，一次只有 1 行（实测 9 行要调用 9 次；中间加 `WITH … LIMIT` 攒一下就变成 1 次）。→ M3
3. **跨线程的重复请求**：两个线程同时遇到同一个新输入时，可能各请求一次。
4. **缓存范围**：缓存跟着绑定的表达式走，不同查询之间、同一查询里写两遍的同一个 `llm()` 之间不共享。
5. **LIMIT 不能提前停止**：LIMIT 无法下推到语义过滤，而且 `RETURN llm(x) ORDER BY y LIMIT k` 会先对所有行调用 LLM。→ M3
6. **可变长路径里的关系谓词**：`(r, n | WHERE llm(...))` 已实测可用（见 11.5），遍历时会按每跳剪枝。但 evaluator 在遍历过程中会反复重建，同一条边会被重复判断，目前靠共享缓存避免重复调用模型。→ M4 再做专门处理（例如让语义节点谓词只判断遍历到的节点）。
7. **API key 只能通过环境变量提供。**

---

## 附录 A：`ladybug/` 以外的相关改动

| 位置 | 改动 | 原因 | 是否在 francis 仓库里 |
|---|---|---|---|
| `explorer/`（LadybugDB/explorer） | `package.json`、`package-lock.json` 里的 `@ladybugdb/core` 和 `@ladybugdb/wasm-core` 从 0.19.1 改为 0.21.0 | 官方 explorer 镜像的引擎最高只能读存储版本 43，而我们编译的 0.21.0 写的是版本 47；升级后可以打开我们生成的数据库（不过没有 `llm()`） | 是 |
| `ipdb/`（purduedb/iPDb） | 没有改动内容，只是从仓库根目录整体移到了 `ipdb/` | 让 iPDb 和 ladybug 在目录上分开 | 是 |
| `~/lbug_data/` | 复现步骤生成的数据库和 CSV | 数据文件，可以随时删除和重新生成 | 否（在仓库外） |

## 附录 B：查看改动的命令

M1 的改动是随整个 `ladybug/` 目录一起导入 francis 仓库的，仓库里没有 LadybugDB 原版可以对比，所以 `git diff` 看不到 M1 相对原版改了什么。可以这样查看：

```bash
cd ~/Desktop/iPDb/ladybug
ls src/function/llm src/include/function/llm scripts/llm test/test_files/function/llm.test

# 和 LadybugDB 原版对比：另外克隆一份，切到基线提交 d7225cea5
git clone https://github.com/LadybugDB/ladybug.git ~/ladybug-upstream
git -C ~/ladybug-upstream checkout d7225cea5
diff -rq ~/ladybug-upstream/src ~/Desktop/iPDb/ladybug/src   # 列出有差异的文件：8 个修改的核心文件 + 新增的 llm/ 目录
diff -ru ~/ladybug-upstream/src ~/Desktop/iPDb/ladybug/src   # 具体的 diff
```
