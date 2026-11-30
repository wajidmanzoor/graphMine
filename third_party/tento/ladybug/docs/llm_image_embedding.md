# 图片 embedding：CREATE_IMAGE_EMBEDDING（2026-11-15）

图片输入的第一层：用多模态 embedding 模型把图片变成向量，存进节点属性，再用 Ladybug 自带的 HNSW 向量索引检索。文本用同一个模型的 `CREATE_EMBEDDING` 得到向量，和图片向量在同一个空间里，所以文本可以直接查图片。第二层是 `llm()` 直接读图片，见文末“第二层”一节。

## 用法

```cypher
LOAD EXTENSION '<ladybug>/extension/llm/build/libllm.lbug_extension';
LOAD EXTENSION '<ladybug>/extension/vector/build/libvector.lbug_extension';

CREATE NODE TABLE Img(name STRING PRIMARY KEY, path STRING, emb FLOAT[768]);
MATCH (i:Img) SET i.emb = CREATE_IMAGE_EMBEDDING(i.path, 'openrouter', 'google/gemini-embedding-2', 768);
CALL CREATE_VECTOR_INDEX('Img', 'img_idx', 'emb', metric := 'cosine');

-- 查询向量必须是字面量或参数（见“限制”）
CALL QUERY_VECTOR_INDEX('Img', 'img_idx', $q, 5) RETURN node.name, distance;
-- $q = RETURN CREATE_EMBEDDING('a yellow triangle', 'openrouter', 'google/gemini-embedding-2', 768)
```

签名和 `CREATE_EMBEDDING` 一样：`CREATE_IMAGE_EMBEDDING(image, provider, model [, dimensions] [, region 或 endpoint])`，返回 `LIST<FLOAT>`，写进 `FLOAT[n]` 列时自动转换。

`image` 可以是：

| 形式 | 例子 | 说明 |
| --- | --- | --- |
| 本地路径 | `/data/a.png`、`file:///data/a.png` | 扩展自己读文件 |
| http(s) URL | `https://.../a.jpg` | 扩展先下载，再按字节发送 |
| data URI | `data:image/png;base64,...` | 只接受 base64 |
| BLOB | 图片的字节 | 例如存在数据库里的图片 |
| `gs://` URI | `gs://bucket/a.png` | 只有 google-vertex 支持 |

发送前按文件头检查格式（PNG、JPEG、GIF、BMP、WebP、TIFF），不是图片就报错，不会发请求。NULL 输入得到 NULL。

## 供应商和模型

| provider | 图片 | 密钥 | 说明 |
| --- | --- | --- | --- |
| `openrouter`（新增） | 模型支持图片即可 | `OPENROUTER_API_KEY` | 文本和图片都走 `/api/v1/embeddings`。可选的字符串参数是 base URL，可以指向计数代理 `scripts/paper/usage_proxy.py`（如 `http://127.0.0.1:18120/v1`） |
| `google-vertex` | `multimodalembedding@001` | `GOOGLE_VERTEX_ACCESS_KEY`、`GOOGLE_CLOUD_PROJECT_ID` | 需要 region 参数；维度只能是 128、256、512、1408 |
| 其余（openai、voyageai、google-gemini、amazon-bedrock、ollama） | 不支持 | | 绑定时报错 |

默认用 `google/gemini-embedding-2`。2026-11-15 在 6 张合成图片（纯色几何图形）上比较了 OpenRouter 的四个多模态模型：给 6 句描述各找最相似的图片，四个模型都是 6/6，这个测试分不出质量高低，选择主要看其他条件。

| 模型 | 维度 | 每张图片费用 | 说明 |
| --- | --- | --- | --- |
| google/gemini-embedding-2 | 3072（可用 `dimensions` 缩小） | $0.000123 | 选用：和实验用的 Gemini 同一家族；还支持音频、视频和文件 |
| cohere/embed-5-fast | 2048 | $0.0000085 | 最便宜，作为备选 |
| mongodb/voyage-multimodal-3.5 | 1024 | $0.000032 | |
| amazon/titan-embed-image-v1 | 1024 | $0.000064 | |

给只收文本的模型发图片，OpenRouter 返回 404 “No endpoints found that support image input”，所以扩展不维护模型白名单。

## 实现

