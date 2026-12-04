# 完整架构与流程图

> 先读 §0：它把「这是什么、边界在哪」讲完，不需要读后面的章节。
> 后面的章节按需查阅——从请求进入，到知识沉淀、策略评估、Canary 上线，全部画在一起。

---

## 0. 这是什么（命名与机制总述）

> 这一章是独立的：读完它，不需要读后面任何一章，也能知道这个系统是什么、边界在哪。

### 0.1 名字

它有两层，所以有两个名字。同时用，不矛盾。

| 层 | 名称 | 回答的问题 |
|---|---|---|
| 机制层 | **Epistemic Regulator**（认知调节器） | 面对有缺口的信念，下一步该做什么 |
| 存储层 | **Dual Store**（凭据双库） | 记忆与知识长什么样、凭什么进库 |
| 算账引擎 | **EVOC**（Expected Value of Computation） | 这个动作值不值得花 |
| 外壳 | **Agent Shell** | 怎么把多轮原子推理收成一次对话 |

**一句话**：

> 一个以「缺了什么」为控制信号、以「凭什么」为写入门槛、以「有效期」为失效依据的
> 本地信念调节器。它不存东西，它记的是「凭什么」这笔账。

> A local epistemic regulator: control signal is *what is missing*, write gate is
> *what can be proven*, expiry is *how long it stays true*. It does not store beliefs —
> it keeps the account of why each belief is allowed.

**为什么是两层名字**：我们确实设计了记忆和知识库（那是存储层的贡献，见 §2），
但记忆是名词、调节是动词——真正不一样的地方在动词上。只叫它「记忆系统」会掩盖
后一半，只叫它「调节器」会掩盖它赖以工作的地基。所以两个都写出来。

### 0.2 它不是什么

| 常见归类 | 差在哪 |
|---|---|
| RAG | RAG 的缺口是一个**数值**（top-k 没命中就是 0）；这里的缺口是一个**类型**，三种类型通向三个不同动作。RAG 的写入是无条件的；这里的写入要过两道门，且**可以拒收**。 |
| Agent 框架 | 外壳是可替换的，内核是原子的、可复现的。`think()` 不循环、不重试；循环在外层。换掉外壳，内核一行不改。 |
| 记忆系统 | 记忆只回答「谁说的、多可信、还成立吗」，从不吃聊天原文（会话原文在 SessionStore，不进记忆库）。 |

### 0.3 五个部件

**① 凭据双库** `brain/dualstore.py`

| | KnowledgeStore | MemoryStore |
|---|---|---|
| 写入 | 只读（对外）；仅 `ingest` / `refresh` | 可写，但必须带 `source` |
| 强制字段 | `doc_id`（否则 `ProvenanceError`） | `source`（否则 `ProvenanceError`） |
| 时间语义 | `effective_from/to` 半开区间 | `valid_from/to`、`confidence` |
| 修订方式 | 旧版本标记失效 + 新版本入库 | `append_episode`，永不覆盖 |
| 删除 | `delete()` 永远抛 `ReadOnlyViolation` | 同上 |

**两套契约不同，是缺口能被分型的物理基础**：知识库失效的形态是「过期 / 被过滤」，
记忆库失效的形态是「没记过 / 置信不足」。如果只有一个统一存储，
「没记过」和「记过但过期了」在同一个 schema 里是同一种状态，诊断就退回成一个分数。

**② 覆盖率账本** `brain/retrieval.py` + `brain/coverage.py`

```python
CoverageResult(knowledge_hit, memory_hit, gap, diagnosis, severity)
```

- `knowledge_hit` / `memory_hit`：**被这个库回答的需要数**（可以重叠）；
- `gap`：**没被回答的需要键集合**，不是一个分数；
- 检索打分用 `max(jaccard, 交集/需求长度)`，避免短需求被长文档稀释。

**③ 缺口诊断** `brain/coverage.py:GapKind`

