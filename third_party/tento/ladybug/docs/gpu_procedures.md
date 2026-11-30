# Ladybug GPU 过程库

在 Ladybug 里提供一组用 GPU 计算的图算法过程，用法和 GDS 一样：先投影出一个图，再用 `CALL gpu_*('G', ...)` 计算，结果是可以继续用 Cypher 处理的行。思路借鉴自 GraphMine（https://github.com/wajidmanzoor/graphMine）：把大量 GPU 图挖掘算法整理成统一的接口，再交给 AI agent 按自然语言问题调用。我们不依赖它的 agent 项目：Claude Code 通过 MCP（`ladybug/tools/mcp_server/`）调用 Ladybug，算法则作为 Ladybug 自己的过程实现。

- 状态（2026-10-07）：P0、P1 完成，共 9 个过程（见下），在 Big Red 200（A100）上验证。
- 暂缓的算法（需要许可证或暂不使用 cuGraph）：[gpu_procedures_deferred.txt](gpu_procedures_deferred.txt)。

## 用法

```cypher
CALL project_graph('G', ['Person'], ['KNOWS']);
CALL gpu_page_rank('G') RETURN node.name, rank ORDER BY rank DESC LIMIT 10;
CALL gpu_info() RETURN *;
```

投影图可以带节点过滤条件（`project_graph('G', {'Person': 'n.age > 20'}, ['KNOWS'])`），也可以用 `project_graph_cypher` 由任意 Cypher（包括 `llm()` 语义谓词）定义。

### `gpu_info()`

| 列 | 说明 |
|---|---|
| `built_with_cuda` | 这次编译是否带 CUDA（`LBUG_ENABLE_GPU`） |
| `device_id`、`name`、`memory_mb`、`compute_capability`、`multiprocessors` | 每个可见的 CUDA 设备一行；没有设备时只有一行，这些列为 NULL |

### 公共参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `backend` | `'auto'` | `'gpu'`：必须用 GPU，没有 CUDA 或设备时报错；`'cpu'`：用 CPU 参考实现；`'auto'`：有 CUDA 和设备时用 GPU，否则用 CPU |
| `device` | `0` | CUDA 设备编号 |

每个 GPU 算法都有一个语义相同的 CPU 参考实现。它是单线程的，用来在没有 GPU 的机器上运行和测试，以及作为 GPU 结果的对照，**不是**性能基线。

### `gpu_page_rank(graph, ...)` → `(node, rank)`

参数和语义与 algo 扩展的 `PAGE_RANK` 相同：`dampingFactor`（0.85）、`maxIterations`（20）、`tolerance`（1e-7）、`normalizeInitial`（true）。

- 初值为 1/N（N 是投影图的节点数），或 `normalizeInitial := false` 时为 1；
- 每轮 `next[v] = d · Σ_{u→v} cur[u] / outDegree(u) + (1 − d) · 初值`，悬挂节点的分数不重新分配；
- 迭代计数从 1 开始，`< maxIterations` 时继续，所以最多 `maxIterations − 1` 轮；L1 差值小于 `tolerance` 时提前停止；
- 重边各算一条边。

### P1 过程

| 过程 | 输出 | 参数 | 语义 |
|---|---|---|---|
| `gpu_wcc('G')` | `(node, group_id)` | — | 弱连通分量，边按两个方向；`group_id` 是分量里最小的节点编号（按投影图的节点表顺序和 offset 编号）。对应 algo 扩展的 `WCC` |
| `gpu_scc('G')` | `(node, group_id)` | — | 强连通分量；`group_id` 同上。对应 `SCC` |
| `gpu_k_core('G')` | `(node, k_degree)` | — | 核数，语义同 `K_CORE_DECOMPOSITION`：度数 = 出边 + 入边，重边计入、自环算 2；从 k = 0 起把度数 ≤ k 的节点逐层剥离 |
| `gpu_triangle_count('G')` | `(node, triangles)` | — | 经过每个节点的三角形数，在简单无向图上算（忽略方向、重边、自环） |
| `gpu_personalized_page_rank('G', [offset, ...])` | `(node, rank)` | `dampingFactor`、`maxIterations`、`tolerance`、`sourceTable` | 传送概率和初值均分在源节点上，其余同 `gpu_page_rank`。源节点按 `sourceTable` 里的 offset 给出（同 `GDS_PPR` 的 rowid），图只有一张节点表时可省略 `sourceTable` |
| `gpu_betweenness('G')` | `(node, centrality)` | `samples`（0）、`undirected`（false） | Brandes 介数中心性，无权，在简单图上算，按边方向；不归一化（同 networkx `normalized=False`）。`undirected := true` 时每条边双向并除以 2。`samples := k` 时取 k 个均匀分布的源节点（按编号间隔），结果乘以 节点数 / k |
| `gpu_louvain('G')` | `(node, louvain_id)` | `maxPhases`（20）、`maxIterations`（20） | Louvain，在简单无向图上算。局部移动是**同步**的，偶数轮只能移到编号更小的社区、奇数轮只能移到更大的（cuGraph 的做法，避免来回交换），增益相同取编号最小的社区；边权是整数，所以 GPU 与 CPU 的决定完全一致。`louvain_id` 从 0 连续编号 |