- `extension/llm/src/include/providers/provider.h`：`ImageInput`（base64 和 MIME 类型，或 gs:// URI）和三个虚函数 `supportsImages`、`getImagePayload`、`parseImageResponse`，默认不支持。
- `extension/llm/src/function/image_input.cpp`：读取各种形式的图片，检查格式。
- `extension/llm/src/providers/openrouter.cpp`：新的 provider。
- `extension/llm/src/providers/google-vertex.cpp`：多模态模型的文本和图片请求，三种返回格式。
- `extension/llm/src/function/create_embedding.cpp`：`CREATE_IMAGE_EMBEDDING`；参数解析从 `CREATE_EMBEDDING` 的 bind 里抽成共用函数，文本函数的行为不变。
- 每行一个请求，按顺序发送，和 `CREATE_EMBEDDING` 一样。遇到 429、5xx 或连接失败，等 1、2、4、8 秒重发，最多 5 次（文本函数没有重试，保持上游行为）。
- 核心 `src/extension/extension_entries.cpp`：把函数名加进 LLM 扩展的函数表，没加载扩展时提示去加载。要重编核心才生效。

## 顺带修掉的问题

- **Vertex 文本 embedding 一直不可用。** 上游代码用 `JsonMutValue::addArr` 建 `instances`，但这个函数是往数组里追加对象，作用在根对象上返回 NULL，请求里没有 `instances`。改之前实测：Vertex 返回 400 “Empty instances.”。改成直接用 yyjson 建数组之后，`gemini-embedding-001` 返回 3072 维。
- **CMake 目标重名。** 扩展的 `lbug_llm_function` 和核心 `src/function/llm`（`llm()`）的目标同名，配置失败，扩展里改名为 `lbug_llm_ext_function`。
- **数值读取。** 向量里写成整数形式的数（如 `1`）原来会被 `getReal` 读成 0，现在用 `yyjson_get_num`。
- **文本 `CREATE_EMBEDDING` 逐行写入时每行都得到第一行的向量。** 上游按循环下标读输入，没有经过参数的选择向量；`MATCH ... SET` 每次调用只有一行（flat），读到的总是向量第 0 个位置。改成按选择向量读，NULL 输入得 NULL。改之前 6 句描述的向量完全相同，改之后描述找图 6/6。
- **没有修的：** `google-gemini` provider 用同样的方式建 `parts`，应该也发不出有效请求；没有 Gemini API 密钥，没测，也没改。

## 测试

- `extension/llm/test/test_files/image_embedding.test`：17 条语句，覆盖各种输入形式、NULL、文本查到对应图片、endpoint 参数、Vertex，以及 7 种错误。和上游其他 provider 测试一样标了 `-SKIP`（需要密钥）。用 Python 绑定逐条执行、按测试框架的规则比对，17/17 符合。测试图片在 `extension/llm/test/images/`，由同目录的 `make_images.py` 生成。
- 端到端（Python）：6 张图片用 4 种输入形式算 embedding，建 HNSW 索引，6 句描述各查 top-2，6/6 第一名正确；每张图片查最近的另一张，存成 `SIMILAR_TO` 边；http(s) URL 和经过计数代理的请求都正常，代理日志记到了 `/embeddings`、258 个 token、$0.000123。

## 限制和待办

- **逐行串行请求。** 每张图片一个请求，没有并发和批量，几千张图片要几分钟。
- `QUERY_VECTOR_INDEX` 的查询向量仍然只接受字面量或参数；按行找近邻用下面的 `VECTOR_KNN_JOIN`。
- Vertex 的访问令牌一小时过期，长任务要换令牌。
- 构建出的扩展动态链接 Homebrew 的 OpenSSL（`/opt/homebrew/opt/openssl@3`），换机器要重编。

## 第二层：`llm()` 直接读图片（2026-11-15）

在 prompt 的输入后面写 `IMAGE`，这个输入就作为图片发给模型：

```cypher
MATCH (a:Img), (b:Img) WHERE a.id < b.id
  AND llm('anthropic/claude-haiku-5.5', 'Do {{a.file, IMAGE}} and {{b.file, IMAGE}} show the same product? {same BOOLEAN}')
RETURN a.id, b.id;
```

完整说明在 `llm_semantic_operators.md` 的 “Image inputs”。要点：