| 类型 | 含义 | 通向 |
|---|---|---|
| `MISSING` | 库里没有 | 问人（+0.20） |
| `EXPIRED` | 有但过期 | 重验证 / 深挖（∝ severity） |
| `FILTERED` | 有但没过门槛 | 换检索式重查（+0.25） |

主导优先级 `EXPIRED > FILTERED > MISSING`；`severity = min(1, 过期天数/30)`。

**④ 算账引擎** `evoc_engine.py`

七个动作：`sample / reason / tool / ask / retrieve / verify / stop`。
效用 ≈ 增益 × 概率 − 成本，诊断给动作带偏置。

一条硬规则：**没有任何有效证据时，`sample / reason / retrieve` 一律 `-inf`**
——没有前提时推理不是「很贵」，是「不可执行」。此时只剩 `ask` 与 `stop`。

**⑤ 写入闸门** `brain/verify.py` + `brain/versions.py` + `brain/trust.py`

```
tool → external.verify()
     → [版本门] 外部版本必须**严格高于**库内版本
     → [信任门] 来源白名单 + 内容签名
     → refresh(): 旧版本标记失效 + 新版本入库
```

任何一关不过：**不写库、不动有效期**，返回 `is_updated=False` + 理由。

### 0.4 一次 `think()` 的路径

```
1. 记忆唤醒      工作记忆 + 会话上下文（SessionStore，不进记忆库）
2. 约束抽取      任务 → 根约束 → 假设 / 问题 / 需求键
3. 双库检索      → CoverageResult → 缺口诊断
4. 覆盖率门控    库为空 ≠ 缺知识（provisioned 闸）
5. 算账选动作    EVOC 定价，可能触发 tool
6. 执行          tool → 重验证 → 过闸 → 回写 → 重新检索
7. 输出          text + trace（coverage / diagnosis / candidate_but_filtered）
```

全过程**原子**：同样的输入，同样的配置，得到同样的输出与 trace。

### 0.5 信念的生命周期

```
准入 → 使用 → 老化 → 修复 → 退役
 │      │      │      │      │
doc_id 覆盖率 有效期  tool   标记废弃
/source 账本  判定   重验证 (行保留，用于审计)
```

每一步都有「凭据」与「拒绝」。这是它真正的数据结构的结构：
**每个信念旁边挂着一份「凭什么」的记录，控制流读的是这份记录的状态。**

### 0.6 三条拒绝路径（机制的价值一半在这里）

| 拒绝什么 | 触发 | 结果 |
|---|---|---|
| 拒绝推理 | 零有效证据 | `sample/reason/retrieve` = `-inf`，只剩 `ask`/`stop` |
| 拒绝回滚 | 外部版本 ≤ 库内版本 | 不写库，`[Tool] 未更新：…拒绝回滚` |
| 拒绝投毒 | 来源不在白名单 / 签名不符 | 不写库，`来源「x」不在白名单` |

拒绝之后不是沉默，而是**降级**：外壳标 `degraded=True`，如实告诉用户
「核对过了，但没能确认」——而不是编一个看起来完整的答案。

### 0.6.1 后果传播：结论也会过期

知识有有效期，但**答案没有**。一个答案依赖某条知识；那条知识被取代之后，
答案在语义上已经失效，可系统里没有任何地方记得这件事。

`brain/consequence.py` 补上这个缺口：

```
作答时    consequence.record(task, text, refs, needs)      # 这个答案用了哪些凭据
知识改写  KnowledgeRefresher(..., ledger=...).verify()      # 自动 invalidate 该锚点
下次检索  brain.last_reopened                              # 把受影响的旧答案翻出来
```

三条设计约束：

- **按锚点而不是按版本建依赖**：`doc_id#chunk_01` 在 v1→v2 之间不变，
  所以"这个锚点被改写过"正好等于"依赖它的结论要重看"；
- **只追加**：`invalidate()` 只把状态从 `fresh` 改成 `stale`，行保留，可审计；
- **不自动重算**：它只负责"让你知道该重算了"，不替你重算——重算要不要花钱，仍归 EVOC 定价。