所有过程都另有 `backend`、`device` 两个公共参数；不认识的参数会报 `Unknown optional parameter`。

## 结构

```
CALL gpu_page_rank('G', ...)
  ├─ 绑定：GDSFunction::bindGraphEntry / bindNodeOutput，可选参数（OptionalParam）
  ├─ 取图：buildGpuGraph() 用 GDS 框架并行扫两遍边（数出度、填邻居），得到按 (表, offset) 编号的 CSR；
  │        只保留两端都在投影图里的边；每个邻接表排序，结果与线程调度无关
  ├─ 计算：runGpuOrCpu() 按 backend 选择 gpu::pageRankCuda 或 gpu::pageRankCpu
  └─ 输出：GpuNodeValueOutput<T> 写 (node, value) 行
```

| 文件 | 内容 |
|---|---|
| `src/include/function/gpu/gpu_kernels.h` | kernel 接口，只用标准 C++。CUDA 代码不 include Ladybug 头文件，Ladybug 代码也不 include CUDA 头文件 |
| `src/function/gpu/kernels/*.cu` | CUDA kernel（C++17，`--fmad=false`，使结果与 CPU 参考实现一致） |
| `src/function/gpu/gpu_cpu.cpp` | CPU 参考实现 |
| `src/function/gpu/gpu_no_cuda.cpp` | 不带 CUDA 编译时的占位实现 |
| `src/function/gpu/gpu_graph.cpp`、`src/include/function/gpu/gpu_graph.h` | 投影图 → CSR、结果输出、后端选择、公共参数 |
| `src/function/gpu/gpu_info.cpp`、`gpu_page_rank.cpp`、`gpu_structure.cpp` | 过程本身（`gpu_structure.cpp`：WCC、SCC、k-core、三角形、介数中心性、Louvain） |
| `test/test_files/function/gpu/*.test` | e2e 测试：`page_rank`、`structure`（WCC/SCC/k-core/三角形）、`centrality`（介数中心性、个性化 PageRank）、`community`（Louvain） |

### 加一个新算法的步骤

1. 在 `gpu_kernels.h` 里声明 `xxxCuda` 和 `xxxCpu`，参数只用数组和标准类型；
2. 在 `gpu_cpu.cpp` 写 CPU 参考实现，在 `kernels/xxx.cu` 写 CUDA 实现，在 `gpu_no_cuda.cpp` 加占位；
3. 写 `gpu_xxx.cpp`：参数结构继承 `GpuOptionalParams`，`tableFunc` 里 `buildGpuGraph` → `runGpuOrCpu` → 输出；
4. 在 `gpu_functions.h` 声明，在 `function_collection.cpp` 注册；
5. 测试：小图上和独立的参考结果对照；再用"默认后端 vs `backend := 'cpu'`"的查询逐点比较，它在 GPU 构建上就是 GPU 与 CPU 的严格对照。

## 编译

本机（没有 CUDA）照常编译，GPU 过程走 CPU 参考实现。

Big Red 200（A100，CUDA 12.8）：
```bash
module load cudatoolkit/12.8
export CC=$(which gcc) CXX=$(which g++)     # GCC 14；系统默认的 /usr/bin/c++ 是 GCC 7.5，不支持 C++20
make test-build-release NUM_THREADS=16 EXTRA_CMAKE_FLAGS="-DBUILD_SHELL=TRUE -DLBUG_ENABLE_GPU=TRUE"
```
`CMAKE_CUDA_ARCHITECTURES` 默认是 80（A100），其他显卡用 `-DCMAKE_CUDA_ARCHITECTURES=...` 覆盖；nvcc 的宿主编译器默认与 `CMAKE_CXX_COMPILER` 相同。编译和测试要放在 `srun`/`sbatch` 分配的计算节点上（账户 `r00827`，`gpu` 或 `gpu-debug` 分区）。

