# G3 第 4 步设计：把状态写进 MATCH 模式

- 日期：2026-11-10
- 状态：已实现（2026-11-10，见 [llm_g3_changes.md](llm_g3_changes.md) 第 4 节）。实现时加了两条：初始状态也要通过状态条件；有 LIMIT 时起点分组搜索
- 相关：[llm_g3_design.md](llm_g3_design.md)（第 1–3 步）、[llm_g3_changes.md](llm_g3_changes.md)；合作伙伴幻灯片第 46、112、125 页（SEMANTIC_EXPAND）

## 1. 动机

第 3 步的 `semantic_traverse` 是一个表函数：在 `project_graph` 投影出的图上单独运行，起点只能是手写的主键列表，结果不能和 MATCH 的其他部分一起规划。第 4 步把"每走一步由模型更新状态"写进递归模式本身，和第 1、2 步的 `start_node(r)`、`previous(r)` 放在一起：

```cypher
MATCH (p:Post)<-[r:replyOf_Comment|replyOf_Post* 1..4 (e, n |
        STATE s = llm('gemini', 'Changes so far: {{s}}. Message: {{end_node(e).content}}
            Reply: {{start_node(e).content}} ... {state STRING}') INITIAL '0'
        WHERE s <> '2')]-(c:Comment)
WHERE p.content STARTS WITH 'About ' AND c.length > 100
RETURN p.id, c.id, length(r), s;
```

## 2. 语法和语义

`(e, n | STATE s = <表达式> [INITIAL <常量>] [WHERE ...])`

- `STATE`、`INITIAL` 是新的非保留关键字，原来叫 `state` 的属性和变量不受影响。
- **状态按路径定义，沿模式从左到右累积。**起点的状态是 `INITIAL`（常量字符串，默认空串）；路径每多一条边 `e`，新状态是 `STATE` 表达式的值。在这个表达式里：`{{s}}` 是走这条边之前的状态；`e` 是这条边（属性、`start_node(e)`、`end_node(e)`、`{{e, INC}}`）；`n` 是这条边到达的点（包括终点，和 WHERE 里 `n` 只指中间点不同）。表达式必须返回 STRING，通常是一个只有 `{state STRING}` 一个输出的 `llm()`。
- **WHERE 里读 `s` 的合取项是对状态的条件**，在每走一条边之后检查新状态；不通过的路径被剪掉，不返回，也不再延伸。这样的合取项只能读 `s`。其余合取项照旧是点条件、边条件。
- **模式外面的 `s`** 是路径终点处的状态，可以在 WHERE、RETURN 里用。结果每条路径一行（和普通变长模式一样，不像 `semantic_traverse` 那样合并相同的状态）。
- **模型的问题按（走这条边之前的状态，边，到达的点）去重**：不同路径在同一个点带着相同的状态走同一条边，只问一次。所以调用次数和 `semantic_traverse` 合并状态时相同，返回的行可以更多。
- 下界为 0 时，起点本身以初始状态作为一行返回。
- 初始状态也要通过状态条件，否则这个模式没有任何路径（下界为 0 时的起点那一行也没有）。
- 有 LIMIT 并且它能下推到这次搜索时，起点分组搜索，每组的大小翻倍（1、2、4……），够了就停；没有 LIMIT 时所有起点一起逐层搜，每层只问一轮。

**限制。**只支持 WALK、TRAIL、ACYCLIC，不支持最短路径；不能和 `previous(r)` 同时用（状态本身可以记下需要的上一步信息）；状态条件只能读 `s`；搜索总是从模式的左端开始（状态从左往右累积，从右端搜算出的是另一回事）。

## 3. 实现

| 层 | 改动 |
|---|---|
| 语法 | `iC_RecursiveComprehension` 增加 `iC_RecursiveState`：`STATE SP oC_Variable '=' oC_Expression (SP INITIAL SP oC_Expression)?`，后面可以接 `oC_Where`；`STATE`、`INITIAL` 加入关键字表和 `iC_NonReservedKeywords` |
| 解析 | `RecursiveRelPatternInfo` 增加状态变量名、状态表达式、初始值 |
| 绑定 | 状态变量绑定成递归关系的一个虚拟属性（和 `length(r)` 的 `_length` 一样），这样规划器把读 `s` 的条件当作依赖 `r`；模式里和模式外都用名字 `s` 指向它。`RecursiveInfo` 增加状态表达式、状态条件、初始值；`RJBindData` 增加状态输出列 |
| 规划 | `canExtendFrom`：带状态的递归关系只能从左端节点扩展；变长路径的结果列增加状态列 |
| 执行 | `RecursiveExtend` 在有状态时走单独的路径（`StatePathSearch`）：所有起点一起逐层扩展路径前缀（起点、当前点、状态、父前缀、边）。每层：检查中间点条件（掩码和逐层判断的语义谓词）、扫描边（边条件照旧），按 TRAIL/ACYCLIC 检查重复，把这一层所有（状态，边，到达的点）去重后批量求状态表达式（新类 `StepEvaluator` 和 `PathState`，`semantic_traverse` 也改用前者），再对新状态求状态条件（按状态文本去重），写出长度在范围内的路径（终点掩码和终点上的语义谓词照旧） |

## 4. 验证

- mock 回归用例：状态表达式是常量时，结果和不带 STATE 的同一模式完全相同（WALK、TRAIL、ACYCLIC，含路径变量）；`mock:echo` 检查 `{{s}}`、`e`、`n` 的取值和从左往右的累积；状态条件剪枝；下界 0；LIMIT；错误信息（最短路径、`previous(r)`、状态条件读了别的变量、非 STRING）。
- Gemini：G3 第 3 步的负载（100 个帖子、换话题计数），和 `semantic_traverse` 比较调用次数、输入数、精确率和召回率。