这是三类时钟里的第二个。

**第三个：假设账本**（`brain/assumptions.py: AssumptionLedger`）—— **只记录，不判断**。

作答时把「我当时默认了什么」记下来（`default_assumptions` → `assumption_uses` 表），
可以按答案查（`for_answer`）、按假设查（`history(key)`）。

为什么不做失效判定：假设失效没有边可传 —— 它不是「某个事实变了」，而是
「前提本身不再成立」。在没有真实数据之前，任何自动判定都只能是拍常数，
会把不确定性变成静默的错误结论。所以这一步只让「我当时假设了什么」可查，
把判定留给有数据之后。

### 0.6.2.1 灰度观测：先只看，不动手

接进任何行为之前，先跑一轮**只读观测**：

```bash
python tools/source_snapshot.py <consequence.db>
```

输出来源数、均值、标准差、最低分、`used >= 10` 的可用样本数，以及一句判语：

| 判语 | 含义 | 该做什么 |
|---|---|---|
| 样本不足 | 没有来源达到 `used>=10` | 继续攒数据，**什么也别改** |
| 全部满分 | 分数都接近 1.0 | 没有学习信号（从没被推翻过） |
| 分布集中（stdev<0.05） | 差异不显著 | 先别接排序 |
| 存在显著差异 | 有长期低分的来源 | 可以进下一步（仍需 `used` 门槛 + 只做同分微调） |

**怎么跑**

```bash
# 1) 用持久账本跑一次（默认 :memory:，跑完就没）
python demo_real_world.py --ledger ./state/consequence.db

# 2) 看快照
python tools/source_snapshot.py ./state/consequence.db
```

第一次跑出来必然是：

```
来源数     : 1
可用样本   : 0（used >= 10）
判语       : 样本不足（没有来源达到 used>=10），分数还不可信
```

这是**正常的**——一次 demo 只产生一两条 `used`，远不够判断一个来源靠不靠谱。
要让判语变成「存在显著差异」，得让同一个来源在真实任务里被反复用到、并且
其中一部分被后续证据推翻。**在那之前，任何分数都是噪声。**

**`used < 10` 不参与排序**：新来源被一两次偶然失效拉低，不足以判断它不可靠。
这个门槛写成了 `MIN_USED` 常量，快照工具和未来的排序逻辑共用同一个值。

### 0.6.2 来源可靠性：用「后来被推翻」当信号

`ConsequenceLedger` 已经知道「哪条答案依赖了哪个锚点」。把这件事再往前一步：

```
知识被改写  -> invalidate(ref)        （已有）
            -> source_events(source, 'invalidated', ref)   （只追加）
查询        -> source_reliability()   -> [SourceStat(source, used, invalidated, score)]
score        = 1 - invalidated / used
```

三条刻意的约束：

- **信号独立**：只来自「后来被推翻」这个事实，不来自模型自评（自评会让系统用自己的输出证明自己有用）；
- **分数不落库**：它是对事件流的聚合读，任何时候都能回溯「为什么是这个分」；
- **不参与阈值**：先只读。自动调阈值在没有度量闭环前等于静默漂移，正是本项目要避免的那类错误。

三个时钟合起来：

| 时钟 | 失效对象 | 谁负责 |
|---|---|---|
| 数据过期 | 文档、规范 | `effective_to` + `KnowledgeRefresher` |
| 结论过期 | 依赖某条知识的答案 | `ConsequenceLedger`（本次） |
| 假设失效 | 解法默认的前提 | `AssumptionLedger`（只记录） |

### 0.6.3 内容去重：挡「换个 doc_id 再灌一遍」

`DuplicateDocument` 只按 `(doc_id, section, version, claim_index)` 查重，
挡不住同一份内容换个 `doc_id` 再入库 —— 而自动填充最常见的错误就是这个
（同一页换个 URL 参数、同一份文档从两个渠道各抓一次）。

```
content_hash(text) = sha256(" ".join(text.split()))[:16]
ingest() 时：同 hash 且 doc_id 不同的**有效**条目存在 -> DuplicateContent
```