## 测量（2026-10-07，Big Red 200，A100-SXM4-40GB）

数据：SNAP amazon0601（`dataset/snap/amazon0601`），403,394 个节点、3,387,388 条边，内存数据库。CPU 是单线程参考实现，只用来对照结果，不是性能基线（公平的 CPU 基线是 algo 扩展的多线程 `PAGE_RANK`，我们的树里还没有这个扩展）。时间是 lbug shell 报告的 executing 时间。共跑了两轮（作业 8486942 跑 `bench_pagerank.cypher`；之后用 `srun` 跑 `exact.cypher`），脚本在 Big Red 的 `/N/slate/zzh10/semladybug/`。

导入和投影（两轮共用）：
```cypher
CREATE NODE TABLE account(ID INT64 PRIMARY KEY);
CREATE REL TABLE follows(FROM account TO account);
COPY account FROM "dataset/snap/amazon0601/csv/amazon-nodes.csv";              -- 289 ms
COPY follows FROM "dataset/snap/amazon0601/csv/amazon-edges.csv" (DELIM="\\t"); -- 1,117 ms（第一轮）/ 522 ms（第二轮）
CALL project_graph('A', ['account'], ['follows']);                               -- 2,647 ms（第一轮）/ 199 ms（第二轮）
CALL gpu_info() RETURN *;                                                        -- 313 ms，A100，计算能力 8.0，108 个 SM
```

PageRank（`<查询>` = `RETURN count(*), sum(rank)`）：

| 查询 | GPU（`backend := 'gpu'`） | CPU（`backend := 'cpu'`） |
|---|---|---|
| `CALL gpu_page_rank('A', backend := ...) <查询>`（默认参数，最多 19 轮） | 1,672 ms（第一次调用 2,078 ms） | 1,791 ms |
| `CALL gpu_page_rank('A', backend := ..., maxIterations := 200, tolerance := 0.0) <查询>` | 1,878 ms | 2,937 ms |
| `CALL gpu_page_rank('A', backend := ..., maxIterations := 1000, tolerance := 0.0) RETURN count(*)` | 2,428 ms | 7,944 ms |
| `CALL gpu_page_rank('A', backend := 'gpu', maxIterations := 2) RETURN count(*)`（1 轮，约等于固定开销） | 1,515 ms（两次：1,516 / 1,515） | 未测 |
| `CALL gpu_page_rank('A') RETURN node.ID, rank ORDER BY rank DESC LIMIT 5` | 1,895 ms；前 5 名 45（0.001586）、1036、1037、50、1039 | — |

结果对照（同一条查询里 GPU、CPU 各跑一次，按节点比较）：
```cypher
CALL gpu_page_rank('A', backend := 'gpu', maxIterations := 200, tolerance := 0.0) WITH node AS n1, rank AS r1
CALL gpu_page_rank('A', backend := 'cpu', maxIterations := 200, tolerance := 0.0) WITH n1, r1, node AS n2, rank AS r2
WHERE id(n1) = id(n2)
RETURN count(*), sum(CASE WHEN r1 = r2 THEN 1 ELSE 0 END), max(abs(r1 - r2));
-- 403394 | 403394 | 0（30,060 ms；默认参数的同类查询 21,372 ms，时间主要花在两个结果的 join 上，只适合小图测试）
```

- 每轮迭代（由上表相减得到）：GPU 约 0.9 ms（(2,428 − 1,515) / 999），CPU 约 6.4 ms（(2,937 − 1,791) / 180），GPU 快约 7 倍。
- 整条查询：默认参数 GPU 只快约 7%；200 轮快约 1.6 倍；1000 轮快约 3.3 倍。
- 同一查询在两次运行之间有波动（默认参数第一次 2,078 ms、第二次 1,672 ms）。
- **固定开销约 1.5 s**（建 CSR 的两遍扫边、排序、转置，拷贝到显存，写出 40 万行结果），与后端无关，是默认参数下的主要耗时。下一步优化的重点：复用 `PROJECT_GRAPH` 时已经物化好的 Arrow CSR（零拷贝，algo 扩展的 `gds_csr_bridge` 就是这样做的），把排序和转置放到 GPU 上，并给各阶段计时。
- 正确性：200 轮后 GPU 与 CPU 的 403,394 个结果**逐位相同**（`--fmad=false`）；e2e 测试在 GPU 构建上全部通过。