- 输入是 STRING（本地路径、`file://`、http(s) URL、base64 data URI）或 BLOB，和 `CREATE_IMAGE_EMBEDDING` 一样。图片读取在核心里另有一份（`src/function/llm/llm_image.cpp`），因为扩展是动态加载的，核心调不到扩展里的代码。
- 请求里每行的图片写成 `"[image k]"`，行列表之后依次附上标签和图片。同一个请求里相同的图片只发一次。
- 缓存和 answer store 的键是图片字节的 SHA-256（前 128 位），换路径不重问，文件内容变了重问。
- 新设置 `llm_batch_images`（默认 4，2026-11-15 前是 16）：一个请求最多带多少张不同的图片。一个请求里图片多了，模型对每张写得少。`llm_batch_tokens` 里每张图按 1,000 token 估。
- `llm_usage()` 和 PROFILE 多了 `request_images`。
- join 拆解和 path 拆解跳过带图片输入的 semantic predicate。

测试：
- mock：`test/test_files/function/llm_image.test`，23 条，覆盖路径、`file://`、data URI 同一张图只问一次，NULL，图片对的请求里每张图只发一次，`llm_batch_images=2` 时按图片数切批，以及 5 种报错。用 Python 绑定按测试框架的规则跑，23/23。现有的 `llm.test` 只改了两条报错文本（无效占位符的提示里多了 IMAGE），其余结果不变。
- Haiku 5.5，6 张合成图片：形状和颜色 6/6；15 对图片找形状相同的，精确率和召回率都是 2/2；6 张图和 6 句描述的 36 对，6/6。复制到新路径的图片直接从 answer store 回答。BLOB 和 https URL 也测了。合计 7 次调用、6,701 个输入 token、1,460 个输出 token，$0.0014，9 秒。

限制：
- 图片按原样发送，不缩放、不转码。超过供应商上限（Claude 每张 5 MB）或格式不被接受（BMP、TIFF 多数不收）时请求失败。
- 图片的读取和下载由计算表达式的线程逐张进行，在分批之前。
- 一条语句内，同一路径只按第一次读到的字节算哈希；语句执行中文件变了，会用新字节、旧键发送。

## kNN 连接：VECTOR_KNN_JOIN（2026-11-15）

对一张表（或投影图）里每个节点的向量，在另一张表（或同一张表）的 HNSW 索引里找 k 个最近邻：

```cypher
CALL VECTOR_KNN_JOIN(source, source_property, target, target_index, k
                     [, max_distance := 0.3] [, exclude_self := true] [, efs := 200, ...])
RETURN src, dst, distance;
```

- `source`、`target`：节点表名或投影图名。投影图只能含一张节点表，它的条件过滤源节点或候选目标（和 `QUERY_VECTOR_INDEX` 的过滤检索一样，用 semi mask）。两边是同一张表时，最多只能用同一个投影图（两边各用不同的图会报错）。
- `source_property`：源节点的向量列，类型必须和索引列完全相同（元素类型和维度）。值为 NULL 的源节点不出结果。
- 每个源节点最多 k 行，按距离从近到远；`max_distance` 去掉更远的。两边同一张表时默认去掉节点自己（多查一个），`exclude_self := false` 保留。`efs` 等检索参数和 `QUERY_VECTOR_INDEX` 相同。
- `src`、`dst` 是节点，可以直接接 `MATCH`、`MERGE`、`llm()`。

一条语句建相似边：

```cypher
CREATE REL TABLE SIMILAR_TO(FROM Img TO Img, distance DOUBLE);
CALL VECTOR_KNN_JOIN('Img', 'emb', 'Img', 'img_idx', 5, max_distance := 0.3)
WITH src, dst, distance MERGE (src)-[r:SIMILAR_TO]->(dst) SET r.distance = distance;

-- 或者建表时一并填好。注意 CREATE REL TABLE ... AS 不接受属性列表，属性来自查询的列，
-- 前两列（两端的主键）也会存成属性
CREATE REL TABLE NEAREST(FROM Img TO Img) AS
CALL VECTOR_KNN_JOIN('Img', 'emb', 'Img', 'img_idx', 1) RETURN src.name, dst.name, distance;
```

自连接时 a→b 和 b→a 各自独立（kNN 不对称），`MERGE` 再跑一次不会加边。

实现：`extension/vector/src/function/vector_knn_join.cpp`。源向量用 `OnDiskEmbeddings` 按偏移读（跳过已删除和 NULL），每个源节点做一次 HNSW 检索，同一个检索状态在源节点之间复用；两端的节点属性和 `QUERY_VECTOR_INDEX` 一样用 hash join 接回。过滤图的查询和查询向量的量化从 `query_hnsw_index.cpp` 抽到了 `function/hnsw_query_utils.h`，两个函数共用；两个过滤查询用同一个 binder 绑定，否则表达式重名，规划时找不到列。