两个刻意的边界：

- **只拦不同 `doc_id`**：同一文档的分块、同内容的版本提升（v1→v2）都是合法操作；
- **只拦仍有效的**：已失效的同内容条目不算重复（它已经不参与检索了）。

归一化只抹空白差异（折叠连续空白 + 去首尾），不抹词间空格：
「同一份内容」与「同一份 内容」是两个不同的串。

### 0.7 五条不变量

1. **无来源不入库** —— 知识缺 `doc_id`、记忆缺 `source`，直接抛 `ProvenanceError`。
2. **只追加不销毁** —— 修订 = 旧版本失效 + 新版本入库；`delete()` 永远抛异常。
3. **出处强制** —— 知识可回引到 `doc_id#chunk_NN`，记忆可回答「谁说的、多可信、还成立吗」。
4. **失败必留痕** —— 拒绝写入 / 拒绝回滚 / 拒绝投毒 / 工具报错，都有日志与返回值。
5. **零命中不许推理** —— 没有有效依据时不许生成。

### 0.8 边界：它现在到哪一步，没到哪一步

**已经成立**（有代码、有测试、可复现）：

- 双库契约、缺口分型、诊断偏置、版本门与信任门的拒绝路径；
- 真实业务闭环：`demo_real_world.py` 审计一个真有漏洞的脚本，
  自动把过期的安全规范升级到最新版，一次对话给出答案；
- 362 个测试全绿（门面层 181 + 引擎层 175 + 契约测试 6）。

**还没到**（必须说清楚，否则名字会变成修辞）：

- **约束抽取在 demo 里是确定性的**：为了路由可复现，故意固定住了；接真实 LLM 会产出多变体。
- **成本是拍的**：`cost=0.05` 不是测出来的，是估的。
- **没有评测曲线**：缺「预算 vs 覆盖率 vs 降级率」这条曲线——没有它，
  「调节」只能算机制成立，不算调节有效。
- **没有并发安全**：SQLite 单连接，多线程写入未验证。
- **版本抽取靠正则**、**同版本修订一律拒绝**、**签名是对称共享密钥**（见 `ROADMAP.md`）。

### 0.9 词汇表

| 中文 | English | 定义 |
|---|---|---|
| 缺口 | gap | 未被任何库回答的需求键集合 |
| 诊断 | diagnosis | 缺口的类型与严重度 |
| 算账 | EVOC | 各动作的期望计算价值 |
| 闸门 | gate | 写入前必须通过的条件 |
| 降级 | degraded | 核对失败时如实声明，而非编造 |
| 凭据 | provenance | 这条信念凭什么被允许存在 |

---

## 1. 系统总览

```mermaid
flowchart LR
  subgraph C[客户端]
    CLI[CLI / client_demo]
    WEB[web_demo.html]
  end

  subgraph S[本地服务]
    API[HTTP /think /feedback /remember /search]
  end

  subgraph B[外置大脑]
    FACADE[ExternalBrain]
    EXT[ConstraintExtractor]
    DEC[EVOC Engine]
    MEM[Memory]
    KB[KnowledgeBase]
    META[MetaCognition]
    POL[PolicyStore]
  end

  subgraph L[学习与安全]
    SCOPE[ScopeGate]
    LAB[LabRecorder / LabDistiller]
    EVAL[EvalRunner + EvalGate]
    CAN[Canary]
  end

  subgraph D[数据]
    DB[(SQLite)]
  end

  subgraph M[模型]
    LLM[DeepSeek / ModelPort]
  end

  CLI --> API
  WEB --> API
  API --> FACADE
  FACADE --> EXT
  FACADE --> DEC
  FACADE --> MEM
  FACADE --> KB
  FACADE --> META
  DEC --> POL
  FACADE --> LLM
  META --> LLM
  MEM --> DB
  KB --> DB
  META --> DB
  POL --> DB
  EVAL --> POL
  CAN --> POL
  CAN --> DB
  LAB --> SCOPE
  LAB --> DB
  LAB --> EVAL
```