### P1 测量（2026-10-07，同一环境）

两个图：amazon0601（403,394 个节点、3,387,388 条边）和 SNAP twitter（`dataset/snap/twitter`，81,306 个节点、2,420,766 条边）。每个过程在 GPU 上跑两次、CPU 上跑一次，查询形如
`CALL gpu_xxx('A', backend := 'gpu' / 'cpu') RETURN count(*), count(DISTINCT v), sum(v), sum(v * (offset(id(node)) % 997 + 1))`
（脚本 `bench_p1a.cypher`、`bench_p1bc.cypher`，在 Big Red 的 `/N/slate/zzh10/semladybug/`）。时间是 executing 时间，GPU 列为两次运行。

| 过程 | amazon0601 GPU | amazon0601 CPU | twitter GPU | twitter CPU |
|---|---|---|---|---|
| `gpu_page_rank`（默认参数，P0） | 2,078 / 1,672 ms | 1,791 ms | — | — |
| `gpu_wcc` | 2,039 / 1,724 ms | 1,737 ms | 1,295 / 1,292 ms | 1,299 ms |
| `gpu_scc` | 1,697 / 1,694 ms | 1,726 ms | 1,285 / 1,288 ms | 1,282 ms |
| `gpu_k_core` | 1,708 / 1,708 ms | 1,786 ms | 1,485 / 1,452 ms | 1,334 ms |
| `gpu_triangle_count` | 2,023 / 1,967 ms | 1,938 ms | 1,714 / 1,662 ms | 1,699 ms |
| `gpu_personalized_page_rank('A', [0, 1, 2])` | 1,870 / 1,586 ms | 1,651 ms | 1,097 / 1,098 ms | 1,120 ms |
| `gpu_betweenness(samples := 200)` | 1,916 / 1,894 ms | **7,438 ms** | 1,728 / 1,671 ms | **2,832 ms** |
| `gpu_louvain` | 2,072 / 2,072 ms | **3,861 ms** | 1,266 / 1,261 ms | **2,153 ms** |

- 计算量大的介数中心性（amazon 上快约 3.9 倍）和 Louvain（快约 1.9 倍）GPU 明显更快；其余过程 GPU 与 CPU 基本相同，k-core、三角形计数在 twitter 上 CPU 略快。原因同 P0：每次调用约 1.1–1.7 s 的固定开销（建 CSR、拷贝、写出结果）远大于这些算法在该规模上的计算时间；k-core 在 GPU 上还要为每个 k 值做几次 kernel 启动和主机同步。
- 正确性：每个过程在两个图上 GPU 与 CPU 的计数、不同值个数和整数指纹都相同；浮点结果（个性化 PageRank、介数中心性）在 amazon 上逐点比较，403,394 个节点全部**逐位相同**（GPU 两次运行之间也相同）。浮点指纹在 GPU、CPU 之间最后几位不同，是 Ladybug 并行 `sum()` 的求和顺序造成的，不是结果不同。
- Louvain 的质量（CPU 路径，与 networkx `louvain_communities(seed=1)` 比较模块度）：email-Eu-core 0.413 / 0.410，wiki-Vote 0.420 / 0.418，facebook 0.834 / 0.835，bitcoin-otc 0.464 / 0.487。
- e2e 测试（`function~gpu~*`，5 个用例）在 GPU 构建上全部通过。

## 阶段计划

| 阶段 | 内容 |
|---|---|
| P0 ✅ | 编译开关、取图、输出、后端选择；`gpu_info`、`gpu_page_rank` |
| P1 ✅ | 常用 GDS 算法，第一批全部自己实现：WCC、SCC、k-core、三角形计数、个性化 PageRank、介数中心性、Louvain。研究代码（ECL-SCC、TurboBC、PennsylvaniaGPUGraphClustering、kPAR 等）以后作为可选后端接入 |
| P2 | 图挖掘：极大团/最大团/k-团、motif 与蝴蝶结构计数、子图匹配、拟团、时序 motif、最大流、传递闭包、线性指派 |
| P3 | 许可证待定的算法（见 `gpu_procedures_deferred.txt`） |
| agent | `gpu_algorithms()` 目录过程（每个过程能解决的问题、参数、输出、对图的要求），以及 MCP 里的 `gpu-algorithms-guide` |