测试：
- `extension/vector/test/test_files/knn_join.test`：单位圆上 6 个点，35 条，覆盖自连接、`max_distance`、`exclude_self`、跨表、两边过滤、同一投影图、只过滤源、`MERGE` 建边（跑两次边数不变）、`CREATE REL TABLE ... AS` 和 7 种报错，35/35。现有的 vector 测试（filter、delete、update、small、insert、error、transaction）用检查脚本跑，filter、delete、update 全部通过，其余的差异都是脚本不支持的测试框架功能（导出目录、从本地仓库安装扩展、不加载扩展重启），没有和查询或过滤有关的失败。
- 随机向量（8 维，余弦）对暴力 kNN：500 个点自连接 k=5、200 个点对 500 个点 k=10、`max_distance`、各种过滤，召回都是 1.000。
- 6 张合成图片（gemini-embedding-2，768 维）：每张图最近的两张都是同形状或同颜色；6 句描述对图片索引 k=1，6/6；`SIMILAR_TO` 边一条语句建好。

限制：
- **单线程。** 源节点按块分给线程的代码在，但检索不随线程变快：HNSW 遍历邻居时对每个邻居调用 `NodeTable::isVisible`，每次要拿节点表的锁（2 万个源节点、k=10、500 个点的索引：1 线程 5.8 秒，2 线程 6.3 秒，8 线程 14.2 秒）。所以目前固定单线程。要并行得改核心里 `OnDiskGraph` 邻居迭代的可见性检查，需要先确认和并发写事务的关系。
- 同样 2 万次检索，从 Python 逐行调 `QUERY_VECTOR_INDEX` 约 9 秒，这个函数 5.8 秒，而且结果能在同一条语句里接 `MERGE` 和 `llm()`。
- `k` 和 `max_distance` 必须是字面量或参数。

## 相似图上的图算法（2026-11-15）

`VECTOR_KNN_JOIN` 建出的 `SIMILAR_TO` 边可以直接跑 `algo` 扩展里的图算法（扩展从上游 bf74ab6 拷进 `extension/algo`，编译方法见 `extension/README.md`；有 Louvain，`GDS_LOUVAIN` / `GDS_LEIDEN` 需要 icebug，没编）：

```cypher
CALL project_graph('S', ['Img'], ['SIMILAR_TO']);
CALL weakly_connected_components('S') RETURN node.name, group_id;   -- 近似重复的图片组
CALL page_rank('S') RETURN node.name, rank;                         -- 组里有代表性的图片
CALL louvain('S') RETURN node.name, louvain_id;
-- 可选：让模型确认每条边，去掉不对的
MATCH (a:Img)-[s:SIMILAR_TO]->(b:Img)
WHERE NOT llm(m, 'Are {{a.file, IMAGE}} and {{b.file, IMAGE}} the same picture, possibly shifted, resized or with a slightly different shade? {same BOOLEAN}')
DELETE s;
```

试验：6 张合成图片各做 3 个变体（平移、缩放、颜色略变），共 18 张，gemini-embedding-2 向量。同一图片的变体之间距离 0.011 到 0.040，不同图片之间至少 0.124。

- `k=3, max_distance := 0.08`：36 条边，全部在同一图片的变体之间；WCC 正好 6 组，每组是一张图片的 3 个变体；Louvain 6 个社区全纯；PageRank 每组选出中间那个变体。
- 故意放宽到 `max_distance := 0.2`：48 条边，12 条连到别的图片，WCC 把 4 张图片合成一组。再用 Haiku 5.5 逐条确认（48 对，3 次请求，29 张图片，4,112 + 2,188 token，$0.0015，4.8 秒）：12 条错边全部去掉，但条纹图的 6 条边也被去掉了（变体的条纹宽度不同，模型认为不是同一张图），结果 8 组，全纯。

阈值要按距离分布定；`llm()` 确认能补救宽的阈值，代价是模型对"同一张图"的理解。

HNSW 的图层能不能直接当近似 kNN 图：不行，没做。下层存在内部 rel 表 `_<表 id>_<索引名>_LOWER` 里，`CALL enable_internal_catalog=true` 之后能用 `MATCH` 读，但边上没有距离；HNSW 为每个节点保留最多 `mu`（默认 30）个经过多样性裁剪的邻居，不是最近的 k 个，18 个节点时就是两两全连（306 条边）；在它的投影图上跑 WCC 进程直接崩溃（segfault）。