---

## 2. 一次 `/think` 的请求时序

```mermaid
sequenceDiagram
  participant C as Client
  participant S as HTTP /think
  participant K as Canary
  participant B as ExternalBrain
  participant R as Memory/Constraints
  participant E as EVOC
  participant L as LLM

  C->>S: POST /think {task}
  S->>K: route(task_id)
  K-->>S: arm + policy
  S->>B: think(task, action_priors)
  B->>R: 检索 + 约束抽取/找漏
  B->>E: ask EVOC
  alt ask
    E-->>B: ask
    B-->>S: ask + choices
    S-->>C: ask + task_id
    C->>S: POST /feedback {task_id, choice}
    S->>K: 记录/更新反馈
    S-->>C: ok
    C->>S: POST /think {task, task_id}
  else answer
    B->>L: solver/answerer
    L-->>B: answer
    B-->>S: answer
    S-->>C: answer + canary
  end
```

---

## 3. 自学习闭环

```mermaid
flowchart TD
  A[经验 / lab episode / feedback] --> B[留出任务 eval_tasks]
  B --> C[EvalRunner]
  C --> D[EvalGate]
  D -->|通过| E[promote policy]
  D -->|失败| F[archive candidate]
  E --> G[Canary 小流量]
  G --> H[/feedback 真实信号/]
  H --> I[Canary.evaluate]
  I -->|分数更高| J[active]
  I -->|scope violation| K[rollback]
  I -->|样本不足| G
```

---

## 4. 知识审批流程

```mermaid
flowchart LR
  A[源文档 / lab 日志] --> B[Ingestor]
  B --> C{MetaCognition.check_approval}
  C -->|无 source/quote| D[丢弃 + 日志]
  C -->|高风险| E[rejected]
  C -->|通过| F[draft]
  F --> G[Excel / CLI 审核]
  G -->|approved| H[Memory.search 可见]
  G -->|rejected| I[不可见]
  H --> J[回答/决策]
```

---

## 5. 靶场 → 决策权重

```mermaid
flowchart LR
  A[ScopeGate] --> B[LabRecorder]
  B --> C[LabDistiller]
  C --> D[可迁移知识 draft]
  B --> E[lab_policy 动作统计]
  E --> F[PolicyStore candidate]
  F --> G[EvalGate]
  G -->|通过| H[active]
  G -->|失败| I[archive]
  H --> J[ExternalBrain.env.action_priors]
```

---

## 6. 组件职责

| 组件 | 职责 |
|---|---|
| `server.py` | HTTP 边界、CORS、`/think` `/feedback` |
| `client.py` / `client_demo.py` | 客户端闭环 |
| `core.py` | 组合根：记忆→约束→决策→输出 |
| `constraint_extractor.py` | 约束抽取、找漏、聚类选根 |
| `evoc_engine.py` | EVOC 决策 |
| `memory.py` / `knowledge.py` | 检索 / 事实规则 |
| `metacognition.py` | 公理、审批门、System Prompt |
| `policy_store.py` | 策略版本化 |
| `eval_gate.py` / `eval_runner.py` | 留出评估 |
| `canary.py` | 小流量 + 自动回滚 |
| `lab*.py` / `scope_gate.py` | 靶场记录、复盘、授权门 |
| `llm.py` / `brain_runner.py` | 模型适配与真实 runner |

---

## 7. 数据表

| 表 | 用途 |
|---|---|
| `facts` / `rules` | 知识 |
| `episodes` / `logs` | 经历与审计 |
| `feedback` | 用户反馈 |
| `meta_rules` | 公理/不变量版本 |
| `policy_versions` | 策略版本 |
| `eval_tasks` | 留出任务 |
| `canary_samples` | 分流样本 |
| `lab_episodes` | 靶场 Episode |

---

## 8. 一句话

> **请求走常路，学习走旁路；常路可回滚，旁路有评估门。**
